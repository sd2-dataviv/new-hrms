"""QA round 3 (hrms-qa in the browser): someone deactivated leaves nothing waiting past their last day."""
from datetime import date

import pytest

from app.models.leave import LeaveRequest
from app.models.profile_change import ProfileChangeRequest
from app.routers import leaves as L
from test_qa_fixes_37 import actions, put
from test_sweep42_time import ask
from test_timesheets import admin, alice, boss, clock, db, no_llm  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit


def test_deactivating_cancels_leave_after_today_and_waiting_profile_changes(db, admin, alice, boss, clock):
    past = ask(db, alice, start=date(2026, 11, 17))                    # today is 18 Nov
    ahead = ask(db, alice, start=date(2026, 11, 23))
    booked = ask(db, alice, start=date(2026, 11, 25))
    L.approve_leave(booked.id, request=None, db=db, current_user=boss)
    db.add(ProfileChangeRequest(employee_id=alice.id, group="phone", new_values={"phone": "+919800000000"}))
    db.commit()

    put(db, admin, alice, is_active=False)

    status = {r.id: r.status for r in db.query(LeaveRequest).filter_by(employee_id=alice.id)}
    assert status == {past.id: "pending", ahead.id: "cancelled", booked.id: "cancelled"}
    assert db.get(LeaveRequest, ahead.id).cancel_note == "Cancelled: they were deactivated"
    pc = db.query(ProfileChangeRequest).filter_by(employee_id=alice.id).one()
    assert pc.status == "cancelled" and pc.decided_by == admin.id
    assert sorted(actions(db, "employee_deactivated")[-1].details["leave_cancelled"]) == sorted([ahead.id, booked.id])


def test_a_set_last_working_day_is_the_cut_off(db, admin, alice, clock):
    before = ask(db, alice, start=date(2026, 11, 23))
    after = ask(db, alice, start=date(2026, 11, 26))
    alice.last_working_day = date(2026, 11, 24)                       # set by a resignation
    db.commit()
    put(db, admin, alice, is_active=False)
    assert db.get(LeaveRequest, before.id).status == "pending"
    assert db.get(LeaveRequest, after.id).status == "cancelled"


def test_dashboard_top_performers_are_people_still_here(db, admin, alice, boss):
    from app.routers import analytics
    from test_timesheets import day_log
    day = date.today().replace(day=1)
    day_log(db, alice, day, "09:00", "18:00", active=500)
    day_log(db, boss, day, "09:00", "18:00", active=300)
    alice.is_active = False
    db.commit()
    names = [p["employee"] for p in analytics.dashboard(db=db, current_user=admin)["top_performers"]]
    assert names == [boss.name]
