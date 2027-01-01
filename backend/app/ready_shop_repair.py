"""One pass for the ready-in-shop elements that were saved twice.

9167 was removed completely and is built again. The other numbers keep the
Assembly Data row that has a group, drop the copy that has none, and keep a
single assemble request in the ready-in-shop step.
"""
from __future__ import annotations

import logging
from datetime import date, datetime

from sqlalchemy import func
from sqlalchemy.orm import Session

from . import models
from .assembly_integrity import is_open
from .bluestar_pieces import detach_element
from .warehouse import compact_nr
from .workflow_models import WfAssembleRequest, WfEvent

logger = logging.getLogger("uvicorn.error")

ASSEMBLY_DAY = date(2026, 12, 2)  # 11 Azar 1405
RECREATE = {
    "9167": {
        "anode_nr": "UA34246",
        "cathode_nr": "UC36392",
        "membrane_type": "2050",
        "membrane_nr": "10368",
    }
}
DEDUPE = ("9168", "9169", "9170", "9174", "9182", "9183", "9184")
CLOSED = ("completed", "cancelled")


def _now() -> datetime:
    return datetime.utcnow()


def _rows(db: Session, number: str) -> list[models.Element]:
    key = compact_nr(number)
    if not key:
        return []
    return (
        db.query(models.Element)
        .filter(func.upper(func.replace(models.Element.element_nr, " ", "")) == key)
        .order_by(models.Element.id.asc())
        .all()
    )


def _open_assembles(rows: list[WfAssembleRequest], number: str) -> list[WfAssembleRequest]:
    key = compact_nr(number)
    return [row for row in rows if compact_nr(row.element_nr) == key]


def _mark_ready(states: list[models.ElementShopState], element_nr: str) -> bool:
    key = compact_nr(element_nr)
    row = next((item for item in states if compact_nr(item.element_nr) == key), None)
    if row is None:
        return True
    if row.stage == "ready":
        return False
    row.stage = "ready"
    row.note = row.note or "Ready in shop"
    row.updated_by = "repair"
    row.updated_at = _now()
    return True


def _event(db: Session, request: WfAssembleRequest, action: str, before: str | None, note: str) -> None:
    db.add(
        WfEvent(
            flow="assemble",
            record_id=request.id,
            action=action,
            from_status=before,
            to_status=request.status,
            actor_name="Ready in shop",
            note=note,
            created_at=_now(),
        )
    )


def _next_code(db: Session) -> tuple[str, int]:
    seq = int(db.query(func.max(WfAssembleRequest.seq)).scalar() or 0) + 1
    return f"AS-{date.today():%Y%m%d}-{seq:04d}", seq


def _activate(db: Session, element: models.Element, opens: list[WfAssembleRequest], states: list[models.ElementShopState]) -> bool:
    """One ready-in-shop request on this row. A second open request is closed."""
    if element.commissioning_date or element.disassembly_date or element.decommissioning_date:
        return False
    if str(element.electrolyzer or "").strip():
        return False
    mine = _open_assembles(opens, element.element_nr or "")
    keep = next((row for row in mine if row.status == "await_position"), None) or (mine[0] if mine else None)
    changed = False
    if keep is None:
        code, seq = _next_code(db)
        keep = WfAssembleRequest(
            code=code,
            seq=seq,
            status="await_position",
            element_nr=(element.element_nr or "")[:50],
            element_id=element.id,
            anode_nr=(element.anode_nr or "")[:50],
            cathode_nr=(element.cathode_nr or "")[:50],
            membrane_nr=(element.membrane_nr or None),
            membrane_type=(element.membrane_type or None),
            assembly_date=element.assembly_date,
            created_by_name="Ready in shop",
            created_at=_now(),
            updated_at=_now(),
            last_note="Ready in shop",
        )
        db.add(keep)
        db.flush()
        opens.append(keep)
        _event(db, keep, "created", None, "Opened on the remaining ready-in-shop element")
        changed = True
    else:
        before = keep.status
        moved = keep.element_id != element.id or (keep.element_nr or "") != (element.element_nr or "")
        keep.element_id = element.id
        keep.element_nr = (element.element_nr or keep.element_nr or "")[:50]
        if keep.assembly_date is None and element.assembly_date is not None:
            keep.assembly_date = element.assembly_date
            changed = True
        if before != "await_position":
            keep.status = "await_position"
            keep.updated_at = _now()
            _event(db, keep, "submit_air", before, "Ready in shop, on the element that has the group")
            changed = True
        elif moved:
            keep.updated_at = _now()
            changed = True
    for extra in mine:
        if extra.id == keep.id:
            continue
        before = extra.status
        extra.status = "cancelled"
        extra.completed_at = _now()
        extra.updated_at = _now()
        extra.last_note = "Duplicate ready-in-shop request. The remaining element keeps the flow."
        _event(db, extra, "cancel", before, extra.last_note)
        changed = True
    if _mark_ready(states, element.element_nr or ""):
        if not any(compact_nr(item.element_nr) == compact_nr(element.element_nr) for item in states):
            row = models.ElementShopState(
                element_nr=(element.element_nr or "")[:50],
                stage="ready",
                note="Ready in shop",
                updated_by="repair",
                updated_at=_now(),
            )
            db.add(row)
            states.append(row)
        changed = True
    return changed


ONCE_KEY = "ready_shop_9167"


def repair_ready_shop(db: Session) -> dict:
    deleted = 0
    created = 0
    changed = False
    # The ready-in-shop rebuild is a single correction. Run again, it would bring 9167 and
    # its request back after the plant has taken the cell apart or cancelled the request.
    if db.get(models.AppOnce, ONCE_KEY) is None:
        if not _rows(db, "9167"):
            changed, created, deleted = _rebuild_ready_shop(db)
        db.add(models.AppOnce(key=ONCE_KEY, note=f"created {created}, removed {deleted}"))
        changed = True
    from .assembly_integrity import (
        close_all_superseded,
        close_stale_open_copies,
        drop_repeated_open_copies,
        merge_repeated_installations,
    )

    merged = merge_repeated_installations(db)
    stale = close_stale_open_copies(db)
    for line in merged + stale:
        logger.warning("Assembly Data repeat: %s", line)
    dropped = drop_repeated_open_copies(db)
    closed = close_all_superseded(db)
    deleted += len(merged) + dropped
    if merged or stale or dropped or closed:
        changed = True
    return {"deleted": deleted, "created": created, "changed": changed, "closed": closed + len(stale)}


def _rebuild_ready_shop(db: Session) -> tuple[bool, int, int]:
    deleted = 0
    created = 0
    changed = False
    opens = db.query(WfAssembleRequest).filter(WfAssembleRequest.status.notin_(CLOSED)).all()
    states = db.query(models.ElementShopState).all()
    for number in DEDUPE:
        rows = _rows(db, number)
        kept = [row for row in rows if str(row.group_nr or "").strip() and is_open(row)]
        if not kept:
            kept = [row for row in rows if str(row.group_nr or "").strip()]
        if not kept:
            continue
        stay = kept[0]
        for row in rows:
            if row.id == stay.id or str(row.group_nr or "").strip():
                continue
            detach_element(db, row.id)
            db.delete(row)
            deleted += 1
        changed = _activate(db, stay, opens, states) or changed
    spec = RECREATE["9167"]
    rows = _rows(db, "9167")
    stay = next((row for row in rows if is_open(row)), None)
    if stay is None:
        stay = models.Element(
            element_nr="9167",
            anode_nr=spec["anode_nr"],
            cathode_nr=spec["cathode_nr"],
            membrane_type=spec["membrane_type"],
            membrane_nr=spec["membrane_nr"],
            assembly_date=ASSEMBLY_DAY,
        )
        db.add(stay)
        db.flush()
        created = 1
    else:
        if not str(stay.anode_nr or "").strip():
            stay.anode_nr = spec["anode_nr"]
            changed = True
        if not str(stay.cathode_nr or "").strip():
            stay.cathode_nr = spec["cathode_nr"]
            changed = True
        if not str(stay.membrane_type or "").strip():
            stay.membrane_type = spec["membrane_type"]
            changed = True
        if not str(stay.membrane_nr or "").strip():
            stay.membrane_nr = spec["membrane_nr"]
            changed = True
        if stay.assembly_date is None:
            stay.assembly_date = ASSEMBLY_DAY
            changed = True
    changed = _activate(db, stay, opens, states) or changed or created > 0
    return changed, created, deleted
