"""
Roadmap 26 F: skip or hold a person's salary (pay HR). Registered before routers/payroll.py.

  GET    /payroll/holds?active=true          the open ones (with the held total), or all
  POST   /payroll/holds                      {employee_id, kind: skip|hold, from_month, to_month, reason}
  POST   /payroll/holds/{id}/release         {note}  (holds; the months go to the released salaries file)
  DELETE /payroll/holds/{id}                 before any of its months is computed (a skip: any time)
  GET    /payroll/holds/released.csv?start&end   the released salaries' bank file
"""
import csv
import io
from datetime import date
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import require_pay_hr
from app.models.employee import Employee
from app.models.pay_inputs import SalaryHold
from app.services import excel, salary_holds as svc, statutory_files
from app.services.audit_service import log_action

router = APIRouter(prefix="/payroll/holds", tags=["Salary holds"])


class HoldIn(BaseModel):
    employee_id: int
    kind: str = Field(..., max_length=5)
    from_month: str = Field(..., max_length=7)
    to_month: Optional[str] = Field(None, max_length=7)
    reason: Optional[str] = Field(None, max_length=300)


class ReleaseIn(BaseModel):
    note: Optional[str] = Field(None, max_length=300)


def _hold(db: Session, hid: int) -> SalaryHold:
    h = db.get(SalaryHold, hid)
    if h is None or db.query(Employee.id).filter(Employee.id == h.employee_id).first() is None:
        raise HTTPException(404, "Hold not found")
    return h


@router.get("")
def holds(active: bool = True, db: Session = Depends(get_db), _: Employee = Depends(require_pay_hr)):
    return svc.listing(db, active)


@router.post("", status_code=201)
def create(payload: HoldIn, request: Request, db: Session = Depends(get_db),
           current_user: Employee = Depends(require_pay_hr)):
    emp = db.query(Employee).filter(Employee.id == payload.employee_id).first()
    if emp is None:
        raise HTTPException(404, "Employee not found")
    return svc.view(svc.create(db, current_user, emp, payload.kind, payload.from_month, payload.to_month,
                               payload.reason, request=request))


@router.post("/{hid}/release")
def release(hid: int, payload: ReleaseIn, request: Request, db: Session = Depends(get_db),
            current_user: Employee = Depends(require_pay_hr)):
    return svc.release(db, current_user, _hold(db, hid), payload.note, request)


@router.delete("/{hid}", status_code=204)
def remove(hid: int, request: Request, db: Session = Depends(get_db), current_user: Employee = Depends(require_pay_hr)):
    svc.remove(db, current_user, _hold(db, hid), request)
    return Response(status_code=204)


@router.get("/released.csv")
def released_file(start: date, end: date, request: Request, db: Session = Depends(get_db),
                  current_user: Employee = Depends(require_pay_hr)):
    if end < start:
        raise HTTPException(422, [{"loc": ["query", "end"], "msg": "On or after the start", "type": "value_error"}])
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(statutory_files.BANK_HEADERS)
    w.writerows([[excel.csv_safe(c) for c in row] for row in svc.released_rows(db, start, end)])
    log_action(db, "statutory_file_downloaded", current_user.id, {"file": "released_salaries", "start": start.isoformat(),
                                                                 "end": end.isoformat()},
               request=request, resource_type="compliance")
    return Response(out.getvalue(), media_type="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="Released_salaries_{start}_{end}.csv"'})
