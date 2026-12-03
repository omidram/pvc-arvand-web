"""Parsers for plant Excel files used at PVC Arvand (SiteMan voltage, LIMS lab, assembly, TAFKIK)."""
from __future__ import annotations

import re
from datetime import date, datetime, time, timedelta
from io import BytesIO
from pathlib import Path
from typing import Any

from openpyxl import load_workbook

# ---------------------------------------------------------------------------
# Jalali (Persian) calendar helpers — sufficient for plant dates 1300–1500
# ---------------------------------------------------------------------------

def _div(a: int, b: int) -> int:
    return a // b


def jalali_to_gregorian(jy: int, jm: int, jd: int) -> date:
    """Convert Jalali y/m/d to Gregorian date (algorithm from jalaali-js)."""
    if jy > 979:
        gy = 1600
        jy -= 979
    else:
        gy = 621
    days = 365 * jy + _div(jy, 33) * 8 + _div((jy % 33) + 3, 4) + 78 + jd + (31 * (jm - 1) if jm < 7 else (186 + 30 * (jm - 7)))
    gy += 400 * _div(days, 146097)
    days %= 146097
    if days > 36524:
        gy += 100 * _div(days - 1, 36524)
        days = (days - 1) % 36524
        if days >= 365:
            days += 1
    gy += 4 * _div(days, 1461)
    days %= 1461
    if days > 365:
        gy += _div(days - 1, 365)
        days = (days - 1) % 365
    gd = days + 1
    sal_a = [0, 31, 29 if (gy % 4 == 0 and gy % 100 != 0) or (gy % 400 == 0) else 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]
    gm = 1
    while gm <= 12 and gd > sal_a[gm]:
        gd -= sal_a[gm]
        gm += 1
    return date(gy, gm, gd)


def gregorian_to_jalali(gy: int, gm: int, gd: int) -> tuple[int, int, int]:
    """Convert Gregorian y/m/d to Jalali (algorithm from jalaali-js)."""
    g_d_m = [0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334]
    if gy > 1600:
        jy = 979
        gy -= 1600
    else:
        jy = 0
        gy -= 621
    gy2 = gy + 1 if gm > 2 else gy
    days = (
        (365 * gy)
        + ((gy2 + 3) // 4)
        - ((gy2 + 99) // 100)
        + ((gy2 + 399) // 400)
        - 80
        + gd
        + g_d_m[gm - 1]
    )
    jy += 33 * (days // 12053)
    days %= 12053
    jy += 4 * (days // 1461)
    days %= 1461
    if days > 365:
        jy += (days - 1) // 365
        days = (days - 1) % 365
    if days < 186:
        jm = 1 + days // 31
        jd = 1 + (days % 31)
    else:
        jm = 7 + (days - 186) // 30
        jd = 1 + ((days - 186) % 30)
    return jy, jm, jd


def format_jalali_aria(d: date) -> str:
    """ARIAORMS FileDownloader date style: 1405-7-1 (no zero padding)."""
    jy, jm, jd = gregorian_to_jalali(d.year, d.month, d.day)
    return f"{jy}-{jm}-{jd}"


def parse_plant_date(value: Any) -> date | None:
    """Parse Jalali or Gregorian dates from plant Excel cells."""
    if value is None or value == "" or value == "*":
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = str(value).translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789"))
    text = re.sub(r"\.{2,}", ".", text.strip().strip("."))
    if not text or text in {"*", "―", "-", "—"}:
        return None
    # Excel serial number
    if isinstance(value, (int, float)) and 20000 < float(value) < 80000:
        try:
            return (datetime(1899, 12, 30) + timedelta(days=float(value))).date()
        except Exception:
            pass
    # YYYY-MM-DD or YYYY/MM/DD (Gregorian if year > 1600)
    m = re.match(r"^(\d{4})[./\-](\d{1,2})[./\-](\d{1,2})", text)
    if m:
        y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if y >= 1600:
            try:
                return date(y, mo, d)
            except ValueError:
                return None
        if 1300 <= y <= 1500:
            try:
                return jalali_to_gregorian(y, mo, d)
            except Exception:
                return None
    # YY.MM.DD Jalali short (e.g. 00.11.18 → 1400/11/18 if yy<=80 else 13yy)
    m = re.match(r"^(\d{1,2})[./\-](\d{1,2})[./\-](\d{1,2})$", text)
    if m:
        yy, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
        y = 1400 + yy if yy <= 80 else 1300 + yy
        try:
            return jalali_to_gregorian(y, mo, d)
        except Exception:
            return None
    # Persian month name + year e.g. آبان 1397
    persian_months = {
        "فروردین": 1, "فروزدین": 1,
        "اردیبهشت": 2, "اردیبهشتا": 2,
        "خرداد": 3,
        "تیر": 4,
        "مرداد": 5,
        "شهریور": 6,
        "مهر": 7,
        "آبان": 8, "ابان": 8,
        "آذر": 9, "اذر": 9,
        "دی": 10,
        "بهمن": 11,
        "اسفند": 12,
    }
    for name, mo in persian_months.items():
        if name in text:
            ym = re.search(r"(13|14)\d{2}", text)
            if not ym:
                continue
            # ARIAORMS header: "یکشنبه 5 ام مهر ماه 1405"
            day = 1
            day_m = re.search(rf"(\d{{1,2}})\s*(?:ام|م)?\s*{re.escape(name)}", text)
            if day_m:
                day = int(day_m.group(1))
            else:
                day_m = re.search(r"(\d{1,2})\s*ام", text)
                if day_m:
                    day = int(day_m.group(1))
            try:
                return jalali_to_gregorian(int(ym.group(0)), mo, day)
            except Exception:
                return None
    return None


def parse_plant_datetime(text: Any) -> datetime | None:
    if text is None:
        return None
    if isinstance(text, datetime):
        return text
    s = str(text).strip()
    # 1405/06/03 08:00
    m = re.match(r"^(\d{4})[./\-](\d{1,2})[./\-](\d{1,2})(?:\s+(\d{1,2}):(\d{2}))?", s)
    if m:
        d = parse_plant_date(f"{m.group(1)}/{m.group(2)}/{m.group(3)}")
        if not d:
            return None
        hh = int(m.group(4) or 0)
        mm = int(m.group(5) or 0)
        return datetime(d.year, d.month, d.day, hh, mm)
    d = parse_plant_date(s)
    if d:
        return datetime(d.year, d.month, d.day)
    return None


def parse_float_plant(value: Any) -> float | None:
    if value is None or value == "":
        return None
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)
    text = str(value).strip()
    # SiteMan: "3/02\nبهزاد..." or "494/4 بهزاد"
    text = text.split("\n", 1)[0].strip()
    text = re.split(r"\s+", text, maxsplit=1)[0]
    text = text.replace(",", ".").replace("/", ".")
    text = re.sub(r"[^\d.\-]", "", text)
    if not text or text in {".", "-", "-."}:
        return None
    try:
        return float(text)
    except ValueError:
        return None


def _sheet_rows(wb, sheet_name: str | None = None) -> list[list[Any]]:
    ws = wb[sheet_name] if sheet_name else wb[wb.sheetnames[0]]
    return [list(r) for r in ws.iter_rows(values_only=True)]


# ---------------------------------------------------------------------------
# 1) SiteMan / F2 / ARIAORMS LogSheets voltage Excel
# ---------------------------------------------------------------------------

_CELL_RE = re.compile(r"^(?P<el>[A-Za-z]+\d*)-(?P<pos>\d{1,3})\b")
# BlueStar / L2-M2 AriaORMS tags look like: 1-002[L2-001]
_CELL_BRACKET_RE = re.compile(r"\[(?P<el>[A-Za-z]+\d*)-(?P<pos>\d{1,3})\]")
_RECT_ITEM_RE = re.compile(r"^(?P<el>[A-Za-z]+\d+)\s*\[(?P<what>[^\]]+)\]", re.I)
_DATE_ROW_RE = re.compile(r"^\d{4}[./\-]\d{1,2}[./\-]\d{1,2}")
_EL_RE = re.compile(r"^(?P<el>[A-Za-z]+\d*)\[", re.I)
_EL_VOLTAGE_RE = re.compile(r"electrolyzer\s+voltage\s+(?P<el>[A-Za-z]+\d*)", re.I)
_EL_IN_TEXT_RE = re.compile(r"(?:ELECTROLYZER|EL)\s*(?P<el>[A-Za-z]+\d*)", re.I)


_CELL_SEARCH_RE = re.compile(r"(?P<el>[A-Ha-hJ-Mj-m]\d)-(?P<pos>\d{1,3})\b")


def _norm_tag(text: str) -> str:
    return (
        str(text)
        .replace("–", "-")
        .replace("—", "-")
        .replace("−", "-")
        .replace("\u200c", "")
        .strip()
    )


def _match_cell_tag(*texts: str):
    """Match cell tags like K2-001 or BlueStar 1-002[L2-001]."""
    for text in texts:
        if not text:
            continue
        cleaned = _norm_tag(text)
        m = _CELL_BRACKET_RE.search(cleaned)
        if m:
            return m
        m = _CELL_RE.match(cleaned)
        if m:
            return m
        m = _CELL_SEARCH_RE.search(cleaned)
        if m:
            return m
    return None


def _time_label(value: Any) -> str | None:
    """AriaORMS time headers: 06:00 text, Excel time, or a 1899-12-30 time serial."""
    if isinstance(value, datetime):
        if value.year >= 1990 and value.hour == 0 and value.minute == 0 and value.second == 0:
            return None
        return f"{value.hour:02d}:{value.minute:02d}"
    if isinstance(value, time):
        return f"{value.hour:02d}:{value.minute:02d}"
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        number = float(value)
        if 0 <= number < 1:
            minutes = int(round(number * 24 * 60))
            return f"{(minutes // 60) % 24:02d}:{minutes % 60:02d}"
        return None
    text = _norm_tag(value)
    m = re.match(r"^(\d{1,2}):(\d{2})(?::\d{2})?$", text)
    if not m:
        return None
    hour, minute = int(m.group(1)), int(m.group(2))
    if hour > 23 or minute > 59:
        return None
    return f"{hour:02d}:{minute:02d}"


def _banner_date(row: list[Any] | None) -> date | None:
    """A day-separator row: a plant date and no cell tag or measurement numbers."""
    found: date | None = None
    numbers = 0
    for cell in row or []:
        if cell is None or str(cell).strip() == "":
            continue
        if isinstance(cell, datetime) and cell.year < 1990:
            continue
        if isinstance(cell, time):
            continue
        if _match_cell_tag(str(cell)):
            return None
        parsed = parse_plant_date(cell)
        if parsed and parsed.year >= 2000:
            found = parsed
            continue
        if isinstance(cell, (int, float)) and not isinstance(cell, bool):
            numbers += 1
    if found and numbers == 0:
        return found
    return None


def _col_index(vals_lower: list[str], *names: str) -> int | None:
    for name in names:
        try:
            return vals_lower.index(name.lower())
        except ValueError:
            continue
    return None


def _detect_electrolyzer(*texts: str) -> str | None:
    for text in texts:
        if not text:
            continue
        for rx in (_EL_VOLTAGE_RE, _EL_RE, _EL_IN_TEXT_RE, _CELL_RE):
            m = rx.search(text)
            if m:
                return m.group("el").upper()
    return None


def _is_ka_row(key: str, unit: str) -> bool:
    """LogSheets load row: electrolyzer current in kA, not temperature, voltage, or density."""
    if any(word in key for word in ("temperature", "concentration", "voltage", "volt", "density", "conc")):
        return False
    compact_unit = re.sub(r"[^a-z]", "", (unit or "").lower())
    if compact_unit in {"ka", "kamp", "kiloampere", "kiloamp"}:
        return True
    compact = re.sub(r"[\s\-]+", "", key)
    if "load" in key or compact.startswith("load"):
        return True
    if any(word in key for word in ("current", "strom", "جریان", "آمپر")):
        return True
    return "itotal" in compact or "igesamt" in compact


def _ka_value(value: float, unit: str) -> float:
    """Ampere readings above 100 are the same current expressed in A, not kA."""
    compact_unit = re.sub(r"[^a-z]", "", (unit or "").lower())
    if compact_unit in {"a", "amp", "ampere"} and value > 100:
        return value / 1000.0
    return value


def parse_voltage_excel(content: bytes) -> dict[str, Any]:
    """Parse SiteMan / F2 / ARIAORMS LogSheetsReports Excel exports.

    ARIAORMS wide layout (typical):
      No | Unit | Equipment | Tag | Parameter | Unit | Normal Range | 02:00 | 06:00 | …
    Rows: "Electrolyzer voltage A2" (total) + "A2-001" … element cells.
    """
    wb = load_workbook(BytesIO(content), data_only=True, read_only=True)
    parsed_sheets: list[dict[str, Any]] = []
    try:
        for name in wb.sheetnames:
            lower = name.lower()
            if "siteman" in lower or "whit" in lower:
                continue
            one = _parse_voltage_rows(_sheet_rows(wb, name))
            one["sheet"] = name
            parsed_sheets.append(one)
    finally:
        wb.close()
    return _merge_voltage_parses(parsed_sheets)


def _parse_voltage_rows(rows: list[list[Any]]) -> dict[str, Any]:

    reading_date: date | None = None
    for row in rows[:12]:
        for cell in row or []:
            if cell is None:
                continue
            d = parse_plant_date(cell)
            if d:
                reading_date = d
                break
        if reading_date:
            break

    header_idx = None
    time_cols: dict[int, str] = {}
    tag_col: int | None = None
    param_col: int | None = None
    equip_col: int | None = None
    unit_col: int | None = None
    for i, row in enumerate(rows):
        vals = [str(c).strip() if c is not None else "" for c in row]
        vals_lower = [v.lower() for v in vals]
        if "parameter" not in vals_lower and "tag" not in vals_lower:
            continue
        tag_col = _col_index(vals_lower, "tag")
        param_col = _col_index(vals_lower, "parameter")
        equip_col = _col_index(vals_lower, "equipment")
        unit_hits = [j for j, v in enumerate(vals_lower) if v == "unit"]
        unit_col = unit_hits[-1] if unit_hits else None
        # SiteMan legacy: Parameter often in column 1 without named Tag
        if param_col is None and tag_col is None and len(vals) > 1:
            param_col = 1
            equip_col = equip_col if equip_col is not None else 0
        for j, cell in enumerate(row):
            label = _time_label(cell)
            if label:
                time_cols[j] = label
        if time_cols and (param_col is not None or tag_col is not None):
            header_idx = i
            break

    if header_idx is None:
        return {"error": "Header row with Parameter/Tag / time columns not found", "readings": [], "totals": {}}

    electrolyzer = None
    readings: list[dict[str, Any]] = []
    totals: dict[str, Any] = {}
    total_slots: dict[tuple[str, str], dict[str, Any]] = {}
    operators: set[str] = set()
    out_of_range: list[dict[str, Any]] = []

    for row in rows[header_idx + 1 :]:
        if not row or all(c is None or str(c).strip() == "" for c in row):
            continue

        # Each day is its own block. The date may sit in any column, including on the repeated header.
        header_vals = [str(c).strip().lower() if c is not None else "" for c in row]
        if "parameter" in header_vals and any(_time_label(c) for c in row):
            banner = _banner_date(row)
            if banner:
                reading_date = banner
            continue
        banner = _banner_date(row)
        if banner:
            reading_date = banner
            continue

        def _cell(idx: int | None) -> str:
            if idx is None or idx >= len(row) or row[idx] is None:
                return ""
            return str(row[idx]).strip()

        equipment = _cell(equip_col if equip_col is not None else 0)
        tag = _cell(tag_col)
        parameter = _cell(param_col if param_col is not None else (1 if equip_col is None else None))
        label = parameter or tag
        if not label or label.lower() in {"parameter", "tag"}:
            continue

        if not electrolyzer:
            electrolyzer = _detect_electrolyzer(equipment, tag, parameter, label)

        # Extract operator from SiteMan-style cells
        for j in time_cols:
            raw = row[j] if j < len(row) else None
            if isinstance(raw, str) and "\n" in raw:
                op = raw.split("\n", 1)[1].strip()
                if op:
                    operators.add(op)

        key = label.lower()
        unit_text = _cell(unit_col).lower()
        # Load / total-voltage rows must not be stored as a cell, even if the tag looks like A1-001.
        if _is_ka_row(key, unit_text) or any(
            phrase in key for phrase in ("electrolyzer voltage", "total voltage", "totale voltage")
        ):
            cell_m = None
        else:
            cell_m = _match_cell_tag(label, tag, parameter)
        if cell_m:
            pos_raw = cell_m.group("pos")
            el = cell_m.group("el").upper()
            electrolyzer = electrolyzer or el
            pos = pos_raw.lstrip("0") or "0"
            for j, tlabel in time_cols.items():
                raw = row[j] if j < len(row) else None
                voltage = parse_float_plant(raw)
                if voltage is None:
                    continue
                # skip absurd totals mistaken as cells
                if voltage > 20:
                    continue
                entry = {
                    "electrolyzer": el,
                    "position": pos,
                    "element_nr": f"{el}-{pos_raw.zfill(3) if pos_raw.isdigit() else pos_raw}",
                    "time": tlabel,
                    "voltage": voltage,
                    "date": reading_date.isoformat() if reading_date else None,
                }
                readings.append(entry)
                # Normal Range column often sits just before first time slot
                if time_cols:
                    first_time = min(time_cols.keys())
                    nr_idx = first_time - 1
                    if nr_idx >= 0 and nr_idx < len(row):
                        limit = parse_float_plant(row[nr_idx])
                        # ARIAORMS shows "-3.5" as max delta style; flag high cell voltage
                        if limit is not None and limit < 0 and voltage >= abs(limit):
                            out_of_range.append({**entry, "normal_range": limit})
            continue

        # Aggregate / plant rows (total voltage, temps, load)
        el_from_label = _detect_electrolyzer(label, tag, parameter, equipment)
        if el_from_label:
            electrolyzer = electrolyzer or el_from_label
        day_iso = reading_date.isoformat() if reading_date else ""
        for j, tlabel in time_cols.items():
            raw = row[j] if j < len(row) else None
            voltage = parse_float_plant(raw)
            if voltage is None:
                continue
            slot = total_slots.setdefault(day_iso + "|" + tlabel, {"date": day_iso or None, "time": tlabel})
            if "electrolyzer voltage" in key or "totale voltage" in key or "total voltage" in key:
                if "rack a" in key:
                    slot["rack_a"] = voltage
                elif "rack b" in key:
                    slot["rack_b"] = voltage
                else:
                    slot["total"] = voltage
                totals.setdefault(tlabel, {})
                totals[tlabel].update({k: slot[k] for k in ("rack_a", "rack_b", "total") if k in slot})
            elif "average rack" in key:
                if re.search(r"rack\s*a\b", key):
                    slot["rack_a_avg"] = voltage
                elif re.search(r"rack\s*b\b", key):
                    slot["rack_b_avg"] = voltage
            elif "anolyte temperature" in key:
                slot["anolyte_temp"] = voltage
            elif "catholyte temperature" in key:
                slot["catholyte_temp"] = voltage
            elif "catholyte concentration" in key:
                slot["catholyte_conc"] = voltage
            elif _is_ka_row(key, unit_text):
                slot["load"] = _ka_value(voltage, unit_text)

    slot_dates = {s.get("date") for s in total_slots.values() if s.get("date")}
    return {
        "sheet": None,
        "electrolyzer": electrolyzer,
        "reading_date": reading_date.isoformat() if reading_date else None,
        "operators": sorted(operators),
        "readings": readings,
        "totals": totals,
        "total_slots": list(total_slots.values()),
        "out_of_range": out_of_range,
        "imported_cells": len(readings),
        "times": sorted(set(time_cols.values())),
        "dates": sorted({r["date"] for r in readings if r.get("date")} | slot_dates),
    }


def _merge_voltage_parses(parts: list[dict[str, Any]]) -> dict[str, Any]:
    """Keep every sheet. L2/M2 workbooks often hide the full history behind the first tab."""
    useful = [part for part in parts if part.get("readings") or part.get("total_slots")]
    if not useful:
        if parts:
            return parts[0]
        return {"error": "Header row with Parameter/Tag / time columns not found", "readings": [], "totals": {}}
    readings: dict[tuple, dict[str, Any]] = {}
    for part in useful:
        for row in part.get("readings") or []:
            key = (row.get("electrolyzer"), row.get("position"), row.get("date"), row.get("time"))
            readings[key] = row
    slots: dict[tuple, dict[str, Any]] = {}
    for part in useful:
        for slot in part.get("total_slots") or []:
            key = (slot.get("date"), slot.get("time"))
            current = slots.get(key, {"date": slot.get("date"), "time": slot.get("time")})
            for field, value in slot.items():
                if value is not None:
                    current[field] = value
            slots[key] = current
    dates = sorted(
        {row["date"] for row in readings.values() if row.get("date")}
        | {slot.get("date") for slot in slots.values() if slot.get("date")}
    )
    return {
        "sheet": ", ".join(part.get("sheet") or "" for part in useful),
        "electrolyzer": next((part.get("electrolyzer") for part in useful if part.get("electrolyzer")), None),
        "reading_date": dates[-1] if dates else useful[-1].get("reading_date"),
        "operators": sorted({op for part in useful for op in (part.get("operators") or [])}),
        "readings": list(readings.values()),
        "totals": {},
        "total_slots": list(slots.values()),
        "out_of_range": [item for part in useful for item in (part.get("out_of_range") or [])],
        "imported_cells": len(readings),
        "times": sorted({row.get("time") for row in readings.values() if row.get("time")}),
        "dates": dates,
    }


def parse_rectifier_excel(content: bytes) -> dict[str, Any]:
    """Parse Rectifier Room Train log sheets.

    Keeps only DC bus voltage and current (kA). Status and temperature rows
    stay out of the cell-voltage tables.
    """
    wb = load_workbook(BytesIO(content), data_only=True, read_only=True)
    preferred = None
    for name in wb.sheetnames:
        lower = name.lower()
        if "siteman" in lower or "whit" in lower:
            continue
        preferred = name
        break
    if preferred is None:
        preferred = wb.sheetnames[0]
    rows = _sheet_rows(wb, preferred)
    wb.close()

    reading_date: date | None = None
    time_cols: dict[int, str] = {}
    param_col = 1
    header_found = False
    slots: dict[tuple[str, str, str], dict[str, Any]] = {}

    for row in rows:
        if not row or all(c is None or str(c).strip() == "" for c in row):
            continue
        first_text = ""
        for cell in row[:3]:
            if cell is not None and str(cell).strip():
                first_text = str(cell).strip()
                break
        if _DATE_ROW_RE.match(first_text):
            parsed_day = parse_plant_date(first_text)
            if parsed_day:
                reading_date = parsed_day
            continue
        vals = [str(c).strip() if c is not None else "" for c in row]
        vals_lower = [v.lower() for v in vals]
        if "parameter" in vals_lower and any(re.match(r"^\d{1,2}:\d{2}$", v) for v in vals):
            found = _col_index(vals_lower, "parameter")
            if found is not None:
                param_col = found
            time_cols = {j: v for j, v in enumerate(vals) if re.match(r"^\d{1,2}:\d{2}$", v)}
            header_found = bool(time_cols)
            continue
        if not header_found or not time_cols or reading_date is None:
            continue
        if param_col >= len(row) or row[param_col] is None:
            continue
        parameter = str(row[param_col]).strip()
        match = _RECT_ITEM_RE.match(parameter)
        if not match:
            continue
        what = match.group("what").lower()
        if "voltage" in what and "vdc" in what:
            field = "voltage_vdc"
        elif "current" in what and "ka" in what:
            field = "current_ka"
        else:
            continue
        electrolyzer = match.group("el").upper()
        day = reading_date.isoformat()
        for col, tlabel in time_cols.items():
            raw = row[col] if col < len(row) else None
            value = parse_float_plant(raw)
            if value is None:
                continue
            slot = slots.setdefault(
                (electrolyzer, day, tlabel),
                {
                    "electrolyzer": electrolyzer,
                    "date": day,
                    "time": tlabel,
                    "voltage_vdc": None,
                    "current_ka": None,
                },
            )
            slot[field] = value

    if not header_found:
        return {"error": "Header row with Parameter/Tag / time columns not found", "rows": []}
    return {"sheet": preferred, "rows": list(slots.values()), "error": None}


# ---------------------------------------------------------------------------
# 2) Hierarchical lab analysis Excel
# ---------------------------------------------------------------------------

_ANALYTE_KEYS = {"NaOH", "NaCl", "NaClO3", "Ni", "Fe", "NaOCl", "HCl", "pH", "Na2SO4", "Na2CO3"}


def parse_lab_analysis_excel(content: bytes) -> dict[str, Any]:
    wb = load_workbook(BytesIO(content), data_only=True, read_only=True)
    rows = _sheet_rows(wb)
    wb.close()

    samples: list[dict[str, Any]] = []
    ctx: dict[str, Any] = {
        "unit_category": None,
        "unit_tag": None,
        "sc_no": None,
        "fluid": None,
        "sampling": None,
        "remark": None,
    }
    current_params: dict[str, Any] = {}
    current_meta: dict[str, Any] = {}

    def flush():
        nonlocal current_params, current_meta
        if not ctx["sampling"] or not current_params:
            current_params = {}
            current_meta = {}
            return
        fluid = (ctx["fluid"] or "").lower()
        if "caustic" in fluid:
            analysis_type = "caustic_feed"
        elif "anolyt" in fluid:
            analysis_type = "anolyte"
        elif "katholyt" in fluid or "catholyte" in fluid:
            analysis_type = "catholyte"
        elif "brine" in fluid or "sole" in fluid:
            analysis_type = "pure_brine"
        elif "chlor" in fluid:
            analysis_type = "chlorine_gas"
        elif "hcl" in fluid:
            analysis_type = "hcl"
        else:
            analysis_type = "caustic_feed"
        dt = parse_plant_datetime(ctx["sampling"])
        params = dict(current_params)
        params["_meta"] = {
            "unit_category": ctx["unit_category"],
            "unit_tag": ctx["unit_tag"],
            "sc_no": ctx["sc_no"],
            "fluid": ctx["fluid"],
            "remark_supervisor": ctx["remark"],
            "specs": current_meta.get("specs", {}),
            "methods": current_meta.get("methods", {}),
        }
        samples.append(
            {
                "analysis_type": analysis_type,
                "scope": "sub_plant",
                "sub_plant": ctx["unit_tag"] or "Train 1",
                "date": dt.isoformat() if dt else None,
                "time": dt.strftime("%H:%M") if dt else None,
                "parameters": params,
            }
        )
        current_params = {}
        current_meta = {"specs": {}, "methods": {}}

    for row in rows:
        cells = [c for c in row if c is not None and str(c).strip() != ""]
        if not cells:
            continue
        # Flatten row text for context lines
        joined = " | ".join(str(c) for c in row if c is not None)
        joined_clean = re.sub(r"<[^>]+>", "", joined)

        if "Unit Category:" in joined_clean:
            flush()
            ctx["unit_category"] = joined_clean.split("Unit Category:", 1)[1].strip().split("|")[0].strip()
            continue
        if "Unit Tag:" in joined_clean:
            flush()
            ctx["unit_tag"] = joined_clean.split("Unit Tag:", 1)[1].strip().split("|")[0].strip()
            continue
        if "SCNo:" in joined_clean:
            flush()
            sc = joined_clean.split("SCNo:", 1)[1]
            sc = re.sub(r"<[^>]+>", "", sc).strip()
            ctx["sc_no"] = sc.split("|")[0].strip()
            continue
        if "Sampling Time:" in joined_clean:
            flush()
            rest = joined_clean.split("Sampling Time:", 1)[1]
            rest = re.sub(r"<[^>]+>", "", rest)
            # 1405/06/03 08:00 Fluid : Caustic
            m = re.match(r"\s*([0-9./\-: ]+?)\s*(?:Fluid\s*:?\s*(.+))?$", rest.strip(), re.I)
            if m:
                ctx["sampling"] = m.group(1).strip()
                if m.group(2):
                    ctx["fluid"] = m.group(2).strip()
            else:
                ctx["sampling"] = rest.strip()
            current_params = {}
            current_meta = {"specs": {}, "methods": {}}
            continue
        if "Remark Supervisor:" in joined_clean:
            ctx["remark"] = joined_clean.split("Remark Supervisor:", 1)[1].strip()
            continue
        if "Analysis" in joined_clean and "Unit Measurement" in joined_clean:
            continue

        # Analyte row: name in col ~5-6, value, unit, spec, method
        # From sample: blank cols then NaOH, O.S, wt%, 31-33, method
        name = None
        value = None
        unit = None
        spec = None
        method = None
        nonempty = [(i, c) for i, c in enumerate(row) if c is not None and str(c).strip() != ""]
        if len(nonempty) >= 2:
            # find analyte name among known keys
            for i, c in nonempty:
                token = str(c).strip()
                token_key = token.replace(" ", "")
                if token_key in _ANALYTE_KEYS or token in _ANALYTE_KEYS:
                    name = token_key if token_key in _ANALYTE_KEYS else token
                    # next cells
                    rest = [x for j, x in nonempty if j > i]
                    if rest:
                        value = rest[0]
                    if len(rest) > 1:
                        unit = str(rest[1]).strip()
                    if len(rest) > 2:
                        spec = str(rest[2]).strip()
                    if len(rest) > 3:
                        method = str(rest[3]).strip()
                    break
        if name:
            raw_val = str(value).strip() if value is not None else None
            num = parse_float_plant(raw_val) if raw_val and raw_val.upper() not in {"O.S", "OS", "N/A", "ND"} else None
            current_params[name] = num if num is not None else (raw_val or "O.S")
            current_meta.setdefault("specs", {})[name] = spec
            current_meta.setdefault("methods", {})[name] = method
            if unit:
                current_meta.setdefault("units", {})[name] = unit

    flush()
    return {"samples": samples, "imported_samples": len(samples)}


# ---------------------------------------------------------------------------
# 3) Assembly / install / dismantle Excel
# ---------------------------------------------------------------------------

def _ymd_from_row(row: list[Any], day_i: int, month_i: int, year_i: int) -> date | None:
    if year_i >= len(row):
        return None
    y = row[year_i] if year_i < len(row) else None
    m = row[month_i] if month_i < len(row) else None
    d = row[day_i] if day_i < len(row) else None
    if y in (None, "") or m in (None, "") or d in (None, ""):
        return None
    try:
        yi, mi, di = int(y), int(m), int(d)
    except (TypeError, ValueError):
        return parse_plant_date(f"{y}/{m}/{d}")
    if yi <= 0 or mi <= 0 or di <= 0:
        return None
    if yi < 100:
        yi = 1400 + yi if yi <= 80 else 1300 + yi
    try:
        if yi < 1600:
            if not 1300 <= yi <= 1500:
                return None
            return jalali_to_gregorian(yi, mi, di)
        if not 1990 <= yi <= 2045:
            return None
        return date(yi, mi, di)
    except Exception:
        return None


ASSEMBLY_FROM_YEAR = None  # keep every C90 year in the workbook
DENORA_SHELL = "دنوار(ایتالیا)"
BLUESTAR_SHELL = "بلو استار (چین)"
BLUESTAR_ELECTROLYZERS = {"M2", "L2"}
C90_FINAL_EXCEL = "final-excel.xlsx"
C90_ORIGINAL_REMARK = "اوریجینال-پوشش دهی نشده است"
C90_ORIGINAL_SHELL = "دنورا"
_COATING_SHARED_RE = re.compile(r"^آند\s*و\s*کاتد\s*(.*)$")
_COATING_SPLIT_RE = re.compile(
    r"^(آند|کاتد)\s+(.+?)\s*(?:-|–|ـ|و)\s*(آند|کاتد)\s*(.+)$"
)
_C90_SPLIT_RE = re.compile(
    r"(آند)\s*(.+?)\s*[-–ـ/]\s*(کاتد)\s*(.+)$"
)
_C90_SPLIT_REV_RE = re.compile(
    r"(کاتد)\s*(.+?)\s*[-–ـ/]\s*(آند)\s*(.+)$"
)
_C90_SPLIT_SPACE_RE = re.compile(
    r"^(آند)\s+(.+?)\s+(کاتد)\s+(.+)$"
)
_C90_PAREN_DENORA_RE = re.compile(r"[\(（]\s*دنو[راو]*\s*[\)）]")
_C90_ORIGINAL_DENORA_RE = re.compile(r"original\s*[\(（]\s*دنو[راو]*\s*[\)）]", re.I)


def _fold_coating(text: str) -> str:
    text = text.replace("ي", "ی").replace("ك", "ک").replace("کاند", "کاتد")
    text = text.replace("وکاتد", "و کاتد").replace("وآند", "و آند")
    return re.sub(r"\s+", " ", text).strip()


def is_c90_final_excel(filename: str | None) -> bool:
    """These coating / membrane-use rules apply only to final-excel.xlsx uploads."""
    name = Path(str(filename or "")).name.strip().lower().replace(" ", "")
    return name == C90_FINAL_EXCEL


def _c90_is_original_denora(part: str) -> bool:
    text = _fold_coating(part)
    if not text:
        return False
    if _C90_ORIGINAL_DENORA_RE.search(text):
        leftover = _C90_ORIGINAL_DENORA_RE.sub("", text)
        leftover = re.sub(r"[\s\-_/]+", "", leftover)
        return leftover in {"", "آند", "کاتد"}
    if _C90_PAREN_DENORA_RE.search(text):
        leftover = _C90_PAREN_DENORA_RE.sub("", text)
        leftover = re.sub(r"original", "", leftover, flags=re.I)
        leftover = re.sub(r"[\s\-_/]+", "", leftover)
        return leftover in {"", "آند", "کاتد"}
    return False


def _c90_company(part: str | None) -> str | None:
    text = _fold_coating(part or "")
    if not text or _c90_is_original_denora(text):
        return None
    text = re.sub(r"^شرکت\s+", "", text).strip(" -/")
    return text[:100] or None


def parse_c90_coating_company(value: Any) -> dict[str, Any]:
    """Map «شرکت پوشش دهنده» for final-excel.xlsx.

    Company-only → both anode/cathode coating.
    «آند X - کاتد Y» → each side.
    دنورا in parentheses / original(دنورا) → original shell + remark, no recoating company.
    """
    empty = {
        "anode_coating": None,
        "cathode_coating": None,
        "anode_original": False,
        "cathode_original": False,
    }
    raw = _clean_code(value)
    if not raw:
        return empty
    # Newest rule: a name inside parentheses is used as a normal name; the
    # parentheses are dropped (آند (دنورا) - کاتد آتیه پردازان → anode coating دنورا).
    text = _fold_coating(raw)
    text = re.sub(r"[\(（]\s*([^()（）]*?)\s*[\)）]", r" \1 ", text)
    text = re.sub(r"\boriginal\b", " ", text, flags=re.I)
    text = re.sub(r"\s+", " ", text).strip()
    shared = _COATING_SHARED_RE.match(text)
    if shared:
        rest = shared.group(1).strip()
        if _c90_is_original_denora(rest):
            return {**empty, "anode_original": True, "cathode_original": True}
        company = _c90_company(rest)
        return {**empty, "anode_coating": company, "cathode_coating": company}

    def sides(anode_part: str, cathode_part: str) -> dict[str, Any]:
        return {
            "anode_coating": _c90_company(anode_part),
            "cathode_coating": _c90_company(cathode_part),
            "anode_original": _c90_is_original_denora(anode_part),
            "cathode_original": _c90_is_original_denora(cathode_part),
        }

    matched = _C90_SPLIT_RE.search(text)
    if not matched:
        spaced = _C90_SPLIT_SPACE_RE.match(text)
        if spaced and spaced.group(2).strip() not in {"و"}:
            matched = spaced
    if matched:
        return sides(matched.group(2), matched.group(4))
    matched = _C90_SPLIT_REV_RE.search(text)
    if matched:
        return sides(matched.group(4), matched.group(2))
    if _c90_is_original_denora(text):
        return {**empty, "anode_original": True, "cathode_original": True}
    company = _c90_company(text)
    return {**empty, "anode_coating": company, "cathode_coating": company}


def split_coating_company(value: Any) -> tuple[str | None, str | None]:
    """Map «شرکت پوشش دهنده» onto Anode Coating / Cathode Coating.

    A shared phrase «آند و کاتد تعمیراتی دنورا» becomes «آند تعمیراتی دنورا»
    on the anode and «کاتد تعمیراتی دنورا» on the cathode. Mixed phrases
    (آند دنورا - کاتد آنکان) stay on the matching electrode.
    """
    raw = _clean_code(value)
    if not raw:
        return None, None
    text = _fold_coating(raw)

    def clip(part: str | None) -> str | None:
        part = (part or "").strip(" -/")
        return part[:100] or None

    shared = _COATING_SHARED_RE.match(text)
    if shared and not re.match(r"^(آند|کاتد)\b", shared.group(1).strip()):
        rest = shared.group(1).strip()
        return clip(f"آند {rest}".strip()), clip(f"کاتد {rest}".strip())
    matched = _COATING_SPLIT_RE.match(text)
    if matched and matched.group(1) != matched.group(3):
        parts = {
            matched.group(1): clip(matched.group(2)),
            matched.group(3): clip(matched.group(4)),
        }
        return parts.get("آند"), parts.get("کاتد")
    both = clip(text)
    return both, both


def shell_for_electrolyzer(electrolyzer: str | None) -> str | None:
    if not electrolyzer:
        return None
    code = str(electrolyzer).strip().upper()
    if not code or code in {"0", "NO", "REJ", "―", "-", "—"}:
        return None
    if code in BLUESTAR_ELECTROLYZERS:
        return BLUESTAR_SHELL
    return DENORA_SHELL


def _jalali_year_cell(row: list[Any], ymd: tuple[int, int, int] | None) -> int | None:
    if not ymd:
        return None
    year_i = ymd[2]
    if year_i >= len(row):
        return None
    try:
        year = int(row[year_i])
    except (TypeError, ValueError):
        return None
    if year < 100:
        year = 1400 + year if year <= 80 else 1300 + year
    return year


def _pad_cell_position(value: Any) -> str | None:
    text = _clean_code(value)
    if text and re.fullmatch(r"\d{1,3}", text):
        number = int(text)
        if 1 <= number <= 168:
            return f"{number:03d}"
    return text


def _compact_header(value: Any) -> str:
    """Header match key with spaces removed. Assembly column names rely on this."""
    text = "" if value is None else str(value)
    text = text.replace("\u200c", "").replace("ي", "ی").replace("ك", "ک").replace("آ", "ا").replace("أ", "ا")
    return re.sub(r"\s+", "", text).lower()


def _clean_code(value: Any) -> str | None:
    if value is None or value == "":
        return None
    if isinstance(value, float) and value.is_integer():
        text = str(int(value))
    elif isinstance(value, int) and not isinstance(value, bool):
        text = str(value)
    else:
        text = re.sub(r"\s+", " ", str(value)).strip()
    if not text or text in {"*", "―", "-", "—", "XXXXX", "xxxxx"}:
        return None
    return text


def ensure_electrode_serial_prefix(code: str | None, kind: str) -> str | None:
    """If the serial is digits-only, prefix A (anode) or C (cathode).

    Plant rule for assembly / electrode master lists: numeric-only barcodes
    must become A123 / C123 so they match Access and segregation joins.
    """
    if not code:
        return code
    compact = re.sub(r"\s+", "", str(code))
    if not compact:
        return None
    if any(ch.isalpha() for ch in compact):
        return code.strip() if isinstance(code, str) else compact
    digits = compact.replace(".", "", 1) if compact.count(".") == 1 else compact
    if not digits.isdigit():
        return code.strip() if isinstance(code, str) else compact
    # Prefer integer form without trailing .0
    if compact.endswith(".0") and compact[:-2].isdigit():
        compact = compact[:-2]
    prefix = "A" if kind == "anode" else "C"
    return f"{prefix}{compact}"


def _assembly_columns(header: list[Any], sub: list[Any] | None) -> dict[str, Any] | None:
    keys = [_compact_header(cell) for cell in header]
    blob = " ".join(keys)
    if "anode" not in blob and "cathode" not in blob:
        return None
    if not any(token in blob for token in ("مونتاژ", "شمارهالمنت", "دیمونتاژ", "نصب", "تاریخ")):
        return None

    def find(pred) -> int | None:
        for index, key in enumerate(keys):
            if key and pred(key):
                return index
        return None

    def ymd_at(start: int | None) -> tuple[int, int, int] | None:
        if start is None:
            return None
        sub_key = _compact_header(sub[start]) if sub and start < len(sub) else ""
        if sub_key in {"روز", "day"}:
            return start, start + 1, start + 2
        return None

    status_cols = [index for index, key in enumerate(keys) if key == "وضعیت"]
    # C90 workshop date is stored as «تاریخ مونتاژ در C90» (user: تاریخ نصب در C90).
    c90_at = find(lambda key: "c90" in key and "تاریخ" in key) or find(
        lambda key: "دیمونتاژ" not in key and "مونتاژ" in key and "تاریخ" in key
    )
    install_at = find(lambda key: "نصب" in key and "تاریخ" in key and "c90" not in key)
    dismantle_at = find(lambda key: "دیمونتاژ" in key or ("دی" in key and "مونتاژ" in key and "تاریخ" in key))
    columns: dict[str, Any] = {
        "anode": find(lambda key: key == "anode" or key.startswith("anode")),
        "cathode": find(lambda key: key == "cathode" or key.startswith("cathode")),
        "membrane_type": find(lambda key: "نوعممبران" in key or "membranetype" in key),
        "membrane_use": find(lambda key: "استفاده" in key or "اسفاده" in key or "ممبراننو" in key),
        "membrane_nr": find(lambda key: "کدممبران" in key or "شمارهوکد" in key),
        "element_nr": find(lambda key: "شمارهالمنت" in key or key in {"elementnr", "element_nr"}),
        "electrolyzer": find(
            lambda key: key in {"el", "electrolyzer", "elektrolyseur"}
            or ("الکترولایزر" in key and "موقعیت" not in key and "تاریخ" not in key)
        ),
        "position": find(lambda key: "موقعیت" in key or key in {"position", "p"}),
        # This workbook names the coating-company column «وضعیت», not «پوشش».
        "coating": find(lambda key: "پوشش" in key) or (status_cols[0] if status_cols else None),
        "status": find(lambda key: "وضعیتفعلی" in key or key in {"وضعیتفعلیالمان", "status"}),
        # Exact «توضیحات» / reason — not «توضیحات آند|کاتد».
        "notes": find(
            lambda key: key in {"توضیحات", "ملاحظات"}
            or "دلیل" in key
            or "decommissionreason" in key
        ),
        "anode_remark": find(
            lambda key: "anoderemark" in key
            or "توضیحاتاند" in key
            or ("توضیح" in key and "اند" in key and "کاتد" not in key)
        ),
        "cathode_remark": find(
            lambda key: "cathoderemark" in key
            or "توضیحاتکاتد" in key
            or ("توضیح" in key and "کاتد" in key)
        ),
        "assembly_ymd": ymd_at(c90_at),
        "install_ymd": ymd_at(install_at),
        "dismantle": dismantle_at,
        "source": status_cols[0] if status_cols else None,
        "site": status_cols[1] if len(status_cols) > 1 else None,
    }
    if columns["anode"] is None and columns["element_nr"] is None:
        return None
    return columns


def normalize_membrane_use(value: Any, *, profile: str = "default") -> str | None:
    """Assembly sheet codes: N = new membrane, N2 = reused / repaired."""
    text = _clean_code(value)
    if not text:
        return None
    key = text.upper().replace(" ", "")
    if profile == "c90_final":
        if key == "N":
            return "نو"
        if key == "N2":
            return "reused"
        return text
    if key == "N":
        return "New"
    if key == "N2":
        return "Reused"
    return text


def _cell(row: list[Any], index: int | None) -> Any:
    if index is None or index >= len(row):
        return None
    return row[index]


def _join_remark(*parts: str | None) -> str | None:
    seen: list[str] = []
    for part in parts:
        text = (part or "").strip()
        if text and text not in seen:
            seen.append(text)
    return "\n".join(seen) if seen else None


def _parse_assembly_sheet(
    rows: list[list[Any]], *, from_year: int | None = ASSEMBLY_FROM_YEAR, profile: str = "default"
) -> list[dict[str, Any]] | None:
    header_at = None
    columns = None
    for index, row in enumerate(rows[:12]):
        sub = rows[index + 1] if index + 1 < len(rows) else None
        found = _assembly_columns(row, sub)
        if found:
            header_at = index
            columns = found
            break
    if columns is None or header_at is None:
        return None

    data_at = header_at + (2 if columns["assembly_ymd"] or columns["install_ymd"] else 1)
    elements: list[dict[str, Any]] = []
    for row in rows[data_at:]:
        if not row:
            continue
        anode = ensure_electrode_serial_prefix(_clean_code(_cell(row, columns["anode"])), "anode")
        cathode = ensure_electrode_serial_prefix(_clean_code(_cell(row, columns["cathode"])), "cathode")
        element_nr = _clean_code(_cell(row, columns["element_nr"]))
        if not anode and not cathode and not element_nr:
            continue
        if from_year is not None:
            c90_year = _jalali_year_cell(row, columns["assembly_ymd"])
            if c90_year is None or c90_year < from_year:
                continue
        membrane_type = _clean_code(_cell(row, columns["membrane_type"]))
        membrane_use = normalize_membrane_use(_clean_code(_cell(row, columns["membrane_use"])), profile=profile)
        membrane_nr = _clean_code(_cell(row, columns["membrane_nr"]))
        electrolyzer = _clean_code(_cell(row, columns["electrolyzer"]))
        if electrolyzer:
            electrolyzer = electrolyzer.upper()
        position = _pad_cell_position(_cell(row, columns["position"]))
        coating_raw = _cell(row, columns.get("coating"))
        if profile == "c90_final":
            coating = parse_c90_coating_company(coating_raw)
            anode_coating = coating["anode_coating"]
            cathode_coating = coating["cathode_coating"]
            plant_shell = shell_for_electrolyzer(electrolyzer)
            anode_shell = C90_ORIGINAL_SHELL if coating["anode_original"] else plant_shell
            cathode_shell = C90_ORIGINAL_SHELL if coating["cathode_original"] else plant_shell
        else:
            anode_coating, cathode_coating = split_coating_company(coating_raw)
            plant_shell = shell_for_electrolyzer(electrolyzer)
            anode_shell = plant_shell
            cathode_shell = plant_shell
            coating = {"anode_original": False, "cathode_original": False}
        assembly = _ymd_from_row(row, *columns["assembly_ymd"]) if columns["assembly_ymd"] else None
        installed = _ymd_from_row(row, *columns["install_ymd"]) if columns["install_ymd"] else None
        dismantle = parse_plant_date(_cell(row, columns["dismantle"]))
        status = _clean_code(_cell(row, columns.get("status")))
        notes = _clean_code(_cell(row, columns.get("notes")))
        if notes and len(notes) > 200:
            notes = notes[:200]
        anode_remark = _clean_code(_cell(row, columns.get("anode_remark")))
        cathode_remark = _clean_code(_cell(row, columns.get("cathode_remark")))
        if coating["anode_original"]:
            anode_remark = _join_remark(anode_remark, C90_ORIGINAL_REMARK)
        if coating["cathode_original"]:
            cathode_remark = _join_remark(cathode_remark, C90_ORIGINAL_REMARK)

        elements.append(
            {
                "element_nr": element_nr,
                "anode_nr": anode,
                "cathode_nr": cathode,
                "membrane_type": membrane_type,
                "membrane_nr": membrane_nr,
                "membrane_remark": membrane_use,
                "membrane_info": None,
                "electrolyzer": electrolyzer,
                "position": position,
                "assembly_date": assembly.isoformat() if assembly else None,
                "commissioning_date": installed.isoformat() if installed else None,
                "decommissioning_date": dismantle.isoformat() if dismantle else None,
                "disassembly_date": dismantle.isoformat() if dismantle else None,
                "decommission_reason": notes,
                "remarks": status,
                "anode_remark": anode_remark,
                "cathode_remark": cathode_remark,
                "anode_coating": anode_coating,
                "cathode_coating": cathode_coating,
                "anode_shell": anode_shell,
                "cathode_shell": cathode_shell,
                "coating_split": bool(
                    anode_coating and cathode_coating and anode_coating != cathode_coating
                ),
                "write_coatings": bool(anode_coating or cathode_coating),
                "coating_raw": None if profile == "c90_final" else _clean_code(coating_raw),
            }
        )
    return elements


_MONTAGE_ORIGINAL = "original(دنورا)"
_MONTAGE_DENORA = "دنورا"
_MONTAGE_DENORA_ALT = "دنوار"
_MONTAGE_PARTO = "پرتو صنعت پاژ"
_MONTAGE_SPLIT_RE = re.compile(
    r"^(آند|کاتد)\s*(.+?)\s*(?:-|–|ـ|\s+و\s+)\s*(آند|کاتد)\s*(.+)$",
    re.I,
)
_MONTAGE_SHARED_RE = re.compile(r"^آند\s*و\s*کاتد\s*(.+)$", re.I)


def _montage_fold(text: str) -> str:
    text = text.replace("ي", "ی").replace("ك", "ک").replace("کاند", "کاتد")
    text = text.replace("وکاتد", "و کاتد").replace("وآند", "و آند")
    return re.sub(r"\s+", " ", text).strip()


def _montage_split(raw: str) -> tuple[str, str]:
    text = _montage_fold(raw or "")
    if not text:
        return "", ""
    matched = _MONTAGE_SPLIT_RE.match(text)
    if matched and matched.group(1) != matched.group(3):
        parts = {matched.group(1): matched.group(2).strip(), matched.group(3): matched.group(4).strip()}
        return parts.get("آند", ""), parts.get("کاتد", "")
    matched = _MONTAGE_SHARED_RE.match(text)
    if matched:
        rest = matched.group(1).strip()
        return rest, rest
    if text.startswith("آند و کاتد"):
        rest = re.sub(r"^آند\s*و\s*کاتد\s*", "", text).strip()
        return rest, rest
    return text, text


def _montage_company(phrase: str, *, serial: str, when: str, history: dict[str, list]) -> tuple[str, str | None]:
    """The coating company for one electrode, plus any phrase that stays in the remark."""
    from .coating_names import company_of

    text = _montage_fold(phrase or "")
    if not text:
        return _MONTAGE_DENORA, _MONTAGE_ORIGINAL
    if "نسل چهار" in text or "نسل چهارم" in text:
        return _MONTAGE_PARTO, text
    if re.search(r"\bxrf\b", text, flags=re.I) or "ایکس آر اف" in text:
        return _MONTAGE_DENORA, text
    if "خریداری" in text:
        return _MONTAGE_DENORA, text
    if "تعمیر" in text:
        return _MONTAGE_DENORA, text
    if ("لوز" in text or "فلنج" in text) and re.search(r"\bdc\b", text, flags=re.I):
        return _MONTAGE_DENORA, text
    if "چینی" in text or text.strip() in {"چین", "چینی"} or re.search(r"(?<![ا-ی])چین(?![ا-ی])", text):
        return _MONTAGE_DENORA, text
    bare = text.strip()
    if bare.upper() in {"NEW", "جدید"} or ("جدید" in bare and "قابل" not in bare):
        return _MONTAGE_DENORA, text
    if "تست بدنه" in text or "قابل استفاده نو" in text or "دی مونتاژ" in text or "دی‌مونتاژ" in text:
        earlier = [item for item in history.get(serial, []) if item[0] < when] if serial and when else []
        if earlier:
            company, note = max(earlier, key=lambda item: item[0])[1:]
            return company_of(company) or _MONTAGE_DENORA, _join_remark(note, text)
        return _MONTAGE_DENORA, _MONTAGE_ORIGINAL
    low = bare.casefold()
    if low in {"original", "اورجینال", "اوریجینال"} or low.startswith("original("):
        return _MONTAGE_DENORA, None
    if "دنورا" in text or "دنوار" in text:
        core = _montage_fold(re.sub(r"^(آند|کاتد)\s*", "", text))
        if core in {_MONTAGE_DENORA, _MONTAGE_DENORA_ALT} or re.fullmatch(rf"{_MONTAGE_DENORA}\s*(\(.*\))?", core):
            return _MONTAGE_DENORA, text if core != _MONTAGE_DENORA else None
        return _MONTAGE_DENORA, text
    return company_of(text) or text, None


def _apply_montage_coating_rules(elements: list[dict[str, Any]]) -> None:
    """Resolve «شرکت پوشش دهنده» with the montage rules, oldest assembly date first."""
    order = sorted(
        range(len(elements)),
        key=lambda index: (str(elements[index].get("assembly_date") or ""), index),
    )
    anode_hist: dict[str, list] = {}
    cathode_hist: dict[str, list] = {}

    def serial_of(value: Any) -> str:
        return re.sub(r"\s+", "", str(value or "")).strip().upper()

    for index in order:
        item = elements[index]
        if "coating_raw" not in item:
            continue
        raw = item.pop("coating_raw")
        when = str(item.get("assembly_date") or "")
        anode_part, cathode_part = _montage_split("" if raw is None else str(raw))
        anode_serial = serial_of(item.get("anode_nr"))
        cathode_serial = serial_of(item.get("cathode_nr"))
        anode_company, anode_note = _montage_company(anode_part, serial=anode_serial, when=when, history=anode_hist)
        cathode_company, cathode_note = _montage_company(cathode_part, serial=cathode_serial, when=when, history=cathode_hist)
        item["anode_coating"] = anode_company[:100] if anode_company else None
        item["cathode_coating"] = cathode_company[:100] if cathode_company else None
        item["anode_remark"] = _join_remark(item.get("anode_remark"), anode_note)
        item["cathode_remark"] = _join_remark(item.get("cathode_remark"), cathode_note)
        item["coating_split"] = bool(
            item["anode_coating"] and item["cathode_coating"] and item["anode_coating"] != item["cathode_coating"]
        )
        item["write_coatings"] = bool(item["anode_coating"] or item["cathode_coating"])
        if when:
            if anode_serial:
                anode_hist.setdefault(anode_serial, []).append((when, anode_company, item["anode_remark"]))
            if cathode_serial:
                cathode_hist.setdefault(cathode_serial, []).append((when, cathode_company, item["cathode_remark"]))


def parse_assembly_excel(
    content: bytes, *, from_year: int | None = ASSEMBLY_FROM_YEAR, filename: str | None = None
) -> dict[str, Any]:
    """Read the plant montage / demontage workbook into assembly-form fields.

    C90 day/month/year (تاریخ مونتاژ در C90) is Assembly Date. Every year in
    the sheet is kept. Pass from_year to drop rows older than that Jalali year.
    Site install is commissioning. Dismantle date fills both decommissioning
    and disassembly.
    """
    profile = "c90_final" if is_c90_final_excel(filename) else "default"
    wb = load_workbook(BytesIO(content), data_only=True, read_only=True)
    elements: list[dict[str, Any]] = []
    recognized = False
    try:
        for name in wb.sheetnames:
            rows = [list(r) for r in wb[name].iter_rows(values_only=True)]
            parsed = _parse_assembly_sheet(rows, from_year=from_year, profile=profile)
            if parsed is None:
                continue
            recognized = True
            elements.extend(parsed)
    finally:
        wb.close()
    if not recognized:
        return {"elements": [], "recognized": False, "imported": 0}
    if profile == "default":
        _apply_montage_coating_rules(elements)
    if not elements:
        return {
            "elements": [],
            "recognized": True,
            "imported": 0,
            "error": "No assembly rows found. هیچ ردیف مونتاژ یا دمونتاژ در فایل پیدا نشد.",
        }
    return {
        "elements": elements,
        "recognized": True,
        "imported": len(elements),
        "sheet": "assembly",
        "profile": profile,
    }


BUNDLED_ASSEMBLY_XLSX = Path(__file__).resolve().parent / "data" / "assembly_membrane_use.xlsx"


def _install_key(electrolyzer, position, assembly_date, anode_nr, cathode_nr) -> tuple:
    day = ""
    if assembly_date is not None:
        day = str(assembly_date)[:10]
    pos = str(position or "").strip()
    if pos.isdigit():
        pos = str(int(pos))
    def part(value) -> str:
        return re.sub(r"\s+", " ", str(value or "")).strip().upper()

    def serial(value) -> str:
        return re.sub(r"\s+", "", str(value or "")).strip().upper()

    return (part(electrolyzer), pos, day, serial(anode_nr), serial(cathode_nr))


def apply_bundled_membrane_use(db) -> dict[str, int]:
    """Update only Assembly Data «membrane use» from the bundled workbook (N→New, N2→Reused)."""
    import hashlib

    from . import models
    from .paths import scratch_root

    path = BUNDLED_ASSEMBLY_XLSX
    if not path.is_file():
        return {"updated": 0, "matched": 0, "missing_file": 1}
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    marker = scratch_root() / ".membrane_use.sha"
    if marker.is_file() and marker.read_text(encoding="utf-8").strip() == digest:
        return {"updated": 0, "matched": 0, "skipped": 1}
    parsed = parse_assembly_excel(path.read_bytes(), from_year=None)
    wanted: dict[tuple, str] = {}
    by_parts: dict[tuple, str] = {}
    for item in parsed.get("elements") or []:
        use = item.get("membrane_remark")
        if not use:
            continue
        key = _install_key(item.get("electrolyzer"), item.get("position"), item.get("assembly_date"), item.get("anode_nr"), item.get("cathode_nr"))
        wanted[key] = use
        by_parts[(key[0], key[1], key[3], key[4])] = use
    updated = matched = 0
    for el in db.query(models.Element).all():
        key = _install_key(el.electrolyzer, el.position, el.assembly_date, el.anode_nr, el.cathode_nr)
        use = wanted.get(key)
        if use is None:
            use = by_parts.get((key[0], key[1], key[3], key[4]))
        if use is None:
            # Rows already stored as the raw sheet codes.
            stored = (el.membrane_remark or "").strip()
            if stored in {"نو", "reused"}:
                continue
            current = normalize_membrane_use(el.membrane_remark)
            if current and current != stored:
                el.membrane_remark = current
                updated += 1
            continue
        matched += 1
        if (el.membrane_remark or "").strip() != use:
            el.membrane_remark = use
            updated += 1
    if updated:
        db.commit()
    marker.write_text(digest, encoding="utf-8")
    return {"updated": updated, "matched": matched, "sheet_rows": len(wanted)}


# ---------------------------------------------------------------------------
# 4) TAFKIK segregation Excel
# ---------------------------------------------------------------------------

def _header_key(value: Any) -> str:
    text = re.sub(r"\s+", " ", str(value or "").strip().lower())
    return text.replace("ي", "ی").replace("ك", "ک")


def _tafkik_text(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, bool):
        return str(value)
    if isinstance(value, float):
        if value != value:
            return None
        if value == int(value) and abs(value) < 1e12:
            return str(int(value))
        return format(value, "g")
    if isinstance(value, int):
        return str(value)
    text = str(value).strip()
    if not text or text in {"*", "―", "-", "—"}:
        return None
    return text


def _tafkik_date_and_note(value: Any) -> tuple[date | None, str | None]:
    parsed = parse_plant_date(value)
    if parsed is not None:
        return parsed, None
    note = _tafkik_text(value)
    if note and re.fullmatch(r"[\d./\-]+", note):
        return None, None
    return None, note


def _tafkik_kind(serial: str) -> str:
    if "کاتد" in serial or "cathode" in serial.lower():
        return "cathode"
    if "آند" in serial or "اند" in serial or "anode" in serial.lower():
        return "anode"
    compact = serial.upper().replace(" ", "")
    if compact.startswith(("UA", "DA", "PA", "LA", "HA")):
        return "anode"
    if compact.startswith(("UC", "DC", "PC", "LC", "HC")):
        return "cathode"
    if compact.startswith("A"):
        return "anode"
    if compact.startswith("C"):
        return "cathode"
    return "unknown"


def _tafkik_columns(header: list[Any], sub: list[Any] | None) -> dict[str, int] | None:
    keys = [_header_key(cell) for cell in header]

    def find(*needles: str, exclude: tuple[str, ...] = ()) -> int | None:
        for index, key in enumerate(keys):
            if exclude and any(ex in key for ex in exclude):
                continue
            if any(needle in key for needle in needles):
                return index
        return None

    serial = find("شماره سریال", "serial", exclude=("زوج", "فرم", "بازرسی"))
    if serial is None:
        serial = find("شماره سریال", "serial")
    if serial is None:
        return None
    cols = {
        "serial": serial,
        "company": find("شرکت", "company"),
        "service_life": find("کارکرد", "service"),
        "install": find("تاریخ نصب", "install"),
        "decommission": find("discomission", "decomission", "decommission", "تاریخ خارج"),
        "dismantle": find("تاریخ دمونتاژ", "dismantle", "demontage", "disassemble"),
        "xrf": find("xrf", exclude=("زوج",)),
        "pair_serial": find("الکترود زوج", "زوج"),
        "pair_xrf": find("xrf الکترود زوج", "xrf زوج"),
        "decomm_v": find("ولتاژدر زمان", "ولتاژ در زمان"),
        "decomm_ka": find("ka در زمان", "kaدر زمان"),
        "decomm_temp": find("دما در زمان"),
        "voltage": find("تفسیر ولتاژ"),
        "warranty": find("گارانتی", "warranty"),
        "coating": find("کیفیت پوشش", "coating"),
        "decision": find("آخرین تصمیم", "decision"),
        "problems": find("مشکل"),
        "remarks": find("تفکیک در حضور"),
        "pallet": find("پالت", "pallet"),
        "inspection_form": find("سریال فرم بازرسی", "فرم بازرسی"),
    }
    # Fallback: bare "ولتاژ" only when تفسیر ولتاژ is missing (legacy Sheet2).
    if cols["voltage"] is None:
        cols["voltage"] = find("ولتاژ", "voltage", exclude=("زمان", "تفسیر"))
    insp = find("تاریخ بازرسی", "inspection")
    if insp is not None:
        cols["insp_day"] = insp
        cols["insp_month"] = insp + 1
        cols["insp_year"] = insp + 2
        if sub:
            for index, key in enumerate(_header_key(cell) for cell in sub):
                if key == "روز":
                    cols["insp_day"] = index
                elif key == "ماه":
                    cols["insp_month"] = index
                elif key == "سال":
                    cols["insp_year"] = index
    return cols


def _tafkik_cell(row: list[Any], index: int | None) -> Any:
    if index is None or index >= len(row):
        return None
    return row[index]


def _tafkik_inspection(row: list[Any], cols: dict[str, int]) -> date | None:
    year = _tafkik_cell(row, cols.get("insp_year"))
    if year is None or str(year).strip() == "":
        return None
    try:
        return jalali_to_gregorian(
            int(year),
            int(_tafkik_cell(row, cols.get("insp_month")) or 1),
            int(_tafkik_cell(row, cols.get("insp_day")) or 1),
        )
    except Exception:
        return None


def _tafkik_float(value: Any) -> float | None:
    if value is None or value == "":
        return None
    if isinstance(value, (int, float)) and value == value:
        return float(value)
    text = str(value).strip().replace(",", ".")
    if not text:
        return None
    try:
        return float(text)
    except ValueError:
        return None


def _parse_tafkik_sheet(rows: list[list[Any]]) -> list[dict[str, Any]]:
    header_at = None
    columns = None
    for index, row in enumerate(rows[:8]):
        found = _tafkik_columns(row, rows[index + 1] if index + 1 < len(rows) else None)
        if found:
            header_at = index
            columns = found
            break
    if columns is None or header_at is None:
        return []

    start = header_at + 1
    if start < len(rows):
        sub_keys = {_header_key(cell) for cell in rows[start]}
        if sub_keys & {"روز", "ماه", "سال"}:
            start += 1

    records: list[dict[str, Any]] = []
    for row in rows[start:]:
        serial = _tafkik_text(_tafkik_cell(row, columns["serial"]))
        if not serial:
            continue
        install, install_note = _tafkik_date_and_note(_tafkik_cell(row, columns.get("install")))
        decommission, decommission_note = _tafkik_date_and_note(_tafkik_cell(row, columns.get("decommission")))
        dismantle, dismantle_note = _tafkik_date_and_note(_tafkik_cell(row, columns.get("dismantle")))
        inspector_remarks = _tafkik_text(_tafkik_cell(row, columns.get("remarks")))
        notes = " | ".join(
            part for part in (install_note, decommission_note, dismantle_note) if part
        ) or None
        remarks = inspector_remarks or notes
        if inspector_remarks and notes:
            remarks = f"{inspector_remarks} | {notes}"
        inspection = _tafkik_inspection(row, columns)
        records.append(
            {
                "serial_nr": serial,
                "electrode_kind": _tafkik_kind(serial),
                "company": _tafkik_text(_tafkik_cell(row, columns.get("company"))),
                "service_life": _tafkik_text(_tafkik_cell(row, columns.get("service_life"))),
                "install_date": install.isoformat() if install else None,
                "decommission_date": decommission.isoformat() if decommission else None,
                "disassemble_date": dismantle.isoformat() if dismantle else None,
                "inspection_date": inspection.isoformat() if inspection else None,
                "xrf": _tafkik_text(_tafkik_cell(row, columns.get("xrf"))),
                "pair_serial_nr": _tafkik_text(_tafkik_cell(row, columns.get("pair_serial"))),
                "pair_xrf": _tafkik_text(_tafkik_cell(row, columns.get("pair_xrf"))),
                "decommission_voltage": _tafkik_float(_tafkik_cell(row, columns.get("decomm_v"))),
                "decommission_ka": _tafkik_float(_tafkik_cell(row, columns.get("decomm_ka"))),
                "decommission_temp": _tafkik_float(_tafkik_cell(row, columns.get("decomm_temp"))),
                "voltage_quality": _tafkik_text(_tafkik_cell(row, columns.get("voltage"))),
                "warranty": _tafkik_text(_tafkik_cell(row, columns.get("warranty"))),
                "coating_quality": _tafkik_text(_tafkik_cell(row, columns.get("coating"))),
                "decision": _tafkik_text(_tafkik_cell(row, columns.get("decision"))),
                "problems": _tafkik_text(_tafkik_cell(row, columns.get("problems"))),
                "pallet": _tafkik_text(_tafkik_cell(row, columns.get("pallet"))),
                "inspection_form_serial": _tafkik_text(_tafkik_cell(row, columns.get("inspection_form"))),
                "remarks": remarks,
            }
        )
    return records


def parse_tafkik_excel(content: bytes, sheet: str | None = None) -> dict[str, Any]:
    wb = load_workbook(BytesIO(content), data_only=True, read_only=True)
    names = [sheet] if sheet and sheet in wb.sheetnames else list(wb.sheetnames)
    records: list[dict[str, Any]] = []
    seen: set[tuple] = set()
    previous_sheet_keys: set[tuple] = set()
    used_sheets: list[str] = []
    try:
        for name in names:
            parsed = _parse_tafkik_sheet(_sheet_rows(wb, name))
            if not parsed:
                continue
            used_sheets.append(name)
            sheet_keys: set[tuple] = set()
            for item in parsed:
                identity = (
                    item["serial_nr"],
                    item.get("inspection_date"),
                    item.get("decision"),
                    item.get("problems"),
                    item.get("remarks"),
                    item.get("pallet"),
                )
                serial_insp = (item["serial_nr"], item.get("inspection_date"))
                if identity in seen or serial_insp in previous_sheet_keys:
                    continue
                seen.add(identity)
                sheet_keys.add(serial_insp)
                records.append(item)
            previous_sheet_keys |= sheet_keys
    finally:
        wb.close()
    return {
        "records": records,
        "imported": len(records),
        "sheet": ", ".join(used_sheets),
        "sheets": used_sheets,
    }
