"""Roadmap 42: one month of one person's attendance, one rule for the Attendance page, the dashboard and its trend.

The days come from attendance_status (holidays, leave, shifts, punch times); payroll reads the same statuses.
"""
import calendar
from datetime import date

from sqlalchemy.orm import Session

from app.models.employee import Employee
from app.services import attendance_status, location_service
from app.services.shift_service import ShiftResolver


def month(db: Session, employee: Employee, year: int, month: int) -> dict:
    """The monthly report's figures (schemas.attendance.MonthlyAttendanceReport without the person) and
    `elapsed_days`, the working days so far."""
    # Every day of the month through the shared status rule; days still ahead
    # (and today before check-out time) are not counted yet.
    first, last = date(year, month, 1), date(year, month, calendar.monthrange(year, month)[1])
    days = attendance_status.statuses_for_range(db, employee, first, last)
    # Days before joining / after the last working day are not part of the month for them
    days = {d: v for d, v in days.items() if v[0].status not in attendance_status.NOT_EMPLOYED
            and v[0].status != attendance_status.BEFORE_GO_LIVE}
    shifts = ShiftResolver(db)
    weekday = {d: v for d, v in days.items() if not shifts.is_off(employee.id, d)}   # the shift's working days
    count = lambda *statuses: sum(1 for st, _ in weekday.values() if st.status in statuses)  # noqa: E731

    weekend_days   = len(days) - len(weekday)
    holiday_count  = count("holiday")
    working_days   = len(weekday) - holiday_count
    present_st     = [(st, log) for st, log in weekday.values() if st.status in attendance_status.PUNCH_STATUSES]
    present        = [log for _, log in present_st]
    present_days   = len(present)
    flags          = [attendance_status.live_flags(log, shifts.policy(employee.id, log.date)) if log is not None
                      else (False, False, 0) for log in present]   # 47 A: office network days have no row
    # A day with a half-day leave: late only as its status says, never a half day
    flags          = [(st.status == "late", False, ot) if st.half_leave else (late, half, ot)
                      for (st, _), (late, half, ot) in zip(present_st, flags)]
    late_count     = sum(1 for late, _, _ in flags if late)
    half_days      = sum(1 for _, half, _ in flags if half)
    overtime_mins  = sum(ot for _, _, ot in flags)
    absent_days    = count("absent")
    # Leave days, a half-day leave counting 0.5 (also when the other half was worked)
    leave = {s: 0.0 for s in attendance_status.LEAVE_STATUSES}
    by_type: dict[str, float] = {}           # 38 B: every type's days (its unpaid days too), calendar-day ones on offs
    for st, _ in days.values():
        if not st.leave or st.leave == attendance_status.WFH or not (st.status == st.leave or st.half_leave):
            continue
        for lv, n in attendance_status.leave_parts(st):         # 42: two half leaves: each half
            code = getattr(lv, "code", None) or str(lv).removesuffix("_leave")
            by_type[code] = by_type.get(code, 0.0) + n
    for st, _ in weekday.values():
        if not (st.leave and (st.status == st.leave or st.half_leave)):
            continue
        for lv, n in attendance_status.leave_parts(st):
            part = float(getattr(lv, "lop", 0) or 0) * n          # a half-paid last LOP day
            if lv in leave:
                leave[lv] += n - part
            leave["unpaid_leave"] += part
    wfh_days       = count(attendance_status.WFH)
    today          = location_service.now_in(location_service.timezone_for(db, employee)).date()
    elapsed        = sum(1 for d, (st, _) in weekday.items()          # leave booked ahead isn't a day gone by
                         if d <= today and st.status not in ("holiday", "upcoming", "not_checked_in"))
    attendance_pct = round((present_days + wfh_days) / elapsed * 100, 1) if elapsed > 0 else 0.0

    return dict(
        month=month,
        year=year,
        working_days=working_days,
        present_days=present_days,
        absent_days=absent_days,
        late_count=late_count,
        half_days=half_days,
        overtime_hours=round(overtime_mins / 60, 2),
        holiday_count=holiday_count,
        weekend_days=weekend_days,
        attendance_percentage=attendance_pct,
        sick_leave_days=leave["sick_leave"],
        casual_leave_days=leave["casual_leave"],
        paid_leave_days=leave["paid_leave"],
        unpaid_leave_days=leave["unpaid_leave"],
        leave_days=sum(by_type.values()),
        leave_by_type=by_type,
        wfh_days=wfh_days,
        no_punch_days=count(attendance_status.NO_PUNCH),
        needs_check_days=count(attendance_status.NEEDS_CHECK),
        office_network_days=sum(1 for st, _ in weekday.values() if st.via == "office_network"),
        elapsed_days=elapsed,
    )
