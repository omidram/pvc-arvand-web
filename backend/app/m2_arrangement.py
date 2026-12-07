"""First installation sheet for the Chinese electrolyzers M2 and L2, dated 1405/09/09.

On these electrolyzers each position has one element number. There is no separate
anode or cathode number. A bare B-number on the sheet means the 848 family.
A JHM-1 note is only a mark; the element number is the 29B line under it.
"""
from __future__ import annotations

from datetime import date

from sqlalchemy.orm import Session

from . import models
from .plant_import import jalali_to_gregorian

ELECTROLYZER = "M2"
ELECTROLYZERS = ("M2", "L2")
SHEET_DAY = jalali_to_gregorian(1405, 9, 9)
# Row 1 is positions 1–83. Row 2 starts at 84 and runs through the spare positions.
ROW_SPLIT = 83
ROW2_END = 168

# Position -> element number, read from the handwritten M2 sheet.
_RAW: dict[int, str] = {
    1: "848 A1",
    2: "848 B01",
    3: "B02",
    4: "B03",
    5: "B04",
    6: "B05",
    7: "B06",
    8: "29B020",
    9: "29B019",
    10: "B09",
    11: "B10",
    12: "B11",
    13: "B12",
    14: "B13",
    15: "B14",
    16: "B15",
    17: "B16",
    18: "B17",
    19: "B18",
    20: "B19",
    21: "29B071",
    22: "B21",
    23: "B22",
    24: "B23",
    25: "B24",
    26: "B25",
    27: "B26",
    28: "B27",
    29: "B28",
    30: "B29",
    31: "B30",
    32: "B31",
    33: "B32",
    34: "B33",
    35: "B34",
    36: "B35",
    37: "B36",
    38: "B37",
    39: "B38",
    40: "B39",
    41: "B40",
    42: "B41",
    43: "B42",
    44: "B43",
    45: "B44",
    46: "B45",
    47: "B46",
    48: "B47",
    49: "B48",
    50: "B49",
    51: "B50",
    52: "B51",
    53: "B52",
    54: "29B060",
    55: "B54",
    56: "B55",
    57: "B56",
    58: "B57",
    59: "B58",
    60: "B59",
    61: "B60",
    62: "B61",
    63: "B62",
    64: "B63",
    65: "B64",
    66: "B65",
    67: "B66",
    68: "B67",
    69: "B68",
    70: "B69",
    71: "B70",
    72: "B71",
    73: "B72",
    74: "B73",
    75: "B74",
    76: "B75",
    77: "B76",
    78: "B77",
    79: "B78",
    80: "B79",
    81: "B80",
    82: "B81",
    83: "848 C1",
    84: "848 A2",
    85: "29B012",
    86: "29B011",
    87: "29B010",
    88: "29B008",
    89: "29B009",
    90: "29B007",
    91: "29B005",
    92: "29B006",
    93: "29B004",
    94: "29B001",
    95: "29B002",
    96: "29B003",
    97: "848 B82",
    98: "B84",
    99: "B86",
    100: "B89",
    101: "B90",
    102: "B92",
    103: "B93",
    104: "B94",
    105: "B95",
    106: "29B066",
    107: "29B067",
    108: "B99",
    109: "B100",
    110: "B101",
    111: "B102",
    112: "B103",
    113: "848 B104",
    114: "B105",
    115: "B106",
    116: "B107",
    117: "B108",
    118: "B109",
    119: "B110",
    120: "B111",
    121: "B112",
    122: "B113",
    123: "B114",
    124: "B115",
    125: "29B070",
    126: "B118",
    127: "B119",
    128: "B120",
    129: "B121",
    130: "29B065",
    131: "B124",
    132: "B125",
    133: "B126",
    134: "B127",
    135: "B128",
    136: "B129",
    137: "B130",
    138: "B132",
    139: "B133",
    140: "B134",
    141: "B135",
    142: "B136",
    143: "B137",
    144: "B138",
    145: "B139",
    146: "B140",
    147: "B141",
    148: "B142",
    149: "B144",
    150: "B145",
    151: "B146",
    152: "B147",
    153: "B149",
    154: "B150",
    155: "B151",
    156: "29B068",
    157: "B153",
    158: "B154",
    159: "B155",
    160: "B156",
    161: "B157",
    162: "B158",
    163: "B166",
    164: "B162",
    165: "848 C2",
}


def element_number(raw: str) -> str:
    """848 stays when it is written. A bare B/C/A number belongs to the 848 family. 29B is already complete."""
    text = " ".join(raw.split()).upper()
    if text.startswith("29B"):
        return text.replace(" ", "")
    if text.startswith("848"):
        rest = text[3:].strip()
        return f"848 {rest}"
    return f"848 {text}"


def sheet_rows() -> list[tuple[int, str]]:
    return [(pos, element_number(raw)) for pos, raw in sorted(_RAW.items())]


def _position(number: int) -> str:
    return f"{number:03d}"


def _pos(value) -> int | None:
    try:
        return int(float(str(value).strip()))
    except (TypeError, ValueError):
        return None


def _align_blocks(db: Session, electrolyzer: str) -> None:
    """Two rows: 1–83 and 84 through the last spare position.

    An older M2 definition used 1–84 and 85–168. Cell 84 belongs to the second row.
    """
    aliases = {electrolyzer, f"2{electrolyzer[0]}"}
    rows = [
        row
        for row in db.query(models.ElectrolyzerArrangement).all()
        if (row.name or "").strip().upper() in aliases
    ]
    if not rows:
        db.add(models.ElectrolyzerArrangement(name=electrolyzer, block="1", start_position="1", end_position=str(ROW_SPLIT)))
        db.add(
            models.ElectrolyzerArrangement(
                name=electrolyzer, block="2", start_position=str(ROW_SPLIT + 1), end_position=str(ROW2_END)
            )
        )
        return
    if len(rows) == 1:
        row = rows[0]
        start = _pos(row.start_position)
        end = _pos(row.end_position)
        if start == 1 and end is not None and end > ROW_SPLIT:
            row.end_position = str(ROW_SPLIT)
            db.add(
                models.ElectrolyzerArrangement(
                    name=electrolyzer,
                    block="2",
                    start_position=str(ROW_SPLIT + 1),
                    end_position=str(max(end, ROW2_END)),
                )
            )
        return
    for row in rows:
        start = _pos(row.start_position)
        end = _pos(row.end_position)
        if start == 1 and end == 84:
            row.end_position = str(ROW_SPLIT)
        elif start == 85:
            row.start_position = str(ROW_SPLIT + 1)


def install_sheet(db: Session, electrolyzer: str, *, day: date | None = None, place_even_if_live: bool = False) -> int:
    """Insert the handwritten sheet where that position is still empty.

    An open element already sitting on the position is left alone. The same number
    is not added twice on this electrolyzer. L2 still receives the sheet when those
    numbers are already in service on M2: both electrolyzers use this list.
    """
    from .assembly_integrity import elements_on_electrolyzer, is_open
    from .warehouse import compact_nr

    _align_blocks(db, electrolyzer)
    occupied: set[int] = set()
    for el in elements_on_electrolyzer(db, electrolyzer):
        if not is_open(el) or not el.position:
            continue
        try:
            occupied.add(int(str(el.position).strip()))
        except ValueError:
            continue
    pending = [(pos, number) for pos, number in sheet_rows() if pos not in occupied]
    if not pending:
        return 0
    here = {
        compact_nr(el.element_nr)
        for el in elements_on_electrolyzer(db, electrolyzer)
        if is_open(el) and compact_nr(el.element_nr)
    }
    live = here if place_even_if_live else {
        compact_nr(el.element_nr)
        for el in db.query(models.Element).all()
        if is_open(el) and compact_nr(el.element_nr)
    }
    stamp = day or SHEET_DAY
    added = 0
    for pos, number in pending:
        if compact_nr(number) in live or compact_nr(number) in here:
            continue
        db.add(
            models.Element(
                element_nr=number[:50],
                electrolyzer=electrolyzer,
                position=_position(pos),
                assembly_date=stamp,
                commissioning_date=stamp,
                remarks=f"ACM-{electrolyzer}-14050909",
            )
        )
        live.add(compact_nr(number))
        added += 1
    return added


def install_m2_sheet(db: Session, *, day: date | None = None) -> int:
    """Install the same sheet on M2 and on L2. Returns how many cells were added."""
    added = 0
    for name in ELECTROLYZERS:
        added += install_sheet(db, name, day=day, place_even_if_live=(name == "L2"))
    return added


install_bluestar_sheets = install_m2_sheet
