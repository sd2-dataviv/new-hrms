"""47 B: the Needs Check Reviewer. A "Needs Check" day (no punch while the site's camera was down) that nobody
settled for 3 days: look for other signs they worked, and suggest what HR can do.

  signed in from somewhere else that day, or a correction asked   a note only ("likely worked")
  nothing at all                                                  Mark Unpaid, for HR to approve
"""
from __future__ import annotations

from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from app.services import agent_runtime as rt
from app.services import attendance_status, location_service

WAIT_DAYS = 3          # give the person this long to confirm the day
LOOK_BACK_DAYS = 14


def _logins_that_day(db, emp, day: date) -> list[datetime]:
    from app.models.security import LoginEvent
    tz = ZoneInfo(location_service.timezone_for(db, emp))
    lo = datetime.combine(day, datetime.min.time(), tzinfo=tz).astimezone(ZoneInfo("UTC")).replace(tzinfo=None)
    return [at for (at,) in db.query(LoginEvent.at).filter(LoginEvent.employee_id == emp.id, LoginEvent.ok == True,  # noqa: E712
                                                           LoginEvent.at >= lo, LoginEvent.at < lo + timedelta(days=1))]


def _corrections(db, emp, day: date) -> int:
    from app.models.timesheet import AttendanceCorrection
    return db.query(AttendanceCorrection.id).filter(AttendanceCorrection.employee_id == emp.id,
                                                    AttendanceCorrection.date == day,
                                                    AttendanceCorrection.status.in_(("pending", "approved"))).count()


def run(ctx: rt.Context) -> None:
    from app.models.employee import Employee
    db = ctx.db
    end, start = ctx.today - timedelta(days=WAIT_DAYS), ctx.today - timedelta(days=LOOK_BACK_DAYS)
    staff = db.query(Employee).execution_options(skip_scope=True).filter(Employee.is_active == True).all()  # noqa: E712
    by = attendance_status.statuses_for_range_many(db, staff, start, end)
    for emp in staff:
        for day, (st, _) in sorted(by.get(emp.id, {}).items()):
            if st.status != attendance_status.NEEDS_CHECK:
                continue
            logins, fixes = _logins_that_day(db, emp, day), _corrections(db, emp, day)
            evidence = [{"label": "Why", "value": st.note or ""},
                        {"label": "Sign-ins that day", "value": str(len(logins))},
                        {"label": "Corrections asked", "value": str(fixes)}]
            when = f"{day:%a %d %b}"
            if logins or fixes:
                ctx.suggest(employee_id=emp.id, day=day, key=f"{emp.id}:{day}", evidence=evidence,
                            title=f"{emp.name}, {when}: likely worked",
                            detail="No punch, but " + ("they signed in to HR Manager" if logins else "a correction was asked")
                                   + f" that day, and {st.note or 'the camera was down'}. Nothing to do unless you disagree.")
            else:
                ctx.suggest(employee_id=emp.id, day=day, key=f"{emp.id}:{day}", evidence=evidence,
                            title=f"{emp.name}, {when}: no sign of work",
                            detail=f"No punch, no sign-in, no correction after {WAIT_DAYS} days ({st.note or 'camera down'}). "
                                   "The day is still paid until you settle it.",
                            action="mark_unpaid", params={"reason": "No sign of work; no punch, sign-in or correction"})


def mark_unpaid(db, item, actor) -> str:
    """Approved by HR: the day is recorded as unpaid leave (the same as Attendance -> Mark Unpaid)."""
    from app.models.employee import Employee
    from app.routers import leaves
    from app.schemas.leave import LeaveRequestCreate
    emp = db.get(Employee, item.employee_id)
    day = item.day
    if emp is None or attendance_status.statuses_for_range(db, emp, day, day)[day][0].status != attendance_status.NEEDS_CHECK:
        raise rt.ActionSkipped("Already settled: no change made")
    body = LeaveRequestCreate(employee_id=emp.id, leave_type="unpaid", start_date=day, end_date=day,
                              reason=(item.params or {}).get("reason") or "Marked unpaid from the Agent Inbox")
    leaves._file_leave(body, None, db, actor, mark_unpaid=True)
    return f"{emp.name}, {day:%d %b}: marked unpaid"


rt.register(rt.AgentSpec(
    key="needs_check_reviewer", name="Needs Check Reviewer",
    description="Looks at no-punch days from a camera outage that nobody settled in 3 days, and suggests marking "
                "them unpaid when there is no sign of work.",
    run=run, actions={"mark_unpaid": rt.ActionSpec(mark_unpaid, "Mark Unpaid", max_level=1)}))
