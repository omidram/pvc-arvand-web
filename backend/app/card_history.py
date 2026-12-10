"""History behind each live-dashboard card.

Shift reports already store train kiloamperes. Cell voltages supply health and
the maximum cell. The live dashboard also keeps one sample per hour, so a
change during the shift is visible before the next report.
"""
from __future__ import annotations

import json
import threading
from datetime import date, datetime, time, timedelta

from sqlalchemy.orm import Session

from . import models
from .energy import as_date, tehran_today
from .formulas import bundle
from .plant_topology import format_electrolyzer_name, norm_pos, train_of
from .shift_report import MORNING, _clock_pair, rotation_kind
from .sqlite_dates import stored_between

CARDS = (
    "plant_ka",
    "trains",
    "production",
    "capacity",
    "health",
    "max_voltage",
    "power",
    "cost",
)
_KEEP = {
    "plant_ka": ("plant_ka",),
    "trains": ("train1_ka", "train2_ka", "train1_in_service", "train2_in_service"),
    "production": ("cl2", "naoh", "plant_ka"),
    "capacity": ("cap_pct", "plant_ka"),
    "health": ("ok", "warning", "danger", "ok_pct"),
    "max_voltage": ("max_voltage",),
    "power": ("mw",),
    "cost": ("cost", "mw"),
}
_MAX_DAYS = 62


_remember_lock = threading.Lock()
_remembered: tuple[str, str] | None = None
_remember_writing = False


def remember_dashboard_sample(stats: dict) -> None:
    """Store this hour's card numbers.

    The write runs on its own connection after this call returns. Doing it on the
    request connection would wait on the dashboard's open read, and that read
    would wait on the write.
    """
    global _remember_writing
    payload = _sample_payload(stats)
    now = tehran_now_naive()
    hour_key = now.strftime("%Y-%m-%dT%H")
    signature = (hour_key, json.dumps(payload, sort_keys=True, default=str))
    with _remember_lock:
        if signature == _remembered or _remember_writing:
            return
        _remember_writing = True
    try:
        from .database import active_engine

        engine = active_engine()
    except Exception:
        with _remember_lock:
            _remember_writing = False
        return

    def _write() -> None:
        global _remembered, _remember_writing
        from sqlalchemy.orm import sessionmaker

        db = sessionmaker(bind=engine)()
        try:
            row = db.query(models.DashboardCardSample).filter_by(hour_key=hour_key).one_or_none()
            if row is not None and row.payload == payload:
                _remembered = signature
                return
            if row is None:
                db.add(models.DashboardCardSample(hour_key=hour_key, captured_at=now, payload=payload))
            else:
                row.payload = payload
                row.captured_at = now
            db.commit()
            _remembered = signature
        except Exception:
            db.rollback()
        finally:
            db.close()
            with _remember_lock:
                _remember_writing = False

    threading.Thread(target=_write, name="dashboard-card-sample", daemon=True).start()


def _sample_payload(stats: dict) -> dict:
    trains = {str(item.get("train")): item for item in stats.get("trains") or []}

    def train_value(number: str, field: str):
        return (trains.get(number) or {}).get(field)

    return {
        "plant_ka": stats.get("plant_total_ka"),
        "train1_ka": train_value("1", "ka"),
        "train2_ka": train_value("2", "ka"),
        "train1_in_service": train_value("1", "in_service"),
        "train2_in_service": train_value("2", "in_service"),
        "ok": stats.get("ok_count"),
        "warning": stats.get("warning_count"),
        "danger": stats.get("danger_count"),
        "max_voltage": stats.get("max_voltage"),
        "power_kw": stats.get("plant_power_kw"),
    }


def tehran_now_naive() -> datetime:
    from .energy import tehran_now

    return tehran_now()


def build_card_history(
    db: Session,
    card: str,
    date_from: str | None,
    date_to: str | None,
    hour: int | None,
) -> dict:
    if card not in CARDS:
        card = "plant_ka"
    today = tehran_today()
    end = _parse_day(date_to) or today
    start = _parse_day(date_from) or (end - timedelta(days=6))
    if start > end:
        start, end = end, start
    if (end - start).days > _MAX_DAYS:
        start = end - timedelta(days=_MAX_DAYS)
    slots: dict[tuple[date, int], dict] = {}
    _merge_shifts(db, slots, start, end + timedelta(days=1))
    if card in {"health", "max_voltage"}:
        _merge_cells(db, slots, start, end + timedelta(days=1))
    _merge_samples(db, slots, start, end)
    if card in {"power", "cost"}:
        _merge_daily_power(db, slots, start, end + timedelta(days=1))
    formula = _formula(db)
    points = []
    for (day, clock), raw in sorted(slots.items()):
        if hour is not None and clock != hour:
            continue
        values = _derive(raw, formula)
        kept = {key: values.get(key) for key in _KEEP[card]}
        if all(value is None for value in kept.values()):
            continue
        stamp = datetime.combine(day, time(clock, 0))
        points.append({"at": stamp.isoformat(), "day": day.isoformat(), "hour": clock, "values": kept})
    return {"card": card, "date_from": start.isoformat(), "date_to": end.isoformat(), "points": points}


def _parse_day(value: str | None) -> date | None:
    if not value:
        return None
    try:
        return date.fromisoformat(value[:10])
    except ValueError:
        return None


def _formula(db: Session) -> dict:
    pack = bundle(db)
    settings = db.query(models.PlantSettings).first()
    plan = float(settings.capacity_target_pct) if settings and settings.capacity_target_pct else None
    price = float(settings.electricity_price_per_kw) if settings and settings.electricity_price_per_kw else None
    return {
        "cl2": float(pack["production"]["cl2_ton_per_ka_hour"]),
        "naoh": float(pack["production"]["naoh_ton_per_ka_hour"]),
        "design": float(pack["unit_capacity"]["design_ka"]),
        "loss": float(pack["electricity_cost"]["loss_factor"]),
        "aux": float(pack["electricity_cost"]["auxiliary_mw"]),
        "hours_day": float(pack["report_periods"]["hours_day"]),
        "plan_pct": plan if plan and plan > 0 else None,
        "price": price if price and price > 0 else None,
    }


def _derive(raw: dict, formula: dict) -> dict:
    out = dict(raw)
    ka = _num(out.get("plant_ka"))
    if ka is not None:
        out["plant_ka"] = round(ka, 3)
        out["cl2"] = round(ka * formula["cl2"], 3)
        out["naoh"] = round(ka * formula["naoh"], 3)
        plan = formula["plan_pct"]
        base = formula["design"] * (plan / 100.0) if plan else formula["design"]
        if base:
            out["cap_pct"] = round(ka / base * 100.0, 2)
    kw = _num(out.get("power_kw"))
    if kw is not None and kw > 0:
        mw = kw / 1000.0
        out["mw"] = round(mw, 3)
        price = formula["price"]
        if price:
            out["cost"] = round((mw * formula["loss"] + formula["aux"]) * formula["hours_day"] * 1000.0 * price, 0)
    ok = _num(out.get("ok"))
    warn = _num(out.get("warning"))
    danger = _num(out.get("danger"))
    total = (ok or 0) + (warn or 0) + (danger or 0)
    if total:
        out["ok"] = int(ok or 0)
        out["warning"] = int(warn or 0)
        out["danger"] = int(danger or 0)
        out["ok_pct"] = round((ok or 0) / total * 100.0, 1)
    for key in ("train1_ka", "train2_ka", "max_voltage"):
        number = _num(out.get(key))
        if number is not None:
            out[key] = round(number, 3 if key != "max_voltage" else 4)
    for key in ("train1_in_service", "train2_in_service"):
        number = _num(out.get(key))
        if number is not None:
            out[key] = int(number)
    return out


def _num(value):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if number != number:
        return None
    return number


def _put(slots: dict, day: date, hour: int, **values) -> None:
    slot = slots.setdefault((day, hour), {})
    for key, value in values.items():
        if value is not None:
            slot[key] = value


def _merge_shifts(db: Session, slots: dict, start: date, end_exclusive: date) -> None:
    settings = db.query(models.VoltageSyncSettings).first()
    morning, evening = _clock_pair(settings.shift_report_times if settings is not None else None)
    rows = (
        db.query(
            models.CellroomShiftLoad.report_date,
            models.CellroomShiftLoad.rotation,
            models.CellroomShiftLoad.shift_index,
            models.CellroomShiftLoad.electrolyzer,
            models.CellroomShiftLoad.in_service,
            models.CellroomShiftLoad.load_ka,
            models.CellroomShiftLoad.train,
            models.CellroomShiftLoad.train_ka,
            models.CellroomShiftLoad.train_in_service,
        )
        .filter(
            models.CellroomShiftLoad.report_date >= start,
            models.CellroomShiftLoad.report_date < end_exclusive,
        )
        .all()
    )
    grouped: dict[tuple[date, str], list] = {}
    for row in rows:
        day = as_date(row.report_date)
        if day is None:
            continue
        grouped.setdefault((day, row.rotation or ""), []).append(row)
    for (day, rotation), items in grouped.items():
        kind = rotation_kind(rotation)
        index = int(items[0].shift_index or 0)
        if kind == MORNING or index == 1:
            minutes = evening
        else:
            minutes = morning
        train_ka: dict[str, float] = {}
        train_service: dict[str, int] = {}
        unit_ka: dict[str, float] = {}
        for row in items:
            name = format_electrolyzer_name(row.electrolyzer)
            train = str(row.train or train_of(name) or "")
            if train and row.train_ka is not None and float(row.train_ka) > 0:
                train_ka[train] = float(row.train_ka)
            if train and row.train_in_service is not None:
                train_service[train] = int(row.train_in_service)
            ka = float(row.load_ka or 0)
            if name and 0 < ka <= 30:
                unit_ka[name] = ka
        if not train_ka:
            for name, ka in unit_ka.items():
                train = train_of(name) or ""
                if train:
                    train_ka[train] = train_ka.get(train, 0.0) + ka
        plant = sum(train_ka.get(number, 0.0) for number in ("1", "2"))
        if plant <= 0 and not train_ka:
            continue
        _put(
            slots,
            day,
            minutes // 60,
            plant_ka=round(plant, 3) if plant else None,
            train1_ka=train_ka.get("1"),
            train2_ka=train_ka.get("2"),
            train1_in_service=train_service.get("1"),
            train2_in_service=train_service.get("2"),
        )


def _merge_cells(db: Session, slots: dict, start: date, end_exclusive: date) -> None:
    from .alerts_engine import reading_severity

    rules = db.query(models.AlertRule).filter(models.AlertRule.enabled.is_(True)).all()
    rows = (
        db.query(
            models.VoltageReading.date,
            models.VoltageReading.time,
            models.VoltageReading.voltage,
            models.VoltageReading.standardized_voltage,
            models.VoltageReading.electrolyzer,
            models.VoltageReading.position,
            models.VoltageReading.id,
        )
        .filter(
            models.VoltageReading.voltage.isnot(None),
            models.VoltageReading.position.isnot(None),
            models.VoltageReading.position != "",
            stored_between(models.VoltageReading.date, start, end_exclusive),
        )
        .all()
    )
    best: dict[tuple, tuple[int, float, float | None]] = {}
    for stamp, clock, voltage, standardized, electrolyzer, position, row_id in rows:
        day = as_date(stamp)
        name = format_electrolyzer_name(electrolyzer)
        pos = norm_pos(position)
        if day is None or not name or not pos or voltage is None:
            continue
        value = float(voltage)
        if value <= 0 or value > 20:
            continue
        hour = _hour(clock, stamp)
        key = (day, hour, name, pos)
        prev = best.get(key)
        if prev is None or (row_id or 0) >= prev[0]:
            std = float(standardized) if standardized is not None else None
            best[key] = (row_id or 0, value, std)
    buckets: dict[tuple[date, int], dict] = {}
    for (day, hour, _name, _pos), (_row_id, value, standardized) in best.items():
        bucket = buckets.setdefault((day, hour), {"ok": 0, "warning": 0, "danger": 0, "max_voltage": None})
        sev = reading_severity(value, standardized, rules)
        if sev in {"ok", "warning", "danger"}:
            bucket[sev] += 1
        peak = bucket["max_voltage"]
        if peak is None or value > peak:
            bucket["max_voltage"] = round(value, 4)
    for (day, hour), bucket in buckets.items():
        _put(slots, day, hour, **bucket)


def _merge_daily_power(db: Session, slots: dict, start: date, end_exclusive: date) -> None:
    from .shift_report import shift_power_by_day

    covered = {day for (day, _hour), raw in slots.items() if _num(raw.get("power_kw"))}
    for day, kw in shift_power_by_day(db, start, end_exclusive).items():
        if day in covered or not kw or kw <= 0:
            continue
        _put(slots, day, 12, power_kw=round(float(kw), 1))


def _merge_samples(db: Session, slots: dict, start: date, end: date) -> None:
    rows = (
        db.query(models.DashboardCardSample)
        .filter(
            models.DashboardCardSample.hour_key >= start.isoformat(),
            models.DashboardCardSample.hour_key < (end + timedelta(days=1)).isoformat(),
        )
        .all()
    )
    for row in rows:
        try:
            day = date.fromisoformat(row.hour_key[:10])
            hour = int(row.hour_key[11:13])
        except (TypeError, ValueError):
            continue
        if not isinstance(row.payload, dict):
            continue
        _put(slots, day, hour, **row.payload)


def _hour(label: str | None, stamp) -> int:
    text = (label or "").strip()
    if ":" in text:
        head = text.split(":", 1)[0].strip()
        try:
            hour = int(head)
        except ValueError:
            hour = -1
        if 0 <= hour <= 23:
            return hour
    if isinstance(stamp, datetime) and (stamp.hour or stamp.minute or stamp.second):
        return stamp.hour
    return 12
