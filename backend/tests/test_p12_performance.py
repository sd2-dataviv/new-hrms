"""§78 (phase 12) V: performance approval stages and versions (criteria 16-19).

16 the stages run in order after the manager's review; the last makes the review ready for calibration
17 a return goes back to the manager with a comment; the stages start again on the next send
18 a template without stages works as today
19 every save and send is a version (a draft within 10 minutes replaces the last draft); HR sees and compares them,
   each author their own part; the self send is audited

    pytest tests/test_p12_performance.py -v
"""
from datetime import datetime, timedelta

import pytest
from fastapi import HTTPException

import app.models.performance  # noqa: F401  (the tables, before the db fixture's create_all)
from app.models.audit_log import AuditLog
from app.models.department import Department
from app.models.notification import Notification
from app.models.performance import FORM_STATUSES, ReviewFormVersion
from app.services import performance as svc
from test_performance import STAFF_RATINGS, cycle, err_field, form_of, sent, submit_manager, submit_self, team, tpl  # noqa: F401
from test_punches import db, make_employee  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit


def staged(db, hr, stages, name="Staff review with approvals"):
    base = tpl(db, "staff")
    return svc.save_template(db, hr, None, {"name": name, "kind": "staff", "competencies": base.competencies,
                                            "questions": base.questions, "goals_weight": 60, "stages": stages})


def head_of(db, person, name="Assembly"):
    head = make_employee(db, "Head", role="manager")
    d = Department(name=name, head_id=head.id)
    db.add(d)
    db.commit()
    person.department_id, person.department = d.id, name
    db.commit()
    return head


def two_stages(db):
    hr, boss, mgr, ravi = team(db)
    head = head_of(db, ravi)
    t = staged(db, hr, [{"name": "Skip Level", "who": "skip_manager"}, {"name": "Department Head", "who": "department_head"}])
    c = cycle(db, hr, template_id=t.id)
    f = form_of(db, c, ravi)
    submit_self(db, f, ravi)
    return hr, boss, mgr, ravi, head, c, f


def titles(db, who):
    return [n.title for n in db.query(Notification).filter(Notification.employee_id == who.id)]


# ─────────────────────────────────────────────────────────────── the template's stages

def test_stages_are_checked_and_kept(db, sent):
    hr, boss, mgr, ravi = team(db)
    for stages, field in [([{"name": f"S{i}", "who": "hr"} for i in range(4)], "stages"),
                          ([{"name": "X", "who": "hr"}], "stages.0.name"),
                          ([{"name": "Board", "who": "ceo"}], "stages.0.who"),
                          ([{"name": "Named", "who": "people", "people": []}], "stages.0.people"),
                          ([{"name": "Named", "who": "people", "people": [ravi.id]}], "stages.0.people"),
                          ([{"name": "Named", "who": "people", "people": ["abc"]}], "stages.0.people")]:
        with pytest.raises(HTTPException) as e:
            staged(db, hr, stages)
        assert e.value.status_code == 422 and err_field(e) == field, stages
    t = staged(db, hr, [{"name": "Skip Level", "who": "skip_manager", "people": [boss.id]},
                        {"name": "Named People", "who": "people", "people": [boss.id, boss.id, str(mgr.id)]}])
    assert t.stages == [{"key": "skip_level", "name": "Skip Level", "who": "skip_manager", "people": []},
                        {"key": "named_people", "name": "Named People", "who": "people", "people": sorted([boss.id, mgr.id])}]
    assert svc.template_view(t)["stages"] == t.stages
    # in use: the questions stay, the stages may change (a form takes them when its manager sends it)
    cycle(db, hr, template_id=t.id)
    same = {"name": t.name, "kind": t.kind, "scale_labels": [s["label"] for s in t.scale], "competencies": t.competencies,
            "questions": t.questions, "goals_weight": t.goals_weight}
    svc.save_template(db, hr, t, {**same, "stages": [{"name": "HR Check", "who": "hr"}]})
    assert [s["name"] for s in t.stages] == ["HR Check"]
    svc.save_template(db, hr, t, same)                                        # left out: kept
    assert [s["name"] for s in t.stages] == ["HR Check"]
    svc.save_template(db, hr, t, {**same, "stages": []})
    assert t.stages is None and svc.template_view(t)["stages"] == []
    with pytest.raises(HTTPException) as e:
        svc.save_template(db, hr, t, {**same, "goals_weight": 10, "stages": []})
    assert e.value.status_code == 409


# ─────────────────────────────────────────────────────────────── 16: the stages in order

def test_the_stages_run_in_order_and_the_last_makes_it_ready(db, sent):
    hr, boss, mgr, ravi, head, c, f = two_stages(db)
    submit_manager(db, f, mgr, rating=4)
    assert (f.status, f.approval_step, f.manager_by) == ("approval", 1, mgr.id)
    assert f.approval_history[0]["action"] == "submitted" and len(f.approval_history[0]["stages"]) == 2
    assert svc.stage_approvers(db, f) == {boss.id}                           # the manager's manager first
    assert "Review to approve: Ravi" in titles(db, boss) and "Review to approve: Ravi" not in titles(db, head)
    item = next(i for i in svc.inbox_items(db, boss) if i["id"] == f"appr-{f.id}")
    assert item["kind"] == "review" and "Skip Level (stage 1 of 2)" in item["subtitle"]
    assert [(a["action"], a["path"], a.get("label")) for a in item["actions"]] == [
        ("approve", f"/api/performance/forms/{f.id}/approve", "Approve"),
        ("reject", f"/api/performance/forms/{f.id}/return", "Send back")]
    assert not any(i["id"] == f"appr-{f.id}" for i in svc.inbox_items(db, head))
    assert not any(i["id"] == f"appr-{f.id}" for i in svc.inbox_items(db, mgr))
    for who in (head, mgr, ravi):                                             # not their stage (or their own)
        with pytest.raises(HTTPException) as e:
            svc.decide_stage(db, who, f, True, None)
        assert e.value.status_code == 403
    with pytest.raises(HTTPException) as e:                                  # not ready yet: no calibration
        svc.calibrate(db, hr, f, 3, None, "Matched to the department")
    assert e.value.status_code == 409
    assert svc.get_form(db, boss, f.id)[1] == "skip"
    view = svc.form_view(db, f, boss, "skip")
    assert view["can"]["approve"] and view["can"]["approve_as"] == "approver"
    assert view["approval"]["current"]["name"] == "Skip Level" and view["approval"]["current"]["people"][0]["name"] == "Boss"
    assert svc.form_view(db, f, ravi, "self")["approval"] is None             # the person: only the status
    svc.decide_stage(db, boss, f, True, "Fair")
    assert (f.status, f.approval_step) == ("approval", 2)
    assert svc.get_form(db, head, f.id)[1] == "head" and svc.stage_approvers(db, f) == {head.id}
    assert any(i["id"] == f"appr-{f.id}" for i in svc.inbox_items(db, head))
    assert not any(i["id"] == f"appr-{f.id}" for i in svc.inbox_items(db, boss))
    svc.decide_stage(db, head, f, True, None)
    assert (f.status, f.approval_step) == ("ready", None)
    assert [h["action"] for h in f.approval_history] == ["submitted", "approved", "approved"]
    assert {h.get("as") for h in f.approval_history[1:]} == {"approver"}
    assert "Review approved: Ravi" in titles(db, mgr)
    assert db.query(AuditLog).filter(AuditLog.action == "performance_stage_approved").count() == 2
    svc.calibrate(db, hr, f, 5, None, "Best on the line")                    # now calibration
    assert f.calibrated_rating == 5
    assert svc.form_view(db, f, boss, "skip")["approval"]["history"][1]["by_name"] == "Boss"


def test_named_people_and_a_stage_that_finds_nobody(db, sent):
    hr, boss, mgr, ravi = team(db)
    lead = make_employee(db, "Lead", role="manager")
    t = staged(db, hr, [{"name": "Named Lead", "who": "people", "people": [lead.id]},
                        {"name": "Department Head", "who": "department_head"}])
    c = cycle(db, hr, template_id=t.id)
    f = form_of(db, c, ravi)
    submit_self(db, f, ravi)
    submit_manager(db, f, mgr)
    with pytest.raises(HTTPException):
        svc.get_form(db, make_employee(db, "Other"), f.id)                     # a colleague: nothing
    assert svc.get_form(db, lead, f.id)[1] == "approver"                       # the named person opens it
    svc.decide_stage(db, lead, f, True, None)
    assert svc.get_form(db, lead, f.id)[1] == "approver"                       # and still can, once decided
    # Ravi has no department head: HR covering him decides the stage
    assert svc.stage_approvers(db, f) == {hr.id}
    assert any(i["id"] == f"appr-{f.id}" for i in svc.inbox_items(db, hr))
    svc.decide_stage(db, hr, f, True, None)
    assert f.status == "ready" and f.approval_history[-1]["as"] == "approver"


def test_hr_steps_in_on_the_current_stage(db, sent):
    hr, boss, mgr, ravi, head, c, f = two_stages(db)
    submit_manager(db, f, mgr)
    assert svc.decider_as(db, hr, f) == "hr"
    assert not any(i["id"] == f"appr-{f.id}" for i in svc.inbox_items(db, hr))  # not theirs: no Inbox item
    svc.decide_stage(db, hr, f, True, "Boss is away")
    assert f.approval_step == 2 and f.approval_history[-1]["as"] == "hr"          # one stage, not the route
    audit = db.query(AuditLog).filter(AuditLog.action == "performance_stage_approved").one()
    assert audit.details["stepped_in"] is True and audit.performed_by == hr.id
    assert svc.form_view(db, f, hr, "hr")["approval"]["history"][-1]["as"] == "hr"
    auditor = make_employee(db, "Audrey", role="admin")
    auditor.hr_role = "auditor"
    db.commit()
    assert svc.decider_as(db, auditor, f) is None                                # read only


# ─────────────────────────────────────────────────────────────── 17: a return

def test_a_return_goes_back_and_the_stages_start_again(db, sent):
    hr, boss, mgr, ravi, head, c, f = two_stages(db)
    submit_manager(db, f, mgr, rating=2)
    svc.decide_stage(db, boss, f, True, None)
    with pytest.raises(HTTPException) as e:
        svc.decide_stage(db, head, f, False, " ")
    assert err_field(e) == "note"
    svc.decide_stage(db, head, f, False, "Say what the rejects were in March")
    assert (f.status, f.approval_step, f.manager_submitted_at, f.manager_by) == ("manager", None, None, None)
    assert f.manager_comment == "A steady, careful year of work."                  # the review stays to edit
    note = db.query(Notification).filter(Notification.employee_id == mgr.id,
                                         Notification.title == "Review sent back: Ravi").one()
    assert "Say what the rejects were in March" in note.message
    assert db.query(AuditLog).filter(AuditLog.action == "performance_stage_returned").count() == 1
    assert svc.form_view(db, f, mgr, "manager")["can"]["manager_edit"]
    assert any(i["id"] == f"mgr-{f.id}" for i in svc.inbox_items(db, mgr))         # back on the manager's list
    returned = db.query(ReviewFormVersion).filter_by(form_id=f.id, part="manager", action="returned").one()
    assert returned.by_id == head.id and returned.data["note"] == "Say what the rejects were in March"
    with pytest.raises(HTTPException) as e:
        svc.decide_stage(db, boss, f, True, None)
    assert e.value.status_code == 409
    submit_manager(db, f, mgr, rating=3)                                             # round 2: from the first stage
    assert (f.status, f.approval_step) == ("approval", 1) and svc.stage_approvers(db, f) == {boss.id}
    assert [h["round"] for h in f.approval_history] == [1, 1, 1, 2]
    assert svc.approval_view(db, f)["round"] == 2


# ─────────────────────────────────────────────────────────────── 18: no stages, as today

def test_a_template_without_stages_works_as_today(db, sent):
    hr, boss, mgr, ravi = team(db)
    asha = make_employee(db, "Asha", manager=mgr)
    c = cycle(db, hr)
    f = form_of(db, c, ravi)
    submit_self(db, f, ravi)
    submit_manager(db, f, mgr)
    assert (f.status, f.approval_step, f.approval_history) == ("ready", None, None)
    assert svc.form_view(db, f, mgr, "manager")["approval"] is None
    assert not svc.form_view(db, f, mgr, "manager")["can"]["approve"]
    assert not [n for n in titles(db, boss) if n.startswith("Review to approve")]
    assert "approval" in FORM_STATUSES                                               # report builder options
    assert form_of(db, c, asha).status == "self"
    out = svc.release(db, hr, c, include_incomplete=True)
    assert out["released"] == 1


def test_a_review_in_approval_is_unfinished(db, sent):
    hr, boss, mgr, ravi, head, c, f = two_stages(db)
    submit_manager(db, f, mgr)
    counts = svc.cycle_view(db, c)["counts"]
    assert counts["approval"] == 1 and svc.form_row(f)["status_label"] == "In approval"
    assert svc.form_row(f)["approval_stage"] == "Skip Level" and svc.form_row(f, "self")["approval_stage"] is None
    assert svc.calibration_view(db, hr, c)["forms"] == []
    with pytest.raises(HTTPException) as e:
        svc.release(db, hr, c)
    assert e.value.status_code == 409
    assert svc.export(db, c)[:2] == b"PK"
    svc.release(db, hr, c, include_incomplete=True)
    assert (f.status, f.approval_step) == ("cancelled", None)


def test_approvers_are_reminded_once_per_stage(db, sent):
    hr, boss, mgr, ravi, head, c, f = two_stages(db)
    submit_manager(db, f, mgr)
    seen = lambda: len([t for t in titles(db, boss) if t == "Review to approve: Ravi"])  # noqa: E731
    first = seen()
    day = datetime.utcnow().date()
    svc.run_daily(db, day)
    assert seen() == first                                                       # not waiting long enough
    svc.run_daily(db, day + timedelta(days=3))
    assert seen() == first + 1
    svc.run_daily(db, day + timedelta(days=4))
    assert seen() == first + 1                                                    # once


# ─────────────────────────────────────────────────────────────── 19: versions

def test_every_save_and_send_is_a_version(db, sent):
    hr, boss, mgr, ravi = team(db)
    c = cycle(db, hr)
    f = form_of(db, c, ravi)
    svc.save_self(db, ravi, f, {"ratings": {"quality": 2}}, False)
    svc.save_self(db, ravi, f, {"ratings": {"quality": 3}}, False)               # within 10 minutes: replaces it
    rows = db.query(ReviewFormVersion).filter_by(form_id=f.id, part="self").all()
    assert [(v.number, v.action, v.data["ratings"]) for v in rows] == [(1, "draft", {"quality": 3})]
    rows[0].at = datetime.utcnow() - timedelta(minutes=11)
    db.commit()
    svc.save_self(db, ravi, f, {"ratings": {"quality": 4}}, False)               # later: a new one
    submit_self(db, f, ravi)
    rows = db.query(ReviewFormVersion).filter_by(form_id=f.id, part="self").order_by(ReviewFormVersion.number).all()
    assert [(v.number, v.action) for v in rows] == [(1, "draft"), (2, "draft"), (3, "submitted")]
    audit = db.query(AuditLog).filter(AuditLog.action == "performance_self_review").one()     # the send is audited
    assert audit.performed_by == ravi.id and audit.details["form_id"] == f.id
    svc.save_manager(db, mgr, f, {"ratings": STAFF_RATINGS, "comment": "First thoughts"}, False)
    submit_manager(db, f, mgr, rating=4)
    m = db.query(ReviewFormVersion).filter_by(form_id=f.id, part="manager").order_by(ReviewFormVersion.number).all()
    assert [(v.number, v.action, v.by_id) for v in m] == [(1, "draft", mgr.id), (2, "submitted", mgr.id)]
    assert m[1].data["proposed_rating"] == 4 and m[1].data["comment"] == "A steady, careful year of work."
    # who sees which part
    assert svc.version_parts(db, hr, f) == ["self", "manager"]
    assert svc.version_parts(db, ravi, f) == ["self"] and svc.version_parts(db, mgr, f) == ["manager"]
    assert svc.version_parts(db, boss, f) == []
    assert set(svc.versions(db, hr, f)["parts"]) == {"self", "manager"}
    assert list(svc.versions(db, ravi, f)["parts"]) == ["self"]
    with pytest.raises(HTTPException) as e:
        svc.compare_versions(db, ravi, f, "manager", 1, 2)
    assert e.value.status_code == 403
    with pytest.raises(HTTPException) as e:
        svc.compare_versions(db, hr, f, "manager", 1, 9)
    assert e.value.status_code == 404
    cmp = svc.compare_versions(db, hr, f, "manager", 1, 2)
    changed = {x["key"]: x for x in cmp["fields"] if x["changed"]}
    assert changed["comment"]["a"] == "First thoughts" and changed["proposed_rating"]["b"] == 4
    assert changed["comment"]["label"] == "Comment" and "ratings.quality" not in changed
    assert next(x for x in cmp["fields"] if x["key"] == "ratings.quality")["label"] == "Quality of work"
    assert cmp["a"]["by"]["name"] == "Mgr" and cmp["changed"] == len(changed)
    mine = svc.compare_versions(db, ravi, f, "self", 2, 3)
    assert any(x["key"] == "answers.achievements" and x["changed"] for x in mine["fields"])


# ─────────────────────────────────────────────────────────────── the endpoints

def test_the_endpoints(db, sent):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.core.database import get_db
    from app.core.dependencies import get_current_user
    from app.routers import performance as router
    hr, boss, mgr, ravi = team(db)
    head_of(db, ravi)
    who = {"user": hr}
    api = FastAPI()
    api.include_router(router.router, prefix="/api")
    api.dependency_overrides[get_db] = lambda: db
    api.dependency_overrides[get_current_user] = lambda: who["user"]
    client = TestClient(api)
    as_ = lambda u: who.update(user=u)  # noqa: E731
    meta = client.get("/api/performance/meta").json()
    assert meta["max_stages"] == 3 and meta["stage_who"]["department_head"] == "Department head"
    staff = next(t for t in client.get("/api/performance/templates").json() if t["kind"] == "staff")
    body = {k: staff[k] for k in ("name", "kind", "competencies", "questions", "goals_weight", "self_review",
                                  "peer_feedback")}
    r = client.put(f"/api/performance/templates/{staff['id']}", json={**body, "stages": [{"name": "X", "who": "hr"}]})
    assert r.status_code == 422 and r.json()["detail"][0]["loc"] == ["body", "stages.0.name"]
    r = client.put(f"/api/performance/templates/{staff['id']}",
                   json={**body, "stages": [{"name": "Skip Level", "who": "skip_manager"}]})
    assert r.status_code == 200 and r.json()["stages"][0]["key"] == "skip_level"
    c = cycle(db, hr, template_id=staff["id"])
    f = form_of(db, c, ravi)
    as_(ravi)
    r = client.put(f"/api/performance/forms/{f.id}/self", json={"ratings": STAFF_RATINGS, "submit": True})
    assert r.status_code == 200
    as_(mgr)
    r = client.put(f"/api/performance/forms/{f.id}/manager", json={
        "ratings": STAFF_RATINGS, "comment": "A steady, careful year.", "proposed_rating": 3, "potential": "medium",
        "submit": True})
    assert r.status_code == 200 and r.json()["status"] == "approval"
    assert client.post(f"/api/performance/forms/{f.id}/approve", json={}).status_code == 403
    as_(boss)
    r = client.post(f"/api/performance/forms/{f.id}/return", json={})
    assert r.status_code == 422 and r.json()["detail"][0]["loc"] == ["body", "note"]
    r = client.post(f"/api/performance/forms/{f.id}/return", json={"note": "Add the March numbers"})
    assert r.status_code == 200 and r.json()["status"] == "manager"
    as_(mgr)
    client.put(f"/api/performance/forms/{f.id}/manager", json={
        "ratings": STAFF_RATINGS, "comment": "A steady, careful year with March.", "proposed_rating": 3,
        "potential": "medium", "submit": True})
    as_(boss)
    r = client.post(f"/api/performance/forms/{f.id}/approve")
    assert r.status_code == 200 and r.json()["status"] == "ready" and r.json()["approval"]["round"] == 2
    as_(hr)
    v = client.get(f"/api/performance/forms/{f.id}/versions").json()["parts"]
    assert [x["action"] for x in v["manager"]] == ["submitted", "returned", "submitted"]
    cmp = client.get(f"/api/performance/forms/{f.id}/versions/compare", params={"part": "manager", "a": 1, "b": 3})
    assert cmp.status_code == 200 and any(x["key"] == "comment" and x["changed"] for x in cmp.json()["fields"])
    assert client.get(f"/api/performance/forms/{f.id}/versions/compare",
                      params={"part": "boss", "a": 1, "b": 3}).status_code == 422
    as_(ravi)
    assert list(client.get(f"/api/performance/forms/{f.id}/versions").json()["parts"]) == ["self"]
    assert client.get(f"/api/performance/forms/{f.id}").json()["approval"] is None


def test_their_own_self_review_versions_are_in_my_data(db, sent):
    from app.services import privacy
    hr, boss, mgr, ravi = team(db)
    f = form_of(db, cycle(db, hr), ravi)
    svc.save_self(db, ravi, f, {"ratings": {"quality": 2}}, False)
    svc.save_manager(db, mgr, f, {"ratings": STAFF_RATINGS, "comment": "First thoughts"}, False)
    data, _files = privacy.my_data_sections(db, ravi)
    perf = data["performance.json"]
    assert [v["part"] for v in perf["self_review_versions"]] == ["self"]            # not the manager's drafts
