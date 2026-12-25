"""
Phase 7 (§66): incentive plans and runs (pay HR). Approving needs another pay HR person with the approve switch.

  GET  /incentives/options                    grades, departments, sites, review cycles, companies (the editor)
  GET  /incentives/plans                      POST /incentives/plans {name, code, entity_id, cadence, kind,
                                                                      effective_from, eligibility, measures, formula, budget}
  GET  /incentives/plans/{id}                 PUT /incentives/plans/{id} {name, code, is_active, ...}
  POST /incentives/plans/{id}/versions        PUT /incentives/versions/{id} (unlocked only)
  GET  /incentives/plans/{id}/measures?period_start=      GET .../measures/template?period_start=
  POST /incentives/plans/{id}/measures/check | apply?period_start=   (file)
  GET  /incentives/runs?plan_id&status        POST /incentives/runs {plan_id, period_start, pay_year, pay_month, kind}
  GET  /incentives/runs/{id}                  POST /incentives/runs/{id}/calculate | submit {note} | approve
                                              | return {note} | cancel
  PUT  /incentives/lines/{id} {amount, note}  POST /incentives/lines/{id}/approve (a held-back line)
"""
from datetime import date
from typing import Any, Literal, Optional

from fastapi import APIRouter, Depends, File, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import require_pay_hr
from app.models.employee import Employee
from app.models.incentive import IncentiveLine, IncentivePlan, IncentivePlanVersion, IncentiveRun
from app.services import excel
from app.services import incentives as svc

router = APIRouter(prefix="/incentives", tags=["Incentives"])
MAX_FILE = 10 * 1024 * 1024


class VersionIn(BaseModel):
    effective_from: Optional[date] = None
    eligibility: Optional[dict[str, Any]] = None
    measures: Optional[list[dict[str, Any]]] = None
    formula: Optional[dict[str, Any]] = None
    budget: Optional[float] = None


class PlanIn(VersionIn):
    name: Optional[str] = Field(None, max_length=120)
    code: Optional[str] = Field(None, max_length=30)
    entity_id: Optional[int] = None
    cadence: Optional[Literal["monthly", "quarterly", "half_yearly", "yearly"]] = None
    year_start_month: Optional[int] = Field(None, ge=1, le=12)
    kind: Optional[Literal["standard", "production"]] = None
    is_active: Optional[bool] = None


class RunIn(BaseModel):
    plan_id: int
    period_start: date
    pay_year: Optional[int] = Field(None, ge=2000, le=2100)
    pay_month: Optional[int] = Field(None, ge=1, le=12)
    kind: Optional[Literal["regular", "correction"]] = None


class NoteIn(BaseModel):
    note: Optional[str] = Field(None, max_length=500)


class LineIn(BaseModel):
    amount: Optional[float] = None
    note: Optional[str] = Field(None, max_length=300)


def _plan(db: Session, pid: int) -> IncentivePlan:
    p = db.get(IncentivePlan, pid)
    if p is None or db.query(IncentivePlan.id).filter(IncentivePlan.id == pid).first() is None:
        raise HTTPException(404, "Plan not found")
    return p


def _run(db: Session, rid: int) -> IncentiveRun:
    r = db.query(IncentiveRun).filter(IncentiveRun.id == rid).first()
    if r is None:
        raise HTTPException(404, "Run not found")
    return r


def _line(db: Session, lid: int) -> IncentiveLine:
    ln = db.query(IncentiveLine).filter(IncentiveLine.id == lid).first()
    if ln is None or db.query(IncentiveRun.id).filter(IncentiveRun.id == ln.run_id).first() is None:
        raise HTTPException(404, "Line not found")
    return ln


async def _file(file: UploadFile) -> bytes:
    data = await file.read(MAX_FILE + 1)
    if not data:
        raise HTTPException(400, "The file is empty")
    if len(data) > MAX_FILE:
        raise HTTPException(413, "The file is larger than 10 MB")
    return data


@router.get("/options")
def options(db: Session = Depends(get_db), _: Employee = Depends(require_pay_hr)):
    from app.models.department import Department
    from app.models.job import PayGrade
    from app.models.location import Location
    from app.models.org import LegalEntity
    from app.models.performance import ReviewCycle
    return {"grades": [{"id": g.id, "name": g.name} for g in db.query(PayGrade).filter(PayGrade.is_active == True)  # noqa: E712
                       .order_by(PayGrade.name)],
            "departments": [{"id": d.id, "name": d.name} for d in db.query(Department).order_by(Department.name)],
            "locations": [{"id": x.id, "name": x.name} for x in db.query(Location).filter(Location.is_active == True)  # noqa: E712
                          .order_by(Location.name)],
            "entities": [{"id": e.id, "name": e.name, "currency": e.currency} for e in
                         db.query(LegalEntity).filter(LegalEntity.is_active == True).order_by(LegalEntity.name)],  # noqa: E712
            "review_cycles": [{"id": c.id, "name": c.name, "period_end": c.period_end.isoformat(), "status": c.status}
                              for c in db.query(ReviewCycle).order_by(ReviewCycle.period_end.desc()).limit(50)],
            "employment_types": sorted({t for (t,) in db.query(Employee.employment_type).distinct() if t}),
            "pay_basis": list(svc.PAY_BASES)}


@router.get("/plans")
def plans(db: Session = Depends(get_db), _: Employee = Depends(require_pay_hr)):
    return svc.listing(db)


@router.post("/plans", status_code=201)
def add_plan(payload: PlanIn, request: Request, db: Session = Depends(get_db),
             current_user: Employee = Depends(require_pay_hr)):
    p = svc.save_plan(db, current_user, payload.model_dump(exclude_unset=True), request=request)
    return svc.plan_view(db, p)


@router.get("/plans/{pid}")
def plan(pid: int, db: Session = Depends(get_db), _: Employee = Depends(require_pay_hr)):
    return svc.plan_view(db, _plan(db, pid))


@router.put("/plans/{pid}")
def edit_plan(pid: int, payload: PlanIn, request: Request, db: Session = Depends(get_db),
              current_user: Employee = Depends(require_pay_hr)):
    data = {k: v for k, v in payload.model_dump(exclude_unset=True).items()
            if k not in ("effective_from", "eligibility", "measures", "formula", "budget")}
    return svc.plan_view(db, svc.save_plan(db, current_user, data, _plan(db, pid), request))


@router.post("/plans/{pid}/versions", status_code=201)
def add_version(pid: int, payload: VersionIn, request: Request, db: Session = Depends(get_db),
                current_user: Employee = Depends(require_pay_hr)):
    p = _plan(db, pid)
    svc.add_version(db, current_user, p, payload.model_dump(exclude_unset=True), request)
    return svc.plan_view(db, p)


@router.put("/versions/{vid}")
def edit_version(vid: int, payload: VersionIn, request: Request, db: Session = Depends(get_db),
                 current_user: Employee = Depends(require_pay_hr)):
    v = db.get(IncentivePlanVersion, vid)
    if v is None:
        raise HTTPException(404, "Version not found")
    _plan(db, v.plan_id)
    svc.save_version(db, current_user, v, payload.model_dump(exclude_unset=True), request)
    return svc.plan_view(db, v.plan)


@router.get("/plans/{pid}/measures")
def measures(pid: int, period_start: date, db: Session = Depends(get_db), _: Employee = Depends(require_pay_hr)):
    return svc.measures_view(db, _plan(db, pid), period_start)


@router.get("/plans/{pid}/measures/template")
def template(pid: int, period_start: date, db: Session = Depends(get_db), _: Employee = Depends(require_pay_hr)):
    data, name = svc.template(db, _plan(db, pid), period_start)
    return Response(data, media_type=excel.XLSX, headers={"Content-Disposition": f'attachment; filename="{name}"'})


@router.post("/plans/{pid}/measures/check")
async def check(pid: int, period_start: date, file: UploadFile = File(...), db: Session = Depends(get_db),
                _: Employee = Depends(require_pay_hr)):
    res = svc.check(db, _plan(db, pid), period_start, file.filename or "", await _file(file))
    return {k: v for k, v in res.items() if not k.startswith("_")}


@router.post("/plans/{pid}/measures/apply")
async def apply(pid: int, period_start: date, request: Request, file: UploadFile = File(...),
                db: Session = Depends(get_db), current_user: Employee = Depends(require_pay_hr)):
    return svc.apply(db, current_user, _plan(db, pid), period_start, file.filename or "", await _file(file), request)


@router.get("/runs")
def runs(plan_id: Optional[int] = None, status: Optional[str] = None, db: Session = Depends(get_db),
         current_user: Employee = Depends(require_pay_hr)):
    return svc.runs(db, current_user, plan_id, status)


@router.post("/runs", status_code=201)
def add_run(payload: RunIn, request: Request, db: Session = Depends(get_db),
            current_user: Employee = Depends(require_pay_hr)):
    data = payload.model_dump(exclude_unset=True)
    r = svc.create_run(db, current_user, _plan(db, data.pop("plan_id")), data, request)
    return svc.run_view(db, r, current_user)


@router.get("/runs/{rid}")
def run(rid: int, db: Session = Depends(get_db), current_user: Employee = Depends(require_pay_hr)):
    return svc.run_view(db, _run(db, rid), current_user)


@router.post("/runs/{rid}/calculate")
def calculate(rid: int, request: Request, db: Session = Depends(get_db),
              current_user: Employee = Depends(require_pay_hr)):
    return svc.run_view(db, svc.calculate(db, current_user, _run(db, rid), request), current_user)


@router.post("/runs/{rid}/submit")
def submit(rid: int, request: Request, payload: NoteIn = NoteIn(), db: Session = Depends(get_db),
           current_user: Employee = Depends(require_pay_hr)):
    return svc.run_view(db, svc.submit(db, current_user, _run(db, rid), payload.note, request), current_user)


@router.post("/runs/{rid}/approve")
def approve(rid: int, request: Request, db: Session = Depends(get_db),
            current_user: Employee = Depends(require_pay_hr)):
    return svc.run_view(db, svc.approve(db, current_user, _run(db, rid), request), current_user)


@router.post("/runs/{rid}/return")
def return_run(rid: int, payload: NoteIn, request: Request, db: Session = Depends(get_db),
               current_user: Employee = Depends(require_pay_hr)):
    return svc.run_view(db, svc.return_run(db, current_user, _run(db, rid), payload.note, request), current_user)


@router.post("/runs/{rid}/cancel")
def cancel(rid: int, request: Request, db: Session = Depends(get_db),
           current_user: Employee = Depends(require_pay_hr)):
    return svc.run_view(db, svc.cancel_run(db, current_user, _run(db, rid), request), current_user)


@router.put("/lines/{lid}")
def change_line(lid: int, payload: LineIn, request: Request, db: Session = Depends(get_db),
                current_user: Employee = Depends(require_pay_hr)):
    ln = svc.change_line(db, current_user, _line(db, lid), payload.model_dump(exclude_unset=True), request)
    return svc.run_view(db, ln.run, current_user)


@router.post("/lines/{lid}/approve")
def approve_line(lid: int, request: Request, db: Session = Depends(get_db),
                 current_user: Employee = Depends(require_pay_hr)):
    return svc.run_view(db, svc.approve_line(db, current_user, _line(db, lid), request), current_user)
