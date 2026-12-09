"""Pre-tester sweep after 42, time and leave: the bugs a round-3 tester would find, fixed first.
In-process, on test_timesheets' fixtures (clock at 18 Nov 2026; Boss manages Alice; Sunday off).
"""
from datetime import date, datetime

import pytest
from fastapi import HTTPException

from app.models.holiday import Holiday
from app.models.leave import CompOffCredit, LeaveRequest
from app.models.location import Location
from app.models.notification import Notification
from app.models.org import OvertimeApproval
from app.routers import attendance as attendance_router
from app.routers import corrections as corr
from app.routers import holidays as H
from app.routers import leaves as L
from app.routers import overtime as OT
from app.schemas.leave import LeaveRequestCreate
from app.services import attendance_status, attendance_summary, day_edit, leave_policy
from test_timesheets import admin, alice, bob, boss, clock, day_log, db, emp, no_llm  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit

MON, TUE, WED = date(2026, 12, 14), date(2026, 12, 15), date(2026, 12, 16)


def ask(db, who, kind="casual", start=MON, end=None, for_=None, **kw):
    return L.request_leave(LeaveRequestCreate(leave_type=kind, start_date=start, end_date=end or start,
                                              employee_id=for_.id if for_ else None, **kw),
                           request=None, db=db, current_user=who)


def holiday(db, day, name="Festival", location_id=None):
    h = Holiday(date=day, name=name, location_id=location_id)
    db.add(h)
    db.commit()
    return h


def head_office(db):
    return db.query(Location).filter_by(is_default=True).one()


# ─────────────────────────────────────────────────────────────── attendance %

def test_leave_booked_ahead_does_not_lower_the_attendance_percentage(db, alice, boss, clock):
    day_log(db, alice, date(2026, 11, 16), "09:00", "18:00")
    day_log(db, alice, date(2026, 11, 17), "09:00", "18:00")
    before = attendance_summary.month(db, alice, 2026, 11)
    req = ask(db, alice, start=date(2026, 11, 23), end=date(2026, 11, 25))
    L.approve_leave(req.id, request=None, db=db, current_user=boss)
    after = attendance_summary.month(db, alice, 2026, 11)
    assert (after["attendance_percentage"], after["elapsed_days"]) == (before["attendance_percentage"],
                                                                       before["elapsed_days"])
    assert after["casual_leave_days"] == 3


# ─────────────────────────────────────────────────────────────── no location: the default site

def test_no_location_keeps_the_default_sites_holidays(db, admin, alice, clock):
    ho = head_office(db)
    holiday(db, TUE, "Founders Day", ho.id)
    assert alice.location_id is None
    assert ask(db, alice, start=MON, end=WED).days_requested == 2
    plant = Location(name="Plant", timezone="Asia/Kolkata", is_default=False, is_active=True)
    db.add(plant)
    db.commit()
    bob = emp(db, "Bobby")
    bob.location_id = plant.id
    db.commit()
    assert ask(db, bob, start=MON, end=WED).days_requested == 3            # not their site's holiday


def test_no_location_waits_for_the_default_sites_next_year(db, alice, clock):
    holiday(db, date(2026, 12, 25), "Christmas", head_office(db).id)
    with pytest.raises(HTTPException) as e:
        ask(db, alice, start=date(2027, 2, 1))
    assert "2027 holidays" in str(e.value.detail)


def test_comp_off_counts_a_worked_default_site_holiday(db, alice, clock):
    holiday(db, date(2026, 11, 10), "Founders Day", head_office(db).id)
    day_log(db, alice, date(2026, 11, 10), "09:00", "18:00")
    days = leave_policy.comp_off_eligible(db, alice, date(2026, 11, 18))
    assert [(d["date"], d["reason"]) for d in days] == [("2026-11-10", "Holiday: Founders Day")]


# ─────────────────────────────────────────────────────────────── comp-off skips holidays

def test_comp_off_is_not_spent_on_a_holiday(db, alice, clock):
    holiday(db, TUE)
    db.add(CompOffCredit(employee_id=alice.id, worked_date=date(2026, 11, 15), days=2, reason="Sunday",
                         status="approved", expires_on=date(2027, 2, 15), used_days=0))
    db.commit()
    with pytest.raises(HTTPException) as e:
        ask(db, alice, kind="comp_off", start=TUE)
    assert "No working days" in str(e.value.detail) and "holidays" in str(e.value.detail)
    assert ask(db, alice, kind="comp_off", start=MON, end=WED).days_requested == 2


# ─────────────────────────────────────────────────────────────── overtime and leave

def ot(db, who, day=MON, for_=None):
    return OT.ask_overtime(OT.OvertimeIn(employee_id=for_.id if for_ else None, date=day, hours=2,
                                         reason="Rush order"), request=None, db=db, current_user=who)


def test_no_full_day_leave_on_an_overtime_day(db, alice, clock):
    ot(db, alice)
    with pytest.raises(HTTPException) as e:
        ask(db, alice, start=MON, end=TUE)
    assert e.value.status_code == 409 and "pending overtime on 14 Dec 2026" in e.value.detail
    assert ask(db, alice, kind="wfh", start=MON).days_requested == 1          # working from home: fine
    assert ask(db, alice, start=TUE).days_requested == 1


def test_overtime_is_not_approved_over_a_leave(db, alice, boss, clock):
    r = ot(db, alice)
    db.add(LeaveRequest(employee_id=alice.id, leave_type="casual", start_date=MON, end_date=MON, days_requested=1,
                        status="pending", reason="Trip"))
    db.commit()
    with pytest.raises(HTTPException) as e:
        OT.approve_overtime(r["id"], request=None, payload=OT.DecisionIn(), db=db, current_user=boss)
    assert e.value.status_code == 409 and "Reject this request or cancel the leave" in e.value.detail
    assert db.get(OvertimeApproval, r["id"]).status == "pending"
    OT.reject_overtime(r["id"], request=None, payload=OT.DecisionIn(), db=db, current_user=boss)


# ─────────────────────────────────────────────────────────────── a check-in means a day at work

def test_no_full_day_leave_over_a_check_in(db, alice, boss, clock):
    day_log(db, alice, date(2026, 11, 16), "09:00", "11:00")
    with pytest.raises(HTTPException) as e:
        ask(db, alice, kind="sick", start=date(2026, 11, 16), end=date(2026, 11, 17))
    assert e.value.status_code == 409 and "You checked in on 16 Nov 2026" in e.value.detail
    with pytest.raises(HTTPException) as e:
        ask(db, boss, kind="sick", start=date(2026, 11, 16), for_=alice)
    assert "Alice checked in" in e.value.detail
    assert ask(db, alice, kind="sick", start=date(2026, 11, 16), half_day="second").days_requested == 0.5


# ─────────────────────────────────────────────────────────────── corrections

def cask(db, e, day=date(2026, 11, 16), login=None, lunch=None, logout=None):
    return corr.request_correction(corr.CorrectionIn(date=day, login_time=login, lunch_time=lunch, logout_time=logout,
                                                     reason="Forgot to punch"), request=None, db=db, current_user=e)


def test_a_correction_needs_a_check_in(db, alice, clock):
    with pytest.raises(HTTPException) as e:
        cask(db, alice, logout="18:00")
    assert e.value.status_code == 422 and e.value.detail[0]["loc"] == ["body", "login_time"]
    assert cask(db, alice, login="09:00", logout="18:00")["login_time"] == "09:00"


def test_approval_keeps_a_time_not_asked_as_the_day_has_it_now(db, alice, boss, clock):
    log = day_log(db, alice, date(2026, 11, 16), "09:40", "18:00")
    c = cask(db, alice, login="09:00")
    log.logout_time = datetime(2026, 11, 16, 19, 30)                      # HR fixed the check-out meanwhile
    db.commit()
    out = corr.approve_correction(c["id"], corr.DecisionIn(), request=None, db=db, current_user=boss)
    assert out["status"] == "approved"
    assert day_edit.current_times(db, alice.id, date(2026, 11, 16)) == {"login_time": "09:00", "lunch_time": None,
                                                                        "logout_time": "19:30"}
    n = db.query(Notification).filter_by(employee_id=alice.id, title="Attendance correction approved").one()
    assert "09:00 / — / 19:30" in n.message


# ─────────────────────────────────────────────────────────────── holidays

def test_removing_a_holiday_gives_the_day_back(db, admin, alice, clock):
    h = holiday(db, TUE)
    bal = leave_policy.balance_for(db, alice.id, "casual", 2026)
    bal.total_days = 2
    db.commit()
    req = ask(db, alice, start=MON, end=WED)
    assert (req.days_requested, req.lop_days) == (2, 0)
    out = H.delete_holiday(h.id, request=None, db=db, current_user=admin)
    assert out["leave"]["recounted"] == 1
    db.refresh(req)
    assert (req.days_requested, req.lop_days, req.is_lop) == (3, 1, True)
    n = db.query(Notification).filter_by(employee_id=alice.id, title="Leave request recounted").one()
    assert "was removed" in n.message and "1 of them unpaid" in n.message


def test_removing_a_holiday_lists_approved_leave_over_it(db, admin, alice, boss, clock):
    h = holiday(db, TUE)
    req = ask(db, alice, start=MON, end=WED)
    L.approve_leave(req.id, request=None, db=db, current_user=boss)
    out = H.delete_holiday(h.id, request=None, db=db, current_user=admin)
    assert [(a["id"], a["days"], a["now"]) for a in out["leave"]["approved"]] == [(req.id, 2, 3)]


def test_hr_filing_in_a_year_without_holidays_is_told_to_add_them(db, admin, alice, clock):
    holiday(db, date(2026, 12, 25), "Christmas")
    with pytest.raises(HTTPException) as e:
        ask(db, admin, start=date(2027, 2, 1), for_=alice)
    assert e.value.detail.startswith("Add the 2027 holidays first")
    assert db.query(Notification).filter_by(title="Add the 2027 holidays").count() == 0


# ─────────────────────────────────────────────────────────────── two halves, labels

def test_the_daily_view_shows_both_halves(db, alice, boss, clock):
    for kind, half in (("casual", "first"), ("sick", "second")):
        L.approve_leave(ask(db, alice, kind=kind, half_day=half).id, request=None, db=db, current_user=boss)
    row = attendance_router._day_rows(db, [alice], MON)[0]
    assert row["leave_parts"] == ["casual_leave", "sick_leave"] and row["half_leave"] is None


def test_a_day_edit_on_leave_names_the_type(db, alice, boss, clock):
    L.approve_leave(ask(db, alice).id, request=None, db=db, current_user=boss)
    clock(datetime(2026, 12, 15, 12, 0))
    with pytest.raises(HTTPException) as e:
        day_edit.apply_day_times(db, alice, MON, "09:00", None, "18:00")
    assert e.value.status_code == 409 and "approved Casual Leave that day" in e.value.detail


def test_the_holiday_helper_uses_the_default_site(db, alice):
    ho = head_office(db)
    holiday(db, TUE, "Founders Day", ho.id)
    assert attendance_status.site_ids(db, [alice.id]) == {alice.id: ho.id}
    assert attendance_status.holiday_dates(db, alice, MON, WED) == {TUE}


def test_one_comp_off_credit_is_not_asked_for_twice(db, alice, clock):
    db.add(CompOffCredit(employee_id=alice.id, worked_date=date(2026, 11, 15), days=1, reason="Sunday",
                         status="approved", expires_on=date(2027, 2, 15), used_days=0))
    db.commit()
    ask(db, alice, kind="comp_off", start=MON)
    with pytest.raises(HTTPException) as e:
        ask(db, alice, kind="comp_off", start=TUE)
    assert "Not enough comp-off" in e.value.detail and "1 in requests waiting" in e.value.detail


def test_no_short_leave_on_a_holiday(db, alice, clock):
    holiday(db, TUE)
    with pytest.raises(HTTPException) as e:
        ask(db, alice, kind="short", start=TUE, start_time="10:00", end_time="12:00")
    assert "No working days" in str(e.value.detail)
    assert ask(db, alice, kind="short", start=MON, start_time="10:00", end_time="12:00").hours == 2


# ─────────────────────────────────────────────────────────────── short leave whose day is over

def test_a_waiting_short_leave_gives_its_hours_back_when_its_day_is_over(db, admin, alice, boss, clock):
    clock(datetime(2026, 11, 16, 9, 0))
    r = ask(db, alice, kind="short", start=date(2026, 11, 16), start_time="10:00", end_time="12:00")
    assert leave_policy.short_used(db, alice.id, 2026, 11) == 2
    assert [x.id for x in L.get_pending_leaves(page=None, size=50, db=db, current_user=admin)] == [r.id]
    clock(datetime(2026, 11, 17, 9, 0))
    assert leave_policy.short_used(db, alice.id, 2026, 11) == 0
    assert L.get_pending_leaves(page=None, size=50, db=db, current_user=admin) == []
    with pytest.raises(HTTPException) as e:
        L.approve_leave(r.id, request=None, db=db, current_user=boss)
    assert e.value.status_code == 409 and "can only be rejected" in e.value.detail
    assert L.reject_leave(r.id, request=None, db=db, current_user=boss).status == "rejected"
    with pytest.raises(HTTPException) as e:
        ask(db, alice, kind="short", start=date(2026, 11, 16), start_time="10:00", end_time="12:00")
    assert e.value.status_code == 422 and e.value.detail[0]["loc"] == ["body", "start_date"]


def test_an_approved_short_leave_still_counts_after_its_day(db, alice, boss, clock):
    clock(datetime(2026, 11, 16, 9, 0))
    r = ask(db, alice, kind="short", start=date(2026, 11, 16), start_time="10:00", end_time="12:00")
    L.approve_leave(r.id, request=None, db=db, current_user=boss)
    clock(datetime(2026, 11, 18, 9, 0))
    assert leave_policy.short_used(db, alice.id, 2026, 11) == 2              # taken
