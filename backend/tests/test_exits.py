"""Phase 13: exits (resignation → approval → clearance → F&F → letters → access off → alumni).

    pytest tests/test_exits.py -v
"""
from datetime import date, timedelta

import pytest
from starlette.exceptions import HTTPException

from app.models.compliance import FinalSettlement
from app.models.exit import ExitCase
from app.models.refresh_token import RefreshToken
from app.services import exits, face_model, journeys
from test_punches import db, make_employee  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit
TODAY = date.today()


def team(db):
    hr = make_employee(db, "Hr", role="admin")
    boss = make_employee(db, "Boss", role="manager")
    ravi = make_employee(db, "Ravi", manager=boss)
    ravi.monthly_salary, ravi.employment_status = 30000, "confirmed"
    db.commit()
    return hr, boss, ravi


@pytest.fixture(autouse=True)
def no_face_model(monkeypatch):
    monkeypatch.setattr(face_model, "delete", lambda db, label: {"deleted": label})


def test_resigning_shows_the_notice_and_only_once(db):
    hr, boss, ravi = team(db)
    assert exits.notice_for(db, ravi) == 30
    with pytest.raises(HTTPException) as e:
        exits.resign(db, ravi, "better_pay", "Got an offer", TODAY - timedelta(days=1))
    assert e.value.status_code == 422
    c = exits.resign(db, ravi, "better_pay", "Got an offer", TODAY + timedelta(days=10))
    assert c.status == "requested" and c.earliest_last_day == TODAY + timedelta(days=30) and c.manager_id == boss.id
    with pytest.raises(HTTPException) as e:
        exits.resign(db, ravi, "relocation", None, None)
    assert e.value.status_code == 409
    exits.save_settings(db, {"notice_days": {"IN": 60}})
    assert exits.notice_for(db, ravi) == 60


def test_manager_then_hr_and_the_notice_shortfall(db):
    hr, boss, ravi = team(db)
    other = make_employee(db, "Other", role="manager")
    c = exits.resign(db, ravi, "relocation", None, TODAY + timedelta(days=10))
    with pytest.raises(HTTPException) as e:
        exits.acknowledge(db, c, other, None, None)                   # not their manager
    assert e.value.status_code == 403
    exits.acknowledge(db, c, boss, "Tried to retain", TODAY + timedelta(days=20))
    assert c.status == "acknowledged" and c.manager_last_day == TODAY + timedelta(days=20)
    with pytest.raises(HTTPException) as e:
        exits.approve(db, c, hr, TODAY + timedelta(days=20), "none", None)
    assert e.value.status_code == 422                                  # 10 days short: waive or recover
    exits.approve(db, c, hr, TODAY + timedelta(days=20), "recovered", "Agreed")
    assert (c.status, c.shortfall_days, c.shortfall) == ("approved", 10, "recovered")
    assert ravi.employment_status == "notice" and ravi.last_working_day == TODAY + timedelta(days=20)
    assert c.journey is not None and c.journey.kind == "exit" and c.journey.template_name == "Exit clearance"
    assert {t.owner for t in c.journey.tasks} >= {"it", "admin", "stores", "finance", "manager"}
    with pytest.raises(HTTPException) as e:
        exits.withdraw(db, c, ravi, "Changed my mind")                 # too late once HR approved
    assert e.value.status_code == 409


def test_withdrawing_before_approval(db):
    hr, boss, ravi = team(db)
    c = exits.resign(db, ravi, "relocation", None, None)
    exits.withdraw(db, c, ravi, "Staying")
    assert c.status == "withdrawn" and exits.open_case(db, ravi.id) is None
    assert exits.resign(db, ravi, "relocation", None, None).status == "requested"   # can resign again later


def test_clearance_charges_and_the_settlement(db):
    hr, boss, ravi = team(db)
    c = exits.start_by_hr(db, hr, ravi, "end_of_contract", "Contract over", TODAY + timedelta(days=5))
    assert c.status == "approved" and c.started_by == "hr"
    stores = next(t for t in c.journey.tasks if t.owner == "stores")
    journeys.complete(db, stores, hr, values={"charge": "1500", "charge_label": "Safety shoes not returned"})
    cl = exits.clearance(db, c)
    assert cl["charges"] == [{"task_id": stores.id, "label": "Safety shoes not returned", "amount": 1500.0}]
    assert cl["open"] > 0
    with pytest.raises(HTTPException) as e:
        exits.make_settlement(db, c, hr, None)                         # clearance still open
    assert e.value.status_code == 409 and "Clearance is not finished" in e.value.detail
    out = exits.make_settlement(db, c, hr, "Plant head approved: IT will finish later")
    s = db.get(FinalSettlement, out["settlement_id"])
    assert s.status == "draft" and s.reason == "end_of_contract" and c.settlement_override.startswith("Plant head")
    assert any(i["label"] == "Clearance: Safety shoes not returned" and i["amount"] == -1500.0 for i in s.items)
    with pytest.raises(HTTPException):
        exits.make_settlement(db, c, hr, "again")                      # made once


def test_access_ends_and_alumni_can_still_sign_in(db):
    hr, boss, ravi = team(db)
    c = exits.start_by_hr(db, hr, ravi, "retirement", None, TODAY - timedelta(days=1))
    db.add(RefreshToken(employee_id=ravi.id, token_hash="x" * 64, expires_at=TODAY + timedelta(days=5)))
    db.commit()
    assert exits.run_due(db) == 1
    assert not ravi.is_active and ravi.employment_status == "exited" and c.status == "completed"
    assert db.query(RefreshToken).filter_by(employee_id=ravi.id).count() == 0
    assert c.alumni_until == TODAY - timedelta(days=1) + timedelta(days=365) and exits.is_alumni(db, ravi)
    from app.services.attendance_punch import record_sighting
    assert record_sighting(db, ravi)["recorded"] is False                # punches refused after leaving
    gone = make_employee(db, "Gone")
    c2 = exits.start_by_hr(db, hr, gone, "absconding", None, TODAY - timedelta(days=1))
    exits.end_access(db, c2, hr)
    assert not exits.is_alumni(db, gone)                                # no alumni login after absconding


def test_access_ends_with_a_long_list_of_open_clearance_tasks(db):
    hr, boss, ravi = team(db)
    c = exits.start_by_hr(db, hr, ravi, "absconding", "No show", TODAY)
    for t in c.journey.tasks:
        t.title = f"{t.title} {'x' * 80}"[:120]
    db.commit()
    exits.end_access(db, c, hr)
    assert not ravi.is_active and c.status == "completed" and len(c.closed_note) == 300


def test_the_exit_interview_stays_private(db):
    hr, boss, ravi = team(db)
    c = exits.resign(db, ravi, "relocation", None, None)
    with pytest.raises(HTTPException):
        exits.save_interview(db, c, hr, {})                            # only the person leaving
    with pytest.raises(HTTPException) as e:
        exits.save_interview(db, c, ravi, {"ratings": {"pay": 9}})
    assert e.value.status_code == 422
    exits.save_interview(db, c, ravi, {"main_reason": "better_pay", "ratings": {"pay": 2, "manager": 5},
                                       "would_return": True, "comments": "Good team", "anonymous": True})
    assert exits.interview_view(c, ravi)["comments"] == "Good team"
    assert exits.interview_view(c, hr) == {"anonymous": True, "at": c.interview["at"]}   # HR: totals only
    assert exits.interview_view(c, boss) == {"done": True}                               # managers never
    s = exits.interview_summary(db, None, None)
    assert s["responses"] == 1 and s["reasons"] == {"better_pay": 1} and s["average"]["pay"] == 2
    assert s["would_return"] == {"yes": 1, "no": 0}


def test_not_confirmed_people_are_suggested(db):
    hr, boss, ravi = team(db)
    ravi.employment_status = "notice"
    db.commit()
    assert [x["employee_id"] for x in exits.suggestions(db)] == [ravi.id]
    exits.start_by_hr(db, hr, ravi, "not_confirmed", "Probation not confirmed", TODAY + timedelta(days=7))
    assert exits.suggestions(db) == []
    with pytest.raises(HTTPException) as e:
        exits.start_by_hr(db, hr, hr, "termination", None, TODAY)
    assert e.value.status_code == 403
    assert db.query(ExitCase).count() == 1


def test_the_last_day_cannot_be_before_the_resignation(db):
    hr, boss, ravi = team(db)
    c = exits.resign(db, ravi, "career_growth", None, TODAY + timedelta(days=3))
    sent = exits.resigned_on(db, c)
    with pytest.raises(HTTPException) as e:                            # payroll would stop before days they worked
        exits.approve(db, c, hr, sent - timedelta(days=4), "recovered", None)
    assert e.value.status_code == 422 and "before they resigned" in str(e.value.detail)
    exits.approve(db, c, hr, TODAY + timedelta(days=3), "recovered", None)
    with pytest.raises(HTTPException):
        exits.change_last_day(db, c, hr, sent - timedelta(days=1), None)
    other = make_employee(db, "Gone")                                  # HR-started (absconding): a past day is fine
    a = exits.start_by_hr(db, hr, other, "absconding", "Not seen", TODAY - timedelta(days=10))
    assert a.last_day == TODAY - timedelta(days=10)


def test_the_person_does_not_see_hints_meant_for_hr():
    items = [{"code": "gratuity", "amount": 0, "detail": "No date of joining recorded (Employees page)"},
             {"code": "notice", "amount": -10, "detail": "3 day(s) × 1,000.00"}, {"code": "x", "amount": 1}]
    out = exits._for_them(items)
    assert out[0]["detail"] == "No date of joining recorded" and out[1]["detail"] == "3 day(s) × 1,000.00"
    assert out[2] == {"code": "x", "amount": 1} and items[0]["detail"].endswith("(Employees page)")   # stored lines unchanged
