from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from .. import models, schemas
from ..crud import build_crud_router
from ..database import get_db
from ..relations_sync import multi_hook
from ..export_utils import build_export_meta
from ..inspection_complete import missing_inspection_labels
from ..inspection_pdf import inspection_form_xlsx, inspection_pdf_response

_serial_links = multi_hook(
    ("anode", "anode_nr"),
    ("cathode", "cathode_nr"),
    ("membrane", "membrane_nr"),
    ("anode", "electrode_nr_anode"),
    ("cathode", "electrode_nr_cathode"),
)


def _after_save(db: Session, obj: models.InspectionReport) -> None:
    from .workflow import inspection_report_saved

    _serial_links(db, obj)
    inspection_report_saved(db, obj)


def _require_filled(obj: models.InspectionReport) -> None:
    missing = missing_inspection_labels(obj)
    if missing:
        raise HTTPException(
            status_code=422,
            detail="Enter the inspection date before saving.",
        )


router = build_crud_router(
    model=models.InspectionReport,
    read_schema=schemas.InspectionReportRead,
    write_schema=schemas.InspectionReportBase,
    prefix="/inspections",
    tags=["inspections"],
    search_fields=["element_nr", "inspector_name", "anode_nr", "cathode_nr", "membrane_nr", "client", "electrolyzer"],
    default_order="inspection_date",
    prepare=_require_filled,
    after_save=_after_save,
    list_defer=["sign_insp_image", "sign_maint_image", "sign_proc_image"],
)

grids_router = APIRouter(prefix="/inspections/{inspection_id}/grids", tags=["inspections"])

GRID_TYPES = {"anode_half", "cathode_half", "membrane_as", "membrane_ks", "membrane_lt"}


def _drop_route(app_router: APIRouter, path_suffix: str, method: str = "GET") -> None:
    kept = []
    for route in app_router.routes:
        path = getattr(route, "path", "")
        methods = getattr(route, "methods", set()) or set()
        if path.endswith(path_suffix) and method in methods:
            continue
        kept.append(route)
    app_router.routes[:] = kept


def _grid_key(inspection: models.InspectionReport) -> str:
    """Maps belong to the element. A form saved with only a date keeps its own map."""
    key = (inspection.element_nr or "").strip()
    return key or f"inspection:{inspection.id}"


def _grids_for(db: Session, inspection: models.InspectionReport):
    return db.query(models.InspectionHalfshellGrid).filter(models.InspectionHalfshellGrid.element_nr == _grid_key(inspection))


def _grids_map(db: Session, inspection: models.InspectionReport) -> dict[str, dict]:
    rows = _grids_for(db, inspection).all()
    return {row.grid_type: (row.grid_data or {}) for row in rows}


def _pack(db: Session, items: list[models.InspectionReport]):
    return [(item, _grids_map(db, item)) for item in items]


_drop_route(router, "/export.pdf")
_drop_route(router, "/export.xlsx")

_XLSX_SKIP = {"sign_insp_image", "sign_maint_image", "sign_proc_image"}
_INSPECTION_EXPORT_FIELDS = [name for name in schemas.InspectionReportRead.model_fields if name not in _XLSX_SKIP]


@router.get("/export.meta", include_in_schema=False)
def export_inspection_meta():
    return build_export_meta(_INSPECTION_EXPORT_FIELDS)


@router.get("/export.xlsx", include_in_schema=False)
def export_inspection_xlsx(
    id: int | None = Query(default=None),
    db: Session = Depends(get_db),
):
    if id is None:
        raise HTTPException(status_code=400, detail="Open one inspection form, then export that form")
    item = db.query(models.InspectionReport).filter(models.InspectionReport.id == id).first()
    if not item:
        raise HTTPException(status_code=404, detail="Inspection not found")
    return inspection_form_xlsx(item, _grids_map(db, item))


@router.get("/export.pdf", include_in_schema=False)
def export_inspection_forms_pdf(
    id: int | None = Query(default=None),
    db: Session = Depends(get_db),
):
    if id is None:
        raise HTTPException(status_code=400, detail="Open one inspection form, then export that form")
    item = db.query(models.InspectionReport).filter(models.InspectionReport.id == id).first()
    if not item:
        raise HTTPException(status_code=404, detail="Inspection not found")
    return inspection_pdf_response(_pack(db, [item]), f"inspection-{item.element_nr or item.id}.pdf")


@router.get("/{item_id}/sheet.pdf", include_in_schema=False)
def export_one_inspection_pdf(item_id: int, db: Session = Depends(get_db)):
    item = db.query(models.InspectionReport).filter(models.InspectionReport.id == item_id).first()
    if not item:
        raise HTTPException(status_code=404, detail="Inspection not found")
    return inspection_pdf_response(_pack(db, [item]), f"inspection-{item.element_nr or item.id}.pdf")


@grids_router.get("", response_model=list[schemas.InspectionHalfshellGridRead])
def list_grids(inspection_id: int, db: Session = Depends(get_db)):
    inspection = db.query(models.InspectionReport).filter(models.InspectionReport.id == inspection_id).first()
    if not inspection:
        raise HTTPException(status_code=404, detail="Inspection not found")
    return _grids_for(db, inspection).all()


@grids_router.put("/{grid_type}", response_model=schemas.InspectionHalfshellGridRead)
def upsert_grid(inspection_id: int, grid_type: str, payload: dict, db: Session = Depends(get_db)):
    if grid_type not in GRID_TYPES:
        raise HTTPException(status_code=400, detail=f"grid_type must be one of {sorted(GRID_TYPES)}")
    inspection = db.query(models.InspectionReport).filter(models.InspectionReport.id == inspection_id).first()
    if not inspection:
        raise HTTPException(status_code=404, detail="Inspection not found")
    grid = _grids_for(db, inspection).filter(models.InspectionHalfshellGrid.grid_type == grid_type).first()
    if not grid:
        grid = models.InspectionHalfshellGrid(element_nr=_grid_key(inspection), grid_type=grid_type, grid_data={})
        db.add(grid)
    grid.grid_data = payload
    db.commit()
    db.refresh(grid)
    return grid


def _prefer_static_exports() -> None:
    preferred = []
    rest = []
    for route in router.routes:
        path = getattr(route, "path", "")
        if path.endswith("/export.pdf") or path.endswith("/export.xlsx") or path.endswith("/sheet.pdf"):
            preferred.append(route)
        else:
            rest.append(route)
    router.routes[:] = preferred + rest


_prefer_static_exports()
