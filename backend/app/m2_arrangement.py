"""Handwritten installation sheets for the Chinese electrolyzers.

M2 is the sheet dated 1405/09/09. L2 has its own sheet: 55A, 27B and 29B numbers.
A bare B-number on the M2 sheet means the 848 family. A JHM-1 note is only a mark;
the element number is the line under it. On these electrolyzers each position has
one element number. There is no separate anode or cathode number.
"""
from __future__ import annotations

import re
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

# Position -> element number, read from the handwritten L2 sheet.
# Position 43 is marked JHM-1; the element number is the 29B line under that mark.
_L2: dict[int, str] = {
    1: "55A001", 2: "55A002", 3: "55A003", 4: "55A004", 5: "55A005", 6: "55A006", 7: "55A007", 8: "55A008",
    9: "55A009", 10: "55A010", 11: "55A011", 12: "55A012", 13: "55A013", 14: "55A014", 15: "55A015", 16: "55A016",
    17: "55A017", 18: "55A018", 19: "55A019", 20: "55A020", 21: "55A021", 22: "55A022", 23: "55A023", 24: "55A024",
    25: "55A025", 26: "55A026", 27: "55A027", 28: "55A028", 29: "55A029", 30: "55A030", 31: "55A031", 32: "55A032",
    33: "55A033", 34: "55A034", 35: "55A035", 36: "55A036", 37: "55A037", 38: "55A038", 39: "55A039", 40: "55A040",
    41: "55A041", 42: "55A042", 43: "29B021", 44: "29B023", 45: "29B022", 46: "55A043", 47: "55A044", 48: "55A045",
    49: "27B028", 50: "27B026", 51: "27B027", 52: "27B031", 53: "27B030", 54: "27B029", 55: "27B034", 56: "27B033",
    57: "27B032", 58: "29B036", 59: "27B036", 60: "29B037", 61: "27B058", 62: "27B056", 63: "27B057", 64: "27B055",
    65: "27B054", 66: "27B052", 67: "27B053", 68: "27B050", 69: "27B051", 70: "27B049", 71: "27B037", 72: "27B012",
    73: "27B024", 74: "27B022", 75: "27B023", 76: "27B021", 77: "27B020", 78: "27B019", 79: "27B018", 80: "27B017",
    81: "29B064", 82: "55C1", 83: "55A2", 84: "27B016", 85: "27B015", 86: "27B025", 87: "27B001", 88: "27B003",
    89: "27B002", 90: "27B004", 91: "27B005", 92: "27B006", 93: "27B007", 94: "27B008", 95: "27B009", 96: "27B010",
    97: "27B011", 98: "55A048", 99: "55A049", 100: "55A050", 101: "55A051", 102: "55A052", 103: "55A053", 104: "55A054",
    105: "55A055", 106: "27B039", 107: "27B038", 108: "27B041", 109: "27B040", 110: "27B042", 111: "27B043", 112: "27B044",
    113: "27B045", 114: "27B046", 115: "27B047", 116: "27B048", 117: "55A056", 118: "55A057", 119: "55A058", 120: "55A059",
    121: "55A060", 122: "55A061", 123: "55A062", 124: "55A063", 125: "29B061", 126: "29B062", 127: "55A064", 128: "55A065",
    129: "55A066", 130: "27B013", 131: "29B048", 132: "29B046", 133: "29B047", 134: "29B045", 135: "29B044", 136: "29B043",
    137: "29B042", 138: "29B040", 139: "29B041", 140: "29B039", 141: "29B038", 142: "29B024", 143: "29B026", 144: "29B025",
    145: "29B027", 146: "29B029", 147: "29B028", 148: "29B031", 149: "29B030", 150: "29B032", 151: "29B033", 152: "29B034",
    153: "29B035", 154: "55A067", 155: "55A068", 156: "55A069", 157: "55A070", 158: "55A071", 159: "55A072", 160: "55A073",
    161: "55A074", 162: "55A075", 163: "55A076", 164: "55A077", 165: "55C2",
}

# Numbers the previous L2 sheet used on positions the new list replaced.
# A cell still showing one of these is the sheet, not a hand edit.
_L2_REPLACED = {82: "55A046", 83: "55A047", 165: "55A078"}

_L2_FAMILY = re.compile(r"^(55A|55C|27B|29B)(\d+)$")


def element_number(raw: str) -> str:
    """848 stays when it is written. A bare B/C/A number belongs to the 848 family. 29B is already complete."""
    text = " ".join(raw.split()).upper()
    if text.startswith("29B"):
        return text.replace(" ", "")
    if text.startswith("848"):
        rest = text[3:].strip()
        return f"848 {rest}"
    return f"848 {text}"


def l2_element_number(raw: str) -> str:
    """Pad 55A021 to 55A021. A one-digit end piece (55C1, 55A2, 55C2) stays short.

    Padding 55A2 would turn it into 55A002, which is already position 2.
    """
    text = "".join(str(raw or "").split()).upper()
    match = _L2_FAMILY.match(text)
    if not match:
        return text
    family, digits = match.group(1), match.group(2)
    if len(digits) == 1:
        return f"{family}{int(digits)}"
    return f"{family}{int(digits):03d}"


def sheet_rows() -> list[tuple[int, str]]:
    return [(pos, element_number(raw)) for pos, raw in sorted(_RAW.items())]


def l2_sheet_rows() -> list[tuple[int, str]]:
    return [(pos, l2_element_number(raw)) for pos, raw in sorted(_L2.items())]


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


def install_sheet(
    db: Session,
    electrolyzer: str,
    *,
    day: date | None = None,
    place_even_if_live: bool = False,
    rows: list[tuple[int, str]] | None = None,
) -> int:
    """Insert one handwritten sheet where that position is still empty.

    An open element already sitting on the position is left alone. The same number
    is not added twice on this electrolyzer. ``place_even_if_live`` still inserts a
    number that is already in service on the other electrolyzer.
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
    pending = [(pos, number) for pos, number in (rows if rows is not None else sheet_rows()) if pos not in occupied]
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


def realign_l2_sheet(db: Session, *, day: date | None = None) -> int:
    """Give L2 its own sheet. A cell that still shows the copied M2 number is renamed.

    A position the plant has already changed to some other number is left alone.
    Empty positions receive the L2 number. M2 is not touched.
    """
    from .assembly_integrity import elements_on_electrolyzer, is_open
    from .warehouse import compact_nr

    _align_blocks(db, "L2")
    m2_by_pos = {pos: compact_nr(number) for pos, number in sheet_rows()}
    wanted = l2_sheet_rows()
    open_by_pos: dict[int, models.Element] = {}
    open_numbers: set[str] = set()
    for el in elements_on_electrolyzer(db, "L2"):
        if not is_open(el) or not el.position:
            continue
        pos = _pos(el.position)
        if pos is None:
            continue
        open_by_pos.setdefault(pos, el)
        key = compact_nr(el.element_nr)
        if key:
            open_numbers.add(key)
    stamp = day or SHEET_DAY
    changed = 0
    for pos, number in wanted:
        key = compact_nr(number)
        current = open_by_pos.get(pos)
        if current is None:
            if not key or key in open_numbers:
                continue
            db.add(
                models.Element(
                    element_nr=number[:50],
                    electrolyzer="L2",
                    position=_position(pos),
                    assembly_date=stamp,
                    commissioning_date=stamp,
                    remarks="ACM-L2-sheet",
                )
            )
            open_numbers.add(key)
            changed += 1
            continue
        current_key = compact_nr(current.element_nr)
        if current_key == key:
            continue
        replaced = compact_nr(_L2_REPLACED.get(pos, ""))
        if current_key != m2_by_pos.get(pos) and current_key != replaced:
            continue
        if key in open_numbers:
            continue
        open_numbers.discard(current_key)
        current.element_nr = number[:50]
        open_numbers.add(key)
        changed += 1
    return changed


def install_m2_sheet(db: Session, *, day: date | None = None) -> int:
    """Install the M2 sheet on M2, and put L2's own sheet on L2."""
    added = install_sheet(db, "M2", day=day)
    added += realign_l2_sheet(db, day=day)
    return added


install_bluestar_sheets = install_m2_sheet

SHEETS_KEY = "l2_m2_sheets"


def install_sheets_once(db: Session) -> int:
    """The handwritten sheets are typed in once. Afterwards the plant's own changes to those cells stand.

    Run on every restart, a cell the plant had taken out was entered again as a new element.
    """
    from .assembly_integrity import elements_on_electrolyzer

    if db.get(models.AppOnce, SHEETS_KEY) is not None:
        return 0
    installed = any(elements_on_electrolyzer(db, name) for name in ("L2", "M2"))
    added = 0 if installed else install_m2_sheet(db)
    db.add(models.AppOnce(key=SHEETS_KEY, note=f"added {added}"))
    return added
