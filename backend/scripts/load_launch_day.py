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


def wipe() -> None:
    names = {row[0] for row in engine.connect().execute(text("SELECT name FROM sqlite_master WHERE type='table'"))}
    with engine.begin() as conn:
        conn.execute(text("PRAGMA foreign_keys=OFF"))
        for table in WIPE:
            if table in names:
                conn.execute(text(f"DELETE FROM {table}"))
        conn.execute(text("PRAGMA foreign_keys=ON"))


def main(paths: list[str]) -> int:
    files = [Path(p) for p in paths]
    missing = [str(p) for p in files if not p.is_file()]
    if missing:
        print("missing", missing)
        return 1
    ordered: list[tuple[str, Path]] = []
    for slot, _needle in SLOT_FILES:
        match = next((p for p in files if _slot_for(p) == slot), None)
        if match:
            ordered.append((slot, match))
    print("wipe")
    wipe()
    db = SessionLocal()
    failed = False
    try:
        for slot, path in ordered:
            print(f"import {slot} {path.name}", flush=True)
            result = import_launch_workbook(db, slot, path.name, path.read_bytes(), user_name="launch", dry_run=False)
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
