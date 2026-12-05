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

Signed-off months (timesheet_service) refuse both.
"""
from datetime import date, datetime, time, timedelta

from sqlalchemy.orm import Session

from app.models.attendance import AttendanceLog
from app.models.employee import Employee
from app.services import location_service
from app.services.attendance_punch import attendance_flags
from app.services.shift_service import policy_for

TIME_KEYS = ("login_time", "lunch_time", "logout_time")


class DayEditError(ValueError):
    """The times don't make a valid day; the message says why."""


def hhmm(dt) -> str | None:
    return dt.strftime("%H:%M") if dt else None


def _at(day: date, value) -> datetime | None:
    if value is None or value == "":
        return None
    t = value if isinstance(value, time) else time.fromisoformat(value)
    return datetime.combine(day, t.replace(second=0, microsecond=0))


def resolve_times(db: Session, employee_id: int, day: date, login, lunch, logout):
    """The three punches as datetimes on the shift day, validated."""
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
    return login, lunch, logout, policy


def current_times(db: Session, employee_id: int, day: date) -> dict:
    log = (db.query(AttendanceLog)
           .filter(AttendanceLog.employee_id == employee_id, AttendanceLog.date == day).first())
    return {k: hhmm(getattr(log, k)) if log else None for k in TIME_KEYS}


def apply_day_times(db: Session, employee: Employee, day: date, login, lunch, logout) -> tuple[AttendanceLog, dict]:
    """Set the day's punches exactly as given. Returns (log, times before).
    Commits. Raises DayEditError for an invalid day."""
    login, lunch, logout, policy = resolve_times(db, employee.id, day, login, lunch, logout)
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
