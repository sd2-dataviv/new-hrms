"""Roadmap 36 A-B: contract labour, for HR (the compliance area).

  GET  /contract-labour/overview                     contractors (licence, headcount, 12-month peak) and sites
  PUT  /contract-labour/sites/{id}                   a site's principal employer registration and rules (osh / clra)
  GET  /contract-labour/work-orders?agency_id&q      work orders; POST to add, PUT /{id} to change or close
  GET  /contract-labour/workers?agency_id&work_order_id&include_left&q&limit&offset  the register, with what is
                                                     missing (q: name, code, Aadhaar last 4 or UAN); rows and total
  PUT  /contract-labour/workers/{employee_id}        a worker's register fields
  GET  /contract-labour/workers/{employee_id}/card.pdf?lang          the employment card
  GET  /contract-labour/workers/{employee_id}/certificate.pdf?lang   the service certificate (after they leave)
  GET  /contract-labour/workers/template.xlsx;  POST /contract-labour/workers/import   the contractor's sheet
  GET  /contract-labour/parity                       paid less or working longer than regular staff in the same job
  GET  /contract-labour/alerts?all;  POST /alerts/check;  POST /alerts/{id}/seen
  GET  /contract-labour/me;  GET /contract-labour/me/card.pdf?lang  the worker's own card
"""
from typing import Annotated, Any, Optional

from fastapi import APIRouter, Depends, File, Header, HTTPException, Path, Query, Request, Response, UploadFile
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import get_current_user, require_admin
from app.models.contract_labour import ContractAlert, ContractWorkOrder
from app.models.employee import Employee
from app.models.location import Location
from app.services import contract_labour as svc
from app.services.audit_service import log_action

router = APIRouter(prefix="/contract-labour", tags=["Contract labour"])

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
MAX_ID = 2_147_483_647
IdPath = Annotated[int, Path(ge=1, le=MAX_ID)]
SHEET_MAX = 5 * 1024 * 1024


def _file(data: bytes, name: str, kind: str = "application/pdf") -> Response:
    return Response(content=data, media_type=kind, headers={"Content-Disposition": f'attachment; filename="{name}"'})


@router.get("/overview")
def overview(db: Session = Depends(get_db), _: Employee = Depends(require_admin)):
    return svc.overview(db)


@router.put("/sites/{site_id}")
def save_site(body: dict[str, Any], request: Request, site_id: IdPath, db: Session = Depends(get_db),
              user: Employee = Depends(require_admin)):
    loc = db.query(Location).filter(Location.id == site_id).first()
    if loc is None:
        raise HTTPException(404, "Site not found")
    svc.save_site(db, loc, body)
    log_action(db, "contract_site_changed", user.id, {"id": loc.id, "fields": sorted(body)[:5]}, request=request,
               resource_type="location", resource_id=loc.id)
    return {"id": loc.id, "pe_registration_no": loc.pe_registration_no, "labour_rules": svc.rules_of(loc)}


@router.get("/work-orders")
def list_orders(agency_id: Optional[int] = Query(None, ge=1, le=MAX_ID), q: Optional[str] = Query(None, max_length=100),
                db: Session = Depends(get_db), _: Employee = Depends(require_admin)):
    return {"rows": svc.orders(db, agency_id, q)}


@router.post("/work-orders", status_code=201)
def add_order(body: dict[str, Any], request: Request, db: Session = Depends(get_db),
              user: Employee = Depends(require_admin)):
    o = svc.save_order(db, user, body)
    log_action(db, "contract_order_added", user.id, {"id": o.id, "number": o.number, "agency_id": o.agency_id},
               request=request, resource_type="contract_work_order", resource_id=o.id)
    return svc.order_view(o)


@router.put("/work-orders/{order_id}")
def change_order(body: dict[str, Any], request: Request, order_id: IdPath,
                 if_match: Optional[str] = Header(None, alias="If-Match"), db: Session = Depends(get_db),
                 user: Employee = Depends(require_admin)):
    o = db.query(ContractWorkOrder).filter(ContractWorkOrder.id == order_id).first()       # in the HR's scope
    if o is None:
        raise HTTPException(404, "Work order not found")
    svc.check_version(o, if_match, f"Work order {o.number}")
    svc.save_order(db, user, body, o)
    log_action(db, "contract_order_changed", user.id, {"id": o.id, "fields": sorted(body)[:12]}, request=request,
               resource_type="contract_work_order", resource_id=o.id)
    return svc.order_view(o)


@router.get("/workers")
def list_workers(agency_id: Optional[int] = Query(None, ge=1, le=MAX_ID),
                 work_order_id: Optional[int] = Query(None, ge=1, le=MAX_ID), include_left: bool = False,
                 q: Optional[str] = Query(None, max_length=100), limit: int = Query(500, ge=1, le=2000),
                 offset: int = Query(0, ge=0, le=1_000_000), db: Session = Depends(get_db),
                 _: Employee = Depends(require_admin)):
    rows = svc.workers(db, agency_id, work_order_id, include_left, q, limit=limit, offset=offset)
    total = (offset + len(rows) if len(rows) < limit and (rows or not offset)
             else svc.workers_count(db, agency_id, work_order_id, include_left, q))
    return {"rows": rows, "total": total, "limit": limit, "offset": offset}


@router.get("/workers/template.xlsx")
def workers_template(_: Employee = Depends(require_admin)):
    return _file(svc.template(), "contract_workers_template.xlsx", XLSX)


@router.post("/workers/import")
async def import_workers(request: Request, file: UploadFile = File(...),
                         agency_id: Optional[int] = Query(None, ge=1, le=MAX_ID),
                         db: Session = Depends(get_db), user: Employee = Depends(require_admin)):
    data = await file.read(SHEET_MAX + 1)
    if len(data) > SHEET_MAX:
        raise HTTPException(400, "The sheet must be under 5 MB")
    out = svc.import_workers(db, user, data, agency_id)
    log_action(db, "contract_workers_imported", user.id, {"updated": out["updated"], "errors": len(out["errors"])},
               request=request, resource_type="contract_worker")
    return out


@router.put("/workers/{employee_id}")
def save_worker(body: dict[str, Any], request: Request, employee_id: IdPath,
                if_match: Optional[str] = Header(None, alias="If-Match"), db: Session = Depends(get_db),
                user: Employee = Depends(require_admin)):
    emp = svc.contract_employee(db, employee_id)
    svc.check_version(svc._row(db, emp), if_match, f"{emp.name}'s register")
    out = svc.save_worker(db, user, emp, body)
    log_action(db, "contract_worker_changed", user.id, {"employee_id": emp.id, "fields": sorted(body)[:12]},
               request=request, resource_type="contract_worker", resource_id=emp.id)
    return out


@router.get("/workers/{employee_id}/card.pdf")
def worker_card(employee_id: IdPath, lang: str = "en", db: Session = Depends(get_db),
                _: Employee = Depends(require_admin)):
    emp = svc.contract_employee(db, employee_id)
    return _file(svc.card_pdf(db, emp, lang), f"employment-card-{emp.employee_code or emp.id}.pdf")


@router.get("/workers/{employee_id}/certificate.pdf")
def worker_certificate(request: Request, employee_id: IdPath, lang: str = "en", db: Session = Depends(get_db),
                       user: Employee = Depends(require_admin)):
    emp = svc.contract_employee(db, employee_id)
    data = svc.certificate_pdf(db, emp, lang)
    log_action(db, "contract_certificate_issued", user.id, {"employee_id": emp.id}, request=request,
               resource_type="contract_worker", resource_id=emp.id)
    return _file(data, f"service-certificate-{emp.employee_code or emp.id}.pdf")


@router.get("/parity")
def parity(db: Session = Depends(get_db), _: Employee = Depends(require_admin)):
    return {"rows": svc.parity(db)}


@router.get("/alerts")
def list_alerts(all: bool = False, db: Session = Depends(get_db), _: Employee = Depends(require_admin)):
    return {"rows": svc.alerts(db, open_only=not all)}


@router.post("/alerts/check")
def check_now(request: Request, db: Session = Depends(get_db), user: Employee = Depends(require_admin)):
    # the check covers every entity; the answer counts only the alerts this HR can see
    before = {i for (i,) in db.query(ContractAlert.id).filter(ContractAlert.resolved_at.is_(None))}
    svc.daily_check(db)
    open_now = {i for (i,) in db.query(ContractAlert.id).filter(ContractAlert.resolved_at.is_(None))}
    out = {"open": len(open_now), "resolved": len(before - open_now)}
    log_action(db, "contract_alerts_checked", user.id, out, request=request, resource_type="contract_alert")
    return out


@router.post("/alerts/{alert_id}/seen")
def seen(request: Request, alert_id: IdPath, db: Session = Depends(get_db), user: Employee = Depends(require_admin)):
    from datetime import datetime
    a = db.query(ContractAlert).filter(ContractAlert.id == alert_id).first()
    if a is None:
        raise HTTPException(404, "Alert not found")
    if a.kind not in svc.EVENT_KINDS:
        raise HTTPException(409, "This alert clears by itself once the cause is fixed")
    a.resolved_at = a.resolved_at or datetime.utcnow()
    db.commit()
    log_action(db, "contract_alert_seen", user.id, {"id": a.id, "kind": a.kind}, request=request,
               resource_type="contract_alert", resource_id=a.id)
    return svc.alert_view(a)


@router.get("/me")
def me(db: Session = Depends(get_db), user: Employee = Depends(get_current_user)):
    if not user.agency_id:
        return {"contract_worker": False}
    return {"contract_worker": True, "agency": user.agency.name if user.agency else None}


@router.get("/me/card.pdf")
def my_card(lang: Optional[str] = None, db: Session = Depends(get_db), user: Employee = Depends(get_current_user)):
    if not user.agency_id:
        raise HTTPException(404, "You are not a contract worker")
    return _file(svc.card_pdf(db, user, lang or user.language or "en"), "employment-card.pdf")
