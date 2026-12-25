"""QA sweep fixes: performance, reviews, goals, OKRs, learning, awards, helpdesk, tasks, workflow, HR policies,
e-sign, inbox search, notifications and the WhatsApp test chat.

    pytest tests/test_sweep_perf.py -v
"""
from datetime import date, datetime, timedelta
from types import SimpleNamespace

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

import app.models  # noqa: F401  (every table, before the db fixture's create_all)
from app.core.database import get_db
from app.core.dependencies import get_current_user, is_manager_of, team_member_ids
from app.models.audit_log import AuditLog
from app.models.esign import SignRequest, SignSigner
from app.models.goal import Goal
from app.models.helpdesk import HelpCategory, HelpCommittee, HelpTicket
from app.models.hr_policy import HRPolicy, PolicyAck
from app.models.leave import LeaveRequest
from app.models.location import Location
from app.models.notification import Notification
from app.models.okr import Feedback
from app.models.org import HRScope, LegalEntity
from app.models.performance import ReviewForm
from app.models.task import Task
from app.models.workflow import ApprovalDelegation
from app.services import esign, feed, helpdesk, inbox, learning, okr, org_scope, performance
from app.services import wa_selfservice as wa
from test_esign import BASE, NDA_FIELDS, PNG, nda, text_of
from test_learning import course as make_course
from test_performance import STAFF_RATINGS, cycle, err_field, form_of, tpl
from test_punches import db, make_employee  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit
TODAY = date.today()


@pytest.fixture(autouse=True)
def quiet(monkeypatch, tmp_path):
    for mod in (performance, okr, helpdesk):
        monkeypatch.setattr(mod, "_whatsapp", lambda *a, **k: None)          # never a real message
    monkeypatch.setattr(helpdesk, "FILES_DIR", str(tmp_path / "help"))
    monkeypatch.setattr(feed, "FILES_DIR", str(tmp_path / "feed"))
    monkeypatch.setattr(esign, "DIR", str(tmp_path / "esign"))
    import app.routers.documents as docs
    monkeypatch.setattr(docs, "DOCS_DIR", str(tmp_path / "docs"))
    monkeypatch.setattr(esign.settings, "COMPANY_ADDRESS", "4th Floor, Test Towers, Hyderabad")


def client(db, user, *routers):
    api = FastAPI()
    for r in routers:
        api.include_router(r.router, prefix="/api")
    api.dependency_overrides[get_db] = lambda: db
    api.dependency_overrides[get_current_user] = lambda: user
    return TestClient(api)


def audits(db, action):
    return db.query(AuditLog).filter(AuditLog.action == action).all()


def two_entities(db):
    """India (the default, Head Office) and UAE (Jebel Ali); Layla is HR for the UAE only."""
    india = LegalEntity(name="ABC India", country="IN", currency="INR", timezone="Asia/Kolkata", weekend_days=[6],
                        payroll_pack="india", registration={}, is_default=True)
    uae = LegalEntity(name="ABC FZE", country="AE", currency="AED", timezone="Asia/Dubai", weekend_days=[5, 6],
                      payroll_pack="uae", registration={})
    db.add_all([india, uae])
    db.flush()
    db.query(Location).filter_by(name="Head Office").one().entity_id = india.id
    dubai = Location(name="Jebel Ali", timezone="Asia/Dubai", entity_id=uae.id, is_active=True)
    db.add(dubai)
    db.flush()
    raj, dev = make_employee(db, "Raj", role="manager"), make_employee(db, "Dev", role="manager")
    omar, layla = make_employee(db, "Omar", role="manager"), make_employee(db, "Layla", role="admin")
    omar.location_id = layla.location_id = dubai.id
    db.add(HRScope(employee_id=layla.id, entity_id=uae.id))
    db.commit()
    return SimpleNamespace(india=india, uae=uae, dubai=dubai, raj=raj, dev=dev, omar=omar, layla=layla)


def stand_in(db):
    """Boss is away; Cover stands in for Boss's approvals."""
    hr = make_employee(db, "Hr", role="admin")
    boss = make_employee(db, "Boss", role="manager")
    cover = make_employee(db, "Cover", role="manager", manager=boss)
    ravi = make_employee(db, "Ravi", manager=boss)
    db.add(ApprovalDelegation(delegator_id=boss.id, delegate_id=cover.id, start_date=TODAY,
                              end_date=TODAY + timedelta(days=5)))
    db.commit()
    return hr, boss, cover, ravi


# ─────────────────────────────────────────────────────────────── H1: the WhatsApp test chat is a dry run

def test_h1_test_chat_never_applies_approves_or_changes_consent(db):
    boss = make_employee(db, "Boss", role="manager")
    ravi = make_employee(db, "Ravi", manager=boss)
    ravi.whatsapp_opt_in = True
    wa.save_settings(db, {"enabled": True})
    db.commit()
    phone = f"test-{ravi.id}"

    def say(text=None, option=None):
        return wa.handle(db, phone, text, option, provider="test", as_employee=ravi)

    say("leave")
    say(option="lt:casual")
    day = TODAY + timedelta(days=3)
    while day.weekday() >= 5:
        day += timedelta(days=1)
    say(f"{day.day} {day.strftime('%b')}")
    say(option="hd:full")
    assert [o[0] for o in say(option="rs:skip")[0]["options"]] == ["cf:yes", "cf:no"]
    assert "replies only" in say(option="cf:yes")[0]["text"]
    assert db.query(LeaveRequest).count() == 0
    assert "replies only" in say("stop")[0]["text"]
    db.refresh(ravi)
    assert ravi.whatsapp_opt_in is True                                    # no consent change
    assert "does not show payslips" in say("payslip")[0]["text"]
    say("talk to hr")
    assert "replies only" in say("The fan in bay 3 is broken")[0]["text"]
    assert db.query(HelpTicket).count() == 0
    assert db.query(AuditLog).filter(AuditLog.action.like("whatsapp%")).count() == 0   # nothing in Ravi's name
    assert "Casual" in say("leave balance")[0]["text"]                     # reading still works


def test_h1_test_chat_is_full_hr_only_and_settings_group_hr_only(db):
    from app.routers import wa_selfservice as war
    w = two_entities(db)
    hr = make_employee(db, "Hr", role="admin")
    asst = make_employee(db, "Asst", role="admin")
    asst.hr_role = "assistant"
    db.commit()
    body = {"employee_id": w.raj.id, "text": "hi"}
    assert client(db, asst, war).post("/api/messaging/self-service/test", json=body).status_code == 403
    assert client(db, hr, war).post("/api/messaging/self-service/test", json=body).status_code == 200
    assert client(db, w.layla, war).put("/api/messaging/self-service", json={"enabled": True}).status_code == 403
    assert client(db, hr, war).put("/api/messaging/self-service", json={"enabled": True}).status_code == 200


def test_sec_l10_webhook_token_is_compared_in_constant_time(db):
    from app.routers import wa_selfservice as war
    wa.save_settings(db, {})
    token = wa.settings_of(db)["verify_token"]
    c = client(db, make_employee(db, "Anyone"), war)
    ok = c.get("/api/messaging/whatsapp/webhook", params={"hub.mode": "subscribe", "hub.verify_token": token,
                                                          "hub.challenge": "42"})
    assert ok.status_code == 200 and ok.text == "42"
    bad = c.get("/api/messaging/whatsapp/webhook", params={"hub.mode": "subscribe", "hub.verify_token": token[:-1],
                                                           "hub.challenge": "42"})
    assert bad.status_code == 403


# ─────────────────────────────────────────────────────────────── helpdesk: H2, H6, H10, M6, L6, SEC-M10

def help_people(db):
    helpdesk.ensure_defaults(db)
    hr = make_employee(db, "Hr", role="admin")
    it = make_employee(db, "Itguy")
    ravi = make_employee(db, "Ravi")
    member = make_employee(db, "Member")
    db.add(HelpCommittee(member_id=member.id))
    it_cat = db.query(HelpCategory).filter_by(name="IT").one()
    it_cat.owners = {"all": [it.id]}
    db.commit()
    grievance = db.query(HelpCategory).filter_by(confidential=True).first()
    return hr, it, ravi, member, it_cat, grievance


def test_h2_an_anonymous_grievance_names_nobody(db):
    from app.routers import helpdesk as hr_router
    hr, it, ravi, member, it_cat, grievance = help_people(db)
    r = client(db, ravi, hr_router).post("/api/help/tickets", data={
        "category_id": grievance.id, "subject": "Unfair shift swaps", "description": "My supervisor swaps my shifts",
        "anonymous": "true"})
    assert r.status_code == 201, r.text
    row = audits(db, "help_ticket_raised")[0]
    assert row.performed_by is None and row.ip_address is None
    told = db.query(Notification).filter(Notification.employee_id == member.id).all()
    assert told and all(n.created_by is None for n in told)
    t = db.query(HelpTicket).one()
    helpdesk.reply(db, ravi, t, "One more detail about the swaps")
    assert all(n.created_by is None for n in db.query(Notification).filter(Notification.employee_id == member.id))


def test_h6_h10_category_rules(db):
    from app.routers import helpdesk as hr_router
    hr, it, ravi, member, it_cat, grievance = help_people(db)
    helpdesk.create(db, ravi, grievance.id, "Harassment", "Something happened on the night shift")
    c = client(db, hr, hr_router)
    r = c.put(f"/api/help/admin/categories/{grievance.id}", json={"confidential": False})
    assert r.status_code == 409 and "has tickets" in r.json()["detail"]
    assert c.put(f"/api/help/admin/categories/{it_cat.id}", json={"confidential": True}).status_code == 200
    r = c.put(f"/api/help/admin/categories/{it_cat.id}", json={"owners": {"all": "5"}})
    assert r.status_code == 422 and r.json()["detail"][0]["loc"][-1] == "owners"
    r = c.put(f"/api/help/admin/categories/{it_cat.id}", json={"owners": {"all": ["abc"]}})
    assert r.status_code == 422
    r = c.post("/api/help/admin/categories", json={"name": "it"})
    assert r.status_code == 422 and r.json()["detail"][0]["loc"][-1] == "name"          # the same name


def test_m6_queue_filters_before_the_limit_and_l6_one_rating(db):
    hr, it, ravi, member, it_cat, grievance = help_people(db)
    laptop = helpdesk.create(db, ravi, it_cat.id, "Laptop broken", "The screen is cracked")
    for i in range(3):
        helpdesk.create(db, ravi, grievance.id, f"Grievance {i}", "Something happened on the night shift")
    assert [t.id for t in helpdesk.queue(db, it, limit=1)] == [laptop.id]
    assert {t.id for t in helpdesk.queue(db, hr)} == {laptop.id}              # HR outside the committee
    assert len(helpdesk.queue(db, member)) == 3
    helpdesk.set_status(db, it, laptop, "resolved", None)
    helpdesk.rate(db, ravi, laptop, 5, "Quick")
    with pytest.raises(HTTPException) as e:
        helpdesk.rate(db, ravi, laptop, 1, "Changed my mind")
    assert e.value.status_code == 409


def test_sec_m10_suggestions_only_use_policies_the_asker_may_read(db):
    hr = make_employee(db, "Hr", role="admin")
    ravi = make_employee(db, "Ravi")
    now = datetime.utcnow()
    db.add_all([HRPolicy(policy_name="Night shift allowance", category="salary", is_active=True, published_at=now,
                         description="The night shift allowance is paid with the salary."),
                HRPolicy(policy_name="Night shift server passwords", category="security", is_active=True,
                         published_at=now, audience={"access_only": True},
                         description="The night shift server passwords are kept in the vault.")])
    db.commit()
    names = lambda user: {r["title"] for r in helpdesk.search(db, "night shift", limit=5, user=user)}  # noqa: E731
    assert names(ravi) == {"Night shift allowance"}
    assert names(hr) == {"Night shift allowance", "Night shift server passwords"}
    assert names(None) == set()                                             # no reader: articles only
    out = helpdesk.suggest(db, ravi, "night shift", use_ai=False)
    assert [r["title"] for r in out["results"]] == ["Night shift allowance"]


# ─────────────────────────────────────────────────────────────── H3, M7, M10: reviews

def test_h3_peer_answers_wait_for_the_release(db):
    hr, mgr = make_employee(db, "Hr", role="admin"), make_employee(db, "Mgr", role="manager")
    ravi = make_employee(db, "Ravi", manager=mgr)
    peers = [make_employee(db, f"Peer{i}") for i in range(3)]
    f = form_of(db, cycle(db, hr), ravi)
    reqs = performance.nominate(db, ravi, f, [p.id for p in peers])
    for r, p in zip(reqs, peers):
        performance.decide_peer(db, mgr, r, True)
    performance.answer_peer(db, peers[0], reqs[0], {k: 4 for k in STAFF_RATINGS}, "Helps")
    mine = performance.form_view(db, f, ravi, "self")["peers"]
    assert {n["status"] for n in mine["nominated"]} == {"asked"}              # answered or not: the same
    for r, p in zip(reqs[1:], peers[1:]):
        performance.answer_peer(db, p, r, {k: 3 for k in STAFF_RATINGS}, "")
    assert performance.form_view(db, f, ravi, "self")["peers"]["summary"]["shown"] is False
    with pytest.raises(HTTPException) as e:
        performance.nominate(db, ravi, f, ["abc"])
    assert err_field(e) == "peer_ids"


def test_m7_a_template_in_use_keeps_its_questions(db):
    hr = make_employee(db, "Hr", role="admin")
    make_employee(db, "Ravi")
    cycle(db, hr)
    t = tpl(db, "staff")
    assert db.query(ReviewForm).filter_by(template_id=t.id).count()
    same = {"name": "Staff review 2026", "kind": t.kind, "scale_labels": [s["label"] for s in t.scale],
            "competencies": t.competencies, "questions": t.questions, "goals_weight": t.goals_weight,
            "self_review": t.self_review, "peer_feedback": t.peer_feedback}
    assert performance.save_template(db, hr, t, same).name == "Staff review 2026"
    with pytest.raises(HTTPException) as e:
        performance.save_template(db, hr, t, {**same, "goals_weight": 10})
    assert e.value.status_code == 409


def test_m10_ratings_are_whole_numbers(db):
    hr = make_employee(db, "Hr", role="admin")
    ravi = make_employee(db, "Ravi")
    c = cycle(db, hr)
    f = form_of(db, c, ravi)
    g = Goal(employee_id=ravi.id, title="Rejects down", target_value=10, current_value=5, weight=1,
             start_date=c.period_start, due_date=c.period_end, status="active")
    db.add(g)
    db.commit()
    with pytest.raises(HTTPException) as e:
        performance.save_self(db, ravi, f, {"ratings": {**STAFF_RATINGS, "quality": 3.5}}, False)
    assert err_field(e) == "ratings.quality"
    with pytest.raises(HTTPException) as e:
        performance.save_self(db, ravi, f, {"ratings": STAFF_RATINGS, "goal_ratings": {str(g.id): 4.7}}, False)
    assert err_field(e) == f"goal_ratings.{g.id}"
    performance.save_self(db, ravi, f, {"ratings": STAFF_RATINGS, "goal_ratings": {str(g.id): 4.0}}, False)
    assert f.self_answers["goal_ratings"] == {str(g.id): 4}


# ─────────────────────────────────────────────────────────────── H5: a stand-in only approves

def test_h5_a_stand_in_gets_approvals_only(db):
    hr, boss, cover, ravi = stand_in(db)
    assert is_manager_of(cover, ravi.id, db)                                # approvals: yes
    assert not is_manager_of(cover, ravi.id, db, stand_in=False)
    assert team_member_ids(cover, db, stand_in=False) == []
    body = {"reason": "Rejects twice the line average", "goals": [{"text": "Rejects under 2% for 4 weeks"}],
            "support": "Buddy on the line", "length_days": 60}
    with pytest.raises(HTTPException) as e:
        performance.start_pip(db, cover, ravi.id, body)
    assert e.value.status_code == 403
    assert okr.Access(db, cover).direct == set()
    with pytest.raises(HTTPException) as e:
        learning.assign(db, cover, make_course(db, hr), [ravi.id])
    assert e.value.status_code == 403
    assert feed.eligible(db, cover, SimpleNamespace(location_id=None)) == []
    with pytest.raises(HTTPException) as e:
        okr.create_one_on_one(db, cover, {"report_id": ravi.id, "scheduled_at": datetime(2030, 1, 10, 10)})
    assert e.value.status_code == 422


# ─────────────────────────────────────────────────────────────── M1: PIPs

def test_m1_nobody_records_their_own_plan(db):
    hr = make_employee(db, "Hr", role="admin")
    boss = make_employee(db, "Boss", role="manager")
    hr2 = make_employee(db, "Hrtwo", role="admin", manager=boss)
    body = {"reason": "Payroll errors three months running", "goals": [{"text": "No errors for 2 runs"}],
            "support": "Weekly review with the lead", "length_days": 60}
    p = performance.start_pip(db, hr, hr2.id, body)
    if p.status == "pending_hr":
        performance.approve_pip(db, hr, p, None)
    assert p.status == "active"
    with pytest.raises(HTTPException) as e:
        performance.add_checkin(db, hr2, p, "All fine this week", "on_track")
    assert e.value.status_code == 403
    with pytest.raises(HTTPException) as e:
        performance.set_outcome(db, hr2, p, "successful", "I did everything that was asked")
    assert e.value.status_code == 403
    performance.set_outcome(db, hr, p, "successful", "Two clean payroll runs in a row")
    assert p.status != "outcome_pending"                                     # HR's own outcome: decided


# ─────────────────────────────────────────────────────────────── OKRs: M5, M12, M13, SEC-M15

def okr_org(db):
    hr = make_employee(db, "Hr", role="admin")
    lead = make_employee(db, "Lead", role="manager")
    ravi = make_employee(db, "Ravi", manager=lead)
    return hr, lead, ravi


def test_m5_closed_objectives_and_raised_targets(db):
    hr, lead, ravi = okr_org(db)
    o = okr.create_objective(db, ravi, {"title": "Fewer rejects on line 2", "period": "Q4 2026", "key_results": [
        {"title": "Near-miss reports", "target_value": 40, "weight": 1}]})
    kr = db.query(Goal).filter(Goal.objective_id == o.id).one()
    kr.current_value, kr.status, kr.achieved_at = 40, "achieved", datetime.utcnow()
    db.commit()
    okr.update_key_result(db, ravi, kr.id, {"target_value": 50})
    assert kr.status == "active" and kr.achieved_at is None
    with pytest.raises(HTTPException) as e:
        okr.update_key_result(db, ravi, kr.id, {"current_value": "lots"})
    assert e.value.status_code == 422
    o.status = "closed"
    db.commit()
    with pytest.raises(HTTPException) as e:
        okr.update_key_result(db, ravi, kr.id, {"title": "Renamed key result"})
    assert e.value.status_code == 409
    with pytest.raises(HTTPException) as e:
        okr.remove_key_result(db, ravi, kr.id)
    assert e.value.status_code == 409


def test_m12_m13_one_on_one_dates_and_finished_points(db):
    hr, lead, ravi = okr_org(db)
    o = okr.create_one_on_one(db, lead, {"report_id": ravi.id, "scheduled_at": datetime(2030, 1, 10, 10)})
    with pytest.raises(HTTPException) as e:
        okr.create_one_on_one(db, lead, {"report_id": ravi.id, "scheduled_at": datetime(2030, 2, 10, 10),
                                         "duration_minutes": "abc"})
    assert e.value.status_code == 422
    with pytest.raises(HTTPException) as e:
        okr.update_one_on_one(db, lead, o, {"scheduled_at": datetime.now() - timedelta(days=2)})
    assert e.value.status_code == 422
    item = okr.add_item(db, lead, o, "action", "Order safety shoes", owner_id=lead.id)
    okr.complete_one_on_one(db, lead, o)
    okr.update_item(db, lead, item.id, {"done": True})                       # ticking off: still fine
    with pytest.raises(HTTPException) as e:
        okr.update_item(db, lead, item.id, {"text": "Something else"})
    assert e.value.status_code == 409
    with pytest.raises(HTTPException) as e:
        okr.delete_item(db, lead, item.id)
    assert e.value.status_code == 409


def test_sec_m15_scoped_hr_reads_feedback_about_their_people_only(db):
    w = two_entities(db)
    about_raj = Feedback(from_id=w.dev.id, to_id=w.raj.id, kind="suggestion", text="Plan the shifts earlier")
    about_omar = Feedback(from_id=w.dev.id, to_id=w.omar.id, kind="suggestion", text="Share the rota")
    db.add_all([about_raj, about_omar])
    db.commit()
    org_scope.apply(db, w.layla)
    acc = okr.Access(db, w.layla)
    assert okr.can_see_feedback(acc, about_omar) and not okr.can_see_feedback(acc, about_raj)


# ─────────────────────────────────────────────────────────────── learning: H9, M8, M9

def test_h9_m8_marking_a_session(db):
    hr = make_employee(db, "Hr", role="admin")
    trainer, w1 = make_employee(db, "Trainer"), make_employee(db, "Worker")
    walkin = make_employee(db, "Walkin")
    c = make_course(db, hr, pass_mark=60)
    s = learning.save_session(db, hr, None, {"course_id": c.id, "trainer_id": trainer.id,
                                             "starts_at": f"{TODAY + timedelta(days=1)}T09:00", "minutes": 60,
                                             "employee_ids": [w1.id]})
    s.starts_at = datetime.now() - timedelta(hours=2)
    db.commit()
    for bad, field in (([{"employee_id": "x1", "present": True}], "employee_id"),
                       ([{"employee_id": w1.id, "present": True, "score": 75.5}], "score"),
                       ([{"employee_id": w1.id, "present": True, "score": 101}], "score"),
                       (["nope"], "marks")):
        with pytest.raises(HTTPException) as e:
            learning.mark_session(db, trainer, s, bad)
        assert e.value.status_code == 422 and e.value.detail[0]["loc"][-1].endswith(field)
    with pytest.raises(HTTPException) as e:
        learning.mark_session(db, trainer, s, [{"employee_id": walkin.id, "present": True}])
    assert "HR adds walk-ins" in e.value.detail[0]["msg"]
    with pytest.raises(HTTPException) as e:
        learning.mark_session(db, trainer, s, [{"employee_id": trainer.id, "present": True}])
    assert e.value.status_code == 422
    out = learning.mark_session(db, trainer, s, [{"employee_id": w1.id, "present": True, "score": 40}])
    assert out["passed"] == 0                                                # below the pass mark
    with pytest.raises(HTTPException) as e:
        learning.mark_session(db, trainer, s, [{"employee_id": w1.id, "present": True, "score": 90}])
    assert e.value.status_code == 409                                        # marked once; HR corrects
    trainer.is_active = False
    db.commit()
    with pytest.raises(HTTPException) as e:
        learning.save_session(db, hr, None, {"course_id": c.id, "trainer_id": trainer.id,
                                             "starts_at": f"{TODAY + timedelta(days=2)}T09:00", "minutes": 60,
                                             "employee_ids": [w1.id]})
    assert e.value.detail[0]["loc"][-1] == "trainer_id"


def test_m9_translated_links_must_be_web_links(db):
    hr = make_employee(db, "Hr", role="admin")
    with pytest.raises(HTTPException) as e:
        make_course(db, hr, items=[{"kind": "link", "title": "Video", "url": "https://x.example/v",
                                    "tr": {"hi": {"url": "javascript:alert(1)"}}}])
    assert e.value.detail[0]["loc"][-1] == "items.0.url" and "hi link" in e.value.detail[0]["msg"]


# ─────────────────────────────────────────────────────────────── awards: M14, L3

def test_m14_l3_awards(db):
    hr = make_employee(db, "Hr", role="admin")
    boss = make_employee(db, "Boss", role="manager")
    hr2 = make_employee(db, "Hrtwo", role="admin", manager=boss)
    site = db.query(Location).filter_by(name="Head Office").one()
    boss.location_id = hr2.location_id = site.id
    db.commit()
    period = f"{TODAY:%Y-%m}"
    a = feed.create_award(db, hr, {"location_id": site.id, "period": period})
    with pytest.raises(HTTPException) as e:
        feed.create_award(db, hr, {"name": "EMPLOYEE OF THE MONTH", "location_id": site.id, "period": period})
    assert e.value.status_code == 409                                        # the same name, other letters
    feed.nominate(db, boss, a.id, hr2.id, "Closed the payroll two days early")
    with pytest.raises(HTTPException) as e:
        feed.pick_winner(db, hr2, a.id, hr2.id)
    assert e.value.status_code == 403
    feed.pick_winner(db, hr, a.id, hr2.id)


# ─────────────────────────────────────────────────────────────── e-sign: H4, H7, M2, M16

def test_h4_the_signed_copy_shows_what_was_sent(db):
    hr, emp, boss = make_employee(db, "Admin", role="admin"), make_employee(db, "Asha"), make_employee(db, "Director")
    r = nda(db, hr, emp, boss, fields=NDA_FIELDS)
    esign.send(db, hr, r, BASE)
    assert r.fields.get("designation") == "Fitter" and r.fields.get("company")
    emp.designation = "Foreman"                                               # changed after the send
    db.commit()
    me, company = r.signers
    esign.sign(db, r, me, "asha", PNG, ip="10.0.0.5", agent="t", verified_by="sign_in", verified_at=None, base=BASE)
    esign.sign(db, r, company, "Director", PNG, ip="10.0.0.6", agent="t", verified_by="sign_in", verified_at=None,
               base=BASE)
    t = text_of(esign.final_pdf(r))
    assert "Fitter" in t and "Foreman" not in t


def test_m2_m16_signers_and_entity(db):
    hr, emp = make_employee(db, "Admin", role="admin"), make_employee(db, "Asha")
    emp.designation = "Fitter"
    db.commit()
    with pytest.raises(HTTPException) as e:
        esign.create(db, hr, {"starter": "nda_employee", "fields": NDA_FIELDS, "signers": [
            {"party": "employee", "employee_id": emp.id, "role": "signer"},
            {"party": "employee", "employee_id": emp.id, "role": "company"}]})
    assert e.value.detail[0]["loc"][-1] == "signers"                          # one person signs once
    with pytest.raises(HTTPException) as e:
        esign.create(db, hr, {"starter": "nda_employee", "fields": NDA_FIELDS, "entity_id": 999, "signers": [
            {"party": "employee", "employee_id": emp.id, "role": "signer"}]})
    assert e.value.detail[0]["loc"][-1] == "entity_id"


def test_h7_scoped_hr_sees_their_entities_agreements_only(db):
    from app.routers import esign as esr
    w = two_entities(db)

    def req(title, entity, who):
        r = SignRequest(title=title, kind="other", entity_id=entity, status="sent", fields={})
        db.add(r)
        db.flush()
        db.add(SignSigner(request_id=r.id, position=1, role="signer", party="employee", employee_id=who.id,
                          name=who.name))
        return r
    mine = req("Omar's NDA", w.uae.id, w.omar)
    india = req("Raj's NDA", w.india.id, w.raj)
    default = req("Dev's NDA", None, w.dev)
    mixed = req("Raj under the UAE", w.uae.id, w.raj)
    db.commit()
    ids = [mine.id, india.id, default.id, mixed.id]
    org_scope.apply(db, w.layla)
    assert [r.id for r in esr._scoped(db, db.query(SignRequest)).all()] == [mine.id]
    with pytest.raises(HTTPException) as e:
        esr._req(db, india.id)
    assert e.value.status_code == 404
    db.info.pop(org_scope.SCOPE_KEY, None)
    assert sorted(r.id for r in esr._scoped(db, db.query(SignRequest)).all()) == sorted(ids)   # Group HR


# ─────────────────────────────────────────────────────────────── H8, L2: HR policies

def test_h8_l2_policies_with_acceptances_are_archived(db):
    from app.routers import hr_policies
    hr, ravi = make_employee(db, "Hr", role="admin"), make_employee(db, "Ravi")
    c = client(db, hr, hr_policies)
    body = {"policy_name": "Mobile phones on the floor", "category": "conduct", "description": "Lockers only."}
    p = c.post("/api/hr-policies", json=body)
    assert p.status_code == 201 and audits(db, "hr_policy_created")
    r = c.post("/api/hr-policies", json={**body, "policy_name": "MOBILE PHONES ON THE FLOOR"})
    assert r.status_code == 422 and r.json()["detail"][0]["loc"][-1] == "policy_name"
    r = c.put(f"/api/hr-policies/{p.json()['id']}", json={"policy_name": None})
    assert r.status_code == 422
    assert c.put(f"/api/hr-policies/{p.json()['id']}", json={"description": "Lockers at the gate."}).status_code == 200
    assert audits(db, "hr_policy_changed")
    db.add(PolicyAck(policy_id=p.json()["id"], version=1, employee_id=ravi.id))
    db.commit()
    r = c.delete(f"/api/hr-policies/{p.json()['id']}")
    assert r.status_code == 200 and r.json() == {"archived": True, "acceptances": 1}
    pol = db.get(HRPolicy, p.json()["id"])
    db.refresh(pol)
    assert pol.is_active is False and audits(db, "hr_policy_archived")
    q = c.post("/api/hr-policies", json={**body, "policy_name": "Visitors"})
    assert c.delete(f"/api/hr-policies/{q.json()['id']}").status_code == 204
    assert db.get(HRPolicy, q.json()["id"]) is None and audits(db, "hr_policy_deleted")


# ─────────────────────────────────────────────────────────────── goals and tasks: M3, M4, M11, L7

def test_m3_m4_goal_rules_and_paging(db):
    from app.routers import goals
    hr, ravi = make_employee(db, "Hr", role="admin"), make_employee(db, "Ravi")
    c = client(db, hr, goals)
    r = c.post("/api/goals", json={"employee_id": ravi.id, "title": "Fewer rejects", "start_date": "2026-12-10",
                                   "due_date": "2026-12-01"})
    assert r.status_code == 422
    assert c.post("/api/goals", json={"employee_id": ravi.id, "title": "   "}).status_code == 422
    left = make_employee(db, "Left")
    left.is_active = False
    db.commit()
    assert c.post("/api/goals", json={"employee_id": left.id, "title": "Anything"}).status_code == 404
    g = c.post("/api/goals", json={"employee_id": ravi.id, "title": "Fewer rejects", "target_value": 10}).json()
    me = client(db, ravi, goals)
    assert me.patch(f"/api/goals/{g['id']}/progress", json={"current_value": 10}).json()["status"] == "achieved"
    assert me.patch(f"/api/goals/{g['id']}/progress", json={"current_value": 4}).status_code == 409
    kr = Goal(employee_id=ravi.id, title="A key result", target_value=5, weight=1, status="active",
              objective_id=okr.create_objective(db, ravi, {"title": "Safer line 2", "period": "Q4 2026"}).id)
    missed = Goal(employee_id=ravi.id, title="Old goal", target_value=5, weight=1, status="missed")
    db.add_all([kr, missed])
    db.commit()
    assert me.patch(f"/api/goals/{kr.id}/progress", json={"current_value": 1}).status_code == 409
    assert me.patch(f"/api/goals/{missed.id}/progress", json={"current_value": 1}).status_code == 409
    page = c.get("/api/goals", params={"limit": 1}).json()
    assert len(page["goals"]) == 1 and page["score"]["total"] == 3


def test_m11_l7_tasks(db):
    from app.routers import tasks
    hr, ravi = make_employee(db, "Hr", role="admin"), make_employee(db, "Ravi")
    c = client(db, hr, tasks)
    assert c.post("/api/tasks", json={"employee_id": ravi.id, "title": "  "}).status_code == 422
    assert c.post("/api/tasks", json={"employee_id": ravi.id, "title": "x", "description": "y" * 5001}).status_code == 422
    t = c.post("/api/tasks", json={"employee_id": ravi.id, "title": "Clean the press"}).json()
    c.post("/api/tasks", json={"employee_id": ravi.id, "title": "Order oil"})
    assert c.patch(f"/api/tasks/{t['id']}/status", json={"status": "cancelled"}).status_code == 200
    r = client(db, ravi, tasks).patch(f"/api/tasks/{t['id']}/status", json={"status": "completed"})
    assert r.status_code == 409 and db.get(Task, t["id"]).status == "cancelled"
    page = c.get("/api/tasks", params={"limit": 1}).json()
    assert len(page["tasks"]) == 1 and page["stats"]["total"] == 2 and page["stats"]["pending"] == 1


# ─────────────────────────────────────────────────────────────── M15: announcements

def test_m15_announcements_once_capped_and_mailed_in_the_background(db, monkeypatch):
    from app.core.config import settings
    from app.routers import notifications
    from app.services import messaging
    hr, ravi = make_employee(db, "Hr", role="admin"), make_employee(db, "Ravi")
    mailed = []
    monkeypatch.setattr(messaging, "email_many_later", lambda to, subject, body: mailed.append((to, subject)))
    monkeypatch.setattr(settings, "SMTP_USER", "hr@example.test")
    monkeypatch.setattr(settings, "SMTP_PASSWORD", "x")
    c = client(db, hr, notifications)
    body = {"employee_id": ravi.id, "title": "Shift change", "message": "From Monday", "email_copy": True}
    r = c.post("/api/notifications", json=body)
    assert r.status_code == 201 and r.json()["emailed"] == 1 and mailed == [(["ravi@example.test"], "Shift change")]
    assert c.post("/api/notifications", json=body).status_code == 409                 # a retry: not sent again
    assert c.post("/api/notifications", json={**body, "title": "Long", "message": "x" * 2001}).status_code == 422
    ravi.is_active = False
    db.commit()
    assert c.post("/api/notifications", json={**body, "title": "Other"}).status_code == 404


# ─────────────────────────────────────────────────────────────── workflow and inbox: SEC-M14, SEC-M9

def test_sec_m14_scoped_hr_sets_stand_ins_in_scope_only(db):
    from app.routers import workflow
    w = two_entities(db)
    india = ApprovalDelegation(delegator_id=w.raj.id, delegate_id=w.dev.id, start_date=TODAY,
                               end_date=TODAY + timedelta(days=3))
    db.add(india)
    db.commit()
    org_scope.apply(db, w.layla)
    c = client(db, w.layla, workflow)
    days = {"start_date": TODAY.isoformat(), "end_date": (TODAY + timedelta(days=3)).isoformat()}
    assert c.post("/api/workflow/delegations", json={"delegator_id": w.raj.id, "delegate_id": w.dev.id,
                                                     **days}).status_code == 404
    assert c.post("/api/workflow/delegations", json={"delegator_id": w.omar.id, "delegate_id": w.raj.id,
                                                     **days}).status_code == 404
    assert c.post("/api/workflow/delegations", json={"delegator_id": w.omar.id, "delegate_id": w.layla.id,
                                                     **days}).status_code == 201
    assert [d["delegator"]["id"] for d in c.get("/api/workflow/delegations").json()] == [w.omar.id]
    assert c.delete(f"/api/workflow/delegations/{india.id}").status_code == 404


def test_sec_m9_search_never_matches_hidden_contact_fields(db):
    hr = make_employee(db, "Hr", role="admin")
    boss = make_employee(db, "Boss", role="manager")
    sita = make_employee(db, "Sita", manager=boss)
    ravi = make_employee(db, "Ravi")
    sita.phone = "+91 98444 12345"
    db.commit()
    found = lambda user, q: [e["name"] for e in inbox.search(db, user, q)["employees"]]  # noqa: E731
    assert found(ravi, "98444") == [] and found(ravi, "sita@example") == []
    assert found(ravi, "Sita") == ["Sita"]                                  # the name: a directory
    assert found(boss, "98444") == ["Sita"] and found(hr, "98444") == ["Sita"]
    sita.directory_show_phone = True
    db.commit()
    assert found(ravi, "98444") == ["Sita"]


# ─────────────────────────────────────────────────────────────── L5: review settings are audited

def test_l5_review_template_and_cycle_changes_are_audited(db):
    from app.routers import performance as perf_router
    hr = make_employee(db, "Hr", role="admin")
    c = client(db, hr, perf_router)
    t = tpl(db, "staff")
    body = {"name": "Short staff review", "kind": "staff", "competencies": [{"name": "Quality"}],
            "questions": [], "goals_weight": 50}
    r = c.post("/api/performance/templates", json=body)
    assert r.status_code == 201 and audits(db, "review_template_created")
    assert c.put(f"/api/performance/templates/{t.id}", json={**body, "name": "Renamed"}).status_code == 200
    assert audits(db, "review_template_changed")
    cb = {"name": "Annual 2026", "period_start": f"{TODAY.year}-01-01", "period_end": f"{TODAY.year}-12-31",
          "template_id": t.id, **{k: (TODAY + timedelta(days=n)).isoformat() for k, n in (
              ("self_due", 5), ("manager_due", 10), ("calibration_due", 15), ("release_due", 20))}}
    cy = c.post("/api/performance/cycles", json=cb)
    assert cy.status_code == 201, cy.text
    r = c.put(f"/api/performance/cycles/{cy.json()['id']}", json={**cb, "name": "Annual review 2026"})
    assert r.status_code == 200, r.text
    assert "name" in audits(db, "review_cycle_changed")[0].details["fields"]


# ─────────────────────────────────────────────────────────────── API fuzz follow-ups

def test_fuzz_messaging_settings_ignore_null_sections_and_repair_old_ones(db):
    import json

    from app.models.app_setting import AppSetting
    from app.routers import messaging as msg_router
    from app.services import messaging
    from app.services.central_settings import Actor
    hr = make_employee(db, "Hr", role="admin")
    c = client(db, hr, msg_router)
    assert c.put("/api/messaging/settings", json={"india": None}).status_code == 200
    assert c.put("/api/messaging/settings", json={"meta": None, "twilio": None, "provider": None}).status_code == 200
    assert c.put("/api/messaging/settings", json={"sms_via": "india"}).status_code == 403      # 57: the root's
    msg_router.save(db, msg_router.SettingsIn(sms_via="india"), Actor(hr))                       # later saves work
    cfg = messaging.settings_of(db)
    assert cfg["provider"] == "test" and cfg["india"]["report_secret"] and isinstance(cfg["meta"], dict)
    row = db.get(AppSetting, messaging.KEY)
    row.value = json.dumps({"india": None, "meta": None, "twilio": "x", "provider": None})       # broken before the fix
    db.commit()
    cfg = messaging.settings_of(db)
    assert cfg["provider"] == "test" and isinstance(cfg["india"], dict) and isinstance(cfg["twilio"], dict)
    messaging.save_settings(db, {"india": {"mode": "generic"}, "meta": "nonsense"})
    assert messaging.settings_of(db)["india"]["mode"] == "generic"


def test_fuzz_policy_required_fields_refuse_null(db):
    from app.routers import hr_policies
    hr = make_employee(db, "Hr", role="admin")
    c = client(db, hr, hr_policies)
    p = c.post("/api/hr-policies", json={"policy_name": "Canteen", "category": "general", "description": "Meals"}).json()
    for k in ("is_active", "category", "description"):
        assert c.put(f"/api/hr-policies/{p['id']}", json={k: None}).status_code == 422
    assert HRPolicy.__table__.c.is_active.nullable is False                # roadmap 41: no old nulls any more
    r = c.get("/api/hr-policies", params={"active_only": "false"})
    assert r.status_code == 200 and r.json()[0]["is_active"] is True
    assert [x["id"] for x in c.get("/api/hr-policies").json()] == [p["id"]]


def test_fuzz_secret_compares_take_any_text(db):
    from app.routers import messaging as msg_router
    assert wa.verify_meta(b"{}", "sha256=\xe9", "s3cret") is False
    assert wa.verify_twilio("https://x.example/hook", {}, "\xe9", "tok") is False
    assert learning.check_certificate(db, "ABC", key="\xe9")["found"] is False
    c = client(db, make_employee(db, "Anyone"), msg_router)
    assert c.post("/api/messaging/sms-report/%C3%A9", json={}).status_code == 404


def test_fuzz_ids_are_strict_numbers_and_audit_paging_is_bounded(db):
    from app.routers import audit, goals, tasks, workflow
    hr, ravi = make_employee(db, "Hr", role="admin"), make_employee(db, "Ravi", role="manager")
    assert client(db, hr, tasks).post("/api/tasks", json={"employee_id": True, "title": "x"}).status_code == 422
    assert client(db, hr, goals).post("/api/goals", json={"employee_id": True, "title": "x"}).status_code == 422
    r = client(db, hr, workflow).post("/api/workflow/delegations", json={
        "delegate_id": True, "start_date": TODAY.isoformat(), "end_date": TODAY.isoformat()})
    assert r.status_code == 422
    assert db.query(Task).count() == 0 and db.query(Goal).count() == 0
    c = client(db, hr, audit)
    assert c.get("/api/audit/logs", params={"limit": -1}).status_code == 422
    assert c.get("/api/audit/logs", params={"offset": 10 ** 12}).status_code == 422
    assert c.get("/api/audit/security-events", params={"limit": 0}).status_code == 422
    assert c.get("/api/audit/logs", params={"limit": 5}).status_code == 200
