"""Admin-only audit log viewer."""
from datetime import date, datetime
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import BigInteger, Boolean, Date, DateTime, Float, Integer
from sqlalchemy.orm import Query as SAQuery
from sqlalchemy.orm import Session

from .. import models, schemas, workflow_models  # workflow tables must be registered for restore
from ..auth import require_admin
from ..database import Base, get_db
from ..export_utils import ExportFilters, build_export_meta, export_pdf, export_xlsx, rows_to_dicts

router = APIRouter(prefix="/logs", tags=["logs"], dependencies=[Depends(require_admin)])

XLSX_FIELDS = [
    "id",
    "created_at",
    "username",
    "user_role",
    "action",
    "resource",
    "resource_id",
    "summary",
    "success",
    "status_code",
    "method",
    "path",
    "ip_address",
    "changes",
    "before_data",
    "after_data",
]
PDF_FIELDS = [
    "created_at",
    "username",
    "action",
    "resource",
    "resource_id",
    "summary",
    "success",
    "status_code",
    "ip_address",
]


def _filtered_logs(
    db: Session,
    *,
    q: str | None = None,
    action: str | None = None,
    username: str | None = None,
    resource: str | None = None,
    success: bool | None = None,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
) -> SAQuery:
    query = db.query(models.AuditLog)
    if q:
        like = f"%{q.strip()}%"
        query = query.filter(
            (models.AuditLog.username.ilike(like))
            | (models.AuditLog.path.ilike(like))
            | (models.AuditLog.summary.ilike(like))
            | (models.AuditLog.resource.ilike(like))
            | (models.AuditLog.resource_id.ilike(like))
        )
    if action:
        query = query.filter(models.AuditLog.action == action)
    if username:
        query = query.filter(models.AuditLog.username.ilike(username.strip()))
    if resource:
        query = query.filter(models.AuditLog.resource == resource)
    if success is not None:
        query = query.filter(models.AuditLog.success.is_(success))
    if date_from:
        query = query.filter(models.AuditLog.created_at >= date_from)
    if date_to:
        query = query.filter(models.AuditLog.created_at <= date_to)
    return query


@router.get("", response_model=schemas.AuditLogListResponse)
def list_logs(
    q: str | None = Query(default=None, description="Search username, path, summary, resource"),
    action: str | None = None,
    username: str | None = None,
    resource: str | None = None,
    success: bool | None = None,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=1000),
    db: Session = Depends(get_db),
):
    query = _filtered_logs(
        db,
        q=q,
        action=action,
        username=username,
        resource=resource,
        success=success,
        date_from=date_from,
        date_to=date_to,
    )
    filtered = any(value not in (None, "") for value in (q, action, username, resource, success, date_from, date_to))
    if filtered:
        total = query.count()
    else:
        from ..read_cache import get_or_compute

        total = get_or_compute("audit-log-count", 30, lambda: db.query(models.AuditLog.id).count())
    rows = query.order_by(models.AuditLog.id.desc()).offset(skip).limit(limit).all()
    return schemas.AuditLogListResponse(
        total=total,
        items=[schemas.AuditLogRead.model_validate(r) for r in rows],
    )


@router.get("/meta")
def logs_meta(db: Session = Depends(get_db)):
    actions = [
        r[0]
        for r in db.query(models.AuditLog.action).distinct().order_by(models.AuditLog.action).all()
        if r[0]
    ]
    resources = [
        r[0]
        for r in db.query(models.AuditLog.resource).distinct().order_by(models.AuditLog.resource).all()
        if r[0]
    ]
    return {"actions": actions, "resources": resources}


@router.get("/export.meta", include_in_schema=False)
def export_logs_meta():
    return build_export_meta(XLSX_FIELDS)


@router.get("/export.xlsx", include_in_schema=False)
def export_logs_xlsx(
    q: str | None = None,
    action: str | None = None,
    username: str | None = None,
    resource: str | None = None,
    success: bool | None = None,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    filters: ExportFilters = Depends(),
    db: Session = Depends(get_db),
):
    rows = (
        _filtered_logs(
            db,
            q=q,
            action=action,
            username=username,
            resource=resource,
            success=success,
            date_from=date_from,
            date_to=date_to,
        )
        .order_by(models.AuditLog.id.desc())
        .limit(50000)
        .all()
    )
    data = rows_to_dicts(rows, XLSX_FIELDS)
    data, fields = filters.apply(data, XLSX_FIELDS)
    return export_xlsx(data, fields, "audit-logs")


@router.get("/export.pdf", include_in_schema=False)
def export_logs_pdf(
    q: str | None = None,
    action: str | None = None,
    username: str | None = None,
    resource: str | None = None,
    success: bool | None = None,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    db: Session = Depends(get_db),
):
    rows = (
        _filtered_logs(
            db,
            q=q,
            action=action,
            username=username,
            resource=resource,
            success=success,
            date_from=date_from,
            date_to=date_to,
        )
        .order_by(models.AuditLog.id.desc())
        .limit(3000)
        .all()
    )
    return export_pdf(rows_to_dicts(rows, PDF_FIELDS), PDF_FIELDS, "audit-logs")


@router.get("/{log_id}", response_model=schemas.AuditLogRead)
def get_log(log_id: int, db: Session = Depends(get_db)):
    row = db.query(models.AuditLog).filter(models.AuditLog.id == log_id).first()
    if not row:
        raise HTTPException(status_code=404, detail="Log not found")
    return schemas.AuditLogRead.model_validate(row)


_SKIP_RESTORE = {"audit_logs", "users"}
_SECRET_KEYS = {"password", "password_hash", "access_token", "token", "secret"}


def _model_for(table: str):
    # Importing workflow_models registers cell, inspection and work-order tables on Base.
    _ = workflow_models.WfWorkOrder
    for mapper in Base.registry.mappers:
        local = mapper.local_table
        if local is not None and local.name == table:
            return mapper.class_
    return None


def _same(current, logged) -> bool:
    if current == logged:
        return True
    if current is None and logged in (None, ""):
        return True
    shown = current.isoformat() if hasattr(current, "isoformat") else current
    return str(shown) == str(logged)


def _coerce(col, value):
    if isinstance(value, str) and value.startswith("<bytes:"):
        raise HTTPException(409, f"{col.key} holds a file that is not stored in the log")
    if value is None:
        return None
    kind = col.type
    if isinstance(kind, DateTime) and isinstance(value, str):
        return datetime.fromisoformat(value)
    if isinstance(kind, Date) and isinstance(value, str):
        return date.fromisoformat(value[:10])
    if isinstance(kind, Boolean) and isinstance(value, str):
        return value.strip().lower() in {"1", "true", "yes"}
    if isinstance(kind, (Integer, BigInteger)) and isinstance(value, str) and value.strip():
        return int(value)
    if isinstance(kind, Float) and isinstance(value, str) and value.strip():
        return float(value)
    return value


def _pk_values(model, resource_id: str) -> dict:
    cols = list(model.__table__.primary_key.columns)
    parts = str(resource_id).split("|")
    if len(parts) != len(cols):
        raise HTTPException(400, "This log row has no primary key to restore")
    return {col.key: _coerce(col, part) for col, part in zip(cols, parts)}


def _file_still_there(data: dict) -> None:
    raw = data.get("stored_path")
    if not raw or not isinstance(raw, str):
        return
    path = Path(raw)
    if not path.is_file():
        raise HTTPException(409, "The file itself was removed from disk. This restore only puts a field or a row back; the workbook needs its backup.")


@router.post("/{log_id}/restore")
def restore_log(log_id: int, db: Session = Depends(get_db)):
    """Put one updated field back, or recreate one deleted row, from this log entry."""
    row = db.get(models.AuditLog, log_id)
    if row is None:
        raise HTTPException(404, "Log not found")
    if row.action not in ("update", "delete") or not row.resource or not row.resource_id:
        raise HTTPException(400, "Only a changed field or a deleted row can be restored")
    if row.resource in _SKIP_RESTORE:
        raise HTTPException(400, "This table is not restored from the log")
    before = row.before_data if isinstance(row.before_data, dict) else {}
    if before.get("_truncated"):
        raise HTTPException(409, "This log entry was truncated and cannot be restored")
    model = _model_for(row.resource)
    if model is None:
        raise HTTPException(400, f"There is no table named {row.resource}")
    keys = _pk_values(model, row.resource_id)
    current = db.get(model, tuple(keys.values()) if len(keys) > 1 else next(iter(keys.values())))
    columns = {col.key: col for col in model.__table__.columns}
    if row.action == "delete":
        if current is not None:
            raise HTTPException(409, "That row is already in the table")
        _file_still_there(before)
        obj = model()
        for key, value in before.items():
            if key not in columns or key.lower() in _SECRET_KEYS:
                continue
            setattr(obj, key, _coerce(columns[key], value))
        db.add(obj)
        db.commit()
        return {"ok": True, "restored": "row"}
    changes = row.changes if isinstance(row.changes, dict) else {}
    if current is None:
        raise HTTPException(409, "That row is no longer in the table")
    restored: list[str] = []
    skipped: list[str] = []
    for key, change in changes.items():
        if key not in columns or key in keys or key.lower() in _SECRET_KEYS or not isinstance(change, dict):
            continue
        if not _same(getattr(current, key), change.get("new")):
            skipped.append(key)
            continue
        setattr(current, key, _coerce(columns[key], change.get("old")))
        restored.append(key)
    if not restored:
        raise HTTPException(409, "This value was changed again. Open the later log entry and restore that one.")
    db.commit()
    return {"ok": True, "restored": restored, "skipped": skipped}
