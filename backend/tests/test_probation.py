"""Phase 12: probation and confirmation. The policy per company and country, the plan
(check-ins and the decision), check-ins with ratings, the manager's recommendation and
HR's approval (confirm / extend / not confirmed), letters, reminders and escalation,
the benefit rules, and what the employee may see."""
from datetime import date, datetime, time, timedelta

import pytest
from fastapi import HTTPException

from app.models.document import Document
from app.models.leave import LeaveBalance
from app.models.location import Location
from app.models.notification import Notification
from app.models.org import LegalEntity
from app.models.probation import ProbationDecision, ProbationPolicy, ProbationReview
from app.services import inbox, leave_policy
from app.services import probation as svc
from test_punches import db, make_employee  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit
TODAY = date.today()
GOOD = {"attendance": 4, "skill": 3, "safety": 5, "behaviour": 4}


@pytest.fixture(autouse=True)
def _docs(tmp_path, monkeypatch):
    from app.routers import documents
    monkeypatch.setattr(documents, "DOCS_DIR", str(tmp_path))


def people(db, country="IN", joined_days_ago=0):
    hr = make_employee(db, "Hr", role="admin")
    boss = make_employee(db, "Boss", role="manager")
    big = make_employee(db, "Big", role="manager")
    boss.reporting_manager_id = big.id
    ent = LegalEntity(name=f"Co {country}", country=country, currency="INR", timezone="Asia/Kolkata",
                      weekend_days=[6], payroll_pack="india", registration={}, rules={})
    db.add(ent)
    db.flush()
    loc = Location(name=f"Plant {country}", timezone="Asia/Kolkata", entity_id=ent.id, is_active=True)
    db.add(loc)
    db.flush()
    ravi = make_employee(db, "Ravi", manager=boss)
    ravi.location_id = loc.id
    ravi.join_date = datetime.combine(TODAY - timedelta(days=joined_days_ago), time.min)
    db.commit()
    return hr, boss, big, ent, ravi


def test_the_policy_follows_the_country_and_the_company(db):
    hr, boss, big, ent, ravi = people(db, "SA")
    p = svc.policy_for(db, ravi)
    assert (p.length_days, p.max_extension_days) == (90, 90)                       # KSA default, not saved
    db.add(ProbationPolicy(entity_id=ent.id, length_days=120, checkin_days=[45], max_extension_days=30, notice_days=7))
    db.add(ProbationPolicy(entity_id=ent.id, employment_type="contract", length_days=60, checkin_days=[30],
                           max_extension_days=0, notice_days=0))
    db.commit()
    assert svc.policy_for(db, ravi).length_days == 120
    ravi.employment_type = "contract"
    assert svc.policy_for(db, ravi).length_days == 60                               # the type's own one wins


def test_the_plan_is_check_ins_then_the_decision(db):
    hr, boss, big, ent, ravi = people(db, "IN")
    rows = svc.start(db, ravi)
    assert ravi.employment_status == "probation" and ravi.probation_end == TODAY + timedelta(days=180)
    assert [(r.kind, r.day_no, r.due_date) for r in rows] == [
        ("checkin", 30, TODAY + timedelta(days=30)), ("checkin", 60, TODAY + timedelta(days=60)),
        ("checkin", 90, TODAY + timedelta(days=90)), ("decision", None, TODAY + timedelta(days=173))]
    with pytest.raises(HTTPException) as e:
        svc.start(db, ravi)
    assert e.value.status_code == 409
    kw = LegalEntity(name="Co OM", country="OM", currency="OMR", timezone="Asia/Muscat", weekend_days=[4, 5],
                     payroll_pack="oman", registration={}, rules={})
    db.add(kw)
    db.flush()
    site = Location(name="Muscat site", timezone="Asia/Muscat", entity_id=kw.id, is_active=True)
    db.add(site)
    db.flush()
    sami = make_employee(db, "Sami", manager=boss)
    sami.location_id, sami.join_date = site.id, datetime.combine(TODAY, time.min)
    db.commit()
    kinds = [(r.kind, r.day_no) for r in svc.start(db, sami)]                        # Oman: 90 days, the decision on day 83
    assert kinds == [("checkin", 30), ("checkin", 60), ("decision", None)]          # day 90 is after the decision


def test_a_check_in_is_rated_by_the_manager(db):
    hr, boss, big, ent, ravi = people(db)
    r = svc.start(db, ravi)[0]
    with pytest.raises(HTTPException) as e:
        svc.submit_checkin(db, r.id, ravi, GOOD, "self", None)                       # not their own
    assert e.value.status_code == 404
    with pytest.raises(HTTPException) as e:
        svc.submit_checkin(db, r.id, boss, {"attendance": 4, "skill": 9}, None, None)
    assert {x["loc"][-1] for x in e.value.detail} == {"skill", "safety", "behaviour"}
    out = svc.submit_checkin(db, r.id, boss, GOOD, "  Learning fast  ", None)
    assert out.status == "submitted" and out.ratings == GOOD and out.comment == "Learning fast"
    assert out.attendance["from"] == TODAY.isoformat() and "present" in out.attendance
    with pytest.raises(HTTPException) as e:
        svc.submit_checkin(db, r.id, boss, GOOD, None, None)
    assert e.value.status_code == 409


def test_extend_then_confirm_with_letters(db):
    hr, boss, big, ent, ravi = people(db)
    rows = svc.start(db, ravi)
    decision = rows[-1]
    end = ravi.probation_end
    with pytest.raises(HTTPException) as e:
        svc.recommend(db, decision.id, boss, "extend", "Needs more time on the press", 120)    # IN: at most 90
    assert e.value.detail[0]["loc"][-1] == "extend_days"
    with pytest.raises(HTTPException):
        svc.recommend(db, decision.id, boss, "extend", "", 30)                               # a reason is needed
    d = svc.recommend(db, decision.id, boss, "extend", "Needs more time on the press", 30)
    assert d.status == "pending_hr" and d.new_end == end + timedelta(days=30)
    assert ravi.probation_end == end                                                          # not until HR approves
    assert any(i["kind"] == "probation_decision" for i in inbox.items_for(db, hr))
    svc.approve(db, d.id, hr, "OK")
    assert ravi.probation_end == end + timedelta(days=30) and ravi.probation_extended_days == 30
    letter = db.get(Document, d.document_id)
    assert letter.document_type == "probation_extension_letter" and letter.status == "published" and letter.signed_by == hr.id
    new = [r for r in svc._open(db, ravi)]
    assert [r.kind for r in new][-1] == "decision" and any(r.kind == "checkin" for r in new)
    # the second decision: confirm (HR recommends: approved at once)
    nd = next(r for r in new if r.kind == "decision")
    d2 = svc.recommend(db, nd.id, hr, "confirm", None, None)
    assert d2.status == "approved" and ravi.employment_status == "confirmed" and ravi.confirmed_on == TODAY
    assert svc._open(db, ravi) == []                                                          # the rest is cancelled
    assert db.get(Document, d2.document_id).document_type == "confirmation_letter"
    note = db.query(Notification).filter_by(employee_id=ravi.id, title="Probation").all()[-1]
    assert "confirmed" in note.message


def test_the_extension_has_a_limit(db):
    hr, boss, big, ent, ravi = people(db)
    db.add(ProbationPolicy(entity_id=ent.id, length_days=90, checkin_days=[30], max_extension_days=0, notice_days=7))
    db.commit()
    decision = svc.start(db, ravi)[-1]
    with pytest.raises(HTTPException) as e:
        svc.recommend(db, decision.id, boss, "extend", "Needs more time", 10)
    assert "can't be extended" in e.value.detail[0]["msg"]


def test_not_confirmed_and_sent_back(db):
    hr, boss, big, ent, ravi = people(db)
    decision = svc.start(db, ravi)[-1]
    d = svc.recommend(db, decision.id, boss, "not_confirmed", "Safety rules broken twice", None)
    with pytest.raises(HTTPException):
        svc.send_back(db, d.id, hr, "")
    svc.send_back(db, d.id, hr, "Add the incident dates")
    db.refresh(decision)
    assert d.status == "sent_back" and decision.status == "open" and decision.note == "Add the incident dates"
    assert any(i["kind"] == "probation_review" and "sent back" in i["subtitle"] for i in inbox.items_for(db, boss))
    d2 = svc.recommend(db, decision.id, boss, "not_confirmed", "Safety rules broken on 3 and 9 Nov", None)
    svc.approve(db, d2.id, hr, None)
    assert ravi.employment_status == "notice" and d2.document_id is None
    assert db.query(Notification).filter_by(employee_id=hr.id, title="Start the exit").count() == 1


def test_the_employee_sees_the_outcome_not_the_ratings(db):
    hr, boss, big, ent, ravi = people(db)
    rows = svc.start(db, ravi)
    svc.submit_checkin(db, rows[0].id, boss, GOOD, "Private comment", None)
    d = svc.recommend(db, rows[-1].id, boss, "extend", "Needs more time on the press", 30)
    mine = svc.employee_view(db, ravi, full=False)
    assert mine["status"] == "probation" and mine["decisions"] == []                    # nothing until approved
    assert "reviews" not in mine and "Private comment" not in str(mine)
    svc.approve(db, d.id, hr, "internal")
    mine = svc.employee_view(db, ravi, full=False)
    assert mine["decisions"][0]["outcome"] == "extend" and "reason" not in mine["decisions"][0]
    assert "press" not in str(mine) and "internal" not in str(mine)
    full = svc.employee_view(db, ravi, full=True)
    assert full["decisions"][0]["reason"] == "Needs more time on the press"


def test_a_late_start_makes_nothing_overdue(db):
    hr, boss, big, ent, ravi = people(db, joined_days_ago=40)
    rows = svc.start(db, ravi)                                                       # HR starts it 40 days in
    assert [(r.kind, r.day_no, r.due_date) for r in rows][0] == ("checkin", 30, TODAY)  # the missed one: due today
    assert all(r.due_date >= TODAY for r in rows)
    hr2 = make_employee(db, "Late")
    hr2.location_id, hr2.join_date = ravi.location_id, datetime.combine(TODAY - timedelta(days=176), time.min)
    db.commit()
    rows = svc.start(db, hr2)                                                        # the decision's day has passed
    assert [(r.kind, r.due_date) for r in rows] == [("decision", TODAY)]


def test_reminders_and_escalation_once(db):
    hr, boss, big, ent, ravi = people(db)
    first = svc.start(db, ravi)[0]
    first.due_date = TODAY - timedelta(days=10)                                      # ten days pass with it open
    db.commit()
    out = svc.run_daily(db)
    assert out["escalations"] == 1 and out["reminders"] == 0
    told = {n.employee_id for n in db.query(Notification).filter(Notification.title.like("%overdue"))}
    assert told == {hr.id, boss.id, big.id}                                          # the skip-level manager too
    assert svc.run_daily(db)["escalations"] == 0
    assert any(i["kind"] == "probation_review" and i["overdue"] for i in inbox.items_for(db, boss))
    assert not any(i["kind"] == "probation_review" for i in inbox.items_for(db, hr))   # HR: only people with no manager


def test_people_from_the_migration_get_a_plan(db):
    hr, boss, big, ent, ravi = people(db, joined_days_ago=100)
    ravi.employment_status, ravi.probation_end = "probation", TODAY + timedelta(days=80)
    db.commit()
    assert svc.ensure_plans(db) == 1
    rows = svc._open(db, ravi)
    assert [(r.kind, r.day_no, r.due_date) for r in rows][0] == ("checkin", 90, TODAY)   # the latest missed one, due today
    assert [r.kind for r in rows] == ["checkin", "decision"] and all(r.due_date >= TODAY for r in rows)
    assert svc.ensure_plans(db) == 0


def test_benefits_wait_for_confirmation_when_the_policy_says_so(db):
    hr, boss, big, ent, ravi = people(db)
    db.add(ProbationPolicy(entity_id=ent.id, length_days=180, checkin_days=[30], max_extension_days=90, notice_days=15,
                           leave_after_confirmation=True, loans_after_confirmation=True))
    db.commit()
    decision = svc.start(db, ravi)[-1]
    assert leave_policy.entitled_days(db, ravi.id, "earned", TODAY.year) == 0.0
    assert leave_policy.entitled_days(db, ravi.id, "casual", TODAY.year) > 0
    assert svc.blocks_loans(db, ravi)
    svc.recommend(db, decision.id, hr, "confirm", None, None)
    assert not svc.blocks_loans(db, ravi) and leave_policy.entitled_days(db, ravi.id, "earned", TODAY.year) > 0
    b = db.query(LeaveBalance).filter_by(employee_id=ravi.id, leave_type="earned", year=TODAY.year).one()
    assert b.total_days > 0                                                          # granted from the month confirmed
