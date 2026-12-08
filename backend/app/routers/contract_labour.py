"""Roadmap 36 A-B: contract labour, for HR (the compliance area).

  GET  /contract-labour/overview                     contractors (licence, headcount, 12-month peak) and sites
  PUT  /contract-labour/sites/{id}                   a site's principal employer registration and rules (osh / clra)
  GET  /contract-labour/work-orders?agency_id        work orders; POST to add, PUT /{id} to change or close
  GET  /contract-labour/workers?agency_id&work_order_id&include_left    the register, with what is missing
  PUT  /contract-labour/workers/{employee_id}        a worker's register fields
  GET  /contract-labour/workers/{employee_id}/card.pdf?lang          the employment card
  GET  /contract-labour/workers/{employee_id}/certificate.pdf?lang   the service certificate (after they leave)
  GET  /contract-labour/workers/template.xlsx;  POST /contract-labour/workers/import   the contractor's sheet
  GET  /contract-labour/parity                       paid less or working longer than regular staff in the same job
  GET  /contract-labour/alerts?all;  POST /alerts/check;  POST /alerts/{id}/seen
  GET  /contract-labour/me;  GET /contract-labour/me/card.pdf?lang  the worker's own card
"""
from typing import Any, Optional

from fastapi import APIRouter, Depends, File, HTTPException, Query, Request, Response, UploadFile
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


def _file(data: bytes, name: str, kind: str = "application/pdf") -> Response:
    return Response(content=data, media_type=kind, headers={"Content-Disposition": f'attachment; filename="{name}"'})


@router.get("/overview")
def overview(db: Session = Depends(get_db), _: Employee = Depends(require_admin)):
    return svc.overview(db)


@router.put("/sites/{site_id}")
def save_site(site_id: int, body: dict[str, Any], request: Request, db: Session = Depends(get_db),
              user: Employee = Depends(require_admin)):
    loc = db.get(Location, site_id)
    if loc is None:
        raise HTTPException(404, "Site not found")
    svc.save_site(db, loc, body)
    log_action(db, "contract_site_changed", user.id, {"id": loc.id, "fields": sorted(body)[:5]}, request=request,
               resource_type="location", resource_id=loc.id)
    return {"id": loc.id, "pe_registration_no": loc.pe_registration_no, "labour_rules": svc.rules_of(loc)}


@router.get("/work-orders")
def list_orders(agency_id: Optional[int] = None, db: Session = Depends(get_db), _: Employee = Depends(require_admin)):
    return {"rows": svc.orders(db, agency_id)}


@router.post("/work-orders", status_code=201)
def add_order(body: dict[str, Any], request: Request, db: Session = Depends(get_db),
              user: Employee = Depends(require_admin)):
    o = svc.save_order(db, user, body)
    log_action(db, "contract_order_added", user.id, {"id": o.id, "number": o.number, "agency_id": o.agency_id},
               request=request, resource_type="contract_work_order", resource_id=o.id)
    return svc.order_view(o)


@router.put("/work-orders/{order_id}")
def change_order(order_id: int, body: dict[str, Any], request: Request, db: Session = Depends(get_db),
                 user: Employee = Depends(require_admin)):
    o = db.get(ContractWorkOrder, order_id)
    if o is None:
        raise HTTPException(404, "Work order not found")
    svc.save_order(db, user, body, o)
    log_action(db, "contract_order_changed", user.id, {"id": o.id, "fields": sorted(body)[:12]}, request=request,
               resource_type="contract_work_order", resource_id=o.id)
    return svc.order_view(o)


@router.get("/workers")
def list_workers(agency_id: Optional[int] = None, work_order_id: Optional[int] = None, include_left: bool = False,
                 db: Session = Depends(get_db), _: Employee = Depends(require_admin)):
    return {"rows": svc.workers(db, agency_id, work_order_id, include_left)}


@router.get("/workers/template.xlsx")
def workers_template(_: Employee = Depends(require_admin)):
    return _file(svc.template(), "contract_workers_template.xlsx", XLSX)


@router.post("/workers/import")
async def import_workers(request: Request, file: UploadFile = File(...), agency_id: Optional[int] = Query(None),
                         db: Session = Depends(get_db), user: Employee = Depends(require_admin)):
    data = await file.read()
    if len(data) > 5 * 1024 * 1024:
        raise HTTPException(400, "The sheet must be under 5 MB")
    out = svc.import_workers(db, user, data, agency_id)
    log_action(db, "contract_workers_imported", user.id, {"updated": out["updated"], "errors": len(out["errors"])},
               request=request, resource_type="contract_worker")
    return out


@router.put("/workers/{employee_id}")
def save_worker(employee_id: int, body: dict[str, Any], request: Request, db: Session = Depends(get_db),
                user: Employee = Depends(require_admin)):
    emp = svc.contract_employee(db, employee_id)
    out = svc.save_worker(db, user, emp, body)
    log_action(db, "contract_worker_changed", user.id, {"employee_id": emp.id, "fields": sorted(body)[:12]},
               request=request, resource_type="contract_worker", resource_id=emp.id)
    return out


@router.get("/workers/{employee_id}/card.pdf")
def worker_card(employee_id: int, lang: str = "en", db: Session = Depends(get_db),
                _: Employee = Depends(require_admin)):
    emp = svc.contract_employee(db, employee_id)
    return _file(svc.card_pdf(db, emp, lang), f"employment-card-{emp.employee_code or emp.id}.pdf")


@router.get("/workers/{employee_id}/certificate.pdf")
def worker_certificate(employee_id: int, request: Request, lang: str = "en", db: Session = Depends(get_db),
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
    out = svc.daily_check(db)
    log_action(db, "contract_alerts_checked", user.id, out, request=request, resource_type="contract_alert")
    return out


@router.post("/alerts/{alert_id}/seen")
def seen(alert_id: int, request: Request, db: Session = Depends(get_db), user: Employee = Depends(require_admin)):
    from datetime import datetime
    a = db.get(ContractAlert, alert_id)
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
