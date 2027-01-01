"""
SQLAlchemy models for the PVC Arvand Electrolyzer Management System.

These map to a cleaned-up, normalized version of the original Uhde
"Administrator" Access database (322 raw tables, most of which were either
empty legacy artifacts, Access-internal UI state, or duplicated staging
tables). Every field that carries real plant data has a home here; the
original Access table/column name is noted in a comment for traceability.
"""
from datetime import datetime, date

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    BigInteger,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from .database import Base, SafeDate


# ==========================================================================
# Users / authentication / per-form access control
# ==========================================================================

class AppRole(Base):
    """Named plant role with a menu/section visibility matrix (e.g. Inspector)."""
    __tablename__ = "app_roles"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(80), unique=True, index=True)
    description: Mapped[str | None] = mapped_column(String(255), nullable=True)
    is_system: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class RolePermission(Base):
    """Per-role, per-form access. Missing / 'none' = section completely hidden."""
    __tablename__ = "role_permissions"
    __table_args__ = (UniqueConstraint("role_id", "form_key", name="uq_role_permission_role_form"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    role_id: Mapped[int] = mapped_column(Integer, ForeignKey("app_roles.id"), index=True)
    form_key: Mapped[str] = mapped_column(String(50), index=True)
    level: Mapped[str] = mapped_column(String(10), default="none")  # none | view | edit


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    username: Mapped[str] = mapped_column(String(50), unique=True, index=True)
    full_name: Mapped[str | None] = mapped_column(String(150))
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(20), default="user")  # admin | user | visitor (system privilege)
    role_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("app_roles.id"), nullable=True, index=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    auth_source: Mapped[str] = mapped_column(String(20), default="local")  # local | ad
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class FormPermission(Base):
    """Per-user, per-form access level. Used when the user has no app role_id. Missing == 'none' (hidden)."""
    __tablename__ = "form_permissions"
    __table_args__ = (UniqueConstraint("user_id", "form_key", name="uq_form_permission_user_form"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.id"), index=True)
    form_key: Mapped[str] = mapped_column(String(50), index=True)
    level: Mapped[str] = mapped_column(String(10), default="none")  # none | view | edit


class AuditLog(Base):
    """Immutable application-wide audit trail. Admin-only read access via API."""
    __tablename__ = "audit_logs"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, index=True)
    user_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    username: Mapped[str | None] = mapped_column(String(80), nullable=True, index=True)
    user_role: Mapped[str | None] = mapped_column(String(20), nullable=True)
    action: Mapped[str] = mapped_column(String(40), index=True)  # create|update|delete|login|logout|api|...
    resource: Mapped[str | None] = mapped_column(String(80), nullable=True, index=True)  # table or area
    resource_id: Mapped[str | None] = mapped_column(String(120), nullable=True, index=True)
    method: Mapped[str | None] = mapped_column(String(10), nullable=True)
    path: Mapped[str | None] = mapped_column(String(400), nullable=True)
    status_code: Mapped[int | None] = mapped_column(Integer, nullable=True)
    ip_address: Mapped[str | None] = mapped_column(String(64), nullable=True)
    user_agent: Mapped[str | None] = mapped_column(String(255), nullable=True)
    summary: Mapped[str | None] = mapped_column(String(500), nullable=True)
    before_data: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    after_data: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    changes: Mapped[dict | None] = mapped_column(JSON, nullable=True)  # {field: {old, new}}
    request_body: Mapped[dict | list | str | None] = mapped_column(JSON, nullable=True)
    success: Mapped[bool] = mapped_column(Boolean, default=True)


class BackupSettings(Base):
    """Single-row table holding the automatic-backup schedule configuration."""
    __tablename__ = "backup_settings"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    time: Mapped[str] = mapped_column(String(5), default="02:00")  # 24h "HH:MM"
    days_of_week: Mapped[str] = mapped_column(String(50), default="mon,tue,wed,thu,fri,sat,sun")
    retention_count: Mapped[int] = mapped_column(Integer, default=14)
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    last_run_status: Mapped[str | None] = mapped_column(String(20), nullable=True)  # success | error
    last_run_message: Mapped[str | None] = mapped_column(String(255), nullable=True)


class VoltageSyncSettings(Base):
    """ARIAORMS LogSheets → standardized voltage (daily HTTP pull + optional watch folder)."""
    __tablename__ = "voltage_sync_settings"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    watch_dir: Mapped[str | None] = mapped_column(String(500), nullable=True)
    poll_seconds: Mapped[int] = mapped_column(Integer, default=30)
    source_url: Mapped[str | None] = mapped_column(
        String(500),
        default="http://192.168.20.12:8080/LogSheetsReports.aspx",
        nullable=True,
    )
    username: Mapped[str | None] = mapped_column(String(120), nullable=True)
    password: Mapped[str | None] = mapped_column(String(255), nullable=True)
    # Local wall-clock time for daily full pull of all electrolyzers (HH:MM).
    daily_time: Mapped[str] = mapped_column(String(5), default="00:00")
    # Inclusive days for Pull now. Automatic pulls always take yesterday and today.
    lookback_days: Mapped[int] = mapped_column(Integer, default=7)
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    last_run_status: Mapped[str | None] = mapped_column(String(20), nullable=True)
    last_run_message: Mapped[str | None] = mapped_column(String(500), nullable=True)
    # JSON map: relative path -> {mtime, size} of last successfully applied file
    processed_state: Mapped[str | None] = mapped_column(Text, nullable=True)
    # AriaORMS cell-room shift report (in-service electrolyzers, kA per electrolyzer, supervisor).
    shift_report_enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    shift_report_url: Mapped[str | None] = mapped_column(
        String(500), default="http://192.168.20.12:8080/ViewShiftReport.aspx", nullable=True
    )
    # Comma-separated local wall-clock times (HH:MM) for the scheduled shift-report pull.
    shift_report_times: Mapped[str | None] = mapped_column(String(60), default="07:00,19:00", nullable=True)
    shift_last_run_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    shift_last_status: Mapped[str | None] = mapped_column(String(20), nullable=True)
    shift_last_message: Mapped[str | None] = mapped_column(String(500), nullable=True)


class AriaLimsSyncSettings(Base):
    """AriaLims REST API → Analysis samples (scaffold until endpoint contract arrives)."""
    __tablename__ = "arialims_sync_settings"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    # Base URL of AriaLims API, e.g. http://192.168.x.x:port/api
    base_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    username: Mapped[str | None] = mapped_column(String(120), nullable=True)
    password: Mapped[str | None] = mapped_column(String(255), nullable=True)
    # Optional bearer / API key when AriaLims uses token auth instead of basic login.
    api_token: Mapped[str | None] = mapped_column(String(500), nullable=True)
    daily_time: Mapped[str] = mapped_column(String(5), default="01:00")
    lookback_days: Mapped[int] = mapped_column(Integer, default=7)
    # StartTime: lookback (lookback_days before EndTime) | last_success (day of the last successful pull) | fixed
    start_mode: Mapped[str | None] = mapped_column(String(20), default="lookback", nullable=True)
    start_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    # EndTime: auto (scheduled = yesterday, Sync Now = today) | yesterday (midnight) | today | fixed
    end_mode: Mapped[str | None] = mapped_column(String(20), default="auto", nullable=True)
    end_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    # Comma-separated analysis types to pull; empty = all supported types.
    analysis_types: Mapped[str | None] = mapped_column(String(255), nullable=True)
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    last_success_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    last_run_status: Mapped[str | None] = mapped_column(String(20), nullable=True)
    last_run_message: Mapped[str | None] = mapped_column(String(500), nullable=True)
    # JSON bookmark for incremental sync (cursor / last sample id / last timestamp).
    sync_cursor: Mapped[str | None] = mapped_column(Text, nullable=True)


class FieldOption(Base):
    """A value offered in the dropdown (combo) of a data-entry field, e.g. anodes.manufacturer.

    Values already used by records are offered automatically; this table holds the values the
    plant added on purpose (the "Field lists" settings tab) so they can be picked before any record uses them.
    """
    __tablename__ = "field_options"
    __table_args__ = (UniqueConstraint("table_name", "field_name", "value", name="uq_field_option"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    table_name: Mapped[str] = mapped_column(String(50), index=True)
    field_name: Mapped[str] = mapped_column(String(60), index=True)
    value: Mapped[str] = mapped_column(String(200))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class AriaLimsSamplingPoint(Base):
    """One AriaLIMS sampling point (SCID) and where its results land in the Analysis module.

    The API returns one row per measured parameter for a sampling point; the plant decides
    which analysis type / scope (and electrolyzer, group, train) a point belongs to.
    """
    __tablename__ = "arialims_sampling_points"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    scid: Mapped[int] = mapped_column(Integer, unique=True, index=True)
    name: Mapped[str | None] = mapped_column(String(200), nullable=True)  # AriaLIMS "scno"
    analysis_type: Mapped[str] = mapped_column(String(30))
    scope: Mapped[str] = mapped_column(String(20), default="total_plant")
    electrolyzer: Mapped[str | None] = mapped_column(String(50), nullable=True)
    position: Mapped[str | None] = mapped_column(String(50), nullable=True)
    group_nr: Mapped[str | None] = mapped_column(String(50), nullable=True)
    sub_plant: Mapped[str | None] = mapped_column(String(50), nullable=True)
    # {"Content active substance": "NaOH"} — AriaLIMS analysis name → Analysis parameter key.
    parameter_map: Mapped[dict] = mapped_column(JSON, default=dict)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)


class AlertRule(Base):
    """Configurable warning/danger thresholds for plant monitoring."""
    __tablename__ = "alert_rules"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(120))
    metric: Mapped[str] = mapped_column(String(40), index=True)
    # cell_voltage | standardized_voltage | total_voltage
    # missing_anode | missing_cathode | anode_decommissioned | cathode_decommissioned
    operator: Mapped[str] = mapped_column(String(10), default="gt")  # gt | gte | lt | lte
    warning_threshold: Mapped[float | None] = mapped_column(Float, nullable=True)
    danger_threshold: Mapped[float | None] = mapped_column(Float, nullable=True)
    electrolyzer: Mapped[str | None] = mapped_column(String(50), nullable=True)  # null = all
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    notify: Mapped[bool] = mapped_column(Boolean, default=True)
    description: Mapped[str | None] = mapped_column(String(255), nullable=True)


class AlertEvent(Base):
    """Raised alerts shown in the monitoring inbox / notifications."""
    __tablename__ = "alert_events"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    rule_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("alert_rules.id"), nullable=True, index=True)
    fingerprint: Mapped[str] = mapped_column(String(200), index=True)
    severity: Mapped[str] = mapped_column(String(20), index=True)  # warning | danger | info
    category: Mapped[str] = mapped_column(String(40), index=True)  # voltage | anode | cathode | element
    metric: Mapped[str] = mapped_column(String(40))
    title: Mapped[str] = mapped_column(String(200))
    message: Mapped[str | None] = mapped_column(String(500), nullable=True)
    electrolyzer: Mapped[str | None] = mapped_column(String(50), index=True, nullable=True)
    position: Mapped[str | None] = mapped_column(String(50), nullable=True)
    element_nr: Mapped[str | None] = mapped_column(String(50), nullable=True)
    component_ref: Mapped[str | None] = mapped_column(String(50), nullable=True)  # anode/cathode nr
    value: Mapped[float | None] = mapped_column(Float, nullable=True)
    threshold: Mapped[float | None] = mapped_column(Float, nullable=True)
    reading_date: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    reading_time: Mapped[str | None] = mapped_column(String(20), nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="open", index=True)  # open | acknowledged | resolved
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    acknowledged_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


# ==========================================================================
# Plant configuration / lookups  (tblElektrolyseurbezeichnung, etc.)
# ==========================================================================

class Electrolyzer(Base):
    __tablename__ = "electrolyzers"  # was: tblElektrolyseurbezeichnung
    nr: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    name: Mapped[str | None] = mapped_column(String(100))


class SubPlant(Base):
    __tablename__ = "sub_plants"  # was: tblTeilanlagenbezeichnung
    nr: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    name: Mapped[str | None] = mapped_column(String(100))


class FullPlant(Base):
    __tablename__ = "full_plants"  # was: tblGesamtanlagenbezeichnung
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    language_id: Mapped[int | None] = mapped_column(Integer)
    name: Mapped[str | None] = mapped_column(String(150))


class Rectifier(Base):
    __tablename__ = "rectifiers"  # was: tblGleichrichterbezeichnung
    nr: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    name: Mapped[str | None] = mapped_column(String(100))


class Transformer(Base):
    __tablename__ = "transformers"  # was: tblTransformatorbezeichnung
    nr: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    name: Mapped[str | None] = mapped_column(String(100))


class ElectrolyzerArrangement(Base):
    __tablename__ = "electrolyzer_arrangements"  # was: tblElektrolyseuranordnung
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str | None] = mapped_column(String(100))  # Bezeichnung
    sub_plant: Mapped[str | None] = mapped_column(String(100))  # Teilanlage
    transformer: Mapped[str | None] = mapped_column(String(100))
    rectifier: Mapped[str | None] = mapped_column(String(100))
    block: Mapped[str | None] = mapped_column(String(50))
    start_position: Mapped[str | None] = mapped_column(String(50))  # Anfangsposition
    end_position: Mapped[str | None] = mapped_column(String(50))  # Endposition


class ReservePosition(Base):
    __tablename__ = "reserve_positions"  # was: tblReserveplaetze
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    position: Mapped[str | None] = mapped_column(String(50))


# ==========================================================================
# Settings  (tblBasisdaten + derived plant-wide configuration)
# ==========================================================================

class PlantSettings(Base):
    """Single-row table holding the global plant configuration."""
    __tablename__ = "plant_settings"  # was: tblBasisdaten (+ subset of tblGewDaten)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    customer: Mapped[str | None] = mapped_column(String(150))  # Kunde
    uan: Mapped[str | None] = mapped_column(String(50))
    version: Mapped[str | None] = mapped_column(String(20))
    plant_type_raw: Mapped[int | None] = mapped_column(Integer)  # Anlagentyp (raw Access code)
    plant_type: Mapped[str] = mapped_column(String(10), default="NaOH")  # "NaOH" | "KOH"
    acidified: Mapped[bool] = mapped_column(Boolean, default=False)
    language: Mapped[str] = mapped_column(String(10), default="EN")
    reference_current_density: Mapped[float] = mapped_column(Float, default=6.0)  # kA/m^2
    zero_voltage: Mapped[float] = mapped_column(Float, default=2.40)  # U0
    date: Mapped[datetime | None] = mapped_column(DateTime)
    # Auto-logout after this many minutes without user input. 0 = disabled.
    session_idle_minutes: Mapped[int] = mapped_column(Integer, default=30)
    # Approved price of one kilowatt-hour, in toman.
    # Cost = ((MW × 1.02 + 4.16) × hours) × 1000 × this price.
    electricity_price_per_kw: Mapped[float | None] = mapped_column(Float)
    # Company plan for the unit capacity, as a percent of the 356.4 kA design capacity (e.g. 90).
    capacity_target_pct: Mapped[float | None] = mapped_column(Float)
    # The cell-health score is hidden until this is turned on. It can read 100% on a bad cell.
    show_cell_health: Mapped[bool] = mapped_column(Boolean, default=False)


class FormulaOverride(Base):
    """Edited numbers for one calculation. Missing keys keep the built-in default."""

    __tablename__ = "formula_overrides"

    key: Mapped[str] = mapped_column(String(40), primary_key=True)
    params_json: Mapped[str] = mapped_column(Text, default="{}")


class UnCeSettings(Base):
    """Single-row Un / CE calculation settings (the Un/CE-relevant part of Access tblGewDaten).

    Access keeps these in tblGewDaten (IDiRef, Flaeche, Umin, AnodischerKorrekturfaktor,
    IDClOAnalyse, IDAnsaeurung, IDTemperaturkorrekturElement) and the VBA module reads them
    through KorrekturfaktorenAktualisieren(). Acidification stays on PlantSettings.acidified.
    """

    __tablename__ = "un_ce_settings"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    iref: Mapped[float] = mapped_column(Float, default=6.0)  # iRef [kA/m²] - row of tblUnKorrekturfaktoren
    area_m2: Mapped[float] = mapped_column(Float, default=2.72)  # Flaeche (element area)
    umin: Mapped[float] = mapped_column(Float, default=0.2)  # Umin: readings below are ignored
    anodic_correction: Mapped[float] = mapped_column(Float, default=0.0)  # AnodischerKorrekturfaktor (AKF)
    clo_analysis: Mapped[int] = mapped_column(Integer, default=2)  # IDClOAnalyse: 1 = NaOCl, 2 = HOCl
    temp_correction_element: Mapped[int] = mapped_column(Integer, default=2)  # 1 = on, 2 = off


class CorrectionFactor(Base):
    __tablename__ = "correction_factors"  # was: tblUnKorrekturfaktoren
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    reference_current_density: Mapped[float | None] = mapped_column(Float)  # iRef
    temp_correction: Mapped[float | None] = mapped_column(Float)  # tKorrektur (V per degree)
    conc_correction: Mapped[float | None] = mapped_column(Float)  # cKorrektur (V per % w/w)


class ElectrodeArea(Base):
    __tablename__ = "electrode_areas"  # was: tblElementflaeche
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    area_m2: Mapped[float | None] = mapped_column(Float)  # Flaeche


class VoltageDistributionClass(Base):
    __tablename__ = "voltage_distribution_classes"  # was: tblKlassenVerteilungUnElemente
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    lower_bound: Mapped[float | None] = mapped_column(Float)  # Untergrenze
    upper_bound: Mapped[float | None] = mapped_column(Float)  # Obergrenze
    label: Mapped[str | None] = mapped_column(String(50))  # Klasse


class Remark(Base):
    __tablename__ = "remarks"  # was: tblBemerkungen
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    date: Mapped[datetime | None] = mapped_column(DateTime)
    author: Mapped[str | None] = mapped_column(String(100))
    category: Mapped[str | None] = mapped_column(String(100))
    text: Mapped[str | None] = mapped_column(Text)


class PerformanceTest(Base):
    """Access form frmTabelleLeistungstests / tblLeistungstests."""
    __tablename__ = "performance_tests"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    date: Mapped[datetime | None] = mapped_column(DateTime)
    plant_part: Mapped[str | None] = mapped_column(String(100))  # Anlagenteil
    ce_pct: Mapped[float | None] = mapped_column(Float)
    spc_kwh: Mapped[float | None] = mapped_column(Float)


# ==========================================================================
# Element Administration - the core module (Montage -> "Assembly Data")
# ==========================================================================

class GroupDefinition(Base):
    __tablename__ = "group_definitions"  # was: tblGruppenmerkmale
    group_nr: Mapped[str] = mapped_column(String(50), primary_key=True)  # Gruppe
    anode_coating: Mapped[str | None] = mapped_column(String(100))
    cathode_coating: Mapped[str | None] = mapped_column(String(100))
    membrane_type: Mapped[str | None] = mapped_column(String(100))
    gap_mm: Mapped[str | None] = mapped_column(String(50))  # Elektrodenabstand
    remarks: Mapped[str | None] = mapped_column(Text)


class InspectionReason(Base):
    __tablename__ = "inspection_reasons"  # was: tblInspektionsgruende
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    language_id: Mapped[int | None] = mapped_column(Integer)
    code: Mapped[str | None] = mapped_column(String(20))
    reason: Mapped[str | None] = mapped_column(String(200))  # Inspektionsgrund
    selected: Mapped[bool] = mapped_column(Boolean, default=False)  # Gewaehlt
    count: Mapped[int | None] = mapped_column(Integer)  # Anzahl


class InspectionFinding(Base):
    """Reusable finding codes used inside inspection reports."""
    __tablename__ = "inspection_findings"  # was: tblInspektionsberichtBefunde
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    language_id: Mapped[int | None] = mapped_column(Integer)
    code: Mapped[str | None] = mapped_column(String(20))
    text: Mapped[str | None] = mapped_column(String(200))
    selected: Mapped[bool] = mapped_column(Boolean, default=False)
    count: Mapped[int | None] = mapped_column(Integer)


class Element(Base):
    """The core 'Assembly Data' record - one row per element installation."""
    __tablename__ = "elements"  # was: Montage
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    element_nr: Mapped[str | None] = mapped_column(String(50), index=True)  # Element Nr
    electrolyzer: Mapped[str | None] = mapped_column(String(50), index=True)  # Elektrolyseur
    position: Mapped[str | None] = mapped_column(String(50))
    group_nr: Mapped[str | None] = mapped_column(String(50))  # Gruppe
    generation: Mapped[str | None] = mapped_column(String(50))
    anode_nr: Mapped[str | None] = mapped_column(String(50), index=True)  # Anoden Nr
    cathode_nr: Mapped[str | None] = mapped_column(String(50), index=True)  # Kathoden Nr
    membrane_nr: Mapped[str | None] = mapped_column(String(50), index=True)  # Membran Nr
    membrane_type: Mapped[str | None] = mapped_column(String(100))  # Membrantyp
    gap_mm: Mapped[str | None] = mapped_column(String(50))  # Elektroden Abstand
    assembly_date: Mapped[date | None] = mapped_column(Date)  # Montage Datum
    commissioning_date: Mapped[date | None] = mapped_column(Date)  # Einschalt Datum
    decommissioning_date: Mapped[date | None] = mapped_column(Date)  # Ausschalt Datum
    disassembly_date: Mapped[date | None] = mapped_column(Date)  # Demontage Datum
    dol_days: Mapped[int | None] = mapped_column(Integer)  # DOL, also recomputed on read
    decommission_reason: Mapped[str | None] = mapped_column(String(200))  # Abschaltgrund
    ispb: Mapped[str | None] = mapped_column(String(50))
    anode_coating: Mapped[str | None] = mapped_column(String(100))
    anode_electrode: Mapped[str | None] = mapped_column(String(100))
    anode_shell: Mapped[str | None] = mapped_column(String(100))
    cathode_coating: Mapped[str | None] = mapped_column(String(100))
    cathode_electrode: Mapped[str | None] = mapped_column(String(100))
    cathode_shell: Mapped[str | None] = mapped_column(String(100))
    membrane_info: Mapped[str | None] = mapped_column(String(200))  # Info Membrane
    membrane_remark: Mapped[str | None] = mapped_column(Text)
    anode_remark: Mapped[str | None] = mapped_column(Text)  # توضیحات آند
    cathode_remark: Mapped[str | None] = mapped_column(Text)  # توضیحات کاتد
    remarks: Mapped[str | None] = mapped_column(Text)


class BluestarPiece(Base):
    """One Blue Star piece on L2 or M2. Assembly Data stays linked by element_id.

    The piece number is the cell's element number. Dates, DOL and status follow
    the same rules as an assembly row. Piece info is only stored here.
    """

    __tablename__ = "bluestar_pieces"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    piece_nr: Mapped[str] = mapped_column(String(50), index=True)
    electrolyzer: Mapped[str] = mapped_column(String(50), index=True)
    position: Mapped[str | None] = mapped_column(String(20))
    assembly_date: Mapped[date | None] = mapped_column(Date)
    commissioning_date: Mapped[date | None] = mapped_column(Date)
    decommissioning_date: Mapped[date | None] = mapped_column(Date)
    disassembly_date: Mapped[date | None] = mapped_column(Date)
    decommission_reason: Mapped[str | None] = mapped_column(String(200))
    piece_info: Mapped[str | None] = mapped_column(Text)
    remarks: Mapped[str | None] = mapped_column(Text)
    element_id: Mapped[int | None] = mapped_column(Integer, index=True)


class InspectionReport(Base):
    __tablename__ = "inspection_reports"  # was: tblInspektionsbericht
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    element_nr: Mapped[str | None] = mapped_column(String(50), index=True)
    inspection_reason: Mapped[str | None] = mapped_column(String(200))
    blister_anode_area: Mapped[str | None] = mapped_column(String(100))
    blister_periphery_top: Mapped[str | None] = mapped_column(String(100))
    blister_periphery_bottom: Mapped[str | None] = mapped_column(String(100))
    blister_periphery_side: Mapped[str | None] = mapped_column(String(100))
    blister_corners: Mapped[str | None] = mapped_column(String(100))
    folds: Mapped[str | None] = mapped_column(String(100))  # Falten
    pressure_marks: Mapped[str | None] = mapped_column(String(100))  # Druckstellen
    visible_holes: Mapped[str | None] = mapped_column(String(100))  # SichtbareLoecher
    cracks: Mapped[str | None] = mapped_column(String(100))  # Risse
    blister_remarks: Mapped[str | None] = mapped_column(Text)
    sample_cathode: Mapped[bool] = mapped_column(Boolean, default=False)
    sample_anode: Mapped[bool] = mapped_column(Boolean, default=False)
    sample_membrane: Mapped[bool] = mapped_column(Boolean, default=False)
    anode_tube_ok: Mapped[bool] = mapped_column(Boolean, default=False)
    anode_tube_remark: Mapped[str | None] = mapped_column(Text)
    cathode_tube_ok: Mapped[bool] = mapped_column(Boolean, default=False)
    cathode_tube_remark: Mapped[str | None] = mapped_column(Text)
    anode_spacer_ok: Mapped[bool] = mapped_column(Boolean, default=False)  # Distanzstreifen Anode
    anode_spacer_remark: Mapped[str | None] = mapped_column(Text)
    cathode_spacer_ok: Mapped[bool] = mapped_column(Boolean, default=False)
    cathode_spacer_remark: Mapped[str | None] = mapped_column(Text)
    frame_gasket_ok: Mapped[bool] = mapped_column(Boolean, default=False)  # Rahmendichtung
    frame_gasket_remark: Mapped[str | None] = mapped_column(Text)
    inspector_name: Mapped[str | None] = mapped_column(String(100))
    inspection_date: Mapped[datetime | None] = mapped_column(DateTime)
    general_remarks: Mapped[str | None] = mapped_column(Text)
    # CZ-03-00-189-A header and footer lines. Added on existing SQLite files at startup.
    client: Mapped[str | None] = mapped_column(String(150))
    anode_nr: Mapped[str | None] = mapped_column(String(50))
    cathode_nr: Mapped[str | None] = mapped_column(String(50))
    membrane_nr: Mapped[str | None] = mapped_column(String(50))
    membrane_type: Mapped[str | None] = mapped_column(String(100))
    electrolyzer: Mapped[str | None] = mapped_column(String(50))
    position: Mapped[str | None] = mapped_column(String(50))
    operation_days: Mapped[str | None] = mapped_column(String(20))
    electrode_nr_anode: Mapped[str | None] = mapped_column(String(50))
    electrode_nr_cathode: Mapped[str | None] = mapped_column(String(50))
    deformation_pan: Mapped[str | None] = mapped_column(String(200))
    deformation_electrode: Mapped[str | None] = mapped_column(String(200))
    coloured_area: Mapped[str | None] = mapped_column(String(200))
    coloured_electrode: Mapped[str | None] = mapped_column(String(200))
    coloured_pan: Mapped[str | None] = mapped_column(String(200))
    deposits: Mapped[str | None] = mapped_column(Text)
    leakage_pan: Mapped[str | None] = mapped_column(String(200))
    leakage_web: Mapped[str | None] = mapped_column(String(200))
    leakage_corner: Mapped[str | None] = mapped_column(String(200))
    leakage_outlet: Mapped[str | None] = mapped_column(String(200))
    leakage_inlet: Mapped[str | None] = mapped_column(String(200))
    leakage_pan_cathode: Mapped[str | None] = mapped_column(String(200))
    leakage_web_cathode: Mapped[str | None] = mapped_column(String(200))
    leakage_corner_cathode: Mapped[str | None] = mapped_column(String(200))
    leakage_outlet_cathode: Mapped[str | None] = mapped_column(String(200))
    leakage_inlet_cathode: Mapped[str | None] = mapped_column(String(200))
    leakage_flange: Mapped[str | None] = mapped_column(String(200))
    leakage_flange_cathode: Mapped[str | None] = mapped_column(String(200))
    signature: Mapped[str | None] = mapped_column(String(150))
    sample_cathode_note: Mapped[str | None] = mapped_column(String(200))
    sample_anode_note: Mapped[str | None] = mapped_column(String(200))
    sample_membrane_note: Mapped[str | None] = mapped_column(String(200))
    xrf_anode: Mapped[str | None] = mapped_column(String(200))
    xrf_cathode: Mapped[str | None] = mapped_column(String(200))
    xrf_anode_na: Mapped[bool] = mapped_column(Boolean, default=False)
    xrf_cathode_na: Mapped[bool] = mapped_column(Boolean, default=False)
    sign_insp_name: Mapped[str | None] = mapped_column(String(150))
    sign_insp_image: Mapped[str | None] = mapped_column(Text)
    sign_insp_at: Mapped[str | None] = mapped_column(String(40))
    sign_insp_shift: Mapped[str | None] = mapped_column(String(1))  # A | B | C | D
    sign_maint_name: Mapped[str | None] = mapped_column(String(150))
    sign_maint_image: Mapped[str | None] = mapped_column(Text)
    sign_maint_at: Mapped[str | None] = mapped_column(String(40))
    sign_proc_name: Mapped[str | None] = mapped_column(String(150))
    sign_proc_image: Mapped[str | None] = mapped_column(Text)
    sign_proc_at: Mapped[str | None] = mapped_column(String(40))


class AssemblyInspectionReport(Base):
    """Uhde Inspection Report for the Assembly of cell Elements (مونتاژ checklist)."""
    __tablename__ = "assembly_inspection_reports"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    assembly_date: Mapped[date | None] = mapped_column(Date, index=True)
    element_nr: Mapped[str | None] = mapped_column(String(50), index=True)
    anode_nr: Mapped[str | None] = mapped_column(String(50), index=True)
    cathode_nr: Mapped[str | None] = mapped_column(String(50), index=True)
    membrane_nr: Mapped[str | None] = mapped_column(String(50), index=True)
    membrane_type: Mapped[str | None] = mapped_column(String(100))
    electrolyzer: Mapped[str | None] = mapped_column(String(50), index=True)
    position: Mapped[str | None] = mapped_column(String(50))
    group_nr: Mapped[str | None] = mapped_column(String(50))
    remarks: Mapped[str | None] = mapped_column(Text)
    checks: Mapped[dict] = mapped_column(JSON, default=dict)  # {activity_key: bool}
    check_remarks: Mapped[dict] = mapped_column(JSON, default=dict)  # {activity_key: str}
    spacer_thickness_anode: Mapped[str | None] = mapped_column(String(50))
    spacer_thickness_cathode: Mapped[str | None] = mapped_column(String(50))
    electrode_distance: Mapped[str | None] = mapped_column(String(50))
    sign_maint_name: Mapped[str | None] = mapped_column(String(150))
    sign_maint_image: Mapped[str | None] = mapped_column(Text)
    sign_maint_at: Mapped[str | None] = mapped_column(String(40))
    sign_insp_name: Mapped[str | None] = mapped_column(String(150))
    sign_insp_image: Mapped[str | None] = mapped_column(Text)
    sign_insp_at: Mapped[str | None] = mapped_column(String(40))
    sign_insp_shift: Mapped[str | None] = mapped_column(String(1))  # A | B | C | D
    sign_proc_name: Mapped[str | None] = mapped_column(String(150))
    sign_proc_image: Mapped[str | None] = mapped_column(Text)
    sign_proc_at: Mapped[str | None] = mapped_column(String(40))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class InspectionHalfshellGrid(Base):
    """
    Generic replacement for the 4 Access grid tables
    (tblInspektionsberichtAnodenhalbschale / Kathodenhalbschale / MembranAS /
    MembranKS / MembranLT), each a 13(rows A-M) x 18(cols) defect map.
    """
    __tablename__ = "inspection_halfshell_grids"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    element_nr: Mapped[str | None] = mapped_column(String(50), index=True)
    grid_type: Mapped[str] = mapped_column(String(30))  # anode_half | cathode_half | membrane_as | membrane_ks | membrane_lt
    grid_data: Mapped[dict] = mapped_column(JSON, default=dict)  # {"A1": "...", ...}


class CellComponent(Base):
    __tablename__ = "cell_components"  # was: Einzelteile
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    part_nr: Mapped[str | None] = mapped_column(String(50))  # Teil Nr
    name: Mapped[str | None] = mapped_column(String(200))  # Benennung
    drawing_nr: Mapped[str | None] = mapped_column(String(50))
    revision: Mapped[str | None] = mapped_column(String(20))
    parts_per_element: Mapped[float | None] = mapped_column(Float)
    element_count: Mapped[float | None] = mapped_column(Float)
    total_parts: Mapped[float | None] = mapped_column(Float)
    reserve_index: Mapped[float | None] = mapped_column(Float)


# ==========================================================================
# Anodes / Cathodes / Membranes
# ==========================================================================

class Anode(Base):
    __tablename__ = "anodes"  # was: tblAnodendetails
    anode_nr: Mapped[str] = mapped_column(String(50), primary_key=True)  # Anodennummer
    assembly_group: Mapped[str | None] = mapped_column(String(50))  # Baugruppe
    component_nr: Mapped[str | None] = mapped_column(String(50))  # Bauteil Nr
    customer_drawing_nr: Mapped[str | None] = mapped_column(String(50))
    manufacturer: Mapped[str | None] = mapped_column(String(100))
    manufacturer_order_nr: Mapped[str | None] = mapped_column(String(50))
    manufacturer_drawing_nr: Mapped[str | None] = mapped_column(String(50))
    manufacturer_date: Mapped[datetime | None] = mapped_column(DateTime)
    tank: Mapped[str | None] = mapped_column(String(50))  # Wanne
    contact_strip: Mapped[str | None] = mapped_column(String(50))
    electrode_support: Mapped[str | None] = mapped_column(String(50))
    electrode_shape: Mapped[str | None] = mapped_column(String(50))
    coating: Mapped[str | None] = mapped_column(String(50))
    baffle_plate: Mapped[str | None] = mapped_column(String(50))
    downcomer: Mapped[str | None] = mapped_column(String(50))
    inlet_system: Mapped[str | None] = mapped_column(String(50))
    standpipe_diameter: Mapped[str | None] = mapped_column(String(50))
    flange_width: Mapped[str | None] = mapped_column(String(50))
    received_date: Mapped[datetime | None] = mapped_column(DateTime)
    remarks: Mapped[str | None] = mapped_column(Text)
    decommission_date: Mapped[datetime | None] = mapped_column(DateTime)
    batch: Mapped[str | None] = mapped_column(String(50))
    generation: Mapped[str | None] = mapped_column(String(50))


class Cathode(Base):
    __tablename__ = "cathodes"  # was: tblKathodendetails
    cathode_nr: Mapped[str] = mapped_column(String(50), primary_key=True)
    assembly_group: Mapped[str | None] = mapped_column(String(50))
    component_nr: Mapped[str | None] = mapped_column(String(50))
    customer_drawing_nr: Mapped[str | None] = mapped_column(String(50))
    manufacturer: Mapped[str | None] = mapped_column(String(100))
    manufacturer_order_nr: Mapped[str | None] = mapped_column(String(50))
    manufacturer_drawing_nr: Mapped[str | None] = mapped_column(String(50))
    manufacturer_date: Mapped[datetime | None] = mapped_column(DateTime)
    tank: Mapped[str | None] = mapped_column(String(50))
    contact_strip: Mapped[str | None] = mapped_column(String(50))
    electrode_support: Mapped[str | None] = mapped_column(String(50))
    electrode_shape: Mapped[str | None] = mapped_column(String(50))
    coating: Mapped[str | None] = mapped_column(String(50))
    inlet_system: Mapped[str | None] = mapped_column(String(50))
    standpipe_diameter: Mapped[str | None] = mapped_column(String(50))
    flange_width: Mapped[str | None] = mapped_column(String(50))
    received_date: Mapped[datetime | None] = mapped_column(DateTime)
    remarks: Mapped[str | None] = mapped_column(Text)
    decommission_date: Mapped[datetime | None] = mapped_column(DateTime)
    batch: Mapped[str | None] = mapped_column(String(50))
    generation: Mapped[str | None] = mapped_column(String(50))


class Membrane(Base):
    __tablename__ = "membranes"  # was: tblMembrandetails
    membrane_nr: Mapped[str] = mapped_column(String(50), primary_key=True)
    membrane_type: Mapped[str | None] = mapped_column(String(100))
    received_date: Mapped[datetime | None] = mapped_column(DateTime)
    remarks: Mapped[str | None] = mapped_column(Text)
    decommission_date: Mapped[datetime | None] = mapped_column(DateTime)
    batch: Mapped[str | None] = mapped_column(String(50))


class MaintenanceReport(Base):
    """Uploaded maintenance report for an anode, cathode, or membrane."""

    __tablename__ = "maintenance_reports"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    kind: Mapped[str] = mapped_column(String(20), index=True)
    component_nr: Mapped[str] = mapped_column(String(50), index=True)
    report_date: Mapped[datetime | None] = mapped_column(DateTime)
    title: Mapped[str | None] = mapped_column(String(200))
    notes: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime | None] = mapped_column(DateTime)


class MaintenanceReportFile(Base):
    __tablename__ = "maintenance_report_files"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    report_id: Mapped[int] = mapped_column(Integer, index=True)
    original_name: Mapped[str] = mapped_column(String(255))
    stored_name: Mapped[str] = mapped_column(String(80))
    content_type: Mapped[str] = mapped_column(String(80))
    size_bytes: Mapped[int] = mapped_column(Integer)
    uploaded_at: Mapped[datetime | None] = mapped_column(DateTime)


class AnodeMaintenance(Base):
    __tablename__ = "anode_maintenance"  # was: tblAnodeninstandhaltung
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    anode_nr: Mapped[str | None] = mapped_column(String(50), index=True)
    date: Mapped[datetime | None] = mapped_column(DateTime)
    finding: Mapped[str | None] = mapped_column(Text)  # Befund
    action: Mapped[str | None] = mapped_column(Text)  # Aktion
    dispatch_date: Mapped[datetime | None] = mapped_column(DateTime)
    return_date: Mapped[datetime | None] = mapped_column(DateTime)


class CathodeMaintenance(Base):
    __tablename__ = "cathode_maintenance"  # was: tblKathodeninstandhaltung
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    cathode_nr: Mapped[str | None] = mapped_column(String(50), index=True)
    date: Mapped[datetime | None] = mapped_column(DateTime)
    finding: Mapped[str | None] = mapped_column(Text)
    action: Mapped[str | None] = mapped_column(Text)
    dispatch_date: Mapped[datetime | None] = mapped_column(DateTime)
    return_date: Mapped[datetime | None] = mapped_column(DateTime)


class MembraneMaintenance(Base):
    __tablename__ = "membrane_maintenance"  # was: tblMembraninstandhaltung
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    membrane_nr: Mapped[str | None] = mapped_column(String(50), index=True)
    date: Mapped[datetime | None] = mapped_column(DateTime)  # Reparaturdatum
    repair_work: Mapped[str | None] = mapped_column(Text)  # Reparatur


class AnodeRecoating(Base):
    __tablename__ = "anode_recoating"  # was: tblAnodenrecoating
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    anode_nr: Mapped[str | None] = mapped_column(String(50), index=True)
    coating_nr: Mapped[str | None] = mapped_column(String(50))
    dispatch_date: Mapped[datetime | None] = mapped_column(DateTime)
    return_date: Mapped[datetime | None] = mapped_column(DateTime)
    manufacturer: Mapped[str | None] = mapped_column(String(100))
    recoating_number: Mapped[str | None] = mapped_column(String(20))
    remarks: Mapped[str | None] = mapped_column(Text)
    # Set by procurement after return from the coater
    warranty_months: Mapped[int | None] = mapped_column(Integer)
    warranty_start: Mapped[date | None] = mapped_column(Date)
    # Operating days of the previous coating when this piece was sent again
    prior_service_days: Mapped[int | None] = mapped_column(Integer)


class CathodeRecoating(Base):
    __tablename__ = "cathode_recoating"  # was: tblKathodenrecoating
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    cathode_nr: Mapped[str | None] = mapped_column(String(50), index=True)
    dispatch_date: Mapped[datetime | None] = mapped_column(DateTime)
    return_date: Mapped[datetime | None] = mapped_column(DateTime)
    manufacturer: Mapped[str | None] = mapped_column(String(100))
    remarks: Mapped[str | None] = mapped_column(Text)
    warranty_months: Mapped[int | None] = mapped_column(Integer)
    warranty_start: Mapped[date | None] = mapped_column(Date)
    prior_service_days: Mapped[int | None] = mapped_column(Integer)


class AnodeCoatingCheck(Base):
    __tablename__ = "anode_coating_checks"  # was: tblAnodencoatingpruefung
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    anode_nr: Mapped[str | None] = mapped_column(String(50), index=True)
    coating_nr: Mapped[str | None] = mapped_column(String(50))
    dol_days: Mapped[int | None] = mapped_column(Integer)
    check_date: Mapped[datetime | None] = mapped_column(DateTime)
    inspector: Mapped[str | None] = mapped_column(String(100))
    residual_thickness: Mapped[float | None] = mapped_column(Float)
    potential: Mapped[float | None] = mapped_column(Float)
    remarks: Mapped[str | None] = mapped_column(Text)


class CathodeCoatingCheck(Base):
    __tablename__ = "cathode_coating_checks"  # was: tblKathodencoatingpruefung
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    cathode_nr: Mapped[str | None] = mapped_column(String(50), index=True)
    check_date: Mapped[datetime | None] = mapped_column(DateTime)
    inspector: Mapped[str | None] = mapped_column(String(100))
    residual_thickness: Mapped[float | None] = mapped_column(Float)
    potential: Mapped[float | None] = mapped_column(Float)
    remarks: Mapped[str | None] = mapped_column(Text)


class ElectrodeSegregation(Base):
    """TAFKIK workshop segregation / warranty decision for an anode or cathode."""
    __tablename__ = "electrode_segregations"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    serial_nr: Mapped[str] = mapped_column(String(50), index=True)
    electrode_kind: Mapped[str | None] = mapped_column(String(20))  # anode | cathode | unknown
    company: Mapped[str | None] = mapped_column(String(100))  # from Element anode/cathode coating
    service_life: Mapped[str | None] = mapped_column(String(100))
    # SafeDate: Access imports sometimes store truncated junk like "20-60"
    install_date: Mapped[date | None] = mapped_column(SafeDate)
    decommission_date: Mapped[date | None] = mapped_column(SafeDate)
    disassemble_date: Mapped[date | None] = mapped_column(SafeDate)
    inspection_date: Mapped[date | None] = mapped_column(SafeDate)
    xrf: Mapped[str | None] = mapped_column(String(100))
    pair_serial_nr: Mapped[str | None] = mapped_column(String(50))
    pair_xrf: Mapped[str | None] = mapped_column(String(100))
    decommission_voltage: Mapped[float | None] = mapped_column(Float)
    decommission_ka: Mapped[float | None] = mapped_column(Float)
    decommission_temp: Mapped[float | None] = mapped_column(Float)
    voltage_quality: Mapped[str | None] = mapped_column(String(100))  # تفسیر ولتاژ
    warranty: Mapped[str | None] = mapped_column(String(100))
    coating_quality: Mapped[str | None] = mapped_column(String(100))
    decision: Mapped[str | None] = mapped_column(String(200))
    problems: Mapped[str | None] = mapped_column(Text)  # from Element.decommission_reason
    segregation: Mapped[str | None] = mapped_column(Text)
    pallet: Mapped[str | None] = mapped_column(String(50))
    inspection_form_serial: Mapped[str | None] = mapped_column(String(150))  # Inspection.client
    remarks: Mapped[str | None] = mapped_column(Text)  # تفکیک در حضور بازرس


# ==========================================================================
# Shutdowns
# ==========================================================================

class ShutdownCategory(Base):
    __tablename__ = "shutdown_categories"  # was: tblAbschaltungskategorien
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    category: Mapped[str | None] = mapped_column(String(100))


class ShutdownType(Base):
    """How the stop was classified: Trip, Planned, Emergency, Process, or a name added later."""
    __tablename__ = "shutdown_types"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str | None] = mapped_column(String(100))


class ShutdownCause(Base):
    __tablename__ = "shutdown_causes"  # was: tblAbschaltungsursachen
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    language_id: Mapped[int | None] = mapped_column(Integer)
    code: Mapped[str | None] = mapped_column(String(20))
    cause: Mapped[str | None] = mapped_column(String(200))
    category: Mapped[str | None] = mapped_column(String(100))


class AppOnce(Base):
    """A one-time load or repair that has already run. It must not run again on the next restart."""

    __tablename__ = "app_once"
    key: Mapped[str] = mapped_column(String(80), primary_key=True)
    note: Mapped[str | None] = mapped_column(Text)
    done_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class Shutdown(Base):
    __tablename__ = "shutdowns"  # was: tblAbschaltungen
    nr: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    plant_part: Mapped[str | None] = mapped_column(String(50))  # Anlagenteil
    shutdown_time: Mapped[datetime | None] = mapped_column(DateTime)
    startup_time: Mapped[datetime | None] = mapped_column(DateTime)
    remarks: Mapped[str | None] = mapped_column(Text)
    code: Mapped[str | None] = mapped_column(String(10))
    category: Mapped[str | None] = mapped_column(String(50))
    shutdown_type: Mapped[str | None] = mapped_column(String(100))
    cause: Mapped[str | None] = mapped_column(String(200))  # Trip Cause (IDC / lookup)
    # Trip report extras (plant note 2026-10): KA before trip, lost load/production, MTBF
    ka_before_trip: Mapped[float | None] = mapped_column(Float)
    ka_after_trip: Mapped[float | None] = mapped_column(Float)
    lost_load: Mapped[float | None] = mapped_column(Float)  # Duration(h) * KA / 4.85
    lost_production: Mapped[float | None] = mapped_column(Float)  # lost_load * 1.112
    mtbf_days: Mapped[float | None] = mapped_column(Float)  # days since previous trip of same plant_part


# ==========================================================================
# Voltage / Standardized Voltage (SPC)
# ==========================================================================

class ElectrolyzerNormalization(Base):
    """A 'normalization batch' - the reference conditions for a set of
    electrolyzer/element voltage readings on a given date."""
    __tablename__ = "electrolyzer_normalizations"  # was: NormElek + Normierung
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    normalization_nr: Mapped[int | None] = mapped_column(Integer)  # Normierung
    electrolyzer: Mapped[str | None] = mapped_column(String(50), index=True)
    date: Mapped[datetime | None] = mapped_column(DateTime)
    time: Mapped[str | None] = mapped_column(String(20))
    total_current: Mapped[float | None] = mapped_column(Float)  # I Gesamt (kA)
    reference_current_density: Mapped[float | None] = mapped_column(Float)  # Cc
    anolyte_temp: Mapped[float | None] = mapped_column(Float)  # t An
    catholyte_temp: Mapped[float | None] = mapped_column(Float)  # t Ka
    zero_voltage: Mapped[float | None] = mapped_column(Float)  # Uo
    total_voltage: Mapped[float | None] = mapped_column(Float)  # U Gesamt
    element_count: Mapped[int | None] = mapped_column(Integer)  # Elementzahl
    rack_a_avg: Mapped[float | None] = mapped_column(Float)
    rack_b_avg: Mapped[float | None] = mapped_column(Float)
    catholyte_conc: Mapped[float | None] = mapped_column(Float)
    cl2_pct: Mapped[float | None] = mapped_column(Float)
    h2_pct: Mapped[float | None] = mapped_column(Float)
    delta_p: Mapped[float | None] = mapped_column(Float)


class CellroomShiftLoad(Base):
    """One electrolyzer on an AriaORMS shift report (گزارش کارکردی سلول‌ها).

    In-service and kiloamperes on the live voltage report come from this table
    when a shift for that day has been pulled. The log sheet still supplies cell voltage.
    """

    __tablename__ = "cellroom_shift_loads"
    __table_args__ = (
        UniqueConstraint("report_date", "rotation", "electrolyzer", name="uq_cellroom_shift_load"),
    )
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    report_date: Mapped[date] = mapped_column(Date, index=True)
    rotation: Mapped[str] = mapped_column(String(80), default="")
    shift_index: Mapped[int] = mapped_column(Integer, default=0)
    supervisor: Mapped[str | None] = mapped_column(String(200), nullable=True)
    shift_persons: Mapped[str | None] = mapped_column(Text, nullable=True)
    electrolyzer: Mapped[str] = mapped_column(String(10), index=True)
    in_service: Mapped[bool] = mapped_column(Boolean, default=False)
    load_ka: Mapped[float | None] = mapped_column(Float, nullable=True)
    train: Mapped[str | None] = mapped_column(String(2), nullable=True)
    train_on: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    train_ka: Mapped[float | None] = mapped_column(Float, nullable=True)
    train_in_service: Mapped[int | None] = mapped_column(Integer, nullable=True)
    train_ton_h: Mapped[float | None] = mapped_column(Float, nullable=True)
    shutdown_note: Mapped[str | None] = mapped_column(String(200), nullable=True)


class DashboardCardSample(Base):
    """One hour of the live dashboard cards, so each card can show how its numbers moved."""

    __tablename__ = "dashboard_card_samples"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    hour_key: Mapped[str] = mapped_column(String(13), unique=True, index=True)
    captured_at: Mapped[datetime] = mapped_column(DateTime, index=True, default=datetime.utcnow)
    payload: Mapped[dict | None] = mapped_column(JSON, nullable=True)


class VoltageReading(Base):
    """Per-element voltage reading tied to a normalization batch."""
    __tablename__ = "voltage_readings"  # was: Spannungen
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    normalization_nr: Mapped[int | None] = mapped_column(Integer, index=True)
    electrolyzer: Mapped[str | None] = mapped_column(String(50), index=True)
    position: Mapped[str | None] = mapped_column(String(50))
    element_nr: Mapped[str | None] = mapped_column(String(50), index=True)  # resolved at import time
    date: Mapped[datetime | None] = mapped_column(DateTime)
    time: Mapped[str | None] = mapped_column(String(20))
    voltage: Mapped[float | None] = mapped_column(Float)  # Ui
    voltage_prev: Mapped[float | None] = mapped_column(Float)  # Uk
    standardized_voltage: Mapped[float | None] = mapped_column(Float)  # computed Un, cached


class VoltageUnElementInput(Base):
    """Access frmEingabeUnElement / tblEingabeUnElement — single-element Un conditions."""

    __tablename__ = "voltage_un_element_inputs"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    electrolyzer: Mapped[str | None] = mapped_column(String(50), index=True)
    position: Mapped[str | None] = mapped_column(String(50))
    date: Mapped[datetime | None] = mapped_column(DateTime)
    time: Mapped[str | None] = mapped_column(String(20))
    total_current: Mapped[float | None] = mapped_column(Float)  # I Gesamt
    naoh_pct: Mapped[float | None] = mapped_column(Float)  # Cc [% w/w]
    anolyte_temp: Mapped[float | None] = mapped_column(Float)  # t An
    catholyte_temp: Mapped[float | None] = mapped_column(Float)  # t Ka
    voltage: Mapped[float | None] = mapped_column(Float)  # U


class VoltageUnGroupInput(Base):
    """Access frmEingabeUnGruppe / tblEingabeUnGruppe — group Un conditions."""

    __tablename__ = "voltage_un_group_inputs"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    group_nr: Mapped[str | None] = mapped_column(String(50), index=True)  # Gruppe
    date: Mapped[datetime | None] = mapped_column(DateTime)
    time: Mapped[str | None] = mapped_column(String(20))
    total_current: Mapped[float | None] = mapped_column(Float)  # I Gesamt
    naoh_pct: Mapped[float | None] = mapped_column(Float)  # Cc [% w/w]
    anolyte_temp: Mapped[float | None] = mapped_column(Float)
    catholyte_temp: Mapped[float | None] = mapped_column(Float)
    total_voltage: Mapped[float | None] = mapped_column(Float)  # U Gesamt
    element_count: Mapped[int | None] = mapped_column(Integer)  # n


# ==========================================================================
# Current Efficiency
# ==========================================================================

class CurrentEfficiencyEntry(Base):
    """Unifies Access tblEingabeCE*NaOH (Total Plant / Train / Electrolyzer / Group / Element)."""
    __tablename__ = "current_efficiency_entries"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    scope: Mapped[str] = mapped_column(String(20))  # plant | sub_plant | electrolyzer | group | element
    scope_ref: Mapped[str | None] = mapped_column(String(50))  # train / electrolyzer / group nr
    position: Mapped[str | None] = mapped_column(String(50))  # only for scope=element
    date: Mapped[datetime | None] = mapped_column(DateTime)
    value_pct: Mapped[float | None] = mapped_column(Float)  # CE (%)


# ==========================================================================
# Analyses - unified table replacing ~25 near-duplicate Access tables
# ==========================================================================

class AnalysisSample(Base):
    __tablename__ = "analysis_samples"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    analysis_type: Mapped[str] = mapped_column(String(30), index=True)
    # anolyte | catholyte | chlorine_gas | pure_brine | demin_water | hydrogen | caustic_feed | hcl
    scope: Mapped[str] = mapped_column(String(20), index=True)
    # element | group | sub_plant | electrolyzer | total_plant
    electrolyzer: Mapped[str | None] = mapped_column(String(50), index=True)
    position: Mapped[str | None] = mapped_column(String(50))
    group_nr: Mapped[str | None] = mapped_column(String(50))
    sub_plant: Mapped[str | None] = mapped_column(String(50))
    date: Mapped[datetime | None] = mapped_column(DateTime, index=True)
    time: Mapped[str | None] = mapped_column(String(20))
    parameters: Mapped[dict] = mapped_column(JSON, default=dict)  # {"NaOH": 32.1, "pH": 7.2, ...}


# ==========================================================================
# Warehouse — anode/cathode lifecycle (dispatch, receive, purchase, punch)
# Current location/status is stored on WhElementState; history is WhLifecycleEvent.
# ==========================================================================


class WhCompany(Base):
    __tablename__ = "wh_companies"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(200), unique=True, index=True)
    is_coating: Mapped[bool] = mapped_column(Boolean, default=False)
    is_supplier: Mapped[bool] = mapped_column(Boolean, default=False)
    contact_person: Mapped[str | None] = mapped_column(String(120))
    phone: Mapped[str | None] = mapped_column(String(80))
    address: Mapped[str | None] = mapped_column(Text)
    contract_ref: Mapped[str | None] = mapped_column(String(120))
    contract_valid_until: Mapped[date | None] = mapped_column(Date)
    remarks: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime | None] = mapped_column(DateTime)


class WhElementState(Base):
    """Current lifecycle snapshot for one anode or cathode serial (not a history log)."""

    __tablename__ = "wh_element_states"
    __table_args__ = (UniqueConstraint("element_kind", "serial", name="uq_wh_element_state"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    element_kind: Mapped[str] = mapped_column(String(10), index=True)  # anode | cathode
    serial: Mapped[str] = mapped_column(String(50), index=True)
    lifecycle_status: Mapped[str] = mapped_column(String(30), index=True)
    # in_plant | ready_dispatch | at_coater | pending_receive | decommissioned
    company_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("wh_companies.id"), index=True)
    coating_status: Mapped[str | None] = mapped_column(String(80))
    appearance_status: Mapped[str | None] = mapped_column(String(80))
    qc_result: Mapped[str | None] = mapped_column(String(80))
    open_dispatch_id: Mapped[int | None] = mapped_column(Integer, index=True)
    updated_at: Mapped[datetime | None] = mapped_column(DateTime)


class WhCoatingDispatch(Base):
    __tablename__ = "wh_coating_dispatches"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    send_no: Mapped[str] = mapped_column(String(40), unique=True, index=True)
    company_id: Mapped[int] = mapped_column(Integer, ForeignKey("wh_companies.id"), index=True)
    dispatch_date: Mapped[date] = mapped_column(Date, index=True)
    status: Mapped[str] = mapped_column(String(20), index=True)  # sent | partial | received | cancelled
    remarks: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime | None] = mapped_column(DateTime)


class WhCoatingDispatchItem(Base):
    __tablename__ = "wh_coating_dispatch_items"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    dispatch_id: Mapped[int] = mapped_column(Integer, ForeignKey("wh_coating_dispatches.id"), index=True)
    element_kind: Mapped[str] = mapped_column(String(10))
    serial: Mapped[str] = mapped_column(String(50), index=True)
    received: Mapped[bool] = mapped_column(Boolean, default=False)


class WhCoatingReceiving(Base):
    __tablename__ = "wh_coating_receivings"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    receive_no: Mapped[str] = mapped_column(String(40), unique=True, index=True)
    dispatch_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("wh_coating_dispatches.id"), index=True)
    receive_date: Mapped[date] = mapped_column(Date, index=True)
    remarks: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime | None] = mapped_column(DateTime)


class WhCoatingReceivingItem(Base):
    __tablename__ = "wh_coating_receiving_items"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    receiving_id: Mapped[int] = mapped_column(Integer, ForeignKey("wh_coating_receivings.id"), index=True)
    dispatch_item_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("wh_coating_dispatch_items.id"), index=True)
    element_kind: Mapped[str] = mapped_column(String(10))
    serial: Mapped[str] = mapped_column(String(50), index=True)
    coating_status: Mapped[str | None] = mapped_column(String(80))
    appearance_status: Mapped[str | None] = mapped_column(String(80))
    qc_result: Mapped[str | None] = mapped_column(String(80))
    vendor_report_no: Mapped[str | None] = mapped_column(String(80))
    remarks: Mapped[str | None] = mapped_column(Text)


class WhPurchase(Base):
    __tablename__ = "wh_purchases"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    purchase_no: Mapped[str] = mapped_column(String(40), unique=True, index=True)
    supplier_id: Mapped[int] = mapped_column(Integer, ForeignKey("wh_companies.id"), index=True)
    purchase_date: Mapped[date] = mapped_column(Date, index=True)
    element_kind: Mapped[str] = mapped_column(String(10))
    remarks: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime | None] = mapped_column(DateTime)


class WhPurchaseItem(Base):
    __tablename__ = "wh_purchase_items"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    purchase_id: Mapped[int] = mapped_column(Integer, ForeignKey("wh_purchases.id"), index=True)
    serial: Mapped[str] = mapped_column(String(50), index=True)


class WhPunch(Base):
    __tablename__ = "wh_punches"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    company_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("wh_companies.id"), index=True)
    dispatch_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("wh_coating_dispatches.id"), index=True)
    send_no: Mapped[str | None] = mapped_column(String(40), index=True)
    element_kind: Mapped[str] = mapped_column(String(10), index=True)
    serial: Mapped[str] = mapped_column(String(50), index=True)
    punch_no: Mapped[str | None] = mapped_column(String(80))
    punch_date: Mapped[date | None] = mapped_column(Date, index=True)
    remarks: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime | None] = mapped_column(DateTime)


class WhDecommission(Base):
    __tablename__ = "wh_decommissions"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    element_kind: Mapped[str] = mapped_column(String(10), index=True)
    serial: Mapped[str] = mapped_column(String(50), index=True)
    decommission_date: Mapped[date] = mapped_column(Date, index=True)
    reason: Mapped[str] = mapped_column(String(40))
    remarks: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime | None] = mapped_column(DateTime)


class WhLifecycleEvent(Base):
    """Append-only audit trail; UI timeline is built from this table."""

    __tablename__ = "wh_lifecycle_events"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    element_kind: Mapped[str] = mapped_column(String(10), index=True)
    serial: Mapped[str] = mapped_column(String(50), index=True)
    event_type: Mapped[str] = mapped_column(String(30), index=True)
    event_date: Mapped[date] = mapped_column(Date, index=True)
    title: Mapped[str] = mapped_column(String(200))
    ref_kind: Mapped[str | None] = mapped_column(String(30))
    ref_id: Mapped[int | None] = mapped_column(Integer)
    details: Mapped[dict | None] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime | None] = mapped_column(DateTime)


# ==========================================================================
# Element (cell) workshop pipeline + management dashboard settings
# ==========================================================================


class BipolarGap(Base):
    """Membrane between two bipolar plates on L2 or M2.

    The membrane is not part of either piece. It sits in the gap and is shared
    by the piece before it and the piece after it.
    """

    __tablename__ = "bipolar_gaps"
    __table_args__ = (UniqueConstraint("electrolyzer", "left_position", "right_position", name="uq_bipolar_gap"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    electrolyzer: Mapped[str] = mapped_column(String(20), index=True)
    left_position: Mapped[int] = mapped_column(Integer, index=True)
    right_position: Mapped[int] = mapped_column(Integer, index=True)
    membrane_nr: Mapped[str | None] = mapped_column(String(50))
    membrane_type: Mapped[str | None] = mapped_column(String(100))
    membrane_remark: Mapped[str | None] = mapped_column(Text)


class ElementShopState(Base):
    """Where a cell element currently is in the cell-shop pipeline (set from the Element dashboard).

    Only the part the plant data cannot tell is stored here: waiting for disassembly, waiting for
    assembly, being assembled, waiting for QC, ready to install. In-service / decommissioned /
    disassembled come from Assembly Data (table ``elements``). A saved state that is older than the
    element's latest installation event is ignored automatically.
    """

    __tablename__ = "element_shop_states"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    element_nr: Mapped[str] = mapped_column(String(50), unique=True, index=True)
    stage: Mapped[str] = mapped_column(String(30), index=True)
    note: Mapped[str | None] = mapped_column(Text)
    updated_by: Mapped[str | None] = mapped_column(String(100))
    updated_at: Mapped[datetime | None] = mapped_column(DateTime)


class ElementShopEvent(Base):
    """Append-only history of shop stage changes."""

    __tablename__ = "element_shop_events"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    element_nr: Mapped[str] = mapped_column(String(50), index=True)
    from_stage: Mapped[str | None] = mapped_column(String(30))
    to_stage: Mapped[str] = mapped_column(String(30))
    note: Mapped[str | None] = mapped_column(Text)
    user: Mapped[str | None] = mapped_column(String(100))
    created_at: Mapped[datetime | None] = mapped_column(DateTime, index=True)


class ElementDashboardSettings(Base):
    """Single-row table: lifetime limits (days on line) that drive the end-of-life warnings."""

    __tablename__ = "element_dashboard_settings"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    anode_life_days: Mapped[int | None] = mapped_column(Integer)
    cathode_life_days: Mapped[int | None] = mapped_column(Integer)
    membrane_life_days: Mapped[int | None] = mapped_column(Integer)
    warn_percent: Mapped[int | None] = mapped_column(Integer)  # warn from this % of the limit
    coating_thickness_min: Mapped[float | None] = mapped_column(Float)  # residual coating % that triggers recoating
    shop_queue_days: Mapped[int | None] = mapped_column(Integer)  # disassembled this recently = waiting for re-assembly


class CathodicCeSheet(Base):
    """One cathodic (NaOH) current-efficiency sheet for a train and a calendar day.

    Yellow hour cells and the unformula'd header inputs are stored here.
    Averages and CE are recalculated from the Excel formulas, not stored.
    """

    __tablename__ = "cathodic_ce_sheets"
    __table_args__ = (UniqueConstraint("train", "sheet_date", name="uq_cathodic_ce_train_date"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    train: Mapped[int] = mapped_column(Integer, index=True)
    sheet_date: Mapped[date] = mapped_column(Date, index=True)
    date_label: Mapped[str | None] = mapped_column(String(120))
    total_load: Mapped[str | None] = mapped_column(String(40))
    initial_reading: Mapped[float | None] = mapped_column(Float)
    final_reading: Mapped[float | None] = mapped_column(Float)
    test_hours: Mapped[float | None] = mapped_column(Float)
    readings: Mapped[dict | None] = mapped_column(JSON)
    online: Mapped[dict | None] = mapped_column(JSON)
    sign_insp_name: Mapped[str | None] = mapped_column(String(150))
    sign_insp_image: Mapped[str | None] = mapped_column(Text)
    sign_insp_at: Mapped[str | None] = mapped_column(String(40))
    sign_proc_name: Mapped[str | None] = mapped_column(String(150))
    sign_proc_image: Mapped[str | None] = mapped_column(Text)
    sign_proc_at: Mapped[str | None] = mapped_column(String(40))
    updated_at: Mapped[datetime | None] = mapped_column(DateTime)


class TableWorkbook(Base):
    """The Excel file last loaded into one program table, kept so it can be seen, removed, or replaced."""

    __tablename__ = "table_workbooks"
    key: Mapped[str] = mapped_column(String(180), primary_key=True)
    original_name: Mapped[str] = mapped_column(String(260))
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    record_count: Mapped[int] = mapped_column(Integer, default=0)
    stored_path: Mapped[str] = mapped_column(String(500))
    uploaded_at: Mapped[datetime | None] = mapped_column(DateTime)
    uploaded_by: Mapped[str | None] = mapped_column(String(150))
