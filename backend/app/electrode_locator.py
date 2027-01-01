"""Where one anode or cathode is right now.

Search asks this so a piece is never "lost": an open workflow request names the
cartable holding it, an installation names the element and cell, and a piece that
was taken apart with nothing recorded afterwards is reported as waiting for
segregation.
"""
from __future__ import annotations

from datetime import date, timedelta

from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from . import models, workflow_models as wf
from .warehouse import _as_date, _life_key, compact_eq, compact_nr

CLOSED = ("completed", "cancelled")
MAX_PIECES = 8
_SEG_GRACE = timedelta(days=45)

_KINDS = {"anode": ("anode_nr", models.Anode), "cathode": ("cathode_nr", models.Cathode)}
_KIND_NAME = {"anode": ("آند", "Anode"), "cathode": ("کاتد", "Cathode")}

_C90 = ("C-90 / کارگاه سل", "C-90 / cell shop")
_INSPECTION = ("بازرسی", "Inspection")
_PROCESS = ("فرآیند", "Process")
_PROCUREMENT = ("تدارکات", "Procurement")
_WAREHOUSE = ("انبار", "Warehouse")
_OPERATION = ("بهره‌برداری", "Operation")

# flow -> status -> (owner, what happens there)
_STEPS = {
    "coating": {
        "await_company": (_PROCUREMENT, "انتخاب شرکت پوشش و تاریخ ارسال", "choosing the coating company"),
        "await_indent": (_WAREHOUSE, "منتظر صدور ایندنت", "waiting for the indent"),
        "await_dispatch": (_PROCUREMENT, "آماده ارسال به شرکت پوشش‌دهنده", "ready to send to the coater"),
        "await_return": (_PROCUREMENT, "ارسال شده و در شرکت پوشش‌دهنده است", "at the coating company"),
        "await_inspection": (_INSPECTION, "از پوشش برگشته و منتظر بازرسی است", "back from coating, waiting for inspection"),
        "await_approval": (_C90, "منتظر تأیید بازگشت به سرویس", "waiting for return-to-service approval"),
    },
    "inspection": {
        "await_request": (_C90, "منتظر ارسال درخواست بازرسی", "inspection request not sent yet"),
        "await_inspection": (_INSPECTION, "در کارتابل بازرس", "in the inspector's cartable"),
        "await_process": (_PROCESS, "در کارتابل فرآیند", "in the process cartable"),
    },
    "assemble": {
        "await_assembly": (_C90, "درخواست مونتاژ، منتظر ثبت تاریخ مونتاژ", "assembly requested"),
        "await_air": (_C90, "منتظر فرم بازرسی مونتاژ", "waiting for the assembly inspection form"),
        "await_insp_sign": (_INSPECTION, "منتظر امضای بازرسی", "waiting for the inspection signature"),
        "await_proc_sign": (_PROCESS, "منتظر امضای فرآیند", "waiting for the process signature"),
        "await_position": (_C90, "مونتاژ شده و منتظر تعیین سل", "assembled, waiting for a cell"),
        "await_disassembly": (_C90, "تست رد شده و منتظر باز کردن", "failed test, waiting to be taken apart"),
    },
    "cell": {
        "await_shutdown": (_OPERATION, "منتظر خاموش کردن سل", "waiting for shutdown"),
        "await_shop": (_C90, "منتظر تحویل به کارگاه", "waiting for the shop to collect it"),
        "in_shop": (_C90, "در کارگاه سل", "in the cell shop"),
        "await_disassembly": (_C90, "منتظر دمونتاژ", "waiting to be disassembled"),
        "await_reinstall": (_C90, "منتظر نصب مجدد", "waiting to be reinstalled"),
        "await_numbering": (_C90, "منتظر شماره‌گذاری", "waiting for numbering"),
    },
    "purchase": {
        "await_indent": (_WAREHOUSE, "خرید، منتظر ایندنت", "purchase, waiting for the indent"),
        "await_order": (_PROCUREMENT, "خرید، منتظر سفارش و تحویل", "purchase, waiting for delivery"),
        "await_confirm": (_PROCESS, "خرید، منتظر تأیید فرآیند", "purchase, waiting for process"),
        "await_confirm_insp": (_INSPECTION, "خرید، منتظر تأیید بازرسی", "purchase, waiting for inspection"),
        "await_registration": (_C90, "خرید، منتظر ثبت قطعه", "purchase, waiting to be registered"),
    },
}

_BUCKET = {
    "on_rack": ("نصب روی المنت", "mounted on an element"),
    "out_repair": ("بیرون برای تعمیر/پوشش", "out for repair or coating"),
    "pending": ("در انتظار بررسی", "waiting to be checked"),
    "ok": ("استاک سالم", "healthy stock"),
    "not_ok": ("ناسالم", "not OK"),
}


def _step(flow: str, status: str):
    return _STEPS.get(flow, {}).get(status) or (("—", "—"), status, status)


def _line(fa: str, en: str, value=None, day=None) -> dict:
    day = _as_date(day)
    return {
        "fa": fa,
        "en": en,
        "value": None if value in (None, "") else str(value),
        "date": day.isoformat() if day else None,
    }


def _element_name(el) -> str:
    where = " / ".join(str(part) for part in (el.electrolyzer, el.position) if part not in (None, ""))
    return f"{el.element_nr or '—'}" + (f" ({where})" if where else "")


def find_pieces(db: Session, q: str) -> list[tuple[str, str]]:
    """(kind, compact code) of every anode and cathode whose code contains the text."""
    key = compact_nr(q)
    if len(key) < 3 or not any(ch.isdigit() for ch in key):
        return []
    like = f"%{key}%"
    found: set[tuple[str, str]] = set()

    def collect(column, kind: str | None, *where) -> None:
        shape = func.upper(func.replace(column, " ", ""))
        for (raw,) in db.query(column).filter(shape.like(like), *where).distinct().limit(200).all():
            if kind:
                found.add((kind, compact_nr(raw)))

    for kind, (field, model) in _KINDS.items():
        collect(getattr(model, field), kind)
        collect(getattr(models.Element, field), kind)
        collect(getattr(wf.WfAssembleRequest, field), kind)
        collect(getattr(wf.WfInspectionRequest, field), kind)
        for holder in (models.WhElementState, wf.WfCoatingItem, wf.WfPurchaseItem):
            collect(holder.serial, kind, holder.element_kind == kind)
        collect(models.ElectrodeSegregation.serial_nr, kind, models.ElectrodeSegregation.electrode_kind == kind)
    return sorted(found, key=lambda item: (item[1] != key, len(item[1]), item[1], item[0]))


def _open_requests(db: Session, kind: str, key: str) -> list[dict]:
    field = _KINDS[kind][0]
    rows: list[dict] = []

    for item, batch, package in (
        db.query(wf.WfCoatingItem, wf.WfCoatingBatch, wf.WfCoatingPackage.code)
        .join(wf.WfCoatingBatch, wf.WfCoatingBatch.id == wf.WfCoatingItem.batch_id)
        .join(wf.WfCoatingPackage, wf.WfCoatingPackage.id == wf.WfCoatingItem.package_id)
        .filter(
            compact_eq(wf.WfCoatingItem.serial, key),
            wf.WfCoatingItem.element_kind == kind,
            wf.WfCoatingBatch.status.notin_(CLOSED),
        )
        .all()
    ):
        status = batch.status
        if status == "await_return" and batch.return_date:
            status = "await_inspection"
        company = db.get(models.WhCompany, batch.company_id) if batch.company_id else None
        rows.append(
            {
                "flow": "coating",
                "status": status,
                "code": package,
                "company": company.name if company else None,
                "since": batch.dispatch_date,
                "href": "/storage?section=coating",
            }
        )

    for flow, model, href in (
        ("assemble", wf.WfAssembleRequest, "/cartable"),
        ("inspection", wf.WfInspectionRequest, "/cartable"),
    ):
        for row in db.query(model).filter(compact_eq(getattr(model, field), key), model.status.notin_(CLOSED)).all():
            rows.append(
                {
                    "flow": flow,
                    "status": row.status,
                    "code": row.code,
                    "element_nr": row.element_nr,
                    "since": row.updated_at,
                    "href": href,
                }
            )

    for item, purchase in (
        db.query(wf.WfPurchaseItem, wf.WfPurchase)
        .join(wf.WfPurchase, wf.WfPurchase.id == wf.WfPurchaseItem.purchase_id)
        .filter(
            compact_eq(wf.WfPurchaseItem.serial, key),
            wf.WfPurchaseItem.element_kind == kind,
            wf.WfPurchase.status.notin_(CLOSED),
        )
        .all()
    ):
        rows.append(
            {"flow": "purchase", "status": purchase.status, "code": purchase.code, "since": purchase.updated_at, "href": "/cartable"}
        )
    return rows


def _segregation(db: Session, kind: str, key: str, after: date | None):
    rows = [
        row
        for row in db.query(models.ElectrodeSegregation)
        .filter(compact_eq(models.ElectrodeSegregation.serial_nr, key))
        .all()
        if not row.electrode_kind or row.electrode_kind in (kind, "unknown")
    ]
    if not rows:
        return None
    row = max(rows, key=lambda item: item.id or 0)
    day = _as_date(row.inspection_date) or _as_date(row.disassemble_date) or _as_date(row.decommission_date)
    if after and (day is None or day < after - _SEG_GRACE):
        return None
    return row


def _inspection_report(db: Session, kind: str, key: str, after: date):
    report = models.InspectionReport
    spare = report.electrode_nr_anode if kind == "anode" else report.electrode_nr_cathode
    main = report.anode_nr if kind == "anode" else report.cathode_nr
    return (
        db.query(report)
        .filter(or_(compact_eq(main, key), compact_eq(spare, key)), report.inspection_date >= after - _SEG_GRACE)
        .order_by(report.inspection_date.desc())
        .first()
    )


def _open_old_job(db: Session, kind: str, key: str, after: date | None):
    if kind == "anode":
        tables = (("تعمیر", "maintenance", models.AnodeMaintenance), ("پوشش‌دهی", "recoating", models.AnodeRecoating))
    else:
        tables = (("تعمیر", "maintenance", models.CathodeMaintenance), ("پوشش‌دهی", "recoating", models.CathodeRecoating))
    field = _KINDS[kind][0]
    best = None
    for fa, en, model in tables:
        for row in db.query(model).filter(compact_eq(getattr(model, field), key)).all():
            sent = _as_date(row.dispatch_date)
            if sent and not row.return_date and (after is None or sent >= after):
                if best is None or sent > best[0]:
                    best = (sent, fa, en, getattr(row, "manufacturer", None))
    return best


def _pool_source(db: Session, kind: str, key: str) -> str | None:
    from .routers.workflow import assembly_pool

    pool = assembly_pool(db)
    for source in ("reusable", "recoated", "purchased", "unplaced"):
        for item in pool.get(source) or []:
            if item.get("kind") == kind and compact_nr(item.get("serial")) == key:
                return source
    return None


def _board_bucket(db: Session, kind: str, key: str) -> str | None:
    from .element_dashboard import cached_full_board

    for item in cached_full_board(db, kind)["items"]:
        if item["key"] == key:
            return item["bucket"]
    return None


def locate_piece(db: Session, kind: str, key: str) -> dict:
    field, catalog_model = _KINDS[kind]
    catalog = db.query(catalog_model).filter(compact_eq(getattr(catalog_model, field), key)).first()
    lives = sorted(db.query(models.Element).filter(compact_eq(getattr(models.Element, field), key)).all(), key=_life_key)
    latest = lives[-1] if lives else None
    ended = _as_date(latest.disassembly_date) if latest is not None else None
    mounted = latest is not None and ended is None and bool(
        latest.electrolyzer or latest.commissioning_date or latest.assembly_date
    )
    state = (
        db.query(models.WhElementState)
        .filter(compact_eq(models.WhElementState.serial, key), models.WhElementState.element_kind == kind)
        .first()
    )
    requests = _open_requests(db, kind, key)
    lines: list[dict] = []
    warnings: list[dict] = []
    result = {
        "kind": kind,
        "kind_fa": _KIND_NAME[kind][0],
        "kind_en": _KIND_NAME[kind][1],
        "serial": (getattr(catalog, field) if catalog is not None else None) or (getattr(latest, field) if latest else None) or key,
        "owner_fa": None,
        "owner_en": None,
        "href": None,
    }

    def say(place: str, fa: str, en: str, owner=None, href: str | None = None) -> None:
        result.update(place=place, title_fa=fa, title_en=en, href=href)
        if owner:
            result.update(owner_fa=owner[0], owner_en=owner[1])

    if latest is not None:
        lines.append(_line("آخرین المنت", "Last element", _element_name(latest)))
        if latest.assembly_date:
            lines.append(_line("تاریخ مونتاژ", "Assembled", day=latest.assembly_date))
        if latest.commissioning_date:
            lines.append(_line("تاریخ راه‌اندازی", "Commissioned", day=latest.commissioning_date))
        if latest.decommissioning_date:
            lines.append(_line("خروج از سل", "Decommissioned", day=latest.decommissioning_date))
        if ended:
            lines.append(_line("تاریخ دمونتاژ", "Disassembled", day=ended))

    open_rows = [el for el in lives if el.disassembly_date is None]
    if len(open_rows) > 1:
        names = "، ".join(_element_name(el) for el in open_rows[:6])
        warnings.append(
            {
                "fa": f"در داده‌های مونتاژ هم‌زمان روی چند ردیف باز است: {names}",
                "en": f"Open on several Assembly Data rows at once: {names}",
            }
        )

    order = {"coating": 0, "assemble": 1, "inspection": 2, "purchase": 3}
    requests.sort(key=lambda row: order.get(row["flow"], 9))
    first = requests[0] if requests else None

    cell = None
    if mounted:
        cell = (
            db.query(wf.WfCellRequest)
            .filter(
                wf.WfCellRequest.status.notin_(CLOSED),
                or_(wf.WfCellRequest.element_id == latest.id, wf.WfCellRequest.element_nr == latest.element_nr),
            )
            .order_by(wf.WfCellRequest.id.desc())
            .first()
        )

    if first is not None and not (mounted and first["flow"] == "inspection"):
        owner, fa, en = _step(first["flow"], first["status"])
        company = f" ({first['company']})" if first.get("company") else ""
        say(first["flow"], f"{fa}{company}", f"{en}{company}", owner, first["href"])
        lines.append(_line("شماره درخواست", "Request", first["code"]))
        if first.get("since"):
            lines.append(_line("از تاریخ", "Since", day=first["since"]))
        if mounted and first["flow"] != "assemble":
            warnings.append(
                {
                    "fa": f"هم‌زمان در داده‌های مونتاژ روی المنت {_element_name(latest)} هم ثبت است.",
                    "en": f"Also still installed on element {_element_name(latest)} in Assembly Data.",
                }
            )
    elif mounted:
        name = _element_name(latest)
        if cell is not None:
            owner, fa, en = _step("cell", cell.status)
            say("cell_request", f"روی المنت {name} — {fa}", f"On element {name}: {en}", owner, "/cartable")
            lines.append(_line("شماره درخواست", "Request", cell.code))
        elif latest.decommissioning_date:
            say("element_out", f"روی المنت {name}؛ از سل خارج شده و هنوز دمونتاژ نشده", f"On element {name}: out of its cell, not disassembled yet", _C90, f"/elements?q={latest.element_nr}")
        elif latest.commissioning_date:
            say("in_service", f"در سرویس، روی المنت {name}", f"In service on element {name}", None, f"/elements?q={latest.element_nr}")
        else:
            say("element", f"روی المنت {name} مونتاژ شده و هنوز راه‌اندازی نشده", f"Assembled on element {name}, not commissioned yet", _C90, f"/elements?q={latest.element_nr}")
        if first is not None:
            owner, fa, en = _step(first["flow"], first["status"])
            warnings.append({"fa": f"درخواست {first['code']} هم باز است: {fa}", "en": f"Request {first['code']} is also open: {en}"})
    else:
        _locate_loose(db, kind, key, catalog, state, ended, lines, warnings, say)

    bucket = _board_bucket(db, kind, key)
    if bucket:
        lines.append(_line("ستون در صفحه انبار", "Warehouse board column", _BUCKET[bucket][0]))
        lines[-1]["value_en"] = _BUCKET[bucket][1]

    result["lines"] = lines
    result["warnings"] = warnings
    result["history"] = [
        {
            "element": _element_name(el),
            "assembly": _line("", "", day=el.assembly_date)["date"],
            "disassembly": _line("", "", day=el.disassembly_date)["date"],
        }
        for el in reversed(lives[-6:])
    ]
    return result


def _locate_loose(db: Session, kind: str, key: str, catalog, state, ended, lines, warnings, say) -> None:
    """A piece that is on no element and in no open request."""
    company = db.get(models.WhCompany, state.company_id) if state is not None and state.company_id else None
    name = f" ({company.name})" if company else ""
    status = state.lifecycle_status if state is not None else None
    segregation = _segregation(db, kind, key, ended)

    if status == "decommissioned" or (catalog is not None and catalog.decommission_date):
        say("scrapped", "اسقاط / خارج از رده", "Decommissioned (scrapped)")
        return
    if status == "at_coater":
        say("coater", f"در شرکت پوشش‌دهنده{name}", f"At the coating company{name}", _PROCUREMENT, "/storage?section=coating")
        return
    if status == "ready_dispatch":
        say("ready_dispatch", "در انبار، آماده ارسال برای پوشش", "In the warehouse, ready to send for coating", _PROCUREMENT, "/storage?section=coating")
        return
    if status == "pending_receive":
        say("pending_receive", f"از پوشش برگشته و منتظر تحویل/کنترل{name}", f"Back from coating, waiting to be received{name}", _WAREHOUSE, "/storage")
        return
    job = _open_old_job(db, kind, key, ended)
    if job:
        sent, fa, en, maker = job
        who = f" ({maker})" if maker else ""
        say("sent_out", f"برای {fa} ارسال شده{who} و برگشت ثبت نشده", f"Sent out for {en}{who}, no return recorded", _PROCUREMENT, "/storage")
        lines.append(_line("تاریخ ارسال", "Sent", day=sent))
        return

    source = _pool_source(db, kind, key)
    if source:
        label = {
            "reusable": ("قطعه قابل استفاده (تفکیک‌شده)", "reusable after segregation"),
            "recoated": ("برگشته از پوشش", "back from coating"),
            "purchased": ("خرید جدید", "newly purchased"),
            "unplaced": ("موجود در فهرست و بدون نصب", "in the catalog, not installed"),
        }[source]
        say("stock", f"در استاک آماده مونتاژ — {label[0]}", f"In assembly stock: {label[1]}", _C90, "/elements/assembly-stock")
        return

    if segregation is not None:
        from .segregation_flow import classify_row

        info = classify_row(segregation)
        outcome = {
            "rate_off": ("تفکیک شده: خارج از رده", "segregated: rate off"),
            "coating_problem": ("تفکیک شده: در انبار، نیاز به پوشش‌دهی", "segregated: needs recoating"),
            "mechanical_problem": ("تفکیک شده: در انبار، نیاز به تعمیر مکانیکی", "segregated: needs mechanical repair"),
            "reusable": ("تفکیک شده: قابل استفاده، درجه پوشش ثبت نشده", "reusable, coating grade missing"),
        }.get(info.get("outcome"), ("تفکیک شده: بلاتکلیف (تصمیم ثبت نشده)", "segregated: undecided"))
        say("segregated", outcome[0], outcome[1], None, f"/segregation?serial_nr={segregation.serial_nr}")
        if segregation.decision:
            lines.append(_line("تصمیم تفکیک", "Segregation decision", segregation.decision))
        return

    if ended:
        report = _inspection_report(db, kind, key, ended)
        say("waiting_segregation", "منتظر تفکیک (دمونتاژ شده و تفکیک ثبت نشده)", "Waiting for segregation (disassembled, nothing recorded)", _C90 if report is None else _INSPECTION, "/inspections")
        if report is None:
            warnings.append(
                {
                    "fa": "بعد از دمونتاژ هیچ درخواست بازرسی، فرم بازرسی یا تفکیکی برای این قطعه ثبت نشده و در هیچ کارتابلی نیست. اگر دوباره مونتاژ شده، آن مونتاژ در نرم‌افزار ثبت نشده است.",
                    "en": "Nothing was recorded after disassembly and no cartable holds it. If it was assembled again, that assembly was never entered.",
                }
            )
        else:
            lines.append(_line("فرم بازرسی", "Inspection report", report.inspection_reason or f"#{report.id}", report.inspection_date))
        return

    if catalog is not None:
        say("warehouse", "در انبار (هنوز روی هیچ المنتی ثبت نشده)", "In the warehouse, never installed", _WAREHOUSE, "/storage")
        return
    say("unknown", "فقط در سوابق دیده می‌شود؛ محل فعلی ثبت نشده", "Only found in history; no current place recorded")


def locate(db: Session, q: str) -> dict:
    pieces = find_pieces(db, q)
    return {"total": len(pieces), "items": [locate_piece(db, kind, key) for kind, key in pieces[:MAX_PIECES]]}
