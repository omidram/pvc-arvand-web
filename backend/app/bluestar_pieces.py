"""Blue Star pieces on L2 and M2, kept in step with the Assembly Data row of that cell."""
from __future__ import annotations

from fastapi import HTTPException
from sqlalchemy.orm import Session

from . import models
from .assembly_integrity import electrolyzer_aliases, is_open
from .calculations import element_dol, life_date_order_error, shutdowns_affecting
from .plant_topology import format_electrolyzer_name, is_bluestar_name
from .warehouse import compact_nr, load_shutdown_windows


def _name(value: str | None) -> str:
    return format_electrolyzer_name(value)


def _piece_nr(value: str | None) -> str:
    return " ".join(str(value or "").split()).upper()


def piece_status(row) -> str:
    if getattr(row, "disassembly_date", None):
        return "disassembled"
    if getattr(row, "decommissioning_date", None):
        return "decommissioned"
    if getattr(row, "commissioning_date", None) or getattr(row, "assembly_date", None):
        return "active"
    return "planned"


def enrich_piece(row: models.BluestarPiece, windows=None) -> dict:
    from . import schemas

    read = schemas.BluestarPieceRead.model_validate(row)
    shutdowns = shutdowns_affecting(windows, row.electrolyzer) if windows is not None else None
    read.computed_dol_days = element_dol(row, shutdowns=shutdowns)
    read.status = piece_status(row)
    return read


def _copy_installation(piece: models.BluestarPiece, el: models.Element) -> None:
    piece.piece_nr = _piece_nr(el.element_nr) or piece.piece_nr
    name = _name(el.electrolyzer)
    if name:
        piece.electrolyzer = name
    piece.position = el.position
    piece.assembly_date = el.assembly_date
    piece.commissioning_date = el.commissioning_date
    piece.decommissioning_date = el.decommissioning_date
    piece.disassembly_date = el.disassembly_date
    piece.decommission_reason = el.decommission_reason
    piece.remarks = el.remarks
    piece.element_id = el.id


def mirror_element_to_piece(db: Session, el: models.Element) -> models.BluestarPiece | None:
    """An L2/M2 assembly row is also a Blue Star piece. Other electrolyzers are ignored."""
    if not is_bluestar_name(el.electrolyzer):
        return None
    piece = (
        db.query(models.BluestarPiece).filter(models.BluestarPiece.element_id == el.id).first()
        if el.id is not None
        else None
    )
    if piece is None:
        piece = models.BluestarPiece(piece_nr=_piece_nr(el.element_nr) or "—", electrolyzer=_name(el.electrolyzer) or "L2")
        db.add(piece)
    _copy_installation(piece, el)
    return piece


def detach_element(db: Session, element_id: int) -> None:
    for piece in db.query(models.BluestarPiece).filter(models.BluestarPiece.element_id == element_id).all():
        piece.element_id = None


def _reject_piece_clash(db: Session, piece: models.BluestarPiece) -> None:
    others = (
        db.query(models.BluestarPiece)
        .filter(
            models.BluestarPiece.electrolyzer == piece.electrolyzer,
            models.BluestarPiece.id != piece.id,
        )
        .all()
    )
    key = compact_nr(piece.piece_nr)
    for other in others:
        if not is_open(other):
            continue
        if other.position == piece.position:
            raise HTTPException(
                status_code=409,
                detail=f"Cell {piece.electrolyzer}-{piece.position} already has piece {other.piece_nr}.",
            )
        if key and compact_nr(other.piece_nr) == key:
            raise HTTPException(
                status_code=409,
                detail=f"Piece {piece.piece_nr} is already open on {other.electrolyzer}-{other.position}.",
            )


def mirror_piece_to_element(db: Session, piece: models.BluestarPiece) -> models.Element:
    """Write the piece onto the Assembly Data row of that L2/M2 cell, or open one."""
    from .routers.elements import _normalize_position, _reject_occupied_cell, _reject_same_installation, _sync_saved_element

    name = _name(piece.electrolyzer)
    if not is_bluestar_name(name):
        raise HTTPException(status_code=400, detail="Blue Star pieces belong on L2 or M2.")
    number = _piece_nr(piece.piece_nr)
    if not number:
        raise HTTPException(status_code=422, detail="Required field(s) missing: piece_nr")
    piece.piece_nr = number
    piece.electrolyzer = name
    piece.position = _normalize_position(piece.position)
    if piece.id is not None:
        _reject_piece_clash(db, piece)

    el = db.get(models.Element, piece.element_id) if piece.element_id else None
    if el is None or not is_bluestar_name(el.electrolyzer):
        from .assembly_integrity import occupant_of_cell

        el = occupant_of_cell(db, name, piece.position)
    if el is None:
        el = models.Element(electrolyzer=name, position=piece.position, element_nr=number)
        db.add(el)
        db.flush()
    el.element_nr = number[:50]
    el.electrolyzer = name
    el.position = piece.position
    problem = life_date_order_error(
        piece.assembly_date, piece.commissioning_date, piece.decommissioning_date, piece.disassembly_date
    )
    if problem:
        raise HTTPException(status_code=422, detail=problem)
    el.assembly_date = piece.assembly_date
    el.commissioning_date = piece.commissioning_date
    el.decommissioning_date = piece.decommissioning_date
    el.disassembly_date = piece.disassembly_date
    el.decommission_reason = piece.decommission_reason
    el.remarks = piece.remarks
    _reject_same_installation(db, el)
    _reject_occupied_cell(db, el)
    _sync_saved_element(db, el)
    db.flush()
    piece.element_id = el.id
    _reject_piece_clash(db, piece)
    return el


def ensure_bluestar_pieces(db: Session) -> int:
    """Give every open L2/M2 cell a piece row. A renamed sheet number follows the cell.

    Piece info and dates already stored on the piece are left as the user saved them,
    except the number and the position, which follow the cell.
    """
    from .assembly_integrity import elements_on_electrolyzer

    linked = {
        piece.element_id: piece
        for piece in db.query(models.BluestarPiece).all()
        if piece.element_id is not None
    }
    changed = 0
    for name in ("L2", "M2"):
        for el in elements_on_electrolyzer(db, name):
            if not is_open(el) or not (el.element_nr or "").strip():
                continue
            piece = linked.get(el.id)
            if piece is None:
                piece = models.BluestarPiece(piece_nr="—", electrolyzer=name)
                db.add(piece)
                _copy_installation(piece, el)
                linked[el.id] = piece
                changed += 1
                continue
            number = _piece_nr(el.element_nr)
            shown = _name(el.electrolyzer) or name
            if piece.piece_nr != number or piece.position != el.position or piece.electrolyzer != shown:
                piece.piece_nr = number or piece.piece_nr
                piece.position = el.position
                piece.electrolyzer = shown
                changed += 1
    return changed


def voltage_trend(db: Session, piece: models.BluestarPiece, limit: int = 30) -> list[dict]:
    """Recent cell voltages for this piece's position. One position, not the whole plant."""
    if not piece.position:
        return []
    aliases = electrolyzer_aliases(piece.electrolyzer)
    if not aliases:
        return []
    forms = {str(piece.position).strip()}
    try:
        number = int(str(piece.position).strip())
    except ValueError:
        number = None
    if number is not None:
        forms.add(str(number))
        forms.add(f"{number:03d}")
    rows = (
        db.query(models.VoltageReading)
        .filter(
            models.VoltageReading.electrolyzer.in_(aliases),
            models.VoltageReading.position.in_(forms),
        )
        .order_by(models.VoltageReading.date.desc(), models.VoltageReading.id.desc())
        .limit(limit)
        .all()
    )
    out = []
    for row in rows:
        day = row.date.date().isoformat() if hasattr(row.date, "date") and row.date is not None else None
        if day is None and row.date is not None:
            day = str(row.date)[:10]
        out.append(
            {
                "date": day,
                "time": row.time,
                "voltage": row.voltage,
                "standardized_voltage": row.standardized_voltage,
            }
        )
    return out


def piece_relations(db: Session, piece: models.BluestarPiece) -> dict:
    el = db.get(models.Element, piece.element_id) if piece.element_id else None
    element = None
    if el is not None:
        element = {
            "id": el.id,
            "element_nr": el.element_nr,
            "electrolyzer": el.electrolyzer,
            "position": el.position,
            "assembly_date": el.assembly_date.isoformat() if el.assembly_date else None,
            "commissioning_date": el.commissioning_date.isoformat() if el.commissioning_date else None,
            "decommissioning_date": el.decommissioning_date.isoformat() if el.decommissioning_date else None,
            "disassembly_date": el.disassembly_date.isoformat() if el.disassembly_date else None,
        }
    windows = load_shutdown_windows(db)
    return {"element": element, "voltages": voltage_trend(db, piece), "piece": enrich_piece(piece, windows).model_dump(mode="json")}
