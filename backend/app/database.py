from __future__ import annotations

import logging
import os
import re
import shutil
import sqlite3
import subprocess
from datetime import date, datetime
from pathlib import Path

from sqlalchemy import String, TypeDecorator, create_engine, event
from sqlalchemy.exc import OperationalError, PendingRollbackError
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from .config import settings

_log = logging.getLogger("uvicorn.error")

_sqlite = settings.DATABASE_URL.startswith("sqlite")
# timeout is SQLite's busy wait, in seconds. Voltage sync, Excel import and
# the web UI share one file; wait instead of failing with "database is locked".
connect_args = {"check_same_thread": False, "timeout": 120} if _sqlite else {}


def _sqlite_cache_kb() -> int:
    """Larger page cache only when the computer still has RAM to spare."""
    try:
        from .system_resources import _memory

        memory = _memory()
    except Exception:
        memory = None
    if not memory:
        return 65536
    total, used = memory
    free = total - used
    if total >= 8 * 1024**3 and free >= 3 * 1024**3:
        return 262144
    if total >= 4 * 1024**3 and free >= 1536 * 1024**2:
        return 131072
    return 65536


def tune_sqlite(dbapi_connection, connection_record) -> None:
    """Wait out a brief lock instead of failing the password update immediately.

    journal_mode=WAL is not set here. On the plant server that pragma re-reads
    the schema and aborts startup with "malformed database schema (K1)" even
    though the same file opens and serves requests in rollback mode.
    """
    if not _sqlite:
        return
    cursor = dbapi_connection.cursor()
    try:
        cursor.execute("PRAGMA busy_timeout=120000")
        # mmap on the large plant file turns a voltage write into
        # "disk I/O error" on the next read, including the users table.
        cursor.execute("PRAGMA mmap_size=0")
        cursor.execute("PRAGMA temp_store=MEMORY")
        # 64 MiB page cache, or more when the machine still has free RAM.
        # The default 2 MiB makes every dashboard read hit the disk again.
        cursor.execute(f"PRAGMA cache_size=-{_sqlite_cache_kb()}")
    finally:
        cursor.close()


def make_engine(url: str):
    """One SQLite (or other) engine, with the plant file's pragmas on SQLite."""
    eng = create_engine(url, connect_args=connect_args if url.startswith("sqlite") else {}, pool_pre_ping=True)
    if url.startswith("sqlite"):
        event.listen(eng, "connect", tune_sqlite)
    return eng


live_engine = make_engine(settings.DATABASE_URL)
engine = live_engine


class DemoDatabaseError(RuntimeError):
    """The demo session was asked for a database that is missing or being replaced."""


def active_engine():
    """Plant engine, or the demo file while this request is a demo session."""
    from .demo_scope import demo_active

    if not demo_active():
        return live_engine
    from .demo_mode import demo_engine

    return demo_engine()


class _RoutingSession(Session):
    def get_bind(self, mapper=None, clause=None, **kw):
        return active_engine()


SessionLocal = sessionmaker(class_=_RoutingSession, bind=live_engine)


def is_sqlite_lock(exc: BaseException) -> bool:
    text = str(exc).lower()
    return "database is locked" in text or "database is busy" in text


def commit_db(session: Session, *, attempts: int = 8) -> bool:
    """Commit, waiting out a brief SQLite lock. Returns False if the file stayed busy."""
    import time

    delay = 0.4
    for step in range(attempts):
        try:
            session.commit()
            return True
        except PendingRollbackError:
            session.rollback()
            time.sleep(delay)
            delay = min(delay * 1.7, 8)
        except OperationalError as exc:
            if not _sqlite or not is_sqlite_lock(exc):
                raise
            _log.warning("SQLite locked on commit (try %s/%s); waiting %.1fs", step + 1, attempts, delay)
            try:
                session.rollback()
            except Exception:  # noqa: BLE001
                pass
            time.sleep(delay)
            delay = min(delay * 1.7, 8)
    _log.warning("SQLite stayed locked; commit skipped")
    return False


def is_sqlite_io(exc: BaseException) -> bool:
    return "disk i/o" in str(exc).lower()


def _probe_rw(path: Path) -> str | None:
    """Open for write so a valid journal can roll forward. None means the file is usable."""
    try:
        conn = sqlite3.connect(str(path), timeout=20)
        try:
            conn.execute("PRAGMA mmap_size=0")
            conn.execute("PRAGMA busy_timeout=20000")
            row = conn.execute(
                "SELECT count(*) FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
            ).fetchone()
            if not row or int(row[0]) <= 0:
                return "no tables"
        finally:
            conn.close()
        return None
    except sqlite3.Error as exc:
        return str(exc)


def _park_sidecars(path: Path) -> list[str]:
    """Move a half-written journal aside so the main file can open again."""
    moved: list[str] = []
    for suffix in ("-journal", "-wal", "-shm"):
        side = Path(str(path) + suffix)
        if not side.is_file():
            continue
        aside = Path(str(side) + ".aside")
        try:
            if aside.exists():
                aside.unlink()
            side.replace(aside)
            moved.append(side.name)
        except OSError as exc:
            _log.warning("Could not move %s aside: %s", side, exc)
    return moved


# Plant tables. A broken entry with one of these names is reported, not deleted.
_CORE_SCHEMA = {
    "users",
    "app_roles",
    "role_permissions",
    "form_permissions",
    "elements",
    "electrode_segregations",
    "electrolyzer_normalizations",
    "voltage_readings",
    "inspection_reports",
    "audit_logs",
}

_SCHEMA_ERROR = re.compile(r"malformed database schema \((.+)\)")


# Indexes the Access import never created. create_all does not add them to a
# table that already exists, and without them a date filter scans 1.5M voltage rows.
_HOT_INDEXES = (
    ("voltage_readings", "ix_voltage_readings_date", "(date)"),
    ("electrolyzer_normalizations", "ix_norm_date", "(date)"),
    ("elements", "ix_elements_electrolyzer", "(electrolyzer)"),
    ("elements", "ix_elements_element_nr", "(element_nr)"),
    ("elements", "ix_elements_anode_nr", "(anode_nr)"),
    ("elements", "ix_elements_cathode_nr", "(cathode_nr)"),
    ("elements", "ix_elements_membrane_nr", "(membrane_nr)"),
    ("alert_events", "ix_alert_events_status", "(status)"),
    ("audit_logs", "ix_audit_logs_created_at", "(created_at)"),
    ("anodes", "ix_anodes_anode_nr", "(anode_nr)"),
    ("cathodes", "ix_cathodes_cathode_nr", "(cathode_nr)"),
    ("membranes", "ix_membranes_membrane_nr", "(membrane_nr)"),
    ("wf_events", "ix_wf_events_flow_record", "(flow, record_id)"),
    ("wf_cell_requests", "ix_wf_cell_status", "(status)"),
    ("wf_inspection_requests", "ix_wf_insp_status", "(status)"),
    ("wf_assemble_requests", "ix_wf_asm_status", "(status)"),
    ("wf_coating_batches", "ix_wf_coating_status", "(status)"),
    ("wf_purchases", "ix_wf_purchase_status", "(status)"),
    ("shutdowns", "ix_shutdowns_shutdown_time", "(shutdown_time)"),
    ("inspection_reports", "ix_inspection_reports_date", "(inspection_date)"),
    ("electrode_segregations", "ix_electrode_segregations_kind", "(electrode_kind)"),
    ("wf_notifications", "ix_wf_notifications_user_read", "(user_id, read_at)"),
)


def ensure_hot_indexes() -> None:
    """Create the indexes list screens and the live dashboard need. Once only."""
    if not _sqlite:
        return
    from sqlalchemy import text

    try:
        with engine.connect() as conn:
            tables = {row[0] for row in conn.execute(text("SELECT name FROM sqlite_master WHERE type='table'"))}
            existing = {row[0] for row in conn.execute(text("SELECT name FROM sqlite_master WHERE type='index'"))}
        for table, name, columns in _HOT_INDEXES:
            if table not in tables or name in existing:
                continue
            with engine.begin() as conn:
                info = conn.execute(text(f'PRAGMA table_info("{table}")')).fetchall()
                have = {row[1] for row in info}
                needed = [part.strip() for part in columns.strip("()").split(",")]
                if not all(part in have for part in needed):
                    continue
                _log.info("Creating index %s on %s (first start can take a minute)", name, table)
                conn.execute(text(f'CREATE INDEX IF NOT EXISTS "{name}" ON "{table}" {columns}'))
                existing.add(name)
    except Exception:
        _log.exception("Hot indexes were not created")


def _sqlite_file() -> Path | None:
    url = settings.DATABASE_URL
    if not url.startswith("sqlite"):
        return None
    rest = url.split(":///", 1)[-1].split("?", 1)[0]
    if not rest or rest == ":memory:":
        return None
    return Path(rest)


def _prefer_rollback_journal(path: Path) -> None:
    """This plant file must stay in rollback mode.

    PRAGMA journal_mode=WAL re-reads the old Access schema and the next query
    then fails with "disk I/O error" for every table.
    """
    try:
        conn = sqlite3.connect(str(path), timeout=30)
        try:
            conn.execute("PRAGMA mmap_size=0")
            mode = conn.execute("PRAGMA journal_mode").fetchone()
            current = str(mode[0]).lower() if mode else ""
            if current == "wal":
                conn.execute("PRAGMA journal_mode=DELETE")
                _log.warning("Switched SQLite journal from WAL back to DELETE")
        finally:
            conn.close()
    except sqlite3.Error as exc:
        _log.warning("Could not confirm rollback journal: %s", exc)


def recover_sqlite_io() -> bool:
    """Reopen the plant database after a sudden disk I/O error.

    Closes pooled connections first. If the file itself still will not open,
    a half-written -journal/-wal/-shm is moved aside. Plant rows stay in the
    main file.
    """
    import time

    global _last_io_recover
    now = time.time()
    if now - _last_io_recover < 15:
        return False
    with _io_recover_lock:
        if time.time() - _last_io_recover < 15:
            return False
        _last_io_recover = time.time()
        path = _sqlite_file()
        try:
            engine.dispose()
        except Exception as exc:  # noqa: BLE001
            _log.warning("Could not reset the SQLite pool: %s", exc)
        if path is None or not path.is_file():
            return False
        error = _probe_rw(path)
        if error is None:
            _log.warning("SQLite disk I/O cleared by reopening the database")
            return True
        if "disk i/o" not in error.lower():
            _log.warning("SQLite still failing after reopen: %s", error)
            return False
        moved = _park_sidecars(path)
        if moved and _probe_rw(path) is None:
            _log.warning("SQLite opened after moving %s aside", ", ".join(moved))
            return True
        _log.error("SQLite file is still unreadable after disk I/O recovery: %s", path)
        return False


_io_recover_lock = __import__("threading").Lock()
_last_io_recover = 0.0
_live = _sqlite_file()
if _live is not None and _live.is_file():
    _prefer_rollback_journal(_live)


def _schema_object_name(exc: BaseException) -> str | None:
    match = _SCHEMA_ERROR.search(str(exc))
    if not match:
        return None
    name = match.group(1).strip()
    if not name or name == "sqlite_master" or name.startswith("sqlite_"):
        return None
    return name


def _sqlite_user_tables(path: Path) -> int | None:
    try:
        conn = sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True, timeout=8)
        try:
            row = conn.execute(
                "SELECT count(*) FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
            ).fetchone()
            return int(row[0]) if row else 0
        finally:
            conn.close()
    except sqlite3.Error:
        return None


def _sqlite_readable(path: Path) -> bool:
    n = _sqlite_user_tables(path)
    return n is not None and n > 0


def _clear_wal(path: Path) -> None:
    for suffix in ("-wal", "-shm"):
        Path(str(path) + suffix).unlink(missing_ok=True)


def _install_sqlite_file(src: Path, dest: Path) -> None:
    """Replace the live DB atomically and drop leftover WAL so SQLite cannot mix files."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(dest.name + ".incoming")
    shutil.copy2(src, tmp)
    _clear_wal(dest)
    os.replace(tmp, dest)
    _clear_wal(dest)


def _backup_candidates(live: Path) -> list[Path]:
    dirs = [
        live.parent / "backups",
        live.parent,
        live.parent.parent.parent / "deploy" / "backups",
    ]
    seen: set[Path] = set()
    found: list[Path] = []
    patterns = (
        "pvc_arvand_backup_*.db",
        "pre_update_*.db",
        "pre_plant_seed_*.db",
        "*.before-repair-*",
        "pvc_arvand.db.malformed-*",
        "pvc_arvand.db.broken-*",
        "pvc_arvand.db.before-k1*",
        "pvc_arvand.db.before-repair-*",
    )
    for folder in dirs:
        if not folder.is_dir():
            continue
        for pattern in patterns:
            for item in folder.glob(pattern):
                key = item.resolve() if item.exists() else item
                if key in seen or not item.is_file() or item.stat().st_size < 10_000:
                    continue
                seen.add(key)
                found.append(item)
    found.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    return found


def _restore_usable_backup(live: Path) -> Path | None:
    for cand in _backup_candidates(live):
        if cand.resolve() == live.resolve():
            continue
        if not _sqlite_readable(cand):
            _log.warning("Skipping unreadable backup %s", cand)
            continue
        aside = live.with_name(f"{live.name}.broken-{datetime.utcnow().strftime('%Y%m%d_%H%M%S')}")
        try:
            if live.is_file():
                shutil.copy2(live, aside)
        except OSError:
            aside = None
        _install_sqlite_file(cand, live)
        if _sqlite_readable(live):
            _log.warning("Restored readable SQLite from %s (broken copy: %s)", cand, aside)
            return cand
        _log.error("Backup %s copied but live file is still unreadable", cand)
    return None


def _drop_schema_object(path: Path, name: str) -> bool:
    """Remove one unreadable schema entry so the rest of the file can open.

    Do not SELECT sqlite_master first: that parse is what raises
    ``malformed database schema (K1)``. DELETE with writable_schema is enough.
    """
    if not re.fullmatch(r"[A-Za-z0-9_]+", name or ""):
        return False
    if _drop_schema_via_python(path, name):
        return True
    return _drop_schema_via_cli(path, name)


def _drop_schema_via_python(path: Path, name: str) -> bool:
    conn = sqlite3.connect(path, timeout=30)
    try:
        try:
            if hasattr(conn, "setconfig"):
                conn.setconfig(sqlite3.SQLITE_DBCONFIG_WRITABLE_SCHEMA, True)
        except Exception:
            pass
        conn.execute("PRAGMA writable_schema=ON")
        removed = conn.execute("DELETE FROM sqlite_master WHERE name=?", (name,))
        conn.execute("PRAGMA writable_schema=OFF")
        conn.commit()
        if removed.rowcount <= 0:
            return False
        note = path.with_name(path.name + ".schema-repair.log")
        with note.open("a", encoding="utf-8") as handle:
            handle.write(f"deleted {name} via python rowcount={removed.rowcount}\n")
        _log.warning("Removed unreadable schema object %s (%s rows) from %s", name, removed.rowcount, path)
        return True
    except sqlite3.DatabaseError as exc:
        _log.error("Schema drop of %s failed: %s", name, exc)
        return False
    finally:
        conn.close()


def _drop_schema_via_cli(path: Path, name: str) -> bool:
    sqlite_bin = shutil.which("sqlite3")
    if not sqlite_bin:
        _log.error("sqlite3 CLI is not on PATH. Install it (apt install sqlite3) to drop schema object %s", name)
        return False
    script = (
        "PRAGMA writable_schema=ON;\n"
        f"DELETE FROM sqlite_master WHERE name='{name}';\n"
        "PRAGMA writable_schema=OFF;\n"
    )
    try:
        result = subprocess.run(
            [sqlite_bin, str(path)],
            input=script,
            text=True,
            capture_output=True,
            timeout=60,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        _log.error("sqlite3 CLI drop of %s failed: %s", name, exc)
        return False
    if result.returncode != 0:
        _log.error("sqlite3 CLI drop of %s failed: %s", name, (result.stderr or result.stdout).strip())
        return False
    note = path.with_name(path.name + ".schema-repair.log")
    with note.open("a", encoding="utf-8") as handle:
        handle.write(f"deleted {name} via sqlite3 CLI\n")
    _log.warning("Removed unreadable schema object %s via sqlite3 CLI from %s", name, path)
    return True


def _recover_sqlite_file(path: Path) -> bool:
    """Rebuild a corrupt SQLite file with the sqlite3 CLI `.recover` command.

    The original file is copied beside the live DB first. The live file is
    replaced only when the recovered copy opens and still has plant tables.
    """
    sqlite_bin = shutil.which("sqlite3")
    if not sqlite_bin:
        _log.error("sqlite3 CLI is not on PATH. Install it (apt install sqlite3) to recover %s", path)
        return False
    stamp = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
    bak = path.with_name(f"{path.name}.malformed-{stamp}")
    recovered = path.with_name(f"{path.name}.recovered-{stamp}")
    sql_path = path.with_name(f"{path.name}.recover-{stamp}.sql")
    try:
        shutil.copy2(path, bak)
    except OSError as exc:
        _log.error("Could not copy corrupt database aside: %s", exc)
        return False
    _log.warning("SQLite file is malformed. Copy saved at %s — attempting .recover", bak)
    recovered.unlink(missing_ok=True)
    try:
        with sql_path.open("w", encoding="utf-8", errors="replace") as out:
            dump = subprocess.run(
                [sqlite_bin, str(path), ".recover"],
                stdout=out,
                stderr=subprocess.PIPE,
                timeout=900,
                check=False,
            )
        if dump.returncode != 0:
            err = (dump.stderr or b"").decode("utf-8", "replace")[-2000:]
            _log.error("sqlite3 .recover exited %s: %s", dump.returncode, err)
        if not sql_path.is_file() or sql_path.stat().st_size < 80:
            _log.error("sqlite3 .recover produced no SQL for %s", path)
            return False
        with sql_path.open("r", encoding="utf-8", errors="replace") as stdin:
            load = subprocess.run(
                [sqlite_bin, str(recovered)],
                stdin=stdin,
                stderr=subprocess.PIPE,
                timeout=900,
                check=False,
            )
        if load.returncode != 0:
            err = (load.stderr or b"").decode("utf-8", "replace")[-2000:]
            _log.error("Loading recovered SQL failed: %s", err)
            return False
        tables = _sqlite_user_tables(recovered)
        if not tables:
            _log.error("Recovered file has no tables; leaving the original file in place. Backup: %s", bak)
            return False
        orig_size = path.stat().st_size
        rec_size = recovered.stat().st_size
        if orig_size > 1_000_000 and rec_size < orig_size * 0.02:
            _log.error(
                "Recovered file is far smaller than the original (%s vs %s bytes); not replacing. Backup: %s",
                rec_size,
                orig_size,
                bak,
            )
            return False
        os.replace(recovered, path)
        _log.warning("Replaced malformed SQLite with recovered file (%s tables). Original copy: %s", tables, bak)
        return True
    except (OSError, subprocess.SubprocessError) as exc:
        _log.error("SQLite recover failed: %s", exc)
        return False
    finally:
        sql_path.unlink(missing_ok=True)
        recovered.unlink(missing_ok=True)


def _probe_schema_error(path: Path) -> sqlite3.DatabaseError | None:
    conn = sqlite3.connect(path, timeout=30)
    try:
        conn.execute("SELECT name FROM sqlite_master LIMIT 1").fetchone()
        return None
    except sqlite3.DatabaseError as exc:
        return exc
    finally:
        conn.close()


def _try_drop_on_copy(path: Path, name: str) -> bool:
    """Never edit the live file in place. Fix a copy, then swap if it opens."""
    tmp = path.with_name(f"{path.name}.k1fix")
    try:
        shutil.copy2(path, tmp)
    except OSError as exc:
        _log.error("Could not copy database for schema drop: %s", exc)
        return False
    try:
        if _drop_schema_object(tmp, name) and _sqlite_readable(tmp):
            _install_sqlite_file(tmp, path)
            return _sqlite_readable(path)
        return False
    finally:
        tmp.unlink(missing_ok=True)


def repair_malformed_schema() -> None:
    """Make the live SQLite file open, without emptying plant data.

    A readable file is left untouched. Schema junk such as Access object K1 is
    dropped only on a copy. If the disk image is corrupt, the newest readable
    automatic backup is restored. The live file is never replaced with an empty DB.
    """
    path = _sqlite_file()
    if path is None or not path.is_file():
        return
    if _sqlite_readable(path):
        return
    error = _probe_rw(path) or ""
    if error == "":
        return
    if "locked" in error.lower() or "busy" in error.lower():
        _log.warning("SQLite is in use by another process; leaving the file untouched")
        return
    if "disk i/o" in error.lower() or "malformed" in error.lower() or "readonly" in error.lower():
        moved = _park_sidecars(path)
        if moved and _probe_rw(path) is None:
            _log.warning("SQLite opened after moving %s aside", ", ".join(moved))
            return
    last_exc = _probe_schema_error(path)
    broken = _schema_object_name(last_exc) if last_exc else None
    if broken and broken not in _CORE_SCHEMA:
        if _try_drop_on_copy(path, broken) and _sqlite_readable(path):
            return
    if _recover_sqlite_file(path) and _sqlite_readable(path):
        return
    restored = _restore_usable_backup(path)
    if restored is not None and _sqlite_readable(path):
        return
    backups = path.parent / "backups"
    detail = str(last_exc) if last_exc else "unreadable sqlite_master"
    raise RuntimeError(
        f"SQLite file is unreadable ({path}): {detail}. "
        f"No readable pvc_arvand_backup_*.db was found in {backups}. "
        f"Put a known-good copy at {path} and restart."
    )


repair_malformed_schema()


class Base(DeclarativeBase):
    pass


def parse_loose_date(value) -> date | None:
    """Parse Access/SQLite date junk without raising (invalid → None)."""
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = str(value).strip()
    if not text or text.lower() in {"none", "null", "nat", "-", "—"}:
        return None
    normalized = text.replace("/", "-").replace(".", "-")
    for candidate in (text[:10], normalized[:10]):
        try:
            return date.fromisoformat(candidate)
        except ValueError:
            pass
    parts = normalized.split("-")
    if len(parts) >= 3:
        try:
            a, b, c = int(parts[0]), int(parts[1]), int(parts[2])
        except ValueError:
            return None
        if c < 100:
            c += 2000 if c < 70 else 1900
        if a < 100 and c > 31:
            a += 2000 if a < 70 else 1900
        # Prefer dd-mm-yyyy when year is last; else yyyy-mm-dd
        for triple in ((c, b, a), (a, b, c)):
            try:
                return date(*triple)
            except ValueError:
                continue
    return None


class SafeDate(TypeDecorator):
    """Date column that tolerates corrupt Access/SQLite strings (returns None)."""

    impl = String(32)
    cache_ok = True

    def process_bind_param(self, value, dialect):
        parsed = parse_loose_date(value)
        return parsed.isoformat() if parsed else None

    def process_result_value(self, value, dialect):
        return parse_loose_date(value)

    @property
    def python_type(self):
        return date


def get_db():
    from fastapi import HTTPException

    try:
        db = SessionLocal()
    except DemoDatabaseError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    try:
        yield db
    finally:
        db.close()
