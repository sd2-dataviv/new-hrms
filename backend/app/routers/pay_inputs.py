"""
Roadmap 26 G: the month's one-time pay inputs (pay HR). Registered before routers/payroll.py, whose
/payroll/{employee_id} would otherwise take these paths.

  GET    /payroll/inputs?year&month&entity_id&location_id     everyone with an input, and the totals
  GET    /payroll/inputs/sheet.xlsx?year&month&...             the month's sheet, prefilled
  POST   /payroll/inputs/check?year&month&...                  (file) the preview: errors per cell, changes
  POST   /payroll/inputs/import?year&month&...&mode=           (file) apply; drafts already computed are recomputed
  GET    /payroll/inputs/register.xlsx?year&month              every input with who / when / from where
  GET    /payroll/inputs/employee/{id}?year&month              one person's inputs
  POST   /payroll/inputs/employee/{id}                         {year, month, kind, amount, label, note}
  PUT    /payroll/inputs/employee/{id}/days                    {year, month, days, reason} (0 removes)
  PUT    /payroll/inputs/item/{id}, DELETE /payroll/inputs/item/{id}
Deductions on screen stay on /compliance/deductions.
"""
from typing import Literal, Optional

from fastapi import APIRouter, Depends, File, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import require_pay_hr
from app.core.params import Month, Year
from app.models.employee import Employee
from app.models.pay_inputs import PayInput
from app.models.payroll import PayrollRun
from app.services import excel
from app.services import monthly_inputs as svc

router = APIRouter(prefix="/payroll/inputs", tags=["Payroll inputs"])
MAX_FILE = 10 * 1024 * 1024


class InputIn(BaseModel):
    year: int = Field(ge=2000, le=2100)
    month: int = Field(ge=1, le=12)
    kind: str = Field(..., max_length=10)
    amount: float
    label: Optional[str] = Field(None, max_length=80)
    note: Optional[str] = Field(None, max_length=300)


class InputEdit(BaseModel):
    amount: Optional[float] = None
    label: Optional[str] = Field(None, max_length=80)
    note: Optional[str] = Field(None, max_length=300)


class DaysIn(BaseModel):
    year: int = Field(ge=2000, le=2100)
    month: int = Field(ge=1, le=12)
    days: Optional[float] = None
    reason: Optional[str] = Field(None, max_length=200)


def _person(db: Session, employee_id: int, user: Employee) -> Employee:
    emp = db.query(Employee).filter(Employee.id == employee_id).first()
    if emp is None:
        raise HTTPException(404, "Employee not found")
    if emp.id == user.id:
        raise HTTPException(403, "Another HR person enters your own pay inputs")
    return emp


def _item(db: Session, item_id: int, user: Employee) -> PayInput:
    r = db.get(PayInput, item_id)
    if r is None or db.query(Employee.id).filter(Employee.id == r.employee_id).first() is None:
        raise HTTPException(404, "Input not found")
    if r.employee_id == user.id:
        raise HTTPException(403, "Another HR person enters your own pay inputs")
    return r


async def _file(file: UploadFile) -> bytes:
    data = await file.read(MAX_FILE + 1)
    if not data:
        raise HTTPException(400, "The file is empty")
    if len(data) > MAX_FILE:
        raise HTTPException(413, "The file is larger than 10 MB")
    return data


@router.get("")
def month_inputs(year: Year, month: Month, entity_id: Optional[int] = None, location_id: Optional[int] = None,
                 db: Session = Depends(get_db), _: Employee = Depends(require_pay_hr)):
    return svc.month_view(db, year, month, entity_id, location_id)


@router.get("/sheet.xlsx")
def sheet(year: Year, month: Month, entity_id: Optional[int] = None, location_id: Optional[int] = None,
          db: Session = Depends(get_db), _: Employee = Depends(require_pay_hr)):
    return Response(svc.template(db, year, month, entity_id, location_id), media_type=excel.XLSX,
                    headers={"Content-Disposition": f'attachment; filename="Monthly_inputs_{year}_{month:02d}.xlsx"'})


def _checked(db: Session, current_user: Employee, year: int, month: int, entity_id, location_id, file: UploadFile,
             data: bytes) -> svc.InputsPlan:
    rows = svc.read(file.filename or "", data)
    if not rows:
        raise HTTPException(400, "No rows below the header")
    plan = svc.check(db, year, month, rows, entity_id, location_id)
    own = [(n, e, p) for n, e, p in plan.items if e.id == current_user.id]
    for n, e, _ in own:
        plan.err(n, "employee_code", "Your own row: another HR person enters your pay inputs")
    plan.items = [x for x in plan.items if x[1].id != current_user.id]
    return plan


@router.post("/check")
async def check_sheet(year: Year, month: Month, entity_id: Optional[int] = None, location_id: Optional[int] = None,
                      file: UploadFile = File(...), db: Session = Depends(get_db),
                      current_user: Employee = Depends(require_pay_hr)):
    data = await _file(file)
    return _checked(db, current_user, year, month, entity_id, location_id, file, data).view(file.filename or "")


@router.post("/import")
async def import_sheet(request: Request, year: Year, month: Month, entity_id: Optional[int] = None,
                       location_id: Optional[int] = None,
                       mode: Literal["all_or_nothing", "valid_only"] = "all_or_nothing",
                       file: UploadFile = File(...), db: Session = Depends(get_db),
                       current_user: Employee = Depends(require_pay_hr)):
    data = await _file(file)
    plan = _checked(db, current_user, year, month, entity_id, location_id, file, data)
    if plan.errors and mode == "all_or_nothing":
        raise HTTPException(422, {"message": "Nothing was saved: fix the rows with errors, or import only the good rows",
                                  "check": plan.view(file.filename or "")})
    if not plan.items:
        raise HTTPException(400, "No good rows to import")
    changed = svc.apply(db, current_user, plan, request)
    drafts = svc.drafts_to_recompute(db, changed, year, month)
    run_id = None
    if drafts:                                  # decision 5: drafts already computed are recomputed at once
        from app.services import payroll_run
        run = PayrollRun(year=year, month=month, entity_id=entity_id, location_id=location_id, trigger="inputs",
                         status="running", results=[], only_ids=drafts, created_by=current_user.id)
        db.add(run)
        db.commit()
        run_id = run.id
        payroll_run.start_in_background(run.id, current_user.id)
    return {"imported": len(plan.items), "changed": len(changed), "skipped_rows": len(plan.error_rows),
            "recompute_run_id": run_id, "recomputing": len(drafts)}


@router.get("/register.xlsx")
def register(year: Year, month: Month, db: Session = Depends(get_db), _: Employee = Depends(require_pay_hr)):
    return Response(svc.register(db, year, month), media_type=excel.XLSX,
                    headers={"Content-Disposition": f'attachment; filename="Monthly_inputs_register_{year}_{month:02d}.xlsx"'})


@router.get("/employee/{employee_id}")
def person(employee_id: int, year: Year, month: Month, db: Session = Depends(get_db),
           current_user: Employee = Depends(require_pay_hr)):
    emp = db.query(Employee).filter(Employee.id == employee_id).first()
    if emp is None:
        raise HTTPException(404, "Employee not found")
    return svc.view(db, emp, year, month)


@router.post("/employee/{employee_id}", status_code=201)
def add(employee_id: int, payload: InputIn, request: Request, db: Session = Depends(get_db),
        current_user: Employee = Depends(require_pay_hr)):
    emp = _person(db, employee_id, current_user)
    return svc.add_input(db, current_user, emp, payload.year, payload.month, payload.kind, payload.amount,
                         payload.label, payload.note, request)


@router.put("/employee/{employee_id}/days")
def days(employee_id: int, payload: DaysIn, request: Request, db: Session = Depends(get_db),
         current_user: Employee = Depends(require_pay_hr)):
    emp = _person(db, employee_id, current_user)
    svc.set_days(db, current_user, emp, payload.year, payload.month, payload.days, payload.reason, request=request)
    return svc.view(db, emp, payload.year, payload.month)


@router.put("/item/{item_id}")
def edit(item_id: int, payload: InputEdit, request: Request, db: Session = Depends(get_db),
         current_user: Employee = Depends(require_pay_hr)):
    return svc.update_input(db, current_user, _item(db, item_id, current_user), payload.model_dump(exclude_unset=True),
                            request)


@router.delete("/item/{item_id}", status_code=204)
def remove(item_id: int, request: Request, db: Session = Depends(get_db), current_user: Employee = Depends(require_pay_hr)):
    svc.delete_input(db, current_user, _item(db, item_id, current_user), request)
    return Response(status_code=204)
