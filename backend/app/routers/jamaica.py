"""
§79 (Phase 13): Jamaica's employer returns for Payroll HR (services/jamaica_returns.py).

  GET  /jamaica/entities                                the Jamaican companies this viewer sees
  GET  /jamaica/s01?entity_id&year&month                the monthly return (TRN and NIS masked as on every screen)
  GET  /jamaica/s01/file?entity_id&year&month&format    xlsx / csv with the full numbers (audited)
  GET  /jamaica/s02?entity_id&year                      the year's totals per person
  GET  /jamaica/s02/file?entity_id&year&format          xlsx / csv (audited)
  POST /jamaica/p24?entity_id&year                      a P24 per person, published to their documents (audited)
  GET  /jamaica/p24/{employee_id}?year                  one P24 as a PDF, for HR to check (audited)

Filing stays on TAJ e-Services (no public API): the files are uploaded or keyed in by hand.
"""
import calendar
from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import require_pay_hr
from app.core.errors import AppError
from app.models.employee import Employee
from app.models.org import LegalEntity
from app.services import excel, jamaica_payroll, jamaica_returns as svc, org_scope
from app.services import field_security as fs
from app.services.audit_service import log_action

router = APIRouter(prefix="/jamaica", tags=["Jamaica returns"])
Year = Annotated[int, Query(ge=2000, le=2100)]
Month = Annotated[int, Query(ge=1, le=12)]
Format = Annotated[Literal["xlsx", "csv"], Query(alias="format")]


def _entity(db: Session, entity_id: int) -> LegalEntity:
    seen = org_scope.visible_entity_ids(db)
    if seen is not None and entity_id not in seen:
        raise HTTPException(403, "That company is outside the ones you manage.")
    ent = db.query(LegalEntity).filter(LegalEntity.id == entity_id).first()
    if ent is None:
        raise HTTPException(404, "Entity not found")
    if not jamaica_payroll.is_jamaica(ent):
        raise HTTPException(400, f"{ent.name} is not a Jamaican entity")
    return ent


def _masked(report: dict, viewer: Employee) -> dict:
    rows = [{**x, **fs.mask_ids(viewer, x["employee_id"], {"trn": x["trn"], "nis_number": x["nis_number"]})}
            for x in report["rows"]]
    return {**report, "rows": rows}


def _file(report: dict, fmt: str, base: str, title: str) -> Response:
    if not report["rows"]:
        raise AppError(409, "No final payroll for this period yet. Finalise it on Payroll, then download the file.",
                       code="nothing_to_file")
    if fmt == "csv":
        return Response(svc.csv_bytes(report), media_type="text/csv; charset=utf-8",
                        headers={"Content-Disposition": f'attachment; filename="{base}.csv"'})
    return Response(svc.xlsx_bytes(report, title), media_type=excel.XLSX,
                    headers={"Content-Disposition": f'attachment; filename="{base}.xlsx"'})


@router.get("/entities")
def entities(db: Session = Depends(get_db), _: Employee = Depends(require_pay_hr)):
    q = db.query(LegalEntity).filter(LegalEntity.is_active == True,  # noqa: E712
                                     LegalEntity.payroll_pack == jamaica_payroll.PACK)
    return [{"id": e.id, "name": e.name} for e in q.order_by(LegalEntity.name)]


@router.get("/s01")
def s01(entity_id: int, year: Year, month: Month, db: Session = Depends(get_db),
        current_user: Employee = Depends(require_pay_hr)):
    return _masked(svc.s01(db, _entity(db, entity_id), year, month), current_user)


@router.get("/s01/file")
def s01_file(request: Request, entity_id: int, year: Year, month: Month,
             fmt: Format = "xlsx", db: Session = Depends(get_db),
             current_user: Employee = Depends(require_pay_hr)):
    ent = _entity(db, entity_id)
    report = svc.s01(db, ent, year, month)
    out = _file(report, fmt, f"S01_{year}_{month:02d}_{ent.id}", f"S01 {calendar.month_abbr[month]} {year}")
    log_action(db, "statutory_file_downloaded", current_user.id,
               {"file": "s01", "format": fmt, "entity_id": ent.id, "year": year, "month": month,
                "people": len(report["rows"]), "missing": len(report["missing"])},
               request=request, resource_type="compliance")
    return out


@router.get("/s02")
def s02(entity_id: int, year: Year, db: Session = Depends(get_db),
        current_user: Employee = Depends(require_pay_hr)):
    return _masked(svc.s02(db, _entity(db, entity_id), year), current_user)


@router.get("/s02/file")
def s02_file(request: Request, entity_id: int, year: Year, fmt: Format = "xlsx",
             db: Session = Depends(get_db), current_user: Employee = Depends(require_pay_hr)):
    ent = _entity(db, entity_id)
    report = svc.s02(db, ent, year)
    out = _file(report, fmt, f"S02_{year}_{ent.id}", f"S02 {year}")
    log_action(db, "statutory_file_downloaded", current_user.id,
               {"file": "s02", "format": fmt, "entity_id": ent.id, "year": year, "people": len(report["rows"]),
                "missing": len(report["missing"])}, request=request, resource_type="compliance")
    return out


@router.post("/p24")
def make_p24(request: Request, entity_id: int, year: Year, db: Session = Depends(get_db),
             current_user: Employee = Depends(require_pay_hr)):
    if year > date.today().year:
        raise HTTPException(422, "That year has not started")
    ent = _entity(db, entity_id)
    out = svc.make_p24s(db, ent, year, current_user)
    log_action(db, "jamaica_p24_made", current_user.id,
               {"entity_id": ent.id, "year": year, "made": out["made"], "document_ids": out["document_ids"],
                "skipped": [x["employee_id"] for x in out["skipped"]]}, request=request, resource_type="compliance")
    return {"made": out["made"], "skipped": out["skipped"]}


@router.get("/p24/{employee_id}")
def p24_preview(employee_id: int, request: Request, year: Year, db: Session = Depends(get_db),
                current_user: Employee = Depends(require_pay_hr)):
    emp = db.query(Employee).filter(Employee.id == employee_id).first()       # scoped HR: their people only
    if emp is None:
        raise HTTPException(404, "Employee not found")
    ent = org_scope.entity_of(db, emp)
    if not jamaica_payroll.is_jamaica(ent):
        raise HTTPException(400, f"{emp.name} is not at a Jamaican entity")
    ent = _entity(db, ent.id)
    found = svc.p24_for(db, ent, emp, year)
    if found is None:
        raise HTTPException(404, f"No final pay for {emp.name} in {year}")
    _, pdf = svc.p24_pdf(ent, emp, found[0], found[1], year, current_user.name)
    log_action(db, "jamaica_p24_viewed", current_user.id, {"employee_id": emp.id, "entity_id": ent.id, "year": year},
               request=request, resource_type="employee", resource_id=emp.id)
    return Response(pdf, media_type="application/pdf",
                    headers={"Content-Disposition": f'inline; filename="P24_{year}_{emp.id}.pdf"'})
