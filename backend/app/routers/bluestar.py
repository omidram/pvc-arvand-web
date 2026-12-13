"""Blue Star element form: the L2/M2 piece list, with the same dates as Assembly Data."""
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import or_
from sqlalchemy.orm import Session

from .. import models, schemas
from ..auth import get_current_user
from ..bluestar_pieces import enrich_piece, mirror_piece_to_element, piece_relations
from ..database import get_db
from ..warehouse import load_shutdown_windows

router = APIRouter(prefix="/bluestar-pieces", tags=["elements"])


def _position_key(row: models.BluestarPiece) -> tuple:
    text = str(row.position or "").strip()
    try:
        number = int(text)
    except ValueError:
        number = 10**9
    return (row.electrolyzer or "", number, row.piece_nr or "", row.id or 0)


def _list(db: Session, q: str | None) -> list[schemas.BluestarPieceRead]:
    query = db.query(models.BluestarPiece)
    if q and q.strip():
        like = f"%{q.strip()}%"
        query = query.filter(
            or_(
                models.BluestarPiece.piece_nr.ilike(like),
                models.BluestarPiece.electrolyzer.ilike(like),
                models.BluestarPiece.position.ilike(like),
                models.BluestarPiece.piece_info.ilike(like),
                models.BluestarPiece.remarks.ilike(like),
                models.BluestarPiece.decommission_reason.ilike(like),
            )
        )
    windows = load_shutdown_windows(db)
    rows = sorted(query.all(), key=_position_key)
    return [enrich_piece(row, windows) for row in rows]


@router.get("", response_model=list[schemas.BluestarPieceRead])
def list_pieces(q: str | None = Query(default=None), db: Session = Depends(get_db), _user=Depends(get_current_user)):
    return _list(db, q)


@router.get("/{item_id}", response_model=schemas.BluestarPieceRead)
def get_piece(item_id: int, db: Session = Depends(get_db), _user=Depends(get_current_user)):
    row = db.get(models.BluestarPiece, item_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Not found")
    return enrich_piece(row, load_shutdown_windows(db))


@router.get("/{item_id}/relations")
def piece_links(item_id: int, db: Session = Depends(get_db), _user=Depends(get_current_user)):
    row = db.get(models.BluestarPiece, item_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Not found")
    return piece_relations(db, row)


@router.post("", response_model=schemas.BluestarPieceRead, status_code=201)
def create_piece(payload: schemas.BluestarPieceBase, db: Session = Depends(get_db), _user=Depends(get_current_user)):
    row = models.BluestarPiece(**payload.model_dump())
    db.add(row)
    db.flush()
    mirror_piece_to_element(db, row)
    db.commit()
    db.refresh(row)
    return enrich_piece(row, load_shutdown_windows(db))


@router.put("/{item_id}", response_model=schemas.BluestarPieceRead)
def update_piece(item_id: int, payload: schemas.BluestarPieceBase, db: Session = Depends(get_db), _user=Depends(get_current_user)):
    row = db.get(models.BluestarPiece, item_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Not found")
    for key, value in payload.model_dump().items():
        setattr(row, key, value)
    mirror_piece_to_element(db, row)
    db.commit()
    db.refresh(row)
    return enrich_piece(row, load_shutdown_windows(db))


@router.delete("/{item_id}", status_code=204)
def delete_piece(item_id: int, db: Session = Depends(get_db), _user=Depends(get_current_user)):
    """Remove the piece form row. The cell in Assembly Data stays."""
    row = db.get(models.BluestarPiece, item_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Not found")
    db.delete(row)
    db.commit()
    return None
