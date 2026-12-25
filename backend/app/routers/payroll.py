from datetime import datetime, timedelta
from typing import Annotated, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, Field, StrictInt
from sqlalchemy.orm import Session, defer, joinedload

from app.core.database import get_db
from app.core.dependencies import ensure_hr_area, ensure_self_or_admin, get_current_user, require_full_hr, require_pay_hr
from app.core.fast_json import fast_get
from app.core.langs import LANGS, Lang
from app.models.employee import Employee
from app.models.payroll import PayrollRecord, PayrollRun
from app.schemas.payroll import PayrollComputeRequest, PayrollRecordResponse
from app.services import excel, org_scope, payroll_controls, payroll_run, payroll_service, timesheet_service
from app.services.audit_service import log_action
from app.services.payroll_run import PayrollLocked
from app.services.timesheet_service import month_range

router = APIRouter(prefix="/payroll", tags=["Payroll"])


@router.post("/compute/{employee_id}/{month}/{year}", response_model=PayrollRecordResponse)
def compute_payroll(
    employee_id: int,
    month: int,
    year: int,
    payload: PayrollComputeRequest = PayrollComputeRequest(),
    db: Session = Depends(get_db),
    current_user: Employee = Depends(require_pay_hr),
):
    if not (1 <= month <= 12) or not (2000 <= year <= 2100):
        raise HTTPException(status_code=400, detail="Month must be between 1 and 12 and the year 2000-2100")
    if payload.bonus or payload.deductions:                     # 26 G: kept as the month's inputs
        emp = db.query(Employee).filter(Employee.id == employee_id).first()
        if emp is None:
            raise HTTPException(404, "Employee not found")
        if emp.id == current_user.id:
            raise HTTPException(403, "Another HR person enters your own bonus or deductions")
        from app.services import monthly_inputs
        monthly_inputs.save_compute_form(db, current_user, emp, year, month, payload.bonus, payload.deductions)
    try:
        record = payroll_service.compute_payroll(
            db=db,
            employee_id=employee_id,
            month=month,
            year=year,
            computed_by=current_user.id,
        )
    except PayrollLocked as e:
        raise HTTPException(status_code=409, detail=str(e))
    except ValueError as e:
        from app.services.salary_holds import SkippedMonth
        if isinstance(e, SkippedMonth):
            raise HTTPException(status_code=409, detail=str(e))
        msg = str(e)
        code = 400 if "No attendance data" in msg else 404
        raise HTTPException(status_code=code, detail=msg)
    # Pay is still computed (the decision was: warn, don't block), but say so
    # when nobody has signed the month's attendance off yet.
    warnings = list(getattr(record, "warnings", None) or [])
    if not timesheet_service.is_locked(db, employee_id, month_range(year, month)[0]):
        warnings.append(f"The attendance for {month_range(year, month)[0]:%B %Y} is not signed off yet: "
                        "corrections or exceptions may still change it (Timesheets page).")
    record.warnings = warnings
    log_action(db, "payroll_computed", current_user.id,                       # 37 A4
               {"employee_id": employee_id, "year": year, "month": month, "gross": record.gross_salary,
                "net": record.net_salary}, resource_type="payroll_record", resource_id=record.id)
    # Phase 6 C: show the Hijri month on the payslip when the employee's entity has it on
    from app.services import india_compliance, org_scope
    ent = org_scope.entity_of(db, record.employee) if record.employee else None
    record.hijri = bool(ent is not None and india_compliance.rules_of(ent).get("hijri"))
    return record


# ─────────────────────────────────────────────────────────────── Run payroll

# a database id: a real integer (not true / "3"), within the column
DbId = Annotated[StrictInt, Field(ge=1, le=2_147_483_647)]


class RunIn(BaseModel):
    year: int = Field(ge=2000, le=2100)
    month: int = Field(ge=1, le=12)
    entity_id: Optional[DbId] = None
    location_id: Optional[DbId] = None


class FinaliseIn(BaseModel):
    record_ids: list[DbId] = Field(min_length=1, max_length=5000)
    early: bool = False                                   # before the month has ended: needs a reason
    reason: Optional[str] = Field(None, max_length=300)


def _run_view(r: PayrollRun, with_results: bool = True) -> dict:
    out = {"id": r.id, "year": r.year, "month": r.month, "entity_id": r.entity_id, "location_id": r.location_id,
           "trigger": r.trigger, "status": r.status, "total": r.total, "done": r.done, "ok": r.ok, "warned": r.warned,
           "failed": r.failed, "locked": r.locked, "error": r.error, "created_by": r.created_by,
           "started_at": r.started_at.isoformat() if r.started_at else None,
           "finished_at": r.finished_at.isoformat() if r.finished_at else None}
    if with_results:
        out["results"] = r.results or []
    return out


def _visible_runs(db: Session, user: Employee):
    q = db.query(PayrollRun)
    if org_scope.current(db) is not None:   # a scoped HR Head: the runs they started (others hold other people)
        q = q.filter(PayrollRun.created_by == user.id)
    return q


def _run_or_404(db: Session, run_id: int, user: Employee) -> PayrollRun:
    r = _visible_runs(db, user).filter(PayrollRun.id == run_id).first()
    if r is None:
        raise HTTPException(404, "Payroll run not found")
    return r


@router.post("/run", status_code=202)
def start_run(payload: RunIn, request: Request, db: Session = Depends(get_db),
              current_user: Employee = Depends(require_pay_hr)):
    """Compute the month for everyone (or one entity / one site) in the background."""
    busy = (db.query(PayrollRun).filter(PayrollRun.year == payload.year, PayrollRun.month == payload.month,
                                        PayrollRun.status == "running",
                                        PayrollRun.started_at > datetime.utcnow() - timedelta(hours=1)).first())
    if busy is not None:
        raise HTTPException(409, f"A payroll run for {payload.month:02d}/{payload.year} is still going (run #{busy.id})")
    payload.entity_id = org_scope.ensure_entity(db, payload.entity_id)
    if payload.location_id and org_scope.current(db) is not None             and payload.location_id not in org_scope.current(db).location_ids:
        raise HTTPException(403, "That site is outside the entities you manage.")
    run = PayrollRun(year=payload.year, month=payload.month, entity_id=payload.entity_id,
                     location_id=payload.location_id, trigger="manual", status="running", results=[],
                     created_by=current_user.id)
    db.add(run)
    db.commit()
    db.refresh(run)
    log_action(db, "payroll_run_started", current_user.id,
               {"year": run.year, "month": run.month, "entity_id": run.entity_id, "location_id": run.location_id},
               request=request, resource_type="payroll_run", resource_id=run.id)
    payroll_run.start_in_background(run.id, current_user.id)
    return _run_view(run)


@router.get("/runs")
def list_runs(db: Session = Depends(get_db), current_user: Employee = Depends(require_pay_hr)):
    # the list never shows the per-person results: don't load them (a run of 5,000 people is ~2.5 MB of JSON)
    rows = (_visible_runs(db, current_user).options(defer(PayrollRun.results))
            .order_by(PayrollRun.started_at.desc()).limit(30).all())
    return [_run_view(r, with_results=False) for r in rows]


@router.get("/runs/{run_id}.xlsx")
def run_xlsx(run_id: int, db: Session = Depends(get_db), current_user: Employee = Depends(require_pay_hr)):
    run = _run_or_404(db, run_id, current_user)
    book = excel.Book()
    book.sheet("Payroll run", ["Emp ID", "Name", "Result", "Currency", "Gross", "Net", "Bonus", "Inputs (earnings)",
                               "Deductions", "Days adjusted", "Signed off", "Warnings / error"],
               [[r["employee_id"], r["name"], r["status"], r.get("currency") or "", r.get("gross"), r.get("net"),
                 r.get("bonus"), r.get("inputs"), r.get("deductions"), r.get("days_adjusted"),
                 "Yes" if r.get("signed_off") else "No", r.get("error") or " | ".join(r.get("warnings") or [])]
                for r in run.results or []],
               note=f"Payroll run #{run.id}, {run.month:02d}/{run.year}: {payroll_run.summary(run)}")
    return Response(book.bytes(), media_type=excel.XLSX,
                    headers={"Content-Disposition": f'attachment; filename="Payroll_run_{run.year}_{run.month:02d}.xlsx"'})


@router.get("/runs/{run_id}/progress")
def run_progress(run_id: int, db: Session = Depends(get_db), current_user: Employee = Depends(require_pay_hr)):
    """Stage 4: what the run page polls while a run is going: the counts only (no per-person results,
    ~2.5 MB for 5,000 people). The page fetches the full run once, when this says it has finished."""
    r = (_visible_runs(db, current_user).options(defer(PayrollRun.results))
         .filter(PayrollRun.id == run_id).first())
    if r is None:
        raise HTTPException(404, "Payroll run not found")
    return _run_view(r, with_results=False)


@fast_get(router, "/runs/{run_id}")
def get_run(run_id: int, db: Session = Depends(get_db), current_user: Employee = Depends(require_pay_hr)):
    run = _run_or_404(db, run_id, current_user)
    view = _run_view(run)
    # the records' current status (finalised since the run, or reopened)
    ids = [r["record_id"] for r in view["results"] if r.get("record_id")]
    rows = {x.id: x for x in db.query(PayrollRecord.id, PayrollRecord.status, PayrollRecord.computed_by,
                                      PayrollRecord.sent_by).filter(PayrollRecord.id.in_(ids or [-1])).all()}
    who = {e.id: e.name for e in db.query(Employee.id, Employee.name).filter(Employee.id.in_(
        {i for x in rows.values() for i in (x.computed_by, x.sent_by) if i} or {-1}))}
    drafts = (db.query(PayrollRecord).options(joinedload(PayrollRecord.employee))
              .filter(PayrollRecord.id.in_([i for i, x in rows.items() if x.status == "draft"] or [-1])).all())
    said = payroll_controls.judge(db, drafts, current_user)
    for r in view["results"]:
        x = rows.get(r.get("record_id"))
        r["record_status"] = x.status if x is not None else None
        r["computed_by"] = who.get(x.computed_by) if x is not None else None     # Phase 7
        r["sent_by"] = who.get(x.sent_by) if x is not None else None
        rule = said.get(r.get("record_id"), (None,))[0]
        r["needs_send"], r["mine"] = rule == "send", rule == "mine"
    return view


@router.post("/finalise")
def finalise(payload: FinaliseIn, request: Request, db: Session = Depends(get_db),
             current_user: Employee = Depends(require_pay_hr)):
    """Draft -> final: locked, shown to the employee, used by the monthly files."""
    from app.core.errors import AppError
    reason = (payload.reason or "").strip()
    if payload.early and len(reason) < 5:
        raise HTTPException(422, [{"loc": ["body", "reason"], "msg": "Say why the month is finalised early "
                                   "(at least 5 characters)", "type": "value_error"}])
    try:
        done = payroll_run.finalise(db, payload.record_ids, current_user, early=payload.early)
    except payroll_run.NegativeNet as e:
        raise HTTPException(status_code=409, detail=str(e))
    except payroll_run.MonthNotOver as e:
        raise AppError(409, str(e), code="month_not_over")
    from app.services import messaging
    for r in done:
        from app.services.notification_service import notify
        notify(db, r.employee_id, title=f"Payslip ready: {r.month:02d}/{r.year}",
               message="Your payslip for the month is final.", category="payroll", link="/payroll",
               created_by=current_user.id, commit=False, event="payslip_ready",
               params={"month": f"{r.month:02d}/{r.year}", "net": f"{r.currency or 'INR'} {float(r.net_salary or 0):,.2f}"})
    db.commit()
    for r in done:      # Phase 7 B: WhatsApp / SMS, in the employee's language
        messaging.notify_employee(db, r.employee, "payslip_ready", month=f"{r.month:02d}/{r.year}",
                                  net=f"{r.currency or 'INR'} {float(r.net_salary or 0):,.2f}")
    log_action(db, "payroll_finalised", current_user.id,
               {"record_ids": [r.id for r in done], "count": len(done),
                **({"early": True, "reason": reason} if payload.early else {})},
               request=request, resource_type="payroll")
    return {"finalised": len(done), "record_ids": [r.id for r in done]}


class SendIn(BaseModel):
    record_ids: list[DbId] = Field(min_length=1, max_length=5000)


@router.post("/send-for-finalising")
def send_for_finalising(payload: SendIn, request: Request, db: Session = Depends(get_db),
                        current_user: Employee = Depends(require_pay_hr)):
    """Phase 7: drafts checked and sent; another pay HR person finalises them (when the company's rule is on)."""
    rows = payroll_controls.send(db, payload.record_ids, current_user, request)
    return {"sent": len(rows), "record_ids": [r.id for r in rows]}


class ControlsIn(BaseModel):
    entity_id: Optional[int] = None
    finalise_checker: Optional[bool] = None
    pay_day: Optional[int | Literal["last"]] = None


@router.get("/controls")
def controls(entity_id: Optional[int] = None, db: Session = Depends(get_db),
             _: Employee = Depends(require_pay_hr)):
    return payroll_controls.view(db, payroll_controls.entity_for(db, entity_id))


@router.put("/controls")
def save_controls(payload: ControlsIn, request: Request, db: Session = Depends(get_db),
                  current_user: Employee = Depends(require_full_hr)):
    data = payload.model_dump(exclude_unset=True)
    return payroll_controls.save(db, current_user, payroll_controls.entity_for(db, data.pop("entity_id", None)), data,
                                 request)


@router.post("/records/{record_id}/reopen")
def reopen(record_id: int, request: Request, db: Session = Depends(get_db),
           current_user: Employee = Depends(require_pay_hr)):
    record = db.query(PayrollRecord).filter(PayrollRecord.id == record_id).first()
    if record is None:
        raise HTTPException(404, "Payroll record not found")
    if record.status != "final":
        raise HTTPException(400, "This payroll is not final")
    from app.services import payouts                       # 26 A: never reopen a payslip being paid
    payouts.reopen_guard(db, record)
    payroll_run.reopen(db, record)
    log_action(db, "payroll_reopened", current_user.id,
               {"employee_id": record.employee_id, "month": record.month, "year": record.year},
               request=request, resource_type="payroll", resource_id=record.id)
    return {"id": record.id, "status": record.status}


# Before "/{employee_id}": "me" is not a number
@router.get("/me", response_model=list[PayrollRecordResponse])
def my_payslips(months: int = Query(3, ge=1, le=24), db: Session = Depends(get_db),
                current_user: Employee = Depends(get_current_user)):
    """Plan G: the signed-in person's own last finalised payslips, newest first (the AI Assistant's
    "why is my pay lower than last month")."""
    return (db.query(PayrollRecord).options(joinedload(PayrollRecord.employee))
            .filter(PayrollRecord.employee_id == current_user.id, PayrollRecord.status == "final")
            .order_by(PayrollRecord.year.desc(), PayrollRecord.month.desc(), PayrollRecord.id.desc())
            .limit(months).all())


# Last: "/{employee_id}" would otherwise catch "/runs".
@router.get("/{employee_id}", response_model=list[PayrollRecordResponse])
def get_employee_payroll(
    employee_id: int,
    request: Request,
    db: Session = Depends(get_db),
    current_user: Employee = Depends(get_current_user),
):
    ensure_self_or_admin(employee_id, current_user, db, request, "payroll")
    ensure_hr_area(current_user, "pay", db, request, subject_id=employee_id)     # Phase 17 C
    q = (db.query(PayrollRecord).options(joinedload(PayrollRecord.employee))
         .filter(PayrollRecord.employee_id == employee_id))
    if current_user.role != "admin":        # employees see a payslip once HR has finalised it
        q = q.filter(PayrollRecord.status == "final")
    return q.order_by(PayrollRecord.year.desc(), PayrollRecord.month.desc()).all()


@router.get("/record/{record_id}", response_model=PayrollRecordResponse)
def get_payroll_record(
    record_id: int,
    request: Request,
    db: Session = Depends(get_db),
    current_user: Employee = Depends(get_current_user),
):
    record = db.query(PayrollRecord).filter(PayrollRecord.id == record_id).first()
    if not record:
        raise HTTPException(status_code=404, detail="Payroll record not found")
    # Ownership is decided by the record's owner, not the URL id — the caller
    # never names an employee here, so check against what we loaded.
    ensure_self_or_admin(record.employee_id, current_user, db, request, "payroll_record")
    ensure_hr_area(current_user, "pay", db, request, subject_id=record.employee_id)     # Phase 17 C
    if current_user.role != "admin" and record.status != "final":
        raise HTTPException(status_code=404, detail="Payroll record not found")
    return record


@router.get("/record/{record_id}/incentives")
def record_incentives(record_id: int, request: Request, db: Session = Depends(get_db),
                      current_user: Employee = Depends(get_current_user)):
    """Phase 7: how each incentive on this payslip was worked out (the employee's own final payslip, or pay HR)."""
    from app.services import incentives
    record = get_payroll_record(record_id, request, db, current_user)
    return {"record_id": record.id, "incentives": incentives.explain(db, record)}


@router.get("/record/{record_id}/payslip.pdf")
def payslip_pdf(
    record_id: int,
    request: Request,
    lang: Optional[Lang] = None,
    db: Session = Depends(get_db),
    current_user: Employee = Depends(get_current_user),
):
    """The payslip as a PDF in English, Hindi or Arabic (default: the employee's language).
    Employees get their own final payslips only."""
    from app.services import payslip_pdf as slip
    record = db.query(PayrollRecord).filter(PayrollRecord.id == record_id).first()
    if not record:
        raise HTTPException(status_code=404, detail="Payroll record not found")
    ensure_self_or_admin(record.employee_id, current_user, db, request, "payroll_record")
    ensure_hr_area(current_user, "pay", db, request, subject_id=record.employee_id)     # Phase 17 C
    if current_user.role != "admin" and record.status != "final":
        raise HTTPException(status_code=404, detail="Payroll record not found")
    emp = db.get(Employee, record.employee_id)
    lang = lang or (emp.language if emp.language in LANGS else "en")
    pdf = slip.render(record, emp, org_scope.entity_of(db, emp), lang)
    name = f"Payslip_{emp.employee_code or emp.id}_{record.year}_{record.month:02d}_{lang}.pdf"
    return Response(pdf, media_type="application/pdf", headers={"Content-Disposition": f'attachment; filename="{name}"'})
