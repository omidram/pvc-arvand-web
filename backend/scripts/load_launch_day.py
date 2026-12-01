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

from sqlalchemy import text  # noqa: E402

from app.database import SessionLocal, engine  # noqa: E402
from app.launch_import import file_matches, import_launch_workbook  # noqa: E402

# Queues the new position files own. Shutdowns, voltage, lab, and elements stay.
WIPE = (
    "wf_notifications",
    "wf_events",
    "wf_work_order_labors",
    "wf_work_orders",
    "wf_coating_items",
    "wf_coating_packages",
    "wf_coating_batches",
    "wf_purchase_items",
    "wf_purchases",
    "wf_assemble_requests",
    "wf_inspection_requests",
    "wf_cell_requests",
    "element_shop_events",
    "element_shop_states",
    "electrode_segregations",
    "membrane_stock_moves",
    "membrane_stock",
    "anode_recoating",
    "cathode_recoating",
    "wh_lifecycle_events",
    "wh_element_states",
    "assembly_inspection_reports",
)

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
    name = path.name
    if "مونتاژ" in name or "montage" in name.lower():
        return "elements"
    for slot, needle in SLOT_FILES:
        if slot == "elements":
            continue
        if file_matches(slot, name) or needle in name.lower():
            return slot
    return None


KEEP_WF = {"wf_settings", "wf_planner_people"}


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
    with engine.connect() as probe:
        names = {row[0] for row in probe.execute(text("SELECT name FROM sqlite_master WHERE type='table'"))}
    tables: list[str] = []
    seen: set[str] = set()
    dynamic = sorted(name for name in names if name.startswith("wf_") and name not in KEEP_WF)
    for table in (*WIPE, *dynamic):
        if table in names and table not in seen:
            tables.append(table)
            seen.add(table)
    print(f"clear {len(tables)} old flow tables", flush=True)
    with engine.begin() as conn:
        conn.execute(text("PRAGMA foreign_keys=OFF"))
        total = len(tables)
        for index, table in enumerate(tables, start=1):
            count = conn.execute(text(f"SELECT count(*) FROM {table}")).scalar() or 0
            _bar(f"clear {table}", index, total)
            conn.execute(text(f"DELETE FROM {table}"))
            print(f"    {table}: {count} rows removed", flush=True)
        conn.execute(text("PRAGMA foreign_keys=ON"))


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


def main(paths: list[str]) -> int:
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
