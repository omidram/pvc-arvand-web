"""Warehouse workflows: anode/cathode recoating (CO codes per pallet) and new purchases (PO codes).

Each record moves through stages; every stage belongs to one group (C-90, procurement, warehouse),
which sees it in its cartable and is notified when it arrives.
"""
from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import Date, DateTime, Float, ForeignKey, Integer, JSON, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from .database import Base

# Cell-shop labor tracking (C-90 / ??????????). Stage keys match the work-order form.
WO_STAGES = ("generation", "install", "pickup", "store", "disassemble")
WO_SKILLS = (
    "مکانیک سل شاپ",
    "مدیریت، برنامه‌ریزی، پشتیبانی، سرپرستی",
    "جوشکار",
    "برقکار",
    "ابزار دقیق",
    "ایمنی و محیط زیست",
    "سایر",
)


class WfCoatingBatch(Base):
    __tablename__ = "wf_coating_batches"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    status: Mapped[str] = mapped_column(String(20), index=True)
    anode_count: Mapped[int] = mapped_column(Integer, default=0)
    cathode_count: Mapped[int] = mapped_column(Integer, default=0)
    pallet_size: Mapped[int] = mapped_column(Integer, default=20)
    company_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("wh_companies.id"), index=True)
    indent_no: Mapped[str | None] = mapped_column(String(60), index=True)
    dispatch_date: Mapped[date | None] = mapped_column(Date, index=True)
    expected_return_date: Mapped[date | None] = mapped_column(Date)
    return_date: Mapped[date | None] = mapped_column(Date, index=True)
    delay_days: Mapped[int | None] = mapped_column(Integer)
    delay_party: Mapped[str | None] = mapped_column(String(20))  # employer | coater | transport | other
    delay_reason: Mapped[str | None] = mapped_column(Text)
    rework_count: Mapped[int] = mapped_column(Integer, default=0)
    rejected: Mapped[bool] = mapped_column(default=False)
    remarks: Mapped[str | None] = mapped_column(Text)
    last_note: Mapped[str | None] = mapped_column(Text)
    # Procurement fills these after return from the coater (applies to every piece on approve).
    warranty_months: Mapped[int | None] = mapped_column(Integer)
    warranty_start: Mapped[date | None] = mapped_column(Date)
    excel_emailed_at: Mapped[datetime | None] = mapped_column(DateTime)
    created_by_id: Mapped[int | None] = mapped_column(Integer)
    created_by_name: Mapped[str | None] = mapped_column(String(150))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now, index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now, index=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime)


class WfCoatingPackage(Base):
    """One pallet (max pallet_size pieces) with its own code, Excel sheet and returned report."""

    __tablename__ = "wf_coating_packages"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    batch_id: Mapped[int] = mapped_column(Integer, ForeignKey("wf_coating_batches.id", ondelete="CASCADE"), index=True)
    code: Mapped[str] = mapped_column(String(40), unique=True, index=True)
    seq: Mapped[int] = mapped_column(Integer, unique=True, index=True)
    pallet_no: Mapped[int] = mapped_column(Integer, default=1)
    dispatch_date: Mapped[date | None] = mapped_column(Date)
    expected_return_date: Mapped[date | None] = mapped_column(Date)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)


class WfCoatingItem(Base):
    __tablename__ = "wf_coating_items"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    batch_id: Mapped[int] = mapped_column(Integer, ForeignKey("wf_coating_batches.id", ondelete="CASCADE"), index=True)
    package_id: Mapped[int] = mapped_column(Integer, ForeignKey("wf_coating_packages.id", ondelete="CASCADE"), index=True)
    line_no: Mapped[int] = mapped_column(Integer, default=1)
    element_kind: Mapped[str] = mapped_column(String(10), index=True)  # anode | cathode
    serial: Mapped[str] = mapped_column(String(50), index=True)
    problem: Mapped[str | None] = mapped_column(Text)
    pre_inspection: Mapped[str | None] = mapped_column(Text)
    final_report: Mapped[str | None] = mapped_column(Text)
    remark: Mapped[str | None] = mapped_column(Text)


class WfPurchase(Base):
    __tablename__ = "wf_purchases"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(40), unique=True, index=True)
    seq: Mapped[int] = mapped_column(Integer, unique=True, index=True)
    status: Mapped[str] = mapped_column(String(20), index=True)
    supplier_id: Mapped[int] = mapped_column(Integer, ForeignKey("wh_companies.id"), index=True)
    anode_count: Mapped[int] = mapped_column(Integer, default=0)
    cathode_count: Mapped[int] = mapped_column(Integer, default=0)
    approval_ref: Mapped[str | None] = mapped_column(String(120))  # management approval letter / number
    indent_no: Mapped[str | None] = mapped_column(String(60), index=True)
    request_date: Mapped[date | None] = mapped_column(Date, index=True)
    expected_delivery_date: Mapped[date | None] = mapped_column(Date)
    delivery_date: Mapped[date | None] = mapped_column(Date, index=True)
    delay_days: Mapped[int | None] = mapped_column(Integer)
    delay_party: Mapped[str | None] = mapped_column(String(20))
    delay_reason: Mapped[str | None] = mapped_column(Text)
    warranty_months: Mapped[int | None] = mapped_column(Integer)
    warranty_start: Mapped[date | None] = mapped_column(Date)
    remarks: Mapped[str | None] = mapped_column(Text)
    last_note: Mapped[str | None] = mapped_column(Text)
    # {inspection|process: {name, at}} — both must confirm before C-90 registers the pieces.
    decisions: Mapped[dict | None] = mapped_column(JSON)
    created_by_id: Mapped[int | None] = mapped_column(Integer)
    created_by_name: Mapped[str | None] = mapped_column(String(150))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now, index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now, index=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime)


class WfPurchaseItem(Base):
    __tablename__ = "wf_purchase_items"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    purchase_id: Mapped[int] = mapped_column(Integer, ForeignKey("wf_purchases.id", ondelete="CASCADE"), index=True)
    element_kind: Mapped[str] = mapped_column(String(10), index=True)
    serial: Mapped[str] = mapped_column(String(50), index=True)
    coating: Mapped[str | None] = mapped_column(String(50))
    manufacturer: Mapped[str | None] = mapped_column(String(100))
    registered_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)


class WfCellRequest(Base):
    """An in-service element taken out of its cell: operation switches it off, the cell shop receives and decides.

    The dates written here are mirrored to Assembly Data (decommissioning date / reason) when they happen.
    """

    __tablename__ = "wf_cell_requests"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(40), unique=True, index=True)
    seq: Mapped[int] = mapped_column(Integer, unique=True, index=True)
    status: Mapped[str] = mapped_column(String(20), index=True)
    request_kind: Mapped[str] = mapped_column(String(20), default="removal", server_default="removal")  # removal | numbering
    element_nr: Mapped[str] = mapped_column(String(50), index=True)
    element_id: Mapped[int | None] = mapped_column(Integer, index=True)  # Assembly Data row of the life being ended
    electrolyzer: Mapped[str | None] = mapped_column(String(50))
    position: Mapped[str | None] = mapped_column(String(20))
    reason: Mapped[str] = mapped_column(String(800))
    urgent: Mapped[bool] = mapped_column(default=False)
    problem: Mapped[str | None] = mapped_column(Text)
    shop_note: Mapped[str | None] = mapped_column(Text)  # cell shop explanation, mirrored into Element.remarks
    planned_date: Mapped[date | None] = mapped_column(Date)
    decommission_date: Mapped[date | None] = mapped_column(Date, index=True)
    received_date: Mapped[date | None] = mapped_column(Date)
    decision: Mapped[str | None] = mapped_column(String(20))  # keep | disassemble | relocated
    last_note: Mapped[str | None] = mapped_column(Text)
    created_by_id: Mapped[int | None] = mapped_column(Integer)
    created_by_name: Mapped[str | None] = mapped_column(String(150))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now, index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now, index=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime)


class WfInspectionRequest(Base):
    """Element Inspection after dismantling: C-90 sends the request, inspection fills the form (one per element,
    it covers the element's anode and cathode). Saving a matching Element Inspection closes it."""

    __tablename__ = "wf_inspection_requests"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(40), unique=True, index=True)
    seq: Mapped[int] = mapped_column(Integer, unique=True, index=True)
    status: Mapped[str] = mapped_column(String(20), index=True)  # await_request | await_inspection | await_process | completed | cancelled
    element_nr: Mapped[str | None] = mapped_column(String(50), index=True)
    element_id: Mapped[int | None] = mapped_column(Integer, index=True)
    electrolyzer: Mapped[str | None] = mapped_column(String(50))
    position: Mapped[str | None] = mapped_column(String(20))
    anode_nr: Mapped[str | None] = mapped_column(String(50), index=True)
    cathode_nr: Mapped[str | None] = mapped_column(String(50), index=True)
    membrane_nr: Mapped[str | None] = mapped_column(String(50))
    disassembly_date: Mapped[date | None] = mapped_column(Date)
    reason: Mapped[str | None] = mapped_column(String(800))
    report_id: Mapped[int | None] = mapped_column(Integer, index=True)  # inspection_reports.id once filled
    deposits: Mapped[str | None] = mapped_column(Text)  # C-90 writes this before inspection receives the form
    anode_tube: Mapped[str | None] = mapped_column(Text)
    cathode_tube: Mapped[str | None] = mapped_column(Text)
    anode_spacer: Mapped[str | None] = mapped_column(Text)
    cathode_spacer: Mapped[str | None] = mapped_column(Text)
    frame_gasket: Mapped[str | None] = mapped_column(Text)
    # {inspection|process: {anode|cathode: {healthy, result}}} — the step ends when both sides have both pieces
    decisions: Mapped[dict | None] = mapped_column(JSON)
    last_note: Mapped[str | None] = mapped_column(Text)
    created_by_id: Mapped[int | None] = mapped_column(Integer)
    created_by_name: Mapped[str | None] = mapped_column(String(150))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now, index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now, index=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime)


class WfAssembleRequest(Base):
    """C-90 builds a new element from assembly-stock anode/cathode, then inspection/process and a cell."""

    __tablename__ = "wf_assemble_requests"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(40), unique=True, index=True)
    seq: Mapped[int] = mapped_column(Integer, unique=True, index=True)
    status: Mapped[str] = mapped_column(String(20), index=True)  # await_assembly | await_air | await_insp_sign | await_proc_sign | await_position | completed | cancelled
    element_nr: Mapped[str | None] = mapped_column(String(50), index=True)
    element_id: Mapped[int | None] = mapped_column(Integer, index=True)
    anode_nr: Mapped[str] = mapped_column(String(50), index=True)
    cathode_nr: Mapped[str] = mapped_column(String(50), index=True)
    membrane_nr: Mapped[str | None] = mapped_column(String(50))
    membrane_type: Mapped[str | None] = mapped_column(String(100))
    anode_source: Mapped[str | None] = mapped_column(String(20))  # reusable | purchased | recoated
    cathode_source: Mapped[str | None] = mapped_column(String(20))
    assembly_date: Mapped[date | None] = mapped_column(Date)
    electrolyzer: Mapped[str | None] = mapped_column(String(50))
    position: Mapped[str | None] = mapped_column(String(20))
    # {inspection|process: {ok, result, note}}
    decisions: Mapped[dict | None] = mapped_column(JSON)
    last_note: Mapped[str | None] = mapped_column(Text)
    created_by_id: Mapped[int | None] = mapped_column(Integer)
    created_by_name: Mapped[str | None] = mapped_column(String(150))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now, index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now, index=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime)


class MembraneStock(Base):
    """Membranes bought and waiting in the store: one row per serial (qty 1) or one count lot per type."""

    __tablename__ = "membrane_stock"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    membrane_type: Mapped[str] = mapped_column(String(100), index=True)
    serial: Mapped[str | None] = mapped_column(String(50), index=True)
    quantity: Mapped[int] = mapped_column(Integer, default=1)  # left in this row
    purchase_date: Mapped[date | None] = mapped_column(Date)
    note: Mapped[str | None] = mapped_column(Text)
    created_by_name: Mapped[str | None] = mapped_column(String(150))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)


class MembraneStockMove(Base):
    """Every change of the membrane stock: purchase, manual add/remove, use by an assemble request, return."""

    __tablename__ = "membrane_stock_moves"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    kind: Mapped[str] = mapped_column(String(15), index=True)  # purchase | adjust | used
    membrane_type: Mapped[str] = mapped_column(String(100), index=True)
    serial: Mapped[str | None] = mapped_column(String(50), index=True)
    quantity: Mapped[int] = mapped_column(Integer, default=1)  # signed: + into stock, - out of stock
    move_date: Mapped[date | None] = mapped_column(Date, index=True)
    purchase_date: Mapped[date | None] = mapped_column(Date)  # of the stock row it was taken from
    element_nr: Mapped[str | None] = mapped_column(String(50), index=True)
    request_code: Mapped[str | None] = mapped_column(String(40), index=True)
    from_stock: Mapped[bool] = mapped_column(default=True)  # False: type was not tracked, nothing was subtracted
    note: Mapped[str | None] = mapped_column(Text)
    user_name: Mapped[str | None] = mapped_column(String(150))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now, index=True)


class WfSettings(Base):
    """Single row: allowed time per workflow stage ({flow: {status: hours}}) and when a deadline turns yellow."""

    __tablename__ = "wf_settings"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    sla_hours: Mapped[dict] = mapped_column(JSON, default=dict)
    warn_percent: Mapped[int] = mapped_column(Integer, default=25)
    planner_skills: Mapped[list | None] = mapped_column(JSON)  # jobs offered in the planner's Job combo
    inspection_send_limit: Mapped[int | None] = mapped_column(Integer, default=40)
    pair_repair_done: Mapped[int | None] = mapped_column(Integer, default=0)
    updated_by: Mapped[str | None] = mapped_column(String(150))
    updated_at: Mapped[datetime | None] = mapped_column(DateTime)


class WfFile(Base):
    __tablename__ = "wf_files"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    flow: Mapped[str] = mapped_column(String(10), index=True)  # coating | purchase
    record_id: Mapped[int] = mapped_column(Integer, index=True)
    package_id: Mapped[int | None] = mapped_column(Integer, index=True)
    kind: Mapped[str] = mapped_column(String(15), default="attachment")  # report | attachment
    original_name: Mapped[str] = mapped_column(String(255))
    stored_name: Mapped[str] = mapped_column(String(80))
    content_type: Mapped[str] = mapped_column(String(100))
    size_bytes: Mapped[int] = mapped_column(Integer, default=0)
    uploaded_by_name: Mapped[str | None] = mapped_column(String(150))
    uploaded_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)


class WfEvent(Base):
    """Append-only step log of a workflow record (who moved it where, with which note)."""

    __tablename__ = "wf_events"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    flow: Mapped[str] = mapped_column(String(10), index=True)
    record_id: Mapped[int] = mapped_column(Integer, index=True)
    action: Mapped[str] = mapped_column(String(30))
    from_status: Mapped[str | None] = mapped_column(String(20))
    to_status: Mapped[str | None] = mapped_column(String(20))
    actor_id: Mapped[int | None] = mapped_column(Integer)
    actor_name: Mapped[str | None] = mapped_column(String(150))
    note: Mapped[str | None] = mapped_column(Text)
    data: Mapped[dict | None] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now, index=True)


class WfNotification(Base):
    __tablename__ = "wf_notifications"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.id"), index=True)
    flow: Mapped[str] = mapped_column(String(10))
    record_id: Mapped[int] = mapped_column(Integer, index=True)
    status: Mapped[str | None] = mapped_column(String(20))
    title: Mapped[str | None] = mapped_column(String(200))
    from_name: Mapped[str | None] = mapped_column(String(150))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now, index=True)
    read_at: Mapped[datetime | None] = mapped_column(DateTime, index=True)


class WfWorkOrder(Base):
    """Cell-shop work order: who did which stage on an element, for how long, and under which skill.

    Code format: wo-{element_nr}-{seq:06d}. The six digits are one plant-wide sequence.
    """

    __tablename__ = "wf_work_orders"
    __table_args__ = (UniqueConstraint("element_nr", "seq", name="uq_wo_element_seq"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(60), unique=True, index=True)
    seq: Mapped[int] = mapped_column(Integer, index=True)
    status: Mapped[str] = mapped_column(String(20), index=True)  # open | completed | cancelled
    report_date: Mapped[date | None] = mapped_column(Date, index=True)
    element_nr: Mapped[str] = mapped_column(String(50), index=True)
    element_id: Mapped[int | None] = mapped_column(Integer, index=True)
    anode_nr: Mapped[str | None] = mapped_column(String(50), index=True)
    cathode_nr: Mapped[str | None] = mapped_column(String(50), index=True)
    membrane_nr: Mapped[str | None] = mapped_column(String(50))
    cell_request_id: Mapped[int | None] = mapped_column(Integer, index=True)
    generation_date: Mapped[date | None] = mapped_column(Date)
    install_date: Mapped[date | None] = mapped_column(Date)
    install_cell: Mapped[str | None] = mapped_column(String(40))
    pickup_date: Mapped[date | None] = mapped_column(Date)
    store_date: Mapped[date | None] = mapped_column(Date)
    disassemble_date: Mapped[date | None] = mapped_column(Date, index=True)
    remarks: Mapped[str | None] = mapped_column(Text)
    last_note: Mapped[str | None] = mapped_column(Text)
    created_by_id: Mapped[int | None] = mapped_column(Integer)
    created_by_name: Mapped[str | None] = mapped_column(String(150))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now, index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now, index=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime)


class WfWorkOrderLabor(Base):
    """One person on one stage of a work order (person code, skill, hours, quantity, notes)."""

    __tablename__ = "wf_work_order_labors"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    work_order_id: Mapped[int] = mapped_column(Integer, ForeignKey("wf_work_orders.id", ondelete="CASCADE"), index=True)
    stage: Mapped[str] = mapped_column(String(20), index=True)
    line_no: Mapped[int] = mapped_column(Integer, default=1)
    person_code: Mapped[str | None] = mapped_column(String(60))
    person_name: Mapped[str | None] = mapped_column(String(150))
    skill: Mapped[str | None] = mapped_column(String(80))
    work_hours: Mapped[float | None] = mapped_column(Float)
    work_qty: Mapped[str | None] = mapped_column(String(40))
    description: Mapped[str | None] = mapped_column(Text)
    # "job" = required jobs / man-hours tab, "actual" = who really worked (Parseh-style)
    kind: Mapped[str | None] = mapped_column(String(10), default="actual")
    data: Mapped[dict | None] = mapped_column(JSON)


class WfLaborTemplate(Base):
    """A named labour sheet the planner loads onto one work-order stage."""

    __tablename__ = "wf_labor_templates"
    __table_args__ = (UniqueConstraint("stage", "title", name="uq_labor_template_stage_title"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    stage: Mapped[str] = mapped_column(String(20), index=True)
    title: Mapped[str] = mapped_column(String(120))
    lines: Mapped[list | None] = mapped_column(JSON)
    updated_by: Mapped[str | None] = mapped_column(String(150))
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)


class WfPlannerPerson(Base):
    """Cell-shop roster: person code under a job/skill, used to complete planner labor rows."""

    __tablename__ = "wf_planner_people"
    __table_args__ = (UniqueConstraint("person_code", "skill", name="uq_planner_person_skill"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    person_code: Mapped[str] = mapped_column(String(60), index=True)
    person_name: Mapped[str | None] = mapped_column(String(150))
    skill: Mapped[str] = mapped_column(String(80), index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)
