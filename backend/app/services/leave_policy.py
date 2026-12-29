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
                  (LEAVE_CARRY_FORWARD: earned 30, casual 0, sick 0; 38: a type's own cap).
  HR approval     a leave longer than LEAVE_HR_APPROVAL_DAYS (3), or unpaid (LOP),
                  needs HR after the manager approves ("pending_hr"); 38: a type may always need HR.
"""
from datetime import date, datetime, time, timedelta

from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.attendance import AttendanceLog
from app.models.employee import Employee
from app.models.holiday import Holiday
from app.models.leave import DAY_LEAVE_TYPES, CompOffCredit, LeaveBalance, LeaveRequest
from app.services import leave_types, location_service
from app.services.shift_service import ShiftResolver

SHORT_MIN_HOURS, SHORT_MAX_HOURS = 0.5, 4.0


# ─────────────────────────────────────────────────────────────── HR approval

def _approvals(db: Session, employee_id: int) -> str | None:
    from app.models.employee import Employee
    from app.services import company_profile
    return company_profile.answer_for(db, db.get(Employee, employee_id), "approvals") if db is not None else None


def needs_hr(req: LeaveRequest, db: Session | None = None) -> bool:
    from sqlalchemy.orm import object_session
    lt = leave_types.get(db or object_session(req), req.leave_type)
    if lt is not None and lt.needs_hr:
        return True
    elig = req.eligibility or {}
    if elig.get("warnings") and not elig.get("override"):     # 38 C: HR checks a warning (gender)
        return True
    if req.leave_type in ("short", "wfh") or (lt is not None and lt.kind in ("short", "wfh")):
        return False                                    # the manager's approval is enough
    if _approvals(db or object_session(req), req.employee_id) == "two":
        return True                                     # 53: "Manager, Then HR" for every leave
    return ((req.days_requested or 0) > settings.LEAVE_HR_APPROVAL_DAYS or bool(req.is_lop)
            or (lt is not None and lt.pays_less))


# ─────────────────────────────────────────────────────────────── short leave

def short_hours(start: time, end: time) -> float:
    return round((datetime.combine(date.min, end) - datetime.combine(date.min, start)).total_seconds() / 3600, 2)


def short_used(db: Session, employee_id: int, year: int, month: int, exclude_id: int | None = None) -> float:
    """Short-leave hours already asked for (pending or approved) in that month, with personal gate passes.
    A request still waiting when its day is over gives its hours back (as a lapsed gate pass)."""
    from sqlalchemy import or_
    first = date(year, month, 1)
    nxt = date(year + (month == 12), month % 12 + 1, 1)
    q = db.query(func.coalesce(func.sum(LeaveRequest.hours), 0.0)).filter(
        LeaveRequest.employee_id == employee_id, LeaveRequest.leave_type == "short",
        or_(LeaveRequest.status == "approved",
            LeaveRequest.status.in_(("pending", "pending_hr")) & (LeaveRequest.start_date >= _today_for(db, employee_id))),
        LeaveRequest.start_date >= first, LeaveRequest.start_date < nxt)
    if exclude_id:
        q = q.filter(LeaveRequest.id != exclude_id)
    from app.services.gate import personal_hours          # roadmap 33: personal gate passes share the hours
    return round(float(q.scalar() or 0) + personal_hours(db, employee_id, year, month), 2)


def _today_for(db: Session, employee_id: int) -> date:
    emp = db.get(Employee, employee_id)
    tz = location_service.timezone_for(db, emp) if emp is not None else location_service.FALLBACK_TIMEZONE
    return location_service.now_in(tz).date()


def not_lapsed(db: Session, viewer: Employee):
    """SQL filter: leave out short leave whose day is over (still waiting)."""
    return or_(LeaveRequest.leave_type != "short", LeaveRequest.start_date >= _today_for(db, viewer.id))


def short_lapsed(db: Session, req: LeaveRequest) -> bool:
    """A short leave still waiting for a decision when its day is over."""
    return (req.leave_type == "short" and req.status in ("pending", "pending_hr")
            and req.start_date < _today_for(db, req.employee_id))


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
    from app.services.attendance_status import site_of
    site = site_of(db, employee)
    holidays = {h.date: h.name for h in db.query(Holiday).filter(Holiday.date >= start, Holiday.date < today)
                if h.location_id is None or h.location_id == site}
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
    if kind == "sick":                                     # §79: Jamaica's sick leave is the entity's rule
        days = _jamaica_days(db, employee_id, kind, year)
        if days is not None:
            return days
    if kind != "earned":
        return leave_types.days_of(db, kind)
    from app.models.employee import Employee
    from app.services import probation                     # Phase 12: earned leave only once confirmed
    if probation.blocks_earned_leave(db, db.get(Employee, employee_id)):
        return 0.0
    from app.services import gulf_payroll, india_compliance, org_scope
    emp = db.get(Employee, employee_id)
    ent = org_scope.entity_of(db, emp) if emp is not None else None
    if not gulf_payroll.is_gulf(ent):
        days = _jamaica_days(db, employee_id, kind, year)
        return leave_types.days_of(db, kind) if days is None else days
    rules = india_compliance.rules_of(ent)
    join = india_compliance.to_date(emp.join_date)
    long = join is not None and (date(year, 1, 1) - join).days >= 5 * 365
    return float(rules["annual_leave_days_after_5y"] if long else rules["annual_leave_days"])


def _jamaica_days(db: Session, employee_id: int, kind: str, year: int) -> float | None:
    """§79: a Jamaican entity's vacation (more after 10 years' service at the start of the year) and sick days."""
    from app.models.employee import Employee
    from app.services import india_compliance, jamaica_payroll, org_scope
    emp = db.get(Employee, employee_id)
    ent = org_scope.entity_of(db, emp) if emp is not None else None
    if not jamaica_payroll.is_jamaica(ent):
        return None
    rules = india_compliance.rules_of(ent)
    if kind == "sick":
        return float(rules.get("sick_leave_days") or 0)
    join = india_compliance.to_date(emp.join_date)
    long = join is not None and jamaica_payroll.service_years(join, date(year, 1, 1)) >= 10
    return float(rules["annual_leave_days_after_10y"] if long else rules["annual_leave_days"])


def carry_caps(db: Session | None = None) -> dict[str, float]:
    """The built-ins' caps from LEAVE_CARRY_FORWARD; with db, every switched-on yearly type (38: its own cap first)."""
    caps = {t: 0.0 for t in DAY_LEAVE_TYPES}
    for part in (settings.LEAVE_CARRY_FORWARD or "").split(","):
        if ":" in part:
            kind, n = part.split(":", 1)
            if kind.strip() in caps:
                try:
                    caps[kind.strip()] = max(0.0, float(n))
                except ValueError:
                    pass
    return leave_types.carry_caps(db, caps) if db is not None else caps


def unused_days(db: Session, emp: Employee, kind: str, year: int, row: LeaveBalance | None) -> float:
    """Days of a year not taken. A balance is first made when it is looked at: without a row nothing was taken, so the
    year's entitlement is left, if the company was already on HR Manager that year."""
    if row is not None:
        return max(0.0, float(row.total_days or 0) - float(row.used_days or 0))
    from app.services import office_mode, org_scope
    ent = org_scope.entity_of(db, emp)
    since = office_mode.go_live_of(ent) or getattr(ent, "created_at", None)
    return entitled_days(db, emp.id, kind, year) if since is not None and since.year <= year else 0.0


def run_year_end(db: Session, year: int) -> dict:
    """Carry each active employee's unused days from `year - 1` into `year`, up
    to the cap per type. Safe to run again: a balance's carried part is
    replaced, not added twice."""
    caps = carry_caps(db)
    cat = leave_types.catalog(db)
    moved, people = 0.0, 0
    emps = db.query(Employee).filter(Employee.is_active == True).all()  # noqa: E712
    ids = [e.id for e in emps]
    bals = {(b.employee_id, b.leave_type, b.year): b for b in db.query(LeaveBalance).filter(
        LeaveBalance.employee_id.in_(ids or [-1]), LeaveBalance.year.in_((year - 1, year)))}
    for emp in emps:
        touched = False
        mine = {t.code for t in leave_types.available(db, emp, cat) if t.yearly}
        off = {c for c, t in cat.items() if t.yearly and not t.active}          # switched off: still carried
        for kind in [c for c in cat if c in mine or c in off]:
            prev = bals.get((emp.id, kind, year - 1))
            cap = caps.get(kind, 0.0)
            unused = unused_days(db, emp, kind, year - 1, prev) if cap > 0 and (prev or kind in mine) else 0.0
            carry = round(min(unused, cap), 2)
            cur = bals.get((emp.id, kind, year))
            if cur is None:
                if kind not in mine and carry <= 0:
                    continue
                cur = LeaveBalance(employee_id=emp.id, leave_type=kind, year=year,
                                   total_days=entitled_days(db, emp.id, kind, year) if kind in mine else 0.0,
                                   used_days=0, lop_days=0, carried_days=0)
                db.add(cur)
                bals[(emp.id, kind, year)] = cur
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

def balance_for(db: Session, employee_id: int, kind: str, year: int, lock: bool = False) -> LeaveBalance:
    q = (db.query(LeaveBalance)
         .filter(LeaveBalance.employee_id == employee_id, LeaveBalance.leave_type == kind, LeaveBalance.year == year))
    bal = (q.with_for_update() if lock else q).first()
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
        if (req.ledger or {}).get("years") or leave_types.kind_of(db, req.leave_type) == "yearly":
            for part in ledger_years(req):
                bal = balance_for(db, req.employee_id, req.leave_type, part["year"])
                bal.used_days = max(0.0, (bal.used_days or 0) - (part["days"] - part["lop"]))
                bal.lop_days = max(0.0, (bal.lop_days or 0) - part["lop"])
        elif req.leave_type == "comp_off":
            restore_comp_off(db, req.employee_id, (req.ledger or {}).get("comp_off"), req.days_requested, req.start_date)
    req.status = "cancelled"
    req.cancelled_by, req.cancelled_at = by_id, datetime.utcnow()
    req.cancel_note = (note or "").strip()[:500] or None
    from app.services import approval_routes                 # §78 A: a routed request's flow ends too
    approval_routes.cancel(db, "leave", req.id, by_id)
    return was
