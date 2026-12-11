"""Phase 15 C: OKRs (progress, alignment, who sees and edits, check-ins, the weekly reminder), 1:1s (private notes,
cadence) and feedback (public / private, no self-feedback, requests, the review-cycle summary).

    pytest tests/test_okr.py -v
"""
from datetime import date, datetime, timedelta

import pytest
from fastapi import HTTPException

import app.models.okr  # noqa: F401  (registers the tables before create_all)
from app.models.goal import Goal
from app.models.notification import Notification
from app.models.okr import Feedback, FeedbackRequest, Objective, OkrCheckin, OneOnOne
from app.services import okr as svc
from test_punches import db, make_employee  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def no_whatsapp(monkeypatch):
    sent = []
    monkeypatch.setattr(svc, "_whatsapp", lambda db, emp, text: sent.append((emp.id if emp else None, text)))
    return sent


@pytest.fixture
def org(db):
    hr = make_employee(db, "Hr", role="admin")
    boss = make_employee(db, "Boss", role="manager")
    lead = make_employee(db, "Lead", role="manager", manager=boss)
    ravi = make_employee(db, "Ravi", manager=lead)
    sita = make_employee(db, "Sita", manager=lead)
    other = make_employee(db, "Other")
    return type("Org", (), dict(hr=hr, boss=boss, lead=lead, ravi=ravi, sita=sita, other=other))


def field(e):
    return e.value.detail[0]["loc"][-1]


def company(db, org, **kw):
    return svc.create_objective(db, org.hr, {"title": "Zero lost-time accidents", "level": "company", "period": "Q4 2026", **kw})


KRS = [{"title": "Near-miss reports", "target_value": 40, "weight": 1, "unit": "reports"},
       {"title": "Safety walks done", "target_value": 10, "weight": 3}]


def test_progress_is_the_weighted_average_of_key_results(db, org):
    o = svc.create_objective(db, org.ravi, {"title": "Fewer rejects on line 2", "key_results": KRS, "period": "Q4 2026"})
    assert (o.level, o.owner_id, o.period, o.start_date, o.end_date) == ("personal", org.ravi.id, "Q4 2026",
                                                                       date(2026, 10, 1), date(2026, 12, 31))
    krs = svc.key_results(db, o)
    assert [g.objective_id for g in krs] == [o.id, o.id] and all(g.employee_id == org.ravi.id for g in krs)
    assert krs[0].due_date == date(2026, 12, 31) and krs[0].category == "kpi"
    krs[0].current_value, krs[1].current_value = 20, 10          # 50% (w1) and 100% (w3)
    db.commit()
    assert svc.progress_of(krs) == 87.5
    krs[1].status = "cancelled"                                    # cancelled ones left out
    assert svc.progress_of(krs) == 50.0
    assert svc.progress_of([]) == 0.0
    with pytest.raises(HTTPException) as e:
        svc.create_objective(db, org.ravi, {"title": "Fine objective", "key_results": [{"title": "Something", "target_value": 0}]})
    assert e.value.detail[0]["loc"][-3:] == ["key_results", 0, "target_value"]


def test_alignment_rules(db, org):
    co = company(db, org)
    with pytest.raises(HTTPException) as e:
        svc.create_objective(db, org.lead, {"title": "Company plan", "level": "company"})
    assert e.value.status_code == 403                               # only HR sets company objectives
    team = svc.create_objective(db, org.lead, {"title": "Line 2 safety", "level": "team", "parent_id": co.id})
    mine = svc.create_objective(db, org.ravi, {"title": "My safety walks", "parent_id": team.id})
    straight = svc.create_objective(db, org.sita, {"title": "Report every near miss", "parent_id": co.id})
    assert straight.parent_id == co.id                              # personal straight to the company's
    with pytest.raises(HTTPException) as e:
        svc.create_objective(db, org.ravi, {"title": "Aligned to a peer", "parent_id": mine.id})
    assert field(e) == "parent_id"                                  # personal → personal: not higher
    with pytest.raises(HTTPException) as e:
        svc.update_objective(db, org.hr, co, {"parent_id": team.id})
    assert field(e) == "parent_id"                                  # the company's is the top
    with pytest.raises(HTTPException) as e:
        svc.update_objective(db, org.lead, team, {"parent_id": team.id})
    assert field(e) == "parent_id"                                  # never itself
    with pytest.raises(HTTPException) as e:
        svc.update_objective(db, org.lead, team, {"level": "personal"})
    assert field(e) == "level"                                      # Ravi's would then sit at its level
    with pytest.raises(HTTPException) as e:
        svc.create_objective(db, org.ravi, {"title": "Hidden parent", "parent_id": 999})
    assert field(e) == "parent_id"
    # a loop through edited levels is still refused
    dept_like = svc.create_objective(db, org.hr, {"title": "Ops excellence", "level": "company"})
    co.level = "department"; co.parent_id = None; db.commit()      # noqa: E702  (made by hand: no department row in tests)
    dept_like.level = "department"; dept_like.parent_id = co.id; db.commit()   # noqa: E702
    with pytest.raises(HTTPException) as e:
        svc._check_parent(db, svc.Access(db, org.hr), "team", dept_like.id, self_id=co.id)
    assert field(e) == "parent_id"
    tree = svc.tree(db, org.hr, "Q4 2026")
    assert tree["count"] >= 4


def test_who_sees_and_who_edits(db, org):
    co = company(db, org)
    p = svc.create_objective(db, org.ravi, {"title": "Learn the CNC lathe", "parent_id": co.id})
    see = lambda u: svc.Access(db, u).view(p)                       # noqa: E731
    edit = lambda u: svc.Access(db, u).edit(p)                      # noqa: E731
    assert see(org.ravi) and see(org.lead) and see(org.boss) and see(org.hr)
    assert not see(org.sita) and not see(org.other)                 # a colleague does not see a personal one
    assert svc.Access(db, org.other).view(co)                       # the company's: everyone
    with pytest.raises(HTTPException) as e:
        svc.get_objective(db, org.sita, p.id)
    assert e.value.status_code == 404
    assert edit(org.ravi) and edit(org.lead) and edit(org.hr)
    assert not edit(org.boss) and not edit(org.sita)                # the skip-level manager reads, does not edit
    with pytest.raises(HTTPException) as e:
        svc.update_objective(db, org.boss, p, {"title": "Changed by skip-level"})
    assert e.value.status_code == 403
    svc.update_objective(db, org.lead, p, {"title": "Learn the CNC lathe well"})
    with pytest.raises(HTTPException) as e:
        svc.create_objective(db, org.sita, {"title": "For Ravi", "owner_id": org.ravi.id})
    assert e.value.status_code == 403                               # not her report
    svc.create_objective(db, org.lead, {"title": "For Ravi from the lead", "owner_id": org.ravi.id})
    assert [o["id"] for o in svc.list_objectives(db, org.sita, "mine")] == []
    assert {o["owner"]["id"] for o in svc.list_objectives(db, org.lead, "team")} == {org.ravi.id}
    assert {o["owner"]["id"] for o in svc.list_objectives(db, org.boss, "team")} == {org.ravi.id}
    names = [n["title"] for n in svc.tree(db, org.sita)["roots"]]
    assert names == [co.title] and svc.tree(db, org.sita)["roots"][0]["children"] == []
    # a team objective: its team sees it, so they can align to it
    team = svc.create_objective(db, org.lead, {"title": "Line 2 OEE 85%", "level": "team"})
    assert svc.Access(db, org.sita).view(team) and not svc.Access(db, org.other).view(team)
    draft = svc.create_objective(db, org.hr, {"title": "Draft plan", "level": "company", "status": "draft"})
    assert not svc.Access(db, org.other).view(draft)


def test_checkin_updates_key_results_and_confidence(db, org):
    o = svc.create_objective(db, org.ravi, {"title": "Fewer rejects", "key_results": KRS})
    a, b = svc.key_results(db, o)
    with pytest.raises(HTTPException) as e:
        svc.checkin(db, org.sita, o, [], "on_track", None)
    assert e.value.status_code == 403
    with pytest.raises(HTTPException) as e:
        svc.checkin(db, org.ravi, o, [], "maybe", None)
    assert field(e) == "confidence"
    stranger = Goal(employee_id=org.ravi.id, title="Plain goal", target_value=5)
    db.add(stranger)
    db.commit()
    with pytest.raises(HTTPException) as e:
        svc.checkin(db, org.ravi, o, [{"goal_id": stranger.id, "current_value": 1}], "on_track", None)
    assert e.value.detail[0]["loc"][-2:] == ["updates", 0]
    c = svc.checkin(db, org.ravi, o, [{"goal_id": a.id, "current_value": 20}, {"goal_id": b.id, "current_value": 10}],
                    "at_risk", "Machine 4 down two days")
    db.refresh(a), db.refresh(b), db.refresh(o)
    assert (a.current_value, a.status, b.current_value, b.status) == (20, "active", 10, "achieved")
    assert b.achieved_at is not None                                # the goals rule: target reached = achieved
    assert (o.confidence, c.progress, len(c.updates)) == ("at_risk", 87.5, 2)
    assert c.updates[0] == {"goal_id": a.id, "title": a.title, "from": 0, "to": 20, "unit": "reports", "target": 40}
    assert db.query(Notification).filter(Notification.employee_id == org.lead.id,
                                         Notification.title.like("At risk%")).count() == 1   # the manager is told
    svc.checkin(db, org.lead, o, [{"goal_id": a.id, "current_value": 30}], "on_track", None)     # the manager may too
    assert db.query(OkrCheckin).filter(OkrCheckin.objective_id == o.id).count() == 2
    detail = svc.objective_detail(db, org.ravi, o)
    assert detail["checkins"][0]["confidence"] == "on_track" and detail["progress"] == pytest.approx(93.8, abs=0.1)
    svc.update_objective(db, org.ravi, o, {"status": "closed"})
    with pytest.raises(HTTPException):
        svc.checkin(db, org.ravi, o, [], "on_track", None)


def test_weekly_reminder_once(db, org, no_whatsapp):
    today = date.today()
    o = svc.create_objective(db, org.ravi, {"title": "Fewer rejects", "start_date": today - timedelta(days=30),
                                            "end_date": today + timedelta(days=60), "period": "Custom"})
    svc.create_objective(db, org.ravi, {"title": "Second one", "start_date": today - timedelta(days=30),
                                        "end_date": today + timedelta(days=60), "period": "Custom"})
    assert svc.run_daily(db, today)["okr_checkin_reminders"] == 0              # just made: nothing due
    assert svc.inbox_items(db, org.ravi, today) == []
    db.query(Objective).update({Objective.created_at: datetime.utcnow() - timedelta(days=8)})
    db.commit()
    assert svc.run_daily(db, today)["okr_checkin_reminders"] == 1              # one per owner, not per objective
    assert svc.run_daily(db, today)["okr_checkin_reminders"] == 0              # once a week
    n = db.query(Notification).filter(Notification.employee_id == org.ravi.id,
                                      Notification.title == "Time for your OKR check-in").all()
    assert len(n) == 1 and "2 objectives" in n[0].message
    assert len(no_whatsapp) == 1
    items = svc.inbox_items(db, org.ravi, today)
    assert {i["kind"] for i in items} == {"okr_checkin"} and len(items) == 2
    assert all(set(i) >= {"kind", "id", "title", "subtitle", "employee", "created_at", "overdue", "link", "actions"}
               for i in items)
    svc.checkin(db, org.ravi, o, [], "on_track", None)
    assert len(svc.inbox_items(db, org.ravi, today)) == 1
    assert svc.run_daily(db, today + timedelta(days=7))["okr_checkin_reminders"] == 1   # the next week, again


def test_one_on_one_private_notes_never_reach_the_report(db, org):
    at = datetime.now().replace(second=0, microsecond=0) + timedelta(days=2)
    with pytest.raises(HTTPException) as e:
        svc.create_one_on_one(db, org.lead, {"report_id": org.other.id, "scheduled_at": at})
    assert field(e) == "report_id"                                  # not a direct report
    o = svc.create_one_on_one(db, org.lead, {"report_id": org.ravi.id, "scheduled_at": at, "cadence": "weekly",
                                             "agenda": ["Overtime next month"]})
    svc.set_private_notes(db, org.lead, o, "Thinking of him for shift lead")
    with pytest.raises(HTTPException) as e:
        svc.set_private_notes(db, org.ravi, o, "x")
    assert e.value.status_code == 403
    mgr = svc.one_on_one_view(o, org.lead, detail=True)
    rep = svc.one_on_one_view(o, org.ravi, detail=True)
    assert mgr["private_notes"] == "Thinking of him for shift lead"
    assert "private_notes" not in rep and "shift lead" not in str(rep)
    assert "shift lead" not in str(svc.list_one_on_ones(db, org.ravi))
    assert "shift lead" not in str(svc.one_on_one_view(o, org.lead))      # nor in any list
    with pytest.raises(HTTPException) as e:
        svc.get_one_on_one(db, org.sita, o.id)
    assert e.value.status_code == 404
    svc.add_item(db, org.ravi, o, "agenda", "Training on the new press")
    svc.add_item(db, org.lead, o, "action", "Book the press training", owner_id=org.lead.id)
    with pytest.raises(HTTPException) as e:
        svc.add_item(db, org.lead, o, "action", "Someone else does it", owner_id=org.sita.id)
    assert field(e) == "owner_id"
    rep = svc.one_on_one_view(o, org.ravi, detail=True)
    assert [i["kind"] for i in rep["items"]] == ["agenda", "agenda", "action"] and "private_notes" not in rep
    items = svc.inbox_items(db, org.ravi, at.date() - timedelta(days=1))
    assert [i["kind"] for i in items] == ["one_on_one"] and "tomorrow" in items[0]["title"]


def test_completing_with_a_cadence_books_the_next(db, org, no_whatsapp):
    at = datetime(2030, 1, 31, 10, 0)
    o = svc.create_one_on_one(db, org.lead, {"report_id": org.ravi.id, "scheduled_at": at, "cadence": "monthly"})
    done = svc.add_item(db, org.lead, o, "action", "Order safety shoes", owner_id=org.lead.id)
    svc.add_item(db, org.ravi, o, "action", "Finish the lathe course", owner_id=org.ravi.id)
    svc.update_item(db, org.ravi, done.id, {"done": True})
    with pytest.raises(HTTPException) as e:
        svc.complete_one_on_one(db, org.ravi, o)
    assert e.value.status_code == 403
    _, nxt = svc.complete_one_on_one(db, org.lead, o)
    assert o.status == "completed" and nxt.scheduled_at == datetime(2030, 2, 28, 10, 0)   # month end kept in range
    assert nxt.previous_id == o.id and nxt.cadence == "monthly"
    assert [(i.text, i.carried, i.done) for i in nxt.items] == [("Finish the lathe course", True, False)]
    with pytest.raises(HTTPException):
        svc.complete_one_on_one(db, org.lead, o)
    for bad in (None, "  ", "no"):                                 # round 3 tester: a cancel says why
        with pytest.raises(HTTPException) as e:
            svc.cancel_one_on_one(db, org.ravi, nxt, reason=bad)
        assert e.value.status_code == 422 and e.value.detail[0]["loc"] == ["body", "reason"]
    assert nxt.status == "scheduled"
    _, after = svc.cancel_one_on_one(db, org.ravi, nxt, reason=" On leave   that week ")   # a cancelled one keeps the series going
    assert after.scheduled_at == datetime(2030, 3, 28, 10, 0)
    v = svc.one_on_one_view(nxt, org.lead)
    assert v["cancelled"]["reason"] == "On leave that week" and v["cancelled"]["by"]["id"] == org.ravi.id
    told = db.query(Notification).filter_by(employee_id=org.lead.id, title="1:1 cancelled").order_by(Notification.id.desc()).first()
    assert "Reason: On leave that week" in told.message
    _, none = svc.cancel_one_on_one(db, org.lead, after, end_series=True, reason="The project ended")
    assert none is None
    once = svc.create_one_on_one(db, org.lead, {"report_id": org.sita.id, "scheduled_at": at + timedelta(hours=1),
                                                "cadence": "none"})
    assert svc.complete_one_on_one(db, org.lead, once)[1] is None
    assert svc._next_at(at, "weekly") == at + timedelta(days=7) and svc._next_at(at, "fortnightly") == at + timedelta(days=14)
    # the day-before reminder, once, to both
    t = svc.create_one_on_one(db, org.lead, {"report_id": org.sita.id, "scheduled_at": datetime(2030, 5, 2, 9, 30)})
    assert svc.run_daily(db, date(2030, 5, 1))["one_on_one_reminders"] == 1
    assert svc.run_daily(db, date(2030, 5, 1))["one_on_one_reminders"] == 0
    told = {n.employee_id for n in db.query(Notification).filter(Notification.title.like("1:1 with % tomorrow"))}
    assert told == {org.lead.id, org.sita.id} and t.id


def test_feedback_praise_public_suggestion_private_never_to_self(db, org):
    with pytest.raises(HTTPException) as e:
        svc.give_feedback(db, org.ravi, {"to_id": org.ravi.id, "kind": "praise", "text": "Well done me"})
    assert field(e) == "to_id"
    with pytest.raises(HTTPException) as e:
        svc.give_feedback(db, org.ravi, {"to_id": org.sita.id, "kind": "praise", "text": "Great", "value_tag": "Speed"})
    assert field(e) == "value_tag"
    pub = svc.give_feedback(db, org.ravi, {"to_id": org.sita.id, "kind": "praise", "text": "Caught the gauge fault",
                                           "value_tag": "quality"})
    priv = svc.give_feedback(db, org.ravi, {"to_id": org.sita.id, "kind": "praise", "text": "Thanks for covering",
                                            "is_public": False})
    sug = svc.give_feedback(db, org.other, {"to_id": org.sita.id, "kind": "suggestion", "text": "Log the downtime",
                                            "is_public": True})
    assert (pub.is_public, pub.value_tag, priv.is_public, sug.is_public) == (True, "Quality", False, False)
    assert [f["id"] for f in svc.feed(db, org.boss)] == [pub.id]
    see = lambda u: {f["id"] for f in svc.about(db, u, org.sita.id)}   # noqa: E731
    assert see(org.boss) == {pub.id}                                # a stranger to her: public praise only
    assert see(org.lead) == see(org.hr) == {pub.id, priv.id, sug.id}   # her manager and HR: all
    assert {f["id"] for f in svc.received(db, org.sita)} == {pub.id, priv.id, sug.id}
    assert {f["id"] for f in svc.given(db, org.other)} == {sug.id}
    with pytest.raises(HTTPException):
        svc.set_feedback_visibility(db, org.sita, pub.id, False)    # only the sender
    svc.set_feedback_visibility(db, org.ravi, pub.id, False)
    assert svc.feed(db, org.boss) == []
    with pytest.raises(HTTPException):
        svc.set_feedback_visibility(db, org.other, sug.id, True)    # suggestions stay private
    assert db.query(Notification).filter(Notification.employee_id == org.sita.id).count() == 3
    svc.save_settings(db, ["Safety first", " safety FIRST ", "Kaizen", ""])
    assert svc.settings(db)["values"] == ["Safety first", "Kaizen"]


def test_feedback_request_and_answer(db, org):
    o = svc.create_objective(db, org.ravi, {"title": "Run line 2 alone"})
    with pytest.raises(HTTPException) as e:
        svc.request_feedback(db, org.ravi, {"asked_id": org.ravi.id})
    assert field(e) == "asked_id"
    other_obj = svc.create_objective(db, org.sita, {"title": "Hers"})
    with pytest.raises(HTTPException) as e:
        svc.request_feedback(db, org.ravi, {"asked_id": org.sita.id, "objective_id": other_obj.id})
    assert field(e) == "objective_id"                               # about yourself only
    r = svc.request_feedback(db, org.ravi, {"asked_id": org.sita.id, "objective_id": o.id, "message": "How was night shift?"})
    with pytest.raises(HTTPException) as e:
        svc.request_feedback(db, org.ravi, {"asked_id": org.sita.id, "objective_id": o.id})
    assert e.value.status_code == 409
    items = svc.inbox_items(db, org.sita)
    assert [i["kind"] for i in items] == ["feedback_request"] and "Run line 2 alone" in items[0]["subtitle"]
    with pytest.raises(HTTPException):
        svc.answer_request(db, org.ravi, r.id, {"kind": "praise", "text": "Myself"})
    f = svc.answer_request(db, org.sita, r.id, {"kind": "suggestion", "text": "Hand over the checklist earlier"})
    db.refresh(r)
    assert (r.status, r.feedback_id, f.from_id, f.to_id, f.objective_id, f.request_id, f.is_public) == \
        ("answered", f.id, org.sita.id, org.ravi.id, o.id, r.id, False)
    assert svc.inbox_items(db, org.sita) == []
    with pytest.raises(HTTPException) as e:
        svc.answer_request(db, org.sita, r.id, {"kind": "praise", "text": "Again"})
    assert e.value.status_code == 409
    r2 = svc.request_feedback(db, org.ravi, {"asked_id": org.lead.id})
    svc.decline_request(db, org.lead, r2.id)
    lists = svc.requests_of(db, org.ravi)
    assert {x["status"] for x in lists["asked"]} == {"answered", "declined"} and lists["to_answer"] == []


def test_feedback_summary_contract(db, org):
    for i in range(7):
        f = svc.give_feedback(db, org.sita if i % 2 else org.lead, {"to_id": org.ravi.id, "kind": "praise", "text": f"Good job {i}"})
        f.created_at = datetime(2026, 10, 1 + i, 12)
    s = svc.give_feedback(db, org.lead, {"to_id": org.ravi.id, "kind": "suggestion", "text": "Wear the visor"})
    s.created_at = datetime(2026, 10, 20, 9)
    old = svc.give_feedback(db, org.lead, {"to_id": org.ravi.id, "kind": "praise", "text": "Last year"})
    old.created_at = datetime(2025, 5, 1)
    svc.give_feedback(db, org.ravi, {"to_id": org.sita.id, "kind": "praise", "text": "Not about Ravi"})
    db.commit()
    out = svc.feedback_summary(db, org.ravi.id, date(2026, 10, 1), date(2026, 12, 31))
    assert set(out) == {"praise", "suggestions", "recent_praise", "items"}
    assert len(out["items"]) == 8 and {i["kind"] for i in out["items"]} == {"praise", "suggestion"}     # every message, both kinds
    assert out["items"][0]["from"]["name"] == "Lead" and out["items"][0]["text"]
    assert (out["praise"], out["suggestions"], len(out["recent_praise"])) == (7, 1, 5)
    assert out["recent_praise"][0] == {"from": "Lead", "text": "Good job 6", "at": "2026-10-07T12:00:00Z"}
    assert svc.feedback_summary(db, org.ravi.id, date(2026, 10, 7), date(2026, 10, 7))["praise"] == 1   # inclusive
    assert svc.feedback_summary(db, org.sita.id, None, None)["praise"] == 1


def test_goals_screens_show_key_results(db, org):
    from app.routers.goals import _serialise, score
    o = svc.create_objective(db, org.ravi, {"title": "Fewer rejects", "key_results": KRS})
    g = svc.key_results(db, o)[0]
    assert _serialise(g)["objective_id"] == o.id
    assert score(svc.key_results(db, o))["total"] == 2              # the review cycle counts them like goals
    assert svc.remove_key_result(db, org.ravi, g.id)["deleted"] is True
    g2 = svc.key_results(db, o)[0]
    g2.current_value = 2
    db.commit()
    assert svc.remove_key_result(db, org.ravi, g2.id)["cancelled"] is True
    with pytest.raises(HTTPException) as e:
        svc.remove_key_result(db, org.sita, g2.id)
    assert e.value.status_code == 404
    svc.delete_objective(db, org.ravi, o)
    assert db.get(Objective, o.id) is None and db.query(Goal).filter(Goal.objective_id == o.id).count() == 0
    assert db.query(Feedback).count() == 0 and db.query(FeedbackRequest).count() == 0 and db.query(OneOnOne).count() == 0


def _client(db, user):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.core.database import get_db
    from app.core.dependencies import get_current_user
    from app.routers import okr as okr_router
    app = FastAPI()
    app.include_router(okr_router.router, prefix="/api")
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_current_user] = lambda: user
    return TestClient(app)


def test_the_api_end_to_end(db, org):
    hr, ravi, lead = _client(db, org.hr), _client(db, org.ravi), _client(db, org.lead)
    m = ravi.get("/api/okrs/meta").json()
    assert m["can_company"] is False and m["current_period"].startswith("Q") and m["values"]
    co = hr.post("/api/okrs", json={"title": "Zero accidents", "level": "company"}).json()
    r = ravi.post("/api/okrs", json={"title": "My safety walks", "parent_id": co["id"],
                                      "key_results": [{"title": "Walks", "target_value": 4}, {"title": "Ideas", "target_value": 2}]})
    assert r.status_code == 201, r.text
    mine = r.json()
    assert mine["parent"]["id"] == co["id"] and len(mine["key_results"]) == 2
    bad = ravi.post("/api/okrs", json={"title": "x"})
    assert bad.status_code == 422 and bad.json()["detail"][0]["loc"] == ["body", "title"]
    kr = mine["key_results"][0]["id"]
    c = ravi.post(f"/api/okrs/{mine['id']}/checkins", json={"updates": [{"goal_id": kr, "current_value": 2}],
                                                          "confidence": "on_track", "note": "Two done"})
    assert c.status_code == 201 and c.json()["progress"] == 25.0 and c.json()["confidence"] == "on_track"
    assert _client(db, org.sita).get(f"/api/okrs/{mine['id']}").status_code == 404
    assert lead.get(f"/api/okrs/{mine['id']}").json()["can_edit"] is True
    tree = lead.get("/api/okrs/tree").json()
    assert tree["roots"][0]["id"] == co["id"] and tree["roots"][0]["children"][0]["id"] == mine["id"]
    one = lead.post("/api/one-on-ones", json={"report_id": org.ravi.id, "scheduled_at": "2030-01-10T10:00",
                                              "cadence": "weekly"}).json()
    lead.put(f"/api/one-on-ones/{one['id']}/private-notes", json={"private_notes": "Promote soon"})
    assert lead.get(f"/api/one-on-ones/{one['id']}").json()["private_notes"] == "Promote soon"
    seen = ravi.get(f"/api/one-on-ones/{one['id']}")
    assert seen.status_code == 200 and "Promote soon" not in seen.text and "private_notes" not in seen.json()
    assert "Promote soon" not in ravi.get("/api/one-on-ones").text
    assert ravi.put(f"/api/one-on-ones/{one['id']}/private-notes", json={"private_notes": "x"}).status_code == 403
    after = ravi.post(f"/api/one-on-ones/{one['id']}/items", json={"kind": "agenda", "text": "Leave in May"})
    assert after.status_code == 201 and "Promote soon" not in after.text
    done = lead.post(f"/api/one-on-ones/{one['id']}/complete").json()
    assert done["next_id"] and done["status"] == "completed"
    f = ravi.post("/api/feedback", json={"to_id": org.sita.id, "kind": "praise", "text": "Quick changeover"})
    assert f.status_code == 201 and f.json()["is_public"] is True
    assert ravi.post("/api/feedback", json={"to_id": org.ravi.id, "kind": "praise", "text": "Me"}).status_code == 422
    assert [x["id"] for x in _client(db, org.other).get("/api/feedback/feed").json()] == [f.json()["id"]]
    assert ravi.put("/api/feedback/settings", json={"values": ["A"]}).status_code == 403
    assert hr.put("/api/feedback/settings", json={"values": ["Safety first", "Kaizen"]}).json()["values"][1] == "Kaizen"
    rq = ravi.post("/api/feedback/requests", json={"asked_id": org.lead.id, "objective_id": mine["id"]}).json()
    ans = lead.post(f"/api/feedback/requests/{rq['id']}/answer", json={"kind": "praise", "text": "Good walks", "value_tag": "kaizen"})
    assert ans.status_code == 201 and ans.json()["to"]["id"] == org.ravi.id and ans.json()["value_tag"] == "Kaizen"
    assert ravi.get("/api/feedback/requests").json()["asked"][0]["status"] == "answered"
