"""Load the official go-live workbooks into the plant database.

Keeps shutdowns, voltage, amperage, laboratory results, and Assembly Data.
Clears the queues those workbooks replace (workflows, shop, segregation,
membrane stock, recoating, and the coating-location snapshot), then imports
the montage workbook and each position file through the same importers the
Settings screen uses.
"""
from __future__ import annotations

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from app.database import SessionLocal  # noqa: E402
from app.launch_import import classify_workbook, clear_old_flows, import_launch_workbook  # noqa: E402

SLOT_FILES = (
    ("elements", "مونتاژ"),
    ("assembly", "waiting for assembly"),
    ("coating", "coating problem"),
    ("mechanical", "mechanical problem"),
    ("rateoff", "rate off"),
    ("membrane", "membrane stock"),
    ("packed", "packed ready"),
    ("atcoater", "at coating"),
    ("ready", "ready in shop"),
    ("qc", "waiting for qc"),
    ("tafkik", "inspection process"),
    ("disassemble", "dissassemble"),
    ("pickup", "pick up to cell shop"),
)


def _slot_for(path: Path) -> str | None:
    return classify_workbook(path.name)


def _bar(label: str, done: int, total: int) -> None:
    total = max(total, 1)
    done = min(max(done, 0), total)
    width = 24
    filled = int(width * done / total)
    bar = "#" * filled + "-" * (width - filled)
    pct = int(100 * done / total)
    print(f"    [{bar}] {pct:3d}%  {done}/{total}  {label}", flush=True)


def show_progress(label: str, done: int, total: int) -> None:
    _bar(label, done, total)


def wipe() -> None:
    rows = clear_old_flows(show_progress)
    for row in rows:
        print(f"    {row['table']}: {row['removed']} rows removed", flush=True)


REQUIRED = (
    "elements",
    "assembly",
    "coating",
    "mechanical",
    "rateoff",
    "membrane",
    "packed",
    "atcoater",
    "ready",
    "tafkik",
    "pickup",
)


def _looks_like_montage(path: Path) -> bool:
    try:
        from openpyxl import load_workbook
    except ImportError:
        return False
    wb = load_workbook(path, read_only=True, data_only=True)
    try:
        ws = wb.worksheets[0]
        blob = ""
        for index, row in enumerate(ws.iter_rows(values_only=True), start=1):
            blob += " ".join("" if cell is None else str(cell) for cell in row)
            if index >= 3:
                break
    finally:
        wb.close()
    folded = blob.replace(" ", "").lower()
    return "anode" in folded and ("شمارهالمنت" in folded or "مونتاژ" in blob)


def collect_dir(directory: Path) -> dict[str, Path]:
    found: dict[str, Path] = {}
    books = sorted(path for path in directory.rglob("*") if path.is_file() and path.suffix.lower() == ".xlsx")
    for path in books:
        slot = _slot_for(path)
        if slot and slot not in found:
            found[slot] = path
    if "elements" not in found:
        for path in books:
            if _looks_like_montage(path):
                found["elements"] = path
                break
    return found


def _soft(result: dict) -> bool:
    """An empty official workbook is finished. A real rejection is not."""
    if result.get("ok"):
        return True
    message = str(result.get("error") or "")
    return "داده ندارد" in message


def load_zip(zip_path: Path, *, plan_only: bool, only: str | None = None) -> int:
    from app.launch_import import plan_launch_zip, read_launch_zip

    if not zip_path.is_file():
        print(f"فایل زیپ پیدا نشد: {zip_path}")
        return 1
    print(f"zip {zip_path}", flush=True)
    try:
        rows, blobs = plan_launch_zip(read_launch_zip(zip_path.read_bytes()))
    except ValueError as exc:
        print(exc)
        return 1
    for row in rows:
        print(f"  {row['state']:8} {str(row['slot'] or '-'):12} {row['name']} {row['error'] or ''}", flush=True)
    missing = [
        slot
        for slot in REQUIRED
        if not any(row["slot"] == slot and row["state"] == "pending" for row in rows)
    ]
    if only:
        if not any(row["slot"] == only and row["state"] == "pending" for row in rows):
            print("این بخش در زیپ نیست:", only)
            return 1
    elif missing:
        print("این بخش‌ها در زیپ نیستند:", ", ".join(missing))
        return 1
    if plan_only:
        print("plan only")
        return 0
    print("schema", flush=True)
    try:
        import app.main  # noqa: F401  same column updates the server applies when it starts
    except Exception as exc:
        print(f"آماده‌سازی جدول‌ها نشد: {exc}")
        return 1
    pending = [(index, row) for index, row in enumerate(rows) if row["state"] == "pending"]
    if only:
        pending = [item for item in pending if item[1]["slot"] == only]
        print(f"only {only}", flush=True)
    else:
        print("wipe", flush=True)
        wipe()
    db = SessionLocal()
    failed = False
    try:
        for number, (index, row) in enumerate(pending, start=1):
            print(f"[{number}/{len(pending)}] import {row['slot']} {row['name']}", flush=True)
            try:
                result = import_launch_workbook(
                    db,
                    row["slot"],
                    row["name"],
                    blobs[index],
                    user_name="launch",
                    dry_run=False,
                    progress=show_progress,
                )
            except Exception as exc:
                db.rollback()
                print(f"  FAIL {row['slot']}: {exc}", flush=True)
                if row["slot"] in REQUIRED:
                    failed = True
                continue
            soft = _soft(result)
            print(
                f"  {'OK' if soft else 'FAIL'} accepted={result.get('accepted')} "
                f"rejected={result.get('rejected_count')} error={result.get('error')}",
                flush=True,
            )
            for item in (result.get("rejected") or [])[:8]:
                print("   ", item, flush=True)
            if not soft and row["slot"] in REQUIRED:
                failed = True
        if failed:
            print("ورود زیپ ناتمام ماند.", flush=True)
            return 1
        _finish(db, rows, blobs)
    except Exception as exc:
        db.rollback()
        print(f"هم‌ترازی رابطه‌ها نشد: {exc}", flush=True)
        return 1
    finally:
        db.close()
    print("ورود زیپ تمام شد.", flush=True)
    return 0


def _finish(db, rows, blobs) -> None:
    """Canonical cell names, open flows, and a Table files snapshot of every table."""
    from app.element_dashboard import clear_cache
    from app.plant_topology import format_electrolyzer_name
    from app.relations_sync import align_open_flows, apply_defined_groups
    from app.relationship_audit import fill_blank_masters
    from app.routers.workflow import clear_pool_cache
    from app.table_files import snapshot_registered, snapshot_table
    import app.models as models

    print("links", flush=True)
    renamed = 0
    for el in db.query(models.Element).all():
        name = format_electrolyzer_name(el.electrolyzer)
        if name and el.electrolyzer != name:
            el.electrolyzer = name
            renamed += 1
    db.flush()
    elements = db.query(models.Element).all()
    filled = fill_blank_masters(db)
    groups = apply_defined_groups(db)
    flows = align_open_flows(db, elements)
    db.commit()
    print(f"  electrolyzers={renamed} masters={filled} groups={groups} flows={flows}", flush=True)
    clear_cache()
    clear_pool_cache()
    print("table files", flush=True)
    saved = snapshot_registered(db)
    for index, row in enumerate(rows):
        if row.get("slot") == "elements":
            snapshot_table(db, "elements", blobs[index], row["name"])
            break
    print(f"  {len(saved)} tables written", flush=True)


def load_tafkik_file(path: Path) -> int:
    """Replace historical TAFKIK rows with the bundled workbook. Launch-file rows stay."""
    from sqlalchemy import or_

    from app import models
    from app.plant_import import parse_tafkik_excel
    from app.routers.segregation import apply_tafkik_records

    if not path.is_file():
        print(f"فایل تفکیک پیدا نشد: {path}")
        return 1
    parsed = parse_tafkik_excel(path.read_bytes())
    records = parsed.get("records") or []
    print(f"tafkik parsed {len(records)} sheets={parsed.get('sheet')}", flush=True)
    if not records:
        print("ردیف تفکیکی در فایل نیست.")
        return 1
    db = SessionLocal()
    try:
        removed = (
            db.query(models.ElectrodeSegregation)
            .filter(
                or_(
                    models.ElectrodeSegregation.remarks.is_(None),
                    ~models.ElectrodeSegregation.remarks.contains("ACM-LAUNCH:"),
                )
            )
            .delete(synchronize_session=False)
        )
        print(f"removed previous tafkik rows {removed}", flush=True)
        db.flush()
        result = apply_tafkik_records(db, records, commit=True)
        print(f"written {result.get('imported_rows')}", flush=True)
    except Exception as exc:
        db.rollback()
        print(f"ورود تفکیک نشد: {exc}", flush=True)
        return 1
    finally:
        db.close()
    return 0


def main(paths: list[str]) -> int:
    if "--tafkik" in paths:
        slot = paths.index("--tafkik")
        if slot + 1 >= len(paths):
            print("مسیر فایل تفکیک داده نشده.")
            return 1
        return load_tafkik_file(Path(paths[slot + 1]))
    if "--zip" in paths:
        slot = paths.index("--zip")
        if slot + 1 >= len(paths):
            print("مسیر فایل زیپ داده نشده.")
            return 1
        only = paths[paths.index("--only") + 1] if "--only" in paths and paths.index("--only") + 1 < len(paths) else None
        return load_zip(Path(paths[slot + 1]), plan_only="--plan" in paths, only=only)
    if paths and paths[0] == "--dir":
        if len(paths) != 2 or not Path(paths[1]).is_dir():
            print("پوشه فایل‌های اکسل پیدا نشد.")
            return 1
        found = collect_dir(Path(paths[1]))
        missing = [slot for slot in REQUIRED if slot not in found]
        if missing:
            print("این فایل‌ها در پوشه نیستند:", ", ".join(missing))
            print("پوشه:", paths[1])
            for slot, path in sorted(found.items()):
                print(f"  {slot}: {path.name}")
            return 1
        ordered = [(slot, found[slot]) for slot, _needle in SLOT_FILES if slot in found]
        for slot, path in ordered:
            print(f"file {slot}: {path}")
    else:
        files = [Path(p) for p in paths]
        missing_paths = [str(p) for p in files if not p.is_file()]
        if missing_paths:
            print("این مسیرها فایل نیستند:")
            for item in missing_paths:
                print(" ", item)
            return 1
        ordered = []
        for slot, _needle in SLOT_FILES:
            match = next((p for p in files if _slot_for(p) == slot), None)
            if match:
                ordered.append((slot, match))
    print("wipe")
    wipe()
    db = SessionLocal()
    failed = False
    try:
        for index, (slot, path) in enumerate(ordered, start=1):
            print(f"[{index}/{len(ordered)}] import {slot} {path.name}", flush=True)
            result = import_launch_workbook(
                db,
                slot,
                path.name,
                path.read_bytes(),
                user_name="launch",
                dry_run=False,
                progress=show_progress,
            )
            print(
                f"  ok={result.get('ok')} accepted={result.get('accepted')} "
                f"rejected={result.get('rejected_count')} error={result.get('error')}",
                flush=True,
            )
            for item in (result.get("rejected") or [])[:12]:
                print("   ", item, flush=True)
            if not result.get("ok") and result.get("error") and "ردیف" not in str(result.get("error")) and "داده ندارد" not in str(result.get("error")):
                failed = True
    finally:
        db.close()
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
