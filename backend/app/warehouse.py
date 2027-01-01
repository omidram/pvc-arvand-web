"""Live anode/cathode warehouse.

Stock is not a separate table. Each serial is classified from the latest
assembly installation plus maintenance, recoating and coating-check rows, so a
save in any of those forms shows up here on the next read.
"""
from __future__ import annotations

import re
from collections import defaultdict, namedtuple
from datetime import date, datetime
from io import BytesIO

from openpyxl import load_workbook
from sqlalchemy import event, func, inspect, or_
from sqlalchemy.orm import Session

from . import models
from .calculations import ShutdownWindows, element_dol, serial_dol, shutdowns_affecting

BUCKETS = ("on_rack", "out_repair", "pending", "ok", "not_ok")


def compact_nr(value) -> str:
    if value is None:
        return ""
    return "".join(str(value).split()).upper()


def compact_eq(column, value):
    key = compact_nr(value)
    if not key:
        return None
    return func.upper(func.replace(column, " ", "")) == key


def _as_date(value):
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return None


def _iso(value) -> str | None:
    day = _as_date(value)
    return day.isoformat() if day else None


def load_shutdown_windows(db: Session) -> list[tuple]:
    """Shutdown rows for this request. Reused so days-on-line does not read the table again."""
    hit = db.info.get("pvc_shutdowns")
    if hit is None:
        rows = rows_of(db, models.Shutdown)
        hit = ShutdownWindows((row.plant_part, row.shutdown_time, row.startup_time) for row in rows if row.shutdown_time)
        db.info["pvc_shutdowns"] = hit
    return hit


_RECORD_TYPES: dict[type, type] = {}


def _record_type(model) -> type:
    """A plain read-only row with the model's columns, compared by identity like an ORM object."""
    kind = _RECORD_TYPES.get(model)
    if kind is None:
        base = namedtuple(f"{model.__name__}Row", [attr.key for attr in inspect(model).column_attrs])
        methods = {"__slots__": (), "__eq__": object.__eq__, "__ne__": object.__ne__, "__hash__": object.__hash__}
        kind = _RECORD_TYPES[model] = type(base.__name__, (base,), methods)
    return kind


def rows_of(db: Session, model) -> list:
    """Full table for this request, for reading only.

    Plain rows instead of ORM objects: building tens of thousands of objects took a third of the dashboard.
    To change a row, query it through the session.
    """
    box = db.info.setdefault("pvc_rows", {})
    name = model.__tablename__
    if name not in box or db.new or db.dirty or db.deleted:
        kind = _record_type(model)
        query = db.query(*[getattr(model, field) for field in kind._fields])
        # The ORM skips a row without a primary key; keep the same list.
        query = query.filter(or_(*[column.isnot(None) for column in inspect(model).primary_key]))
        box[name] = [kind._make(row) for row in query.all()]
    return box[name]


@event.listens_for(Session, "after_flush")
@event.listens_for(Session, "after_commit")
@event.listens_for(Session, "after_rollback")
def _forget_rows(session, *_args) -> None:
    """Saved changes must show up in the next read of the same session."""
    session.info.pop("pvc_rows", None)


@event.listens_for(Session, "do_orm_execute")
def _forget_rows_on_bulk(state) -> None:
    if state.is_insert or state.is_update or state.is_delete:
        state.session.info.pop("pvc_rows", None)


def dol_for_element(el, windows=None) -> int | None:
    return element_dol(el, shutdowns=shutdowns_affecting(windows or [], getattr(el, "electrolyzer", None)))


def _stamp(day: date) -> datetime:
    return datetime.combine(day, datetime.min.time())


def _fold(text: str | None) -> str:
    return (text or "").replace("ي", "ی").replace("ك", "ک").replace("ة", "ه")


def load_compact_index(db: Session, model, field: str) -> dict[str, str]:
    index: dict[str, str] = {}
    column = getattr(model, field)
    for (nr,) in db.query(column).all():
        key = compact_nr(nr)
        if key and key not in index:
            index[key] = nr
    return index


def _session_has_serial(db: Session, model, field: str, key: str):
    """Pending or loaded row with this compact serial (SQL would miss unflushed inserts)."""
    for obj in list(db.new) + list(db.dirty):
        if isinstance(obj, model) and compact_nr(getattr(obj, field, None)) == key:
            return obj
    return None


def ensure_indexed(db: Session, model, field: str, raw, index: dict[str, str] | None, extra: dict | None = None) -> int:
    """Create a master row when this serial is not already in the catalog. Does not overwrite details."""
    text = (raw or "").strip()
    if not text or text.upper() in {"*", "-", "—", "―", "XXXXX"}:
        return 0
    key = compact_nr(text)
    if not key:
        return 0
    if index is not None and key in index:
        return 0
    pending = _session_has_serial(db, model, field, key)
    if pending is not None:
        if index is not None:
            index[key] = getattr(pending, field)
        return 0
    column = getattr(model, field)
    hit = db.query(model).filter(func.replace(func.upper(column), " ", "") == key).first()
    if hit:
        if index is not None:
            index[key] = getattr(hit, field)
        return 0
    from .serial_codes import tidy

    stored = str(tidy(text) if field in {"anode_nr", "cathode_nr"} else text)[:50]
    kwargs = {field: stored}
    if extra:
        for name, value in extra.items():
            if value:
                kwargs[name] = str(value)[:100]
    db.add(model(**kwargs))
    if index is not None:
        index[key] = stored
    return 1


def _sent_out(text: str | None) -> bool:
    folded = _fold(text)
    # "ارسال به" is sent out to a contractor. "ارسالی از" is where the part came from.
    return "ارسال به" in folded or "sent to" in folded.lower()


def _damaged(kind: str, text: str | None) -> bool:
    folded = _fold(text)
    if not folded.strip():
        return False
    low = folded.lower()
    if ("ولتاژ" in folded or "ولتاز" in folded) and "بالا" in folded:
        return True
    if any(token in folded for token in ("نشتی", "برآمدگی", "معیوب")):
        return True
    if "not ok" in low or "notok" in low:
        return True
    hole = "سوراخ" in folded or "hole" in low
    if not hole:
        return False
    membrane = "ممبر" in folded or "membrane" in low
    anode = "آند" in folded or "anode" in low
    cathode = "کاتد" in folded or "cathode" in low
    if membrane and not anode and not cathode:
        return False
    if kind == "anode":
        if anode:
            return True
        if cathode:
            return False
        return True
    if cathode:
        return True
    if anode:
        return False
    return True


def _verdict(text: str | None) -> str | None:
    low = _fold(text).lower()
    if "not ok" in low or "notok" in low:
        return "not_ok"
    if re.search(r"\bok\b", low):
        return "ok"
    return None


def _life_key(el: models.Element):
    return (
        _as_date(el.assembly_date) or _as_date(el.commissioning_date) or date.min,
        _as_date(el.commissioning_date) or date.min,
        el.id or 0,
    )


def _grouped(rows, field: str) -> dict[str, list]:
    grouped: dict[str, list] = defaultdict(list)
    for row in rows:
        key = compact_nr(getattr(row, field))
        if key:
            grouped[key].append(row)
    return grouped


def _open_job(records, after: date | None):
    found = []
    for rec in records:
        dispatch = _as_date(getattr(rec, "dispatch_date", None))
        returned = _as_date(getattr(rec, "return_date", None))
        if dispatch and not returned and (after is None or dispatch >= after):
            found.append(rec)
    if not found:
        return None
    return max(found, key=lambda rec: (_as_date(rec.dispatch_date) or date.min, rec.id or 0))


def _returned_job(records, after: date | None):
    found = []
    for rec in records:
        returned = _as_date(getattr(rec, "return_date", None))
        if returned and (after is None or returned >= after):
            found.append(rec)
    if not found:
        return None
    return max(found, key=lambda rec: (_as_date(rec.return_date) or date.min, rec.id or 0))


def _verdict_check(checks, after: date | None):
    best = None
    best_key = None
    for check in checks:
        day = _as_date(check.check_date)
        if after and (day is None or day < after):
            continue
        verdict = _verdict(check.remarks)
        if not verdict:
            continue
        key = (day or date.min, check.id or 0)
        if best is None or key >= best_key:
            best = check
            best_key = key
    return best


def _segregation_bucket(rows, after: date | None) -> str | None:
    relevant = []
    for row in rows:
        day = _as_date(row.inspection_date) or _as_date(row.disassemble_date)
        if after and day and day < after:
            continue
        relevant.append(row)
    if not relevant:
        return None
    latest = max(relevant, key=lambda row: (_as_date(row.inspection_date) or date.min, row.id or 0))
    text = _fold(f"{latest.decision or ''} {latest.problems or ''} {latest.segregation or ''}")
    low = text.lower()
    if "not ok" in low or "اسقاط" in text or "معیوب" in text:
        return "not_ok"
    if "ارسال" in text:
        return "out_repair"
    if re.search(r"\bok\b", low):
        return "ok"
    # Element Workflow: the decision itself (reusable / rate off / coating or mechanical problem)
    from .segregation_flow import classify_row

    outcome = classify_row(latest)["outcome"]
    if outcome == "reusable":
        return "ok"
    if outcome in ("rate_off", "coating_problem", "mechanical_problem"):
        return "not_ok"
    return None


_KIND = {
    "anode": {
        "field": "anode_nr",
        "catalog": models.Anode,
        "maintenance": models.AnodeMaintenance,
        "recoating": models.AnodeRecoating,
        "check": models.AnodeCoatingCheck,
    },
    "cathode": {
        "field": "cathode_nr",
        "catalog": models.Cathode,
        "maintenance": models.CathodeMaintenance,
        "recoating": models.CathodeRecoating,
        "check": models.CathodeCoatingCheck,
    },
}


def _classify(kind: str, latest, maintenance, recoating, checks, segs, catalog) -> tuple[str, str, object | None, object | None]:
    after = _as_date(latest.disassembly_date) if latest is not None else None
    mounted = latest is not None and after is None and (
        latest.electrolyzer or latest.commissioning_date or latest.assembly_date
    )
    if mounted:
        return "on_rack", "in_service", None, None

    open_maint = _open_job(maintenance, after)
    open_coat = _open_job(recoating, after)
    if open_maint or open_coat:
        chosen = open_maint or open_coat
        if open_maint and open_coat:
            chosen = max(
                (open_maint, open_coat),
                key=lambda rec: (_as_date(rec.dispatch_date) or date.min, rec.id or 0),
            )
        reason = "maintenance" if chosen is open_maint else "recoating"
        return "out_repair", reason, chosen, None

    ret_maint = _returned_job(maintenance, after)
    ret_coat = _returned_job(recoating, after)
    returned = None
    if ret_maint or ret_coat:
        returned = max(
            [rec for rec in (ret_maint, ret_coat) if rec],
            key=lambda rec: (_as_date(rec.return_date) or date.min, rec.id or 0),
        )
    verdict_after = _as_date(returned.return_date) if returned is not None else after
    verdict = _verdict_check(checks, verdict_after)
    if verdict is not None:
        return _verdict(verdict.remarks) or "ok", "coating", returned, verdict

    remarks = latest.remarks if latest is not None else None
    if latest is not None and _sent_out(remarks) and returned is None:
        return "out_repair", "remarks", None, None
    if returned is not None:
        return "pending", "returned", returned, None
    seg = _segregation_bucket(segs, after)
    if seg:
        return seg, "segregation", None, None
    if latest is not None and _damaged(kind, remarks):
        return "not_ok", "damage", None, None
    if catalog is not None and _as_date(catalog.decommission_date):
        return "not_ok", "decommission", None, None
    return "ok", "ready", returned, None


WF_OPEN_BUCKET = {
    "await_dispatch": "out_repair",
    "await_return": "out_repair",
    "await_inspection": "pending",
    "await_approval": "pending",
}


def open_coating_requests(db: Session, kind: str) -> dict[str, dict]:
    """compact serial -> the open recoating workflow request that holds the piece."""
    from .workflow_models import WfCoatingBatch, WfCoatingItem, WfCoatingPackage

    rows = (
        db.query(WfCoatingItem.serial, WfCoatingBatch.id, WfCoatingBatch.status, WfCoatingBatch.dispatch_date, WfCoatingBatch.return_date, WfCoatingPackage.code)
        .join(WfCoatingBatch, WfCoatingBatch.id == WfCoatingItem.batch_id)
        .join(WfCoatingPackage, WfCoatingPackage.id == WfCoatingItem.package_id)
        .filter(WfCoatingItem.element_kind == kind, WfCoatingBatch.status.notin_(("completed", "cancelled")))
        .all()
    )
    return {
        compact_nr(serial): {"id": batch_id, "status": status, "dispatch": dispatch, "return": returned, "code": code}
        for serial, batch_id, status, dispatch, returned, code in rows
        if compact_nr(serial)
    }


def _full_board(db: Session, kind: str) -> dict:
    """Classify every serial of one kind. Bucket, search and limit are applied after this."""
    spec = _KIND[kind]
    field = spec["field"]
    wf_open = open_coating_requests(db, kind)
    elements = _grouped(rows_of(db, models.Element), field)
    catalogs = {compact_nr(getattr(row, field)): row for row in rows_of(db, spec["catalog"]) if compact_nr(getattr(row, field))}
    maintenance = _grouped(rows_of(db, spec["maintenance"]), field)
    recoating = _grouped(rows_of(db, spec["recoating"]), field)
    checks = _grouped(rows_of(db, spec["check"]), field)
    segs: dict[str, list] = defaultdict(list)
    for row in rows_of(db, models.ElectrodeSegregation):
        if row.electrode_kind and row.electrode_kind not in {kind, "unknown"}:
            continue
        key = compact_nr(row.serial_nr)
        if key:
            segs[key].append(row)

    keys = set(elements) | set(catalogs) | set(maintenance) | set(recoating) | set(checks)
    counts = {name: 0 for name in BUCKETS}
    windows = load_shutdown_windows(db)
    items = []
    for key in keys:
        lives = elements.get(key) or []
        latest = max(lives, key=_life_key) if lives else None
        catalog = catalogs.get(key)
        bucket_name, reason, repair, coating = _classify(
            kind,
            latest,
            maintenance.get(key) or [],
            recoating.get(key) or [],
            checks.get(key) or [],
            segs.get(key) or [],
            catalog,
        )
        wf = wf_open.get(key)
        if wf and bucket_name != "on_rack" and wf["status"] in WF_OPEN_BUCKET:
            bucket_name = "pending" if wf["status"] == "await_return" and wf["return"] else WF_OPEN_BUCKET[wf["status"]]
            reason, repair, coating = "recoating", None, None
        counts[bucket_name] += 1
        display = None
        if latest is not None:
            display = getattr(latest, field)
        if not display and catalog is not None:
            display = getattr(catalog, field)
        display = (display or key).strip()
        part_shutdowns = shutdowns_affecting(windows, latest.electrolyzer if latest else None)
        last_dol = serial_dol(lives, shutdowns=part_shutdowns)
        dols = [last_dol] if last_dol is not None else []
        coating_text = None
        if coating is not None:
            coating_text = coating.remarks
        elif checks.get(key):
            newest = max(checks[key], key=lambda row: (_as_date(row.check_date) or date.min, row.id or 0))
            coating_text = newest.remarks
        items.append(
            {
                "serial": display,
                "key": key,
                "kind": kind,
                "bucket": bucket_name,
                "reason": reason,
                "electrolyzer": latest.electrolyzer if latest else None,
                "position": latest.position if latest else None,
                "element_nr": latest.element_nr if latest else None,
                "assembly_date": _iso(latest.assembly_date) if latest else None,
                "commissioning_date": _iso(latest.commissioning_date) if latest else None,
                "disassembly_date": _iso(latest.disassembly_date) if latest else None,
                "last_dol": last_dol,
                "total_dol": sum(dols) if dols else None,
                "runs": len(lives),
                "remarks": latest.remarks if latest else None,
                "repair": reason if reason in {"maintenance", "recoating", "returned"} else None,
                "repair_dispatch": _iso(wf["dispatch"]) if wf and wf["dispatch"] else (_iso(getattr(repair, "dispatch_date", None)) if repair is not None else None),
                "repair_return": _iso(wf["return"]) if wf and wf["return"] else (_iso(getattr(repair, "return_date", None)) if repair is not None else None),
                "coating": coating_text,
                "manufacturer": catalog.manufacturer if catalog is not None else None,
                "wf_id": wf["id"] if wf else None,
                "wf_code": wf["code"] if wf else None,
                "wf_status": wf["status"] if wf else None,
            }
        )

    order = {"out_repair": 0, "pending": 1, "not_ok": 2, "ok": 3, "on_rack": 4}
    items.sort(key=lambda item: (order.get(item["bucket"], 9), item["serial"]))
    return {
        "kind": kind,
        "counts": {**counts, "total": sum(counts.values())},
        "items": items,
    }


def build_board(db: Session, kind: str, bucket: str | None = None, q: str | None = None, limit: int = 2500) -> dict:
    from .element_dashboard import cached_full_board  # late: element_dashboard imports this module

    full = cached_full_board(db, kind)
    items = list(full["items"])
    if bucket == "warehouse":
        items = [item for item in items if item["bucket"] != "on_rack"]
    elif bucket and bucket != "all":
        items = [item for item in items if item["bucket"] == bucket]
    if q:
        needle = q.strip().lower()
        compact_needle = compact_nr(q)
        items = [
            item
            for item in items
            if (compact_needle and compact_needle in item["key"])
            or needle in (item["serial"] or "").lower()
            or needle in (item["remarks"] or "").lower()
            or needle in (item["electrolyzer"] or "").lower()
            or needle in (item["element_nr"] or "").lower()
            or needle in (item["coating"] or "").lower()
            or needle in (item["wf_code"] or "").lower()
        ]
    truncated = len(items) > limit
    return {
        "kind": kind,
        "counts": full["counts"],
        "items": items[:limit],
        "truncated": truncated,
    }


def _rows_for(db: Session, model, field: str, serial: str):
    key = compact_nr(serial)
    column = getattr(model, field)
    return db.query(model).filter(func.replace(func.upper(column), " ", "") == key).all()


def _close_open(rows, day: date) -> int:
    closed = 0
    for row in rows:
        if _as_date(getattr(row, "dispatch_date", None)) and not _as_date(getattr(row, "return_date", None)):
            row.return_date = _stamp(day)
            closed += 1
    return closed


_MOVE_EVENT = {
    "dispatch_maintenance": ("maintenance_dispatch", "Sent for maintenance (Live board)"),
    "return": ("board_return", "Returned to the warehouse (Live board)"),
    "ok": ("qc_ok", "Marked OK (Live board)"),
    "not_ok": ("qc_not_ok", "Marked NOT OK (Live board)"),
}


def _mounted(db: Session, field: str, serial: str) -> models.Element | None:
    lives = _rows_for(db, models.Element, field, serial)
    latest = max(lives, key=_life_key) if lives else None
    if latest is not None and _as_date(latest.disassembly_date) is None and (
        latest.electrolyzer or latest.commissioning_date or latest.assembly_date
    ):
        return latest
    return None


def apply_move(db: Session, kind: str, serial: str, action: str, when: date | None, note: str | None, user: models.User | None = None) -> dict:
    spec = _KIND.get(kind)
    if spec is None:
        raise ValueError("kind must be anode or cathode")
    actions = {"dispatch_maintenance", "dispatch_recoating", "return", "ok", "not_ok"}
    if action not in actions:
        raise ValueError("unknown warehouse action")
    stored = (serial or "").strip()[:50]
    if not stored:
        raise ValueError("serial is required")
    day = when or date.today()
    field = spec["field"]
    note_text = (note or "").strip() or None
    if action in ("dispatch_maintenance", "dispatch_recoating"):
        on_rack = _mounted(db, field, stored)
        if on_rack is not None:
            where = f"{on_rack.electrolyzer or ''}-{on_rack.position or ''}".strip("-")
            raise ValueError(f"{stored} is still mounted ({where}). Disassemble it in Assembly Data first.")
    wf = open_coating_requests(db, kind).get(compact_nr(stored))
    if action == "dispatch_recoating":
        from .routers.workflow import coating_from_board

        if wf:
            return {"ok": True, "already": True, "serial": stored, "action": action, "wf_id": wf["id"], "wf_code": wf["code"], "wf_status": wf["status"]}
        if user is None:
            raise ValueError("user is required")
        return {"ok": True, "serial": stored, "action": action, **coating_from_board(db, kind, stored, user, note_text)}
    if wf and wf["status"] not in ("await_company", "await_indent", "await_dispatch"):
        raise ValueError(f"{stored} is in recoating request {wf['code']}. Continue it from the Workflow cartable.")

    ensure_indexed(db, spec["catalog"], field, stored, None)
    maintenance = _rows_for(db, spec["maintenance"], field, stored)
    recoating = _rows_for(db, spec["recoating"], field, stored)

    if action == "dispatch_maintenance":
        if _open_job(maintenance, None):
            return {"ok": True, "already": True, "serial": stored, "action": action}
        db.add(
            spec["maintenance"](
                **{
                    field: stored,
                    "date": _stamp(day),
                    "finding": note_text or "ارسال برای تعمیر",
                    "action": "تعمیر",
                    "dispatch_date": _stamp(day),
                }
            )
        )
    elif action == "return":
        closed = _close_open(maintenance, day) + _close_open(recoating, day)
        if closed == 0:
            db.add(
                spec["maintenance"](
                    **{
                        field: stored,
                        "date": _stamp(day),
                        "finding": note_text or "بازگشت به انبار",
                        "action": "بازگشت",
                        "dispatch_date": _stamp(day),
                        "return_date": _stamp(day),
                    }
                )
            )
    else:
        _close_open(maintenance, day)
        _close_open(recoating, day)
        lives = _rows_for(db, models.Element, field, stored)
        latest = max(lives, key=_life_key) if lives else None
        dol = None
        if latest is not None:
            dol = serial_dol(lives, shutdowns=shutdowns_affecting(load_shutdown_windows(db), latest.electrolyzer))
        label = "OK" if action == "ok" else "NOT OK"
        remarks = f"{label} — {note_text}" if note_text else label
        inspector = None
        if user is not None:
            inspector = ((getattr(user, "full_name", None) or getattr(user, "username", None) or "") or "").strip()[:100] or None
        payload = {field: stored, "check_date": _stamp(day), "remarks": remarks, "inspector": inspector}
        if kind == "anode":
            payload["dol_days"] = dol
        db.add(spec["check"](**payload))

    from .warehouse_lifecycle import log_event, upsert_state

    event_type, title = _MOVE_EVENT[action]
    if not wf and action != "dispatch_maintenance":
        upsert_state(db, kind, stored, lifecycle_status="in_plant", qc_result={"ok": "ok", "not_ok": "not_ok"}.get(action))
    log_event(db, kind, stored, event_type, day, f"{title}{f' — {note_text}' if note_text else ''}", ref_kind="board")
    db.commit()
    return {"ok": True, "serial": stored, "action": action, "date": day.isoformat()}


def _match_serial(index: dict[str, list], token) -> str | None:
    key = compact_nr(token)
    if not key:
        return None
    if key in index and index[key]:
        return key
    hits = [name for name in index if name.endswith(key) and len(name) > len(key)]
    if len(hits) == 1:
        return hits[0]
    return None


def import_contractor_repairs(db: Session, content: bytes) -> int:
    """The contractor sheet (Anode / Cathode / EL / P) becomes recoating rows."""
    wb = load_workbook(BytesIO(content), data_only=True, read_only=True)
    created = 0
    try:
        anode_index = _grouped(db.query(models.Element).filter(models.Element.anode_nr.isnot(None)).all(), "anode_nr")
        cathode_index = _grouped(db.query(models.Element).filter(models.Element.cathode_nr.isnot(None)).all(), "cathode_nr")
        for name in wb.sheetnames:
            rows = [list(row) for row in wb[name].iter_rows(values_only=True)]
            if not rows:
                continue
            header = [compact_nr(cell) for cell in rows[0][:4]]
            if header[:2] != ["ANODE", "CATHODE"] or "EL" not in header:
                continue
            manufacturer = str(name).strip()[:100] or None
            for row in rows[1:]:
                if not row or row[0] in (None, ""):
                    continue
                anode_token = row[0]
                cathode_token = row[1] if len(row) > 1 else None
                electrolyzer = str(row[2]).strip() if len(row) > 2 and row[2] not in (None, "") else None
                position = str(row[3]).strip() if len(row) > 3 and row[3] not in (None, "") else None
                if isinstance(position, str) and position.endswith(".0"):
                    position = position[:-2]
                created += _add_contractor(
                    db, "anode", anode_token, anode_index, manufacturer, electrolyzer, position
                )
                created += _add_contractor(
                    db, "cathode", cathode_token, cathode_index, manufacturer, electrolyzer, position
                )
    finally:
        wb.close()
    if created:
        db.commit()
    return created


def _add_contractor(db: Session, kind: str, token, index: dict[str, list], manufacturer, electrolyzer, position) -> int:
    if token in (None, ""):
        return 0
    spec = _KIND[kind]
    field = spec["field"]
    matched = _match_serial(index, token)
    lives = index.get(matched) or [] if matched else []
    latest = max(lives, key=_life_key) if lives else None
    if electrolyzer and position and lives:
        exact = [
            el
            for el in lives
            if compact_nr(el.electrolyzer) == compact_nr(electrolyzer) and str(el.position or "").strip() == str(position).strip()
        ]
        if exact:
            latest = max(exact, key=_life_key)
    serial = getattr(latest, field) if latest is not None else str(token).strip()[:50]
    if not serial:
        return 0
    ensure_indexed(db, spec["catalog"], field, serial, None)
    existing = _rows_for(db, spec["recoating"], field, serial)
    if any((row.manufacturer or "").strip() == (manufacturer or "") for row in existing):
        return 0
    on_rack = latest is not None and latest.disassembly_date is None
    dispatch = None
    returned = None
    if latest is not None:
        dispatch = _as_date(latest.disassembly_date) or _as_date(latest.assembly_date)
        if on_rack:
            returned = _as_date(latest.commissioning_date) or dispatch
    remarks = " ".join(part for part in (f"EL {electrolyzer}" if electrolyzer else "", f"P {position}" if position else "") if part)
    db.add(
        spec["recoating"](
            **{
                field: str(serial).strip()[:50],
                "dispatch_date": _stamp(dispatch) if dispatch else None,
                "return_date": _stamp(returned) if returned else None,
                "manufacturer": manufacturer,
                "remarks": remarks or "ارسال برای بازپوشش",
            }
        )
    )
    return 1
