"""
Phase 5 (ONB-06): Payroll's check of a new employee's pay, bank and IDs. Registered before routers/payroll.py.

  GET  /payroll/new-hires?status=pending&employee_id=   the checks (pay and bank masked by the viewer's access)
  POST /payroll/new-hires/{id}/reveal                   {fields}  the full ID and account numbers, logged
  GET  /payroll/new-hires/of/{employee_id}              a person's latest check, for their profile (no details)
  GET  /payroll/new-hires/settings                      the companies where it is on
  PUT  /payroll/new-hires/settings                      {entity_ids} (full HR; two pay HR people per company)
  POST /payroll/new-hires/{id}/approve                  {note}  (pay HR with the approve right; not a maker)
  POST /payroll/new-hires/{id}/return                   {reason}
  POST /payroll/new-hires/{id}/resubmit                 HR fixed the details
  POST /payroll/new-hires/approve-many                  {ids}  (an import's rows)
"""
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import require_admin, require_full_hr, require_pay_hr
from app.models.employee import Employee
from app.models.payroll_check import PayrollCheck
from app.services import payroll_checks as svc

router = APIRouter(prefix="/payroll/new-hires", tags=["Payroll checks"])


class NoteIn(BaseModel):
    note: Optional[str] = Field(None, max_length=500)


class ReasonIn(BaseModel):
    reason: str = Field(..., max_length=500)


class ManyIn(BaseModel):
    ids: list[int] = Field(..., min_length=1, max_length=500)


class RevealIn(BaseModel):
    fields: list[str] = Field(..., min_length=1, max_length=4)


class SettingsIn(BaseModel):
    entity_ids: list[int] = Field(default_factory=list, max_length=200)


def _check(db: Session, cid: int) -> PayrollCheck:
    c = db.get(PayrollCheck, cid)
    if c is None or db.query(Employee.id).filter(Employee.id == c.employee_id).first() is None:
        raise HTTPException(404, "Check not found")
    return c


@router.get("")
def listing(status: Optional[str] = "pending", employee_id: Optional[int] = None, db: Session = Depends(get_db),
            current_user: Employee = Depends(require_pay_hr)):
    if status not in (None, "", "pending", "returned", "approved"):
        raise HTTPException(422, [{"loc": ["query", "status"], "msg": "pending, returned or approved",
                                   "type": "value_error"}])
    return svc.listing(db, current_user, status or None, employee_id)


@router.get("/settings")
def get_settings(db: Session = Depends(get_db), _: Employee = Depends(require_pay_hr)):
    return svc.settings_view(db)


@router.put("/settings")
def put_settings(payload: SettingsIn, request: Request, db: Session = Depends(get_db),
                 current_user: Employee = Depends(require_full_hr)):
    return svc.save_settings(db, current_user, payload.entity_ids, request)


@router.get("/of/{employee_id}")
def of_person(employee_id: int, db: Session = Depends(get_db), _: Employee = Depends(require_admin)):
    if db.query(Employee.id).filter(Employee.id == employee_id).first() is None:
        raise HTTPException(404, "Employee not found")
    return svc.status_of(db, employee_id)


@router.post("/approve-many")
def approve_many(payload: ManyIn, request: Request, db: Session = Depends(get_db),
                 current_user: Employee = Depends(require_pay_hr)):
    return svc.approve_many(db, current_user, payload.ids, request)


@router.post("/{cid}/approve")
def approve(cid: int, payload: NoteIn, request: Request, db: Session = Depends(get_db),
            current_user: Employee = Depends(require_pay_hr)):
    return svc.view(db, svc.approve(db, current_user, _check(db, cid), payload.note, request), current_user)


@router.post("/{cid}/return")
def return_(cid: int, payload: ReasonIn, request: Request, db: Session = Depends(get_db),
            current_user: Employee = Depends(require_pay_hr)):
    return svc.view(db, svc.return_(db, current_user, _check(db, cid), payload.reason, request), current_user)


@router.post("/{cid}/resubmit")
def resubmit(cid: int, request: Request, db: Session = Depends(get_db),
             current_user: Employee = Depends(require_admin)):
    return svc.view(db, svc.resubmit(db, current_user, _check(db, cid), request), current_user)


@router.post("/{cid}/reveal")
def reveal(cid: int, payload: RevealIn, request: Request, db: Session = Depends(get_db),
           current_user: Employee = Depends(require_pay_hr)):
    """The full PAN, UAN, account or IBAN of one new hire (masked in the list, as everywhere); each Show is logged."""
    return svc.reveal(db, current_user, _check(db, cid), payload.fields, request=request)
