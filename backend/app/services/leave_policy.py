"""
Phase 5 leave rules: short leave, comp-off, carry-forward, HR's second approval.

  short leave     1-4 hours off on one day (coming late / leaving early), from a
                  monthly allowance (SHORT_LEAVE_HOURS_PER_MONTH, 4 h), not from a
                  day balance. Approved, it excuses that day's late mark and
                  half-day mark (attendance_status).
  comp-off        working a holiday or a weekly off earns 0.5 day (at least the
                  shift's half-day minutes) or 1 day (twice that). The employee
                  claims it, their manager (or HR) approves it; it expires
                  COMP_OFF_EXPIRY_DAYS after the day worked, and is used FIFO by
                  expiry by a "comp_off" leave.
  carry-forward   at the new year, each type's unused days carry over up to a cap
                  (LEAVE_CARRY_FORWARD: earned 30, casual 0, sick 0).
  HR approval     a leave longer than LEAVE_HR_APPROVAL_DAYS (3), or unpaid (LOP),
                  needs HR after the manager approves ("pending_hr").
"""
from datetime import date, datetime, time, timedelta

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.attendance import AttendanceLog
from app.models.employee import Employee
from app.models.holiday import Holiday
from app.models.leave import DAY_LEAVE_TYPES, LEAVE_DEFAULTS, CompOffCredit, LeaveBalance, LeaveRequest
from app.services import location_service
from app.services.shift_service import ShiftResolver

SHORT_MIN_HOURS, SHORT_MAX_HOURS = 0.5, 4.0


# ─────────────────────────────────────────────────────────────── HR approval

def needs_hr(req: LeaveRequest) -> bool:
    if req.leave_type in ("short", "wfh"):              # the manager's approval is enough
        return False
    return (req.days_requested or 0) > settings.LEAVE_HR_APPROVAL_DAYS or bool(req.is_lop)


# ─────────────────────────────────────────────────────────────── short leave

def short_hours(start: time, end: time) -> float:
    return round((datetime.combine(date.min, end) - datetime.combine(date.min, start)).total_seconds() / 3600, 2)


def short_used(db: Session, employee_id: int, year: int, month: int, exclude_id: int | None = None) -> float:
    """Short-leave hours already asked for (pending or approved) in that month, with personal gate passes."""
    first = date(year, month, 1)
    nxt = date(year + (month == 12), month % 12 + 1, 1)
    q = db.query(func.coalesce(func.sum(LeaveRequest.hours), 0.0)).filter(
        LeaveRequest.employee_id == employee_id, LeaveRequest.leave_type == "short",
        LeaveRequest.status.in_(("pending", "pending_hr", "approved")),
        LeaveRequest.start_date >= first, LeaveRequest.start_date < nxt)
    if exclude_id:
        q = q.filter(LeaveRequest.id != exclude_id)
    from app.services.gate import personal_hours          # roadmap 33: personal gate passes share the hours
    return round(float(q.scalar() or 0) + personal_hours(db, employee_id, year, month), 2)


def short_allowance(db: Session, employee_id: int, year: int, month: int) -> dict:
    used = short_used(db, employee_id, year, month)
    total = float(settings.SHORT_LEAVE_HOURS_PER_MONTH)
    return {"year": year, "month": month, "hours_per_month": total, "used_hours": used,
            "remaining_hours": max(0.0, round(total - used, 2))}


def check_short(db: Session, employee_id: int, day: date, start: time | None, end: time | None) -> float:
    """The hours of a short-leave request, or ValueError with what is wrong."""
    if start is None or end is None:
        raise ValueError("A short leave needs a start and an end time (e.g. 10:00 to 12:00).")
    hours = short_hours(start, end)
    if hours < SHORT_MIN_HOURS or hours > SHORT_MAX_HOURS:
        raise ValueError(f"A short leave is {SHORT_MIN_HOURS:g} to {SHORT_MAX_HOURS:g} hours (this is {hours:g} h).")
    left = short_allowance(db, employee_id, day.year, day.month)["remaining_hours"]
    if hours > left:
        raise ValueError(f"Only {left:g} h of short leave left in {day:%B} "
                         f"({settings.SHORT_LEAVE_HOURS_PER_MONTH:g} h a month).")
    return hours


# ─────────────────────────────────────────────────────────────── comp-off

def comp_off_available(db: Session, employee_id: int, on: date) -> float:
    rows = (db.query(CompOffCredit)
            .filter(CompOffCredit.employee_id == employee_id, CompOffCredit.status == "approved",
                    CompOffCredit.expires_on >= on).all())
    return round(sum(max(0.0, r.days - (r.used_days or 0)) for r in rows), 2)


def consume_comp_off(db: Session, employee_id: int, days: float, on: date) -> list[dict]:
    """Take `days` from the credits valid on `on`, the earliest to expire first. Returns [{id, days}] taken."""
    left, taken = days, []
    rows = (db.query(CompOffCredit)
            .filter(CompOffCredit.employee_id == employee_id, CompOffCredit.status == "approved",
                    CompOffCredit.expires_on >= on)
            .order_by(CompOffCredit.expires_on, CompOffCredit.id).all())
    for r in rows:
        if left <= 0:
            break
        take = min(left, r.days - (r.used_days or 0))
        if take > 0:
            r.used_days = (r.used_days or 0) + take
            left -= take
            taken.append({"id": r.id, "days": take})
    if left > 1e-9:
        raise ValueError(f"Not enough comp-off: {comp_off_available(db, employee_id, on):g} day(s) left.")
    return taken


def restore_comp_off(db: Session, employee_id: int, taken: list[dict] | None, days: float, on: date) -> None:
    """37 A1: give a cancelled leave's comp-off back to the credits it came from (older leave: by expiry)."""
    if taken:
        for t in taken:
            r = db.get(CompOffCredit, t["id"])
            if r is not None:
                r.used_days = max(0.0, (r.used_days or 0) - float(t["days"]))
        return
    left = days
    rows = (db.query(CompOffCredit)
            .filter(CompOffCredit.employee_id == employee_id, CompOffCredit.status == "approved",
                    CompOffCredit.expires_on >= on, CompOffCredit.used_days > 0)
            .order_by(CompOffCredit.expires_on, CompOffCredit.id).all())
    for r in rows:
        if left <= 0:
            break
        back = min(left, r.used_days or 0)
        r.used_days -= back
        left -= back


def comp_off_balance(db: Session, employee_id: int, today: date) -> dict:
    rows = (db.query(CompOffCredit)
            .filter(CompOffCredit.employee_id == employee_id, CompOffCredit.status == "approved").all())
    valid = [r for r in rows if r.expires_on >= today]
    total = sum(r.days for r in valid)
    used = sum(r.used_days or 0 for r in valid)
    return {"total_days": round(total, 2), "used_days": round(used, 2), "remaining_days": round(total - used, 2),
            "next_expiry": min((r.expires_on for r in valid if r.days - (r.used_days or 0) > 0), default=None)}


def _worked(log: AttendanceLog) -> int:
    from app.services.payroll_service import worked_minutes_of   # payroll imports attendance code
    return worked_minutes_of(log)


def comp_off_eligible(db: Session, employee: Employee, today: date | None = None) -> list[dict]:
    """Holidays and weekly offs the employee worked in the last COMP_OFF_EXPIRY_DAYS
    days, not yet claimed (a rejected claim can't be made again)."""
    if today is None:
        loc = location_service.location_for(db, employee)
        today = location_service.now_in(loc.timezone if loc else location_service.FALLBACK_TIMEZONE).date()
    start = today - timedelta(days=settings.COMP_OFF_EXPIRY_DAYS)
    logs = (db.query(AttendanceLog)
            .filter(AttendanceLog.employee_id == employee.id, AttendanceLog.date >= start,
                    AttendanceLog.date < today).order_by(AttendanceLog.date).all())
    if not logs:
        return []
    claimed = {c.worked_date for c in db.query(CompOffCredit).filter(CompOffCredit.employee_id == employee.id)}
    holidays = {h.date: h.name for h in db.query(Holiday).filter(Holiday.date >= start, Holiday.date < today)
                if h.location_id is None or h.location_id == employee.location_id}
    shifts = ShiftResolver(db).prefetch([employee.id])
    out = []
    for log in logs:
        if log.date in claimed:
            continue
        p = shifts.policy(employee.id, log.date)
        if log.date in holidays:
            why = f"Holiday: {holidays[log.date]}"
        elif log.is_holiday:
            why = "Holiday"
        elif p.is_off(log.date):
            why = "Weekly off"
        else:
            continue
        mins = _worked(log)
        days = 1.0 if mins >= 2 * p.half_day_minutes else 0.5 if mins >= p.half_day_minutes else 0.0
        if days:
            out.append({"date": log.date.isoformat(), "reason": why, "worked_minutes": mins, "days": days,
                        "expires_on": (log.date + timedelta(days=settings.COMP_OFF_EXPIRY_DAYS)).isoformat()})
    return out


# ─────────────────────────────────────────────────────────────── carry-forward

def entitled_days(db: Session, employee_id: int, kind: str, year: int) -> float:
    """A new balance's days: the default, except annual (earned) leave in a UAE /
    Saudi entity, which follows the country (Phase 6 C: UAE 30; KSA 21, 30 after
    5 years' service at the start of the year). Interns and apprentices: their own set
    (services/internship.leave_days)."""
    from app.services import internship
    own = internship.leave_days(db, employee_id, kind, year)
    if own is not None:
        return own
    return prorated(db, employee_id, year, _full_year_days(db, employee_id, kind, year))


def prorated(db: Session, employee_id: int, year: int, days: float) -> float:
    """37 B2: a joiner gets the months left in their joining year (from the joining month), to 0.5 day."""
    from app.models.employee import Employee
    from app.services import india_compliance
    emp = db.get(Employee, employee_id)
    join = india_compliance.to_date(emp.join_date) if emp is not None else None
    if join is None or join.year < year:
        return days
    if join.year > year:
        return 0.0
    share = days * (13 - join.month) / 12
    return float(int(share * 2 + 0.5)) / 2


def _full_year_days(db: Session, employee_id: int, kind: str, year: int) -> float:
    if kind != "earned":
        return float(LEAVE_DEFAULTS[kind])
    from app.models.employee import Employee
    from app.services import probation                     # Phase 12: earned leave only once confirmed
    if probation.blocks_earned_leave(db, db.get(Employee, employee_id)):
        return 0.0
    from app.services import gulf_payroll, india_compliance, org_scope
    emp = db.get(Employee, employee_id)
    ent = org_scope.entity_of(db, emp) if emp is not None else None
    if not gulf_payroll.is_gulf(ent):
        return float(LEAVE_DEFAULTS[kind])
    rules = india_compliance.rules_of(ent)
    join = india_compliance.to_date(emp.join_date)
    long = join is not None and (date(year, 1, 1) - join).days >= 5 * 365
    return float(rules["annual_leave_days_after_5y"] if long else rules["annual_leave_days"])


def carry_caps() -> dict[str, float]:
    caps = {t: 0.0 for t in DAY_LEAVE_TYPES}
    for part in (settings.LEAVE_CARRY_FORWARD or "").split(","):
        if ":" in part:
            kind, n = part.split(":", 1)
            if kind.strip() in caps:
                try:
                    caps[kind.strip()] = max(0.0, float(n))
                except ValueError:
                    pass
    return caps


def run_year_end(db: Session, year: int) -> dict:
    """Carry each active employee's unused days from `year - 1` into `year`, up
    to the cap per type. Safe to run again: a balance's carried part is
    replaced, not added twice."""
    caps = carry_caps()
    moved, people = 0.0, 0
    for emp in db.query(Employee).filter(Employee.is_active == True).all():  # noqa: E712
        touched = False
        for kind in DAY_LEAVE_TYPES:
            prev = (db.query(LeaveBalance)
                    .filter_by(employee_id=emp.id, leave_type=kind, year=year - 1).first())
            unused = max(0.0, (prev.total_days or 0) - (prev.used_days or 0)) if prev else 0.0
            carry = round(min(unused, caps[kind]), 2)
            cur = db.query(LeaveBalance).filter_by(employee_id=emp.id, leave_type=kind, year=year).first()
            if cur is None:
                cur = LeaveBalance(employee_id=emp.id, leave_type=kind, year=year,
                                   total_days=entitled_days(db, emp.id, kind, year), used_days=0, lop_days=0,
                                   carried_days=0)
                db.add(cur)
            if (cur.carried_days or 0) != carry:
                cur.total_days = (cur.total_days or 0) - (cur.carried_days or 0) + carry
                cur.carried_days = carry
                touched = True
            moved += carry
        people += touched
    db.commit()
    return {"year": year, "from_year": year - 1, "caps": caps, "employees_changed": people,
            "days_carried": round(moved, 2)}


# ─────────────────────────────────────────────────────────────── cancel (37 A1)

def balance_for(db: Session, employee_id: int, kind: str, year: int) -> LeaveBalance:
    bal = (db.query(LeaveBalance)
           .filter(LeaveBalance.employee_id == employee_id, LeaveBalance.leave_type == kind, LeaveBalance.year == year)
           .first())
    if bal is None:
        bal = LeaveBalance(employee_id=employee_id, leave_type=kind, year=year,
                           total_days=entitled_days(db, employee_id, kind, year), used_days=0, lop_days=0)
        db.add(bal)
        db.flush()
    return bal


def ledger_years(req: LeaveRequest) -> list[dict]:
    """The days per year a leave takes (older requests: all in the start year)."""
    years = (req.ledger or {}).get("years")
    if years:
        return years
    return [{"year": req.start_date.year, "days": req.days_requested or 0, "lop": req.lop_days or 0}]


def cancel(db: Session, req: LeaveRequest, by_id: int | None, note: str | None) -> str:
    """Mark it cancelled; an approved leave gives its days back. Returns the status it had. No commit."""
    was = req.status
    if was == "approved":
        if req.leave_type in DAY_LEAVE_TYPES:
            for part in ledger_years(req):
                bal = balance_for(db, req.employee_id, req.leave_type, part["year"])
                bal.used_days = max(0.0, (bal.used_days or 0) - (part["days"] - part["lop"]))
                bal.lop_days = max(0.0, (bal.lop_days or 0) - part["lop"])
        elif req.leave_type == "comp_off":
            restore_comp_off(db, req.employee_id, (req.ledger or {}).get("comp_off"), req.days_requested, req.start_date)
    req.status = "cancelled"
    req.cancelled_by, req.cancelled_at = by_id, datetime.utcnow()
    req.cancel_note = (note or "").strip()[:500] or None
    return was
