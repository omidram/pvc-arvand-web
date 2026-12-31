"""
Live Cell Arrangement board (Access frmAnordnung / qryAnordnung).

Shows every position in an electrolyzer's arrangement blocks with the currently
mounted (non-disassembled) element components — matching Uhde Access behavior.
Selecting a cell loads every related record (assembly, anode, cathode, membrane,
inspections) so it can be edited in place. Voltage readings stay on the voltage pages.
"""
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from .. import models, schemas
from ..auth import get_current_user, require_any_form_access
from ..database import get_db
from .elements import _enrich

router = APIRouter(
    prefix="/arrangement-board",
    tags=["arrangements"],
    dependencies=[Depends(require_any_form_access("settings", "elements"))],
)


def _pos_int(value) -> int | None:
    if value is None:
        return None
    try:
        return int(float(str(value).strip()))
    except (TypeError, ValueError):
        return None


@router.get("")
def arrangement_board(
    electrolyzer: str | None = Query(default=None, description="Electrolyzer Bezeichnung / name"),
    db: Session = Depends(get_db),
):
    """
    Access equivalent of qryAnordnung + Update Display:
    for the selected electrolyzer, list positions (from arrangement start..end)
    and fill with active Montage/element data when present.
    """
    from ..assembly_integrity import electrolyzer_aliases, elements_on_electrolyzer, is_open
    from ..plant_topology import all_electrolyzers, format_electrolyzer_name, is_valid_electrolyzer_name

    # Distinct electrolyzer names from arrangement definitions (and elements as fallback).
    # Never offer placeholder tags like 0 / NO / REJ in the combo.
    names = sorted(
        {
            format_electrolyzer_name(r.name) or (r.name or "").strip()
            for r in db.query(models.ElectrolyzerArrangement).all()
            if is_valid_electrolyzer_name(r.name)
        }
        | {
            format_electrolyzer_name(r.electrolyzer) or (r.electrolyzer or "").strip()
            for r in db.query(models.Element.electrolyzer).distinct().all()
            if is_valid_electrolyzer_name(r.electrolyzer)
        }
        | set(all_electrolyzers())
    )

    selected = (electrolyzer or "").strip() or (names[0] if names else "")
    aliases = {name.upper() for name in electrolyzer_aliases(selected)}
    blocks = (
        db.query(models.ElectrolyzerArrangement)
        .filter(func.upper(models.ElectrolyzerArrangement.name).in_(aliases))
        .order_by(models.ElectrolyzerArrangement.id.asc())
        .all()
        if aliases
        else []
    )

    # Position ranges
    ranges: list[tuple[int, int, models.ElectrolyzerArrangement]] = []
    for block in blocks:
        start = _pos_int(block.start_position)
        end = _pos_int(block.end_position)
        if start is None or end is None:
            continue
        if end < start:
            start, end = end, start
        ranges.append((start, end, block))

    # Mounted cells only. A switched-off element (store in shop) keeps its old position
    # on the installation row, but that position is free for the next element.
    active = [el for el in elements_on_electrolyzer(db, selected) if is_open(el)] if selected else []
    by_pos: dict[int, models.Element] = {}
    for el in active:
        p = _pos_int(el.position)
        if p is None:
            continue
        prev = by_pos.get(p)
        if prev is None or (el.assembly_date or date.min, el.id or 0) > (
            prev.assembly_date or date.min,
            prev.id or 0,
        ):
            by_pos[p] = el

    cells = []
    if ranges:
        for start, end, block in ranges:
            for pos in range(start, end + 1):
                el = by_pos.get(pos)
                cells.append(
                    {
                        "position": pos,
                        "block": block.block,
                        "occupied": el is not None,
                        "element_nr": el.element_nr if el else None,
                        "anode_nr": el.anode_nr if el else None,
                        "cathode_nr": el.cathode_nr if el else None,
                        "membrane_nr": el.membrane_nr if el else None,
                        "membrane_type": el.membrane_type if el else None,
                        "assembly_date": el.assembly_date.isoformat() if el and el.assembly_date else None,
                        "commissioning_date": el.commissioning_date.isoformat()
                        if el and el.commissioning_date
                        else None,
                        "decommissioning_date": el.decommissioning_date.isoformat()
                        if el and el.decommissioning_date
                        else None,
                        "element_id": el.id if el else None,
                    }
                )
    else:
        # No arrangement definition — still show known active positions
        for pos in sorted(by_pos):
            el = by_pos[pos]
            cells.append(
                {
                    "position": pos,
                    "block": None,
                    "occupied": True,
                    "element_nr": el.element_nr,
                    "anode_nr": el.anode_nr,
                    "cathode_nr": el.cathode_nr,
                    "membrane_nr": el.membrane_nr,
                    "membrane_type": el.membrane_type,
                    "assembly_date": el.assembly_date.isoformat() if el.assembly_date else None,
                    "commissioning_date": el.commissioning_date.isoformat() if el.commissioning_date else None,
                    "decommissioning_date": el.decommissioning_date.isoformat()
                    if el.decommissioning_date
                    else None,
                    "element_id": el.id,
                }
            )

    occupied = sum(1 for c in cells if c["occupied"])
    return {
        "electrolyzer": selected or None,
        "electrolyzers": names,
        "blocks": [
            {
                "id": b.id,
                "name": b.name,
                "block": b.block,
                "sub_plant": b.sub_plant,
                "transformer": b.transformer,
                "rectifier": b.rectifier,
                "start_position": b.start_position,
                "end_position": b.end_position,
            }
            for b in blocks
        ],
        "counts": {
            "positions": len(cells),
            "occupied": occupied,
            "empty": len(cells) - occupied,
        },
        "cells": cells,
        "gaps": _bipolar_gaps(db, selected, cells) if selected else [],
    }


def _bipolar_gaps(db: Session, electrolyzer: str, cells: list[dict]) -> list[dict]:
    """One membrane for each gap between two installed pieces. Not owned by either piece."""
    from ..assembly_integrity import electrolyzer_aliases
    from ..plant_topology import is_bluestar_name, same_bluestar_row

    if not is_bluestar_name(electrolyzer):
        return []
    active = [cell for cell in cells if cell.get("occupied")]
    names = {name.upper() for name in electrolyzer_aliases(electrolyzer)} or {electrolyzer.upper()}
    stored = {
        (row.left_position, row.right_position): row
        for row in db.query(models.BipolarGap).all()
        if (row.electrolyzer or "").upper() in names
    }
    by_pos = {cell["position"]: cell for cell in active}
    gaps = []
    positions = [cell["position"] for cell in active]
    for left, right in zip(positions, positions[1:]):
        if not same_bluestar_row(left, right):
            continue
        row = stored.get((left, right))
        legacy = by_pos.get(left) or {}
        gaps.append(
            {
                "left_position": left,
                "right_position": right,
                "left_element_nr": (by_pos.get(left) or {}).get("element_nr"),
                "right_element_nr": (by_pos.get(right) or {}).get("element_nr"),
                "membrane_nr": (row.membrane_nr if row else None) or legacy.get("membrane_nr"),
                "membrane_type": (row.membrane_type if row else None) or legacy.get("membrane_type"),
                "membrane_remark": row.membrane_remark if row else None,
                "id": row.id if row else None,
            }
        )
    return gaps


def _dump(schema, obj):
    if obj is None:
        return None
    return schema.model_validate(obj).model_dump(mode="json")


def _dump_many(schema, rows) -> list:
    return [_dump(schema, row) for row in rows]


def _compact(value) -> str:
    return str(value or "").replace(" ", "").strip().upper()


def _find_one(db: Session, model, attr: str, number: str | None):
    if not number or not str(number).strip():
        return None
    column = getattr(model, attr)
    exact = db.query(model).filter(column == str(number).strip()).first()
    if exact:
        return exact
    compact = _compact(number)
    expr = func.upper(func.replace(column, " ", ""))
    return db.query(model).filter(expr == compact).first()


def _find_many(db: Session, model, attr: str, number: str | None) -> list:
    if not number or not str(number).strip():
        return []
    column = getattr(model, attr)
    compact = _compact(number)
    expr = func.upper(func.replace(column, " ", ""))
    rows = db.query(model).filter(or_(column == str(number).strip(), expr == compact)).all()
    unique = {}
    for row in rows:
        unique[getattr(row, "id", None) or id(row)] = row
    return list(unique.values())


def _block_for(blocks, position: int):
    for block in blocks:
        start = _pos_int(block.start_position)
        end = _pos_int(block.end_position)
        if start is None or end is None:
            continue
        if end < start:
            start, end = end, start
        if start <= position <= end:
            return {
                "id": block.id,
                "block": block.block,
                "sub_plant": block.sub_plant,
                "transformer": block.transformer,
                "rectifier": block.rectifier,
                "start_position": block.start_position,
                "end_position": block.end_position,
            }
    return None


@router.get("/cell")
def arrangement_cell(
    electrolyzer: str = Query(...),
    position: int = Query(...),
    element_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
):
    """Everything stored for one cell, joined the way Access links the forms."""
    selected = electrolyzer.strip()
    if not selected:
        raise HTTPException(status_code=400, detail="Electrolyzer is required")

    from ..assembly_integrity import electrolyzer_aliases, elements_on_electrolyzer

    aliases = {name.upper() for name in electrolyzer_aliases(selected)}
    blocks = (
        db.query(models.ElectrolyzerArrangement)
        .filter(func.upper(models.ElectrolyzerArrangement.name).in_(aliases or {selected.upper()}))
        .order_by(models.ElectrolyzerArrangement.id.asc())
        .all()
    )
    rows = elements_on_electrolyzer(db, selected)
    history = [row for row in rows if _pos_int(row.position) == position]
    history.sort(key=lambda row: (row.assembly_date or date.min, row.id or 0), reverse=True)

    chosen = None
    if element_id is not None:
        chosen = next((row for row in history if row.id == element_id), None)
    if chosen is None:
        chosen = next((row for row in history if row.disassembly_date is None), None) or (history[0] if history else None)

    element = _enrich(chosen).model_dump(mode="json") if chosen else None
    anode_nr = chosen.anode_nr if chosen else None
    cathode_nr = chosen.cathode_nr if chosen else None
    membrane_nr = chosen.membrane_nr if chosen else None
    element_nr = chosen.element_nr if chosen else None
    group_nr = chosen.group_nr if chosen else None

    anode = _find_one(db, models.Anode, "anode_nr", anode_nr)
    cathode = _find_one(db, models.Cathode, "cathode_nr", cathode_nr)
    membrane = _find_one(db, models.Membrane, "membrane_nr", membrane_nr)
    group_ok = True
    if group_nr and str(group_nr).strip():
        group_ok = (
            db.query(models.GroupDefinition)
            .filter(models.GroupDefinition.group_nr == str(group_nr).strip())
            .first()
            is not None
        )

    pos_keys = [str(position), f"{position}.0"]
    efficiency = (
        db.query(models.CurrentEfficiencyEntry)
        .filter(
            models.CurrentEfficiencyEntry.scope == "element",
            models.CurrentEfficiencyEntry.position.in_(pos_keys),
            or_(
                models.CurrentEfficiencyEntry.scope_ref == selected,
                models.CurrentEfficiencyEntry.scope_ref.is_(None),
            ),
        )
        .order_by(models.CurrentEfficiencyEntry.date.desc(), models.CurrentEfficiencyEntry.id.desc())
        .limit(40)
        .all()
    )

    return {
        "electrolyzer": selected,
        "position": position,
        "block": _block_for(blocks, position),
        "element": element,
        "history": [_enrich(row).model_dump(mode="json") for row in history],
        "anode": _dump(schemas.AnodeBase, anode),
        "cathode": _dump(schemas.CathodeBase, cathode),
        "membrane": _dump(schemas.MembraneBase, membrane),
        "anode_maintenance": _dump_many(schemas.AnodeMaintenanceRead, _find_many(db, models.AnodeMaintenance, "anode_nr", anode_nr)),
        "anode_recoating": _dump_many(schemas.AnodeRecoatingRead, _find_many(db, models.AnodeRecoating, "anode_nr", anode_nr)),
        "anode_coating": _dump_many(schemas.AnodeCoatingCheckRead, _find_many(db, models.AnodeCoatingCheck, "anode_nr", anode_nr)),
        "cathode_maintenance": _dump_many(schemas.CathodeMaintenanceRead, _find_many(db, models.CathodeMaintenance, "cathode_nr", cathode_nr)),
        "cathode_recoating": _dump_many(schemas.CathodeRecoatingRead, _find_many(db, models.CathodeRecoating, "cathode_nr", cathode_nr)),
        "cathode_coating": _dump_many(schemas.CathodeCoatingCheckRead, _find_many(db, models.CathodeCoatingCheck, "cathode_nr", cathode_nr)),
        "membrane_maintenance": _dump_many(
            schemas.MembraneMaintenanceRead, _find_many(db, models.MembraneMaintenance, "membrane_nr", membrane_nr)
        ),
        "anode_segregation": _dump_many(
            schemas.ElectrodeSegregationRead, _find_many(db, models.ElectrodeSegregation, "serial_nr", anode_nr)
        ),
        "cathode_segregation": _dump_many(
            schemas.ElectrodeSegregationRead, _find_many(db, models.ElectrodeSegregation, "serial_nr", cathode_nr)
        ),
        "inspections": _dump_many(schemas.InspectionReportRead, _find_many(db, models.InspectionReport, "element_nr", element_nr)),
        "halfshells": [
            {
                "id": grid.id,
                "element_nr": grid.element_nr,
                "grid_type": grid.grid_type,
                "grid_data": grid.grid_data or {},
            }
            for grid in _find_many(db, models.InspectionHalfshellGrid, "element_nr", element_nr)
        ],
        "current_efficiency": _dump_many(schemas.CurrentEfficiencyEntryRead, efficiency),
        "links": {
            "anode_catalog": anode is not None,
            "cathode_catalog": cathode is not None,
            "membrane_catalog": membrane is not None,
            "group_catalog": group_ok,
        },
    }


class GapIn(BaseModel):
    electrolyzer: str
    left_position: int
    right_position: int
    membrane_nr: str | None = None
    membrane_type: str | None = None
    membrane_remark: str | None = None


@router.put("/gap")
def save_bipolar_gap(body: GapIn, db: Session = Depends(get_db)):
    """Store the membrane that sits between two pieces. It belongs to the gap, not to one piece."""
    from ..assembly_integrity import electrolyzer_aliases, elements_on_electrolyzer
    from ..plant_topology import format_electrolyzer_name, is_bluestar_name, same_bluestar_row

    name = format_electrolyzer_name(body.electrolyzer) or body.electrolyzer.strip().upper()
    if not is_bluestar_name(name):
        raise HTTPException(status_code=400, detail="Only L2 and M2 keep a membrane between two pieces")
    if not same_bluestar_row(body.left_position, body.right_position):
        raise HTTPException(status_code=400, detail="A membrane stays inside one row. Cell 83 and cell 84 are different rows.")
    names = {item.upper() for item in electrolyzer_aliases(name)} or {name}
    row = (
        db.query(models.BipolarGap)
        .filter(func.upper(models.BipolarGap.electrolyzer).in_(names))
        .filter(
            models.BipolarGap.left_position == body.left_position,
            models.BipolarGap.right_position == body.right_position,
        )
        .first()
    )
    if row is None:
        row = models.BipolarGap(electrolyzer=name, left_position=body.left_position, right_position=body.right_position)
        db.add(row)
    row.electrolyzer = name
    row.membrane_nr = (body.membrane_nr or "").strip() or None
    row.membrane_type = (body.membrane_type or "").strip() or None
    row.membrane_remark = (body.membrane_remark or "").strip() or None
    for element in elements_on_electrolyzer(db, name):
        if _pos_int(element.position) in (body.left_position, body.right_position) and element.disassembly_date is None:
            element.membrane_nr = None
            element.membrane_type = None
            element.membrane_remark = None
    db.commit()
    db.refresh(row)
    return {
        "id": row.id,
        "left_position": row.left_position,
        "right_position": row.right_position,
        "membrane_nr": row.membrane_nr,
        "membrane_type": row.membrane_type,
        "membrane_remark": row.membrane_remark,
    }


class ClearToShopIn(BaseModel):
    electrolyzer: str = Field(min_length=1)


@router.post("/clear-to-shop")
def clear_electrolyzer_to_shop(
    body: ClearToShopIn,
    db: Session = Depends(get_db),
    user: models.User = Depends(get_current_user),
):
    """Wrong cell numbers: take every open cell off this electrolyzer and keep it in the shop.

    The installation is switched off and removed from its position. It is not disassembled.
    The cell-shop stage becomes ready (healthy — keep in the shop) so the same element can be placed again.
    """
    from ..element_dashboard import clear_cache, set_shop_stage
    from ..plant_topology import format_electrolyzer_name, is_valid_electrolyzer_name

    selected = format_electrolyzer_name(body.electrolyzer.strip()) or body.electrolyzer.strip()
    if not is_valid_electrolyzer_name(selected):
        raise HTTPException(status_code=400, detail="Electrolyzer is required")
    rows = (
        db.query(models.Element)
        .filter(models.Element.electrolyzer == selected, models.Element.disassembly_date.is_(None))
        .all()
    )
    if not rows:
        raise HTTPException(status_code=400, detail=f"No open cells on {selected}")
    today = date.today()
    actor = user.full_name or user.username
    note = f"Cleared from {selected}: numbers were wrong, kept in the shop for a new arrangement"
    from ..calculations import life_date_order_error

    for el in rows:
        if el.decommissioning_date is None:
            problem = life_date_order_error(el.assembly_date, el.commissioning_date, today, el.disassembly_date)
            if problem:
                raise HTTPException(status_code=400, detail=problem)
            el.decommissioning_date = today
        el.electrolyzer = None
        el.position = None
    db.flush()
    clear_cache()
    kept: list[str] = []
    for el in rows:
        number = (el.element_nr or "").strip()
        if not number:
            continue
        try:
            set_shop_stage(db, number, "ready", note, actor)
        except ValueError:
            continue
        kept.append(number)
    db.commit()
    clear_cache()
    return {"electrolyzer": selected, "cleared": len(rows), "kept_in_shop": kept}
