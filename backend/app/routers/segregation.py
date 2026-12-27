"""Electrode segregation / TAFKIK workshop decisions."""
from datetime import date, datetime

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import or_
from sqlalchemy.orm import Session

from .. import models, schemas
from ..database import get_db
from ..excel_import import import_excel_bytes, read_xlsx
from ..import_jobs import spawn_import
from ..auth import require_admin
from ..export_utils import ExportFilters, build_export_meta, export_pdf, export_xlsx, rows_to_dicts
from ..plant_import import parse_tafkik_excel
from ..segregation_enrich import (
    apply_enrichment_to_row,
    build_latest_element_index,
    disassembly_monitoring,
    enrich_segregation_fields,
)
from ..relations_sync import MASTERS, find_master, link_serial
from ..segregation_flow import classify_row
from ..warehouse import compact_eq, compact_nr

router = APIRouter(prefix="/electrode-segregations", tags=["segregation"])


def _publish() -> None:
    """Segregation moves a piece into stock or the coating queue. Boards must see that at once."""
    from ..element_dashboard import clear_cache

    clear_cache()

EXPORT_FIELDS = [k for k in schemas.ElectrodeSegregationRead.model_fields if not k.startswith("flow_")]

_SEG_FIELD_NAMES = set(schemas.ElectrodeSegregationBase.model_fields.keys())


def _parse_iso_date(value: str | date | None) -> date | None:
    if value is None or value == "":
        return None
    if isinstance(value, date) and not isinstance(value, datetime):
        return value
    if isinstance(value, datetime):
        return value.date()
    text = str(value)
    try:
        return date.fromisoformat(text[:10])
    except ValueError:
        try:
            return datetime.fromisoformat(text).date()
        except ValueError:
            return None


_SEG_FLOAT_FIELDS = ("decommission_voltage", "decommission_ka", "decommission_temp")
_SEG_DATE_FIELDS = ("install_date", "decommission_date", "disassemble_date", "inspection_date")


def _safe_float(value) -> float | None:
    return schemas.loose_float(value)


def _safe_read(obj: models.ElectrodeSegregation) -> schemas.ElectrodeSegregationRead:
    """Serialize one row even if imported data holds junk (text in number cells, odd dates).

    A single bad row used to fail response validation for the whole list, which the browser
    only reports as "Network Error" (a 500 carries no CORS headers).
    """
    data: dict = {"id": obj.id}
    for key in _SEG_FIELD_NAMES:
        value = getattr(obj, key, None)
        if key in _SEG_FLOAT_FIELDS:
            value = _safe_float(value)
        elif key in _SEG_DATE_FIELDS:
            value = _parse_iso_date(value)
        elif value is not None and not isinstance(value, str):
            value = str(value)
        data[key] = value
    if not data.get("serial_nr"):
        data["serial_nr"] = ""
    flow = classify_row(obj)
    data["flow_outcome"] = flow["outcome"]
    data["flow_destination"] = flow["destination"]
    data["flow_vendor"] = flow["vendor"]
    return schemas.ElectrodeSegregationRead.model_validate(data)


def _row_kwargs(fields: dict) -> dict:
    out = {}
    for key in _SEG_FIELD_NAMES:
        if key not in fields:
            continue
        value = fields[key]
        if key.endswith("_date"):
            out[key] = _parse_iso_date(value)
        elif key in _SEG_FLOAT_FIELDS:
            out[key] = _safe_float(value)
        else:
            out[key] = value
    return out


def _list_rows(
    db: Session,
    q: str | None = None,
    electrode_kind: str | None = None,
    skip: int = 0,
    limit: int = 500,
):
    query = db.query(models.ElectrodeSegregation)
    if q:
        like = f"%{q}%"
        clauses = [
            models.ElectrodeSegregation.serial_nr.ilike(like),
            models.ElectrodeSegregation.company.ilike(like),
            models.ElectrodeSegregation.decision.ilike(like),
            models.ElectrodeSegregation.segregation.ilike(like),
            models.ElectrodeSegregation.problems.ilike(like),
            models.ElectrodeSegregation.pair_serial_nr.ilike(like),
            models.ElectrodeSegregation.inspection_form_serial.ilike(like),
        ]
        match = compact_eq(models.ElectrodeSegregation.serial_nr, q)
        if match is not None:
            clauses.append(match)
        query = query.filter(or_(*clauses))
    if electrode_kind:
        query = query.filter(models.ElectrodeSegregation.electrode_kind == electrode_kind)
    return (
        query.order_by(models.ElectrodeSegregation.id.desc())
        .offset(skip)
        .limit(limit)
        .all()
    )


@router.get("", response_model=list[schemas.ElectrodeSegregationRead])
def list_segregations(
    q: str | None = Query(default=None),
    electrode_kind: str | None = None,
    skip: int = 0,
    limit: int = Query(default=500, le=20000),
    db: Session = Depends(get_db),
):
    return [_safe_read(r) for r in _list_rows(db, q, electrode_kind, skip, limit)]


@router.get("/export.meta", include_in_schema=False)
def export_meta_route():
    return build_export_meta(EXPORT_FIELDS)


@router.get("/export.xlsx", include_in_schema=False)
def export_xlsx_route(
    q: str | None = None,
    electrode_kind: str | None = None,
    filters: ExportFilters = Depends(),
    db: Session = Depends(get_db),
):
    items = _list_rows(db, q=q, electrode_kind=electrode_kind, limit=20000)
    rows = rows_to_dicts(items, EXPORT_FIELDS)
    rows, fields = filters.apply(rows, EXPORT_FIELDS)
    return export_xlsx(rows, fields, "electrode-segregations")


@router.get("/export.pdf", include_in_schema=False)
def export_pdf_route(
    q: str | None = None,
    electrode_kind: str | None = None,
    filters: ExportFilters = Depends(),
    db: Session = Depends(get_db),
):
    items = _list_rows(db, q=q, electrode_kind=electrode_kind, limit=2000)
    rows = rows_to_dicts(items, EXPORT_FIELDS)
    rows, fields = filters.apply(rows, EXPORT_FIELDS)
    return export_pdf(rows, fields, "electrode-segregations")


@router.post("/import.xlsx", include_in_schema=False)
async def import_segregations(_admin=Depends(require_admin), file: UploadFile = File(...)):
    content = await read_xlsx(file)
    filename = file.filename
    who = _admin.username
    return spawn_import(
        lambda db, progress: import_excel_bytes(
            db,
            models.ElectrodeSegregation,
            schemas.ElectrodeSegregationBase,
            content,
            pk_field="id",
            progress=progress,
            file_key="electrode-segregations",
            file_name=filename,
            uploaded_by=who,
        )
    )


@router.post("/enrich-from-assembly")
def enrich_from_assembly(
    _admin=Depends(require_admin),
    limit: int = Query(default=20000, le=50000),
    db: Session = Depends(get_db),
):
    """Backfill company/dates/pair/monitoring from Assembly + AriaORMS. Keeps existing service_life."""
    index = build_latest_element_index(db)
    rows = (
        db.query(models.ElectrodeSegregation)
        .order_by(models.ElectrodeSegregation.id.asc())
        .limit(limit)
        .all()
    )
    updated = 0
    for i, row in enumerate(rows, start=1):
        if apply_enrichment_to_row(db, row, element_index=index):
            updated += 1
        if i % 200 == 0:
            db.flush()
    db.commit()
    _publish()
    return {"checked": len(rows), "updated": updated}


@router.get("/from-assembly")
def from_assembly(
    serial_nr: str = Query(..., min_length=1),
    preserve_service_life: str | None = None,
    db: Session = Depends(get_db),
):
    """Live form fill: Assembly + inspection + AriaORMS fields for one serial."""
    serial = serial_nr.strip()
    if not serial:
        raise HTTPException(status_code=400, detail="serial_nr required")
    fields = enrich_segregation_fields(
        db,
        serial_nr=serial,
        preserve_service_life=preserve_service_life or None,
    )
    # JSON-friendly dates
    out = {}
    for key, value in fields.items():
        if hasattr(value, "isoformat"):
            out[key] = value.isoformat()
        else:
            out[key] = value
    return out


def apply_tafkik_records(db: Session, records: list[dict], *, commit: bool = True) -> dict:
    """Write TAFKIK rows and tie each serial to Assembly Data and the anode/cathode master.

    The workshop company column stays as written. It is not replaced by the coating name.
    """
    anode_keys = {compact_nr(nr) for (nr,) in db.query(models.Anode.anode_nr).all() if nr}
    cathode_keys = {compact_nr(nr) for (nr,) in db.query(models.Cathode.cathode_nr).all() if nr}
    element_index = build_latest_element_index(db)
    created = 0
    for item in records:
        kind = item.get("electrode_kind")
        if not kind or kind == "unknown":
            key = compact_nr(item.get("serial_nr"))
            if key in anode_keys and key not in cathode_keys:
                kind = "anode"
            elif key in cathode_keys and key not in anode_keys:
                kind = "cathode"
        fields = enrich_segregation_fields(
            db,
            serial_nr=item["serial_nr"],
            electrode_kind=kind,
            preserve_service_life=item.get("service_life") or None,
            excel_values=item,
            element_index=element_index,
        )
        if item.get("company"):
            fields["company"] = item["company"]
        else:
            fields.pop("company", None)
        linked_kind = (fields.get("electrode_kind") or "").lower()
        if linked_kind in ("anode", "cathode"):
            fields["serial_nr"] = link_serial(db, linked_kind, fields.get("serial_nr"))
            if linked_kind == "anode":
                anode_keys.add(compact_nr(fields["serial_nr"]))
            else:
                cathode_keys.add(compact_nr(fields["serial_nr"]))
        if fields.get("pair_serial_nr") and linked_kind in ("anode", "cathode"):
            pair_kind = "cathode" if linked_kind == "anode" else "anode"
            fields["pair_serial_nr"] = link_serial(db, pair_kind, fields["pair_serial_nr"])
        db.add(models.ElectrodeSegregation(**_row_kwargs(fields)))
        created += 1
        if created % 500 == 0:
            db.flush()
    if commit and created:
        db.commit()
        _publish()
    elif created:
        db.flush()
    return {"imported_rows": created}


@router.post("/import-tafkik-excel")
async def import_tafkik_excel(
    _admin=Depends(require_admin),
    file: UploadFile = File(...),
    sheet: str | None = None,
):
    """Import TAFKIK segregation workbook (workshop warranty / recoating decisions)."""
    content = await file.read()
    parsed = parse_tafkik_excel(content, sheet=sheet)

    def work(db: Session, progress):
        records = parsed.get("records") or []
        total = len(records)
        if progress:
            progress(0, total)
        result = apply_tafkik_records(db, records, commit=True)
        if progress:
            progress(total, total)
        result["sheet"] = parsed.get("sheet")
        result["preview"] = records[:3]
        return result

    return spawn_import(work)


class SegregationEnsure(BaseModel):
    serial_nr: str = Field(min_length=1)
    electrode_kind: str | None = None
    element_nr: str | None = None
    electrolyzer: str | None = None
    position: str | None = None
    on: date | None = None


def _monitoring_fields(db: Session, body: SegregationEnsure) -> dict:
    """Latest cell voltage, kA and temperature from AriaORMS for this piece."""
    found = disassembly_monitoring(
        db,
        element_nr=body.element_nr,
        electrolyzer=body.electrolyzer,
        position=body.position,
        on=body.on or date.today(),
    )
    if found or body.on is None:
        return found
    return disassembly_monitoring(
        db,
        element_nr=body.element_nr,
        electrolyzer=body.electrolyzer,
        position=body.position,
        on=date.today(),
    )


@router.post("/ensure", response_model=schemas.ElectrodeSegregationRead)
def ensure_segregation(body: SegregationEnsure, db: Session = Depends(get_db)):
    """Open TAFKIK for a serial: keep its row, or create one and fill the latest ORMS voltage, kA and temperature."""
    serial = body.serial_nr.strip()
    if not serial:
        raise HTTPException(status_code=400, detail="serial_nr required")
    kind = (body.electrode_kind or "").strip().lower() or None
    match = compact_eq(models.ElectrodeSegregation.serial_nr, serial)
    existing = None
    if match is not None:
        existing = (
            db.query(models.ElectrodeSegregation)
            .filter(match)
            .order_by(models.ElectrodeSegregation.id.desc())
            .first()
        )
    # A new disassembly must not reopen and overwrite the previous TAFKIK of the same serial.
    if existing is not None and body.on is not None:
        row_day = existing.disassemble_date or existing.decommission_date
        if row_day is not None and row_day < body.on:
            existing = None
    fields = enrich_segregation_fields(db, serial_nr=serial, electrode_kind=kind)
    fields.update(_monitoring_fields(db, body))
    if kind:
        fields["electrode_kind"] = kind
    fields["serial_nr"] = serial
    if existing is None:
        obj = models.ElectrodeSegregation(**_row_kwargs(fields))
        _link_master(db, obj)
        db.add(obj)
        db.commit()
        _publish()
        db.refresh(obj)
        return _safe_read(obj)
    changed = False
    for key in _SEG_FLOAT_FIELDS:
        stored = getattr(existing, key)
        fresh = fields.get(key)
        # 0 kA is the shutdown reading, not the last running current.
        if fresh is not None and (stored is None or (key == "decommission_ka" and stored == 0 and fresh > 0)):
            setattr(existing, key, fresh)
            changed = True
    remarks = existing.remarks or ""
    if "Process: —" in remarks and (existing.decision or "").strip() == "coating problem" and (existing.warranty or "").strip() in ("تحت گارانتی", "بدون گارانتی"):
        existing.decision = None
        existing.coating_quality = None
        existing.segregation = None
        existing.warranty = None
        changed = True
    if changed:
        db.commit()
        _publish()
        db.refresh(existing)
    return _safe_read(existing)


@router.get("/{item_id}", response_model=schemas.ElectrodeSegregationRead)
def get_segregation(item_id: int, db: Session = Depends(get_db)):
    obj = db.query(models.ElectrodeSegregation).filter(models.ElectrodeSegregation.id == item_id).first()
    if not obj:
        raise HTTPException(status_code=404, detail="Not found")
    return _safe_read(obj)


def _link_master(db: Session, obj: models.ElectrodeSegregation) -> None:
    """Store the serial with the anode / cathode master's spelling (adding the master when it is new)."""
    kind = (obj.electrode_kind or "").lower()
    if kind in ("anode", "cathode"):
        obj.serial_nr = link_serial(db, kind, obj.serial_nr)
        return
    # Unknown kind: take the spelling of whichever master already has this number.
    for guess in ("anode", "cathode"):
        hit = find_master(db, guess, obj.serial_nr)
        if hit is not None:
            obj.serial_nr = getattr(hit, MASTERS[guess][1])
            obj.electrode_kind = obj.electrode_kind or guess
            return


def _require_grade(obj: models.ElectrodeSegregation) -> None:
    """A reusable electrode must carry a coating grade (good or medium). "Not graded" is not allowed for reuse."""
    from ..segregation_flow import classify

    info = classify(
        obj.decision,
        obj.warranty,
        obj.coating_quality,
        " ".join(part for part in (obj.segregation, obj.problems) if part),
        obj.company,
    )
    if info.get("outcome") == "reusable" and info.get("quality") not in ("good", "medium"):
        raise HTTPException(status_code=400, detail="Choose the coating quality (good or medium) - a reusable electrode must be graded")


@router.post("", response_model=schemas.ElectrodeSegregationRead, status_code=201)
def create_segregation(payload: schemas.ElectrodeSegregationBase, db: Session = Depends(get_db)):
    data = payload.model_dump()
    fields = enrich_segregation_fields(
        db,
        serial_nr=data["serial_nr"],
        electrode_kind=data.get("electrode_kind"),
        preserve_service_life=data.get("service_life"),
        excel_values=data,
    )
    # Manual payload wins for explicitly set non-null values.
    for key, value in data.items():
        if value is not None:
            fields[key] = value
    if not data.get("service_life") and fields.get("service_life"):
        pass  # keep calculated
    obj = models.ElectrodeSegregation(**_row_kwargs(fields))
    _require_grade(obj)
    _link_master(db, obj)
    db.add(obj)
    from ..electrode_lifecycle import warn_failed_under_warranty

    alert = warn_failed_under_warranty(db, obj)
    db.commit()
    _publish()
    db.refresh(obj)
    obj.warranty_alert = alert
    return obj


@router.put("/{item_id}", response_model=schemas.ElectrodeSegregationRead)
def update_segregation(item_id: int, payload: schemas.ElectrodeSegregationBase, db: Session = Depends(get_db)):
    obj = db.query(models.ElectrodeSegregation).filter(models.ElectrodeSegregation.id == item_id).first()
    if not obj:
        raise HTTPException(status_code=404, detail="Not found")
    changes = payload.model_dump(exclude_unset=True)
    for key, value in changes.items():
        setattr(obj, key, value)
    if {"decision", "coating_quality", "segregation", "warranty"} & set(changes):
        _require_grade(obj)
    _link_master(db, obj)
    from ..electrode_lifecycle import warn_failed_under_warranty

    alert = warn_failed_under_warranty(db, obj)
    db.commit()
    _publish()
    db.refresh(obj)
    obj.warranty_alert = alert
    return obj


@router.delete("/{item_id}", status_code=204)
def delete_segregation(item_id: int, db: Session = Depends(get_db)):
    obj = db.query(models.ElectrodeSegregation).filter(models.ElectrodeSegregation.id == item_id).first()
    if not obj:
        raise HTTPException(status_code=404, detail="Not found")
    db.delete(obj)
    db.commit()
    _publish()
    return None
