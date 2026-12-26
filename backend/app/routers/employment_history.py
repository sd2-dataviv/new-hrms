"""§74 (§66 phase 8): a person's employment history and HR's audited corrections (HR, Joining area).

  GET  /api/job-changes/history/needs-date                 leavers the rebuild found with no last working day
  GET  /api/job-changes/history/{employee_id}              every entry (replaced ones marked) and today's values
  POST /api/job-changes/history/entries/{entry_id}/correct {effective_date?, values?, reason}
"""
from datetime import date
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import require_admin
from app.models.employee import Employee
from app.models.workforce import EmploymentEvent
from app.services import employment_history as svc

router = APIRouter(prefix="/job-changes/history", tags=["Employment history"])


class CorrectIn(BaseModel):
    effective_date: Optional[date] = None
    values: Optional[dict] = None
    reason: str = ""


@router.get("/needs-date")
def needs_date(db: Session = Depends(get_db), user: Employee = Depends(require_admin)):
    return {"rows": svc.needs_date(db)}


@router.get("/{employee_id}")
def history(employee_id: int, db: Session = Depends(get_db), user: Employee = Depends(require_admin)):
    emp = db.query(Employee).filter(Employee.id == employee_id).first()
    if emp is None:
        raise HTTPException(404, "Employee not found")
    return svc.history(db, emp)


@router.post("/entries/{entry_id}/correct")
def correct(entry_id: int, body: CorrectIn, request: Request, db: Session = Depends(get_db),
            user: Employee = Depends(require_admin)):
    ev = db.query(EmploymentEvent).filter(EmploymentEvent.id == entry_id).first()
    if ev is None or db.query(Employee.id).filter(Employee.id == ev.employee_id).first() is None:
        raise HTTPException(404, "Entry not found")
    new = svc.correct(db, user, ev, body.effective_date, body.values, body.reason, request=request)
    emp = db.get(Employee, ev.employee_id)
    return {"entry_id": new.id, **svc.history(db, emp)}
