"""Day status: present / late / half day / absent / not checked in / holiday /
weekend / sick, casual, paid and unpaid leave — and HR edits re-deriving it.

In-process unit tests on a throwaway in-memory SQLite DB (fixtures shared with
test_attendance_timing). No live backend or real database is touched.

    pytest tests/test_attendance_status.py -v
"""
from datetime import date, datetime

import pytest
from fastapi import HTTPException
from pydantic import ValidationError

from test_attendance_timing import (  # noqa: F401  (fixtures are used by name)
    DUBAI, KOLKATA, WEDNESDAY, admin, at, clock, db, dubai, head_office, make_employee,
)

from app.models.attendance import AttendanceLog
from app.models.audit_log import AuditLog
from app.models.holiday import Holiday
from app.models.leave import LeaveRequest
from app.routers import attendance as attendance_router
from app.routers import holidays as holidays_router
from app.schemas.attendance import AttendanceDayEdit
from app.services.attendance_status import leave_days, resolve

pytestmark = pytest.mark.unit

THURSDAY, SATURDAY, SUNDAY = date(2026, 10, 15), date(2026, 10, 17), date(2026, 10, 18)
NOON_TODAY = at(12, 0)                       # Wed 14 Oct 2026, 12:00 local
EVENING_TODAY = at(18, 0)


def log(login=None, logout=None, *, late=False, half=False, holiday=False, day=WEDNESDAY):
    return AttendanceLog(date=day, login_time=login, logout_time=logout,
                         is_late=late, is_half_day=half, is_holiday=holiday)


def leave(db, emp, kind, start, end, lop=0, status="approved"):
    req = LeaveRequest(employee_id=emp.id, leave_type=kind, start_date=start, end_date=end,
                       days_requested=0, is_lop=lop > 0, lop_days=lop, status=status)
    db.add(req)
    db.commit()
    return req


def row(out, name):
    return next(p for p in out["punches"] if p["name"] == name)


# ── The priority order (pure) ────────────────────────────────────────────────

def test_holiday_beats_weekend_and_punches():
    st = resolve(WEDNESDAY, log(at(9, 0)), holiday="Diwali", leave=None, now_local=EVENING_TODAY)
    assert (st.status, st.holiday) == ("holiday", "Diwali")
    assert resolve(WEDNESDAY, log(holiday=True), holiday=None, leave=None, now_local=EVENING_TODAY).status == "holiday"


def test_only_sunday_is_the_weekend():
    assert resolve(SUNDAY, None, holiday=None, leave=None, now_local=EVENING_TODAY).status == "weekend"
    # Saturday is a working day: not checking in is an absence
    past_saturday = date(2026, 10, 10)
    assert resolve(past_saturday, None, holiday=None, leave=None, now_local=EVENING_TODAY).status == "absent"


@pytest.mark.parametrize("entry, expected", [
    (log(at(9, 0), at(18, 0)), "present"),
    (log(at(10, 45), at(19, 0), late=True), "late"),
    (log(at(14, 0), at(17, 30), late=True, half=True), "half_day"),   # half day outranks late
])
def test_punch_statuses(entry, expected):
    assert resolve(WEDNESDAY, entry, holiday=None, leave=None, now_local=EVENING_TODAY).status == expected


@pytest.mark.parametrize("kind", ["sick_leave", "casual_leave", "paid_leave", "unpaid_leave"])
def test_approved_leave_without_punch(kind):
    st = resolve(WEDNESDAY, None, holiday=None, leave=kind, now_local=EVENING_TODAY)
    assert (st.status, st.leave_conflict) == (kind, False)


def test_punch_on_leave_day_is_present_with_conflict_flag():
    st = resolve(WEDNESDAY, log(at(9, 0)), holiday=None, leave="sick_leave", now_local=EVENING_TODAY)
    assert (st.status, st.leave, st.leave_conflict) == ("present", "sick_leave", True)


def test_no_punch_today_is_not_checked_in_until_1700_then_absent():
    assert resolve(WEDNESDAY, None, holiday=None, leave=None, now_local=NOON_TODAY).status == "not_checked_in"
    assert resolve(WEDNESDAY, None, holiday=None, leave=None, now_local=at(17, 0)).status == "absent"
    assert resolve(date(2026, 10, 13), None, holiday=None, leave=None, now_local=NOON_TODAY).status == "absent"
    assert resolve(THURSDAY, None, holiday=None, leave=None, now_local=NOON_TODAY).status == "upcoming"


def test_stale_stored_flags_are_ignored():
    # Rows saved by the old code: 10:45-19:30 stored as half day / not late,
    # 13:36-17:30 (3 h 54) stored as late but not half day.
    assert resolve(WEDNESDAY, log(at(10, 45), at(19, 30), late=False, half=True),
                   holiday=None, leave=None, now_local=EVENING_TODAY).status == "late"
    assert resolve(WEDNESDAY, log(at(13, 36), at(17, 30), late=True, half=False),
                   holiday=None, leave=None, now_local=EVENING_TODAY).status == "half_day"


def test_row_without_checkin_is_absent_not_present():
    assert resolve(date(2026, 10, 13), log(), holiday=None, leave=None, now_local=NOON_TODAY).status == "absent"


# ── Leave → days ─────────────────────────────────────────────────────────────

def test_earned_leave_is_paid_and_lop_days_are_the_last_working_days():
    req = LeaveRequest(leave_type="earned", start_date=date(2026, 10, 15), end_date=date(2026, 10, 21), lop_days=2)
    days = leave_days([req])           # Thu 15, Fri 16, Sat 17, (Sunday), Mon 19, Tue 20, Wed 21
    assert days == {
        date(2026, 10, 15): "paid_leave", date(2026, 10, 16): "paid_leave", date(2026, 10, 17): "paid_leave",
        date(2026, 10, 19): "paid_leave", date(2026, 10, 20): "unpaid_leave", date(2026, 10, 21): "unpaid_leave",
    }


def test_pending_or_rejected_leave_does_not_count(db, admin, clock):
    emp = make_employee(db, "Priya")
    leave(db, emp, "sick", WEDNESDAY, WEDNESDAY, status="pending")
    clock(EVENING_TODAY)
    out = attendance_router.get_daily_punches(day=WEDNESDAY, db=db, current_user=admin)
    assert row(out, "Priya")["status"] == "absent"


# ── Daily table lists everyone ───────────────────────────────────────────────

def test_daily_table_lists_people_who_never_punched(db, admin, dubai, clock):
    present = make_employee(db, "Asha")
    make_employee(db, "Ravi")                                     # no punch at all
    sick = make_employee(db, "Meera")
    gulf = make_employee(db, "Omar", location=dubai)
    db.add(AttendanceLog(employee_id=present.id, date=WEDNESDAY, login_time=at(9, 0)))
    db.add(Holiday(date=WEDNESDAY, name="Dubai founding day", location_id=dubai.id))
    db.commit()
    leave(db, sick, "sick", WEDNESDAY, WEDNESDAY)
    leave(db, gulf, "casual", WEDNESDAY, WEDNESDAY)               # holiday wins over leave

    clock(NOON_TODAY)
    out = attendance_router.get_daily_punches(day=WEDNESDAY, db=db, current_user=admin)
    assert {p["name"]: p["status"] for p in out["punches"]} == {
        "Admin": "not_checked_in", "Asha": "present", "Ravi": "not_checked_in",
        "Meera": "sick_leave", "Omar": "holiday",
    }
    assert row(out, "Omar")["holiday"] == "Dubai founding day"

    clock(EVENING_TODAY)
    out = attendance_router.get_daily_punches(day=WEDNESDAY, db=db, current_user=admin)
    assert row(out, "Ravi")["status"] == "absent"


def test_all_office_holiday_covers_everyone(db, admin, dubai, clock):
    make_employee(db, "Omar", location=dubai)
    db.add(Holiday(date=WEDNESDAY, name="Company day", location_id=None))
    db.commit()
    clock(EVENING_TODAY)
    out = attendance_router.get_daily_punches(day=WEDNESDAY, db=db, current_user=admin)
    assert {p["status"] for p in out["punches"]} == {"holiday"}


def test_employee_sees_only_own_row(db, admin, clock):
    emp = make_employee(db, "Priya")
    clock(EVENING_TODAY)
    out = attendance_router.get_daily_punches(day=WEDNESDAY, db=db, current_user=emp)
    assert [p["name"] for p in out["punches"]] == ["Priya"]


# ── HR edit re-derives the status ────────────────────────────────────────────

def edit(db, admin, emp, day=WEDNESDAY, **times):
    return attendance_router.edit_attendance_day(
        AttendanceDayEdit(employee_id=emp.id, date=day, **times), request=None, db=db, current_user=admin)


def test_hr_edit_changes_status_both_ways(db, admin, clock):
    clock(EVENING_TODAY)
    emp = make_employee(db, "Priya")
    assert edit(db, admin, emp, login_time="09:00", logout_time="18:00")["status"] == "present"
    assert edit(db, admin, emp, login_time="10:45", logout_time="18:00")["status"] == "late"
    assert edit(db, admin, emp, login_time="09:00", logout_time="12:00")["status"] == "half_day"
    r = edit(db, admin, emp)                                          # clear every punch
    assert (r["status"], r["check_in"], r["check_out"]) == ("absent", None, None)


def test_hr_edit_can_clear_a_single_wrong_punch(db, admin, clock):
    clock(EVENING_TODAY)
    emp = make_employee(db, "Priya")
    edit(db, admin, emp, login_time="09:00", lunch_time="13:00", logout_time="17:05")
    r = edit(db, admin, emp, login_time="09:00", lunch_time="13:00")  # remove the wrong check-out
    assert (r["check_in"], r["lunch"], r["check_out"]) == ("09:00", "13:00", None)


def test_hr_edit_keeps_desktop_agent_minutes_and_is_audited(db, admin, clock):
    clock(EVENING_TODAY)
    emp = make_employee(db, "Priya")
    db.add(AttendanceLog(employee_id=emp.id, date=WEDNESDAY, login_time=at(9, 0), active_minutes=200))
    db.commit()
    edit(db, admin, emp, login_time="09:10", logout_time="18:00")
    saved = db.query(AttendanceLog).filter_by(employee_id=emp.id, date=WEDNESDAY).one()
    assert saved.active_minutes == 200 and saved.is_half_day is True   # agent's 200 min still decide
    audit = db.query(AuditLog).filter_by(action="attendance_edited").one()
    assert audit.details["before"]["login_time"] == "09:00"
    assert audit.details["after"]["login_time"] == "09:10"
    assert audit.performed_by == admin.id


@pytest.mark.parametrize("times, message", [
    ({"login_time": "18:00", "logout_time": "09:00"}, "Check-out must be after check-in"),
    ({"login_time": "09:00", "lunch_time": "08:00", "logout_time": "18:00"}, "Lunch must be between"),
])
def test_hr_edit_rejects_impossible_times(db, admin, clock, times, message):
    clock(EVENING_TODAY)
    emp = make_employee(db, "Priya")
    with pytest.raises(HTTPException) as exc:
        edit(db, admin, emp, **times)
    assert message in exc.value.detail


def test_hr_edit_rejects_future_day_and_12_hour_input(db, admin, clock):
    clock(EVENING_TODAY)
    emp = make_employee(db, "Priya")
    with pytest.raises(HTTPException):
        edit(db, admin, emp, day=THURSDAY, login_time="09:00")
    with pytest.raises(ValidationError):
        AttendanceDayEdit(employee_id=emp.id, date=WEDNESDAY, login_time="9:00 AM")


# ── Monthly report ───────────────────────────────────────────────────────────

def test_monthly_report_counts_every_status(db, admin, clock):
    emp = make_employee(db, "Priya")
    db.add(Holiday(date=date(2026, 10, 2), name="Gandhi Jayanti"))
    db.add_all([
        AttendanceLog(employee_id=emp.id, date=date(2026, 10, 12), login_time=at(9, 0, day=date(2026, 10, 12)),
                      logout_time=at(18, 0, day=date(2026, 10, 12))),
        AttendanceLog(employee_id=emp.id, date=date(2026, 10, 13), login_time=at(10, 45, day=date(2026, 10, 13)),
                      logout_time=at(19, 0, day=date(2026, 10, 13)), is_late=True, overtime_minutes=0),
        AttendanceLog(employee_id=emp.id, date=WEDNESDAY, login_time=at(14, 0), logout_time=at(17, 30),
                      is_late=True, is_half_day=True),
    ])
    db.commit()
    leave(db, emp, "sick", date(2026, 10, 5), date(2026, 10, 6))
    leave(db, emp, "earned", date(2026, 10, 7), date(2026, 10, 9), lop=1)

    clock(EVENING_TODAY)
    r = attendance_router.get_monthly_report(emp.id, request=None, month=10, year=2026, db=db, current_user=admin)

    assert (r.working_days, r.weekend_days, r.holiday_count) == (26, 4, 1)      # 4 Sundays in Oct 2026
    assert (r.present_days, r.late_count, r.half_days, r.absent_days) == (3, 2, 1, 3)   # absent: Thu 1, Sat 3, Sat 10 Oct
    assert (r.sick_leave_days, r.casual_leave_days, r.paid_leave_days, r.unpaid_leave_days) == (2, 0, 2, 1)
    assert r.leave_days == 5
    assert r.attendance_percentage == 27.3        # 3 present of 11 working days elapsed


def test_my_attendance_uses_the_same_status_rule(db, admin, clock):
    from app.routers import analytics_me
    emp = make_employee(db, "Priya")
    db.add(AttendanceLog(employee_id=emp.id, date=WEDNESDAY, login_time=at(9, 0)))
    db.commit()
    leave(db, emp, "casual", WEDNESDAY, WEDNESDAY)
    clock(EVENING_TODAY)
    out = analytics_me.my_attendance(request=None, month=10, year=2026, db=db, current_user=emp)
    assert [d["status"] for d in out["days"]] == ["present"]     # punch wins over the leave


# ── Holiday calendar admin ───────────────────────────────────────────────────

def test_duplicate_holiday_rejected(db, admin):
    payload = holidays_router.HolidayIn(date=WEDNESDAY, name="Diwali")
    holidays_router.create_holiday(payload, request=None, db=db, current_user=admin)
    with pytest.raises(HTTPException) as exc:
        holidays_router.create_holiday(payload, request=None, db=db, current_user=admin)
    assert exc.value.status_code == 422          # a field error under the date


def test_removing_a_holiday_restores_the_normal_status(db, admin, clock):
    emp = make_employee(db, "Priya")
    h = holidays_router.create_holiday(holidays_router.HolidayIn(date=WEDNESDAY, name="Diwali"),
                                       request=None, db=db, current_user=admin)
    clock(EVENING_TODAY)
    assert row(attendance_router.get_daily_punches(day=WEDNESDAY, db=db, current_user=admin), "Priya")["status"] == "holiday"
    holidays_router.delete_holiday(h["id"], request=None, db=db, current_user=admin)
    assert row(attendance_router.get_daily_punches(day=WEDNESDAY, db=db, current_user=admin), "Priya")["status"] == "absent"
