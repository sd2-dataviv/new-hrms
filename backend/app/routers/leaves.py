from datetime import date, datetime, timedelta
from typing import List, Literal, Optional

from pydantic import BaseModel, Field

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from sqlalchemy.orm import Session, joinedload

from app.core.database import get_db
from app.core.dependencies import (
    custom_role_guard,
    ensure_self_or_admin,
    get_current_user,
    is_manager_of,
    require_admin,
    require_permission,
)
from app.core.permissions import TEAM_LEAVE_APPROVE
from app.models.employee import Employee
from app.models.leave import CompOffCredit, LeaveBalance, LeaveRequest
from app.schemas.leave import (
    CompOffClaimIn,
    DecisionIn,
    LeaveBalanceResponse,
    LeaveRequestCreate,
    LeaveRequestResponse,
    YearEndIn,
)
from app.services.audit_service import LEAVE_APPROVED, LEAVE_REJECTED, log_action
from app.services import company_profile                 # 53
from app.services.excel import XLSX
from app.services import leave_policy, leave_types, location_service
from app.services import approval_routes                 # §78 A
from app.services.notification_service import notify
from app.services.shift_service import ShiftResolver

router = APIRouter(prefix="/leaves", tags=["Leaves"])


def _ensure_can_decide(req: LeaveRequest, current_user: Employee, db: Session) -> None:
    """A manager may decide only on their own reports' requests.

    Also blocks self-approval: holding the permission is not enough if the
    request is your own, or a manager could sign off their own leave.
    """
    if current_user.role == "admin":
        from app.core.dependencies import ensure_hr_not_deciding_own
        ensure_hr_not_deciding_own(db, current_user, req.employee_id, "leave request")
        return
    if req.employee_id == current_user.id:
        raise HTTPException(status_code=403, detail="You cannot decide on your own leave request")
    if not is_manager_of(current_user, req.employee_id, db):
        raise HTTPException(status_code=403, detail="This employee is not one of your direct reports")


def _count_working_days(db: Session, employee_id: int, start: date, end: date, calendar: bool = False,
                        skip: set | None = None) -> int:
    """Count days between start and end (inclusive), excluding the weekly offs
    of the employee's shift on each day (default shift: Sunday). 38 B: a calendar-day type counts every day.
    38 C: `skip`, the holidays of a type that doesn't charge them."""
    if calendar:
        return (end - start).days + 1
    shifts = ShiftResolver(db)
    days, current = 0, start
    while current <= end:
        if not shifts.is_off(employee_id, current) and current not in (skip or ()):
            days += 1
        current += timedelta(days=1)
    return days


def _holidays_of(db: Session, emp: Employee, start: date, end: date) -> set:
    """38 C: the company holidays at their site in the range."""
    from app.services import attendance_status
    return attendance_status.holiday_dates(db, emp, start, end)


def _year_without_holidays(db: Session, emp: Employee, start: date, end: date) -> int | None:
    """42: a year in the range with no holidays at their site while an earlier year has some (list not added yet)."""
    from sqlalchemy import extract, or_
    from app.models.holiday import Holiday
    from app.services import attendance_status
    site = attendance_status.site_of(db, emp)
    years = {int(y) for (y,) in db.query(extract("year", Holiday.date)).filter(
        or_(Holiday.location_id.is_(None), Holiday.location_id == site)).distinct()}
    if not years:
        return None                                    # this company keeps no holiday list
    return next((y for y in range(start.year, end.year + 1) if y not in years and y > min(years)), None)


def _tell_hr_holidays(db: Session, emp: Employee, year: int) -> None:
    """Once a week per HR person and year: someone tried to book leave in a year with no holidays."""
    from app.models.notification import Notification
    from app.services import org_scope
    title = f"Add the {year} holidays"
    since = datetime.utcnow() - timedelta(days=7)
    for hr_id in org_scope.hr_covering(db, emp):
        if db.query(Notification.id).filter(Notification.employee_id == hr_id, Notification.title == title,
                                            Notification.created_at >= since).first():
            continue
        notify(db, hr_id, title=title, category="leave", link="/attendance?holidays=1",
               message=f"{emp.name} tried to book leave in {year}, which has no holidays yet. Leave for {year} "
                       f"opens once they are added (Attendance, Holidays: Copy From {year - 1}).")


def _get_or_create_balance(db: Session, employee_id: int, leave_type: str, year: int) -> LeaveBalance:
    return leave_policy.balance_for(db, employee_id, leave_type, year)


BACKDATE_DAYS = 31          # leave for a past absence (e.g. sick leave) can be filed this far back


def _year_parts(db: Session, employee_id: int, start: date, end: date, days: float,
                calendar: bool = False, skip: set | None = None) -> list[tuple[int, float]]:
    """37 B2: the working days in each calendar year of the range (a half day: one part of 0.5)."""
    if start.year == end.year:
        return [(start.year, days)]
    parts = []
    for y in range(start.year, end.year + 1):
        n = _count_working_days(db, employee_id, max(start, date(y, 1, 1)), min(end, date(y, 12, 31)), calendar,
                                skip)
        if n:
            parts.append((y, float(n)))
    return parts


def _split_lop(db: Session, employee_id: int, kind: str, parts, held: dict | None = None,
               lock: bool = False) -> list[dict]:
    """Each year's days against that year's balance (less `held`, days still waiting): what is over it is LOP."""
    out = []
    for y, n in parts:
        bal = leave_policy.balance_for(db, employee_id, kind, y, lock=lock)
        remaining = max(0.0, bal.total_days - bal.used_days - (held or {}).get(y, 0.0))
        out.append({"year": y, "days": n, "lop": max(0.0, n - remaining)})
    return out


def _held(db: Session, employee_id: int, kind: str, exclude_id: int | None = None) -> dict[int, float]:
    """The paid days per year of this type's requests still waiting for a decision."""
    q = db.query(LeaveRequest).filter(LeaveRequest.employee_id == employee_id, LeaveRequest.leave_type == kind,
                                      LeaveRequest.status.in_(("pending", "pending_hr")))
    if exclude_id:
        q = q.filter(LeaveRequest.id != exclude_id)
    out: dict[int, float] = {}
    for r in q:
        for p in leave_policy.ledger_years(r):
            out[p["year"]] = out.get(p["year"], 0.0) + float(p["days"]) - float(p["lop"] or 0)
    return out


def _hr_approvers(db: Session, emp: Employee) -> list[int]:
    """HR whose companies cover this person and who may approve leave."""
    from app.core.permissions import LEAVE_APPROVE, permissions_for_user
    from app.services import org_scope
    ids = org_scope.hr_covering(db, emp)
    rows = db.query(Employee).execution_options(skip_scope=True).filter(Employee.id.in_(ids or [-1])).all()
    return [h.id for h in rows if LEAVE_APPROVE in permissions_for_user(h)]


def _off_between(db: Session, emp: Employee, a: date, b: date, shifts: ShiftResolver) -> bool:
    """Every day strictly between a and b is a weekly off or a holiday (none between: next to each other)."""
    from app.services import attendance_status
    if (b - a).days > 10:
        return False
    hol = attendance_status.holiday_dates(db, emp, a + timedelta(days=1), b - timedelta(days=1))
    d = a + timedelta(days=1)
    while d < b:
        if d not in hol and not shifts.is_off(emp.id, d):
            return False
        d += timedelta(days=1)
    return True


def _event_days(db: Session, emp: Employee, code: str, start: date, end: date) -> tuple[float, list]:
    """A per-event type: the days of its waiting or approved requests right next to these dates (one event)."""
    pool = (db.query(LeaveRequest)
            .filter(LeaveRequest.employee_id == emp.id, LeaveRequest.leave_type == code,
                    LeaveRequest.status.in_(("pending", "pending_hr", "approved")),
                    LeaveRequest.end_date >= start - timedelta(days=400),
                    LeaveRequest.start_date <= end + timedelta(days=400)).all())
    shifts, chain, lo, hi, grew = ShiftResolver(db), [], start, end, True
    while grew:
        grew = False
        for r in pool:
            if r in chain:
                continue
            if (r.start_date <= hi and r.end_date >= lo) or (
                    r.end_date < lo and _off_between(db, emp, r.end_date, lo, shifts)) or (
                    r.start_date > hi and _off_between(db, emp, hi, r.start_date, shifts)):
                chain.append(r)
                lo, hi, grew = min(lo, r.start_date), max(hi, r.end_date), True
    return sum(float(r.days_requested or 0) for r in chain), chain


def _bad(field: str, msg: str) -> HTTPException:
    return HTTPException(422, [{"loc": ["body", field], "msg": msg, "type": "value_error"}])


def _employment_window(emp: Employee, start: date, end: date) -> None:
    """Leave only between joining and the last working day."""
    from app.services import india_compliance
    join = india_compliance.to_date(emp.join_date)
    if join is not None and start < join:
        raise _bad("start_date", f"{emp.name} joins on {join:%d %b %Y}: leave can start from then")
    lwd = getattr(emp, "last_working_day", None)
    if lwd is not None and end > lwd:
        raise _bad("start_date" if start > lwd else "end_date",
                   f"{emp.name}'s last working day is {lwd:%d %b %Y}: leave can't go past it")


def _subject(db: Session, employee_id: int | None, user: Employee) -> Employee:
    """Who the leave is for: yourself, or (HR / their manager) someone else."""
    if not employee_id or employee_id == user.id:
        return user
    emp = db.query(Employee).filter(Employee.id == employee_id, Employee.is_active == True).first()  # noqa: E712
    if emp is None:
        raise HTTPException(status_code=404, detail="Employee not found")
    if user.role != "admin" and not is_manager_of(user, emp.id, db):
        raise HTTPException(status_code=403, detail="Only HR or their manager can file leave for someone")
    return emp


def _ensure_open_months(db: Session, employee_id: int, start: date, end: date) -> None:
    """A month whose payroll is final, or whose attendance is signed off, takes no more leave."""
    from app.models.payroll import PayrollRecord
    from app.services import timesheet_service
    d = start.replace(day=1)
    while d <= end:
        final = (db.query(PayrollRecord.id).filter(PayrollRecord.employee_id == employee_id, PayrollRecord.year == d.year,
                                                    PayrollRecord.month == d.month, PayrollRecord.status == "final",
                                                    PayrollRecord.run_kind == "regular").first())
        if final is not None:
            raise HTTPException(status_code=409, detail=f"{d:%B %Y}'s payroll is final: reopen it before changing leave")
        timesheet_service.ensure_unlocked(db, employee_id, max(d, start))
        d = (d + timedelta(days=32)).replace(day=1)


# ── Request Leave ─────────────────────────────────────────────────────────────

@router.post("/request", response_model=LeaveRequestResponse, status_code=201)
def request_leave(
    payload: LeaveRequestCreate,
    request: Request,
    db: Session = Depends(get_db),
    current_user: Employee = Depends(get_current_user),
):
    return _file_leave(payload, request, db, current_user)


class UnpaidAbsenceIn(BaseModel):
    employee_id: int
    start_date: date
    end_date: date
    half_day: Optional[Literal["first", "second"]] = None
    reason: str = Field(..., min_length=3, max_length=500)


@router.post("/unpaid-absence", response_model=LeaveRequestResponse, status_code=201)
def mark_unpaid_absence(payload: UnpaidAbsenceIn, request: Request, db: Session = Depends(get_db),
                        current_user: Employee = Depends(require_admin)):
    """45 D: HR marks days as unpaid (fixed-salary offices: a day not worked and not on leave). Recorded as
    an approved Unpaid Leave; the employee is told with the reason."""
    if payload.end_date < payload.start_date:
        raise _bad("end_date", "The end is on or after the start")
    if payload.half_day and payload.start_date != payload.end_date:
        raise _bad("half_day", "A half day is one day")
    body = LeaveRequestCreate(employee_id=payload.employee_id, leave_type="unpaid", start_date=payload.start_date,
                              end_date=payload.end_date, half_day=payload.half_day, reason=payload.reason.strip())
    return _file_leave(body, request, db, current_user, mark_unpaid=True)


def _file_leave(payload: LeaveRequestCreate, request: Request, db: Session, current_user: Employee,
                mark_unpaid: bool = False):
    emp = _subject(db, payload.employee_id, current_user)
    lt = leave_types.for_request(db, emp, payload.leave_type)          # 38 A: from the table, for their company
    if payload.half_day and not lt.half_day_allowed:
        raise HTTPException(422, [{"loc": ["body", "half_day"], "msg": f"{lt.name()} is taken in whole days",
                                   "type": "value_error"}])
    today = location_service.now_in(location_service.timezone_for(db, emp)).date()
    if (today - payload.start_date).days > BACKDATE_DAYS:
        raise HTTPException(status_code=400, detail=f"Leave can be filed up to {BACKDATE_DAYS} days back")
    if payload.end_date > date(today.year + 1, 12, 31):          # 37 B2: this year and next only
        raise HTTPException(status_code=400, detail=f"Leave can be booked up to 31 Dec {today.year + 1}")
    _employment_window(emp, payload.start_date, payload.end_date)
    _ensure_open_months(db, emp.id, payload.start_date, payload.end_date)
    if lt.skips_holidays and (gap := _year_without_holidays(db, emp, payload.start_date, payload.end_date)):
        if current_user.role == "admin":
            raise HTTPException(400, f"Add the {gap} holidays first (Attendance, Holidays): leave in {gap} "
                                     f"can't be counted without them.")
        _tell_hr_holidays(db, emp, gap)
        raise HTTPException(400, f"The {gap} holidays aren't set up yet, so leave in {gap} can't be counted. "
                                 f"HR has been told: try again once they are added.")
    skip = (_holidays_of(db, emp, payload.start_date, payload.end_date)
            if lt.skips_holidays or lt.kind == "short" else None)          # no hours off on a holiday
    days = _count_working_days(db, emp.id, payload.start_date, payload.end_date, lt.calendar, skip)
    if days == 0:
        raise HTTPException(status_code=400, detail="No working days in the selected range: weekly offs"
                                                    + (" and holidays" if skip else "") + " aren't counted")
    if payload.half_day:
        days = 0.5          # one working day (the schema checks start == end), half of it
    hours = None
    if lt.kind == "short":
        if payload.start_date < today:                       # asked before, as a gate pass
            raise _bad("start_date", "A short leave is for today or a later day")
        try:
            hours = leave_policy.check_short(db, emp.id, payload.start_date,
                                             payload.start_time, payload.end_time)
        except ValueError as err:
            raise HTTPException(status_code=400, detail=str(err))
        days = 0.0          # hours, not days: no day balance is used

    # Reject a request that overlaps an existing pending/approved one. Two ranges
    # overlap iff each starts on or before the other ends.
    overlaps = (
        db.query(LeaveRequest)
        .filter(
            LeaveRequest.employee_id == emp.id,
            LeaveRequest.status.in_(("pending", "pending_hr", "approved")),
            LeaveRequest.start_date <= payload.end_date,
            LeaveRequest.end_date >= payload.start_date,
        )
        .order_by(LeaveRequest.start_date)
        .all()
    )
    # 42: the other half of a day with a half-day leave can be a second request
    overlap = next((o for o in overlaps if not (payload.half_day and o.half_day and o.half_day != payload.half_day
                                                 and o.leave_type != "short")), None)
    if overlap and overlap.half_day and payload.half_day:
        raise HTTPException(400, f"The {overlap.half_day} half of {overlap.start_date:%d %b %Y} already has a "
                                 f"{overlap.status} leave request")
    if overlap:
        raise HTTPException(
            status_code=400,
            detail=f"This range overlaps an existing {overlap.status} leave request "
                   f"({overlap.start_date} to {overlap.end_date})",
        )

    if not payload.half_day and lt.kind not in ("short", "wfh"):    # a check-in: that day was worked
        from app.models.attendance import AttendanceLog
        came = (db.query(AttendanceLog.date).filter(AttendanceLog.employee_id == emp.id,
                                                    AttendanceLog.date >= payload.start_date,
                                                    AttendanceLog.date <= payload.end_date,
                                                    AttendanceLog.login_time.isnot(None))
                .order_by(AttendanceLog.date).first())
        if came is not None:
            raise HTTPException(409, f"{'You' if emp.id == current_user.id else emp.name} checked in on "
                                     f"{came[0]:%d %b %Y}: a full-day leave can't cover a day at work "
                                     "(a half day can)")
    if not payload.half_day and lt.kind != "short":            # 42: a gate pass means a day at work
        from app.models.gate import GatePass
        gp = (db.query(GatePass).filter(GatePass.employee_id == emp.id, GatePass.day >= payload.start_date,
                                        GatePass.day <= payload.end_date,
                                        GatePass.status.notin_(("rejected", "cancelled")))
              .order_by(GatePass.day).first())
        if gp is not None:
            raise HTTPException(409, f"There is a gate pass on {gp.day:%d %b %Y}: cancel it first"
                                if gp.status in ("pending", "approved") else
                                f"A gate pass was used on {gp.day:%d %b %Y}, so that was a day at work")
        if lt.kind != "wfh":                                    # overtime asked for a day off
            from app.models.org import OvertimeApproval
            ot = (db.query(OvertimeApproval).filter(OvertimeApproval.employee_id == emp.id,
                                                    OvertimeApproval.date >= payload.start_date,
                                                    OvertimeApproval.date <= payload.end_date,
                                                    OvertimeApproval.status.in_(("pending", "approved")))
                  .order_by(OvertimeApproval.date).first())
            if ot is not None:
                raise HTTPException(409, f"There is {ot.status} overtime on {ot.date:%d %b %Y}: cancel it first")

    # 38 C: eligibility (an event split into parts counts once for "times in service")
    from app.services import leave_eligibility
    prior_days, chain = (_event_days(db, emp, lt.code, payload.start_date, payload.end_date)
                         if lt.kind == "per_event" else (0.0, []))
    event_date = payload.event_date if lt.event else None
    warns, refusals = leave_eligibility.check(db, emp, lt, payload.start_date, payload.end_date, event_date,
                                              payload.reduced_reason, [r.id for r in chain])
    eligibility = leave_eligibility.decide(db, current_user, emp, warns, refusals, payload.override_reason)
    limit = lt.reduced_days if payload.reduced_reason and lt.reduced_days else lt.days

    ledger = None
    if lt.yearly:
        held = _held(db, emp.id, payload.leave_type)              # waiting requests count against it
        years = _split_lop(db, emp.id, payload.leave_type,
                           _year_parts(db, emp.id, payload.start_date, payload.end_date, days, lt.calendar, skip),
                           held)
        lop_days = sum(p["lop"] for p in years)
        if lop_days > 0 and lt.over_balance == "refuse":
            left = days - lop_days
            waiting = sum(held.get(p["year"], 0.0) for p in years)
            raise HTTPException(400, f"Only {left:g} day(s) of {lt.name()} left for these dates"
                                + (f" ({waiting:g} more are in requests waiting for approval)" if waiting else ""))
        is_lop = lop_days > 0
        ledger = {"years": years}
    elif lt.kind == "per_event" and limit:                         # 38 A: up to its days a time, no balance
        left = max(0.0, float(limit) - prior_days)          # next to another request of it: one event
        if days <= left:
            is_lop, lop_days = False, 0.0
        elif lt.over_balance == "refuse":
            if chain:
                chain.sort(key=lambda r: r.start_date)
                raise HTTPException(400, f"{lt.name()} is up to {limit:g} day(s) at a time: {prior_days:g} "
                                         f"already asked for right next to these dates ({chain[0].start_date} to "
                                         f"{chain[-1].end_date}), so {left:g} more can be taken")
            raise HTTPException(400, f"{lt.name()} is up to {limit:g} day(s) at a time (this is {days:g})")
        else:
            is_lop, lop_days = True, days - left
    else:
        is_lop, lop_days = False, 0.0
        if lt.kind == "comp_off":
            available = leave_policy.comp_off_available(db, emp.id, payload.start_date)
            waiting = sum(float(r.days_requested or 0) for r in db.query(LeaveRequest).filter(
                LeaveRequest.employee_id == emp.id, LeaveRequest.leave_type == payload.leave_type,
                LeaveRequest.status.in_(("pending", "pending_hr"))))       # their days are spoken for
            if days > available - waiting:
                raise HTTPException(status_code=400,
                                    detail=f"Not enough comp-off: you have {available:g} day(s) valid on "
                                           f"{payload.start_date}"
                                           + (f" ({waiting:g} in requests waiting for approval)" if waiting else "")
                                           + ". Claim worked holidays / weekly offs first.")

    # 53: "The Owner" approves (no manager step): the request goes straight to HR
    owner_only = not mark_unpaid and company_profile.answer_for(db, emp, "approvals") == "none"
    req = LeaveRequest(
        employee_id=emp.id,
        leave_type=payload.leave_type,
        start_date=payload.start_date,
        end_date=payload.end_date,
        days_requested=days,
        half_day=payload.half_day,
        start_time=payload.start_time if hours else None,
        end_time=payload.end_time if hours else None,
        hours=hours,
        is_lop=is_lop,
        lop_days=lop_days,
        status="approved" if mark_unpaid else "pending_hr" if owner_only else "pending",
        approved_by=current_user.id if mark_unpaid else None,
        reason=payload.reason,
        ledger=ledger,
        event_date=event_date,
        reduced_reason=payload.reduced_reason if lt.reduced_days else None,
        eligibility=eligibility,
    )
    db.add(req)
    # §78 A: a matching route takes over the steps (a warning HR must check keeps the built-in ones)
    flow = None if mark_unpaid or leave_eligibility.open_warnings(req) else approval_routes.start(db, "leave", req, emp)
    if flow is not None:
        req.status = approval_routes.waiting_status(flow)
    db.commit()
    db.refresh(req)
    if eligibility and eligibility.get("override"):
        log_action(db, "leave_eligibility_override", current_user.id,
                   {"leave_id": req.id, "employee_id": emp.id, "leave_type": req.leave_type, "when": "filed",
                    **eligibility["override"]}, request=request, resource_type="leave_request", resource_id=req.id)

    if mark_unpaid:                                          # 45 D: decided already; the employee is told
        when = (f"{req.start_date:%d %b %Y}" + (f" ({req.half_day} half)" if req.half_day else "")
                if req.start_date == req.end_date else f"{req.start_date:%d %b} to {req.end_date:%d %b %Y}")
        notify(db, emp.id, title="Unpaid absence marked",
               message=f"HR marked {when} as unpaid ({req.days_requested:g} day(s)): {req.reason}. "
                       "Talk to HR if this is wrong.",
               category="leave", link="/leaves", created_by=current_user.id)
        log_action(db, "unpaid_absence_marked", current_user.id,
                   {"leave_id": req.id, "employee_id": emp.id, "days": req.days_requested,
                    "start": req.start_date.isoformat(), "end": req.end_date.isoformat()},
                   request=request, resource_type="leave_request", resource_id=req.id)
        db.refresh(req)
        return req

    # Tell whoever has to decide. Without this the request simply sits there —
    # the approver has no way to know it arrived. Falls back to admins when the
    # employee has no reporting manager set.
    approvers = approval_routes.approvers_of(db, flow, emp)          # §78 A: the route's first step
    if flow is None and emp.reporting_manager_id and not owner_only:
        approvers = (
            db.query(Employee)
            .filter(Employee.id == emp.reporting_manager_id, Employee.is_active == True)  # noqa: E712
            .all()
        )
    if not approvers:                                       # HR who cover them and may approve
        ids = _hr_approvers(db, emp)
        approvers = db.query(Employee).execution_options(skip_scope=True).filter(Employee.id.in_(ids or [-1])).all()

    name = lt.name()
    for approver in approvers:
        notify(
            db, approver.id,
            title="Leave request awaiting approval",
            message=(f"{emp.name} requested {hours:g} h of short leave on {payload.start_date} "
                     f"({payload.start_time:%H:%M}-{payload.end_time:%H:%M})." if hours else
                     f"{emp.name} requested a half day ({payload.half_day} half) of "
                     f"{name} on {payload.start_date}." if payload.half_day else
                     f"{emp.name} requested {days:g} day(s) of {name} "
                     f"from {payload.start_date} to {payload.end_date}."),
            category="leave",
            link="/inbox" if flow is not None else "/my-team" if approver.role == "manager" else "/leaves",
            created_by=current_user.id, event="approval_waiting",
        )
    if emp.id != current_user.id:                           # filed for them by HR or their manager
        notify(db, emp.id, title="Leave filed for you",
               message=f"{current_user.name} filed {name} for you from {req.start_date} to {req.end_date}.",
               category="leave", link="/leaves", created_by=current_user.id)

    log_action(
        db, "leave_requested", current_user.id,
        {"leave_id": req.id, "employee_id": emp.id, "leave_type": req.leave_type, "days": days, "half_day": payload.half_day,
         "notified": [a.id for a in approvers], **({"route": flow.route_name} if flow is not None else {})},
        request=request, resource_type="leave_request", resource_id=req.id,
    )
    from app.services import webhooks                       # Phase 8 D
    webhooks.emit(db, "leave.requested", {
        "leave_id": req.id, "employee_id": emp.id, "employee_code": emp.employee_code,
        "leave_type": req.leave_type, "start_date": req.start_date.isoformat(), "end_date": req.end_date.isoformat(),
        "days": req.days_requested, "half_day": req.half_day, "unpaid": bool(req.is_lop) or lt.pays_less,
        "status": req.status})
    db.refresh(req)
    return req


# ── Admin: Approve ────────────────────────────────────────────────────────────

@router.put("/{leave_id}/approve", response_model=LeaveRequestResponse)
def approve_leave(
    leave_id: int,
    request: Request,
    payload: DecisionIn = DecisionIn(),          # 38 C: the reason, when HR approves past a warning
    db: Session = Depends(get_db),
    current_user: Employee = Depends(require_permission(TEAM_LEAVE_APPROVE)),
):
    req = (db.query(LeaveRequest).filter(LeaveRequest.id == leave_id)       # one decision at a time
           .with_for_update().populate_existing().first())
    if not req:
        raise HTTPException(status_code=404, detail="Leave request not found")
    if req.status not in ("pending", "pending_hr"):
        raise HTTPException(status_code=400, detail=f"Request is already {req.status}")
    flow = approval_routes.open_flow(db, "leave", req.id, lock=True)      # §78 A: a routed leave's own steps
    if flow is not None:
        approval_routes.check(db, flow, current_user)
    elif req.status == "pending_hr" and current_user.role != "admin":
        raise HTTPException(status_code=403, detail="This leave is waiting for HR's approval")
    else:
        _ensure_can_decide(req, current_user, db)
    if leave_policy.short_lapsed(db, req):                   # its hours went back to the month
        raise HTTPException(409, f"This short leave was for {req.start_date:%d %b}: that day is over, so it "
                                 "can only be rejected")
    _ensure_open_months(db, req.employee_id, req.start_date, req.end_date)
    override = None
    if current_user.role == "admin":                         # 38 C: a warning (gender) needs HR's reason
        from app.services import leave_eligibility
        try:
            override = leave_eligibility.approve_past(req, current_user, payload.note if payload else None)
        except HTTPException:
            db.rollback()
            raise

    lt = leave_types.get(db, req.leave_type)
    name = leave_types.label(db, req.leave_type)
    if lt is not None and lt.yearly:                        # unpaid days worked out again against approved leave
        years = _split_lop(db, req.employee_id, req.leave_type,
                           [(p["year"], float(p["days"])) for p in leave_policy.ledger_years(req)], lock=True)
        lop = sum(p["lop"] for p in years)
        if lop > 0 and lt.over_balance == "refuse":
            short = next(p for p in years if p["lop"] > 0)
            db.rollback()
            raise HTTPException(409, f"Only {short['days'] - short['lop']:g} day(s) of {name} left in "
                                     f"{short['year']}: it can't be approved as it is")
        req.ledger = {**(req.ledger or {}), "years": years}
        req.lop_days, req.is_lop = lop, lop > 0
    if flow is not None and not approval_routes.approve(db, flow, current_user, payload.note if payload else None):
        req.status = approval_routes.waiting_status(flow)                # the next step's
        db.commit()
        db.refresh(req)
        approval_routes.announce(db, flow, current_user, request)
        return req
    # Two levels: a long or unpaid leave approved by the manager waits for HR.
    if flow is None and req.status == "pending" and current_user.role != "admin" and leave_policy.needs_hr(req, db):
        req.status = "pending_hr"
        req.manager_approved_by = current_user.id
        req.manager_approved_at = datetime.utcnow()
        db.commit()
        db.refresh(req)
        for hr_id in _hr_approvers(db, req.employee):
            notify(db, hr_id, title="Leave awaiting HR approval",
                   message=f"{current_user.name} approved {req.employee.name}'s {req.days_requested:g} day(s) of "
                           f"{name} from {req.start_date}; it needs HR as well.",
                   category="leave", link="/leaves", created_by=current_user.id, event="approval_waiting")
        notify(db, req.employee_id, title="Leave approved by your manager",
               message=f"Your {name} from {req.start_date} to {req.end_date} now waits for HR.",
               category="leave", link="/leaves", created_by=current_user.id)
        log_action(db, "leave_manager_approved", current_user.id,
                   {"leave_id": req.id, "employee_id": req.employee_id, "days": req.days_requested,
                    "lop_days": req.lop_days},
                   request=request, resource_type="leave_request", resource_id=req.id)
        return req

    if (lt is not None and lt.yearly) or (req.ledger or {}).get("years"):
        for part in leave_policy.ledger_years(req):
            balance = leave_policy.balance_for(db, req.employee_id, req.leave_type, part["year"], lock=True)
            balance.used_days += part["days"] - part["lop"]
            balance.lop_days  += part["lop"]
    elif req.leave_type == "comp_off":
        try:
            taken = leave_policy.consume_comp_off(db, req.employee_id, req.days_requested, req.start_date)
        except ValueError as err:
            db.rollback()
            raise HTTPException(status_code=400, detail=str(err))
        req.ledger = {"comp_off": taken}

    req.status      = "approved"
    req.approved_by = current_user.id
    db.commit()
    db.refresh(req)
    if override:
        log_action(db, "leave_eligibility_override", current_user.id,
                   {"leave_id": req.id, "employee_id": req.employee_id, "leave_type": req.leave_type,
                    "when": "approved", **override}, request=request, resource_type="leave_request",
                   resource_id=req.id)

    log_action(
        db, LEAVE_APPROVED, current_user.id,
        {
            "leave_id": req.id,
            "employee_id": req.employee_id,
            "leave_type": req.leave_type,
            "days": req.days_requested,
            "lop_days": req.lop_days,
        },
        request=request, resource_type="leave_request", resource_id=req.id,
    )
    notify(
        db, req.employee_id,
        title="Leave approved",
        message=f"Your {name} from {req.start_date} to {req.end_date} was approved.",
        category="leave", link="/leaves", created_by=current_user.id,
        event="leave_approved", params={"kind": req.leave_type, "dates": _dates(req)},
    )
    _message_leave(db, req, "leave_approved")
    approval_routes.announce(db, flow, current_user, request)
    return req


# ── Cancel / withdraw (37 A1) ─────────────────────────────────────────────────

@router.put("/{leave_id}/cancel", response_model=LeaveRequestResponse)
@router.post("/{leave_id}/cancel", response_model=LeaveRequestResponse)          # 39 BUG-11: the usual spellings
@router.post("/{leave_id}/withdraw", response_model=LeaveRequestResponse)
@router.delete("/{leave_id}", response_model=LeaveRequestResponse)
def cancel_leave(
    leave_id: int,
    request: Request,
    payload: DecisionIn = DecisionIn(),
    db: Session = Depends(get_db),
    current_user: Employee = Depends(get_current_user),
):
    """Withdraw a pending leave (its owner) or cancel an approved one: the owner before it starts,
    HR (not their own) while its months are open. Approved days go back to the balance / comp-off."""
    req = db.query(LeaveRequest).filter(LeaveRequest.id == leave_id).first()
    if not req:
        raise HTTPException(status_code=404, detail="Leave request not found")
    own = req.employee_id == current_user.id
    hr = current_user.role == "admin" and not own
    if not own and not hr:
        raise HTTPException(status_code=403, detail="Only the employee or HR can cancel this leave")
    if hr:
        if db.query(Employee.id).filter(Employee.id == req.employee_id).first() is None:
            raise HTTPException(status_code=404, detail="Leave request not found")   # outside their scope
    if req.status not in ("pending", "pending_hr", "approved"):
        raise HTTPException(status_code=409, detail=f"This leave is already {req.status}")
    if req.status == "approved":
        today = location_service.now_in(location_service.timezone_for(db, req.employee)).date()
        if own and req.start_date <= today:
            raise HTTPException(status_code=409, detail="This leave has started: ask HR to cancel it")
        _ensure_open_months(db, req.employee_id, req.start_date, req.end_date)
    was = leave_policy.cancel(db, req, current_user.id, payload.note if payload else None)
    db.commit()
    db.refresh(req)

    log_action(db, "leave_cancelled" if was == "approved" else "leave_withdrawn", current_user.id,
               {"leave_id": req.id, "employee_id": req.employee_id, "leave_type": req.leave_type, "was": was,
                "days": req.days_requested, "note": req.cancel_note},
               request=request, resource_type="leave_request", resource_id=req.id)
    what = f"{leave_types.label(db, req.leave_type)} from {req.start_date} to {req.end_date}"
    if hr:
        notify(db, req.employee_id, title="Leave cancelled by HR",
               message=f"{current_user.name} cancelled your {what}."
                       + (f" Reason: {req.cancel_note}" if req.cancel_note else ""),
               category="leave", link="/leaves", created_by=current_user.id)
    else:
        told = {req.approved_by, req.manager_approved_by} - {None, current_user.id}
        if was != "approved" and req.employee and req.employee.reporting_manager_id:
            told.add(req.employee.reporting_manager_id)
        for uid in told - {current_user.id}:
            notify(db, uid, title="Leave withdrawn" if was != "approved" else "Leave cancelled",
                   message=f"{current_user.name} {'withdrew' if was != 'approved' else 'cancelled'} their {what}.",
                   category="leave", link="/leaves", created_by=current_user.id)
    from app.services import webhooks
    webhooks.emit(db, "leave.cancelled", {
        "leave_id": req.id, "employee_id": req.employee_id, "leave_type": req.leave_type,
        "start_date": req.start_date.isoformat(), "end_date": req.end_date.isoformat(),
        "days": req.days_requested, "was": was, "by": current_user.id})
    return req


# ── Admin: Reject ─────────────────────────────────────────────────────────────

@router.put("/{leave_id}/reject", response_model=LeaveRequestResponse)
def reject_leave(
    leave_id: int,
    request: Request,
    payload: DecisionIn = DecisionIn(),          # Phase 11 D: an optional reason, shown to the employee
    db: Session = Depends(get_db),
    current_user: Employee = Depends(require_permission(TEAM_LEAVE_APPROVE)),
):
    req = db.query(LeaveRequest).filter(LeaveRequest.id == leave_id).first()
    if not req:
        raise HTTPException(status_code=404, detail="Leave request not found")
    if req.status not in ("pending", "pending_hr"):
        raise HTTPException(status_code=400, detail=f"Request is already {req.status}")
    flow = approval_routes.open_flow(db, "leave", req.id, lock=True)      # §78 A: any step may reject
    if flow is not None:
        approval_routes.reject(db, flow, current_user, payload.note if payload else None)
    elif req.status == "pending_hr" and current_user.role != "admin":
        raise HTTPException(status_code=403, detail="This leave is waiting for HR's decision")
    else:
        _ensure_can_decide(req, current_user, db)

    req.status      = "rejected"
    req.approved_by = current_user.id
    req.decision_note = ((payload.note or "").strip()[:500] or None) if payload else None
    db.commit()
    db.refresh(req)

    log_action(
        db, LEAVE_REJECTED, current_user.id,
        {"leave_id": req.id, "employee_id": req.employee_id, "leave_type": req.leave_type, "note": req.decision_note},
        request=request, resource_type="leave_request", resource_id=req.id,
    )
    notify(
        db, req.employee_id,
        title="Leave rejected",
        message=f"Your {leave_types.label(db, req.leave_type)} from {req.start_date} to {req.end_date} was not approved."
                + (f" Reason: {req.decision_note}" if req.decision_note else ""),
        category="leave", link="/leaves", created_by=current_user.id,
        event="leave_rejected", params={"kind": req.leave_type, "dates": _dates(req), "note": req.decision_note},
    )
    _message_leave(db, req, "leave_rejected")
    approval_routes.announce(db, flow, current_user, request)
    return req


def _message_leave(db: Session, req, event: str) -> None:
    """Phase 7 B: WhatsApp / SMS of the decision, in the employee's language."""
    from app.services import messaging, webhooks
    emp = db.get(Employee, req.employee_id)
    webhooks.emit(db, "leave.decided", {                       # Phase 8 B
        "leave_id": req.id, "employee_id": req.employee_id, "employee_code": emp.employee_code if emp else None,
        "leave_type": req.leave_type, "start_date": req.start_date.isoformat(), "end_date": req.end_date.isoformat(),
        "days": req.days_requested, "status": req.status, "note": req.decision_note})
    lang = emp.language if emp is not None and emp.language in messaging.TEXTS else "en"
    messaging.notify_employee(db, emp, event, kind=messaging.leave_kind(req.leave_type, lang, db), dates=_dates(req))


def _dates(req) -> str:
    return (f"{req.start_date:%d %b}" if req.start_date == req.end_date
            else f"{req.start_date:%d %b} – {req.end_date:%d %b}")


# ── Balance ───────────────────────────────────────────────────────────────────

class BalanceOut(LeaveBalanceResponse):
    active: bool = True             # false: a switched-off type they still have days or use in
    pending_days: float = 0         # in requests waiting for a decision


def _today_of(db: Session, emp: Employee) -> date:
    return location_service.now_in(location_service.timezone_for(db, emp)).date()


@router.get("/balance/{employee_id}", response_model=List[BalanceOut])
def get_leave_balance(
    employee_id: int,
    request: Request,
    db: Session = Depends(get_db),
    current_user: Employee = Depends(get_current_user),
):
    ensure_self_or_admin(employee_id, current_user, db, request, "leave_balance", allow_manager=True)   # stage 7: as the history

    emp = db.query(Employee).filter(Employee.id == employee_id).first()
    if not emp:
        raise HTTPException(status_code=404, detail="Employee not found")

    year = _today_of(db, emp).year
    mine = [t.code for t in leave_types.available(db, emp) if t.yearly]     # 38 A: every yearly type of theirs
    order = [c for c in ("sick", "casual", "earned") if c in mine] + [c for c in mine if c not in ("sick", "casual", "earned")]
    held = {}
    for (code,) in db.query(LeaveRequest.leave_type).filter(LeaveRequest.employee_id == employee_id,
                                                            LeaveRequest.status.in_(("pending", "pending_hr"))).distinct():
        held[code] = _held(db, employee_id, code).get(year, 0.0)
    balances = [_get_or_create_balance(db, employee_id, lt, year) for lt in order]
    cat = leave_types.catalog(db)
    off = {c for c, t in cat.items() if t.yearly and not t.active}
    for b in db.query(LeaveBalance).filter(LeaveBalance.employee_id == employee_id, LeaveBalance.year == year,
                                           LeaveBalance.leave_type.in_(sorted(off) or [""])):
        if b.leave_type not in order and ((b.total_days or 0) - (b.used_days or 0) > 0 or (b.used_days or 0) > 0
                                          or (b.lop_days or 0) > 0 or held.get(b.leave_type)):
            balances.append(b)                              # switched off: shown while it still has days or use
    db.commit()
    return [BalanceOut(**LeaveBalanceResponse.from_orm_with_remaining(b).model_dump(),
                       active=b.leave_type not in off, pending_days=held.get(b.leave_type, 0.0)) for b in balances]


# ── History ───────────────────────────────────────────────────────────────────

@router.get("/history/{employee_id}", response_model=List[LeaveRequestResponse])
def get_leave_history(
    employee_id: int,
    request: Request,
    db: Session = Depends(get_db),
    current_user: Employee = Depends(get_current_user),
):
    ensure_self_or_admin(employee_id, current_user, db, request, "leave_history", allow_manager=True)

    emp = db.query(Employee).filter(Employee.id == employee_id).first()
    if not emp:
        raise HTTPException(status_code=404, detail="Employee not found")

    return (
        db.query(LeaveRequest)
        .options(joinedload(LeaveRequest.employee))
        .filter(LeaveRequest.employee_id == employee_id)
        .order_by(LeaveRequest.created_at.desc())
        .all()
    )


# ── Register (43 A) ──────────────────────────────────────────────────────────

def _register_viewer(request: Request, db: Session, user: Employee) -> None:
    """HR (a custom role needs Leave at View; the .xlsx also the download switch) or a manager."""
    if user.role == "admin":
        if user.hr_access_role_id:
            custom_role_guard(request, user, db)
        return
    if user.role != "manager":
        raise HTTPException(status_code=403, detail="The leave register is for HR and managers")


def _register(request: Request, db: Session, user: Employee, page: int, size: int, year, entity_id, location_id,
              department, leave_type, flag, q) -> dict:
    from app.services import leave_register
    _register_viewer(request, db, user)
    return leave_register.build(db, user, year, entity_id=entity_id, location_id=location_id,
                                department=(department or "").strip() or None, leave_type=leave_type, flag=flag,
                                q=q, page=page, size=size)


@router.get("/register")
def leave_register_view(request: Request, year: Optional[int] = Query(None, ge=2000, le=2100),
                        entity_id: Optional[int] = Query(None, ge=1), location_id: Optional[int] = Query(None, ge=1),
                        department: Optional[str] = Query(None, max_length=100),
                        leave_type: Optional[str] = Query(None, max_length=20),
                        flag: Optional[str] = Query(None, pattern="^(low|no_leave|lapse|encash)$"),
                        q: Optional[str] = Query(None, max_length=100),
                        page: int = Query(1, ge=1, le=100_000), size: int = Query(50, ge=1, le=200),
                        db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    """Each person's leave by type: entitled, used, pending, LOP, available; flags; totals."""
    return _register(request, db, current_user, page, size, year, entity_id, location_id, department, leave_type,
                     flag, q)


@router.get("/register.xlsx")
def leave_register_xlsx(request: Request, year: Optional[int] = Query(None, ge=2000, le=2100),
                        entity_id: Optional[int] = Query(None, ge=1), location_id: Optional[int] = Query(None, ge=1),
                        department: Optional[str] = Query(None, max_length=100),
                        leave_type: Optional[str] = Query(None, max_length=20),
                        flag: Optional[str] = Query(None, pattern="^(low|no_leave|lapse|encash)$"),
                        q: Optional[str] = Query(None, max_length=100),
                        db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    from app.services import leave_register
    data = _register(request, db, current_user, 1, 1_000_000, year, entity_id, location_id, department, leave_type,
                     flag, q)
    log_action(db, "leave_register_exported", current_user.id, {"year": data["year"], "rows": data["total"]},
               request=request)
    return Response(leave_register.workbook(data), media_type=XLSX,
                    headers={"Content-Disposition": f'attachment; filename="leave_register_{data["year"]}.xlsx"'})


@router.get("/register/upcoming")
def leave_register_upcoming(request: Request, days: int = Query(14, ge=1, le=60), db: Session = Depends(get_db),
                            current_user: Employee = Depends(get_current_user)):
    """Leave of the viewer's people from today to `days` ahead (a manager's dashboard card)."""
    from app.services import leave_register
    _register_viewer(request, db, current_user)
    return {"days": days, "items": leave_register.upcoming(db, current_user, days)}


# ── Team calendar (38 D) ──────────────────────────────────────────────────────

@router.get("/team-calendar")
def team_calendar(month: Optional[str] = Query(None, pattern=r"^\d{4}-\d{2}$"), db: Session = Depends(get_db),
                  current_user: Employee = Depends(get_current_user)):
    """Approved leave in a month of the people around me: my manager, those who share them, my own reports and me.
    A type hidden from the team is "On Leave" to anyone who doesn't approve it; no reasons are shown."""
    today = _today_of(db, current_user)
    y, m = (int(month[:4]), int(month[5:])) if month else (today.year, today.month)
    if not (2000 <= y <= 2100 and 1 <= m <= 12):
        raise _bad("month", "A month as YYYY-MM")
    first = date(y, m, 1)
    last = (first + timedelta(days=32)).replace(day=1) - timedelta(days=1)
    ids = {current_user.id}
    mgr = current_user.reporting_manager_id
    if mgr:
        ids.add(mgr)
        ids |= {i for (i,) in db.query(Employee.id).filter(Employee.reporting_manager_id == mgr,
                                                            Employee.is_active == True)}  # noqa: E712
    ids |= {i for (i,) in db.query(Employee.id).filter(Employee.reporting_manager_id == current_user.id,
                                                        Employee.is_active == True)}  # noqa: E712
    rows = (db.query(LeaveRequest).options(joinedload(LeaveRequest.employee))
            .filter(LeaveRequest.employee_id.in_(ids), LeaveRequest.status == "approved",
                    LeaveRequest.start_date <= last, LeaveRequest.end_date >= first,
                    LeaveRequest.leave_type.notin_(("short", "wfh")))
            .order_by(LeaveRequest.start_date, LeaveRequest.employee_id).all())
    cat = leave_types.catalog(db)
    items = []
    for r in rows:
        lt = cat.get(r.leave_type)
        hidden = lt is not None and lt.hide_from_team and not leave_types.sees_type(db, current_user, r.employee_id)
        items.append({"id": r.id, "employee_id": r.employee_id, "name": r.employee.name if r.employee else None,
                      "start_date": r.start_date.isoformat(), "end_date": r.end_date.isoformat(),
                      "half_day": r.half_day, "days": r.days_requested, "mine": r.employee_id == current_user.id,
                      "leave_type": None if hidden else r.leave_type,
                      "type_name": "On Leave" if hidden else leave_types.label(db, r.leave_type, cat=cat)})
    return {"month": f"{y:04d}-{m:02d}", "items": items}


# ── Admin: All Pending ────────────────────────────────────────────────────────

@router.get("/pending")
def get_pending_leaves(
    page: Optional[int] = Query(None, ge=1, le=100000),
    size: int = Query(50, ge=1, le=200),
    db: Session = Depends(get_db),
    current_user: Employee = Depends(require_admin),
):
    """Waiting requests, the oldest first. With page: {items, total, page, size}."""
    page, size = (page if isinstance(page, int) else None), (size if isinstance(size, int) else 50)
    from sqlalchemy import or_
    q = (db.query(LeaveRequest).options(joinedload(LeaveRequest.employee))
         .filter(LeaveRequest.status.in_(("pending", "pending_hr")),
                 or_(LeaveRequest.leave_type != "short",                     # a short leave whose day is over
                     LeaveRequest.start_date >= _today_of(db, current_user)))
         .order_by(LeaveRequest.created_at.asc(), LeaveRequest.id.asc()))
    if page is None:
        return [LeaveRequestResponse.model_validate(r) for r in q.all()]
    total = q.order_by(None).count()
    rows = q.offset((page - 1) * size).limit(size).all()
    return {"items": [LeaveRequestResponse.model_validate(r) for r in rows], "total": total, "page": page,
            "size": size}


# ── Short leave and comp-off balances ─────────────────────────────────────────

@router.get("/extras/{employee_id}")
def get_leave_extras(employee_id: int, request: Request, db: Session = Depends(get_db),
                     current_user: Employee = Depends(get_current_user)):
    """This month's short-leave allowance and the comp-off balance."""
    ensure_self_or_admin(employee_id, current_user, db, request, "leave_balance")
    emp = db.get(Employee, employee_id)
    today = _today_of(db, emp) if emp is not None else location_service.now_in(location_service.FALLBACK_TIMEZONE).date()
    return {"short": leave_policy.short_allowance(db, employee_id, today.year, today.month),
            "comp_off": leave_policy.comp_off_balance(db, employee_id, today),
            "carry_forward_caps": leave_policy.carry_caps(db)}


# ── Comp-off claims ───────────────────────────────────────────────────────────

def _credit_view(c: CompOffCredit) -> dict:
    return {"id": c.id, "employee_id": c.employee_id, "employee_name": c.employee.name if c.employee else None,
            "worked_date": c.worked_date.isoformat(), "days": c.days, "reason": c.reason, "status": c.status,
            "decided_by": c.decider.name if c.decider else None,
            "decided_at": c.decided_at.isoformat() if c.decided_at else None, "decision_note": c.decision_note,
            "expires_on": c.expires_on.isoformat(), "used_days": c.used_days or 0,
            "created_at": c.created_at.isoformat() if c.created_at else None}


@router.get("/comp-off/eligible")
def comp_off_eligible(db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    """Your worked holidays / weekly offs that can still be claimed."""
    return leave_policy.comp_off_eligible(db, current_user)


@router.post("/comp-off/claim", status_code=201)
def claim_comp_off(payload: CompOffClaimIn, request: Request, db: Session = Depends(get_db),
                   current_user: Employee = Depends(get_current_user)):
    day = next((e for e in leave_policy.comp_off_eligible(db, current_user)
                if e["date"] == payload.worked_date.isoformat()), None)
    if day is None:
        raise HTTPException(status_code=400, detail=f"{payload.worked_date} can't be claimed: only a holiday or "
                            "weekly off worked for at least half a day, in the last "
                            f"{leave_policy.settings.COMP_OFF_EXPIRY_DAYS} days and not claimed before.")
    c = CompOffCredit(employee_id=current_user.id, worked_date=payload.worked_date, days=day["days"],
                      reason=(payload.reason or day["reason"])[:500], status="pending",
                      expires_on=date.fromisoformat(day["expires_on"]))
    db.add(c)
    db.commit()
    db.refresh(c)
    approvers = ([current_user.reporting_manager_id] if current_user.reporting_manager_id else
                 _hr_approvers(db, current_user))
    for a in approvers:
        notify(db, a, title="Comp-off claim awaiting approval",
               message=f"{current_user.name} worked {day['reason'].lower()} on {payload.worked_date} "
                       f"and claims {day['days']:g} day of comp-off.",
               category="leave", link="/leaves", created_by=current_user.id, event="approval_waiting")
    log_action(db, "comp_off_claimed", current_user.id, {"credit_id": c.id, "worked_date": str(c.worked_date),
                                                          "days": c.days}, request=request,
               resource_type="comp_off", resource_id=c.id)
    return _credit_view(c)


@router.get("/comp-off")
def list_comp_off(scope: str = "mine", status: str | None = None,
                  page: Optional[int] = Query(None, ge=1, le=100000), size: int = Query(50, ge=1, le=200),
                  db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    """scope=mine: your claims; scope=team: the claims you can decide
    (a manager: their direct reports; HR: everyone). With page: {items, total, page, size}."""
    page, size = (page if isinstance(page, int) else None), (size if isinstance(size, int) else 50)
    q = db.query(CompOffCredit).options(joinedload(CompOffCredit.employee))
    if scope == "team":
        if current_user.role == "admin":
            pass
        elif current_user.role == "manager":
            ids = [i for (i,) in db.query(Employee.id).filter(Employee.reporting_manager_id == current_user.id)]
            q = q.filter(CompOffCredit.employee_id.in_(ids or [-1]))
        else:
            raise HTTPException(status_code=403, detail="Only managers and HR decide comp-off claims")
    else:
        q = q.filter(CompOffCredit.employee_id == current_user.id)
    if status:
        q = q.filter(CompOffCredit.status == status)
    q = q.order_by(CompOffCredit.created_at.desc(), CompOffCredit.id.desc())
    if page is None:
        return [_credit_view(c) for c in q.all()]
    return {"items": [_credit_view(c) for c in q.offset((page - 1) * size).limit(size).all()],
            "total": q.order_by(None).count(), "page": page, "size": size}


def _decide_comp_off(credit_id: int, approve: bool, payload: DecisionIn, request: Request, db: Session,
                     current_user: Employee) -> dict:
    c = db.query(CompOffCredit).filter(CompOffCredit.id == credit_id).first()
    if c is None:
        raise HTTPException(status_code=404, detail="Comp-off claim not found")
    if c.status != "pending":
        raise HTTPException(status_code=400, detail=f"This claim is already {c.status}")
    if current_user.role != "admin":
        if c.employee_id == current_user.id:
            raise HTTPException(status_code=403, detail="You cannot decide your own comp-off claim")
        if not is_manager_of(current_user, c.employee_id, db):
            raise HTTPException(status_code=403, detail="This employee is not one of your direct reports")
    c.status = "approved" if approve else "rejected"
    c.decided_by, c.decided_at = current_user.id, datetime.utcnow()
    c.decision_note = (payload.note or "")[:500] or None
    db.commit()
    db.refresh(c)
    notify(db, c.employee_id, title=f"Comp-off {c.status}",
           message=f"Your comp-off claim for {c.worked_date} ({c.days:g} day) was {c.status}"
                   + (f": {c.decision_note}" if c.decision_note else "."),
           category="leave", link="/leaves", created_by=current_user.id, event=f"compoff_{c.status}",
           params={"date": f"{c.worked_date:%d %b}", "days": f"{c.days:g}", "note": c.decision_note})
    log_action(db, f"comp_off_{c.status}", current_user.id,
               {"credit_id": c.id, "employee_id": c.employee_id, "days": c.days, "note": c.decision_note},
               request=request, resource_type="comp_off", resource_id=c.id)
    return _credit_view(c)


@router.post("/comp-off/{credit_id}/approve")
def approve_comp_off(credit_id: int, request: Request, payload: DecisionIn = DecisionIn(),
                     db: Session = Depends(get_db),
                     current_user: Employee = Depends(require_permission(TEAM_LEAVE_APPROVE))):
    return _decide_comp_off(credit_id, True, payload, request, db, current_user)


@router.post("/comp-off/{credit_id}/reject")
def reject_comp_off(credit_id: int, request: Request, payload: DecisionIn = DecisionIn(),
                    db: Session = Depends(get_db),
                    current_user: Employee = Depends(require_permission(TEAM_LEAVE_APPROVE))):
    return _decide_comp_off(credit_id, False, payload, request, db, current_user)


# ── Year-end carry-forward (HR) ───────────────────────────────────────────────

@router.post("/year-end")
def year_end(payload: YearEndIn, request: Request, db: Session = Depends(get_db),
             current_user: Employee = Depends(require_admin)):
    """Carry unused leave from payload.year - 1 into payload.year, up to the caps
    (LEAVE_CARRY_FORWARD). Runs by itself on 1 January; safe to run again."""
    if not 2020 <= payload.year <= date.today().year + 1:
        raise HTTPException(status_code=400, detail="Pick this year or next year")
    result = leave_policy.run_year_end(db, payload.year)
    log_action(db, "leave_year_end", current_user.id, result, request=request,
               resource_type="leave_balance", resource_id=payload.year)
    return result
