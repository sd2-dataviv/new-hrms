"""
Roadmap 26 E: off-cycle payroll (pay HR). Registered before routers/payroll.py.

  GET    /payroll/off-cycle?year=                 the runs
  POST   /payroll/off-cycle                       {kind, label, pay_date, entity_id, notes}
  GET    /payroll/off-cycle/{id}                  the run with its people
  POST   /payroll/off-cycle/{id}/people           {people: [{employee_id, amount | percent, label}]}
  POST   /payroll/off-cycle/{id}/upload           (file: Employee code, Amount, Percent, Label)
  DELETE /payroll/off-cycle/{id}/people/{record_id}
  POST   /payroll/off-cycle/{id}/compute | finalise | reopen
  DELETE /payroll/off-cycle/{id}                  a draft run
  GET    /payroll/off-cycle/{id}.xlsx, /payroll/off-cycle/{id}/bank.csv
"""
import csv
import io
from datetime import date
from typing import Any, Optional

from fastapi import APIRouter, Depends, File, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import require_pay_hr
from app.models.employee import Employee
from app.models.payroll import OffCycleRun, PayrollRecord
from app.services import excel, statutory_files
from app.services import offcycle as svc

router = APIRouter(prefix="/payroll/off-cycle", tags=["Off-cycle payroll"])
UPLOAD_COLUMNS = [{"key": "employee_code", "label": "Employee code", "required": True, "help": ""},
                  {"key": "amount", "label": "Amount", "required": False, "help": ""},
                  {"key": "percent", "label": "Percent", "required": False, "help": ""},
                  {"key": "label", "label": "Label", "required": False, "help": ""}]


class RunIn(BaseModel):
    kind: str = Field(..., max_length=15)
    label: str = Field("", max_length=120)
    pay_date: Optional[date] = None
    entity_id: Optional[int] = None
    notes: Optional[str] = Field(None, max_length=500)


class PeopleIn(BaseModel):
    people: list[dict[str, Any]] = Field(..., max_length=5000)


def _run(db: Session, oid: int) -> OffCycleRun:
    run = db.get(OffCycleRun, oid)
    if run is None:
        raise HTTPException(404, "Off-cycle run not found")
    return run


@router.get("")
def runs(year: Optional[int] = None, db: Session = Depends(get_db), _: Employee = Depends(require_pay_hr)):
    return svc.listing(db, year)


@router.post("", status_code=201)
def create(payload: RunIn, request: Request, db: Session = Depends(get_db),
           current_user: Employee = Depends(require_pay_hr)):
    from app.services import org_scope
    data = payload.model_dump()
    data["entity_id"] = org_scope.ensure_entity(db, data.get("entity_id"))
    return svc.view(db, svc.create_run(db, current_user, data, request))


@router.get("/{oid}.xlsx")
def export(oid: int, db: Session = Depends(get_db), _: Employee = Depends(require_pay_hr)):
    run = _run(db, oid)
    return Response(svc.export(db, run), media_type=excel.XLSX,
                    headers={"Content-Disposition": f'attachment; filename="Off_cycle_{run.id}_{run.pay_date}.xlsx"'})


@router.get("/{oid}/bank.csv")
def bank(oid: int, db: Session = Depends(get_db), _: Employee = Depends(require_pay_hr)):
    run = _run(db, oid)
    if run.status != "final":
        raise HTTPException(409, "Finalise it first: the bank file pays final payslips only")
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(statutory_files.BANK_HEADERS)
    w.writerows([[excel.csv_safe(c) for c in row] for row in svc.bank_rows(db, run)])
    return Response(out.getvalue(), media_type="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="Off_cycle_{run.id}_NEFT.csv"'})


@router.get("/{oid}")
def one(oid: int, db: Session = Depends(get_db), _: Employee = Depends(require_pay_hr)):
    return svc.view(db, _run(db, oid))


@router.post("/{oid}/people")
def add(oid: int, payload: PeopleIn, request: Request, db: Session = Depends(get_db),
        current_user: Employee = Depends(require_pay_hr)):
    run = _run(db, oid)
    out = svc.add_people(db, current_user, run, payload.people, request)
    return {**out, "run": svc.view(db, run)}


@router.post("/{oid}/upload")
async def upload(oid: int, request: Request, file: UploadFile = File(...), db: Session = Depends(get_db),
                 current_user: Employee = Depends(require_pay_hr)):
    from app.services import bulk_import
    run = _run(db, oid)
    data = await file.read(10 * 1024 * 1024 + 1)
    if not data or len(data) > 10 * 1024 * 1024:
        raise HTTPException(400, "The file is empty or larger than 10 MB")
    try:
        rows = bulk_import.read_rows("offcycle", file.filename or "", data, columns=UPLOAD_COLUMNS)
    except bulk_import.ImportError_ as e:
        raise HTTPException(400, str(e)) from None
    codes = {(e.employee_code or "").strip().lower(): e.id
             for e in db.query(Employee).filter(Employee.employee_code.isnot(None))}
    people, unknown = [], []
    for n, r in rows:
        code = str(r.get("employee_code") or "").strip()
        if code.endswith(".0") and code[:-2].isdigit():
            code = code[:-2]
        if code.lower() not in codes:
            unknown.append({"row": n, "message": f"No one with code '{code}'"})
            continue
        people.append({"employee_id": codes[code.lower()], "amount": r.get("amount"), "percent": r.get("percent"),
                       "label": r.get("label"), "_row": n})
    out = svc.add_people(db, current_user, run, people, request)
    errors = unknown + [{"row": people[e["index"]]["_row"], "message": e["message"]} for e in out["errors"]]
    return {"added": out["added"], "errors": errors, "run": svc.view(db, run)}


@router.delete("/{oid}/people/{record_id}", status_code=204)
def remove(oid: int, record_id: int, request: Request, db: Session = Depends(get_db),
           current_user: Employee = Depends(require_pay_hr)):
    run = _run(db, oid)
    rec = db.get(PayrollRecord, record_id)
    if rec is None or rec.offcycle_id != run.id:
        raise HTTPException(404, "Not in this run")
    svc.remove_person(db, current_user, run, rec, request)
    return Response(status_code=204)


@router.post("/{oid}/compute")
def compute(oid: int, request: Request, db: Session = Depends(get_db), current_user: Employee = Depends(require_pay_hr)):
    return svc.compute_run(db, current_user, _run(db, oid), request)


@router.post("/{oid}/finalise")
def finalise(oid: int, request: Request, db: Session = Depends(get_db),
             current_user: Employee = Depends(require_pay_hr)):
    return svc.finalise_run(db, current_user, _run(db, oid), request)


@router.post("/{oid}/reopen")
def reopen(oid: int, request: Request, db: Session = Depends(get_db), current_user: Employee = Depends(require_pay_hr)):
    return svc.reopen_run(db, current_user, _run(db, oid), request)


@router.delete("/{oid}", status_code=204)
def delete(oid: int, request: Request, db: Session = Depends(get_db), current_user: Employee = Depends(require_pay_hr)):
    svc.delete_run(db, current_user, _run(db, oid), request)
    return Response(status_code=204)
