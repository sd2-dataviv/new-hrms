"""
Setting one employee-day's check-in / lunch / check-out by hand.

One code path for HR's direct edit (PUT /attendance/day) and an approved
correction request (routers/corrections.py), so both validate and re-judge a
day the same way:

  - times are "HH:MM" in the employee's office local time; None clears a punch
  - on a night shift, a lunch / check-out clock time earlier than the check-in
    (or the shift start) is the next morning
  - check-out after check-in, lunch between them
  - late / half-day / overtime are re-derived from the new times; worked time
    is check-out minus check-in again (the punch pairs no longer describe the
    day; the punch rows stay as evidence)
  - the Log Attendance rules: within employment, no future time, at most 24 h,
    not on a full day of approved leave, not in a month whose payroll is final

Signed-off months (timesheet_service) refuse both.
"""
from datetime import date, datetime, time, timedelta

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models.attendance import AttendanceLog
from app.models.employee import Employee
from app.services import location_service
from app.services.attendance_punch import attendance_flags
from app.services.shift_service import policy_for

TIME_KEYS = ("login_time", "lunch_time", "logout_time")
TIME_LABEL = {"login_time": "check-in", "lunch_time": "lunch", "logout_time": "check-out"}
FUTURE_LEEWAY = timedelta(minutes=5)       # clock drift, as on Log Attendance


class DayEditError(ValueError):
    """The times don't make a valid day; the message says why."""


def hhmm(dt) -> str | None:
    return dt.strftime("%H:%M") if dt else None


def _at(day: date, value) -> datetime | None:
    if value is None or value == "":
        return None
    t = value if isinstance(value, time) else time.fromisoformat(value)
    return datetime.combine(day, t.replace(second=0, microsecond=0))


def resolve_times(db: Session, employee_id: int, day: date, login, lunch, logout, paid_ok: bool = False):
    """The three punches as datetimes on the shift day, validated. paid_ok: a month already paid may change (59 B:
    a correction; its pay difference goes into the next month as attendance arrears)."""
    login, lunch, logout = (_at(day, v) for v in (login, lunch, logout))
    policy = policy_for(db, employee_id, day)
    if policy.is_night:
        # A night shift runs past midnight: a lunch / check-out clock time
        # earlier than the check-in (or the shift start) is the next morning.
        ref = login or datetime.combine(day, policy.start)
        lunch, logout = (t + timedelta(days=1) if t and t < ref else t for t in (lunch, logout))
    if login and logout and logout <= login:
        raise DayEditError("Check-out must be after check-in")
    if lunch and ((login and lunch <= login) or (logout and lunch >= logout)):
        raise DayEditError("Lunch must be between check-in and check-out")
    employee = db.query(Employee).filter(Employee.id == employee_id).first()
    if employee is not None:
        check_day(db, employee, day, login, lunch, logout, paid_ok)
    return login, lunch, logout, policy


def check_day(db: Session, employee: Employee, day: date, login, lunch, logout, paid_ok: bool = False) -> None:
    """The rules Log Attendance applies (routers/attendance.py), for a day set by hand."""
    from app.models.leave import LeaveRequest
    from app.services import timesheet_service
    join = employee.join_date.date() if isinstance(employee.join_date, datetime) else employee.join_date
    if join and day < join:
        raise DayEditError(f"{employee.name} joined on {join:%d %b %Y}: no attendance before that")
    if employee.last_working_day and day > employee.last_working_day:
        raise DayEditError(f"{employee.name}'s last working day was {employee.last_working_day:%d %b %Y}")
    now = location_service.now_in(location_service.timezone_for(db, employee)).replace(tzinfo=None)
    for key, t in zip(TIME_KEYS, (login, lunch, logout)):
        if t is not None and t > now + FUTURE_LEEWAY:
            raise DayEditError(f"The {TIME_LABEL[key]} time ({t:%H:%M}) hasn't happened yet")
    if login and logout and logout - login > timedelta(hours=24):
        raise DayEditError("A day can't be longer than 24 hours")
    if not paid_ok:
        timesheet_service.ensure_payroll_open(db, employee.id, day)
    if login or logout:
        leave = (db.query(LeaveRequest)
                 .filter(LeaveRequest.employee_id == employee.id, LeaveRequest.status == "approved",
                         LeaveRequest.leave_type.notin_(("wfh", "short")), LeaveRequest.half_day.is_(None),
                         LeaveRequest.start_date <= day, LeaveRequest.end_date >= day).first())
        if leave is not None:
            from app.services import leave_types
            raise HTTPException(409, f"{employee.name} is on approved {leave_types.label(db, leave.leave_type)} that "
                                     "day: cancel the leave first")


def current_times(db: Session, employee_id: int, day: date) -> dict:
    log = (db.query(AttendanceLog)
           .filter(AttendanceLog.employee_id == employee_id, AttendanceLog.date == day).first())
    return {k: hhmm(getattr(log, k)) if log else None for k in TIME_KEYS}


def apply_day_times(db: Session, employee: Employee, day: date, login, lunch, logout,
                    paid_ok: bool = False) -> tuple[AttendanceLog, dict]:
    """Set the day's punches exactly as given. Returns (log, times before).
    Commits. Raises DayEditError for an invalid day."""
    login, lunch, logout, policy = resolve_times(db, employee.id, day, login, lunch, logout, paid_ok)
    log = (db.query(AttendanceLog)
           .filter(AttendanceLog.employee_id == employee.id, AttendanceLog.date == day).first())
    before = {k: hhmm(getattr(log, k)) if log else None for k in TIME_KEYS}
    if log is None:
        from app.services.attendance_status import is_holiday
        loc = location_service.location_for(db, employee)
        log = AttendanceLog(employee_id=employee.id, date=day, is_holiday=is_holiday(db, day, loc.id if loc else None))
        db.add(log)
    log.login_time, log.lunch_time, log.logout_time = login, lunch, logout
    log.worked_minutes = None
    log.is_late, log.is_half_day, log.overtime_minutes, log.is_weekend = attendance_flags(
        day, login, logout, log.active_minutes, bool(log.is_holiday), policy,
    )
    db.commit()
    db.refresh(log)
    return log, before
