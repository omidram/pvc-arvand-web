from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from sqlalchemy import inspect, text

from . import alerts_engine, arialims_sync_scheduler, audit, backup_scheduler, models, ticket_models, voltage_sync_scheduler, workflow_models  # noqa: F401
from .audit_middleware import AuditMiddleware
from .auth import INSPECTION_COLLAB_KEYS, require_any_form_access, require_form_access, seed_default_admin
from .cell_component_names import persist_industrial_names
from .inspection_reason_names import persist_industrial_reasons
from .config import settings
from .database import Base, SessionLocal, engine
from .paths import static_dir
from .routers import (
    activity as activity_router_module,
    activity_reports as activity_reports_router_module,
    analyses,
    arrangement_board as arrangement_board_router_module,
    assembly_inspections,
    field_options as field_options_router_module,
    formulas as formulas_router_module,
    group_overview as group_overview_router_module,
    auth as auth_router_module,
    backup as backup_router_module,
    bluestar as bluestar_router_module,
    components,
    config as config_router,
    data_transfer,
    database as database_router_module,
    demo as demo_router_module,
    db_tables,
    directory as directory_router_module,
    element_dashboard as element_dashboard_router_module,
    elements,
    imports as imports_router_module,
    uploads as uploads_router_module,
    inspections,
    launch_import as launch_import_router_module,
    logs as logs_router_module,
    maintenance_reports as maintenance_reports_router_module,
    monitoring as monitoring_router_module,
    relations as relations_router_module,
    remarks,
    reports,
    roles as roles_router_module,
    global_search,
    search,
    segregation,
    shutdowns,
    statistics,
    system as system_router_module,
    storage as storage_router_module,
    table_files as table_files_router_module,
    tickets as tickets_router_module,
    un_ce as un_ce_router_module,
    cathodic_ce as cathodic_ce_router_module,
    warehouse_lifecycle as warehouse_lifecycle_router_module,
    work_orders as work_orders_router_module,
    membrane_stock as membrane_stock_router_module,
    workflow as workflow_router_module,
    users as users_router_module,
    voltage,
    voltage_sync as voltage_sync_router_module,
    arialims_sync as arialims_sync_router_module,
)

Base.metadata.create_all(bind=engine)

from .serial_codes import register as register_serial_codes

register_serial_codes()

from .table_files import register_builtin

register_builtin()


def _ensure_user_auth_source() -> None:
    try:
        columns = {col["name"] for col in inspect(engine).get_columns("users")}
    except Exception:
        return
    if "auth_source" in columns:
        return
    with engine.begin() as conn:
        conn.execute(text("ALTER TABLE users ADD COLUMN auth_source VARCHAR(20) DEFAULT 'local'"))


def _ensure_user_role_id() -> None:
    try:
        columns = {col["name"] for col in inspect(engine).get_columns("users")}
    except Exception:
        return
    if "role_id" in columns:
        return
    with engine.begin() as conn:
        conn.execute(text("ALTER TABLE users ADD COLUMN role_id INTEGER"))


_INSPECTION_SHEET_COLUMNS = {
    "client": "TEXT",
    "anode_nr": "TEXT",
    "cathode_nr": "TEXT",
    "membrane_nr": "TEXT",
    "membrane_type": "TEXT",
    "electrolyzer": "TEXT",
    "position": "TEXT",
    "operation_days": "TEXT",
    "electrode_nr_anode": "TEXT",
    "electrode_nr_cathode": "TEXT",
    "deformation_pan": "TEXT",
    "deformation_electrode": "TEXT",
    "coloured_area": "TEXT",
    "coloured_electrode": "TEXT",
    "coloured_pan": "TEXT",
    "deposits": "TEXT",
    "leakage_pan": "TEXT",
    "leakage_web": "TEXT",
    "leakage_corner": "TEXT",
    "leakage_outlet": "TEXT",
    "leakage_inlet": "TEXT",
    "leakage_pan_cathode": "TEXT",
    "leakage_web_cathode": "TEXT",
    "leakage_corner_cathode": "TEXT",
    "leakage_outlet_cathode": "TEXT",
    "leakage_inlet_cathode": "TEXT",
    "leakage_flange": "TEXT",
    "leakage_flange_cathode": "TEXT",
    "xrf_anode_na": "INTEGER DEFAULT 0",
    "xrf_cathode_na": "INTEGER DEFAULT 0",
    "signature": "TEXT",
    "sample_cathode_note": "TEXT",
    "sample_anode_note": "TEXT",
    "sample_membrane_note": "TEXT",
    "xrf_anode": "TEXT",
    "xrf_cathode": "TEXT",
    "sign_insp_name": "TEXT",
    "sign_insp_image": "TEXT",
    "sign_insp_at": "TEXT",
    "sign_insp_shift": "VARCHAR(1)",
    "sign_maint_name": "TEXT",
    "sign_maint_image": "TEXT",
    "sign_maint_at": "TEXT",
    "sign_proc_name": "TEXT",
    "sign_proc_image": "TEXT",
    "sign_proc_at": "TEXT",
}


def _ensure_inspection_sheet_columns() -> None:
    """create_all does not add columns to a table that already exists."""
    try:
        present = {col["name"] for col in inspect(engine).get_columns("inspection_reports")}
    except Exception:
        return
    missing = [name for name in _INSPECTION_SHEET_COLUMNS if name not in present]
    if not missing:
        return
    with engine.begin() as conn:
        for name in missing:
            conn.execute(text(f"ALTER TABLE inspection_reports ADD COLUMN {name} {_INSPECTION_SHEET_COLUMNS[name]}"))


def _ensure_cathodic_ce_columns() -> None:
    """create_all does not add columns to a table that already exists."""
    columns = {
        "sign_insp_name": "VARCHAR(150)",
        "sign_insp_image": "TEXT",
        "sign_insp_at": "VARCHAR(40)",
        "sign_proc_name": "VARCHAR(150)",
        "sign_proc_image": "TEXT",
        "sign_proc_at": "VARCHAR(40)",
    }
    try:
        present = {col["name"] for col in inspect(engine).get_columns("cathodic_ce_sheets")}
    except Exception:
        return
    missing = [name for name in columns if name not in present]
    if not missing:
        return
    with engine.begin() as conn:
        for name in missing:
            conn.execute(text(f"ALTER TABLE cathodic_ce_sheets ADD COLUMN {name} {columns[name]}"))


def _ensure_workflow_redesign() -> None:
    """Coating/purchase steps from the warehouse flow charts, plus columns create_all will not add."""
    alters = {
        "wf_coating_batches": {"excel_emailed_at": "DATETIME"},
        "wf_coating_packages": {"dispatch_date": "DATE", "expected_return_date": "DATE"},
        "wf_settings": {
            "planner_skills": "TEXT",
            "inspection_send_limit": "INTEGER DEFAULT 40",
            "pair_repair_done": "INTEGER DEFAULT 0",
        },
        "wf_work_order_labors": {"kind": "VARCHAR(10) DEFAULT 'actual'", "data": "TEXT"},
    }
    try:
        tables = set(inspect(engine).get_table_names())
    except Exception:
        return
    with engine.begin() as conn:
        for table, columns in alters.items():
            if table not in tables:
                continue
            present = {col["name"] for col in inspect(engine).get_columns(table)}
            for name, ddl in columns.items():
                if name not in present:
                    conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {name} {ddl}"))
        if "wf_coating_batches" in tables:
            conn.execute(text("UPDATE wf_coating_batches SET status = 'await_return' WHERE status IN ('at_coater', 'await_report')"))
            conn.execute(
                text(
                    "UPDATE wf_coating_packages SET dispatch_date = ("
                    "SELECT dispatch_date FROM wf_coating_batches b WHERE b.id = wf_coating_packages.batch_id"
                    ") WHERE dispatch_date IS NULL"
                )
            )
            conn.execute(
                text(
                    "UPDATE wf_coating_packages SET expected_return_date = ("
                    "SELECT expected_return_date FROM wf_coating_batches b WHERE b.id = wf_coating_packages.batch_id"
                    ") WHERE expected_return_date IS NULL"
                )
            )
        if "wf_cell_requests" in tables:
            present = {col["name"] for col in inspect(engine).get_columns("wf_cell_requests")}
            if "request_kind" not in present:
                conn.execute(text("ALTER TABLE wf_cell_requests ADD COLUMN request_kind VARCHAR(20) DEFAULT 'removal'"))
            if "shop_note" not in present:
                conn.execute(text("ALTER TABLE wf_cell_requests ADD COLUMN shop_note TEXT"))
        if "wf_purchases" in tables:
            present = {col["name"] for col in inspect(engine).get_columns("wf_purchases")}
            if "decisions" not in present:
                conn.execute(text("ALTER TABLE wf_purchases ADD COLUMN decisions TEXT"))
            conn.execute(text("UPDATE wf_purchases SET status = 'await_registration' WHERE status = 'ordered' AND delivery_date IS NOT NULL"))
            conn.execute(text("DELETE FROM wf_planner_people WHERE skill LIKE '%?%'")) if "wf_planner_people" in tables else None
            conn.execute(text("UPDATE wf_purchases SET status = 'await_confirm_insp' WHERE status = 'await_confirm' AND decisions LIKE '%\"process\"%'"))
            conn.execute(text("UPDATE wf_purchases SET status = 'await_order' WHERE status = 'ordered' AND delivery_date IS NULL"))
    try:
        from .database import SessionLocal
        from .routers.workflow import sync_open_cell_remarks

        db = SessionLocal()
        try:
            sync_open_cell_remarks(db)
        finally:
            db.close()
    except Exception:
        pass


_ensure_user_auth_source()
_ensure_user_role_id()
def _ensure_inspection_decision_column() -> None:
    """Parallel inspector / process decisions live on the inspection request."""
    try:
        present = {col["name"] for col in inspect(engine).get_columns("wf_inspection_requests")}
    except Exception:
        return
    if "decisions" not in present:
        with engine.begin() as conn:
            conn.execute(text("ALTER TABLE wf_inspection_requests ADD COLUMN decisions TEXT"))
        present.add("decisions")
    if "deposits" not in present:
        with engine.begin() as conn:
            conn.execute(text("ALTER TABLE wf_inspection_requests ADD COLUMN deposits TEXT"))
        present.add("deposits")
    for column in ("anode_tube", "cathode_tube", "anode_spacer", "cathode_spacer", "frame_gasket"):
        if column not in present:
            with engine.begin() as conn:
                conn.execute(text(f"ALTER TABLE wf_inspection_requests ADD COLUMN {column} TEXT"))
            present.add(column)


def _ensure_disassembly_inspection_codes() -> None:
    """Dismantling inspections already stored as IN-… become DS-…. Recoating stays IN-."""
    try:
        tables = set(inspect(engine).get_table_names())
    except Exception:
        return
    if "wf_inspection_requests" not in tables:
        return
    insp_cols = {col["name"] for col in inspect(engine).get_columns("wf_inspection_requests")}
    if "code" not in insp_cols or "disassembly_date" not in insp_cols:
        return
    reason_sql = "AND (reason IS NULL OR reason NOT LIKE 'Recoating%')" if "reason" in insp_cols else ""
    seg_cols: set[str] = set()
    if "electrode_segregations" in tables:
        seg_cols = {col["name"] for col in inspect(engine).get_columns("electrode_segregations")}
    note_cols: set[str] = set()
    if "wf_notifications" in tables:
        note_cols = {col["name"] for col in inspect(engine).get_columns("wf_notifications")}
    with engine.begin() as conn:
        rows = conn.execute(
            text(
                "SELECT id, code FROM wf_inspection_requests "
                f"WHERE code LIKE 'IN-%' AND disassembly_date IS NOT NULL {reason_sql}"
            )
        ).fetchall()
        for row in rows:
            old = str(row.code or "")
            if not old.startswith("IN-"):
                continue
            new = "DS" + old[2:]
            clash = conn.execute(text("SELECT id FROM wf_inspection_requests WHERE code = :code"), {"code": new}).first()
            if clash is not None:
                continue
            conn.execute(text("UPDATE wf_inspection_requests SET code = :new WHERE id = :id"), {"new": new, "id": row.id})
            if "title" in note_cols:
                conn.execute(
                    text(
                        "UPDATE wf_notifications SET title = REPLACE(title, :old, :new) "
                        "WHERE flow = 'inspection' AND record_id = :id"
                    ),
                    {"old": old, "new": new, "id": row.id},
                )
            if "inspection_form_serial" in seg_cols:
                conn.execute(
                    text("UPDATE electrode_segregations SET inspection_form_serial = :new WHERE inspection_form_serial = :old"),
                    {"old": old, "new": new},
                )
            if "remarks" in seg_cols:
                conn.execute(
                    text("UPDATE electrode_segregations SET remarks = REPLACE(remarks, :old, :new) WHERE remarks LIKE :like"),
                    {"old": old, "new": new, "like": f"%{old}%"},
                )


_ensure_inspection_sheet_columns()
_ensure_inspection_decision_column()
_ensure_cathodic_ce_columns()
_ensure_workflow_redesign()
_ensure_disassembly_inspection_codes()


def _ensure_ticket_read_column() -> None:
    """Tickets show who has read them. Earlier opens are taken from the notifications they cleared."""
    try:
        present = {col["name"] for col in inspect(engine).get_columns("ticket_participants")}
    except Exception:
        return
    if "read_at" in present:
        return
    with engine.begin() as conn:
        conn.execute(text("ALTER TABLE ticket_participants ADD COLUMN read_at DATETIME"))
        conn.execute(
            text(
                "UPDATE ticket_participants SET read_at = (SELECT MAX(n.read_at) FROM ticket_notifications n "
                "WHERE n.ticket_id = ticket_participants.ticket_id AND n.user_id = ticket_participants.user_id)"
            )
        )


_ensure_ticket_read_column()


def _ensure_element_remark_columns() -> None:
    try:
        present = {col["name"] for col in inspect(engine).get_columns("elements")}
    except Exception:
        return
    alters: list[str] = []
    if "membrane_remark" not in present:
        alters.append("ALTER TABLE elements ADD COLUMN membrane_remark TEXT")
    if "anode_remark" not in present:
        alters.append("ALTER TABLE elements ADD COLUMN anode_remark TEXT")
    if "cathode_remark" not in present:
        alters.append("ALTER TABLE elements ADD COLUMN cathode_remark TEXT")
    if not alters:
        return
    with engine.begin() as conn:
        for statement in alters:
            conn.execute(text(statement))


_ensure_element_remark_columns()


def _ensure_plant_settings_session_idle() -> None:
    try:
        present = {col["name"] for col in inspect(engine).get_columns("plant_settings")}
    except Exception:
        return
    if "session_idle_minutes" in present:
        return
    with engine.begin() as conn:
        conn.execute(text("ALTER TABLE plant_settings ADD COLUMN session_idle_minutes INTEGER DEFAULT 30"))


_ensure_plant_settings_session_idle()


def _ensure_plant_settings_electricity_price() -> None:
    try:
        present = {col["name"] for col in inspect(engine).get_columns("plant_settings")}
    except Exception:
        return
    if "electricity_price_per_kw" in present:
        return
    with engine.begin() as conn:
        conn.execute(text("ALTER TABLE plant_settings ADD COLUMN electricity_price_per_kw FLOAT"))


_ensure_plant_settings_electricity_price()


def _ensure_plant_settings_capacity_target() -> None:
    try:
        present = {col["name"] for col in inspect(engine).get_columns("plant_settings")}
    except Exception:
        return
    if "capacity_target_pct" in present:
        return
    with engine.begin() as conn:
        conn.execute(text("ALTER TABLE plant_settings ADD COLUMN capacity_target_pct FLOAT"))


_ensure_plant_settings_capacity_target()


def _ensure_plant_settings_show_cell_health() -> None:
    try:
        present = {col["name"] for col in inspect(engine).get_columns("plant_settings")}
    except Exception:
        return
    if "show_cell_health" in present:
        return
    with engine.begin() as conn:
        conn.execute(text("ALTER TABLE plant_settings ADD COLUMN show_cell_health BOOLEAN DEFAULT 0"))


_ensure_plant_settings_show_cell_health()


def _ensure_voltage_sync_shift_columns() -> None:
    try:
        present = {col["name"] for col in inspect(engine).get_columns("voltage_sync_settings")}
    except Exception:
        return
    wanted = {
        "shift_report_enabled": "BOOLEAN DEFAULT 1",
        "shift_report_url": "VARCHAR(500)",
        "shift_report_times": "VARCHAR(60)",
        "shift_last_run_at": "DATETIME",
        "shift_last_status": "VARCHAR(20)",
        "shift_last_message": "VARCHAR(500)",
    }
    with engine.begin() as conn:
        for name, ddl in wanted.items():
            if name not in present:
                conn.execute(text(f"ALTER TABLE voltage_sync_settings ADD COLUMN {name} {ddl}"))


_ensure_voltage_sync_shift_columns()


def _ensure_shift_train_ton() -> None:
    try:
        present = {col["name"] for col in inspect(engine).get_columns("cellroom_shift_loads")}
    except Exception:
        return
    if "train_ton_h" in present:
        return
    with engine.begin() as conn:
        conn.execute(text("ALTER TABLE cellroom_shift_loads ADD COLUMN train_ton_h FLOAT"))


_ensure_shift_train_ton()


def _ensure_user_last_seen() -> None:
    try:
        present = {col["name"] for col in inspect(engine).get_columns("users")}
    except Exception:
        return
    if "last_seen_at" in present:
        return
    with engine.begin() as conn:
        conn.execute(text("ALTER TABLE users ADD COLUMN last_seen_at DATETIME"))


_ensure_user_last_seen()


def _ensure_element_dashboard_queue_days() -> None:
    try:
        present = {col["name"] for col in inspect(engine).get_columns("element_dashboard_settings")}
    except Exception:
        return
    if not present or "shop_queue_days" in present:
        return
    with engine.begin() as conn:
        conn.execute(text("ALTER TABLE element_dashboard_settings ADD COLUMN shop_queue_days INTEGER"))


_ensure_element_dashboard_queue_days()




def _ensure_segregation_disassemble_date() -> None:
    try:
        present = {col["name"] for col in inspect(engine).get_columns("electrode_segregations")}
    except Exception:
        return
    if "disassemble_date" in present or "dismantle_date" not in present:
        return
    with engine.begin() as conn:
        conn.execute(text("ALTER TABLE electrode_segregations RENAME COLUMN dismantle_date TO disassemble_date"))


_ensure_segregation_disassemble_date()


def _ensure_segregation_enrich_columns() -> None:
    try:
        present = {col["name"] for col in inspect(engine).get_columns("electrode_segregations")}
    except Exception:
        return
    additions = {
        "decommission_date": "DATE",
        "pair_serial_nr": "VARCHAR(50)",
        "pair_xrf": "VARCHAR(100)",
        "decommission_voltage": "FLOAT",
        "decommission_ka": "FLOAT",
        "decommission_temp": "FLOAT",
        "inspection_form_serial": "VARCHAR(150)",
    }
    for name, sql_type in additions.items():
        if name in present:
            continue
        with engine.begin() as conn:
            conn.execute(text(f"ALTER TABLE electrode_segregations ADD COLUMN {name} {sql_type}"))
        present.add(name)


_ensure_segregation_enrich_columns()


def _clear_text_in_segregation_measures() -> None:
    """SQLite kept status notes such as «قابل استفاده» inside the kiloampere column.

    A non-numeric note moves into the decision when that cell is still empty, then the
    measure becomes null so ElectrodeSegregationRead can return the row.
    """
    from .schemas import loose_float

    try:
        present = {col["name"] for col in inspect(engine).get_columns("electrode_segregations")}
    except Exception:
        return
    measures = [name for name in ("decommission_voltage", "decommission_ka", "decommission_temp") if name in present]
    if not measures:
        return
    decision_ok = "decision" in present
    selected = ["id"] + (["decision"] if decision_ok else []) + measures
    try:
        with engine.begin() as conn:
            rows = conn.execute(
                text(
                    "SELECT "
                    + ", ".join(selected)
                    + " FROM electrode_segregations WHERE "
                    + " OR ".join(f"typeof({name}) = 'text'" for name in measures)
                )
            ).mappings().all()
    except Exception:
        return
    try:
        with engine.begin() as conn:
            for row in rows:
                values = {}
                for name in measures:
                    raw = row[name]
                    if not isinstance(raw, str):
                        continue
                    values[name] = loose_float(raw)
                if not values:
                    continue
                decision = (row["decision"] or "").strip() if decision_ok else "kept"
                raw_note = row.get("decommission_ka")
                note = raw_note if isinstance(raw_note, str) else ""
                if decision_ok and not decision and values.get("decommission_ka") is None and note.strip():
                    conn.execute(
                        text("UPDATE electrode_segregations SET decision = :note WHERE id = :id"),
                        {"note": note.strip()[:200], "id": row["id"]},
                    )
                assignments = ", ".join(f"{name} = :{name}" for name in values)
                conn.execute(
                    text(f"UPDATE electrode_segregations SET {assignments} WHERE id = :id"),
                    {**values, "id": row["id"]},
                )
    except Exception:
        return


_clear_text_in_segregation_measures()


def _ensure_shutdown_trip_columns() -> None:
    try:
        present = {col["name"] for col in inspect(engine).get_columns("shutdowns")}
    except Exception:
        return
    for name in ("ka_before_trip", "ka_after_trip", "lost_load", "lost_production", "mtbf_days"):
        if name in present:
            continue
        with engine.begin() as conn:
            conn.execute(text(f"ALTER TABLE shutdowns ADD COLUMN {name} FLOAT"))
        present.add(name)
    if "shutdown_type" not in present:
        with engine.begin() as conn:
            conn.execute(text("ALTER TABLE shutdowns ADD COLUMN shutdown_type VARCHAR(100)"))
    defaults = ("Trip", "Planned", "Emergency", "Process")
    db = SessionLocal()
    try:
        have = {(row.name or "").strip().casefold() for row in db.query(models.ShutdownType).all()}
        for name in defaults:
            if name.casefold() not in have:
                db.add(models.ShutdownType(name=name))
        db.commit()
    except Exception:
        db.rollback()
    finally:
        db.close()


_ensure_shutdown_trip_columns()


def _drop_offline_electrolyzer_samples() -> None:
    """E1 and H2 left service on 17 Aban 1405. Drop voltage and kA stored from that day on."""
    statements = (
        "DELETE FROM voltage_readings WHERE electrolyzer IN ('E1', 'H2') AND date >= '2026-11-08'",
        "DELETE FROM electrolyzer_normalizations WHERE electrolyzer IN ('E1', 'H2') AND date >= '2026-11-08'",
        "DELETE FROM voltage_readings WHERE time LIKE '1899-%' OR time LIKE '1900-%'",
        "DELETE FROM electrolyzer_normalizations WHERE time LIKE '1899-%' OR time LIKE '1900-%'",
    )
    try:
        with engine.begin() as conn:
            removed = [conn.execute(text(sql)).rowcount or 0 for sql in statements]
        if any(removed):
            print(f"Removed E1/H2 samples from 17 Aban 1405 onward: {removed[0]} voltages, {removed[1]} loads")
    except Exception as exc:
        print(f"Could not remove E1/H2 samples after 17 Aban 1405: {exc}")


_drop_offline_electrolyzer_samples()


def _repair_shutdown_history() -> None:
    """Drop Excel epoch dates (shown as 1278) and load the two-train shutdown log once."""
    from pathlib import Path

    from .shutdown_monthly_import import load_bundled_train_log, repair_shutdown_dates

    db = SessionLocal()
    try:
        repair_shutdown_dates(db)
        workbook = Path(__file__).resolve().parent / "data" / "train_shutdowns.xlsx"
        if workbook.is_file():
            result = load_bundled_train_log(db, workbook)
            if result["removed"] or result["created"]:
                print(f"Train shutdown log: added {result['created']}, removed {result['removed']} blank repeats")
    except Exception as exc:
        db.rollback()
        print(f"Could not repair shutdown dates: {exc}")
    finally:
        db.close()


_repair_shutdown_history()


def _ensure_coating_warranty_columns() -> None:
    for table, cols in (
        (
            "wf_coating_batches",
            {
                "warranty_months": "INTEGER",
                "warranty_start": "DATE",
            },
        ),
        (
            "anode_recoating",
            {
                "warranty_months": "INTEGER",
                "warranty_start": "DATE",
                "prior_service_days": "INTEGER",
            },
        ),
        (
            "cathode_recoating",
            {
                "warranty_months": "INTEGER",
                "warranty_start": "DATE",
                "prior_service_days": "INTEGER",
            },
        ),
        (
            "wf_purchases",
            {
                "warranty_months": "INTEGER",
                "warranty_start": "DATE",
            },
        ),
    ):
        try:
            present = {col["name"] for col in inspect(engine).get_columns(table)}
        except Exception:
            continue
        for name, sql_type in cols.items():
            if name in present:
                continue
            with engine.begin() as conn:
                conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {name} {sql_type}"))


_ensure_coating_warranty_columns()


def _ensure_normalization_energy_columns() -> None:
    try:
        present = {col["name"] for col in inspect(engine).get_columns("electrolyzer_normalizations")}
    except Exception:
        return
    for name in ("rack_a_avg", "rack_b_avg", "catholyte_conc"):
        if name in present:
            continue
        with engine.begin() as conn:
            conn.execute(text(f"ALTER TABLE electrolyzer_normalizations ADD COLUMN {name} FLOAT"))
        present.add(name)


_ensure_normalization_energy_columns()


def _ensure_voltage_sync_columns() -> None:
    try:
        present = {col["name"] for col in inspect(engine).get_columns("voltage_sync_settings")}
    except Exception:
        return
    additions = {
        "username": "VARCHAR(120)",
        "password": "VARCHAR(255)",
        "daily_time": "VARCHAR(5) DEFAULT '00:00'",
        "lookback_days": "INTEGER DEFAULT 1",
    }
    for name, sql_type in additions.items():
        if name in present:
            continue
        with engine.begin() as conn:
            conn.execute(text(f"ALTER TABLE voltage_sync_settings ADD COLUMN {name} {sql_type}"))
        present.add(name)


_ensure_voltage_sync_columns()


def _ensure_arialims_sync_table() -> None:
    """Ensure arialims_sync_settings exists (create_all already does; keep for future ALTERs)."""
    try:
        tables = set(inspect(engine).get_table_names())
    except Exception:
        return
    models.AriaLimsSyncSettings.__table__.create(bind=engine, checkfirst=True)
    models.AriaLimsSamplingPoint.__table__.create(bind=engine, checkfirst=True)
    present = {col["name"] for col in inspect(engine).get_columns("arialims_sync_settings")}
    additions = {
        "start_mode": "VARCHAR(20) DEFAULT 'lookback'",
        "start_date": "DATE",
        "end_mode": "VARCHAR(20) DEFAULT 'auto'",
        "end_date": "DATE",
        "last_success_at": "TIMESTAMP" if engine.dialect.name == "postgresql" else "DATETIME",
    }
    for name, sql_type in additions.items():
        if name in present:
            continue
        with engine.begin() as conn:
            conn.execute(text(f"ALTER TABLE arialims_sync_settings ADD COLUMN {name} {sql_type}"))
            if name == "last_success_at":
                conn.execute(
                    text("UPDATE arialims_sync_settings SET last_success_at = last_run_at WHERE last_run_status = 'success'")
                )


_ensure_arialims_sync_table()


def _ensure_assembly_inspection_columns() -> None:
    insp = inspect(engine)
    if "assembly_inspection_reports" not in insp.get_table_names():
        return
    present = {col["name"] for col in insp.get_columns("assembly_inspection_reports")}
    columns = {
        "check_remarks": "JSON",
        "sign_insp_shift": "VARCHAR(1)",
    }
    missing = [name for name in columns if name not in present]
    if not missing:
        return
    with engine.begin() as conn:
        for name in missing:
            conn.execute(text(f"ALTER TABLE assembly_inspection_reports ADD COLUMN {name} {columns[name]}"))


_ensure_assembly_inspection_columns()

with SessionLocal() as _db:
    seed_default_admin(_db)
    alerts_engine.ensure_default_rules(_db)
    persist_industrial_names(_db)
    persist_industrial_reasons(_db)
    try:
        from .coating_names import normalize_stored

        if normalize_stored(_db):
            _db.commit()
    except Exception:  # noqa: BLE001
        _db.rollback()
    try:
        from .routers.field_options import seed_field_options

        seed_field_options(_db)
    except Exception:  # noqa: BLE001
        _db.rollback()
    try:
        from . import arialims_sync as _arialims_sync

        _arialims_sync.get_or_create_settings(_db)  # default URL + bundled sample points
        from .plant_import import apply_bundled_membrane_use

        apply_bundled_membrane_use(_db)
    except Exception:  # noqa: BLE001
        _db.rollback()

from starlette.formparsers import MultiPartParser

# Starlette 0.41 defaults both of these to 1 MB. File parts spool to disk after
# max_file_size, but a reverse proxy / incomplete multipart still needs headroom.
MultiPartParser.max_file_size = 64 * 1024 * 1024
MultiPartParser.max_part_size = 512 * 1024 * 1024

app = FastAPI(title="Arvand Cell Management", version="1.10")

# Register SQLAlchemy audit listeners (imported for side effects).
_ = audit


def _safe_static_file(full_path: str):
    root = static_dir().resolve()
    index = root / "index.html"
    if not index.is_file():
        return None
    relative = (full_path or "").lstrip("/").replace("\\", "/")
    if ".." in Path(relative).parts:
        return None
    candidates = []
    if relative:
        candidates.extend(
            [
                root / relative,
                root / f"{relative}.html",
                root / relative / "index.html",
            ]
        )
    else:
        candidates.append(index)
    for candidate in candidates:
        try:
            resolved = candidate.resolve()
        except OSError:
            continue
        if root == resolved or root in resolved.parents:
            if resolved.is_file():
                return resolved
    if relative and "." not in Path(relative).name:
        return index
    return None


@app.on_event("startup")
def _start_schedulers() -> None:
    from .database import ensure_hot_indexes

    ensure_hot_indexes()
    import logging

    from .database import SessionLocal
    from .m2_arrangement import install_sheets_once
    from .serial_codes import normalize_stored_serials

    db = SessionLocal()
    try:
        tidied = normalize_stored_serials(db)
        db.commit()
        if tidied["records_merged"] or tidied["values_rewritten"]:
            logging.getLogger("uvicorn.error").info(
                "Anode/cathode codes without spaces: merged %s records, rewrote %s values",
                tidied["records_merged"],
                tidied["values_rewritten"],
            )
    except Exception:
        db.rollback()
        logging.getLogger("uvicorn.error").exception("Anode/cathode code cleanup failed")
    finally:
        db.close()

    db = SessionLocal()
    try:
        added = install_sheets_once(db)
        from .bluestar_pieces import ensure_bluestar_pieces

        linked = ensure_bluestar_pieces(db)
        db.commit()
        if added or linked:
            logging.getLogger("uvicorn.error").info("Installed %s L2/M2 cells and linked %s Blue Star pieces", added, linked)
    except Exception:
        db.rollback()
        logging.getLogger("uvicorn.error").exception("M2 sheet install failed")
    finally:
        db.close()
    db = SessionLocal()
    try:
        from .routers.work_orders import ensure_global_work_order_numbers

        renumbered = ensure_global_work_order_numbers(db)
        from .routers.workflow import release_removed_signoffs

        moved = release_removed_signoffs(db)
        from .ready_shop_repair import repair_ready_shop

        repaired = repair_ready_shop(db)
        from .pair_repair import repair_unpaired_inspections

        logging.getLogger("uvicorn.error").info("Checking unpaired inspection flows")
        paired = repair_unpaired_inspections(db)
        logging.getLogger("uvicorn.error").info(
            "Unpaired inspection check finished: deleted %s, created %s, closed %s",
            paired["deleted"],
            paired["created"],
            paired["closed"],
        )
        if (
            renumbered
            or moved
            or repaired["deleted"]
            or repaired["created"]
            or repaired["changed"]
            or repaired.get("closed")
            or paired["deleted"]
            or paired["created"]
            or paired["closed"]
            or paired["reports"]
            or paired["segregation"]
            or paired.get("done")
        ):
            db.commit()
            if paired["deleted"] or paired["created"]:
                logging.getLogger("uvicorn.error").info(
                    "Unpaired inspection repair removed %s flows and opened %s paired flows",
                    paired["deleted"],
                    paired["created"],
                )
            if repaired["deleted"] or repaired["created"] or repaired["changed"]:
                logging.getLogger("uvicorn.error").info(
                    "Ready-in-shop repair removed %s duplicate rows and created %s",
                    repaired["deleted"],
                    repaired["created"],
                )
            if renumbered:
                logging.getLogger("uvicorn.error").info("Renumbered %s work orders onto one sequence", renumbered)
            if moved:
                logging.getLogger("uvicorn.error").info("Moved %s inspection and assemble requests onto the new steps", moved)
    except Exception:
        db.rollback()
        logging.getLogger("uvicorn.error").exception("Work order numbering failed")
    finally:
        db.close()
    from .link_sync import start as start_link_sync

    start_link_sync()
    backup_scheduler.init_scheduler_from_db()
    voltage_sync_scheduler.init_scheduler_from_db()
    arialims_sync_scheduler.init_scheduler_from_db()


@app.on_event("shutdown")
def _stop_schedulers() -> None:
    backup_scheduler.shutdown_scheduler()
    voltage_sync_scheduler.shutdown_scheduler()
    arialims_sync_scheduler.shutdown_scheduler()

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        settings.FRONTEND_ORIGIN,
        "http://localhost:3000",
        "http://127.0.0.1:3000",
        "http://localhost:8080",
        "http://127.0.0.1:8080",
    ],
    allow_origin_regex=r"https?://.*",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
class _DemoScopeMiddleware:
    """Mark the request before routing so every session, including audit, uses the demo file."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return
        from .demo_scope import demo_scope

        token = demo_scope.set(True) if _bearer_is_demo(scope) else None
        try:
            await self.app(scope, receive, send)
        finally:
            if token is not None:
                demo_scope.reset(token)


def _bearer_is_demo(scope) -> bool:
    import jwt

    raw = ""
    for key, value in scope.get("headers") or []:
        if key == b"authorization":
            raw = value.decode("latin1")
            break
    if not raw.lower().startswith("bearer "):
        return False
    try:
        payload = jwt.decode(raw[7:].strip(), settings.JWT_SECRET_KEY, algorithms=[settings.JWT_ALGORITHM])
    except jwt.PyJWTError:
        return False
    return bool(payload.get("demo"))


app.add_middleware(AuditMiddleware)
app.add_middleware(_DemoScopeMiddleware)


@app.exception_handler(Exception)
async def _unhandled_error(request: Request, exc: Exception):
    """Return unexpected errors as JSON *with* CORS headers.

    Without this the browser hides a 500 behind a generic "Network Error"
    (error responses produced outside CORSMiddleware carry no CORS headers).
    """
    import logging

    logging.getLogger("uvicorn.error").exception("Unhandled error on %s", request.url.path, exc_info=exc)
    detail = f"Server error: {type(exc).__name__}: {str(exc)[:300]}"
    if "disk i/o" in str(exc).lower():
        try:
            from .database import recover_sqlite_io

            if recover_sqlite_io():
                detail = "پایگاه داده لحظه‌ای از دسترس خارج شد و دوباره باز شد. صفحه را یک بار تازه کنید."
        except Exception:  # noqa: BLE001
            logging.getLogger("uvicorn.error").exception("SQLite I/O recovery failed")
    headers = {}
    origin = request.headers.get("origin")
    if origin:
        headers = {"Access-Control-Allow-Origin": origin, "Access-Control-Allow-Credentials": "true", "Vary": "Origin"}
    return JSONResponse(
        {"detail": detail},
        status_code=500,
        headers=headers,
    )


def _perm(form_key: str) -> list[Depends]:
    return [Depends(require_form_access(form_key))]


def _api(router, **kwargs):
    """Mount a router under /api so page URLs like /cathodes never collide with REST."""
    extra_prefix = kwargs.pop("prefix", "")
    app.include_router(router, prefix="/api" + extra_prefix, **kwargs)


# --- Auth & Users (auth is public; users/roles/logs are admin-only in their routers) ---
_api(auth_router_module.router)
_api(imports_router_module.router)
_api(uploads_router_module.router)
_api(users_router_module.router)
_api(roles_router_module.router)
_api(logs_router_module.router)
# Who did what, per day / week / month (granted per role via the "activity" form key).
_api(activity_router_module.router, dependencies=_perm("activity"))
_api(activity_reports_router_module.router, dependencies=_perm("activity"))

# --- Plant configuration / settings ---
_api(config_router.electrolyzers_router, dependencies=_perm("settings"))
_api(config_router.sub_plants_router, dependencies=_perm("settings"))
_api(config_router.full_plants_router, dependencies=_perm("settings"))
_api(config_router.rectifiers_router, dependencies=_perm("settings"))
_api(config_router.transformers_router, dependencies=_perm("settings"))
_api(config_router.arrangements_router, dependencies=_perm("settings"))
_api(arrangement_board_router_module.router)
_api(config_router.reserve_positions_router, dependencies=_perm("settings"))
_api(config_router.correction_factors_router, dependencies=_perm("settings"))
_api(config_router.electrode_areas_router, dependencies=_perm("settings"))
_api(config_router.voltage_distribution_classes_router, dependencies=_perm("settings"))
_api(config_router.settings_router, dependencies=_perm("settings"))
_api(launch_import_router_module.router, dependencies=_perm("settings"))
_api(system_router_module.router)

# --- Element administration ---
_api(elements.router, dependencies=_perm("elements"))
_api(elements.group_definitions_router, dependencies=_perm("settings"))
_api(
    group_overview_router_module.router,
    dependencies=[Depends(require_any_form_access("elements", "settings"))],
)
_api(elements.inspection_reasons_router, dependencies=_perm("settings"))
_api(elements.inspection_findings_router, dependencies=_perm("settings"))
_api(elements.cell_components_router, dependencies=_perm("elements"))
_api(bluestar_router_module.router, dependencies=_perm("elements"))
_api(
    relations_router_module.router,
    dependencies=[
        Depends(
            require_any_form_access(
                "elements",
                "anodes",
                "cathodes",
                "membranes",
                "inspections",
                "shutdowns",
                "voltage",
                "settings",
            )
        )
    ],
)

# --- Anodes / cathodes / membranes ---
_api(components.anodes_router, dependencies=_perm("anodes"))
_api(components.anode_maintenance_router, dependencies=_perm("anodes"))
_api(components.anode_recoating_router, dependencies=_perm("anodes"))
_api(components.anode_coating_checks_router, dependencies=_perm("anodes"))
_api(components.cathodes_router, dependencies=_perm("cathodes"))
_api(components.cathode_maintenance_router, dependencies=_perm("cathodes"))
_api(components.cathode_recoating_router, dependencies=_perm("cathodes"))
_api(components.cathode_coating_checks_router, dependencies=_perm("cathodes"))
_api(components.membranes_router, dependencies=_perm("membranes"))
_api(components.membrane_maintenance_router, dependencies=_perm("membranes"))
_api(
    maintenance_reports_router_module.router,
    dependencies=[Depends(require_any_form_access("anodes", "cathodes", "membranes"))],
)

# --- Calculation numbers (any signed-in user can read them; editing needs Settings) ---
_api(formulas_router_module.router)

# --- Dropdown values for data-entry fields (anode/cathode/membrane details, Assembly Data) ---
_api(
    field_options_router_module.router,
    dependencies=[Depends(require_any_form_access("elements", "anodes", "cathodes", "membranes", "settings"))],
)

# --- TAFKIK electrode segregation (Element Administration workshop form) ---
_api(
    segregation.router,
    dependencies=[Depends(require_any_form_access("anodes", "cathodes", "elements"))],
)

# --- Inspections (shared by Insp. / Maint. / Proc. roles via related forms) ---
_api(inspections.router, dependencies=[Depends(require_any_form_access(*INSPECTION_COLLAB_KEYS))])
_api(inspections.grids_router, dependencies=[Depends(require_any_form_access(*INSPECTION_COLLAB_KEYS))])
_api(
    assembly_inspections.router,
    dependencies=[Depends(require_any_form_access("elements", "inspections", "anodes", "cathodes", "membranes"))],
)

# --- Shutdowns ---
_api(shutdowns.router, dependencies=_perm("shutdowns"))
_api(shutdowns.categories_router, dependencies=_perm("shutdowns"))
_api(shutdowns.types_router, dependencies=_perm("shutdowns"))
_api(shutdowns.causes_router, dependencies=_perm("shutdowns"))
_api(shutdowns.summary_router, dependencies=_perm("shutdowns"))

# --- Voltage / standardized voltage / current efficiency ---
_api(voltage.normalizations_router, dependencies=_perm("voltage"))
_api(voltage.readings_router, dependencies=_perm("voltage"))
_api(voltage.un_element_inputs_router, dependencies=_perm("voltage"))
_api(voltage.un_group_inputs_router, dependencies=_perm("voltage"))
_api(voltage.calc_router, dependencies=_perm("voltage"))
_api(voltage.current_efficiency_router, dependencies=_perm("voltage"))
_api(voltage.ce_calc_router, dependencies=_perm("voltage"))
_api(un_ce_router_module.router, dependencies=_perm("voltage"))
_api(cathodic_ce_router_module.router, dependencies=_perm("voltage"))

# --- Lagerbestand (Access: frmLagerbestandAnoden/Kathoden/Membranen) ---
_api(storage_router_module.router)
_api(warehouse_lifecycle_router_module.router)
# Recoating / new-purchase workflows: access is checked per step against the wf_* group keys.
_api(workflow_router_module.router)
_api(membrane_stock_router_module.router)
_api(work_orders_router_module.router)

# --- Analyses ---
_api(analyses.router, dependencies=_perm("analyses"))

# --- Remarks / search / statistics (statistics has per-route dashboard/statistics deps) ---
_api(remarks.router, dependencies=_perm("remarks"))
_api(remarks.performance_tests_router, dependencies=_perm("voltage"))
_api(global_search.router, dependencies=_perm("search"))  # before search.router: /search/global
_api(search.router, dependencies=_perm("search"))
_api(statistics.router)

# --- Reports & data analysis (replaces the old AI insights module) ---
_api(reports.router, dependencies=_perm("reports"))

# --- Import / export ---
_api(data_transfer.router)
_api(table_files_router_module.router)

# --- All 126 Access database tables (read-only archive) ---
_api(db_tables.router)

# --- Automatic / manual backup ---
_api(backup_router_module.router, dependencies=_perm("settings"))
_api(voltage_sync_router_module.router, dependencies=_perm("settings"))
_api(arialims_sync_router_module.router, dependencies=_perm("settings"))
# Monitoring uses voltage access (or admin); form_key "monitoring" is for finer grants in Users.
_api(monitoring_router_module.router, dependencies=_perm("voltage"))
# Element management dashboard: anyone who may see elements, anodes, cathodes, membranes or the warehouse.
_api(
    element_dashboard_router_module.router,
    dependencies=[Depends(require_any_form_access("elements", "anodes", "cathodes", "membranes", "storage"))],
)

# --- Tickets: every signed-in user (any role) can message users / roles, attach files, send forms ---
_api(tickets_router_module.router)

# --- Admin database files / local vs online switch ---
_api(database_router_module.router)
_api(demo_router_module.router)

# --- Admin Active Directory ---
_api(directory_router_module.router)


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/", include_in_schema=False)
def root():
    index = _safe_static_file("")
    if index is not None:
        return FileResponse(index)
    return {"name": app.title, "version": app.version, "docs": "/docs"}


# SPA fallback — GET/HEAD only. Never register a catch-all that matches /api/*
# for other methods (that would turn missing API routes into HTTP 405).
@app.api_route("/{full_path:path}", methods=["GET", "HEAD"], include_in_schema=False)
def spa_or_static(full_path: str, request: Request):
    first = (full_path or "").split("/", 1)[0]
    if first in {"api", "docs", "redoc", "openapi.json", "health"}:
        raise HTTPException(status_code=404, detail="Not found")
    target = _safe_static_file(full_path)
    if target is not None:
        return FileResponse(target)
    if request.method == "HEAD":
        raise HTTPException(status_code=404, detail="Not found")
    return JSONResponse({"detail": "Not found"}, status_code=404)
