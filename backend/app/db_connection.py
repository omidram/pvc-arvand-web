"""Local vs online database connection profile.

The profile is stored next to the plant data (not inside the database) so the
app can read it before opening an engine. Env DATABASE_URL still wins, which
is how Docker / servers pin a connection.
"""
from __future__ import annotations

import json
import os
import sqlite3
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote_plus, urlparse

from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import Engine

from .paths import data_root, seed_db_path

PROFILE_NAME = "db_connection.json"
LOCAL_DB_NAME = "pvc_arvand.db"


def local_sqlite_path() -> Path:
    return data_root() / LOCAL_DB_NAME


def default_local_url() -> str:
    return f"sqlite:///{local_sqlite_path().as_posix()}"


def profile_path() -> Path:
    return data_root() / PROFILE_NAME


def load_profile() -> dict:
    path = profile_path()
    if not path.is_file():
        return {"mode": "local", "online": {}}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {"mode": "local", "online": {}}
    if not isinstance(data, dict):
        return {"mode": "local", "online": {}}
    data.setdefault("mode", "local")
    data.setdefault("online", {})
    return data


def save_profile(profile: dict) -> dict:
    payload = {
        "mode": profile.get("mode") or "local",
        "online": profile.get("online") or {},
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }
    path = profile_path()
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return payload


def env_overrides_url() -> bool:
    return bool(os.environ.get("DATABASE_URL"))


def sqlite_path_from_url(url: str) -> Path | None:
    if not url.startswith("sqlite"):
        return None
    rest = url.split(":///", 1)[-1]
    if not rest or rest == ":memory:":
        return None
    return Path(rest).resolve()


def mask_url(url: str) -> str:
    parsed = urlparse(url)
    if parsed.password is None:
        return url
    user = parsed.username or ""
    host = parsed.hostname or ""
    port = f":{parsed.port}" if parsed.port else ""
    return f"{parsed.scheme}://{user}:***{port}@{host}{parsed.path}"


def build_url(payload: dict) -> str:
    raw = (payload.get("url") or "").strip()
    if raw:
        return raw
    kind = (payload.get("kind") or "postgresql").strip().lower()
    if kind == "sqlite":
        path = Path((payload.get("sqlite_path") or "").strip())
        if not path.as_posix():
            raise ValueError("A database file path is required.")
        return f"sqlite:///{path.expanduser().resolve().as_posix()}"
    host = (payload.get("host") or "").strip()
    database = (payload.get("database") or "").strip()
    username = (payload.get("username") or "").strip()
    password = payload.get("password") or ""
    port = int(payload.get("port") or 5432)
    if not host or not database or not username:
        raise ValueError("Host, database name, and username are required.")
    return (
        f"postgresql+psycopg://{quote_plus(username)}:{quote_plus(str(password))}"
        f"@{host}:{port}/{quote_plus(database)}"
    )


def resolve_database_url(fallback: str | None = None) -> str:
    if env_overrides_url():
        return os.environ["DATABASE_URL"]
    profile = load_profile()
    if profile.get("mode") == "online":
        try:
            return build_url(profile.get("online") or {})
        except ValueError:
            pass
    return fallback or default_local_url()


def test_url(url: str) -> dict:
    engine = create_engine(url, pool_pre_ping=True, connect_args=_connect_args(url))
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
            dialect = conn.dialect.name
    finally:
        engine.dispose()
    return {"ok": True, "dialect": dialect, "url_display": mask_url(url)}


def _connect_args(url: str) -> dict:
    return {"check_same_thread": False} if url.startswith("sqlite") else {}


def _advice_for(path: Path, live: Path | None, keep_rels: dict[str, set[str]]) -> tuple[str, str, bool]:
    """advice, reason key, removable. The live database and its journal are never removable."""
    name = path.name
    rel = str(path.relative_to(data_root())).replace("\\", "/")
    if live is not None and path.resolve() == live.resolve():
        return "keep", "live", False
    if live is not None and path.parent.resolve() == live.parent.resolve() and name in {live.name + "-wal", live.name + "-shm"}:
        return "keep", "journal", False
    if name in {"jwt_secret.txt", "db_connection.json", "demo-account.json", "last-snapshot.txt"}:
        return "keep", "config", False
    if name.endswith(".db.part") or name == "pvc_arvand_demo.db":
        return "remove", "demo", True
    if "uploads_tmp" in path.parts or path.parent.name == "sidecar-keep":
        return "remove", "temp", True
    if name.startswith("pre_update_") and name.endswith(".db"):
        if rel in keep_rels["pre"]:
            return "review", "pre-keep", True
        return "remove", "pre", True
    if name.startswith("pvc_arvand_backup_") and name.endswith(".db"):
        if rel in keep_rels["auto"]:
            return "review", "backup-keep", True
        return "remove", "backup", True
    if name.startswith("pvc_arvand_before_") and name.endswith(".db"):
        if rel in keep_rels["before"]:
            return "review", "before-keep", True
        return "remove", "before", True
    return "review", "doc", True


def _newest_rels(rows: list[dict], pred, keep: int) -> set[str]:
    matched = [row for row in rows if pred(row)]
    matched.sort(key=lambda row: row.get("modified_at") or "", reverse=True)
    return {row["rel"] for row in matched[:keep]}


def data_files(live_url: str) -> tuple[list[dict], dict]:
    """Every file under the plant data folder, largest first, with a keep / remove hint."""
    import shutil

    data_dir = data_root()
    live = sqlite_path_from_url(live_url)
    rows: list[dict] = []
    for path in data_dir.rglob("*"):
        if not path.is_file() or path.name.startswith("."):
            continue
        try:
            stat = path.stat()
        except OSError:
            continue
        rel = str(path.relative_to(data_dir)).replace("\\", "/")
        rows.append(
            {
                "key": rel,
                "label": rel,
                "section": path.parent.name if path.parent != data_dir else "data",
                "path": str(path.resolve()),
                "rel": rel,
                "exists": True,
                "is_dir": False,
                "size_bytes": stat.st_size,
                "modified_at": datetime.utcfromtimestamp(stat.st_mtime).isoformat() + "Z",
                "in_use": bool(live and path.resolve() == live.resolve()),
            }
        )
    keep_rels = {
        "pre": _newest_rels(rows, lambda row: row["label"].startswith("backups/pre_update_") or row["label"].startswith("pre_update_"), 1),
        "auto": _newest_rels(rows, lambda row: "/pvc_arvand_backup_" in f"/{row['label']}" or row["label"].startswith("pvc_arvand_backup_"), 2),
        "before": _newest_rels(rows, lambda row: "pvc_arvand_before_" in row["label"], 1),
    }
    reclaimable = 0
    for row in rows:
        advice, reason, removable = _advice_for(Path(row["path"]), live, keep_rels)
        row["advice"] = advice
        row["advice_key"] = reason
        row["removable"] = removable
        if advice == "remove":
            reclaimable += int(row["size_bytes"] or 0)
    rows.sort(key=lambda row: int(row["size_bytes"] or 0), reverse=True)
    usage = shutil.disk_usage(data_dir)
    disk = {
        "total": usage.total,
        "used": usage.used,
        "free": usage.free,
        "app_bytes": sum(int(row["size_bytes"] or 0) for row in rows),
        "reclaimable": reclaimable,
        "live_bytes": next((int(row["size_bytes"] or 0) for row in rows if row["in_use"]), 0),
    }
    return rows, disk


def delete_data_file(path_str: str, live_url: str) -> int:
    """Delete one file the report marks removable. Returns the freed size."""
    data_dir = data_root().resolve()
    target = Path(path_str).resolve()
    if target != data_dir and data_dir not in target.parents:
        raise ValueError("That file is outside the plant data folder")
    if not target.is_file():
        raise ValueError("File not found")
    files, _disk = data_files(live_url)
    match = next((row for row in files if Path(row["path"]).resolve() == target), None)
    if match is None or not match["removable"]:
        raise ValueError("This file is part of the running plant database and cannot be deleted")
    size = int(match["size_bytes"] or 0)
    target.unlink()
    return size


def _file_info(key: str, label: str, section: str, path: Path, *, in_use: bool = False) -> dict:
    exists = path.exists()
    stat = path.stat() if exists else None
    return {
        "key": key,
        "label": label,
        "section": section,
        "path": str(path.resolve()) if path.exists() or path.parent.exists() else str(path),
        "exists": exists,
        "is_dir": path.is_dir() if exists else False,
        "size_bytes": stat.st_size if stat and path.is_file() else None,
        "modified_at": datetime.utcfromtimestamp(stat.st_mtime).isoformat() + "Z" if stat else None,
        "in_use": in_use,
    }


def _count_rows(conn, table: str) -> int:
    try:
        return int(conn.execute(text(f'SELECT COUNT(*) FROM "{table.replace(chr(34), chr(34)*2)}"')).scalar() or 0)
    except Exception:
        return 0


def _table_sections(engine: Engine) -> list[dict]:
    from .access_archive import META_TABLE, SQLITE_PREFIX

    inspector = inspect(engine)
    names = inspector.get_table_names()
    system = {"users", "form_permissions", "backup_settings"}
    archive_meta = META_TABLE
    groups = {
        "system": [],
        "application": [],
        "archive": [],
    }
    with engine.connect() as conn:
        for name in names:
            row = {"name": name, "rows": _count_rows(conn, name)}
            if name.startswith(SQLITE_PREFIX) or name == archive_meta:
                groups["archive"].append(row)
            elif name in system:
                groups["system"].append(row)
            else:
                groups["application"].append(row)

    def pack(key: str, label: str, tables: list[dict]) -> dict:
        tables = sorted(tables, key=lambda t: (-t["rows"], t["name"]))
        return {
            "key": key,
            "label": label,
            "table_count": len(tables),
            "row_count": sum(t["rows"] for t in tables),
            "tables": tables,
        }

    return [
        pack("application", "Application tables", groups["application"]),
        pack("archive", "Access archive tables", groups["archive"]),
        pack("system", "Users & system tables", groups["system"]),
    ]


def inventory(*, live_url: str) -> dict:
    profile = load_profile()
    online = dict(profile.get("online") or {})
    online.pop("password", None)
    online["password_set"] = bool((profile.get("online") or {}).get("password"))
    live_path = sqlite_path_from_url(live_url)
    local_path = local_sqlite_path()
    data_dir = data_root()
    files, disk = data_files(live_url)
    seed = seed_db_path()
    if seed and data_dir.resolve() not in seed.resolve().parents and seed.resolve() != data_dir.resolve():
        files.append(_file_info("seed", "Bundled seed database", "bundled", seed))
        files.sort(key=lambda row: int(row.get("size_bytes") or 0), reverse=True)

    from .database import engine

    dialect = engine.dialect.name
    try:
        sections = _table_sections(engine)
    except Exception:
        sections = []

    mode = "env" if env_overrides_url() else (profile.get("mode") or "local")
    return {
        "mode": mode,
        "dialect": dialect,
        "url_display": mask_url(live_url),
        "data_directory": str(data_dir),
        "local_sqlite_path": str(local_path),
        "env_locked": env_overrides_url(),
        "online": online,
        "files": files,
        "disk": disk,
        "sections": sections,
        "can_download": True,
    }


def allowed_reveal_paths(live_url: str) -> set[Path]:
    out: set[Path] = set()
    for item in inventory(live_url=live_url)["files"]:
        try:
            out.add(Path(item["path"]).resolve())
        except OSError:
            continue
    return out


def reveal_path(path: Path) -> None:
    target = path if path.exists() else path.parent
    if not target.exists():
        raise FileNotFoundError(str(path))
    if os.name == "nt":
        if path.is_file():
            os.startfile(path.parent)  # noqa: S606
        else:
            os.startfile(target)  # noqa: S606
        return
    import subprocess

    subprocess.Popen(["xdg-open", str(target)])


def snapshot_sqlite_file(src: Path, dest: Path) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    src_conn = sqlite3.connect(str(src))
    dest_conn = sqlite3.connect(str(dest))
    try:
        src_conn.backup(dest_conn)
    finally:
        dest_conn.close()
        src_conn.close()
    return dest


def export_engine_to_sqlite(src_engine: Engine, dest: Path) -> Path:
    """Copy every table from the live engine into a portable SQLite file."""
    from .database import Base

    if dest.exists():
        dest.unlink()
    dest_engine = create_engine(f"sqlite:///{dest.as_posix()}", connect_args={"check_same_thread": False})
    try:
        Base.metadata.create_all(bind=dest_engine)
        _copy_all_tables(src_engine, dest_engine)
    finally:
        dest_engine.dispose()
    return dest


def make_download_file(live_url: str) -> tuple[Path, str, bool]:
    """Returns (path, filename, delete_after)."""
    stamp = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
    filename = f"pvc_arvand_{stamp}.db"
    src = sqlite_path_from_url(live_url)
    if src and src.is_file():
        dest = Path(tempfile.mkdtemp(prefix="pvc-db-")) / filename
        snapshot_sqlite_file(src, dest)
        return dest, filename, True
    dest = Path(tempfile.mkdtemp(prefix="pvc-db-")) / filename
    from .database import engine

    export_engine_to_sqlite(engine, dest)
    return dest, filename, True


def _copy_all_tables(src_engine: Engine, dest_engine: Engine) -> dict:
    from .access_archive import META_TABLE, SQLITE_PREFIX
    from .database import Base

    Base.metadata.create_all(bind=dest_engine)
    copied = 0
    skipped = 0
    dest_inspector = inspect(dest_engine)
    dest_tables = set(dest_inspector.get_table_names())
    src_inspector = inspect(src_engine)
    src_tables = set(src_inspector.get_table_names())

    with src_engine.connect() as src, dest_engine.begin() as dest:
        for table in Base.metadata.sorted_tables:
            if table.name not in src_tables:
                skipped += 1
                continue
            rows = [dict(row) for row in src.execute(table.select()).mappings()]
            dest.execute(table.delete())
            if rows:
                dest.execute(table.insert(), rows)
            copied += len(rows)

        archive_tables = [name for name in src_tables if name.startswith(SQLITE_PREFIX) or name == META_TABLE]
        for name in archive_tables:
            _copy_raw_table(src, dest, dest_engine, name, dest_tables)
            dest_tables.add(name)

    _reset_postgres_sequences(dest_engine)
    return {"rows": copied, "skipped_tables": skipped}


def _copy_raw_table(src_conn, dest_conn, dest_engine: Engine, name: str, dest_tables: set[str]) -> None:
    quoted = '"' + name.replace('"', '""') + '"'
    rows = src_conn.execute(text(f"SELECT * FROM {quoted}")).mappings().all()
    columns = list(rows[0].keys()) if rows else [col["name"] for col in inspect(src_conn).get_columns(name)]
    if name not in dest_tables:
        dialect = dest_engine.dialect.name
        pk = (
            "_rowid INTEGER GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY"
            if dialect == "postgresql" and "_rowid" in columns
            else None
        )
        col_sql = []
        for col in columns:
            if pk and col == "_rowid":
                col_sql.append(pk)
            else:
                col_sql.append(f'"{col.replace(chr(34), chr(34)*2)}" TEXT')
        dest_conn.execute(text(f"CREATE TABLE IF NOT EXISTS {quoted} ({', '.join(col_sql)})"))
    dest_conn.execute(text(f"DELETE FROM {quoted}"))
    if not rows:
        return
    col_list = ", ".join('"' + c.replace('"', '""') + '"' for c in columns)
    placeholders = ", ".join(f":c{i}" for i in range(len(columns)))
    payload = [{f"c{i}": row.get(col) for i, col in enumerate(columns)} for row in rows]
    dest_conn.execute(text(f"INSERT INTO {quoted} ({col_list}) VALUES ({placeholders})"), payload)


def _reset_postgres_sequences(engine: Engine) -> None:
    if engine.dialect.name != "postgresql":
        return
    inspector = inspect(engine)
    with engine.begin() as conn:
        for table in inspector.get_table_names():
            pk = inspector.get_pk_constraint(table).get("constrained_columns") or []
            if len(pk) != 1:
                continue
            col = pk[0]
            col_type = str(next((c["type"] for c in inspector.get_columns(table) if c["name"] == col), ""))
            if "INT" not in col_type.upper():
                continue
            qtable = table.replace('"', '""')
            qcol = col.replace('"', '""')
            conn.execute(
                text(
                    f"""
                    SELECT setval(
                        pg_get_serial_sequence('"{qtable}"', '{qcol}'),
                        COALESCE((SELECT MAX("{qcol}") FROM "{qtable}"), 1),
                        true
                    )
                    """
                )
            )


def apply_switch(payload: dict, *, live_url: str) -> dict:
    if env_overrides_url():
        raise RuntimeError("DATABASE_URL is set in the environment, so the connection cannot be changed here.")
    mode = (payload.get("mode") or "local").strip().lower()
    if mode not in {"local", "online"}:
        raise ValueError("Mode must be local or online.")
    copy_data = bool(payload.get("copy_data"))
    online = {
        "kind": (payload.get("kind") or "postgresql").strip().lower(),
        "host": (payload.get("host") or "").strip(),
        "port": int(payload.get("port") or 5432),
        "database": (payload.get("database") or "").strip(),
        "username": (payload.get("username") or "").strip(),
        "sqlite_path": (payload.get("sqlite_path") or "").strip(),
        "url": (payload.get("url") or "").strip(),
    }
    existing = load_profile().get("online") or {}
    password = payload.get("password")
    if password in (None, "") and existing.get("password"):
        online["password"] = existing["password"]
    elif password:
        online["password"] = password

    if mode == "online":
        target_url = build_url(online)
        test_url(target_url)
    else:
        target_url = default_local_url()
        Path(local_sqlite_path()).parent.mkdir(parents=True, exist_ok=True)

    copied = None
    if copy_data and target_url != live_url:
        from .database import engine

        dest_engine = create_engine(target_url, pool_pre_ping=True, connect_args=_connect_args(target_url))
        try:
            copied = _copy_all_tables(engine, dest_engine)
        finally:
            dest_engine.dispose()
    elif mode == "online":
        dest_engine = create_engine(target_url, pool_pre_ping=True, connect_args=_connect_args(target_url))
        try:
            from .database import Base

            Base.metadata.create_all(bind=dest_engine)
        finally:
            dest_engine.dispose()

    profile = save_profile({"mode": mode, "online": online if mode == "online" else existing})
    return {
        "ok": True,
        "mode": profile["mode"],
        "url_display": mask_url(target_url),
        "restart_required": True,
        "copied": copied,
    }
