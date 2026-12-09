"""
Who may decide on whose attendance, and which months are signed off.

A manager acts on their DIRECT reports only, never on themselves; HR (admin)
on everyone. A signed-off employee-month (TimesheetSignoff) is closed: HR's
edits, the manual log and correction requests for its days are refused until
HR reopens it. Only a month that has ended can be signed off, so live punches
never land in a closed month.
"""
from calendar import monthrange
from datetime import date

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.core.dependencies import is_manager_of, team_member_ids
from app.models.employee import Employee
from app.models.timesheet import TimesheetSignoff


def scope_ids(actor: Employee, db: Session) -> list[int] | None:
    """Employees `actor` may decide for: None = everyone (HR)."""
    if actor.role == "admin":
        return None
    return team_member_ids(actor, db)


def ensure_can_decide(actor: Employee, employee_id: int, db: Session, what: str = "attendance") -> None:
    if actor.role == "admin":
        from app.core.dependencies import ensure_hr_not_deciding_own
        ensure_hr_not_deciding_own(db, actor, employee_id, what)
        return
    if employee_id == actor.id:
        raise HTTPException(403, f"You cannot decide on your own {what}")
    if not is_manager_of(actor, employee_id, db):
        raise HTTPException(403, "This employee is not one of your direct reports")


def signoff_for(db: Session, employee_id: int, day: date) -> TimesheetSignoff | None:
    return (db.query(TimesheetSignoff)
            .filter(TimesheetSignoff.employee_id == employee_id,
                    TimesheetSignoff.year == day.year, TimesheetSignoff.month == day.month)
            .first())


def is_locked(db: Session, employee_id: int, day: date) -> bool:
    return signoff_for(db, employee_id, day) is not None


def locked_months(db: Session, employee_ids: list[int]) -> set[tuple[int, int, int]]:
    """{(employee_id, year, month)} signed off, for many employees at once."""
    if not employee_ids:
        return set()
    rows = (db.query(TimesheetSignoff.employee_id, TimesheetSignoff.year, TimesheetSignoff.month)
            .filter(TimesheetSignoff.employee_id.in_(employee_ids)).all())
    return {(r[0], r[1], r[2]) for r in rows}


def ensure_unlocked(db: Session, employee_id: int, day: date) -> None:
    if is_locked(db, employee_id, day):
        raise HTTPException(409, f"{day:%B %Y} is signed off for this employee. Ask HR to reopen it first.")


MIN_DAY, MAX_DAY = date(2000, 1, 1), date(2100, 12, 31)
DAY_RANGE_TEXT = "Pick a date between 2000 and 2100"


def ensure_day_in_range(day: date | None, field: str = "date", where: str = "query") -> date | None:
    """A 422 field error for a date outside 2000-2100 (far dates overflow the day arithmetic)."""
    if day is not None and not (MIN_DAY <= day <= MAX_DAY):
        raise HTTPException(422, [{"loc": [where, field], "msg": DAY_RANGE_TEXT, "type": "value_error"}])
    return day


def ensure_payroll_open(db: Session, employee_id: int, day: date) -> None:
    """A month whose regular payroll is final takes no attendance change (the rule leave uses)."""
    from app.models.payroll import PayrollRecord
    final = (db.query(PayrollRecord.id).filter(PayrollRecord.employee_id == employee_id, PayrollRecord.year == day.year,
                                                PayrollRecord.month == day.month, PayrollRecord.status == "final",
                                                PayrollRecord.run_kind == "regular").first())
    if final is not None:
        raise HTTPException(409, f"{day:%B %Y}'s payroll is final: reopen it before changing attendance")


def month_range(year: int, month: int) -> tuple[date, date]:
    return date(year, month, 1), date(year, month, monthrange(year, month)[1])


def month_has_ended(year: int, month: int, today: date) -> bool:
    return month_range(year, month)[1] < today
