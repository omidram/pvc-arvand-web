"""Anode and cathode codes are written without spaces: "UA 54911" is UA54911.

Two spellings of one code split its history, so the stored values are rewritten
once found and every new value is tidied as it is assigned. Where the anode or
cathode list holds both spellings, the fuller record stays and takes whatever
only the other one had.

Only values shaped like a code are touched. Notes typed into a serial field
("NO NUMBER", "UC خورده شده") are left as written.
"""
from __future__ import annotations

import re
from collections import defaultdict

import sqlalchemy as sa
from sqlalchemy import event
from sqlalchemy.orm import Session

from . import models

_CODE = re.compile(r"^[A-Z]{1,4}-?[0-9X][0-9X/#\-]*$")
SERIAL_COLUMNS = (
    "anode_nr",
    "cathode_nr",
    "serial",
    "serial_nr",
    "pair_serial_nr",
    "electrode_nr_anode",
    "electrode_nr_cathode",
)
_NOT_ELECTRODES = {"membrane_stock", "membrane_stock_moves"}
_MASTERS = (("anodes", "anode_nr"), ("cathodes", "cathode_nr"))
_registered = False


def tidy(value):
    if not isinstance(value, str):
        return value
    compact = "".join(value.split()).upper()
    if compact != value and _CODE.match(compact):
        return compact
    return value


def tidy_serials(data: dict) -> dict:
    """Incoming values, tidied before they are used to look an existing record up."""
    for name in SERIAL_COLUMNS:
        if name in data:
            data[name] = tidy(data[name])
    return data


def _serial_mappers():
    from . import workflow_models  # noqa: F401  its tables hold serials too

    for mapper in models.Base.registry.mappers:
        table = mapper.local_table
        if table.name in _NOT_ELECTRODES:
            continue
        columns = [name for name in SERIAL_COLUMNS if name in table.c]
        if columns:
            yield mapper, columns


def _on_set(target, value, oldvalue, initiator):
    return tidy(value)


def register() -> None:
    """Tidy every anode and cathode code as it is assigned to a record."""
    global _registered
    if _registered:
        return
    for mapper, columns in list(_serial_mappers()):
        for name in columns:
            event.listen(getattr(mapper.class_, name), "set", _on_set, retval=True)
    _registered = True


def _blank(value) -> bool:
    return value is None or (isinstance(value, str) and value.strip() in {"", "-", "—"})


def _merge_rows(db: Session, table: sa.Table, key: sa.Column, groups: dict) -> int:
    """One row per code. ``groups`` maps the tidy code to the stored rows that spell it."""
    removed = 0
    renames: list[tuple[object, dict]] = []
    drop: list[object] = []
    for code, rows in groups.items():
        if len(rows) == 1 and rows[0]["_code"] == code:
            continue
        rows.sort(
            key=lambda row: (
                sum(1 for name, value in row.items() if name != "_code" and not _blank(value)),
                row["_code"] == code,
            ),
            reverse=True,
        )
        stay = rows[0]
        changes = {}
        for extra in rows[1:]:
            for column in table.columns:
                name = column.name
                if column is key or column.primary_key:
                    continue
                if _blank(changes.get(name, stay[name])) and not _blank(extra[name]):
                    changes[name] = extra[name]
            drop.append(extra["_id"])
            removed += 1
        if stay["_code"] != code:
            changes[key.name] = code
        if changes:
            renames.append((stay["_id"], changes))
    identity = list(table.primary_key.columns)[0]
    for start in range(0, len(drop), 500):
        db.execute(table.delete().where(identity.in_(drop[start : start + 500])))
    for row_id, changes in renames:
        db.execute(table.update().where(identity == row_id).values(**changes))
    return removed


def _stored(db: Session, table: sa.Table) -> list[dict]:
    identity = list(table.primary_key.columns)[0]
    found = []
    for row in db.execute(sa.select(table)).mappings():
        item = dict(row)
        item["_id"] = item[identity.name]
        found.append(item)
    return found


def normalize_stored_serials(db: Session) -> dict[str, int]:
    """Rewrite spaced codes in every table. The caller commits."""
    stats = {"records_merged": 0, "values_rewritten": 0}
    tables = models.Base.metadata.tables
    db.flush()

    for name, field in _MASTERS:
        table = tables[name]
        groups: dict[str, list[dict]] = defaultdict(list)
        for item in _stored(db, table):
            item["_code"] = item[field]
            code = "".join(str(item[field] or "").split()).upper()
            if _CODE.match(code):
                groups[code].append(item)
        stats["records_merged"] += _merge_rows(db, table, table.c[field], groups)

    states = tables["wh_element_states"]
    held: dict[tuple, list[dict]] = defaultdict(list)
    for item in _stored(db, states):
        code = "".join(str(item["serial"] or "").split()).upper()
        if _CODE.match(code):
            held[(item["element_kind"], code)].append(item)
    for (_kind, code), rows in held.items():
        # One electrode has one current state: the latest wins and borrows nothing,
        # or a finished dispatch from the older row would reopen on it.
        rows.sort(key=lambda row: (str(row["updated_at"] or ""), row["_id"]), reverse=True)
        for extra in rows[1:]:
            db.execute(states.delete().where(states.c.id == extra["_id"]))
            stats["records_merged"] += 1
        if rows[0]["serial"] != code:
            db.execute(states.update().where(states.c.id == rows[0]["_id"]).values(serial=code))

    done = {name for name, _field in _MASTERS} | {states.name}
    for mapper, columns in _serial_mappers():
        table = mapper.local_table
        if table.name in done:
            continue
        identity = list(table.primary_key.columns)[0]
        for name in columns:
            column = table.c[name]
            spaced = db.execute(sa.select(identity, column).where(column.is_not(None))).all()
            changes = [{"_id": row_id, "_value": tidy(value)} for row_id, value in spaced if tidy(value) != value]
            if not changes:
                continue
            db.connection().execute(
                table.update().where(identity == sa.bindparam("_id")).values({name: sa.bindparam("_value")}),
                changes,
            )
            stats["values_rewritten"] += len(changes)
    db.expire_all()
    return stats
