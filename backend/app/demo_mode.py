"""A second SQLite file for one demo account.

The account file lives beside the plant database, not inside it. Signing in as
that username (or as a user that exists only in the copy) reads and writes the
copy. The plant file is only read, and only while building a new copy.
"""

from __future__ import annotations

import json
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path

from fastapi import HTTPException
from sqlalchemy.orm import sessionmaker

from . import models
from .auth import hash_password, require_password_strength, verify_password
from .config import settings
from .database import DemoDatabaseError, make_engine
from .demo_scope import demo_active
from .paths import data_root

_ACCOUNT = "demo-account.json"
_DB_NAME = "pvc_arvand_demo.db"
_lock = threading.Lock()
_copying = False
_copy_thread: int | None = None
_copy_error: str | None = None
_demo_engine = None
_demo_path: Path | None = None


def demo_db_path() -> Path:
    return data_root() / _DB_NAME


def _account_path() -> Path:
    return data_root() / _ACCOUNT


def live_sqlite_path() -> Path | None:
    url = settings.DATABASE_URL
    if not url.startswith("sqlite"):
        return None
    raw = url.split("sqlite:///", 1)[-1]
    if not raw:
        return None
    return Path(raw)


def _read_account() -> dict:
    path = _account_path()
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def _write_account(data: dict) -> None:
    path = _account_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


# One demo login per plant group. The role name is the built-in access level.
DEMO_GROUPS: list[tuple[str, str]] = [
    ("cellshop", "Cell shop"),
    ("inspection", "Inspector"),
    ("process", "سرپرست فرآیند"),
    ("warehouse", "سرپرست انبار"),
    ("procurement", "سرپرست تدارکات"),
    ("operation", "بهره‌بردار"),
]
_GROUP_KEYS = {key for key, _role in DEMO_GROUPS}
_GROUP_ROLE = dict(DEMO_GROUPS)


def configured_username() -> str:
    return str(_read_account().get("username") or "").strip()


def _saved_names(account: dict | None = None) -> set[str]:
    data = account if account is not None else _read_account()
    names: set[str] = set()
    admin = str(data.get("username") or "").strip()
    if admin:
        names.add(admin.casefold())
    for item in data.get("groups") or []:
        if isinstance(item, dict):
            name = str(item.get("username") or "").strip()
            if name:
                names.add(name.casefold())
    return names


def is_demo_username(username: str) -> bool:
    name = (username or "").strip()
    return bool(name) and name.casefold() in _saved_names()


def copying() -> bool:
    return _copying


def forbid_demo() -> None:
    if demo_active():
        raise HTTPException(status_code=403, detail="This action is not available in the demo database")


def dispose_demo_engine() -> None:
    global _demo_engine, _demo_path
    if _demo_engine is not None:
        _demo_engine.dispose()
    _demo_engine = None
    _demo_path = None


def demo_engine():
    """Engine for the copy. Raises DemoDatabaseError when it cannot be opened."""
    global _demo_engine, _demo_path
    if _copying and threading.get_ident() != _copy_thread:
        raise DemoDatabaseError("Demo database is being replaced. Try again in a moment.")
    path = demo_db_path()
    if not path.is_file() or path.stat().st_size <= 0:
        raise DemoDatabaseError("Demo database has not been created yet.")
    if _demo_engine is not None and _demo_path == path:
        return _demo_engine
    dispose_demo_engine()
    _demo_engine = make_engine(f"sqlite:///{path.as_posix()}")
    _demo_path = path
    return _demo_engine


def _live_names() -> set[str]:
    """Usernames on the plant database. Always the plant file, never the copy."""
    from .database import live_engine

    db = sessionmaker(bind=live_engine)()
    try:
        rows = db.query(models.User.username).all()
        return {str(name).strip().casefold() for (name,) in rows if name}
    finally:
        db.close()


def status() -> dict:
    path = demo_db_path()
    account = _read_account()
    ready = path.is_file() and path.stat().st_size > 0
    return {
        "sqlite": live_sqlite_path() is not None,
        "ready": ready and not _copying,
        "copying": _copying,
        "error": _copy_error,
        "bytes": path.stat().st_size if ready else 0,
        "copied_at": account.get("copied_at"),
        "username": account.get("username") or "",
        "full_name": account.get("full_name") or "",
        "password": account.get("password") or "",
        "has_password": bool(account.get("password_hash")),
        "groups": _group_status(account),
    }


def _group_status(account: dict) -> list[dict]:
    saved = {str(item.get("key")): item for item in (account.get("groups") or []) if isinstance(item, dict)}
    rows = []
    for key, role_name in DEMO_GROUPS:
        item = saved.get(key) or {}
        rows.append(
            {
                "key": key,
                "role": role_name,
                "username": item.get("username") or "",
                "password": item.get("password") or "",
                "full_name": item.get("full_name") or "",
            }
        )
    return rows


def save_user(username: str, password: str, full_name: str | None) -> dict:
    if demo_active():
        raise HTTPException(status_code=403, detail="Demo management is only available from a plant administrator")
    name = (username or "").strip()
    if len(name) < 3 or len(name) > 50 or any(ch.isspace() for ch in name):
        raise HTTPException(status_code=400, detail="Username must be 3–50 characters with no spaces")
    require_password_strength(password, username=name)
    if name.casefold() in _live_names():
        raise HTTPException(status_code=400, detail="This username already belongs to a plant account. Choose another.")
    account = _read_account()
    previous_admin = str(account.get("username") or "").strip()
    others = _saved_names(account)
    others.discard(previous_admin.casefold())
    if name.casefold() in others:
        raise HTTPException(status_code=400, detail="This username is already used by another demo account")
    account["username"] = name
    account["previous_username"] = previous_admin
    account["full_name"] = (full_name or "").strip() or name
    account["password"] = password
    account["password_hash"] = hash_password(password)
    _write_account(account)
    if demo_db_path().is_file():
        _sync_accounts(account)
    return status()


def save_group(key: str, username: str, password: str) -> dict:
    if demo_active():
        raise HTTPException(status_code=403, detail="Demo management is only available from a plant administrator")
    if key not in _GROUP_KEYS:
        raise HTTPException(status_code=404, detail="Unknown demo group")
    name = (username or "").strip()
    if len(name) < 3 or len(name) > 50 or any(ch.isspace() for ch in name):
        raise HTTPException(status_code=400, detail="Username must be 3–50 characters with no spaces")
    require_password_strength(password, username=name)
    if name.casefold() in _live_names():
        raise HTTPException(status_code=400, detail="This username already belongs to a plant account. Choose another.")
    account = _read_account()
    groups = [item for item in (account.get("groups") or []) if isinstance(item, dict)]
    current = next((item for item in groups if item.get("key") == key), None)
    taken = _saved_names(account)
    if current and current.get("username"):
        taken.discard(str(current["username"]).strip().casefold())
    if name.casefold() in taken:
        raise HTTPException(status_code=400, detail="This username is already used by another demo account")
    row = {
        "key": key,
        "username": name,
        "password": password,
        "password_hash": hash_password(password),
        "full_name": name,
        "previous": (current or {}).get("username") or "",
    }
    account["groups"] = [item for item in groups if item.get("key") != key] + [row]
    _write_account(account)
    if demo_db_path().is_file():
        _sync_accounts(account)
    return status()


def remember_password(username: str, password_hash: str, password: str | None = None) -> None:
    """Keep a password change made inside the demo so the next copy restores it."""
    account = _read_account()
    if not account:
        return
    folded = (username or "").strip().casefold()
    if str(account.get("username") or "").strip().casefold() == folded:
        account["password_hash"] = password_hash
        # Plain text is only known when Settings set it; a change inside the demo clears the shown value.
        account["password"] = password if password is not None else ""
        _write_account(account)
        return
    for item in account.get("groups") or []:
        if isinstance(item, dict) and str(item.get("username") or "").strip().casefold() == folded:
            item["password_hash"] = password_hash
            item["password"] = password if password is not None else ""
            _write_account(account)
            return


def delete_database() -> dict:
    if demo_active():
        raise HTTPException(status_code=403, detail="Demo management is only available from a plant administrator")
    if _copying:
        raise HTTPException(status_code=409, detail="The demo database is being copied")
    dispose_demo_engine()
    path = demo_db_path()
    if path.is_file():
        path.unlink()
    return status()


def start_copy() -> dict:
    global _copying, _copy_error, _copy_thread
    if demo_active():
        raise HTTPException(status_code=403, detail="Demo management is only available from a plant administrator")
    if live_sqlite_path() is None:
        raise HTTPException(status_code=400, detail="Demo copy is available only for the SQLite plant database")
    if not _lock.acquire(blocking=False):
        raise HTTPException(status_code=409, detail="The demo database is already being copied")
    _copying = True
    _copy_error = None

    def work() -> None:
        global _copying, _copy_error, _copy_thread
        _copy_thread = threading.get_ident()
        try:
            _copy_file()
            account = _read_account()
            if account.get("username") and account.get("password_hash"):
                _sync_accounts(account)
            account = _read_account()
            account["copied_at"] = datetime.now(timezone.utc).isoformat()
            _write_account(account)
            _copy_error = None
        except Exception as exc:  # noqa: BLE001
            _copy_error = str(exc)[:400]
        finally:
            _copying = False
            _copy_thread = None
            _lock.release()

    threading.Thread(target=work, name="demo-db-copy", daemon=True).start()
    return status()


def _copy_file() -> None:
    src_path = live_sqlite_path()
    if src_path is None or not src_path.is_file():
        raise RuntimeError("Plant database file was not found")
    dispose_demo_engine()
    dest = demo_db_path()
    dest.parent.mkdir(parents=True, exist_ok=True)
    partial = dest.with_suffix(".db.part")
    if partial.exists():
        partial.unlink()
    src = sqlite3.connect(str(src_path), timeout=120)
    try:
        src.execute("PRAGMA query_only=ON")
        dst = sqlite3.connect(str(partial))
        try:
            src.backup(dst)
        finally:
            dst.close()
    finally:
        src.close()
    partial.replace(dest)


def _sync_accounts(account: dict) -> None:
    """Write the demo admin and every group login onto the copy, with that group's access."""
    from .auth import seed_default_roles

    eng = demo_engine()
    db = sessionmaker(bind=eng)()
    try:
        seed_default_roles(db)
        if account.get("username") and account.get("password_hash"):
            _write_login(
                db,
                name=str(account["username"]).strip(),
                full_name=account.get("full_name") or account["username"],
                password_hash=account["password_hash"],
                role="admin",
                role_id=None,
                previous=str(account.get("previous_username") or ""),
            )
        for item in account.get("groups") or []:
            if not isinstance(item, dict) or not item.get("username") or not item.get("password_hash"):
                continue
            role_name = _GROUP_ROLE.get(str(item.get("key")))
            role = db.query(models.AppRole).filter(models.AppRole.name == role_name).first() if role_name else None
            if role is None:
                raise RuntimeError(f"Access level '{role_name}' is missing from the demo database")
            _write_login(
                db,
                name=str(item["username"]).strip(),
                full_name=item.get("full_name") or item["username"],
                password_hash=item["password_hash"],
                role="user",
                role_id=role.id,
                previous=str(item.get("previous") or ""),
            )
        db.commit()
    finally:
        db.close()


def _write_login(db, *, name: str, full_name: str, password_hash: str, role: str, role_id: int | None, previous: str) -> None:
    user = None
    if previous and previous.casefold() != name.casefold():
        user = db.query(models.User).filter(models.User.username.ilike(previous)).first()
    if user is None:
        user = db.query(models.User).filter(models.User.username.ilike(name)).first()
    if user is None:
        user = models.User(
            username=name,
            full_name=full_name,
            password_hash=password_hash,
            role=role,
            role_id=role_id,
            is_active=True,
            auth_source="local",
        )
        db.add(user)
        return
    user.username = name
    user.full_name = full_name
    user.password_hash = password_hash
    user.role = role
    user.role_id = role_id
    user.is_active = True
    user.auth_source = "local"


def authenticate(username: str, password: str):
    """Return id, username, role from the copy, or None when that login is not a demo account."""
    if _copying or not demo_db_path().is_file():
        if is_demo_username(username):
            raise HTTPException(status_code=503, detail="Demo database is not ready")
        return None
    try:
        eng = demo_engine()
    except DemoDatabaseError as exc:
        if is_demo_username(username):
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        return None
    db = sessionmaker(bind=eng)()
    try:
        user = db.query(models.User).filter(models.User.username == username).first()
        if user is None:
            user = db.query(models.User).filter(models.User.username.ilike(username)).first()
        if not user or not user.is_active or not verify_password(password, user.password_hash):
            if is_demo_username(username):
                return False
            return None
        return {"id": user.id, "username": user.username, "role": user.role}
    finally:
        db.close()
