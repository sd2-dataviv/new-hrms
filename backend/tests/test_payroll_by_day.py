"""Monthly pay by day, the late cut, and half-day leave.

basic = monthly salary x paid days / days in the month, where each calendar
day is worth its attendance status (payroll_service.day_value). A late day
loses LATE_DEDUCTION_HOURS (2) of that day's pay. Hours worked still come
from any source (desktop agent, punches, check-in / check-out) for overtime
and the "Hours worked" figure.

    pytest tests/test_payroll_by_day.py -v
"""
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import pytest
from fastapi import HTTPException
from pydantic import ValidationError

from app.models.attendance import AttendanceLog
from app.models.leave import LeaveBalance, LeaveRequest
from app.routers import attendance as attendance_router
from app.routers import leaves as leaves_router
from app.schemas.leave import LeaveRequestCreate
from app.services import attendance_status, location_service, payroll_service
from test_punches import db, make_employee  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit
SALARY = 31_000.0            # October 2026 has 31 days: 1,000 a day
PER_DAY = SALARY / 31
SHIFT_H = 9                  # the General shift, 10:00-19:00 (Sunday off)
OCT = [date(2026, 10, d) for d in range(1, 32)]
WORKDAYS = [d for d in OCT if d.weekday() != 6]          # 27 days; 4 Sundays


@pytest.fixture(autouse=True)
def november(monkeypatch):
    """Now = 10 Nov 2026, so all of October is over."""
    now = datetime(2026, 11, 10, 12, tzinfo=ZoneInfo("Asia/Kolkata"))
    monkeypatch.setattr(location_service, "utc_now", lambda: now.astimezone(ZoneInfo("UTC")))


@pytest.fixture
def emp(db):
    e = make_employee(db, "Pat")
    e.monthly_salary = SALARY
    db.commit()
    return e


def at(d: date, hh, mm=0):
    return datetime.combine(d, time(hh, mm))


def work(db, emp, d: date, start=(10, 0), end=(19, 0), **kw):
    db.add(AttendanceLog(employee_id=emp.id, date=d, login_time=at(d, *start),
                         logout_time=at(d, *end) if end else None, **kw))
    db.commit()


def leave(db, emp, d: date, end: date | None = None, kind="casual", half=None, lop=0.0, days=None):
    db.add(LeaveRequest(employee_id=emp.id, leave_type=kind, start_date=d, end_date=end or d, status="approved",
                        days_requested=days if days is not None else (0.5 if half else 1), half_day=half,
                        is_lop=lop > 0, lop_days=lop))
    db.commit()


def pay(db, emp):
    return payroll_service.compute_payroll(db, emp.id, 10, 2026)


# ── Pay by day ───────────────────────────────────────────────────────────────

def test_a_full_month_is_the_full_salary(db, emp):
    for d in WORKDAYS:
        work(db, emp, d)
    r = pay(db, emp)
    assert (r.paid_days, r.days_in_month, r.lop_days, r.late_days) == (31, 31, 0, 0)
    assert r.basic_salary == SALARY and r.hra == round(SALARY * 0.4, 2) and r.leave_deduction == 0


def test_absent_days_are_unpaid(db, emp):
    for d in WORKDAYS[3:]:                       # missed the first three working days
        work(db, emp, d)
    r = pay(db, emp)
    assert r.paid_days == 28 and r.lop_days == 3
    assert r.basic_salary == round(PER_DAY * 28, 2)


def _late_on(db, emp, days):
    for d in WORKDAYS:
        work(db, emp, d, start=(10, 45) if d in days else (10, 0))      # grace ends 10:30


def test_three_late_days_a_month_are_allowed(db, emp):
    _late_on(db, emp, WORKDAYS[:3])
    r = pay(db, emp)
    assert r.late_days == 3 and r.late_deduction == 0 and r.paid_days == 31 and r.basic_salary == SALARY
    assert r.late_allowed == 3


def test_from_the_fourth_late_day_each_loses_two_hours_of_that_days_pay(db, emp):
    _late_on(db, emp, WORKDAYS[:5])                     # 5 late: the 4th and 5th are cut
    r = pay(db, emp)
    cut = 2 / SHIFT_H
    assert r.late_days == 5 and r.paid_days == pytest.approx(31 - 2 * cut, abs=1e-3)
    assert r.late_deduction == round(PER_DAY * 2 * cut, 2)
    assert r.basic_salary == round(PER_DAY * (31 - 2 * cut), 2)


def test_the_allowance_follows_the_setting(db, emp, monkeypatch):
    monkeypatch.setattr(payroll_service.settings, "LATE_ALLOWED_PER_MONTH", 0)
    _late_on(db, emp, WORKDAYS[:1])
    assert pay(db, emp).late_deduction == round(PER_DAY * 2 / SHIFT_H, 2)


def test_late_cut_follows_the_setting(db, emp, monkeypatch):
    monkeypatch.setattr(payroll_service.settings, "LATE_DEDUCTION_HOURS", 0)
    _late_on(db, emp, WORKDAYS[:6])
    assert pay(db, emp).late_deduction == 0


def test_a_half_day_of_work_pays_half(db, emp):
    work(db, emp, WORKDAYS[0], end=(12, 0))       # 2 h: under the 4 h half-day limit
    r = pay(db, emp)
    # 4 Sundays + 0.5; the other 26 working days absent
    assert r.paid_days == 4.5 and r.lop_days == 26.5


def test_paid_leave_and_holidays_are_paid_unpaid_leave_is_not(db, emp):
    for d in WORKDAYS[4:]:
        work(db, emp, d)
    leave(db, emp, WORKDAYS[0], WORKDAYS[1])                                   # 2 days casual
    leave(db, emp, WORKDAYS[2], WORKDAYS[3], kind="earned", lop=2, days=2)     # 2 days, no balance: LOP
    r = pay(db, emp)
    assert r.paid_days == 29 and r.lop_days == 2 and r.leave_deduction == 0   # LOP is not deducted twice


def test_desktop_agent_days_without_check_in_count_as_present(db, emp):
    for d in WORKDAYS:
        db.add(AttendanceLog(employee_id=emp.id, date=d, active_minutes=420))
    db.commit()
    r = pay(db, emp)
    assert r.paid_days == 31 and r.active_hours == 27 * 7


def test_no_attendance_and_no_leave_is_refused(db, emp):
    with pytest.raises(ValueError, match="No attendance data"):
        pay(db, emp)


def test_a_day_without_check_out_is_paid_with_a_warning(db, emp):
    for d in WORKDAYS:
        work(db, emp, d, end=None if d == WORKDAYS[0] else (19, 0))
    r = pay(db, emp)
    assert r.paid_days == 31
    assert any("no check-out" in w and "01 Oct" in w for w in r.warnings)


def test_a_month_not_over_is_counted_up_to_today(db, emp, monkeypatch):
    now = datetime(2026, 10, 15, 12, tzinfo=ZoneInfo("Asia/Kolkata"))
    monkeypatch.setattr(location_service, "utc_now", lambda: now.astimezone(ZoneInfo("UTC")))
    for d in [d for d in WORKDAYS if d < date(2026, 10, 15)]:
        work(db, emp, d)
    r = pay(db, emp)
    assert r.paid_days == 14          # 1-14 Oct: 12 working days + 2 Sundays
    assert any("is not over" in w for w in r.warnings)


# ── Half-day leave ───────────────────────────────────────────────────────────

def test_half_day_leave_with_the_other_half_worked_is_a_full_paid_day(db, emp):
    for d in WORKDAYS:
        work(db, emp, d)
    first = WORKDAYS[0]
    db.query(AttendanceLog).filter_by(date=first).one().login_time = at(first, 14, 30)   # came after lunch
    db.commit()
    leave(db, emp, first, half="first")
    st = attendance_status.statuses_for_range(db, emp, first, first)[first][0]
    assert (st.status, st.half_leave, st.leave) == ("present", "first", "casual_leave")   # not late, not a half day
    r = pay(db, emp)
    assert r.paid_days == 31 and r.late_days == 0


def test_half_day_leave_not_worked_pays_half(db, emp):
    for d in WORKDAYS[1:]:
        work(db, emp, d)
    leave(db, emp, WORKDAYS[0], half="second")
    r = pay(db, emp)
    assert r.paid_days == 30.5 and r.lop_days == 0.5


def test_second_half_leave_still_judges_the_morning(db, emp):
    d = WORKDAYS[0]
    work(db, emp, d, start=(11, 0), end=(14, 0))
    leave(db, emp, d, half="second")
    st = attendance_status.statuses_for_range(db, emp, d, d)[d][0]
    assert st.status == "late"
    value, cut = payroll_service.day_value(st, payroll_service.ShiftResolver(db).policy(emp.id, d), d)
    assert value == pytest.approx(1 - 2 / SHIFT_H) and cut == pytest.approx(2 / SHIFT_H)


def test_unpaid_half_day_leave(db, emp):
    leave(db, emp, WORKDAYS[0], half="first", lop=0.5)
    work(db, emp, WORKDAYS[0], start=(14, 30))
    r = pay(db, emp)
    assert r.paid_days == 4 + 0.5     # Sundays + the worked half only


def test_monthly_report_counts_half_a_leave_day(db, emp):
    leave(db, emp, WORKDAYS[0], half="first")
    work(db, emp, WORKDAYS[1])
    rep = attendance_router.get_monthly_report(emp.id, request=None, month=10, year=2026, db=db, current_user=emp)
    assert rep.casual_leave_days == 0.5 and rep.leave_days == 0.5


def test_requesting_a_half_day_uses_half_a_day_of_balance(db, emp, monkeypatch):
    monkeypatch.setattr(leaves_router, "notify", lambda *a, **k: None)
    monkeypatch.setattr(leaves_router, "log_action", lambda *a, **k: None)
    day = date.today() + timedelta(days=(7 - date.today().weekday()) % 7 or 7)     # next Monday
    req = leaves_router.request_leave(
        LeaveRequestCreate(leave_type="casual", start_date=day, end_date=day, half_day="first"),
        request=None, db=db, current_user=emp)
    assert req.days_requested == 0.5 and req.half_day == "first" and not req.is_lop
    admin = make_employee(db, "Boss", role="admin")
    monkeypatch.setattr(leaves_router, "_ensure_can_decide", lambda *a: None)
    leaves_router.approve_leave(req.id, request=None, db=db, current_user=admin)
    bal = db.query(LeaveBalance).filter_by(employee_id=emp.id, leave_type="casual").one()
    assert bal.used_days == 0.5 and bal.total_days - bal.used_days == 11.5


def test_a_half_day_is_one_day_only():
    with pytest.raises(ValidationError, match="one day"):
        LeaveRequestCreate(leave_type="casual", start_date=date.today() + timedelta(days=3),
                           end_date=date.today() + timedelta(days=4), half_day="first")
    with pytest.raises(ValidationError):
        LeaveRequestCreate(leave_type="casual", start_date=date.today() + timedelta(days=3),
                           end_date=date.today() + timedelta(days=3), half_day="morning")


def test_half_day_on_a_weekly_off_is_refused(db, emp, monkeypatch):
    monkeypatch.setattr(leaves_router, "notify", lambda *a, **k: None)
    sunday = date.today() + timedelta(days=(6 - date.today().weekday()) % 7 or 7)
    with pytest.raises(HTTPException) as err:
        leaves_router.request_leave(LeaveRequestCreate(leave_type="casual", start_date=sunday, end_date=sunday,
                                                       half_day="second"), request=None, db=db, current_user=emp)
    assert err.value.status_code == 400
