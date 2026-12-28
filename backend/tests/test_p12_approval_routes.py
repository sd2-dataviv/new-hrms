"""§78 A: approval routes (criteria 1-10 of docs/requirements/sop-leftovers-p12.md). In-process, on
test_timesheets' fixtures (the site's clock at 18 Nov 2026; Boss manages Alice).

    pytest tests/test_p12_approval_routes.py -v
"""
from datetime import date, datetime, timedelta
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app.models.approval_route import ApprovalFlow
from app.models.audit_log import AuditLog
from app.models.department import Department
from app.models.leave import LeaveBalance, LeaveRequest
from app.models.location import Location
from app.models.notification import Notification
from app.models.org import LegalEntity, OvertimeApproval
from app.models.workflow import ApprovalDelegation, ApprovalReminder
from app.routers import corrections as corr
from app.routers import leaves as L
from app.routers import overtime as OT
from app.routers import workflow as W
from app.schemas.leave import DecisionIn, LeaveRequestCreate
from app.services import approval_routes as AR
from app.services import expenses as X
from app.services import inbox, wa_selfservice, workflow
from test_timesheets import MON, admin, alice, boss, clock, day_log, db, emp, no_llm  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit
NAMES = {"manager": "Reporting Manager", "skip_manager": "Skip-level Manager", "department_head": "Department Head",
         "hr": "HR", "finance": "Finance", "people": "Plant Head"}


@pytest.fixture
def org(db, admin, boss, alice, monkeypatch):
    monkeypatch.setattr(X, "_whatsapp", lambda db, e, text: None)        # never a real message
    head = emp(db, "Head", role="manager")
    other = emp(db, "Other", role="manager")
    cover = emp(db, "Cover", role="manager")
    hr2 = emp(db, "Hrtwo", role="admin")
    ops = Department(name="Ops", head_id=head.id)
    db.add(ops)
    db.commit()
    alice.department_id, alice.department = ops.id, "Ops"
    db.commit()
    return SimpleNamespace(hr=admin, hr2=hr2, boss=boss, alice=alice, head=head, other=other, cover=cover, ops=ops)


def step(who, people=()):
    return {"name": NAMES[who], "who": who, "people": list(people)}


def route(db, by, kind="leave", steps=("manager", "department_head", "hr"), conditions=(), **kw):
    body = W.RouteIn(kind=kind, name=kw.pop("name", f"Route for {kind}"), conditions=list(conditions),
                     steps=[s if isinstance(s, dict) else step(s) for s in steps], **kw)
    return W.add_route(body, request=None, db=db, current_user=by)


LONG = [{"field": "days", "op": "gt", "value": 3}]


def monday():
    d = date.today() + timedelta(days=1)
    while d.weekday() != 0:
        d += timedelta(days=1)
    return d


def ask(db, who, days=5, kind="casual", start=None, **kw):
    start = start or monday()
    return L.request_leave(LeaveRequestCreate(leave_type=kind, start_date=start, end_date=start + timedelta(days=days - 1),
                                              reason="Family function", **kw), request=None, db=db, current_user=who)


def approve(db, req, by, note=None):
    return L.approve_leave(req.id, request=None, payload=DecisionIn(note=note), db=db, current_user=by)


def reject(db, req, by, note=None):
    return L.reject_leave(req.id, request=None, payload=DecisionIn(note=note), db=db, current_user=by)


def refused(fn, *a, **kw) -> HTTPException:
    with pytest.raises(HTTPException) as err:
        fn(*a, **kw)
    return err.value


def flow(db, kind, item_id) -> ApprovalFlow:
    return db.query(ApprovalFlow).filter_by(kind=kind, item_id=item_id).one()


def told(db, who, title) -> list[Notification]:
    return db.query(Notification).filter_by(employee_id=who.id, title=title).all()


def in_inbox(db, who, kind, item_id) -> bool:
    return any(i["kind"] == kind and i["id"] == item_id for i in inbox.items_for(db, who))


def used(db, who, year) -> float:
    return db.query(LeaveBalance).filter_by(employee_id=who.id, leave_type="casual", year=year).one().used_days


# ── 1. no route: today's steps ───────────────────────────────────────────────

def test_no_route_keeps_todays_steps(db, org):
    route(db, org.hr, kind="overtime", steps=["hr"])                       # another kind
    route(db, org.hr, steps=["hr"], conditions=LONG, active=False)         # switched off
    req = ask(db, org.alice)
    assert req.status == "pending" and db.query(ApprovalFlow).count() == 0
    assert len(told(db, org.boss, "Leave request awaiting approval")) == 1
    assert approve(db, req, org.boss).status == "pending_hr"               # the built-in second level: 5 days > 3
    assert approve(db, req, org.hr).status == "approved" and used(db, org.alice, req.start_date.year) == 5
    assert in_inbox(db, org.boss, "leave", ask(db, org.alice, days=1, start=monday() + timedelta(days=7)).id)


# ── 2. a three-step route ────────────────────────────────────────────────────

def test_a_long_leave_goes_manager_then_department_head_then_hr(db, org):
    route(db, org.hr, name="Long Leave", conditions=LONG)
    req = ask(db, org.alice)
    f = flow(db, "leave", req.id)
    assert (req.status, f.step, f.route_name, [s["who"] for s in f.steps]) == (
        "pending", 1, "Long Leave", ["manager", "department_head", "hr"])
    assert told(db, org.boss, "Leave request awaiting approval") and not told(db, org.head, "Leave awaiting approval")

    assert approve(db, req, org.boss).status == "pending" and f.step == 2
    assert told(db, org.head, "Leave awaiting approval")                    # the next step is told
    assert told(db, org.alice, "Leave: step 1 approved")
    assert used(db, org.alice, req.start_date.year) == 0

    assert approve(db, req, org.head).status == "pending_hr" and f.step == 3    # an HR step: waiting for HR
    assert told(db, org.hr, "Leave awaiting approval") and told(db, org.hr2, "Leave awaiting approval")
    done = approve(db, req, org.hr2)
    assert done.status == "approved" and done.approved_by == org.hr2.id and f.status == "approved"
    assert used(db, org.alice, req.start_date.year) == 5                     # the balance used, as today
    assert told(db, org.alice, "Leave approved")
    assert [(h["step"], h["by"], h["as"], h["action"]) for h in f.history] == [
        (1, org.boss.id, "approver", "approved"), (2, org.head.id, "approver", "approved"),
        (3, org.hr2.id, "approver", "approved")]
    steps = {a.action for a in db.query(AuditLog).filter(AuditLog.action.like("approval_step_%"))}
    assert steps == {"approval_step_approved"}
    assert ask(db, org.alice, days=2, start=monday() + timedelta(days=14)).status == "pending"   # 2 days: no route
    assert db.query(ApprovalFlow).count() == 1


# ── 3. only the current step's approvers; HR may step in ─────────────────────

def test_wrong_approvers_and_the_requester_are_refused_every_way(db, org):
    route(db, org.hr, conditions=LONG)
    req = ask(db, org.alice)
    for who in (org.head, org.other, org.alice):                            # not this step's / their own
        assert refused(approve, db, req, who).status_code == 403
        assert refused(reject, db, req, who, "No").status_code == 403
    assert "Not your step" in refused(approve, db, req, org.head).detail
    f = flow(db, "leave", req.id)
    assert (req.status, f.step, f.history) == ("pending", 1, [])
    # WhatsApp: a routed leave is not offered, and deciding it by id is refused
    assert req not in wa_selfservice._pending_for(db, org.boss)
    out = wa_selfservice._decide(db, org.boss, "en", req.id, True)
    assert "Nothing" in out["text"] and req.status == "pending" and f.step == 1
    # the Inbox: only the current step's approver
    assert in_inbox(db, org.boss, "leave", req.id) and not in_inbox(db, org.head, "leave", req.id)
    # HR covering Alice steps in on the current step only, and the history says so
    assert approve(db, req, org.hr).status == "pending" and f.step == 2
    assert f.history[-1]["as"] == "stepped_in" and f.history[-1]["by"] == org.hr.id
    assert refused(approve, db, req, org.boss).status_code == 403          # the manager's step is done


def test_hr_never_decides_their_own_routed_request(db, org):
    route(db, org.hr, steps=["hr"], conditions=[])
    req = ask(db, org.hr2, days=1)
    assert refused(approve, db, req, org.hr2).status_code == 403            # another HR person decides it
    assert approve(db, req, org.hr).status == "approved"


# ── 4. a rejection ends it ───────────────────────────────────────────────────

def test_a_rejection_at_any_step_ends_the_route(db, org):
    route(db, org.hr, conditions=LONG)
    req = ask(db, org.alice)
    approve(db, req, org.boss)
    out = reject(db, req, org.head, "Two of the team are off that week")
    f = flow(db, "leave", req.id)
    assert out.status == "rejected" and out.decision_note == "Two of the team are off that week"
    assert f.status == "rejected" and f.history[-1]["action"] == "rejected"
    assert told(db, org.alice, "Leave rejected")
    assert not told(db, org.hr, "Leave awaiting approval")                  # no later step is asked
    assert refused(approve, db, req, org.hr).status_code == 400
    assert not in_inbox(db, org.hr, "leave", req.id)


# ── 5. route changes don't touch requests on their way ───────────────────────

def test_a_changed_or_switched_off_route_keeps_the_steps_already_started(db, org):
    r = route(db, org.hr, conditions=LONG)
    req = ask(db, org.alice)
    W.update_route(r["id"], W.RouteUpdate(steps=[step("hr")], name="HR Only"), request=None, db=db,
                   current_user=org.hr)
    W.update_route(r["id"], W.RouteUpdate(active=False), request=None, db=db, current_user=org.hr)
    f = flow(db, "leave", req.id)
    assert len(f.steps) == 3 and f.route_name == "Route for leave"
    assert approve(db, req, org.boss).status == "pending" and f.step == 2
    later = ask(db, org.alice, start=monday() + timedelta(days=14))
    assert db.query(ApprovalFlow).filter_by(item_id=later.id).count() == 0   # off: the built-in steps
    assert {a.action for a in db.query(AuditLog).filter(AuditLog.action.like("approval_route_%"))} == {
        "approval_route_added", "approval_route_changed"}


# ── 6. a step that finds nobody goes to HR ───────────────────────────────────

def test_a_step_with_nobody_or_only_the_requester_goes_to_hr(db, org):
    hr_ids = sorted([org.hr.id, org.hr2.id])
    loner = emp(db, "Loner")                                                # no manager, no department
    for who in ("manager", "skip_manager", "department_head"):
        assert AR.resolve(db, "leave", step(who), loner) == (hr_ids, True)
    assert AR.resolve(db, "leave", step("department_head"), org.alice) == ([org.head.id], False)
    org.head.department_id = org.ops.id                                     # the head asks: only themself
    db.commit()
    assert AR.resolve(db, "leave", step("department_head"), org.head) == (hr_ids, True)
    gone = emp(db, "Gone", role="manager")
    s = step("people", [gone.id])
    gone.is_active = False
    db.commit()
    assert AR.resolve(db, "leave", s, org.alice) == (hr_ids, True)          # the named person has left
    org.ops.head_id = None
    db.commit()
    route(db, org.hr, steps=["department_head"], conditions=[])
    req = ask(db, org.alice, days=1)
    assert told(db, org.hr, "Leave request awaiting approval")              # HR is asked instead
    assert approve(db, req, org.hr2).status == "approved"


# ── 7. Inbox and reminders per step ──────────────────────────────────────────

def test_the_inbox_and_the_reminders_follow_the_current_step(db, org):
    db.add(ApprovalDelegation(delegator_id=org.boss.id, delegate_id=org.cover.id, start_date=date.today(),
                              end_date=date.today() + timedelta(days=9)))
    db.commit()
    route(db, org.hr, conditions=LONG)
    req = ask(db, org.alice)
    item = next(i for i in inbox.items_for(db, org.boss) if i["kind"] == "leave" and i["id"] == req.id)
    assert "step 1 of 3: Reporting Manager" in item["subtitle"] and item["actions"][0]["path"] == f"/api/leaves/{req.id}/approve"
    assert [i["id"] for i in inbox.items_for(db, org.boss) if i["kind"] == "leave"] == [req.id]      # listed once
    assert in_inbox(db, org.cover, "leave", req.id)                         # the manager's stand-in
    assert not in_inbox(db, org.head, "leave", req.id) and not in_inbox(db, org.hr, "leave", req.id)

    f = flow(db, "leave", req.id)
    assert workflow.run_sla(db, f.since + timedelta(hours=25)) == {"reminders": 1, "escalations": 0}
    assert {n.employee_id for n in db.query(Notification).filter_by(title="Waiting for your approval")} == {
        org.boss.id, org.cover.id}
    assert workflow.run_sla(db, f.since + timedelta(hours=49)) == {"reminders": 0, "escalations": 1}
    assert {n.employee_id for n in db.query(Notification).filter_by(title="Overdue approval")} == {org.hr.id, org.hr2.id}
    assert {r.level for r in db.query(ApprovalReminder).filter_by(kind="leave", item_id=req.id)} == {11, 12}

    approve(db, req, org.cover)                                             # the stand-in decides the step
    assert f.step == 2 and in_inbox(db, org.head, "leave", req.id) and not in_inbox(db, org.boss, "leave", req.id)
    assert workflow.run_sla(db, f.since + timedelta(hours=25))["reminders"] == 1    # the new step's own clock
    assert {r.level for r in db.query(ApprovalReminder).filter_by(kind="leave", item_id=req.id)} == {11, 12, 21}
    assert told(db, org.head, "Waiting for your approval")

    L.cancel_leave(req.id, request=None, payload=DecisionIn(), db=db, current_user=org.alice)   # withdrawn
    assert f.status == "cancelled" and not in_inbox(db, org.head, "leave", req.id)


# ── 8. Try a Request ─────────────────────────────────────────────────────────

def test_try_a_request_shows_the_route_and_its_people(db, org):
    route(db, org.hr, name="Long Leave", conditions=LONG)
    try_ = lambda facts: W.preview_route(W.PreviewIn(kind="leave", employee_id=org.alice.id, facts=facts),  # noqa: E731
                                         db=db, _=org.hr)
    out = try_({"days": 5, "leave_type": "casual"})
    assert out["route"]["name"] == "Long Leave" and out["builtin"] is None
    assert [(s["name"], [p["name"] for p in s["people"]], s["fallback"]) for s in out["steps"]] == [
        ("Reporting Manager", ["Boss"], False), ("Department Head", ["Head"], False), ("HR", ["Admin", "Hrtwo"], False)]
    short = try_({"days": 2})
    assert short["route"] is None and short["steps"] == [] and "Reporting manager" in short["builtin"]
    assert db.query(ApprovalFlow).count() == 0                              # nothing saved
    assert refused(W.preview_route, W.PreviewIn(kind="leave", employee_id=99999), db=db, _=org.hr).status_code == 404


def test_a_companys_own_routes_come_first_then_the_priority(db, org):
    ent = LegalEntity(name="Shreeji India", country="IN", currency="INR", timezone="Asia/Kolkata", payroll_pack="india")
    db.add(ent)
    db.commit()
    db.query(Location).update({"entity_id": ent.id})
    db.commit()
    route(db, org.hr, name="Everyone", steps=["hr"], priority=1)
    route(db, org.hr, name="Shreeji Late", steps=["manager"], priority=90, entity_id=ent.id)
    route(db, org.hr, name="Shreeji First", steps=["department_head"], priority=10, entity_id=ent.id)
    assert AR.preview(db, "leave", org.alice, {"days": 1})["route"]["name"] == "Shreeji First"
    out = W.list_routes(db=db, current_user=org.hr)
    assert [r["name"] for r in out["routes"]] == ["Shreeji First", "Shreeji Late", "Everyone"]
    assert out["meta"]["group_hr"] and {k["key"] for k in out["meta"]["kinds"]} == set(AR.KINDS)


# ── 9. every kind, and what the employee sees ────────────────────────────────

def test_wfh_and_short_leave_are_leave_types_on_a_route(db, org):
    route(db, org.hr, steps=["department_head"], conditions=[{"field": "leave_type", "op": "in", "value": "wfh, short"}])
    wfh = ask(db, org.alice, days=2, kind="wfh")
    assert flow(db, "leave", wfh.id).steps[0]["who"] == "department_head"
    assert refused(approve, db, wfh, org.boss).status_code == 403 and approve(db, wfh, org.head).status == "approved"
    from datetime import time
    short = ask(db, org.alice, days=1, kind="short", start=monday() + timedelta(days=21), start_time=time(10),
                end_time=time(12))
    assert flow(db, "leave", short.id).status == "open"
    assert ask(db, org.alice, days=1, start=monday() + timedelta(days=28)).id not in {
        f.item_id for f in db.query(ApprovalFlow)}                          # casual: no match


def test_overtime_on_a_route(db, org):
    route(db, org.hr, kind="overtime", steps=["manager", "hr"], conditions=[{"field": "hours", "op": "gte", "value": 3}])
    ot = OT.ask_overtime(OT.OvertimeIn(date=date(2026, 11, 20), hours=4, reason="Dispatch"), request=None, db=db,
                         current_user=org.alice)
    decide = lambda by, ok=True: (OT.approve_overtime if ok else OT.reject_overtime)(  # noqa: E731
        ot["id"], request=None, payload=OT.DecisionIn(), db=db, current_user=by)
    assert refused(decide, org.head).status_code == 403
    assert decide(org.boss)["status"] == "pending" and flow(db, "overtime", ot["id"]).step == 2
    assert in_inbox(db, org.hr, "overtime", ot["id"]) and not in_inbox(db, org.boss, "overtime", ot["id"])
    assert decide(org.hr)["status"] == "approved"
    small = OT.ask_overtime(OT.OvertimeIn(date=date(2026, 11, 21), hours=1, reason="Dispatch"), request=None, db=db,
                            current_user=org.alice)
    assert db.query(ApprovalFlow).filter_by(kind="overtime", item_id=small["id"]).count() == 0    # 1 h: no match
    asked = OT.ask_overtime(OT.OvertimeIn(date=date(2026, 11, 23), hours=5, reason="Audit"), request=None, db=db,
                            current_user=org.alice)
    OT.cancel_overtime(asked["id"], request=None, db=db, current_user=org.alice)
    assert flow(db, "overtime", asked["id"]).status == "cancelled"
    assert db.get(OvertimeApproval, asked["id"]).status == "cancelled"


def test_a_correction_on_a_route_to_named_people(db, org):
    route(db, org.hr, kind="correction", steps=[step("people", [org.other.id])])
    day_log(db, org.alice, MON, login="10:40")
    c = corr.request_correction(corr.CorrectionIn(date=MON, login_time="10:05", logout_time="19:00", reason="Reader was down"),
                                request=None, db=db, current_user=org.alice)
    assert told(db, org.other, "Attendance correction awaiting approval") and not told(
        db, org.boss, "Attendance correction awaiting approval")
    go = lambda by: corr.approve_correction(c["id"], payload=corr.DecisionIn(), request=None, db=db,  # noqa: E731
                                            current_user=by)
    assert refused(go, org.boss).status_code == 403                          # the manager is not on this route
    assert go(org.other)["status"] == "approved"
    assert flow(db, "correction", c["id"]).status == "approved"


def test_an_expense_claim_on_a_route_and_what_the_employee_sees(db, org):
    route(db, org.hr, kind="expense", steps=["department_head", "finance"],
          conditions=[{"field": "amount", "op": "gte", "value": 300}, {"field": "category", "op": "eq", "value": "food"}])
    c = X.create_claim(db, org.alice, "Client visit")
    X.add_line(db, c, {"date": date(2026, 11, 16), "category": "food", "description": "Client lunch", "amount": 400})
    X.submit(db, c, org.alice)
    assert c.status == "submitted" and flow(db, "expense", c.id).steps[0]["who"] == "department_head"
    seen = W.list_flows(kind="expense", ids=str(c.id), db=db, current_user=org.alice)[str(c.id)]
    assert (seen["step"], seen["steps_count"], seen["current_name"]) == (1, 2, "Department Head")   # Step 1 of 2
    assert W.list_flows(kind="expense", ids=str(c.id), db=db, current_user=org.other) == {}         # not theirs
    view = X.claim_view(db, c, org.head)
    assert view["can"]["manager_decide"] and view["route"]["can_decide"]
    assert not X.claim_view(db, c, org.boss)["can"]["manager_decide"]
    assert refused(X.manager_decide, db, c, org.boss, True, None).status_code == 403
    assert any(i["kind"] == "expense" and i["id"] == c.id for i in inbox.items_for(db, org.head))
    X.manager_decide(db, c, org.head, True, "OK")
    assert c.status == "pending_hr" and flow(db, "expense", c.id).step == 2   # Finance: with HR
    X.hr_decide(db, c, org.hr, True, None)
    assert (c.status, c.approved_total, c.payable) == ("approved", 400, 400)
    assert flow(db, "expense", c.id).status == "approved"


def test_a_claim_sent_back_on_its_route_and_sent_again_starts_over(db, org):
    route(db, org.hr, kind="expense", steps=["department_head", "hr"])
    c = X.create_claim(db, org.alice, "Taxi")
    X.add_line(db, c, {"date": date(2026, 11, 16), "category": "local_conveyance", "description": "Auto", "amount": 200})
    X.submit(db, c, org.alice)
    assert refused(X.manager_decide, db, c, org.head, False, "").status_code == 422   # a reason is needed
    X.manager_decide(db, c, org.head, False, "Attach the bill")
    assert c.status == "rejected" and c.manager_note == "Attach the bill" and flow(db, "expense", c.id).status == "rejected"
    X.reopen(db, c, org.alice)
    X.submit(db, c, org.alice)
    f = flow(db, "expense", c.id)
    assert (f.status, f.step, f.history) == ("open", 1, [])
    X.cancel(db, c, org.alice)
    assert f.status == "cancelled"


# ── the designer's checks ────────────────────────────────────────────────────

def test_routes_are_checked_and_only_group_hr_sets_one_for_every_company(db, org):
    def bad(**kw) -> dict:
        e = refused(route, db, org.hr, **kw)
        assert e.status_code == 422
        return e.detail[0]
    assert bad(steps=[])["loc"] == ["body", "steps"]
    assert bad(steps=[{"name": "Plant Head", "who": "people", "people": []}])["loc"][-1] == "people"
    assert bad(steps=[{"name": "Plant Head", "who": "people", "people": [org.alice.id]}])["loc"][-1] == "people"
    assert bad(steps=[{"name": "X", "who": "hr"}])["loc"][-1] == "name"
    assert bad(conditions=[{"field": "salary", "op": "gt", "value": 1}])["loc"][-2:] == [0, "field"]
    assert bad(conditions=[{"field": "days", "op": "gt", "value": "many"}])["loc"][-1] == "value"
    assert bad(conditions=[{"field": "leave_type", "op": "gt", "value": "sick"}])["loc"][-1] == "op"
    from app.models.org import HRScope
    ent = LegalEntity(name="Shreeji UAE", country="AE", currency="AED", timezone="Asia/Dubai", payroll_pack="uae")
    db.add(ent)
    db.commit()
    db.add(HRScope(employee_id=org.hr2.id, entity_id=ent.id))
    db.commit()
    assert bad_by(db, org.hr2)["loc"][-1] == "entity_id"                     # a scoped HR Head: their company
    r = route(db, org.hr2, entity_id=ent.id)
    assert r["entity_id"] == ent.id
    everyone = route(db, org.hr)
    assert refused(W.update_route, everyone["id"], W.RouteUpdate(active=False), request=None, db=db,
                   current_user=org.hr2).status_code == 403
    W.delete_route(r["id"], request=None, db=db, current_user=org.hr)
    assert [x["id"] for x in W.list_routes(db=db, current_user=org.hr)["routes"]] == [everyone["id"]]


def bad_by(db, who) -> dict:
    e = refused(route, db, who)
    assert e.status_code == 422
    return e.detail[0]


def test_only_hr_designs_routes_and_only_a_requests_viewers_see_its_steps(db, org):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.core import errors
    from app.core.database import get_db
    from app.core.dependencies import get_current_user
    from app.core.rate_limit import limiter
    api = FastAPI()
    api.include_router(W.router, prefix="/api")
    api.state.limiter = limiter
    errors.install(api)
    api.dependency_overrides[get_db] = lambda: db
    who = {"user": org.alice}
    api.dependency_overrides[get_current_user] = lambda: who["user"]
    client = TestClient(api)
    body = {"kind": "leave", "name": "Long Leave", "conditions": LONG,
            "steps": [step("manager"), step("department_head"), step("hr")]}
    assert client.get("/api/workflow/routes").status_code == 403                # an employee designs nothing
    assert client.post("/api/workflow/routes", json=body).status_code == 403
    who["user"] = org.boss
    assert client.post("/api/workflow/routes/preview", json={"kind": "leave", "employee_id": org.alice.id}).status_code == 403
    who["user"] = org.hr
    made = client.post("/api/workflow/routes", json=body)
    assert made.status_code == 201 and made.json()["steps"][1]["who"] == "department_head"
    assert [r["name"] for r in client.get("/api/workflow/routes").json()["routes"]] == ["Long Leave"]
    assert client.post("/api/workflow/routes", json={**body, "steps": []}).status_code == 422
    req = ask(db, org.alice)
    for user, sees in ((org.alice, True), (org.boss, True), (org.hr, True), (org.head, False), (org.other, False)):
        who["user"] = user
        got = client.get("/api/workflow/flows", params={"kind": "leave", "ids": f"{req.id},999"})
        assert got.status_code == 200 and (str(req.id) in got.json()) is sees
        assert client.get(f"/api/workflow/flows/leave/{req.id}").status_code == (200 if sees else 404)
    who["user"] = org.alice
    mine = client.get(f"/api/workflow/flows/leave/{req.id}").json()
    assert (mine["step"], mine["steps_count"], mine["current_name"], mine["can_decide"]) == (1, 3, "Reporting Manager", False)
    who["user"] = org.boss
    assert client.get(f"/api/workflow/flows/leave/{req.id}").json()["can_decide"] is True
    assert client.get("/api/workflow/flows", params={"kind": "leave", "ids": "x"}).status_code == 422
    assert client.get("/api/workflow/flows", params={"kind": "payroll", "ids": "1"}).status_code == 422


# ── 10. approval reminders keep every kind ───────────────────────────────────

def test_approval_reminders_for_every_kind_are_kept(db, org):
    assert set(W.SlaIn.model_fields) == set(workflow.SLA_DEFAULTS)
    body = W.SlaIn(expense={"remind_hours": 10, "escalate_hours": 20}, expense_hr={"remind_hours": 5, "escalate_hours": 9},
                   travel={"remind_hours": 3, "escalate_hours": 4}, travel_hr={"remind_hours": 6, "escalate_hours": 7},
                   headcount_plan={"remind_hours": 30, "escalate_hours": 60})
    out = W.put_sla(body, request=None, db=db, current_user=org.hr)
    saved = workflow.sla_settings(db)
    assert out == saved and saved["expense"] == {"remind_hours": 10, "escalate_hours": 20}
    assert saved["travel_hr"] == {"remind_hours": 6, "escalate_hours": 7} and saved["headcount_plan"]["remind_hours"] == 30
    with pytest.raises(ValueError):
        W.SlaIn(travel={"remind_hours": 0})
