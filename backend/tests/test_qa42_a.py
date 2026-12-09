"""Roadmap 42 A: employee-login QA (EMP-01, 04, 05, 07, 08, 12, 13, 22 and two half days on one day).
In-process, on test_timesheets' fixtures (clock at 18 Nov 2026; Boss manages Alice).
"""
from datetime import date, datetime

import pytest
from fastapi import HTTPException

from app.models.gate import GatePass
from app.models.goal import Goal
from app.models.holiday import Holiday
from app.models.leave import LeaveRequest
from app.models.notification import Notification
from app.models.okr import Objective
from app.routers import analytics_me
from app.routers import attendance as attendance_router
from app.routers import corrections as corr
from app.routers import holidays as H
from app.routers import leaves as L
from app.schemas.leave import LeaveRequestCreate
from app.services import attendance_status, leave_recount, leave_types, payroll_service, salary_advances
from app.services.shift_service import DEFAULT_POLICY
from test_timesheets import admin, alice, bob, boss, clock, day_log, db, emp, no_llm  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit

MON = date(2026, 12, 14)
TUE, WED = date(2026, 12, 15), date(2026, 12, 16)


def ask(db, who, kind="casual", start=MON, end=None, **kw):
    return L.request_leave(LeaveRequestCreate(leave_type=kind, start_date=start, end_date=end or start, **kw),
                           request=None, db=db, current_user=who)


def holiday(db, day, name="Festival", location_id=None):
    h = Holiday(date=day, name=name, location_id=location_id)
    db.add(h)
    db.commit()
    return h


# ─────────────────────────────────────────────────────────────── EMP-01

def test_the_advance_does_not_count_expense_claims_as_earned(db, alice, monkeypatch):
    fields = {"gross_salary": 9886.71, "net_salary": 53668.11, "reimbursement": 46520.64, "paid_days": 5.0,
              "days_in_month": 31, "currency": "INR"}
    monkeypatch.setattr(payroll_service, "calculate", lambda *a, **k: (fields, None))
    e = salary_advances.earned(db, alice, date(2026, 12, 9))
    assert e["net"] == 7147.47 and e["deductions"] == 2739.24 and e["net"] <= e["gross"]


# ─────────────────────────────────────────────────────────────── EMP-04

def test_built_in_leave_skips_holidays(db, alice):
    holiday(db, TUE)
    assert ask(db, alice, start=MON, end=WED).days_requested == 2
    with pytest.raises(HTTPException) as e:
        ask(db, alice, start=TUE, end=TUE, kind="sick")
    assert "No working days" in str(e.value.detail)


def test_hr_can_charge_holidays_on_a_built_in(db, admin, alice):
    holiday(db, TUE)
    assert leave_types.catalog(db)["casual"].holidays == "skipped"
    leave_types.save(db, admin, {"holidays": "charged"}, "casual")
    assert ask(db, alice, start=MON, end=WED).days_requested == 3
    with pytest.raises(HTTPException) as e:
        leave_types.save(db, admin, {"holidays": "charged"}, "comp_off")
    assert e.value.status_code == 422


def test_approved_leave_is_not_laid_on_the_holiday(db, admin, alice, boss):
    holiday(db, TUE)
    req = ask(db, alice, start=MON, end=WED)
    L.approve_leave(req.id, request=None, db=db, current_user=boss)
    days = attendance_status.statuses_for_range(db, alice, MON, WED)
    assert [days[d][0].status for d in (MON, TUE, WED)] == ["casual_leave", "holiday", "casual_leave"]


def test_a_new_holiday_recounts_waiting_leave(db, admin, alice, bob):
    long = ask(db, alice, start=MON, end=WED)
    one = ask(db, bob, start=TUE)
    out = H.create_holiday(H.HolidayIn(date=TUE, name="Founders Day"), request=None, db=db, current_user=admin)
    assert out["leave"]["recounted"] == 1 and out["leave"]["cancelled"] == 1
    db.refresh(long)
    db.refresh(one)
    assert long.days_requested == 2 and one.status == "cancelled"
    assert db.query(Notification).filter_by(employee_id=bob.id, title="Leave request cancelled").count() == 1


def test_the_recount_lists_approved_leave_for_hr(db, admin, alice, boss):
    req = ask(db, alice, start=MON, end=WED)
    L.approve_leave(req.id, request=None, db=db, current_user=boss)
    holiday(db, TUE)
    out = leave_recount.recount(db, TUE, TUE)
    assert out["approved"] and out["approved"][0]["id"] == req.id and db.get(LeaveRequest, req.id).days_requested == 3


# ─────────────────────────────────────────────────────────────── EMP-05

def test_leave_waits_for_next_years_holidays(db, admin, alice):
    holiday(db, date(2026, 12, 25), "Christmas")
    with pytest.raises(HTTPException) as e:
        ask(db, alice, start=date(2027, 2, 1))
    assert "2027 holidays" in str(e.value.detail)
    assert db.query(Notification).filter_by(employee_id=admin.id, title="Add the 2027 holidays").count() == 1
    with pytest.raises(HTTPException):
        ask(db, alice, start=date(2027, 2, 2))
    assert db.query(Notification).filter_by(employee_id=admin.id, title="Add the 2027 holidays").count() == 1  # once
    out = H.copy_year(H.CopyIn(from_year=2026, to_year=2027), request=None, db=db, current_user=admin)
    assert out["copied"] == 1 and db.query(Holiday).filter_by(date=date(2027, 12, 25)).count() == 1
    assert ask(db, alice, start=date(2027, 2, 1)).days_requested == 1


def test_a_company_without_a_holiday_list_books_freely(db, alice):
    assert ask(db, alice, start=date(2027, 2, 1)).days_requested == 1


def test_copy_leaves_moving_festivals_for_hr_to_date(db, admin):
    holiday(db, date(2026, 12, 25), "Christmas")
    holiday(db, date(2026, 11, 9), "Diwali")
    holiday(db, date(2026, 3, 3), "Founders Day")
    holiday(db, date(2025, 3, 3), "Founders Day")                    # same date last year too: copied
    holiday(db, date(2025, 3, 14), "Holi")
    holiday(db, date(2026, 3, 4), "Holi")
    out = H.copy_year(H.CopyIn(from_year=2026, to_year=2027), request=None, db=db, current_user=admin)
    assert out["copied"] == 2 and sorted(x["name"] for x in out["to_set"]) == ["Diwali", "Holi"]
    assert db.query(Holiday).filter(Holiday.date >= date(2027, 1, 1)).count() == 2
    H.create_holiday(H.HolidayIn(date=date(2027, 10, 29), name="Diwali"), request=None, db=db, current_user=admin)
    again = H.copy_year(H.CopyIn(from_year=2026, to_year=2027), request=None, db=db, current_user=admin)
    assert [x["name"] for x in again["to_set"]] == ["Holi"]                # Diwali is dated now


def test_copy_skips_a_day_that_is_a_holiday_already(db, admin):
    holiday(db, date(2026, 1, 26), "Republic Day")
    holiday(db, date(2027, 1, 26), "Republic Day")
    out = H.copy_year(H.CopyIn(from_year=2026, to_year=2027), request=None, db=db, current_user=admin)
    assert out["copied"] == 0 and out["skipped"][0]["why"] == "Already a holiday"


# ─────────────────────────────────────────────────────────────── EMP-07 / EMP-13

def cask(db, e, day=date(2026, 11, 16), login=None, lunch=None, logout=None):
    return corr.request_correction(corr.CorrectionIn(date=day, login_time=login, lunch_time=lunch, logout_time=logout,
                                                     reason="Forgot to punch"), request=None, db=db, current_user=e)


def test_a_correction_needs_a_time(db, alice, clock):
    day_log(db, alice, date(2026, 11, 16), "09:10", "18:00")
    with pytest.raises(HTTPException) as e:
        cask(db, alice)
    assert e.value.status_code == 422 and e.value.detail[0]["loc"] == ["body", "login_time"]


def test_a_blank_time_keeps_the_days_own(db, alice, boss, clock):
    day_log(db, alice, date(2026, 11, 16), "09:10", "18:00")
    c = cask(db, alice, logout="19:00")
    assert c["login_time"] == "09:10" and c["logout_time"] == "19:00"
    corr.approve_correction(c["id"], corr.DecisionIn(), request=None, db=db, current_user=boss)
    from app.services.day_edit import current_times
    assert current_times(db, alice.id, date(2026, 11, 16)) == {"login_time": "09:10", "lunch_time": None,
                                                                "logout_time": "19:00"}


def test_a_24_hour_day_is_refused(db, alice, clock):
    with pytest.raises(HTTPException) as e:
        cask(db, alice, login="00:00", logout="23:59")
    assert e.value.status_code == 422 and e.value.detail[0]["loc"] == ["body", "logout_time"]


# ─────────────────────────────────────────────────────────────── EMP-08

def test_the_dashboard_uses_the_attendance_pages_numbers(db, alice, clock):
    day_log(db, alice, date(2026, 11, 16), "10:30", "19:00")          # late on the default shift
    day_log(db, alice, date(2026, 11, 17), "09:00", "18:00")
    rep = attendance_router.get_monthly_report(alice.id, request=None, month=11, year=2026, db=db, current_user=alice)
    m = analytics_me._metrics_for(db, alice, 11, 2026)
    assert (m["days_present"], m["late_days"], m["attendance_percentage"], m["working_days"]) == \
        (rep.present_days + rep.wfh_days, rep.late_count, rep.attendance_percentage, rep.elapsed_days)
    assert m["active_hours"] == 17.5                                   # from the punches, no desktop agent


# ─────────────────────────────────────────────────────────────── EMP-12

def test_no_full_day_leave_on_a_gate_pass_day(db, alice):
    db.add(GatePass(employee_id=alice.id, day=MON, kind="personal", out_time=datetime(2026, 12, 14, 11).time(),
                    back_time=datetime(2026, 12, 14, 12).time(), status="approved"))
    db.commit()
    with pytest.raises(HTTPException) as e:
        ask(db, alice)
    assert e.value.status_code == 409 and "gate pass" in e.value.detail
    assert ask(db, alice, half_day="second").days_requested == 0.5


# ─────────────────────────────────────────────────────────────── two half days

def test_two_halves_make_one_day(db, alice, boss):
    a = ask(db, alice, half_day="first")
    b = ask(db, alice, kind="sick", half_day="second")
    with pytest.raises(HTTPException) as e:
        ask(db, alice, half_day="first")
    assert "first half" in str(e.value.detail)
    for r in (a, b):
        L.approve_leave(r.id, request=None, db=db, current_user=boss)
    st = attendance_status.statuses_for_range(db, alice, MON, MON)[MON][0]
    assert st.half_leave is None and [str(p) for p in st.leave.parts] == ["casual_leave", "sick_leave"]
    assert payroll_service.day_value(st, DEFAULT_POLICY, MON) == (1.0, 0.0)
    rep = attendance_router.get_monthly_report(alice.id, request=None, month=12, year=2026, db=db, current_user=alice)
    assert rep.casual_leave_days == 0.5 and rep.sick_leave_days == 0.5 and rep.leave_by_type == {"casual": 0.5,
                                                                                                  "sick": 0.5}


# ─────────────────────────────────────────────────────────────── EMP-22

def test_key_results_of_a_closed_objective_are_not_active(db, alice):
    o = Objective(title="Quality", level="personal", owner_id=alice.id, status="closed")
    db.add(o)
    db.commit()
    db.add_all([Goal(employee_id=alice.id, objective_id=o.id, title="Escapes", target_value=10, current_value=4,
                     category="kpi", status="active"),
                Goal(employee_id=alice.id, title="Training", target_value=10, current_value=4, category="training",
                     status="active")])
    db.commit()
    from app.routers.goals import score
    s = score(analytics_me._settled(db, db.query(Goal).filter_by(employee_id=alice.id).all()))
    assert (s["active"], s["missed"]) == (1, 1)
