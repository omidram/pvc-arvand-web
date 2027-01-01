"""Relationship integrity for Assembly Data (elements).

Assembly rows are installation records: one row = one set of anode / cathode /
membrane installed in one cell (electrolyzer + position) during one period.
Nothing in the schema enforces that, and imports from Access/Excel leave:

* exact duplicate installations (the same sheet imported twice),
* installations that were never closed although a newer installation took over the
  same cell or the same anode / cathode / membrane - their days-on-line then keep
  counting up to today,
* positions stored with and without zero padding.

``plan_repairs`` only reads; ``apply_repairs`` writes. The same rules are used when
one installation is saved (``close_superseded_by``), so new data stays consistent.
"""
from __future__ import annotations

import re
from collections import defaultdict
from datetime import date, datetime

from sqlalchemy import func
from sqlalchemy.orm import Session

from . import models
from .plant_topology import format_electrolyzer_name, is_bluestar_name
from .calculations import disassembly_day_allowed, life_date_order_error
from .warehouse import compact_nr, dol_for_element, load_shutdown_windows

_NOT_A_PART = re.compile(r"\d")


def _text(value) -> str:
    return re.sub(r"\s+", "", str(value or "")).upper()


def _day(value) -> date | None:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return None


def part_key(value) -> str:
    """Compact serial; placeholders such as 'بدون مشخصات' (no digit) never identify a part."""
    key = _text(value)
    return key if key and _NOT_A_PART.search(key) else ""


def position_int(value) -> int | None:
    text = str(value or "").strip()
    return int(text) if re.fullmatch(r"\d+", text) else None


def cell_key(row: models.Element) -> tuple[str, int] | None:
    electrolyzer = _text(row.electrolyzer)
    position = position_int(row.position)
    if not electrolyzer or not position:
        return None
    return electrolyzer, position


def installed_on(row: models.Element) -> date | None:
    """Day the installation physically started (assembly, else commissioning)."""
    return _day(row.assembly_date) or _day(row.commissioning_date)


def is_open(row: models.Element) -> bool:
    return _day(row.disassembly_date) is None and _day(row.decommissioning_date) is None


def electrolyzer_aliases(name: str | None) -> set[str]:
    """A1 and 1A are the same cell room. Used so occupancy does not scan every installation."""
    raw = _text(name)
    if not raw:
        return set()
    aliases = {raw}
    if len(raw) >= 2 and raw[0].isalpha() and raw[-1] in {"1", "2"}:
        aliases.add(raw[-1] + raw[0])
    if len(raw) >= 2 and raw[0] in {"1", "2"} and raw[1].isalpha():
        aliases.add(raw[1] + raw[0])
    return aliases


def elements_on_electrolyzer(db: Session, electrolyzer: str | None) -> list[models.Element]:
    aliases = electrolyzer_aliases(electrolyzer)
    if not aliases:
        return []
    return (
        db.query(models.Element)
        .filter(func.upper(models.Element.electrolyzer).in_(aliases))
        .all()
    )


def occupant_of_cell(
    db: Session,
    electrolyzer: str | None,
    position: str | None,
    exclude_id: int | None = None,
) -> models.Element | None:
    """The open installation sitting on this electrolyzer/position, if any.

    Switched-off cells (a decommissioning date, including store-in-shop) do not occupy the position.
    """
    probe = models.Element(electrolyzer=electrolyzer, position=None if position is None else str(position).strip())
    target = cell_key(probe)
    if target is None:
        return None
    for row in elements_on_electrolyzer(db, target[0]):
        if exclude_id is not None and row.id == exclude_id:
            continue
        if is_open(row) and cell_key(row) == target:
            return row
    return None


def installation_signature(row: models.Element) -> tuple:
    return (
        _text(row.electrolyzer),
        position_int(row.position),
        _day(row.assembly_date),
        _text(row.anode_nr),
        _text(row.cathode_nr),
    )


_COMPARED = (
    "element_nr", "electrolyzer", "group_nr", "generation", "anode_nr", "cathode_nr",
    "membrane_nr", "membrane_type", "gap_mm", "assembly_date", "commissioning_date",
    "decommissioning_date", "disassembly_date", "dol_days", "decommission_reason", "ispb",
    "anode_coating", "anode_electrode", "anode_shell", "cathode_coating", "cathode_electrode",
    "cathode_shell", "membrane_info", "remarks", "membrane_remark", "anode_remark", "cathode_remark",
)


def _filled(row: models.Element) -> int:
    return sum(1 for name in _COMPARED if str(getattr(row, name) or "").strip())


def _links(row: models.Element) -> list[tuple[str, object]]:
    links: list[tuple[str, object]] = []
    cell = cell_key(row)
    if cell:
        links.append(("cell", cell))
    for kind, value in (("anode", row.anode_nr), ("cathode", row.cathode_nr), ("membrane", row.membrane_nr)):
        key = part_key(value)
        if key:
            links.append((kind, key))
    return links


def bluestar_twin(row: models.Element, other: models.Element) -> bool:
    """The same element number on both L2 and M2 is not a replacement of one by the other."""
    left = format_electrolyzer_name(row.electrolyzer)
    right = format_electrolyzer_name(other.electrolyzer)
    if left == right or not is_bluestar_name(left) or not is_bluestar_name(right):
        return False
    number = compact_nr(row.element_nr)
    return bool(number) and number == compact_nr(other.element_nr)


def superseded_details(rows: list[models.Element], today: date | None = None) -> list[dict]:
    """Open installations a later one replaced, with the day, the link, and who took over.

    The same element number living on both L2 and M2 is not a replacement,
    even when the two rows also share an anode, cathode or membrane number.
    """
    today = today or date.today()
    by_link: dict[tuple[str, object], list[models.Element]] = defaultdict(list)
    for row in rows:
        for link in _links(row):
            by_link[link].append(row)
    found: list[dict] = []
    for row in rows:
        if not is_open(row):
            continue
        start = installed_on(row)
        if start is None:
            continue
        best: tuple[date, str, models.Element] | None = None
        for kind, value in _links(row):
            for other in by_link[(kind, value)]:
                if other is row or bluestar_twin(row, other):
                    continue
                other_start = installed_on(other)
                if other_start and start < other_start <= today and (best is None or other_start < best[0]):
                    best = (other_start, kind, other)
        if best is None:
            continue
        end, kind, other = best
        found.append(
            {
                **_brief(row),
                "close_on": end.isoformat(),
                "because": kind,
                "replaced_by": _brief(other),
            }
        )
    found.sort(key=lambda item: (item["close_on"], compact_nr(item["element_nr"]), item["id"]))
    return found


def superseded_map(rows: list[models.Element], today: date | None = None) -> dict[int, date]:
    """{element id: day it was replaced} for installations still open although replaced."""
    return {item["id"]: date.fromisoformat(item["close_on"]) for item in superseded_details(rows, today)}


def close_superseded_by(db: Session, saved: models.Element) -> int:
    """After saving one installation, close the earlier open ones it replaced."""
    start = installed_on(saved)
    if start is None or start > date.today():
        return 0
    links = _links(saved)
    if not links:
        return 0
    closed = 0
    candidates: dict[int, models.Element] = {}
    for kind, value in links:
        if kind == "cell":
            query = db.query(models.Element).filter(models.Element.electrolyzer.isnot(None))
            rows = [r for r in query.all() if cell_key(r) == value]
        else:
            column = {
                "anode": models.Element.anode_nr,
                "cathode": models.Element.cathode_nr,
                "membrane": models.Element.membrane_nr,
            }[kind]
            rows = db.query(models.Element).filter(func.upper(func.replace(column, " ", "")) == value).all()
        for row in rows:
            candidates[row.id] = row
    for row in candidates.values():
        if row is saved or row.id == saved.id or not is_open(row) or bluestar_twin(row, saved):
            continue
        other_start = installed_on(row)
        if other_start is None or not other_start < start:
            continue
        if not disassembly_day_allowed(row, start):
            continue
        row.disassembly_date = start
        row.dol_days = dol_for_element(row, load_shutdown_windows(db))
        closed += 1
    return closed


def close_all_superseded(db: Session) -> int:
    """Close every replaced-but-open installation (used after bulk imports)."""
    rows = db.query(models.Element).all()
    by_id = {row.id: row for row in rows}
    closed = 0
    for element_id, end in superseded_map(rows).items():
        row = by_id[element_id]
        if not disassembly_day_allowed(row, end):
            continue
        row.disassembly_date = end
        row.dol_days = dol_for_element(row, load_shutdown_windows(db))
        closed += 1
    return closed


def same_build(left: models.Element, right: models.Element) -> bool:
    """The same anode, cathode and assembly day: one build stored twice, not a later life."""
    anode = compact_nr(left.anode_nr)
    cathode = compact_nr(left.cathode_nr)
    if not anode and not cathode:
        return False
    if anode != compact_nr(right.anode_nr) or cathode != compact_nr(right.cathode_nr):
        return False
    left_day = _day(left.assembly_date)
    right_day = _day(right.assembly_date)
    if left_day and right_day and left_day != right_day:
        return False
    return True


def close_same_life_copies(db: Session, el: models.Element, day: date) -> int:
    """A dismantle closes every open copy of that same build, so a leftover row cannot hold the pieces."""
    key = compact_nr(el.element_nr)
    if not key or day is None:
        return 0
    closed = 0
    rows = (
        db.query(models.Element)
        .filter(func.upper(func.replace(models.Element.element_nr, " ", "")) == key)
        .all()
    )
    windows = None
    for other in rows:
        if other.id == el.id or not is_open(other) or bluestar_twin(el, other):
            continue
        if not same_build(el, other):
            continue
        if not disassembly_day_allowed(other, day):
            continue
        if windows is None:
            windows = load_shutdown_windows(db)
        other.disassembly_date = day
        if other.decommissioning_date is None:
            other.decommissioning_date = _day(el.decommissioning_date) or day
        other.dol_days = dol_for_element(other, windows)
        closed += 1
    return closed


def released_by_copy(row: models.Element, closed: list[models.Element]) -> bool:
    """An open copy does not hold its anode and cathode once that same build is already disassembled."""
    if _day(row.disassembly_date) is not None:
        return False
    for other in closed:
        if other.id == row.id or _day(other.disassembly_date) is None:
            continue
        if compact_nr(other.element_nr) != compact_nr(row.element_nr):
            continue
        if same_build(row, other):
            return True
    return False


def drop_repeated_open_copies(db: Session) -> int:
    """Keep one open row when the same build was stored twice under one element number.

    The row that already has a group stays. L2 and M2 may both keep the same Blue Star number.
    """
    from .bluestar_pieces import detach_element
    from .routers.workflow import reassign_open_flows

    buckets: dict[str, list[models.Element]] = defaultdict(list)
    for row in db.query(models.Element).all():
        key = compact_nr(row.element_nr)
        if key and is_open(row):
            buckets[key].append(row)
    removed = 0
    for members in buckets.values():
        if len(members) < 2:
            continue
        unused = list(members)
        while unused:
            seed = unused.pop(0)
            cluster = [seed]
            rest: list[models.Element] = []
            for other in unused:
                if same_build(seed, other) and not bluestar_twin(seed, other):
                    cluster.append(other)
                else:
                    rest.append(other)
            unused = rest
            if len(cluster) < 2:
                continue
            names = {format_electrolyzer_name(row.electrolyzer) for row in cluster}
            if names == {"L2", "M2"}:
                continue
            cluster.sort(key=lambda row: (0 if str(row.group_nr or "").strip() else 1, -_filled(row), row.id or 0))
            stay = cluster[0]
            for extra in cluster[1:]:
                reassign_open_flows(db, extra, stay)
                detach_element(db, extra.id)
                db.delete(extra)
                removed += 1
    if removed:
        db.flush()
    return removed


def find_same_installation(db: Session, probe: models.Element, exclude_id: int | None = None) -> models.Element | None:
    """Another cell still in service with the same installation as ``probe``.

    A decommissioned or disassembled row is history. It must not block a correction
    of that history, and it must not block a new cell on the position it left.
    """
    if not is_open(probe):
        return None
    signature = installation_signature(probe)
    if not signature[0] or signature[1] is None:
        return None
    rows = db.query(models.Element).filter(models.Element.electrolyzer.isnot(None)).all()
    for row in rows:
        if exclude_id is not None and row.id == exclude_id:
            continue
        if not is_open(row):
            continue
        if installation_signature(row) == signature:
            return row
    return None


def _stored_installation(row: models.Element) -> tuple | None:
    """Number, cell, assembly day and parts: the facts two copies of one installation share."""
    number = compact_nr(row.element_nr)
    anode, cathode = compact_nr(row.anode_nr), compact_nr(row.cathode_nr)
    assembled = _day(row.assembly_date) or _day(row.commissioning_date)
    if not number or not (anode or cathode) or not assembled:
        return None
    name = format_electrolyzer_name(row.electrolyzer) or _text(row.electrolyzer)
    position = position_int(row.position)
    return (number, name, position if position is not None else _text(row.position), assembled, anode, cathode)


def _keeper_rank(row: models.Element) -> tuple:
    return (0 if str(row.group_nr or "").strip() else 1, -_filled(row), row.id or 0)


def find_duplicate_groups(rows: list[models.Element]) -> list[list[models.Element]]:
    """One installation stored more than once, the row to keep first.

    The copies may differ in group, coating, remarks or in how far the life has got
    (one already disassembled, the other still commissioned). A cell moved somewhere
    else, or put back on a later day, has another cell or commissioning date and stays.
    """
    buckets: dict[tuple, list[models.Element]] = defaultdict(list)
    for row in rows:
        key = _stored_installation(row)
        if key is not None:
            buckets[key].append(row)
    out: list[list[models.Element]] = []
    for members in buckets.values():
        if len(members) < 2:
            continue
        dated: dict[date, list[models.Element]] = defaultdict(list)
        undated: list[models.Element] = []
        for row in members:
            day = _day(row.commissioning_date)
            (dated[day] if day else undated).append(row)
        clusters = list(dated.values())
        if len(clusters) == 1:
            clusters[0].extend(undated)
        elif not clusters:
            clusters = [undated]
        for cluster in clusters:
            if len(cluster) > 1:
                out.append(sorted(cluster, key=_keeper_rank))
    return out


def find_stored_copy(db: Session, probe: models.Element) -> models.Element | None:
    """A saved row that already records this installation, whether it is still in service or not."""
    key = _stored_installation(probe)
    if key is None:
        return None
    rows = (
        db.query(models.Element)
        .filter(func.upper(func.replace(models.Element.element_nr, " ", "")) == key[0])
        .all()
    )
    day = _day(probe.commissioning_date)
    for row in rows:
        if row is probe or (probe.id is not None and row.id == probe.id):
            continue
        other = _day(row.commissioning_date)
        if _stored_installation(row) == key and (day is None or other is None or day == other):
            return row
    return None


def _absorb(db: Session, stay: models.Element, extra: models.Element, windows=None) -> None:
    """Move everything the extra copy knows onto the row that stays, then remove the copy."""
    from .bluestar_pieces import detach_element
    from .workflow_models import WfAssembleRequest, WfCellRequest, WfInspectionRequest, WfWorkOrder

    changed_life = False
    for name in _COMPARED:
        if name == "dol_days" or str(getattr(stay, name) or "").strip():
            continue
        value = getattr(extra, name)
        if not str(value or "").strip():
            continue
        before = getattr(stay, name)
        setattr(stay, name, value)
        if name.endswith("_date"):
            if life_date_order_error(
                stay.assembly_date, stay.commissioning_date, stay.decommissioning_date, stay.disassembly_date
            ):
                setattr(stay, name, before)
                continue
            changed_life = True
    if changed_life or stay.dol_days is None:
        if changed_life and windows is None:
            windows = load_shutdown_windows(db)
        stay.dol_days = dol_for_element(stay, windows) if changed_life else extra.dol_days
    for model in (WfAssembleRequest, WfCellRequest, WfInspectionRequest, WfWorkOrder):
        db.query(model).filter(model.element_id == extra.id).update(
            {model.element_id: stay.id}, synchronize_session=False
        )
    detach_element(db, extra.id)
    db.delete(extra)


def _where(row: models.Element) -> str:
    cell = "-".join(str(part) for part in (row.electrolyzer, row.position) if part)
    return f"{row.element_nr} {cell or 'shop'}"


def merge_repeated_installations(db: Session) -> list[str]:
    """Fold every second copy of an installation into one row. Returns what was merged."""
    rows = db.query(models.Element).order_by(models.Element.id.asc()).all()
    merged: list[str] = []
    for group in find_duplicate_groups(rows):
        stay = group[0]
        for extra in group[1:]:
            merged.append(f"{_where(stay)}: kept row {stay.id}, merged row {extra.id}")
            _absorb(db, stay, extra)
    if merged:
        db.flush()
    return merged


def close_stale_open_copies(db: Session) -> list[str]:
    """A build already disassembled cannot still be in service on an older row of the same build."""
    builds: dict[tuple, list[models.Element]] = defaultdict(list)
    for row in db.query(models.Element).all():
        number = compact_nr(row.element_nr)
        anode, cathode = compact_nr(row.anode_nr), compact_nr(row.cathode_nr)
        assembled = _day(row.assembly_date) or _day(row.commissioning_date)
        if number and (anode or cathode) and assembled:
            builds[(number, anode, cathode, assembled)].append(row)
    closed: list[str] = []
    windows = None
    for members in builds.values():
        ended = [row for row in members if _day(row.disassembly_date)]
        if not ended:
            continue
        for row in members:
            if not is_open(row):
                continue
            started = _day(row.commissioning_date) or _day(row.assembly_date)
            days = sorted(
                _day(other.disassembly_date)
                for other in ended
                if not bluestar_twin(row, other) and started <= _day(other.disassembly_date)
            )
            if not days or not disassembly_day_allowed(row, days[0]):
                continue
            if windows is None:
                windows = load_shutdown_windows(db)
            row.disassembly_date = days[0]
            row.decommissioning_date = days[0]
            row.dol_days = dol_for_element(row, windows)
            closed.append(f"{_where(row)}: closed row {row.id} on {days[0].isoformat()}")
    if closed:
        db.flush()
    return closed


def _iso(value) -> str | None:
    day = _day(value)
    return day.isoformat() if day else None


def _brief(row: models.Element) -> dict:
    note = (row.remarks or "").strip()
    return {
        "id": row.id,
        "element_nr": row.element_nr,
        "electrolyzer": row.electrolyzer,
        "position": row.position,
        "group_nr": row.group_nr,
        "anode_nr": row.anode_nr,
        "cathode_nr": row.cathode_nr,
        "membrane_nr": row.membrane_nr,
        "membrane_type": row.membrane_type,
        "assembly_date": _iso(row.assembly_date),
        "commissioning_date": _iso(row.commissioning_date),
        "decommissioning_date": _iso(row.decommissioning_date),
        "disassembly_date": _iso(row.disassembly_date),
        "remarks": note[:240] or None,
    }


def open_element_numbers(rows: list[models.Element]) -> list[dict]:
    """The same element number still open on more than one cell. These are listed, not deleted."""
    buckets: dict[str, list[models.Element]] = defaultdict(list)
    for row in rows:
        if not is_open(row):
            continue
        key = compact_nr(row.element_nr)
        if not key:
            continue
        buckets[key].append(row)
    found = []
    for members in buckets.values():
        if len(members) < 2:
            continue
        places = [_brief(row) for row in members]
        names = {format_electrolyzer_name(row.electrolyzer) for row in members}
        cells = {(format_electrolyzer_name(row.electrolyzer), position_int(row.position)) for row in members}
        if names <= {"L2", "M2"} and names == {"L2", "M2"}:
            kind = "bluestar"
        elif len(cells) == 1:
            kind = "same_cell"
        else:
            kind = "other"
        found.append({"element_nr": members[0].element_nr, "kind": kind, "places": places})
    found.sort(key=lambda item: (item["kind"] != "bluestar", compact_nr(item["element_nr"])))
    return found


def plan_repairs(db: Session) -> dict:
    rows = db.query(models.Element).order_by(models.Element.id.asc()).all()
    duplicates = find_duplicate_groups(rows)
    drop_ids = {r.id for group in duplicates for r in group[1:]}
    live = [r for r in rows if r.id not in drop_ids]
    superseded_rows = superseded_details(live)
    superseded = {item["id"]: date.fromisoformat(item["close_on"]) for item in superseded_rows}
    padding_rows = [
        {**_brief(r), "padded": f"{position_int(r.position):03d}"}
        for r in live
        if position_int(r.position) and 1 <= position_int(r.position) <= 168 and str(r.position).strip() != f"{position_int(r.position):03d}"
    ]
    padding = [(item["id"], item["padded"]) for item in padding_rows]
    return {
        "elements": len(rows),
        "duplicates": [[r.id for r in group] for group in duplicates],
        "duplicate_copies": [[_brief(row) for row in group] for group in duplicates],
        "open_twice": open_element_numbers(rows),
        "superseded": {int(k): v for k, v in superseded.items()},
        "superseded_rows": superseded_rows,
        "padding": padding,
        "padding_rows": padding_rows,
    }


def apply_repairs(db: Session, plan: dict | None = None, selection: dict | None = None) -> dict:
    """Repeat until clean, or apply only the ids the user ticked.

    ``selection`` keys are ``duplicate_ids``, ``close_ids`` and ``pad_ids``.
    An empty selection changes nothing. Omitting it still repairs every row the
    plan names (the offline script). L2/M2 twins are never in that plan.
    """
    if selection is not None:
        return _apply_selected(db, selection, plan)
    total = {"duplicates_removed": 0, "installations_closed": 0, "positions_padded": 0}
    for _ in range(5):
        plan = plan or plan_repairs(db)
        if not (plan["duplicates"] or plan["superseded"] or plan["padding"]):
            break
        for key, value in _apply_once(db, plan).items():
            total[key] += value
        plan = None
    return total


def _listed_ids(plan: dict) -> set[int]:
    """Every installation the relations window showed, so a tick can delete that one."""
    listed: set[int] = set()
    for group in plan["duplicates"]:
        listed.update(int(element_id) for element_id in group)
    for group in plan["open_twice"]:
        listed.update(int(place["id"]) for place in group["places"])
    for item in plan["superseded_rows"]:
        listed.add(int(item["id"]))
        replaced = item.get("replaced_by") or {}
        if replaced.get("id") is not None:
            listed.add(int(replaced["id"]))
    return listed


def _apply_selected(db: Session, selection: dict, plan: dict | None = None) -> dict:
    """Delete the ticked installations. Position padding is still only a digit correction."""
    plan = plan or plan_repairs(db)
    listed = _listed_ids(plan)
    wanted: list[int] = []
    for key in ("delete_ids", "duplicate_ids", "close_ids"):
        wanted.extend(int(element_id) for element_id in selection.get(key) or [])
    close_wanted = [int(element_id) for element_id in selection.get("close_ids") or []]
    close_ids = [element_id for element_id in dict.fromkeys(close_wanted) if element_id in {int(item["id"]) for item in plan["superseded_rows"]}]
    delete_ids = [
        element_id
        for element_id in dict.fromkeys(wanted)
        if element_id in listed and element_id not in set(close_ids)
    ]
    pad_on = {item["id"]: item["padded"] for item in plan["padding_rows"]}
    pad_ids = [element_id for element_id in selection.get("pad_ids") or [] if element_id in pad_on]
    if not delete_ids and not pad_ids and not close_ids:
        return {"duplicates_removed": 0, "records_deleted": 0, "installations_closed": 0, "positions_padded": 0, "skipped": []}

    from sqlalchemy.exc import OperationalError

    from .routers.workflow import element_delete_blocked, reassign_open_flows, spare_open_element

    rows = db.query(models.Element).filter(models.Element.id.in_(delete_ids)).all() if delete_ids else []
    by_id = {row.id: row for row in rows}
    copies = {element_id: group for group in plan["duplicates"] for element_id in group}
    skipped: list[str] = []
    removed = 0
    for element_id in delete_ids:
        row = by_id.get(element_id)
        if row is None:
            continue
        # A ticked copy of a row that stays hands its data and requests over first.
        stay_id = next((other for other in copies.get(element_id, []) if other not in delete_ids), None)
        stay = db.get(models.Element, stay_id) if stay_id is not None else None
        if stay is not None:
            _absorb(db, stay, row)
            removed += 1
            continue
        try:
            reason = element_delete_blocked(db, row.element_nr)
        except OperationalError:
            reason = None
        if reason:
            spare = spare_open_element(db, row)
            if spare is None or spare.id in delete_ids:
                if reason not in skipped:
                    skipped.append(reason)
                continue
            reassign_open_flows(db, row, spare)
        db.delete(row)
        removed += 1

    padded = 0
    for element_id in pad_ids:
        row = db.get(models.Element, element_id)
        value = pad_on.get(element_id)
        if row is not None and value and row.position != value:
            row.position = value
            padded += 1
    closed = 0
    close_on = {int(item["id"]): date.fromisoformat(item["close_on"]) for item in plan["superseded_rows"]}
    windows = load_shutdown_windows(db) if close_ids else None
    for element_id in close_ids:
        row = db.get(models.Element, element_id)
        end = close_on.get(element_id)
        if row is None or end is None or not is_open(row):
            continue
        if not disassembly_day_allowed(row, end):
            continue
        row.disassembly_date = end
        row.dol_days = dol_for_element(row, windows)
        closed += 1
    db.commit()
    return {
        "duplicates_removed": removed,
        "records_deleted": removed,
        "installations_closed": closed,
        "positions_padded": padded,
        "skipped": skipped[:8],
    }


def _apply_once(db: Session, plan: dict) -> dict:
    removed = 0
    for group in plan["duplicates"]:
        stay = db.get(models.Element, group[0])
        for element_id in group[1:]:
            extra = db.get(models.Element, element_id)
            if stay is not None and extra is not None:
                _absorb(db, stay, extra)
                removed += 1
    db.flush()

    by_id = {row.id: row for row in db.query(models.Element).all()}
    closed = 0
    for element_id, end in plan["superseded"].items():
        row = by_id.get(element_id)
        if row is None or not is_open(row):
            continue
        if not disassembly_day_allowed(row, end):
            continue
        row.disassembly_date = end
        row.dol_days = dol_for_element(row, load_shutdown_windows(db))
        closed += 1

    padded = 0
    for element_id, value in plan["padding"]:
        row = by_id.get(element_id)
        if row is not None and row.position != value:
            row.position = value
            padded += 1
    db.commit()
    return {"duplicates_removed": removed, "installations_closed": closed, "positions_padded": padded}


def summarize(plan: dict) -> dict:
    return {
        "elements": plan["elements"],
        "duplicate_installations": sum(len(group) - 1 for group in plan["duplicates"]),
        "unclosed_replaced_installations": len(plan["superseded"]),
        "unpadded_positions": len(plan["padding"]),
    }
