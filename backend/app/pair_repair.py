"""One-time cleanup of inspection flows that were opened from unpaired serials.

The waiting-for-segregation launch file wrote an anode beside a cathode that
had not come off the same element. Those open flows, the inspection forms
filled for them, and segregation written about those serials in the last week
are removed. Each serial is then opened again with the partner from Assembly
Data. A serial with no dismantled history is opened alone. The marker on
wf_settings stops a later restart from wiping work done after this repair.
"""
from __future__ import annotations

from datetime import date, timedelta

from sqlalchemy.orm import Session

from . import models
from .pair_history import latest_dismantled, mounted_now, partner_of, resolve_pair
from .warehouse import _as_date, compact_nr
from .workflow_models import WfEvent, WfFile, WfInspectionRequest, WfNotification, WfSettings

CLOSED = ("completed", "cancelled")
WEEK_DAYS = 7


def _settings(db: Session) -> WfSettings:
    row = db.get(WfSettings, 1)
    if row is None:
        row = WfSettings(id=1, sla_hours={}, warn_percent=25)
        db.add(row)
        db.flush()
    return row


def _seg_day(row: models.ElectrodeSegregation) -> date | None:
    return _as_date(row.inspection_date) or _as_date(row.disassemble_date) or _as_date(row.decommission_date)


def _report_day(row: models.InspectionReport) -> date | None:
    return _as_date(row.inspection_date)


def close_ready_inspections(db: Session) -> int:
    """Close an element inspection whose inspector and process have both judged every piece."""
    from .routers.workflow import _System, _finish_if_both

    closed = 0
    actor = _System("Inspection close")
    for row in db.query(WfInspectionRequest).filter(WfInspectionRequest.status.notin_(CLOSED)).all():
        if not compact_nr(row.element_nr):
            continue
        if _finish_if_both(db, row, actor):
            closed += 1
    return closed


def repair_unpaired_inspections(db: Session) -> dict[str, int]:
    stats = {"deleted": 0, "reports": 0, "segregation": 0, "created": 0, "closed": 0, "done": 0}
    settings = _settings(db)
    if int(getattr(settings, "pair_repair_done", 0) or 0):
        stats["closed"] = close_ready_inspections(db)
        return stats

    bare = [
        row
        for row in db.query(WfInspectionRequest).filter(WfInspectionRequest.status.notin_(CLOSED)).all()
        if not compact_nr(row.element_nr)
    ]
    lives = db.query(models.Element).all()
    serials: set[tuple[str, str]] = set()
    codes: set[str] = set()
    report_ids: set[int] = set()
    request_ids: list[int] = []
    for row in bare:
        request_ids.append(row.id)
        if row.code:
            codes.add(row.code)
        if row.report_id:
            report_ids.add(row.report_id)
        if compact_nr(row.anode_nr):
            serials.add(("anode", compact_nr(row.anode_nr)))
        if compact_nr(row.cathode_nr):
            serials.add(("cathode", compact_nr(row.cathode_nr)))

    since = date.today() - timedelta(days=WEEK_DAYS)
    serial_keys = {key for _kind, key in serials}

    if serial_keys:
        for report in db.query(models.InspectionReport).all():
            if report.id in report_ids:
                continue
            if compact_nr(report.element_nr):
                continue
            keys = {
                compact_nr(report.anode_nr),
                compact_nr(report.cathode_nr),
                compact_nr(report.electrode_nr_anode),
                compact_nr(report.electrode_nr_cathode),
            }
            day = _report_day(report)
            if keys & serial_keys and (day is None or day >= since):
                report_ids.add(report.id)

        from .workflow_rollback import rollback_inspection

        for row in bare:
            rollback_inspection(db, row)

        for seg in db.query(models.ElectrodeSegregation).all():
            key = compact_nr(seg.serial_nr)
            if key not in serial_keys:
                continue
            blob = f"{seg.remarks or ''}\n{seg.inspection_form_serial or ''}"
            marked = any(code and code in blob for code in codes)
            day = _seg_day(seg)
            if marked or (day is not None and day >= since):
                db.delete(seg)
                stats["segregation"] += 1

        for report_id in report_ids:
            report = db.get(models.InspectionReport, report_id)
            if report is not None:
                db.delete(report)
                stats["reports"] += 1

        if request_ids:
            db.query(WfEvent).filter(WfEvent.flow == "inspection", WfEvent.record_id.in_(request_ids)).delete(synchronize_session=False)
            db.query(WfFile).filter(WfFile.flow == "inspection", WfFile.record_id.in_(request_ids)).delete(synchronize_session=False)
            db.query(WfNotification).filter(WfNotification.flow == "inspection", WfNotification.record_id.in_(request_ids)).delete(
                synchronize_session=False
            )
        for row in bare:
            db.delete(row)
            stats["deleted"] += 1
        db.flush()

        stats["created"] = _reopen_pairs(db, serials, lives)

    settings.pair_repair_done = 1
    stats["done"] = 1
    stats["closed"] = close_ready_inspections(db)
    return stats


def _reopen_pairs(db: Session, serials: set[tuple[str, str]], lives: list[models.Element]) -> int:
    from .routers.workflow import _System, _new_insp, _open_insp_for

    actor = _System("Pair repair")
    spelled: dict[tuple[str, str], str] = {}
    for kind, key in serials:
        life = latest_dismantled(db, kind, key, lives)
        raw = None
        if life is not None:
            raw = life.anode_nr if kind == "anode" else life.cathode_nr
        spelled[(kind, key)] = (raw or key).strip()

    pairs: dict[tuple[str, str], models.Element | None] = {}
    singles: list[tuple[str, str]] = []
    seen: set[tuple[str, str]] = set()

    def remember(kind: str, key: str) -> None:
        if (kind, key) in seen:
            return
        seen.add((kind, key))
        if mounted_now(db, kind, key, lives):
            return
        life = latest_dismantled(db, kind, key, lives)
        partner = partner_of(life, kind)
        partner_kind = "cathode" if kind == "anode" else "anode"
        if life is None or not partner:
            singles.append((kind, spelled.get((kind, key), key)))
            return
        if mounted_now(db, partner_kind, partner, lives):
            singles.append((kind, spelled.get((kind, key), key)))
            return
        anode = (life.anode_nr or "").strip()
        cathode = (life.cathode_nr or "").strip()
        pair_key = (compact_nr(anode), compact_nr(cathode))
        if not pair_key[0] or not pair_key[1]:
            singles.append((kind, spelled.get((kind, key), key)))
            return
        pairs[pair_key] = life
        seen.add(("anode", pair_key[0]))
        seen.add(("cathode", pair_key[1]))
        spelled.setdefault(("anode", pair_key[0]), (anode or pair_key[0]).strip())
        spelled.setdefault(("cathode", pair_key[1]), (cathode or pair_key[1]).strip())

    for kind, key in sorted(serials):
        remember(kind, key)

    created = 0
    for (anode_key, cathode_key), life in pairs.items():
        anode = spelled.get(("anode", anode_key), anode_key)
        cathode = spelled.get(("cathode", cathode_key), cathode_key)
        if _open_insp_for(db, life.element_nr if life is not None else None, anode, cathode):
            continue
        request = _new_insp(
            db,
            actor,
            "await_request",
            life,
            anode_nr=anode,
            cathode_nr=cathode,
            reason="Waiting for segregation",
            prefix="DS",
        )
        created += 1
        _ = request
    for kind, serial in singles:
        anode = serial if kind == "anode" else None
        cathode = serial if kind == "cathode" else None
        if _open_insp_for(db, None, anode, cathode):
            continue
        found = resolve_pair(db, anode, cathode, lives)
        if found["paired"]:
            continue
        _new_insp(
            db,
            actor,
            "await_request",
            None,
            anode_nr=anode,
            cathode_nr=cathode,
            reason="Waiting for segregation",
            prefix="DS",
        )
        created += 1
    return created
