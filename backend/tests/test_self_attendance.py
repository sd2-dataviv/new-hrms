"""Go-live Stage 3: what an employee (their desktop agent) may report about their own attendance through
POST /attendance/log. Payroll pays from these rows, so nobody rewrites their own past days.

    pytest tests/test_self_attendance.py -v
"""
from datetime import date, datetime

import pytest
from fastapi import HTTPException

from app.models.attendance import AttendanceLog
from app.routers.attendance import log_attendance
from app.schemas.attendance import AttendanceLogCreate
from test_punches import clock, db, make_employee  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit
TODAY = date(2026, 11, 17)


def send(db, user, emp, **kw):
    return log_attendance(AttendanceLogCreate(employee_id=emp.id, **kw), db, user)


def test_an_employee_cannot_rewrite_a_past_day_or_mark_a_holiday(db, clock):
    clock(datetime(2026, 11, 17, 11, 0))
    alice = make_employee(db, "Alice")
    with pytest.raises(HTTPException) as e:
        send(db, alice, alice, date=date(2026, 11, 10), login_time=datetime(2026, 11, 10, 9, 0),
             logout_time=datetime(2026, 11, 10, 21, 0))
    assert e.value.status_code == 403
    row = send(db, alice, alice, date=TODAY, login_time=datetime(2026, 11, 17, 10, 50), is_holiday=True,
               active_minutes=5)
    assert row.is_holiday is False


def test_a_login_is_never_earlier_than_the_server_can_vouch_for(db, clock):
    clock(datetime(2026, 11, 17, 11, 0))
    alice = make_employee(db, "Alice")
    row = send(db, alice, alice, date=TODAY, login_time=datetime(2026, 11, 17, 7, 0))    # 4 h back-dated
    assert row.login_time == datetime(2026, 11, 17, 10, 30)                                  # 30 min leeway
    clock(datetime(2026, 11, 17, 18, 0))
    row = send(db, alice, alice, date=TODAY, login_time=datetime(2026, 11, 17, 6, 0),
               logout_time=datetime(2026, 11, 17, 18, 0), active_minutes=400)
    assert row.login_time == datetime(2026, 11, 17, 10, 30)                                  # not moved earlier
    with pytest.raises(HTTPException) as e:
        send(db, alice, alice, date=TODAY, logout_time=datetime(2026, 11, 17, 23, 0))         # the future
    assert e.value.status_code == 422


def test_a_day_with_punches_keeps_them(db, clock):
    clock(datetime(2026, 11, 17, 18, 0))
    alice = make_employee(db, "Alice")
    db.add(AttendanceLog(employee_id=alice.id, date=TODAY, login_time=datetime(2026, 11, 17, 9, 58),
                         logout_time=datetime(2026, 11, 17, 18, 2), worked_minutes=480))
    db.commit()
    row = send(db, alice, alice, date=TODAY, login_time=datetime(2026, 11, 17, 6, 0),
               logout_time=datetime(2026, 11, 17, 18, 0), active_minutes=300)
    assert (row.login_time, row.worked_minutes, row.active_minutes) == (datetime(2026, 11, 17, 9, 58), 480, 300)


def test_night_shift_just_after_midnight_may_finish_yesterday(db, clock):
    clock(datetime(2026, 11, 18, 2, 0))
    alice = make_employee(db, "Alice")
    row = send(db, alice, alice, date=TODAY, logout_time=datetime(2026, 11, 18, 1, 55), active_minutes=60)
    assert row.date == TODAY


def test_hr_still_logs_any_day(db, clock):
    clock(datetime(2026, 11, 17, 11, 0))
    hr = make_employee(db, "Hr", role="admin")
    alice = make_employee(db, "Alice")
    row = send(db, hr, alice, date=date(2026, 11, 10), login_time=datetime(2026, 11, 10, 9, 0),
               logout_time=datetime(2026, 11, 10, 18, 0), is_holiday=True)
    assert row.is_holiday is True and row.login_time == datetime(2026, 11, 10, 9, 0)
