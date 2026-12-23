"""True anode/cathode pairs from Assembly Data.

The waiting-for-segregation launch file listed anodes and cathodes in two
columns that were not pairs. A later inspection must use the cathode that
actually sat with that anode, and the anode that actually sat with that cathode.
"""
from __future__ import annotations

from sqlalchemy.orm import Session

from . import models
from .warehouse import _life_key, compact_nr


def index_lives(rows: list[models.Element]) -> dict[tuple[str, str], list[models.Element]]:
    found: dict[tuple[str, str], list[models.Element]] = {}
    for row in rows:
        for kind, raw in (("anode", row.anode_nr), ("cathode", row.cathode_nr)):
            key = compact_nr(raw)
            if key:
                found.setdefault((kind, key), []).append(row)
    return found


def _lives(
    db: Session,
    kind: str,
    serial: str | None,
    rows: list[models.Element] | None = None,
    index: dict[tuple[str, str], list[models.Element]] | None = None,
) -> list[models.Element]:
    key = compact_nr(serial)
    if not key or kind not in ("anode", "cathode"):
        return []
    if index is not None:
        return list(index.get((kind, key), []))
    field = "anode_nr" if kind == "anode" else "cathode_nr"
    source = rows if rows is not None else db.query(models.Element).all()
    return [row for row in source if compact_nr(getattr(row, field)) == key]


def latest_life(
    db: Session,
    kind: str,
    serial: str | None,
    rows: list[models.Element] | None = None,
    index: dict[tuple[str, str], list[models.Element]] | None = None,
) -> models.Element | None:
    found = _lives(db, kind, serial, rows, index)
    return max(found, key=_life_key) if found else None


def latest_dismantled(
    db: Session,
    kind: str,
    serial: str | None,
    rows: list[models.Element] | None = None,
    index: dict[tuple[str, str], list[models.Element]] | None = None,
) -> models.Element | None:
    found = [row for row in _lives(db, kind, serial, rows, index) if row.disassembly_date is not None]
    return max(found, key=_life_key) if found else None


def partner_of(el: models.Element | None, kind: str) -> str | None:
    if el is None:
        return None
    other = el.cathode_nr if kind == "anode" else el.anode_nr
    text = (other or "").strip()
    return text or None


def mounted_now(
    db: Session,
    kind: str,
    serial: str | None,
    rows: list[models.Element] | None = None,
    index: dict[tuple[str, str], list[models.Element]] | None = None,
) -> bool:
    life = latest_life(db, kind, serial, rows, index)
    return life is not None and life.disassembly_date is None


def resolve_pair(
    db: Session,
    anode: str | None,
    cathode: str | None,
    rows: list[models.Element] | None = None,
    index: dict[tuple[str, str], list[models.Element]] | None = None,
) -> dict:
    """Fill the missing partner from the latest dismantled installation.

    mismatch is true when both serials were typed and neither one's history
    names the other. A serial with no dismantled history is left unpaired.
    """
    anode = (anode or "").strip() or None
    cathode = (cathode or "").strip() or None
    anode_life = latest_dismantled(db, "anode", anode, rows, index) if anode else None
    cathode_life = latest_dismantled(db, "cathode", cathode, rows, index) if cathode else None
    anode_partner = partner_of(anode_life, "anode")
    cathode_partner = partner_of(cathode_life, "cathode")
    if anode and cathode:
        anode_ok = anode_partner is not None and compact_nr(anode_partner) == compact_nr(cathode)
        cathode_ok = cathode_partner is not None and compact_nr(cathode_partner) == compact_nr(anode)
        mismatch = (anode_life is not None or cathode_life is not None) and not (anode_ok or cathode_ok)
        life = anode_life if anode_ok else cathode_life if cathode_ok else None
        return {
            "anode": anode,
            "cathode": cathode,
            "element": life,
            "mismatch": mismatch,
            "paired": bool(anode_ok or cathode_ok),
        }
    if anode and anode_partner:
        return {"anode": anode, "cathode": anode_partner, "element": anode_life, "mismatch": False, "paired": True}
    if cathode and cathode_partner:
        return {"anode": cathode_partner, "cathode": cathode, "element": cathode_life, "mismatch": False, "paired": True}
    return {"anode": anode, "cathode": cathode, "element": anode_life or cathode_life, "mismatch": False, "paired": False}
