"""Settings import for the official position workbooks, with a progress job the page can poll."""
from __future__ import annotations

import threading
import uuid

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from sqlalchemy.orm import Session

from ..auth import get_current_user
from ..database import SessionLocal, get_db
from ..launch_import import clear_old_flows, import_launch_workbook, slot_catalog
from ..models import User

router = APIRouter(prefix="/launch-import", tags=["launch-import"])

_lock = threading.Lock()
_import_lock = threading.Lock()
_jobs: dict[str, dict] = {}


def _start(label: str) -> dict:
    job = {"id": uuid.uuid4().hex, "state": "running", "label": label, "done": 0, "total": 1, "result": None, "error": None}
    with _lock:
        _jobs[job["id"]] = job
        if len(_jobs) > 40:
            for old in list(_jobs)[:-40]:
                _jobs.pop(old, None)
    return job


def _touch(job: dict, label: str, done: int, total: int) -> None:
    with _lock:
        job["label"] = label
        job["done"] = done
        job["total"] = max(total, 1)


def _public(job: dict) -> dict:
    with _lock:
        return {
            "id": job["id"],
            "state": job["state"],
            "label": job["label"],
            "done": job["done"],
            "total": job["total"],
            "result": job["result"],
            "error": job["error"],
        }


@router.get("/slots")
def launch_slots(_user: User = Depends(get_current_user)):
    return {"slots": slot_catalog()}


@router.get("/jobs/{job_id}")
def launch_job(job_id: str, _user: User = Depends(get_current_user)):
    job = _jobs.get(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="این کار پیدا نشد")
    return _public(job)


@router.post("/clear-flows")
def launch_clear_flows(_user: User = Depends(get_current_user)):
    job = _start("clear")

    def run() -> None:
        try:
            tables = clear_old_flows(lambda label, done, total: _touch(job, label, done, total))
            with _lock:
                job["result"] = {"ok": True, "tables": tables, "removed": sum(int(row["removed"]) for row in tables)}
                job["state"] = "done"
                job["done"] = job["total"]
        except Exception as exc:
            with _lock:
                job["state"] = "error"
                job["error"] = str(exc)

    threading.Thread(target=run, name="launch-clear", daemon=True).start()
    return {"job_id": job["id"]}


@router.post("/{slot}")
async def launch_import(
    slot: str,
    file: UploadFile = File(...),
    dry_run: bool = Query(False),
    _db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    content = await file.read()
    filename = file.filename or ""
    job = _start(filename or slot)

    def run() -> None:
        if not _import_lock.acquire(blocking=False):
            with _lock:
                job["state"] = "error"
                job["error"] = "یک بارگذاری دیگر هنوز تمام نشده. صبر کنید تا نوار پایین صفحه تمام شود."
            return
        db = SessionLocal()
        try:
            result = import_launch_workbook(
                db,
                slot,
                filename,
                content,
                user_name=user.username,
                dry_run=dry_run,
                progress=lambda label, done, total: _touch(job, str(label), int(done), int(total)),
            )
            with _lock:
                job["result"] = result
                job["state"] = "done"
                job["done"] = job["total"]
                if result.get("error"):
                    job["error"] = result.get("error")
        except Exception as exc:
            db.rollback()
            with _lock:
                job["state"] = "error"
                job["error"] = str(exc)
        finally:
            db.close()
            _import_lock.release()

    threading.Thread(target=run, name=f"launch-{slot}", daemon=True).start()
    return {"job_id": job["id"]}
