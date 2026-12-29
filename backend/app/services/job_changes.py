"""
Phase 15 D: effective-dated job changes (promotions, transfers, pay changes, ...) and their history.

  propose(...)          HR for anyone, a manager for a direct report (core/dependencies.is_manager_of)
  approve / reject      HR; nobody decides a change for themselves. Approving a promotion or a pay change
                        makes the letter (signed and published, like probation's); a change dated today or
                        earlier is applied at once, a later one by run_daily on the day
  apply(...)            writes the employee fields the way routers/employees.update_employee does
                        (department_service.assign_by_name, the location / division / pay checks), audited
  arrears               a pay change dated in months whose payroll is already final: (new - old) x the
                        month's paid share, paid once with the next payroll ("Salary arrears", in gross)
  record_edit(...)      HR's direct edits on the employee page, kept as kind "edit" (applied, today)
  timeline(...)         the hire and every change, newest first (the person, their manager, HR)
  pay_in_month(...)     payroll: the pay in force on each day of a month (None = the record's pay all month)
  inbox_items / run_daily
"""
from __future__ import annotations

import calendar
import logging
import math
from datetime import date, datetime, timedelta

from fastapi import HTTPException
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models.employee import Employee
from app.models.job import FIELDS, KINDS, PAY_FIELDS, JobChange, PayGrade
from app.models.org import COUNTRIES
from app.schemas.employee import MAX_MONTHLY_SALARY

log = logging.getLogger(__name__)

KIND_LABELS = {"promotion": "Promotion", "transfer": "Transfer", "role_change": "Role change", "pay_change": "Pay change",
               "grade_change": "Grade change", "manager_change": "New manager", "edit": "Edited by HR"}
FIELD_LABELS = {"designation": "Designation", "department": "Department", "location_id": "Site", "division_id": "Division",
                "reporting_manager_id": "Reports to", "grade_id": "Pay grade", "pay_basis": "Pay basis",
                "monthly_salary": "Monthly salary", "pay_rate": "Pay rate"}
STATUS_LABELS = {"pending": "Waiting for HR", "approved": "Approved (from its date)", "applied": "In effect",
                 "rejected": "Not approved", "cancelled": "Cancelled"}
# the field a kind of change must touch (at least one of them)
KIND_NEEDS = {"promotion": ("designation", "grade_id"), "transfer": ("department", "location_id", "division_id"),
              "role_change": ("designation", "department"), "pay_change": PAY_FIELDS, "grade_change": ("grade_id",),
              "manager_change": ("reporting_manager_id",)}
LETTER_KINDS = {"promotion": "promotion_letter", "pay_change": "salary_revision_letter"}
PAY_BASES = ("monthly", "daily", "hourly", "piece", "stipend", "unpaid")
BASIS_LABELS = {"monthly": "per month", "daily": "per day", "hourly": "per hour", "piece": "piece rate",
                "stipend": "stipend per month", "unpaid": "unpaid"}
DAYS_A_MONTH = 26          # a daily rate as a month's pay (bands and budgets are monthly)
HOURS_A_MONTH = 208
OPEN = ("pending", "approved")
CURRENCIES = sorted({c["currency"] for c in COUNTRIES.values()} | {"USD", "EUR", "GBP"})


def _err(field: str, msg: str) -> HTTPException:
    return HTTPException(422, [{"loc": ["body", field], "msg": msg, "type": "value_error"}])


def today() -> date:
    return date.today()


def _today() -> date:
    return today()            # (run_daily's own `today` argument hides the function)


# ─────────────────────────────────────────────────────────────── small helpers

def snapshot(emp: Employee) -> dict:
    """The job fields now (JSON-safe)."""
    out = {}
    for f in FIELDS:
        v = getattr(emp, f, None)
        out[f] = float(v) if f in ("monthly_salary", "pay_rate") and v is not None else v
    return out


def _same(a, b) -> bool:
    a = None if a == "" else a
    b = None if b == "" else b
    if isinstance(a, (int, float)) and isinstance(b, (int, float)) and not isinstance(a, bool):
        return abs(float(a) - float(b)) < 0.005
    return a == b


def monthly_equiv(basis: str | None, salary, rate) -> float | None:
    """A person's pay as a month's (bands, compa-ratio, budgets): a daily rate x 26, an hourly x 208."""
    basis = basis or "monthly"
    if basis in ("monthly", "stipend"):
        return float(salary or 0)
    if basis == "daily":
        return float(rate or 0) * DAYS_A_MONTH
    if basis == "hourly":
        return float(rate or 0) * HOURS_A_MONTH
    return None


def pay_of(values: dict) -> float:
    """The amount that is "the pay" for a basis: the monthly salary, else the rate."""
    basis = values.get("pay_basis") or "monthly"
    return float((values.get("monthly_salary") if basis in ("monthly", "stipend") else values.get("pay_rate")) or 0)


def currency_of(db: Session, emp: Employee) -> str:
    from app.services import org_scope
    ent = org_scope.entity_of(db, emp)
    return (ent.currency if ent else "INR") or "INR"


def _dp(currency: str | None) -> int:
    from app.services.gulf_payroll import money_dp
    return money_dp(currency)


def band_check(grade: PayGrade | None, monthly: float | None) -> dict:
    """{compa_ratio, position (below_mid / at_or_above_mid), outside (low / high / None), text}"""
    if grade is None or monthly is None or not grade.mid_pay:
        return {"compa_ratio": None, "position": None, "outside": None, "text": None}
    ratio = round(monthly / grade.mid_pay, 3)
    outside = "low" if grade.min_pay and monthly < grade.min_pay - 0.005 else \
        "high" if grade.max_pay and monthly > grade.max_pay + 0.005 else None
    text = None
    if outside:
        text = (f"{'Below' if outside == 'low' else 'Above'} the {grade.name} band "
                f"({grade.currency} {grade.min_pay:,.0f} – {grade.max_pay:,.0f} a month)")
    return {"compa_ratio": ratio, "position": "below_mid" if ratio < 1 else "at_or_above_mid", "outside": outside,
            "text": text}


def _hr_ids(db: Session, not_ids=()) -> list[int]:
    return [h.id for h in db.query(Employee).filter(Employee.role == "admin", Employee.is_active == True)  # noqa: E712
            if h.id not in set(not_ids)]


def _tell(db: Session, ids, title: str, message: str, link: str, by: int | None = None) -> None:
    from app.services.notification_service import notify
    for pid in {i for i in ids if i}:
        notify(db, pid, title=title, message=message, category="approval", link=link, created_by=by, commit=False)
    db.commit()


def _send(db: Session, emp: Employee, text: str) -> None:
    """WhatsApp / SMS (only if they opted in); never undoes the change."""
    try:
        from app.services import messaging
        messaging.notify_employee(db, emp, "hr_message", message=text)
    except Exception:  # noqa: BLE001
        pass


def can_propose(db: Session, user: Employee, emp: Employee) -> bool:
    from app.core.dependencies import is_manager_of
    if user.role == "admin":
        return True
    return emp.id != user.id and is_manager_of(user, emp.id, db)


def can_view(db: Session, user: Employee, emp_id: int) -> bool:
    from app.core.dependencies import is_manager_of
    return user.id == emp_id or user.role == "admin" or is_manager_of(user, emp_id, db)


# ─────────────────────────────────────────────────────────────── checks

def _router_check(field: str, fn, *args) -> None:
    """employees.py's own checks (HTTP 400 with a sentence) as a field error."""
    try:
        fn(*args)
    except HTTPException as e:
        raise _err(field, str(e.detail)) from None


def clean_after(db: Session, emp: Employee, after: dict, kind: str | None = None) -> dict:
    """The new values that differ from now, checked like the employee form. Raises a field error."""
    from app.routers import employees as emp_router
    after = {k: v for k, v in (after or {}).items() if k in FIELDS}
    cur = snapshot(emp)
    out: dict = {}
    from app.models.department import Department
    from app.schemas.employee import check_plain
    for k in ("designation", "department"):
        if k in after:
            v = str(after[k] or "").strip()[:100]
            if len(v) < 2:
                raise _err(k, f"The new {FIELD_LABELS[k].lower()}")
            try:
                check_plain(v)
            except ValueError as e:
                raise _err(k, str(e)) from None
            out[k] = v
    if "department" in out:                                 # one from Organisation → Departments, switched on
        dept = (db.query(Department).filter(func.lower(Department.name) == out["department"].lower()).first())
        if dept is None or not dept.is_active:
            raise _err("department", f"No active department '{out['department']}': choose one from the list")
        out["department"] = dept.name
    if "location_id" in after:
        v = int(after["location_id"]) if after["location_id"] not in (None, "") else None
        _router_check("location_id", emp_router._check_location, db, v)
        out["location_id"] = v
    if "division_id" in after:
        out["division_id"] = int(after["division_id"]) if after["division_id"] not in (None, "") else None
    if "division_id" in out or "location_id" in out:
        _router_check("division_id", emp_router._check_division, db, out.get("division_id", emp.division_id),
                      out.get("location_id", emp.location_id))
    if "reporting_manager_id" in after:
        v = int(after["reporting_manager_id"]) if after["reporting_manager_id"] not in (None, "") else None
        if v is not None:
            if v == emp.id:
                raise _err("reporting_manager_id", "Someone else: a person cannot report to themselves")
            mgr = db.get(Employee, v)
            if mgr is None or not mgr.is_active:
                raise _err("reporting_manager_id", "That manager was not found, or has left")
            seen, up = set(), mgr
            while up is not None and up.reporting_manager_id and up.id not in seen:     # no loops
                seen.add(up.id)
                if up.reporting_manager_id == emp.id:
                    raise _err("reporting_manager_id", f"{mgr.name} reports to {emp.name} (directly or not)")
                up = db.get(Employee, up.reporting_manager_id)
        out["reporting_manager_id"] = v
    if "grade_id" in after:
        v = int(after["grade_id"]) if after["grade_id"] not in (None, "") else None
        if v is not None:
            g = db.get(PayGrade, v)
            if g is None or not g.is_active:
                raise _err("grade_id", "That pay grade was not found, or is not in use")
        out["grade_id"] = v
    if "pay_basis" in after and after["pay_basis"] not in (None, ""):
        if after["pay_basis"] not in PAY_BASES:
            raise _err("pay_basis", "Monthly, daily, hourly, piece rate, stipend or unpaid")
        out["pay_basis"] = after["pay_basis"]
    for k in ("monthly_salary", "pay_rate"):
        if k in after:
            raw = after[k]
            if raw in (None, ""):
                if k == "monthly_salary":
                    raise _err(k, "The monthly salary (0 if none)")
                out[k] = None
                continue
            try:
                v = round(float(raw), 3)
            except (TypeError, ValueError):
                raise _err(k, "A number") from None
            if not math.isfinite(v) or v < 0 or v > MAX_MONTHLY_SALARY:
                raise _err(k, f"Between 0 and {MAX_MONTHLY_SALARY:,}")
            out[k] = v
    if {"pay_basis", "pay_rate"} & out.keys():
        _router_check("pay_rate", emp_router._check_pay, db, None, out.get("pay_basis", emp.pay_basis),
                      out.get("pay_rate", emp.pay_rate))
    changed = {k: v for k, v in out.items() if not _same(cur.get(k), v)}
    if kind in KIND_NEEDS and not (set(KIND_NEEDS[kind]) & changed.keys()):
        first = KIND_NEEDS[kind][0]
        raise _err(first if kind != "pay_change" else ("monthly_salary" if (out.get("pay_basis") or emp.pay_basis or "monthly")
                                                     in ("monthly", "stipend") else "pay_rate"),
                   {"promotion": "A promotion needs a new designation or pay grade",
                    "transfer": "A transfer needs a new department, site or division",
                    "role_change": "The new designation or department",
                    "pay_change": "The new pay (different from now)",
                    "grade_change": "The new pay grade",
                    "manager_change": "The new manager"}[kind])
    if not changed:
        raise _err("after", "Nothing changes: these are their details now")
    return changed


def _check_date(db: Session, emp: Employee, eff: date | None, fields, exclude_id: int | None = None) -> date:
    from app.services.india_compliance import to_date
    if eff is None:
        raise _err("effective_date", "From which day?")
    t = today()
    if eff < t - timedelta(days=366) or eff > t + timedelta(days=366):
        raise _err("effective_date", "Within a year of today")
    joined = to_date(emp.join_date)
    if joined and eff < joined:
        raise _err("effective_date", f"On or after the joining day ({joined:%d %b %Y})")
    later = [c for c in db.query(JobChange).filter(JobChange.employee_id == emp.id, JobChange.status == "applied",
                                                  JobChange.kind != "edit", JobChange.effective_date > eff)
             if c.id != exclude_id and set(c.after or {}) & set(fields)]
    if later:
        d = max(c.effective_date for c in later)
        raise _err("effective_date", f"A change from {d:%d %b %Y} is already in effect: date this one on or after it")
    return eff


# ─────────────────────────────────────────────────────────────── propose / decide

def propose(db: Session, user: Employee, emp: Employee, kind: str, effective_date: date | None, after: dict,
            reason: str | None = None, request=None) -> JobChange:
    if emp is None:
        raise HTTPException(404, "Employee not found")
    if not can_propose(db, user, emp):
        raise HTTPException(403, "HR, or their manager, proposes a change")
    if kind not in KINDS or kind in ("edit", "rehire"):
        raise _err("kind", "Promotion, transfer, role change, pay change, grade change or new manager")
    if not emp.is_active:
        raise HTTPException(409, f"{emp.name} is not active: use Rehire to bring them back first")
    changed = clean_after(db, emp, after, kind)
    from app.services import field_security                # a line manager never sees pay: they can't set it blind
    blind = [k for k in PAY_FIELDS if k in changed and not field_security.can_see(db, user, k, emp.id)]
    if blind:
        raise _err(blind[0], "Pay is set by pay HR when they approve: leave it out")
    if db.query(JobChange.id).filter(JobChange.employee_id == emp.id, JobChange.status == "pending").first():
        raise HTTPException(409, f"{emp.name} already has a job change waiting for HR: decide or withdraw it first")
    sched = [c for c in db.query(JobChange).filter(JobChange.employee_id == emp.id, JobChange.status == "approved")
             if set(c.after or {}) & set(changed)]
    if sched:                                          # one scheduled change per field at a time
        c = min(sched, key=lambda x: x.effective_date)
        raise HTTPException(409, f"{emp.name} already has a {KIND_LABELS.get(c.kind, c.kind).lower()} approved from "
                                 f"{c.effective_date:%d %b %Y}: cancel it, or propose this after it applies")
    eff = _check_date(db, emp, effective_date, changed.keys())
    cur = snapshot(emp)
    jc = JobChange(employee_id=emp.id, kind=kind, effective_date=eff, before={k: cur.get(k) for k in changed},
                   after=changed, reason=(reason or "").strip()[:500] or None, status="pending", proposed_by=user.id,
                   source="manual")
    db.add(jc)
    db.commit()
    from app.services.audit_service import log_action
    log_action(db, "job_change_proposed", user.id, {"employee_id": emp.id, "kind": kind, "effective_date": eff.isoformat(),
                                                   "after": changed}, request=request, resource_type="employee",
               resource_id=emp.id)
    from app.services import org_scope            # only HR covering them; a pay change: HR with pay access
    pay = any(k in (changed or {}) for k in ("monthly_salary", "pay_rate", "pay_basis"))
    _tell(db, [i for i in org_scope.hr_covering(db, emp, area="pay" if pay else None) if i != user.id],
          "Job change to approve",
          f"{KIND_LABELS[kind]}: {emp.name}, from {eff:%d %b %Y}", "/job-changes", user.id)
    return jc


def _validate_apply(db: Session, emp: Employee, after: dict) -> None:
    """The checks apply() will make, before anything is written (positions may have closed since)."""
    from app.routers import employees as emp_router
    if "location_id" in after:
        _router_check("location_id", emp_router._check_location, db, after["location_id"])
    if "division_id" in after or "location_id" in after:
        _router_check("division_id", emp_router._check_division, db, after.get("division_id", emp.division_id),
                      after.get("location_id", emp.location_id))
    if {"pay_basis", "pay_rate"} & set(after):
        _router_check("pay_rate", emp_router._check_pay, db, None, after.get("pay_basis", emp.pay_basis),
                      after.get("pay_rate", emp.pay_rate))


def approve(db: Session, hr: Employee, jc: JobChange, request=None, letter: bool = True,
            on: date | None = None) -> JobChange:
    if hr.role != "admin":
        raise HTTPException(403, "HR approves job changes")
    if hr.id == jc.employee_id:
        raise HTTPException(403, "Another HR person approves a change for you")
    if jc.status != "pending":
        raise HTTPException(409, f"This change is {STATUS_LABELS.get(jc.status, jc.status).lower()}")
    emp = jc.employee
    _validate_apply(db, emp, jc.after or {})
    jc.status, jc.decided_by, jc.decided_at = "approved", hr.id, datetime.utcnow()
    db.commit()
    from app.services.audit_service import log_action
    log_action(db, "job_change_approved", hr.id, {"employee_id": emp.id, "kind": jc.kind,
                                                 "effective_date": jc.effective_date.isoformat()},
               request=request, resource_type="employee", resource_id=emp.id)
    if letter and jc.kind in LETTER_KINDS:
        jc.letter_document_id = make_letter(db, emp, jc, hr, request)
        db.commit()
    if jc.effective_date <= (on or today()):
        apply(db, jc, hr.id, request)
    else:
        _tell(db, [emp.id], f"{KIND_LABELS[jc.kind]} approved",
              f"From {jc.effective_date:%d %b %Y}: {summary_text(db, jc)}", "/my-profile", hr.id)
    if jc.proposed_by and jc.proposed_by != hr.id:
        _tell(db, [jc.proposed_by], "Job change approved", f"{emp.name}: {KIND_LABELS[jc.kind]}", "/job-changes", hr.id)
    return jc


def reject(db: Session, hr: Employee, jc: JobChange, reason: str | None, request=None) -> JobChange:
    if hr.role != "admin":
        raise HTTPException(403, "HR decides job changes")
    if hr.id == jc.employee_id:
        raise HTTPException(403, "Another HR person decides a change for you")
    if jc.status != "pending":
        raise HTTPException(409, f"This change is {STATUS_LABELS.get(jc.status, jc.status).lower()}")
    reason = (reason or "").strip()
    if len(reason) < 3:
        raise _err("reason", "Say why, so it can be proposed again correctly")
    jc.status, jc.reject_reason, jc.decided_by, jc.decided_at = "rejected", reason[:300], hr.id, datetime.utcnow()
    db.commit()
    from app.services.audit_service import log_action
    log_action(db, "job_change_rejected", hr.id, {"employee_id": jc.employee_id, "kind": jc.kind, "reason": reason[:300]},
               request=request, resource_type="employee", resource_id=jc.employee_id)
    if jc.proposed_by and jc.proposed_by != hr.id:
        _tell(db, [jc.proposed_by], "Job change not approved", f"{jc.employee.name}: {reason[:200]}", "/job-changes", hr.id)
    return jc


def cancel(db: Session, user: Employee, jc: JobChange, request=None) -> JobChange:
    if jc.status == "pending":
        if user.id != jc.proposed_by and user.role != "admin":
            raise HTTPException(403, "Only the person who proposed it, or HR")
    elif jc.status == "approved":
        if user.role != "admin" or user.id == jc.employee_id:
            raise HTTPException(403, "HR cancels an approved change before its date")
    else:
        raise HTTPException(409, f"This change is {STATUS_LABELS.get(jc.status, jc.status).lower()}")
    if jc.source == "structure":
        raise HTTPException(409, "This comes from a salary structure: change the structure from that month instead")
    jc.status = "cancelled"
    db.commit()
    from app.services.audit_service import log_action
    log_action(db, "job_change_cancelled", user.id, {"employee_id": jc.employee_id, "kind": jc.kind},
               request=request, resource_type="employee", resource_id=jc.employee_id)
    return jc


# ─────────────────────────────────────────────────────────────── applying

def _write(db: Session, emp: Employee, after: dict) -> None:
    from app.services import department_service
    _validate_apply(db, emp, after)
    for k, v in after.items():
        if k == "department":
            department_service.assign_by_name(db, emp, v, commit=False, create=False)
        elif k in FIELDS:
            setattr(emp, k, v)


def apply(db: Session, jc: JobChange, by_id: int | None, request=None) -> JobChange:
    """The change takes effect: the employee record is written, audited, arrears worked out."""
    if jc.status != "approved":
        raise HTTPException(409, "Only an approved change is applied")
    emp = jc.employee
    cur = snapshot(emp)
    before = {k: cur.get(k) for k in (jc.after or {})}
    from app.services import employment_history                 # §74: the history takes the change's own date
    employment_history.dated(db, emp.id, jc.effective_date, "job_change", "job_change", jc.id, by_id)
    _write(db, emp, jc.after or {})
    jc.before = before
    jc.status, jc.applied_at = "applied", datetime.utcnow()
    db.flush()
    roster = None
    if "location_id" in (jc.after or {}) and not _same(before.get("location_id"), (jc.after or {}).get("location_id")):
        roster = end_roster(db, emp, jc.effective_date)            # the old site's shift does not travel
    if PAY_FIELDS_SET & set(jc.after or {}):
        items = compute_arrears(db, jc, emp, before)
        jc.arrears = items or None
        jc.arrears_total = round(sum(i["amount"] for i in items), 3) if items else None
    if "grade_id" in (jc.after or {}) and not _same(before.get("grade_id"), (jc.after or {}).get("grade_id")):
        from app.models.journey import Journey
        from app.services import journeys                       # Phase 5: steps by grade follow during onboarding
        for j in db.query(Journey).filter(Journey.employee_id == emp.id, Journey.status == "active"):
            journeys.refit(db, j, by=by_id)
    db.commit()
    from app.services.audit_service import log_action
    log_action(db, "job_change_applied", by_id, {"employee_id": emp.id, "kind": jc.kind, "job_change_id": jc.id,
                                                "effective_date": jc.effective_date.isoformat(), "before": before,
                                                "after": jc.after, "arrears": jc.arrears_total, "roster_ended": roster},
               request=request, resource_type="employee", resource_id=emp.id)
    if jc.source == "structure":                     # a scheduled structure switch: told when it was assigned
        return jc
    text = summary_text(db, jc)
    if roster:
        text += f" Shift: the default shift from {jc.effective_date:%d %b %Y} (was {', '.join(roster)})."
    _tell(db, [emp.id], f"{KIND_LABELS[jc.kind]}: from {jc.effective_date:%d %b %Y}", text, "/my-profile", by_id)
    _send(db, emp, f"your {KIND_LABELS[jc.kind].lower()} is in effect from {jc.effective_date:%d %b %Y}: {text}")
    return jc


PAY_FIELDS_SET = set(PAY_FIELDS)


def end_roster(db: Session, emp: Employee, on: date) -> list[str]:
    """A move to another site: the person's roster entries from `on` end (they take the default shift there,
    until HR rosters them). Returns the shift names ended. Not committed."""
    from app.models.shift import ShiftAssignment
    names = []
    for a in (db.query(ShiftAssignment).filter(ShiftAssignment.employee_id == emp.id)
              .filter((ShiftAssignment.end_date.is_(None)) | (ShiftAssignment.end_date >= on)).all()):
        names.append(a.shift.name if a.shift else f"shift {a.shift_id}")
        if a.start_date >= on:
            db.delete(a)
        else:
            a.end_date = on - timedelta(days=1)
    db.flush()
    return sorted(set(names))


def record_edit(db: Session, emp: Employee, before: dict, by_id: int | None) -> JobChange | None:
    """HR edited the job fields on the employee page: kept in the history (kind "edit", today). Not committed."""
    now = snapshot(emp)
    changed = {k: now[k] for k in FIELDS if not _same(before.get(k), now.get(k))}
    if not changed:
        return None
    ts = datetime.utcnow()
    jc = JobChange(employee_id=emp.id, kind="edit", effective_date=today(), before={k: before.get(k) for k in changed},
                   after=changed, status="applied", proposed_by=by_id, decided_by=by_id, decided_at=ts, applied_at=ts,
                   source="edit", reason="Edited on the employee page")
    db.add(jc)
    return jc


def run_daily(db: Session, today: date | None = None) -> dict:
    """Approved changes whose day has come are applied (hourly job: once each)."""
    on = today or _today()
    out = {"applied": 0, "failed": 0, "revisions": 0}
    due = (db.query(JobChange).filter(JobChange.status == "approved", JobChange.effective_date <= on)
           .order_by(JobChange.effective_date, JobChange.id).all())
    for jc in due:
        try:
            apply(db, jc, jc.decided_by)
            out["applied"] += 1
        except Exception as e:  # noqa: BLE001  (one bad change never stops the others)
            db.rollback()
            out["failed"] += 1
            log.warning("job change %s not applied: %s", jc.id, e)
    from app.services import pay_revision
    out["revisions"] = pay_revision.settle(db)
    return out


# ─────────────────────────────────────────────────────────────── letters

def make_letter(db: Session, emp: Employee, jc: JobChange, hr: Employee, request=None) -> int | None:
    """The letter, made like any other (routers/documents), signed by HR and released to them. Never blocks."""
    try:
        from app.models.document import Document
        from app.routers import documents
        doc_type = LETTER_KINDS[jc.kind]
        after = jc.after or {}
        cur = currency_of(db, emp)
        label = "Rs." if cur == "INR" else cur
        new_vals = {**snapshot(emp), **after}
        eff = jc.effective_date.strftime("%d %B %Y")
        pay_changed = bool(PAY_FIELDS_SET & set(after))
        basis = new_vals.get("pay_basis") or "monthly"
        extra = getattr(jc, "letter_extra", None)           # e.g. a pay revision's one-time bonus
        if doc_type == "promotion_letter":
            note = (f"Your revised pay from {eff} is {label} {pay_of(new_vals):,.2f} {BASIS_LABELS.get(basis, '')}."
                    if pay_changed else None)
            note = " ".join(x for x in (note, extra) if x) or None
            req = documents.DocumentRequest(employee_id=emp.id, document_type=doc_type, effective_date=eff,
                                            new_position=new_vals.get("designation") or emp.designation or "",
                                            revised_salary=f"{pay_of(new_vals):.2f}" if pay_changed else None,
                                            note=note)
        else:
            old_vals = {**snapshot(emp), **(jc.before or {})}
            ob = old_vals.get("pay_basis") or "monthly"
            req = documents.DocumentRequest(employee_id=emp.id, document_type=doc_type, effective_date=eff,
                                            revised_salary=f"{pay_of(new_vals):.2f}",
                                            message=f"{label} {pay_of(old_vals):,.2f} {BASIS_LABELS.get(ob, '')}",
                                            remarks=BASIS_LABELS.get(basis, ""),
                                            note=" ".join(x for x in ((jc.reason if jc.source == "manual" else None), extra)
                                                          if x) or None)
        documents.generate_document(req, request, db, hr)
        doc = (db.query(Document).filter(Document.employee_id == emp.id, Document.document_type == doc_type)
               .order_by(Document.id.desc()).first())
        if doc is None:
            return None
        doc.is_confidential = True                    # pay is private
        db.commit()
        documents.sign_document(doc.id, request, db, hr)
        documents.publish_document(doc.id, request, db, hr)
        return doc.id
    except Exception as e:  # noqa: BLE001  (a letter that can't be made never undoes the approval)
        db.rollback()
        log.warning("job change %s: letter not made: %s", jc.id, e)
        return None


# ─────────────────────────────────────────────────────────────── arrears

def _month_key(y: int, m: int) -> int:
    return y * 12 + m


def compute_arrears(db: Session, jc: JobChange, emp: Employee, before: dict) -> list[dict]:
    """For each month from the effective date whose payroll is final: (new - old) x that month's paid share
    (the stored record's paid days / days; the share of the days from the effective date in its first month).
    HRA follows the record's own HRA / basic ratio. A pay cut is not recovered."""
    from app.models.payroll import PayrollRecord
    eff = jc.effective_date
    new = {k: getattr(emp, k) for k in PAY_FIELDS}
    old = {**new, **{k: v for k, v in before.items() if k in PAY_FIELDS}}
    out = []
    rows = (db.query(PayrollRecord).filter(PayrollRecord.employee_id == emp.id, PayrollRecord.status == "final",
                                           PayrollRecord.run_kind == "regular")
            .order_by(PayrollRecord.year, PayrollRecord.month).all())
    for r in rows:
        if _month_key(r.year, r.month) < _month_key(eff.year, eff.month):
            continue
        dim = r.days_in_month or calendar.monthrange(r.year, r.month)[1]
        frac = 1.0
        if (r.year, r.month) == (eff.year, eff.month):
            frac = (dim - eff.day + 1) / dim
        basis = new.get("pay_basis") or "monthly"
        old_basic = float(r.basic_salary or 0)
        if getattr(r, "structure_id", None) and basis == "monthly":       # 26 D: the whole gross, PF on PF lines
            item = _structure_arrears(db, emp, r, float(new.get("monthly_salary") or 0), dim, frac)
            if item:
                out.append(item)
            continue
        if basis in ("monthly", "stipend"):
            if r.paid_days is not None:
                share = float(r.paid_days) / dim
            else:
                old_sal = float(old.get("monthly_salary") or 0)
                share = old_basic / old_sal if old_sal else 1.0
            new_basic = float(new.get("monthly_salary") or 0) * share
        elif basis == "daily":
            share = float(r.paid_days or 0)
            new_basic = float(new.get("pay_rate") or 0) * share
        elif basis == "hourly":
            share = float(r.active_hours or 0)
            new_basic = float(new.get("pay_rate") or 0) * share
        else:
            continue
        dp = _dp(r.currency)
        basic = round((new_basic - old_basic) * frac, dp)
        if basic <= 0:
            continue
        hra = round(basic * float(r.hra or 0) / old_basic, dp) if old_basic and r.hra else 0.0
        out.append({"year": r.year, "month": r.month, "share": round(share * frac, 4), "basic": basic, "hra": hra,
                    "amount": round(basic + hra, dp)})
    return out


def _structure_arrears(db: Session, emp: Employee, r, new_gross: float, dim: int, frac: float) -> dict | None:
    """A month paid on a salary structure: (new lines - the lines paid) x the paid share; "basic" is the PF part."""
    from app.services import salary_structure as ss
    a = ss.assignment_for(db, emp.id, r.year, r.month)
    if a is None or a.structure is None:
        return None
    comps = a.structure.components or []
    pf_codes = {c["code"] for c in comps if c["kind"] == "earning" and c["pf"]}
    full = ss.compute(comps, new_gross, ss.ctx_for(db, emp, date(r.year, r.month, dim)), a.overrides or {})
    share = float(r.paid_days) / dim if r.paid_days is not None else 1.0
    items = r.earning_items or []
    old_total = float(r.basic_salary or 0) + float(r.hra or 0) + sum(float(i.get("amount") or 0) for i in items)
    old_pf = ((float(r.basic_salary or 0) if "basic" in pf_codes else 0.0) + (float(r.hra or 0) if "hra" in pf_codes else 0.0)
              + sum(float(i.get("amount") or 0) for i in items if i.get("pf")))
    dp = _dp(r.currency)
    total = round((full.gross * share - old_total) * frac, dp)
    if total <= 0:
        return None
    pf_part = round(min(total, max(0.0, (full.pf_wages * share - old_pf) * frac)), dp)
    return {"year": r.year, "month": r.month, "share": round(share * frac, 4), "basic": pf_part,
            "hra": round(total - pf_part, dp), "amount": total}


def _arrears_rows(db: Session, employee_id: int) -> list[JobChange]:
    """Arrears the regular payroll pays (not those an off-cycle payslip took, 26 E)."""
    return (db.query(JobChange).filter(JobChange.employee_id == employee_id, JobChange.status == "applied",
                                       JobChange.arrears_total > 0, JobChange.arrears_record_id.is_(None))
            .order_by(JobChange.effective_date, JobChange.id).all())


def offcycle_arrears(db: Session, employee_id: int, record_id: int | None) -> tuple[float, float, list[dict], list[int]]:
    """26 E: arrears for an off-cycle payslip: its own, and those not stamped to any payroll yet."""
    total = basic = 0.0
    items, ids = [], []
    rows = (db.query(JobChange).filter(JobChange.employee_id == employee_id, JobChange.status == "applied",
                                       JobChange.arrears_total > 0).order_by(JobChange.effective_date, JobChange.id).all())
    for jc in rows:
        mine = record_id is not None and jc.arrears_record_id == record_id
        free = jc.arrears_record_id is None and jc.arrears_year is None
        if not (mine or free) or not jc.arrears:
            continue
        amt = round(sum(a["amount"] for a in jc.arrears), 3)
        basic += sum(a["basic"] for a in jc.arrears)
        total += amt
        names = ", ".join(f"{calendar.month_abbr[a['month']]} {a['year']}" for a in jc.arrears)
        items.append({"job_change_id": jc.id, "label": f"Salary arrears ({names})", "amount": amt,
                      "months": [[a["year"], a["month"]] for a in jc.arrears]})
        ids.append(jc.id)
    return round(total, 3), round(basic, 3), items, ids


def stamp_offcycle_arrears(db: Session, record, ids: list[int]) -> None:
    for jc in db.query(JobChange).filter(JobChange.arrears_record_id == record.id):
        if jc.id not in ids:
            jc.arrears_record_id = jc.arrears_year = jc.arrears_month = None
    for jc in db.query(JobChange).filter(JobChange.id.in_(ids or [-1])):
        jc.arrears_record_id, jc.arrears_year, jc.arrears_month = record.id, record.year, record.month


def arrears_for(db: Session, employee_id: int, year: int, month: int) -> tuple[float, float, list[dict], list[int]]:
    """Arrears paid with this month: (total, of which basic, items, job change ids). Those already stamped
    to it, and unpaid ones for months before it (a month itself recomputed is left out: it pays the new pay)."""
    key = _month_key(year, month)
    total = basic = 0.0
    items, ids = [], []
    for jc in _arrears_rows(db, employee_id):
        months = [a for a in (jc.arrears or []) if _month_key(a["year"], a["month"]) != key]
        if not months:
            continue
        mine = (jc.arrears_year, jc.arrears_month) == (year, month)
        new = jc.arrears_year is None and key > max(_month_key(a["year"], a["month"]) for a in months)
        if not (mine or new):
            continue
        amt = round(sum(a["amount"] for a in months), 3)
        basic += sum(a["basic"] for a in months)
        total += amt
        names = ", ".join(f"{calendar.month_abbr[a['month']]} {a['year']}" for a in months)
        items.append({"job_change_id": jc.id, "label": f"Salary arrears ({names})", "amount": amt,
                      "months": [[a["year"], a["month"]] for a in months]})
        ids.append(jc.id)
    return round(total, 3), round(basic, 3), items, ids


def stamp_arrears(db: Session, employee_id: int, year: int, month: int, ids: list[int]) -> None:
    """At compute: these arrears are paid with year/month (others stamped to it are released); a month
    recomputed after being reopened drops out of its unpaid arrears (it now pays the new pay itself)."""
    for jc in _arrears_rows(db, employee_id):
        if (jc.arrears_year, jc.arrears_month) == (year, month) and jc.id not in ids:
            jc.arrears_year = jc.arrears_month = None
        if jc.arrears_year is None or jc.id in ids:
            keep = [a for a in (jc.arrears or []) if (a["year"], a["month"]) != (year, month)]
            if len(keep) != len(jc.arrears or []):
                jc.arrears = keep or None
                jc.arrears_total = round(sum(a["amount"] for a in keep), 3) if keep else None
        if jc.id in ids:
            jc.arrears_year, jc.arrears_month = year, month


# ─────────────────────────────────────────────────────────────── payroll: the pay in force

def pay_in_month(db: Session, emp: Employee, first: date, last: date) -> dict | None:
    """The pay (basis, monthly salary, rate) in force on each day of first..last, from the applied changes'
    before / after values (HR's direct edits are corrections, not dated, and are left out).
    None: the employee record's pay holds on every day (the payroll is computed exactly as before)."""
    try:
        rows = (db.query(JobChange).filter(JobChange.employee_id == emp.id, JobChange.status == "applied",
                                           JobChange.kind != "edit")
                .order_by(JobChange.effective_date.desc(), JobChange.id.desc()).all())
    except Exception:  # noqa: BLE001  (a database without the table yet: no changes)
        return None
    # A month whose difference was already paid as arrears in another month (it was reopened and is
    # computed again) keeps the old pay: otherwise the rise would be paid twice.
    here = (first.year, first.month)
    paid_elsewhere = {c.id for c in rows if c.arrears_year is not None
                      and (c.arrears_year, c.arrears_month) != here
                      and any((a["year"], a["month"]) == here for a in (c.arrears or []))}
    rows = [c for c in rows if PAY_FIELDS_SET & set(c.after or {})]
    if not any(c.effective_date > first or c.id in paid_elsewhere for c in rows):
        return None
    cur = (emp.pay_basis or "monthly", float(emp.monthly_salary or 0), float(emp.pay_rate or 0))
    days = {}
    d = first
    while d <= last:
        v = {"pay_basis": cur[0], "monthly_salary": cur[1], "pay_rate": cur[2]}
        locked: set = set()                             # fields a newer change in force on d decides
        for c in rows:                                  # newest first: undo each change not in force on d
            keys = [k for k in PAY_FIELDS if k in (c.after or {}) and k in (c.before or {})]
            if c.effective_date > d or (c.id in paid_elsewhere and c.effective_date <= d):
                for k in keys:
                    if k not in locked:
                        v[k] = c.before[k]
            else:
                locked.update(keys)
        days[d] = (v["pay_basis"] or "monthly", float(v["monthly_salary"] or 0), float(v["pay_rate"] or 0))
        d += timedelta(days=1)
    if all(x == cur for x in days.values()):
        return None
    return {"days": days, "last": days[last], "varies": len(set(days.values())) > 1}


class PayView:
    """The employee as payroll sees them in a month whose pay differs from the record's (read-only)."""

    def __init__(self, emp: Employee, basis: str, salary: float, rate: float):
        self._emp = emp
        self.pay_basis, self.monthly_salary, self.pay_rate = basis, salary, rate

    def __getattr__(self, k):
        return getattr(self._emp, k)


# ─────────────────────────────────────────────────────────────── views

def _names(db: Session, jcs: list[JobChange]) -> dict:
    from app.models.location import Location
    from app.models.org import Division
    ids = {"location_id": set(), "division_id": set(), "reporting_manager_id": set(), "grade_id": set(), "people": set()}
    for c in jcs:
        for vals in (c.before or {}, c.after or {}):
            for k in ("location_id", "division_id", "reporting_manager_id", "grade_id"):
                if vals.get(k):
                    ids[k].add(vals[k])
        ids["people"] |= {c.proposed_by, c.decided_by} - {None}
    people = ids["reporting_manager_id"] | ids["people"]
    return {
        "location_id": {x.id: x.name for x in db.query(Location).filter(Location.id.in_(ids["location_id"] or [-1]))},
        "division_id": {x.id: x.name for x in db.query(Division).filter(Division.id.in_(ids["division_id"] or [-1]))},
        "grade_id": {x.id: x.name for x in db.query(PayGrade).filter(PayGrade.id.in_(ids["grade_id"] or [-1]))},
        "people": {x.id: x.name for x in db.query(Employee).execution_options(skip_scope=True)
                   .filter(Employee.id.in_(people or [-1]))},
    }


def _text(field: str, v, names: dict, currency: str) -> str | None:
    if v is None or v == "":
        return None
    if field in ("location_id", "division_id", "grade_id"):
        return names[field].get(v) or f"#{v}"
    if field == "reporting_manager_id":
        return names["people"].get(v) or f"#{v}"
    if field in ("monthly_salary", "pay_rate"):
        return f"{currency} {float(v):,.2f}"
    if field == "pay_basis":
        return str(v).capitalize()
    return str(v)


def summary_text(db: Session, jc: JobChange) -> str:
    names = _names(db, [jc])
    cur = currency_of(db, jc.employee) if jc.employee else "INR"
    parts = []
    for k, v in (jc.after or {}).items():
        parts.append(f"{FIELD_LABELS.get(k, k)} {_text(k, v, names, cur) or '—'}")
    return "; ".join(parts)


def change_view(db: Session, jc: JobChange, viewer: Employee, names: dict | None = None,
                currency: str | None = None) -> dict:
    names = names or _names(db, [jc])
    e = jc.employee
    cur = currency or (currency_of(db, e) if e else "INR")
    after = jc.after or {}
    before = jc.before or {}
    changes = [{"field": k, "label": FIELD_LABELS.get(k, k), "before": before.get(k), "after": after.get(k),
                "before_text": _text(k, before.get(k), names, cur), "after_text": _text(k, after.get(k), names, cur)}
               for k in FIELDS if k in after]
    # Phase 17 C: e.g. an HR assistant; Stage 3: and a line manager (managers never see pay), whose
    # own proposal answered with the person's current salary as "before"
    from app.services import field_security
    pay_hidden = e is not None and viewer.id != e.id and not field_security.can_see(db, viewer, "monthly_salary", e.id)
    if e is not None and viewer.id != e.id:
        for c in changes:
            if c["field"] in PAY_FIELDS_SET and not field_security.can_see(db, viewer, c["field"], e.id):
                c.update(before=field_security.mask(c["field"], c["before"]), after=field_security.mask(c["field"], c["after"]),
                         before_text=field_security.DOTS, after_text=field_security.DOTS)
    warnings = []
    if e is not None and (PAY_FIELDS_SET | {"grade_id"}) & set(after):
        new_vals = {**snapshot(e), **(after if jc.status != "applied" else {})}
        grade = db.get(PayGrade, new_vals.get("grade_id")) if new_vals.get("grade_id") else None
        b = band_check(grade, monthly_equiv(new_vals.get("pay_basis"), new_vals.get("monthly_salary"), new_vals.get("pay_rate")))
        if b["text"] and not pay_hidden:
            warnings.append(b["text"])
    admin = viewer.role == "admin"
    return {
        "id": jc.id, "kind": jc.kind, "kind_label": KIND_LABELS.get(jc.kind, jc.kind),
        "effective_date": jc.effective_date.isoformat() if jc.effective_date else None,
        "status": jc.status, "status_label": STATUS_LABELS.get(jc.status, jc.status),
        "changes": changes, "reason": jc.reason, "reject_reason": jc.reject_reason, "currency": cur,
        "employee": {"id": e.id, "name": e.name, "employee_code": e.employee_code, "department": e.department,
                     "designation": e.designation} if e else None,
        "proposed_by": {"id": jc.proposed_by, "name": names["people"].get(jc.proposed_by)} if jc.proposed_by else None,
        "decided_by": {"id": jc.decided_by, "name": names["people"].get(jc.decided_by)} if jc.decided_by else None,
        "decided_at": jc.decided_at.isoformat() + "Z" if jc.decided_at else None,
        "applied_at": jc.applied_at.isoformat() + "Z" if jc.applied_at else None,
        "created_at": jc.created_at.isoformat() + "Z" if jc.created_at else None,
        "source": jc.source, "revision_id": jc.revision_id, "letter_document_id": jc.letter_document_id,
        "arrears": [] if pay_hidden else (jc.arrears or []), "arrears_total": None if pay_hidden else jc.arrears_total,
        "arrears_paid": f"{jc.arrears_year}-{jc.arrears_month:02d}" if jc.arrears_year else None,
        "warnings": warnings,
        "can_approve": admin and jc.status == "pending" and viewer.id != jc.employee_id,
        "can_cancel": (jc.status == "pending" and (viewer.id == jc.proposed_by or admin))
                      or (jc.status == "approved" and admin and viewer.id != jc.employee_id),
    }


def views(db: Session, rows: list[JobChange], viewer: Employee) -> list[dict]:
    names = _names(db, rows)
    curs: dict = {}
    out = []
    for c in rows:
        if c.employee_id not in curs and c.employee is not None:
            curs[c.employee_id] = currency_of(db, c.employee)
        out.append(change_view(db, c, viewer, names, curs.get(c.employee_id)))
    return out


def listing(db: Session, viewer: Employee, status: str | None = None, employee_id: int | None = None) -> list[dict]:
    from app.core.dependencies import team_member_ids
    q = db.query(JobChange).filter(JobChange.kind != "edit")
    if status in ("pending", "approved", "applied", "rejected", "cancelled"):
        q = q.filter(JobChange.status == status)
    elif status == "open":
        q = q.filter(JobChange.status.in_(OPEN))
    if employee_id:
        q = q.filter(JobChange.employee_id == employee_id)
    if viewer.role != "admin":
        team = team_member_ids(viewer, db) if viewer.role == "manager" else []
        from sqlalchemy import or_
        q = q.filter(or_(JobChange.employee_id.in_(team or [-1]), JobChange.proposed_by == viewer.id))
    rows = q.order_by(JobChange.created_at.desc(), JobChange.id.desc()).limit(500).all()
    return views(db, rows, viewer)


def timeline(db: Session, viewer: Employee, emp: Employee) -> dict:
    """The hire and every change, newest first. The person sees what is decided (in effect, or approved
    for a later day); their manager and HR also see proposals and refusals."""
    from app.services.india_compliance import to_date
    if not can_view(db, viewer, emp.id):
        raise HTTPException(403, "Only the person, their manager or HR")
    own = viewer.id == emp.id and viewer.role != "admin"
    shown = ("applied", "approved") if own else ("applied", "approved", "pending", "rejected")
    rows = (db.query(JobChange).filter(JobChange.employee_id == emp.id, JobChange.status.in_(shown))
            .order_by(JobChange.effective_date.desc(), JobChange.id.desc()).all())
    events = [{"type": "change", **v} for v in views(db, rows, viewer)]
    joined = to_date(emp.join_date)
    if joined:
        events.append({"type": "hire", "id": f"hire-{emp.id}", "kind": "hire", "kind_label": "Joined",
                       "effective_date": joined.isoformat(), "status": "applied", "changes": []})
    grade = db.get(PayGrade, emp.grade_id) if emp.grade_id else None
    b = band_check(grade, monthly_equiv(emp.pay_basis, emp.monthly_salary, emp.pay_rate))
    from app.services import field_security
    if not field_security.can_see(db, viewer, "monthly_salary", emp.id):   # Stage 3: salary = compa x mid
        b = {**b, "compa_ratio": None, "text": None}
        hide = True
    else:
        hide = False
    return {"employee": {"id": emp.id, "name": emp.name, "designation": emp.designation, "department": emp.department},
            "grade": {"id": grade.id, "name": grade.name, "min_pay": None if hide else grade.min_pay,
                      "mid_pay": None if hide else grade.mid_pay, "max_pay": None if hide else grade.max_pay,
                      "currency": grade.currency} if grade else None,
            "compa_ratio": b["compa_ratio"], "band_warning": b["text"], "currency": currency_of(db, emp),
            "events": events}


def _masked_snapshot(db: Session, viewer: Employee, e: Employee) -> dict:
    """Phase 17 C: the person's job fields, pay masked for a viewer without pay access."""
    from app.services import field_security
    return field_security.apply(db, viewer, e.id, {"id": e.id, "name": e.name, "employee_code": e.employee_code,
                                                   **snapshot(e)})


def options(db: Session, viewer: Employee) -> dict:
    """What the propose form offers: the people this viewer may propose for, grades, sites, divisions, managers."""
    from app.core.dependencies import team_member_ids
    from app.models.department import Department
    from app.models.location import Location
    from app.models.org import Division
    q = db.query(Employee).filter(Employee.is_active == True)  # noqa: E712
    if viewer.role != "admin":
        q = q.filter(Employee.id.in_(team_member_ids(viewer, db) or [-1]))
    people = q.order_by(Employee.name).limit(5000).all()
    managers = (db.query(Employee).filter(Employee.is_active == True, Employee.role.in_(("manager", "admin")))  # noqa: E712
                .order_by(Employee.name).limit(2000).all())
    return {
        "people": [_masked_snapshot(db, viewer, e) for e in people],
        "managers": [{"id": m.id, "name": m.name} for m in managers],
        "grades": [grade_view(g) for g in db.query(PayGrade).filter(PayGrade.is_active == True)  # noqa: E712
                   .order_by(PayGrade.mid_pay)],
        "locations": [{"id": x.id, "name": x.name} for x in db.query(Location).filter(Location.is_active == True)  # noqa: E712
                      .order_by(Location.name)],
        "divisions": [{"id": x.id, "name": x.name, "entity_id": x.entity_id}
                      for x in db.query(Division).filter(Division.is_active == True).order_by(Division.name)],  # noqa: E712
        "departments": sorted({d.name for d in db.query(Department).filter(Department.is_active == True)}),  # noqa: E712
        "kinds": {k: v for k, v in KIND_LABELS.items() if k != "edit"},
        "kind_needs": {k: list(v) for k, v in KIND_NEEDS.items()},
        "fields": FIELD_LABELS, "statuses": STATUS_LABELS, "pay_bases": list(PAY_BASES),
    }


# ─────────────────────────────────────────────────────────────── pay grades

def grade_view(g: PayGrade, used: int | None = None) -> dict:
    return {"id": g.id, "name": g.name, "entity_id": g.entity_id, "currency": g.currency, "min_pay": g.min_pay,
            "mid_pay": g.mid_pay, "max_pay": g.max_pay, "is_active": g.is_active, "level": g.level,
            **({"people": used} if used is not None else {})}


def save_grade(db: Session, hr: Employee, data: dict, g: PayGrade | None = None) -> PayGrade:
    from app.models.org import LegalEntity
    name = str(data.get("name") or (g.name if g else "")).strip()[:60]
    if len(name) < 1:
        raise _err("name", "A name, e.g. G3 or Operator II")
    ent_id = data.get("entity_id", g.entity_id if g else None) or None
    ent = db.get(LegalEntity, ent_id) if ent_id else None
    if ent_id and ent is None:
        raise _err("entity_id", "That company was not found")
    cur = str(data.get("currency") or (ent.currency if ent else None) or (g.currency if g else "INR")).upper()[:3]
    if cur not in CURRENCIES:
        raise _err("currency", f"One of {', '.join(CURRENCIES)}")
    vals = {}
    for k in ("min_pay", "mid_pay", "max_pay"):
        raw = data.get(k, getattr(g, k) if g else None)
        try:
            vals[k] = float(raw)
        except (TypeError, ValueError):
            raise _err(k, "A monthly amount") from None
        if not math.isfinite(vals[k]) or vals[k] < 0 or vals[k] > 100_000_000:
            raise _err(k, "0 to 10,00,00,000 a month")
    if not (vals["min_pay"] <= vals["mid_pay"] <= vals["max_pay"]):
        raise _err("mid_pay", "Minimum ≤ mid-point ≤ maximum")
    if vals["mid_pay"] <= 0:
        raise _err("mid_pay", "The mid-point (more than 0)")
    dup = db.query(PayGrade).filter(PayGrade.name == name, PayGrade.entity_id == ent_id)
    if g is not None:
        dup = dup.filter(PayGrade.id != g.id)
    if dup.first():
        raise _err("name", "A grade with this name exists for this company")
    if g is None:
        g = PayGrade(name=name)
        db.add(g)
    g.name, g.entity_id, g.currency = name, ent_id, cur
    g.min_pay, g.mid_pay, g.max_pay = vals["min_pay"], vals["mid_pay"], vals["max_pay"]
    if "is_active" in data and data["is_active"] is not None:
        g.is_active = bool(data["is_active"])
    if "level" in data:                                    # §80: blank clears it
        lv = data["level"]
        if lv is not None and (isinstance(lv, bool) or not isinstance(lv, int) or not 0 <= lv <= 99):
            raise _err("level", "A level from 0 to 99")
        g.level = lv
    db.commit()
    from app.services.audit_service import log_action
    log_action(db, "pay_grade_saved", hr.id, {"grade_id": g.id, "name": g.name, **vals, "currency": cur},
               resource_type="pay_grade", resource_id=g.id)
    return g


def grades(db: Session, include_inactive: bool = False) -> list[dict]:
    from sqlalchemy import func
    used = dict(db.query(Employee.grade_id, func.count(Employee.id)).filter(Employee.is_active == True,  # noqa: E712
                                                                            Employee.grade_id.isnot(None))
                .group_by(Employee.grade_id).all())
    q = db.query(PayGrade)
    if not include_inactive:
        q = q.filter(PayGrade.is_active == True)  # noqa: E712
    return [grade_view(g, used.get(g.id, 0)) for g in q.order_by(PayGrade.currency, PayGrade.mid_pay)]


# ─────────────────────────────────────────────────────────────── inbox

def inbox_items(db: Session, user: Employee) -> list[dict]:
    from app.services.inbox import _iso, _overdue
    out = []
    if user.role == "admin":
        rows = (db.query(JobChange).filter(JobChange.status == "pending", JobChange.employee_id != user.id)
                .order_by(JobChange.created_at).limit(200).all())
        names = _names(db, rows)
        for c in rows:
            if c.employee_id == user.id:
                continue
            e = c.employee
            out.append({"kind": "job_change", "id": c.id, "title": f"{KIND_LABELS.get(c.kind, c.kind)}: {e.name if e else ''}",
                        "subtitle": f"from {c.effective_date:%d %b %Y}"
                                    + (f" · by {names['people'].get(c.proposed_by)}" if c.proposed_by else ""),
                        "employee": {"id": e.id, "name": e.name, "employee_code": e.employee_code} if e else None,
                        "created_at": _iso(c.created_at), "overdue": _overdue(c.created_at), "link": "/job-changes",
                        "actions": [{"action": "approve", "method": "POST", "path": f"/api/job-changes/{c.id}/approve",
                                     "needs_note": False, "label": "Approve"},
                                    {"action": "reject", "method": "POST", "path": f"/api/job-changes/{c.id}/reject",
                                     "needs_note": True, "note_required": True, "label": "Reject"}]})
    from app.services import pay_revision
    out.extend(pay_revision.inbox_items(db, user))
    return out
