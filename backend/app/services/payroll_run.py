"""
Run payroll: a month for everyone (or one entity / one site) in one go.

  employees_for      who a run covers: active staff, plus anyone with attendance that month
  execute            compute each one (payroll_service.compute_payroll), record the outcome
  finalise / reopen  draft -> final (locked) -> draft again (HR)
  auto_run           the monthly automatic run (scheduler), as drafts, with a notification to Group HR

A final record is locked: computing it again raises PayrollLocked, and a run
leaves it as it is (status "final" in the results).
"""
import calendar
import threading
from datetime import date, datetime, timedelta

from sqlalchemy.orm import Session

from app.models.attendance import AttendanceLog
from app.models.employee import Employee
from app.models.payroll import PayrollRecord, PayrollRun
from app.services import attendance_status, location_service, org_scope, payroll_service, timesheet_service

PROGRESS_EVERY = 10            # save the progress every this many people
RESULTS_EVERY = 500            # load test 34 L: the per-person results (~2.5 MB at 5,000) this often, not every 10


from app.services.salary_holds import SkippedMonth  # noqa: E402  (26 F)


class PayrollLocked(Exception):
    def __init__(self, record: PayrollRecord):
        super().__init__(f"The payroll for {record.month:02d}/{record.year} is final. Reopen it first to change it.")
        self.record = record


def employees_for(db: Session, year: int, month: int, entity_id: int | None = None,
                  location_id: int | None = None) -> list[Employee]:
    first, last = date(year, month, 1), date(year, month, calendar.monthrange(year, month)[1])
    people = {e.id: e for e in db.query(Employee).filter(Employee.is_active == True).all()}  # noqa: E712
    left = (db.query(Employee).join(AttendanceLog, AttendanceLog.employee_id == Employee.id)
            .filter(Employee.is_active == False, AttendanceLog.date >= first,  # noqa: E712
                    AttendanceLog.date <= last).distinct().all())
    for e in left:                  # left during the month: still paid for it
        people.setdefault(e.id, e)
    out = []
    for e in people.values():
        if e.pay_basis == "unpaid":          # an unpaid intern: no payslip (attendance is still kept)
            continue
        joined = attendance_status.employment_window(e)[0]
        if joined is not None and joined > last:          # joins after this month: not in its payroll
            continue
        if location_id is not None:
            loc = location_service.location_for(db, e)
            if loc is None or loc.id != location_id:
                continue
        if entity_id is not None:
            ent = org_scope.entity_of(db, e)
            if ent is None or ent.id != entity_id:
                continue
        out.append(e)
    return sorted(out, key=lambda e: (e.name or "").lower())


def _signed_off_note(w: str) -> bool:
    return "is not signed off yet" in w


# 28 J: notes shown on the row that don't hold a payslip back (decision 5: warn, not block)
INFO_NOTES = ("Professional tax: exempt", "The site has no state")


def blocking(warnings: list[str]) -> list[str]:
    return [w for w in warnings if not w.startswith(INFO_NOTES)]


def _no_state(db: Session, emp_id: int) -> bool:
    from app.services import india_compliance, org_scope
    emp = db.get(Employee, emp_id)
    return emp is not None and not emp.agency_id and india_compliance.is_indian(org_scope.entity_of(db, emp))         and not india_compliance.state_of(db, emp)


def execute(db: Session, run: PayrollRun) -> PayrollRun:
    """Compute everyone the run covers, one by one; a failure doesn't stop the others.
    The counts are kept here and saved with the run (a failed person's rollback
    must not lose them)."""
    counts = {"ok": 0, "warned": 0, "failed": 0, "locked": 0}
    results: list = []

    def save(i: int, total: int, status: str | None = None, error: str | None = None):
        run.total, run.done = total, i
        if status or i % RESULTS_EVERY == 0:
            run.results = list(results)
        for k, v in counts.items():
            setattr(run, k, v)
        if status:
            run.status, run.error, run.finished_at = status, error, datetime.utcnow()
        db.commit()

    try:
        people = employees_for(db, run.year, run.month, run.entity_id, run.location_id)
        if run.only_ids is not None:                    # 26 G: the drafts a monthly inputs sheet changed
            keep = set(run.only_ids)
            people = [e for e in people if e.id in keep]
        plan = [(e.id, e.name) for e in people]
        # Load test (Stage 2): don't keep thousands of Employee objects in the session for the whole
        # run. Every commit (each person's, and the progress saves) expired all of them again, so the
        # run slowed down as it went (O(people^2)); compute_payroll loads each person itself.
        for e in people:
            if e.id != run.created_by and e in db:
                db.expunge(e)
        del people
        total = len(plan)
        save(0, total)
        first = date(run.year, run.month, 1)
        for i, (emp_id, emp_name) in enumerate(plan, 1):
            row = {"employee_id": emp_id, "name": emp_name, "record_id": None, "gross": None, "net": None,
                   "currency": None, "warnings": [], "error": None,
                   "signed_off": timesheet_service.is_locked(db, emp_id, first)}
            try:
                rec = payroll_service.compute_payroll(db, emp_id, run.month, run.year, computed_by=run.created_by)
                warnings = list(getattr(rec, "warnings", None) or [])
                if _no_state(db, emp_id):                 # 28 J: shown on the run, not the payslip
                    warnings.append("The site has no state: no professional tax or LWF worked out")
                row.update(record_id=rec.id, gross=rec.gross_salary, net=rec.net_salary,
                           currency=rec.currency or "INR", warnings=warnings, bonus=rec.bonus,
                           inputs=sum(float(i["amount"]) for i in (rec.input_items or [])),
                           deductions=rec.deductions, days_adjusted=rec.paid_days_adjustment,
                           status="warnings" if blocking(warnings) else "ok")
                counts["warned" if blocking(warnings) else "ok"] += 1
            except SkippedMonth as x:                   # 26 F
                db.rollback()
                row.update(status="skipped", error=str(x))
            except PayrollLocked as x:
                r = x.record
                row.update(record_id=r.id, gross=r.gross_salary, net=r.net_salary, currency=r.currency or "INR",
                           status="final")
                counts["locked"] += 1
                db.rollback()
            except ValueError as x:
                db.rollback()
                row.update(status="failed", error=str(x))
                counts["failed"] += 1
            except Exception as x:          # noqa: BLE001 - one person's problem must not stop the run
                db.rollback()
                row.update(status="failed", error=f"Could not compute: {type(x).__name__}: {str(x)[:200]}")
                counts["failed"] += 1
            results.append(row)
            if i % PROGRESS_EVERY == 0:
                save(i, total)
        save(total, total, "done")
    except Exception as x:                  # noqa: BLE001
        db.rollback()
        save(len(results), run.total or len(results), "failed", str(x)[:500])
    return run


def start_in_background(run_id: int, user_id: int | None) -> None:
    """Run in a thread with its own session, scoped like the HR Head who started it."""
    def work():
        from app.core.database import SessionLocal
        db = SessionLocal()
        try:
            user = db.get(Employee, user_id) if user_id else None
            if user is not None:
                org_scope.apply(db, user)
            run = db.get(PayrollRun, run_id)
            if run is not None:
                execute(db, run)
                if user is not None:
                    from app.services.notification_service import notify
                    notify(db, user.id, title=f"Payroll run finished: {run.month:02d}/{run.year}",
                           message=summary(run), category="payroll", link="/payroll?tab=run")
                _check_with_agent(db, user)
        finally:
            db.close()
    threading.Thread(target=work, daemon=True, name=f"payroll-run-{run_id}").start()


def _check_with_agent(db: Session, user) -> None:
    """59 C: the Payroll Agent reads the new drafts, when HR turned it on."""
    from app.services import agent_runtime as rt
    try:
        if rt.settings_of(db, "payroll_agent")["enabled"]:
            rt.run_agent(db, "payroll_agent", trigger="event", by=user)
    except Exception as x:          # noqa: BLE001 - the run itself is done; the agent can be run again
        db.rollback()
        print(f"[PAYROLL] Payroll Agent after the run: {x}")


def summary(run: PayrollRun) -> str:
    return (f"{run.ok} OK, {run.warned} with warnings, {run.failed} failed"
            + (f", {run.locked} already final" if run.locked else "") + f" (of {run.total}).")


class NegativeNet(ValueError):
    """37 A6: a payslip whose deductions are more than its pay."""


class MonthNotOver(ValueError):
    """A month's payslip finalised before the month has ended (where the person works)."""


def _month_open(db: Session, r: PayrollRecord) -> bool:
    today = location_service.now_in(location_service.timezone_for(db, r.employee)).date() if r.employee else         location_service.now_in(location_service.FALLBACK_TIMEZONE).date()
    return today <= date(r.year, r.month, calendar.monthrange(r.year, r.month)[1])


def finalise(db: Session, record_ids: list[int], user: Employee, early: bool = False) -> list[PayrollRecord]:
    """Draft -> final. A month's own payslips (not off-cycle) only once the month is over, unless `early`."""
    now = datetime.utcnow()
    done = []
    rows = db.query(PayrollRecord).filter(PayrollRecord.id.in_(record_ids or [-1])).all()
    negative = [r for r in rows if r.status != "final" and (r.net_salary or 0) < 0]
    if negative:
        names = ", ".join(f"{r.employee.name if r.employee else r.employee_id} ({r.net_salary:,.2f})" for r in negative[:5])
        raise NegativeNet(f"Net pay is negative for {len(negative)} payslip(s): {names}. "
                          "Fix the deductions or hold the salary, then finalise.")
    if not early:
        still = [r for r in rows if r.status != "final" and (r.run_kind or "regular") == "regular"
                 and _month_open(db, r)]
        if still:
            months = ", ".join(sorted({f"{calendar.month_name[r.month]} {r.year}" for r in still}))
            raise MonthNotOver(f"{months} has not ended yet ({len(still)} payslip(s)): leave or attendance can still "
                               "change. Finalise early only with a reason.")
    from app.services import incentives, payroll_controls
    stale = [r for r in rows if r.status != "final" and (r.run_kind or "regular") == "regular"
             and (r.pay_basis or "monthly") != "piece" and (r.production_pay or 0) > 0
             and incentives.production_switched(db, r.year, r.month)]
    if stale:                                  # Phase 7: computed before the incentive moved to its plan
        from app.core.errors import AppError
        raise AppError(409, f"Compute {len(stale)} payslip{'s' if len(stale) != 1 else ''} again first "
                            f"({', '.join(r.employee.name if r.employee else str(r.employee_id) for r in stale[:5])}): "
                            "the production incentive is now paid from the Production Incentive plan",
                       code="production_moved")
    sole = payroll_controls.check_finalise(db, rows, user)     # Phase 7: another pay HR person finalises
    for r in rows:
        if r.status != "final":
            r.status, r.finalized_at, r.finalized_by = "final", now, user.id
            done.append(r)
    db.commit()
    if done and sole:
        from app.services.audit_service import log_action
        log_action(db, "payroll_finalised_sole_hr", user.id, {"entity_ids": sorted(sole), "count": len(done)},
                   resource_type="payroll")
    if done:                                   # Phase 14 A: the month's expense claims are paid
        from app.services import expenses
        expenses.mark_paid(db, done)
    if done:                                   # the month's PF / ESI / PT / TDS dues show at once, not next morning
        from app.services import statutory_dues
        for y, m in {(r.year, r.month) for r in done}:
            try:
                statutory_dues.refresh(db, y, m)
            except Exception:  # noqa: BLE001 - the register catches up on its daily run
                db.rollback()
    if done:                                   # Phase 8 B: to the client's webhooks
        from app.services import webhooks
        codes = {e.id: e.employee_code for e in db.query(Employee).filter(Employee.id.in_([r.employee_id for r in done]))}
        webhooks.emit(db, "payroll.finalised", {
            "records": [{"record_id": r.id, "employee_id": r.employee_id, "employee_code": codes.get(r.employee_id),
                         "year": r.year, "month": r.month, "currency": r.currency, "gross": r.gross_salary,
                         "net": r.net_salary} for r in done],
            "finalised_by": user.name})
    return done


def reopen(db: Session, record: PayrollRecord) -> PayrollRecord:
    record.status, record.finalized_at, record.finalized_by = "draft", None, None
    db.commit()
    from app.services import expenses
    expenses.unpay(db, record)
    return record


def auto_run(db: Session, today: date | None = None) -> PayrollRun:
    """The monthly automatic run: last month, everyone, as drafts; Group HR is told."""
    today = today or date.today()
    last_month = today.replace(day=1) - timedelta(days=1)
    run = PayrollRun(year=last_month.year, month=last_month.month, trigger="auto", status="running", results=[])
    db.add(run)
    db.commit()
    execute(db, run)
    from app.models.org import HRScope
    from app.services.notification_service import notify
    scoped = {i for (i,) in db.query(HRScope.employee_id).execution_options(skip_scope=True).distinct()}
    for hr in db.query(Employee).filter(Employee.role == "admin", Employee.is_active == True).all():  # noqa: E712
        if hr.id not in scoped:
            notify(db, hr.id, title=f"Payroll for {last_month:%B %Y} is ready to check",
                   message=summary(run) + " Check and finalise it on Payroll → Run payroll.",
                   category="payroll", link="/payroll?tab=run")
    return run
