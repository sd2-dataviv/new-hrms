"""Phase 15 B: performance review cycles: who gets a form, the weighted score, peer anonymity, the manager seeing
only their team, calibration (a reason, audited), the rating hidden until release, acknowledging and "I disagree",
reminders and escalation (once each), the PIP flow and its exit offer, and the final_ratings contract (15 D).

    pytest tests/test_performance.py -v
"""
import json
from datetime import date, datetime, timedelta

import pytest
from fastapi import HTTPException

import app.models.performance  # noqa: F401  (the tables, before the db fixture's create_all)
from app.models.audit_log import AuditLog
from app.models.department import Department
from app.models.exit import ExitCase
from app.models.goal import Goal
from app.models.helpdesk import HelpTicket
from app.models.notification import Notification
from app.models.performance import CalibrationChange, PeerRequest, Pip, ReviewForm, ReviewTemplate
from app.services import performance as svc
from test_punches import db, make_employee  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit
TODAY = date.today()
STAFF_RATINGS = {"job_knowledge": 3, "quality": 3, "ownership": 3, "communication": 3, "teamwork": 3}


@pytest.fixture
def sent(monkeypatch):
    out = []
    monkeypatch.setattr(svc, "_whatsapp", lambda db, emp, text: out.append((emp.id if emp else None, text)))  # never real
    return out


def err_field(e):
    return e.value.detail[0]["loc"][-1]


def tpl(db, kind):
    svc.ensure_defaults(db)
    return db.query(ReviewTemplate).filter_by(kind=kind).first()


def cycle(db, hr, launch=True, **kw):
    d = dict(name="Annual 2026", period_start=date(TODAY.year, 1, 1), period_end=date(TODAY.year, 12, 31),
             template_id=tpl(db, "staff").id, worker_template_id=tpl(db, "worker").id,
             self_due=TODAY + timedelta(days=5), manager_due=TODAY + timedelta(days=10),
             calibration_due=TODAY + timedelta(days=15), release_due=TODAY + timedelta(days=20))
    d.update(kw)
    c = svc.save_cycle(db, hr, None, d)
    if launch:
        svc.launch(db, hr, c)
    return c


def form_of(db, c, emp):
    return db.query(ReviewForm).filter_by(cycle_id=c.id, employee_id=emp.id).one()


def team(db):
    hr = make_employee(db, "Hr", role="admin")
    boss = make_employee(db, "Boss", role="manager")
    mgr = make_employee(db, "Mgr", role="manager", manager=boss)
    ravi = make_employee(db, "Ravi", manager=mgr)
    return hr, boss, mgr, ravi


def submit_self(db, f, who, ratings=None):
    return svc.save_self(db, who, f, {"ratings": ratings or STAFF_RATINGS, "answers": {"achievements": "Shipped it"}}, True)


def submit_manager(db, f, who, rating=3, potential="medium", ratings=None):
    return svc.save_manager(db, who, f, {"ratings": ratings or STAFF_RATINGS, "comment": "A steady, careful year of work.",
                                         "proposed_rating": rating, "potential": potential}, True)


# ─────────────────────────────────────────────────────────────── who gets a form

def test_who_gets_a_form(db, sent):
    hr, boss, mgr, ravi = team(db)
    worker = make_employee(db, "Worker", manager=mgr)
    worker.pay_basis = "daily"
    prob = make_employee(db, "Prob", manager=mgr)
    prob.employment_status = "probation"
    notice = make_employee(db, "Notice", manager=mgr)
    notice.employment_status = "notice"
    leaving = make_employee(db, "Leaving", manager=mgr)
    late = make_employee(db, "Late", manager=mgr)
    late.join_date = datetime.combine(TODAY, datetime.min.time())
    gone = make_employee(db, "Gone", manager=mgr)
    gone.is_active = False
    db.add(ExitCase(employee_id=leaving.id, kind="resignation", status="approved"))
    db.commit()
    c = cycle(db, hr, launch=False, joined_before=TODAY - timedelta(days=30))
    p = svc.preview(db, c)
    names = {x["name"] for x in p["people"]}
    assert {"Ravi", "Worker", "Mgr", "Boss", "Hr"} == names
    why = {x["name"]: x["reason"] for x in p["excluded"]}
    assert why["Prob"] == "On probation" and why["Notice"] == "Serving notice" and why["Leaving"] == "Serving notice"
    assert why["Late"].startswith("Joined after") and "Gone" not in why
    assert p["workers"] == 1
    svc.launch(db, hr, c)
    fw = form_of(db, c, worker)
    assert fw.worker and fw.template.kind == "worker" and fw.status == "self"         # the shop-floor form
    assert not fw.template.questions[0]["text"].startswith("What went")
    assert form_of(db, c, ravi).template.kind == "staff"
    assert db.query(ReviewForm).filter_by(cycle_id=c.id).count() == 5
    assert db.query(Notification).filter(Notification.employee_id == ravi.id).count() == 1
    assert db.query(Notification).filter(Notification.employee_id == mgr.id).count() == 2   # own self review + the team
    assert {e for e, _ in sent} >= {ravi.id, worker.id}
    with pytest.raises(HTTPException) as e:
        svc.launch(db, hr, c)
    assert e.value.status_code == 409
    only = cycle(db, hr, launch=False, name="Shop floor only", worker_type="worker")
    assert [x["name"] for x in svc.preview(db, only)["people"]] == ["Worker"]
    off = cycle(db, hr, name="No self review", self_review=False, self_due=None, worker_type="staff")
    assert form_of(db, off, ravi).status == "manager"


def test_cycle_checks(db, sent):
    hr = make_employee(db, "Hr", role="admin")
    for kw, field in [({"name": "A"}, "name"), ({"period_end": date(2000, 1, 1)}, "period_end"),
                      ({"template_id": 999}, "template_id"), ({"manager_due": None}, "manager_due"),
                      ({"self_due": TODAY + timedelta(days=40)}, "self_due"),
                      ({"calibration_due": TODAY}, "calibration_due"), ({"guideline": [50, 50]}, "guideline")]:
        with pytest.raises(HTTPException) as e:
            cycle(db, hr, launch=False, **kw)
        assert err_field(e) == field, kw


# ─────────────────────────────────────────────────────────────── the score

def test_weighted_score(db, sent):
    hr, boss, mgr, ravi = team(db)
    db.add_all([Goal(employee_id=ravi.id, title="Ship A", weight=2, target_value=10, current_value=10, due_date=date(TODAY.year, 6, 1)),
                Goal(employee_id=ravi.id, title="Ship B", weight=1, target_value=10, current_value=4, due_date=date(TODAY.year, 7, 1)),
                Goal(employee_id=ravi.id, title="Last year", weight=5, target_value=10, current_value=0, due_date=date(TODAY.year - 1, 7, 1))])
    db.commit()
    c = cycle(db, hr)
    f = form_of(db, c, ravi)
    submit_self(db, f, ravi)
    submit_manager(db, f, mgr, rating=4)
    assert f.goals_pct == 80.0                       # (100 * 2 + 40 * 1) / 3; last year's goal is not in the period
    assert f.goals_score == 4.2                      # 1 + 4 * 0.8
    assert f.competency_score == 3.0
    assert f.overall_score == pytest.approx(3.72)    # 60% goals, 40% competencies
    assert f.status == "ready" and f.proposed_rating == 4
    s = svc.score(tpl(db, "staff"), STAFF_RATINGS, None)        # no goals: competencies count 100%
    assert s["overall"] == 3.0 and s["suggested"] == 3 and s["goals_weight"] == 0
    w = svc.score(tpl(db, "worker"), {"attendance": 5, "skill": 4, "safety": 5, "quality": 4, "teamwork": 4}, 90)
    assert w["overall"] == 4.4 and w["suggested"] == 4          # shop floor: 0 / 100, goals ignored


def test_self_and_manager_checks(db, sent):
    hr, boss, mgr, ravi = team(db)
    c = cycle(db, hr)
    f = form_of(db, c, ravi)
    with pytest.raises(HTTPException) as e:
        svc.save_self(db, ravi, f, {"ratings": {"quality": 3}}, True)
    assert err_field(e) == "ratings.job_knowledge"
    with pytest.raises(HTTPException) as e:
        svc.save_self(db, mgr, f, {"ratings": STAFF_RATINGS}, True)
    assert e.value.status_code == 403
    svc.save_self(db, ravi, f, {"ratings": {"quality": 4}}, False)           # a draft keeps what is there
    assert f.status == "self" and f.self_answers["ratings"] == {"quality": 4}
    with pytest.raises(HTTPException) as e:                                 # the self review comes first
        submit_manager(db, f, mgr)
    assert e.value.status_code == 409
    submit_self(db, f, ravi)
    with pytest.raises(HTTPException) as e:
        svc.save_manager(db, mgr, f, {"ratings": STAFF_RATINGS, "comment": "ok", "proposed_rating": 3, "potential": "high"}, True)
    assert err_field(e) == "comment"
    with pytest.raises(HTTPException) as e:
        svc.save_manager(db, mgr, f, {"ratings": STAFF_RATINGS, "comment": "A good year overall.", "proposed_rating": 9,
                                      "potential": "high"}, True)
    assert err_field(e) == "proposed_rating"


# ─────────────────────────────────────────────────────────────── peers

def test_peer_anonymity(db, sent):
    hr, boss, mgr, ravi = team(db)
    peers = [make_employee(db, f"Peer{i}") for i in range(6)]
    c = cycle(db, hr)
    f = form_of(db, c, ravi)
    with pytest.raises(HTTPException) as e:
        svc.nominate(db, ravi, f, [p.id for p in peers])                    # at most 5
    assert err_field(e) == "peer_ids"
    with pytest.raises(HTTPException) as e:
        svc.nominate(db, ravi, f, [mgr.id])                                  # not the manager
    assert err_field(e) == "peer_ids"
    reqs = svc.nominate(db, ravi, f, [p.id for p in peers[:3]])
    assert all(r.status == "nominated" for r in reqs)
    with pytest.raises(HTTPException):
        svc.decide_peer(db, ravi, reqs[0], True)                             # the manager approves
    for r in reqs:
        svc.decide_peer(db, mgr, r, True)
    with pytest.raises(HTTPException):
        svc.answer_peer(db, peers[0], reqs[1], {k: 4 for k in STAFF_RATINGS}, "x")   # only the one asked
    peer_view = svc.form_view(db, f, peers[0], svc.role_of(db, peers[0], f))
    assert peer_view["role"] == "peer" and "data" not in peer_view and "self" not in peer_view
    svc.answer_peer(db, peers[0], reqs[0], {k: 4 for k in STAFF_RATINGS}, "Always helps on night shift")
    svc.answer_peer(db, peers[1], reqs[1], {k: 2 for k in STAFF_RATINGS}, "Could share more")
    mine = svc.form_view(db, f, ravi, "self")
    assert mine["peers"]["summary"] == {"shown": False, "released": False, "needed": 3}
    assert "Always helps" not in json.dumps(mine)
    assert {n["status"] for n in mine["peers"]["nominated"]} == {"asked"}             # who answered stays hidden
    svc.answer_peer(db, peers[2], reqs[2], {k: 3 for k in STAFF_RATINGS}, "")
    mine = svc.form_view(db, f, ravi, "self")
    assert mine["peers"]["summary"]["shown"] is False                                  # hidden until released
    f.status = "released"
    db.commit()
    mine = svc.form_view(db, f, ravi, "self")
    s = mine["peers"]["summary"]
    assert s["shown"] and s["answered"] == 3 and s["averages"]["quality"] == 3.0
    assert s["comments"] == ["Always helps on night shift", "Could share more"]
    assert "Peer0" not in json.dumps(s) and "items" not in s                           # no names
    named = svc.form_view(db, f, mgr, "manager")["peers"]["summary"]
    assert {i["peer"]["name"] for i in named["items"]} == {"Peer0", "Peer1", "Peer2"}  # the manager sees names


# ─────────────────────────────────────────────────────────────── who sees what

def test_manager_sees_only_their_team(db, sent):
    hr, boss, mgr, ravi = team(db)
    other = make_employee(db, "Other", role="manager")
    sita = make_employee(db, "Sita", manager=other)
    c = cycle(db, hr)
    f = form_of(db, c, ravi)
    with pytest.raises(HTTPException) as e:
        svc.get_form(db, other, f.id)
    assert e.value.status_code == 404
    with pytest.raises(HTTPException):
        svc.get_form(db, sita, f.id)                                         # a colleague: nothing
    assert svc.get_form(db, mgr, f.id)[1] == "manager"
    assert svc.get_form(db, boss, f.id)[1] == "skip"                         # the manager's manager reads
    assert svc.get_form(db, hr, f.id)[1] == "hr"
    submit_self(db, f, ravi)
    with pytest.raises(HTTPException) as e:
        submit_manager(db, f, boss)                                          # ... but doesn't write
    assert e.value.status_code == 403
    names = {r["employee"]["name"] for r in svc.my_page(db, mgr)["team"]}
    assert names == {"Ravi"}
    assert {r["employee"]["name"] for r in svc.my_page(db, other)["team"]} == {"Sita"}
    skip = {r["employee"]["name"]: r for r in svc.my_page(db, boss)["team"]}
    assert skip["Ravi"]["direct"] is False and skip["Ravi"]["can_edit"] is False and skip["Mgr"]["direct"] is True


# ─────────────────────────────────────────────────────────────── calibration and release

def test_calibration_needs_a_reason_and_is_audited(db, sent):
    hr, boss, mgr, ravi = team(db)
    dept = Department(name="Assembly", head_id=boss.id)
    db.add(dept)
    db.commit()
    ravi.department_id, ravi.department = dept.id, "Assembly"
    db.commit()
    c = cycle(db, hr)
    f = form_of(db, c, ravi)
    with pytest.raises(HTTPException) as e:
        svc.calibrate(db, hr, f, 4, None, "Strong year")                    # not in yet
    assert e.value.status_code == 409
    submit_self(db, f, ravi)
    submit_manager(db, f, mgr, rating=3)
    with pytest.raises(HTTPException) as e:
        svc.calibrate(db, hr, f, 4, None, "")
    assert err_field(e) == "reason"
    with pytest.raises(HTTPException) as e:
        svc.calibrate(db, mgr, f, 4, None, "I want it higher")              # the manager doesn't calibrate
    assert e.value.status_code == 403
    svc.calibrate(db, hr, f, 4, "high", "Led the line change-over in March")
    assert f.calibrated_rating == 4 and f.potential == "high" and c.status == "calibration"
    ch = db.query(CalibrationChange).one()
    assert (ch.from_rating, ch.to_rating, ch.from_potential, ch.to_potential) == (3, 4, "medium", "high")
    audit = db.query(AuditLog).filter(AuditLog.action == "performance_calibrated").one()
    assert audit.details["reason"] == "Led the line change-over in March" and audit.performed_by == hr.id
    svc.calibrate(db, boss, f, 5, None, "Department head: the best of the line")   # the department head may
    view = svc.calibration_view(db, hr, c)
    assert view["nine_box"]["high-high"][0]["name"] == "Ravi"
    assert len(view["changes"]) == 2


def test_rating_hidden_until_release(db, sent):
    hr, boss, mgr, ravi = team(db)
    asha = make_employee(db, "Asha", manager=mgr)
    c = cycle(db, hr)
    f = form_of(db, c, ravi)
    submit_self(db, f, ravi)
    submit_manager(db, f, mgr, rating=2)
    svc.calibrate(db, hr, f, 3, None, "Calibrated against the line")
    mine = svc.form_view(db, f, ravi, "self")
    assert mine["final_rating"] is None and mine["manager"] is None and "scores" not in mine
    assert mine["proposed_rating"] is None and mine["calibrated_rating"] is None and mine["potential"] is None
    assert "steady" not in json.dumps(mine)
    assert svc.my_page(db, ravi)["forms"][0]["final_rating"] is None
    with pytest.raises(HTTPException) as e:                                  # Asha (and others) not finished
        svc.release(db, hr, c)
    assert e.value.status_code == 409
    with pytest.raises(HTTPException):
        svc.release(db, mgr, c, include_incomplete=True)                     # HR releases
    out = svc.release(db, hr, c, include_incomplete=True)
    assert out["released"] == 1
    assert form_of(db, c, asha).status == "cancelled"
    mine = svc.form_view(db, f, ravi, "self")
    assert mine["final_rating"] == 3 and mine["final_label"] == "Meets expectations"
    assert mine["manager"]["comment"] == "A steady, careful year of work."
    assert "ratings" not in mine["manager"] and "potential" not in mine["manager"]       # only the rating and comments
    assert any(t == ravi.id for t, _ in sent)


def test_acknowledge_and_disagree_opens_a_ticket(db, sent):
    hr, boss, mgr, ravi = team(db)
    c = cycle(db, hr)
    f = form_of(db, c, ravi)
    with pytest.raises(HTTPException):
        svc.acknowledge(db, ravi, f, None, False)                            # not released yet
    submit_self(db, f, ravi)
    submit_manager(db, f, mgr, rating=2)
    svc.release(db, hr, c, include_incomplete=True)
    with pytest.raises(HTTPException) as e:
        svc.acknowledge(db, ravi, f, "no", True)
    assert err_field(e) == "comment"
    with pytest.raises(HTTPException):
        svc.acknowledge(db, mgr, f, None, False)                             # only the person
    svc.acknowledge(db, ravi, f, "My output was 20% over target in Q3", True)
    assert f.status == "acknowledged" and f.disagreed
    t = db.query(HelpTicket).one()
    assert t.id == f.ticket_id and t.employee_id == ravi.id and t.category.name == "HR"
    assert "20% over target" in t.description and "2 (Below expectations)" in t.description
    with pytest.raises(HTTPException) as e:
        svc.acknowledge(db, ravi, f, None, False)
    assert e.value.status_code == 409


# ─────────────────────────────────────────────────────────────── reminders

def test_reminders_and_escalation_once_each(db, sent):
    hr, boss, mgr, ravi = team(db)
    c = cycle(db, hr)
    f = form_of(db, c, ravi)
    notes = lambda who: db.query(Notification).filter(Notification.employee_id == who.id).count()  # noqa: E731
    base_r = notes(ravi)
    out = svc.run_daily(db, c.self_due - timedelta(days=3))                  # 3 days before
    assert out["reminders"] >= 1 and notes(ravi) == base_r + 1
    assert svc.run_daily(db, c.self_due - timedelta(days=3))["reminders"] == 0     # the hourly run again: nothing
    svc.run_daily(db, c.self_due - timedelta(days=1))
    assert notes(ravi) == base_r + 1                                         # still the one "before" reminder
    svc.run_daily(db, c.self_due)                                            # on the day
    assert notes(ravi) == base_r + 2
    submit_self(db, f, ravi)
    base_boss = notes(boss)
    late = c.manager_due + timedelta(days=1)
    out = svc.run_daily(db, late)
    assert out["escalations"] >= 1
    assert db.query(Notification).filter(Notification.employee_id == boss.id, Notification.title == "Review overdue: Ravi").count() == 1
    assert svc.run_daily(db, late)["escalations"] == 0
    svc.run_daily(db, late + timedelta(days=1))
    assert db.query(Notification).filter(Notification.employee_id == boss.id, Notification.title == "Review overdue: Ravi").count() == 1
    base_m = notes(mgr)
    svc.run_daily(db, c.manager_due + timedelta(days=7))                     # weekly after
    assert notes(mgr) > base_m
    assert notes(boss) > base_boss


# ─────────────────────────────────────────────────────────────── PIP

def test_pip_flow_and_exit_offer(db, sent):
    hr, boss, mgr, ravi = team(db)
    other = make_employee(db, "Other", role="manager")
    body = {"reason": "Rejects twice the line average", "goals": [{"text": "Rejects under 2% for 4 weeks"}],
            "support": "Buddy on the line", "length_days": 60}
    with pytest.raises(HTTPException):
        svc.start_pip(db, other, ravi.id, body)                              # not their manager
    with pytest.raises(HTTPException) as e:
        svc.start_pip(db, mgr, ravi.id, {**body, "length_days": 45})
    assert err_field(e) == "length_days"
    p = svc.start_pip(db, mgr, ravi.id, body)
    assert p.status == "pending_hr" and p.manager_id == mgr.id
    with pytest.raises(HTTPException):
        svc.get_pip(db, ravi, p.id)                                          # the person sees it once approved
    with pytest.raises(HTTPException):
        svc.start_pip(db, mgr, ravi.id, body)                                # one at a time
    with pytest.raises(HTTPException):
        svc.approve_pip(db, mgr, p, None)                                    # HR approves
    with pytest.raises(HTTPException) as e:
        svc.reject_pip(db, hr, p, "")
    assert err_field(e) == "note"
    svc.approve_pip(db, hr, p, None)
    assert p.status == "active" and p.start_date == TODAY and p.end_date == TODAY + timedelta(days=60)
    assert svc.get_pip(db, ravi, p.id)[1] == "self"
    assert svc.next_checkin(p) == TODAY + timedelta(days=14)
    svc.add_checkin(db, mgr, p, "Rejects down to 3%", "at_risk")
    assert svc.next_checkin(p) == TODAY + timedelta(days=28)
    svc.set_outcome(db, mgr, p, "extended", "Better, needs a few more weeks", 30)
    svc.decide_outcome(db, hr, p, True, None)
    assert p.status == "active" and p.end_date == TODAY + timedelta(days=90) and p.extended_days == 30
    svc.set_outcome(db, mgr, p, "not_successful", "Rejects went back up to 6% in the last month")
    assert p.status == "outcome_pending"
    items = svc.inbox_items(db, hr)
    assert any(i["kind"] == "pip" and i["id"] == f"pipout-{p.id}" and i["actions"] for i in items)
    svc.decide_outcome(db, hr, p, True, None)
    assert p.status == "closed" and p.outcome == "not_successful"
    assert ravi.is_active and db.query(ExitCase).count() == 0                # nothing ends by itself
    offer = svc.pip_view(db, p, hr, "hr")["exit_offer"]
    assert offer["employee_id"] == ravi.id and offer["kind"] == "termination" and offer["suggested_last_day"]
    assert svc.pip_view(db, p, mgr, "manager")["exit_offer"] is None          # offered to HR only
    db.add(ExitCase(employee_id=ravi.id, kind="termination", status="approved"))
    db.commit()
    assert svc.pip_view(db, p, hr, "hr")["exit_offer"]["open_exit_id"]


def test_pip_checkin_reminder_once(db, sent):
    hr, boss, mgr, ravi = team(db)
    p = svc.start_pip(db, hr, ravi.id, {"reason": "Late most mornings in March", "goals": ["On time every day"],
                                        "length_days": 30})
    assert p.status == "active"                                              # HR starting it approves it
    day = TODAY + timedelta(days=14)
    assert svc.run_daily(db, day)["reminders"] == 1
    assert svc.run_daily(db, day)["reminders"] == 0
    assert db.query(Notification).filter(Notification.employee_id == mgr.id, Notification.title.like("PIP check-in%")).count() == 1


# ─────────────────────────────────────────────────────────────── the Inbox, the AI draft, the contract

def test_inbox_items(db, sent):
    hr, boss, mgr, ravi = team(db)
    peer = make_employee(db, "Peer")
    c = cycle(db, hr)
    f = form_of(db, c, ravi)
    mine = {i["id"]: i for i in svc.inbox_items(db, ravi)}
    assert mine[f"self-{f.id}"]["kind"] == "review" and mine[f"self-{f.id}"]["link"] == f"/performance/forms/{f.id}"
    r = svc.nominate(db, ravi, f, [peer.id])[0]
    nom = next(i for i in svc.inbox_items(db, mgr) if i["id"] == f"nom-{r.id}")
    assert [a["action"] for a in nom["actions"]] == ["approve", "reject"]
    assert nom["actions"][0]["path"] == f"/api/performance/peers/{r.id}/approve"
    assert not any(i["id"] == f"mgr-{f.id}" for i in svc.inbox_items(db, mgr))   # their self review first
    svc.decide_peer(db, mgr, r, True)
    assert any(i["id"] == f"peer-{r.id}" for i in svc.inbox_items(db, peer))
    submit_self(db, f, ravi)
    item = next(i for i in svc.inbox_items(db, mgr) if i["id"] == f"mgr-{f.id}")
    assert set(item) == {"kind", "id", "title", "subtitle", "employee", "created_at", "overdue", "link", "actions"}


def test_ai_draft(db, sent, monkeypatch):
    from types import SimpleNamespace

    from app.services import llm_service
    hr, boss, mgr, ravi = team(db)
    c = cycle(db, hr)
    f = form_of(db, c, ravi)
    seen = {}

    def fake(db, **kw):
        seen.update(kw)
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content="**Ravi** had a steady year."))])
    monkeypatch.setattr(llm_service, "complete", fake)                        # never the AI server
    assert svc.ai_draft(db, mgr, f) == "Ravi had a steady year."
    assert "Employee: Ravi" in seen["messages"][1]["content"]
    with pytest.raises(HTTPException):
        svc.ai_draft(db, ravi, f)


def test_final_ratings_contract(db, sent):
    hr, boss, mgr, ravi = team(db)
    asha = make_employee(db, "Asha", manager=mgr)
    assert svc.final_ratings(db) == {} and svc.released_cycles(db) == []
    old = cycle(db, hr, name="Mid-year", period_end=date(TODAY.year, 6, 30))
    for emp, r in ((ravi, 4), (asha, 2)):
        f = form_of(db, old, emp)
        submit_self(db, f, emp)
        submit_manager(db, f, mgr, rating=r)
    svc.calibrate(db, hr, form_of(db, old, asha), 3, None, "Matched to the department")
    svc.release(db, hr, old, include_incomplete=True)
    cycle(db, hr, name="Still open")                                         # open cycles don't count
    assert svc.final_ratings(db) == {ravi.id: 4, asha.id: 3}
    assert svc.final_ratings(db, old.id) == {ravi.id: 4, asha.id: 3}
    rc = svc.released_cycles(db)
    assert rc == [{"id": old.id, "name": "Mid-year", "period_end": date(TODAY.year, 6, 30)}]
    assert svc.employee_ratings(db, asha.id)[0]["final_rating"] == 3
    xlsx = svc.export(db, old)
    assert xlsx[:2] == b"PK"
    assert db.query(PeerRequest).count() == 0 and db.query(Pip).count() == 0


def test_router_wiring(db, sent):
    """The endpoints in-process (no server): HR sets up and launches, the person and the manager fill in, HR releases."""
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.core.database import get_db
    from app.core.dependencies import get_current_user
    from app.routers import performance as router
    hr, boss, mgr, ravi = team(db)
    who = {"user": hr}
    api = FastAPI()
    api.include_router(router.router, prefix="/api")
    api.dependency_overrides[get_db] = lambda: db
    api.dependency_overrides[get_current_user] = lambda: who["user"]
    client = TestClient(api)
    as_ = lambda u: who.update(user=u)  # noqa: E731
    templates = client.get("/api/performance/templates").json()
    staff = next(t for t in templates if t["kind"] == "staff")
    body = {"name": "Annual 2026", "period_start": f"{TODAY.year}-01-01", "period_end": f"{TODAY.year}-12-31",
            "template_id": staff["id"], "self_due": str(TODAY + timedelta(days=5)), "manager_due": str(TODAY + timedelta(days=10))}
    r = client.post("/api/performance/cycles", json={**body, "manager_due": None})
    assert r.status_code == 422 and r.json()["detail"][0]["loc"] == ["body", "manager_due"]
    c = client.post("/api/performance/cycles", json=body).json()
    assert client.get(f"/api/performance/cycles/{c['id']}/preview").json()["count"] == 4
    assert client.post(f"/api/performance/cycles/{c['id']}/launch").json()["launched"] == 4
    as_(ravi)
    assert client.get("/api/performance/cycles").status_code == 403
    me = client.get("/api/performance/me").json()
    fid = me["forms"][0]["id"]
    r = client.put(f"/api/performance/forms/{fid}/self", json={"ratings": STAFF_RATINGS, "submit": True})
    assert r.status_code == 200 and r.json()["status"] == "manager"
    as_(mgr)
    assert [x["id"] for x in client.get("/api/performance/me").json()["team"]] == [fid]
    r = client.put(f"/api/performance/forms/{fid}/manager",
                   json={"ratings": STAFF_RATINGS, "comment": "A steady, careful year.", "proposed_rating": 3,
                         "potential": "medium", "submit": True})
    assert r.status_code == 200 and r.json()["scores"]["overall"] == 3.0
    as_(hr)
    r = client.post(f"/api/performance/forms/{fid}/calibrate", json={"rating": 4})
    assert r.status_code == 422
    assert client.post(f"/api/performance/forms/{fid}/calibrate", json={"rating": 4, "reason": "Best on the line"}).status_code == 200
    assert client.get(f"/api/performance/cycles/{c['id']}/calibration").json()["distribution"][3]["count"] == 1
    assert client.post(f"/api/performance/cycles/{c['id']}/release", json={}).status_code == 409
    assert client.post(f"/api/performance/cycles/{c['id']}/release", json={"include_incomplete": True}).json()["released"] == 1
    x = client.get(f"/api/performance/cycles/{c['id']}/export")
    assert x.status_code == 200 and x.content[:2] == b"PK"
    as_(ravi)
    assert client.get(f"/api/performance/forms/{fid}").json()["final_rating"] == 4
    assert client.post(f"/api/performance/forms/{fid}/acknowledge", json={}).json()["status"] == "acknowledged"
    assert client.get(f"/api/performance/employees/{ravi.id}/ratings").json()[0]["final_rating"] == 4
    as_(boss)
    assert client.get(f"/api/performance/employees/{ravi.id}/ratings").status_code == 200   # the skip-level manager
    other = make_employee(db, "Other")
    as_(other)
    assert client.get(f"/api/performance/forms/{fid}").status_code == 404
    assert client.get(f"/api/performance/employees/{ravi.id}/ratings").status_code == 404
