"""Live resources of the computer running the plant program."""

from __future__ import annotations

import time
from datetime import datetime, timedelta

from fastapi import APIRouter, Depends
from sqlalchemy import func, text
from sqlalchemy.orm import Session

from .. import models
from ..auth import get_current_user
from ..database import get_db
from ..request_pace import summary as pace_summary
from ..system_resources import snapshot

router = APIRouter(prefix="/system", tags=["system"])


@router.get("/resources")
def system_resources(_user=Depends(get_current_user)):
    return snapshot()


def _db_probe(db: Session) -> tuple[float, float | None]:
    """Time one indexed read. A lock or a slow disk shows up here."""
    started = time.perf_counter()
    db.execute(text("SELECT id FROM elements ORDER BY id DESC LIMIT 1"))
    elapsed = (time.perf_counter() - started) * 1000
    size = None
    try:
        from ..database import _sqlite_file

        path = _sqlite_file()
        if path is not None and path.is_file():
            size = path.stat().st_size / (1024**3)
    except Exception:
        size = None
    return elapsed, size


@router.get("/speed")
def system_speed(db: Session = Depends(get_db), _user=Depends(get_current_user)):
    """One sample the requirements page uses to explain a slow program."""
    started = time.perf_counter()
    db_ms, db_gb = _db_probe(db)
    cutoff = datetime.now() - timedelta(minutes=3)
    online = (
        db.query(func.count(models.User.id))
        .filter(models.User.is_active.is_(True), models.User.last_seen_at.isnot(None), models.User.last_seen_at >= cutoff)
        .scalar()
        or 0
    )
    pace = pace_summary()
    machine = snapshot()
    return {
        "server_ms": round((time.perf_counter() - started) * 1000),
        "db_ms": round(db_ms),
        "db_gb": round(db_gb, 2) if db_gb is not None else None,
        "online_users": int(online),
        "api_samples": pace["count"],
        "api_median_ms": pace["median_ms"],
        "api_slow_ms": pace["slow_ms"],
        **machine,
    }
