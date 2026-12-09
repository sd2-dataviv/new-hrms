"""
Roadmap 26 D: salary structures, the CTC calculator and each person's structure (India). Pay HR only, except
a person reading their own.

  GET  /salary/catalogue                        the lines "Add a line" offers and how each amount can be set
  GET  /salary/structures?include_inactive=     the templates (the three starters are made on first use)
  POST /salary/structures                       {name, entity_id, description, components}
  PUT  /salary/structures/{id}                  the same fields, and is_active
  POST /salary/calculator                       {structure_id | components, ctc_annual | gross, entity_id, state,
                                                 regime, overrides} -> lines, CTC, take-home (nothing saved)
  GET  /salary/employees/{id}                   their structure, breakup, take-home and history (or today's rule)
  PUT  /salary/employees/{id}/structure         {structure_id | null, from_month "YYYY-MM", ctc_annual, overrides, note}
  POST /salary/employees/{id}/ctc               {ctc_annual, effective_date, reason} -> a pay change in Job changes
  GET  /salary/me                               the person's own
"""
from datetime import date
from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, Header, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import ensure_hr_area, ensure_self_or_admin, get_current_user, require_pay_hr
from app.models.employee import Employee
from app.models.salary import SalaryStructure
from app.services import salary_structure as svc

router = APIRouter(prefix="/salary", tags=["Salary structures"])

CALC_LABELS = {"fixed": "Fixed amount", "pct_ctc": "% of CTC", "pct_basic": "% of Basic", "pct_wages": "% of wages (Basic + DA)",
               "balance": "Balance (what is left of the gross)", "statutory": "Worked out from the rules"}


class StructureIn(BaseModel):
    name: Optional[str] = Field(None, max_length=80)
    entity_id: Optional[int] = None
    description: Optional[str] = Field(None, max_length=300)
    components: Optional[list[dict[str, Any]]] = None
    is_active: Optional[bool] = None


class CalculatorIn(BaseModel):
    structure_id: Optional[int] = None
    components: Optional[list[dict[str, Any]]] = None
    ctc_annual: Optional[float] = None
    gross: Optional[float] = None
    entity_id: Optional[int] = None
    state: Optional[str] = Field(None, max_length=60)
    regime: Optional[str] = Field("new", max_length=3)
    overrides: Optional[dict[str, Any]] = None


class AssignIn(BaseModel):
    structure_id: Optional[int] = None
    from_month: str = Field(..., pattern=r"^\d{4}-\d{2}$")
    ctc_annual: Optional[float] = None
    overrides: Optional[dict[str, Any]] = None
    note: Optional[str] = Field(None, max_length=300)


class CtcIn(BaseModel):
    ctc_annual: Optional[float] = None
    effective_date: Optional[date] = None
    reason: Optional[str] = Field(None, max_length=500)


def _person(db: Session, employee_id: int) -> Employee:
    emp = db.get(Employee, employee_id)
    if emp is None:
        raise HTTPException(404, "Employee not found")
    return emp


@router.get("/catalogue")
def catalogue(current_user: Employee = Depends(require_pay_hr)):
    return {"lines": [{"code": k, **v} for k, v in svc.CATALOGUE.items()], "calcs": CALC_LABELS,
            "statutory": svc.STATUTORY}


@router.get("/structures")
def list_structures(include_inactive: bool = False, db: Session = Depends(get_db),
                    current_user: Employee = Depends(require_pay_hr)):
    return svc.structures(db, include_inactive)


@router.post("/structures", status_code=201)
def create_structure(payload: StructureIn, request: Request, db: Session = Depends(get_db),
                     current_user: Employee = Depends(require_pay_hr)):
    s = svc.save_structure(db, current_user, payload.model_dump(), None, request)
    return svc.structure_view(s)


@router.put("/structures/{sid}")
def update_structure(sid: int, payload: StructureIn, request: Request, db: Session = Depends(get_db),
                     if_match: Optional[str] = Header(None, alias="If-Match"),
                     current_user: Employee = Depends(require_pay_hr)):
    s = svc.structure_for(db, sid, change=True)
    if isinstance(if_match, str) and s.updated_at and if_match.strip('"') != s.updated_at.isoformat():
        from app.core.errors import AppError
        raise AppError(412, f"{s.name} was changed by someone else after you opened it. Reload and try again.",
                       code="edit_conflict")
    s = svc.save_structure(db, current_user, payload.model_dump(exclude_unset=True), s, request)
    return svc.structure_view(s, svc.used_counts(db).get(s.id))


@router.post("/calculator")
def calculator(payload: CalculatorIn, db: Session = Depends(get_db), current_user: Employee = Depends(require_pay_hr)):
    return svc.calculator(db, payload.model_dump())


@router.get("/me")
def mine(db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    return svc.employee_view(db, current_user)


@router.get("/employees/{employee_id}")
def employee_salary(employee_id: int, request: Request, db: Session = Depends(get_db),
                    current_user: Employee = Depends(get_current_user)):
    ensure_self_or_admin(employee_id, current_user, db, request, resource_type="salary")
    ensure_hr_area(current_user, "pay", db, request, subject_id=employee_id)
    return svc.employee_view(db, _person(db, employee_id))


@router.put("/employees/{employee_id}/structure")
def assign(employee_id: int, payload: AssignIn, request: Request, db: Session = Depends(get_db),
           current_user: Employee = Depends(require_pay_hr)):
    if employee_id == current_user.id:
        raise HTTPException(403, "Another HR person sets your own salary structure")
    y, m = (int(x) for x in payload.from_month.split("-"))
    return svc.assign(db, current_user, _person(db, employee_id), payload.structure_id, y, m, payload.ctc_annual,
                      payload.overrides, payload.note, request)


@router.post("/employees/{employee_id}/ctc", status_code=201)
def new_ctc(employee_id: int, payload: CtcIn, request: Request, db: Session = Depends(get_db),
            current_user: Employee = Depends(require_pay_hr)):
    if employee_id == current_user.id:
        raise HTTPException(403, "Another HR person changes your own pay")
    jc, br = svc.change_ctc(db, current_user, _person(db, employee_id), payload.ctc_annual, payload.effective_date,
                            payload.reason, request)
    return {"job_change_id": jc.id, "status": jc.status, "effective_date": jc.effective_date.isoformat(),
            "monthly_gross": br.gross, "breakup": br.as_dict()}
