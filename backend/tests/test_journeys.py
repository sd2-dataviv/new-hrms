"""Phase 11 A: the journeys engine.

    pytest tests/test_journeys.py -v
"""
from datetime import date, timedelta

import pytest
from fastapi import HTTPException

from app.models.journey import Journey, JourneyOwner, JourneyStep, JourneyTask, JourneyTemplate
from app.models.location import Location
from app.models.notification import Notification
from app.models.shopfloor import PPEIssue
from app.models.workflow import AutomationRule, AutomationRun
from app.services import inbox, journeys, webhooks
from test_punches import db, make_employee  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit
TODAY = date.today()


def people(db):
    hr = make_employee(db, "Hr", role="admin")
    boss = make_employee(db, "Boss", role="manager")
    it_pune, it_all = make_employee(db, "ItPune"), make_employee(db, "ItAll")
    pune = Location(name="Pune", timezone="Asia/Kolkata")
    db.add(pune)
    db.commit()
    ravi = make_employee(db, "Ravi", manager=boss)
    ravi.pay_basis, ravi.location_id = "daily", pune.id
    db.add_all([JourneyOwner(owner="it", location_id=pune.id, person_id=it_pune.id),
                JourneyOwner(owner="it", location_id=None, person_id=it_all.id)])
    db.commit()
    return hr, boss, it_pune, it_all, ravi


def template(db, *steps, name="T", conditions=None):
    t = JourneyTemplate(kind="onboarding", name=name, conditions=conditions or {})
    t.steps = [JourneyStep(sort=i, **s) for i, s in enumerate(steps)]
    db.add(t)
    db.commit()
    return t


def step(title, owner="hr", offset=0, type_="checklist", required=True, **config):
    return {"title": title, "owner": owner, "offset_days": offset, "type": type_, "required": required, "config": config}


def test_the_best_fitting_starter_template_is_picked(db):
    hr, boss, *_, ravi = people(db)
    assert journeys.pick_template(db, "onboarding", ravi).name == "India factory worker"     # daily-paid
    staff = make_employee(db, "Asha")
    assert journeys.pick_template(db, "onboarding", staff).name == "India staff"             # monthly: the catch-all
    temp = make_employee(db, "Temp")
    temp.employment_type, temp.pay_basis = "contract", "daily"
    assert journeys.pick_template(db, "onboarding", temp).name == "Contractor"
    journeys.seed_defaults(db)                                                                 # only once
    assert db.query(JourneyTemplate).count() == 4
    assert journeys.pick_template(db, "exit", ravi) is None


def test_a_journey_has_dated_tasks_for_the_right_people(db):
    hr, boss, it_pune, it_all, ravi = people(db)
    other = make_employee(db, "Other")                                         # no site: the company-wide IT
    t = template(db, step("Accounts", "it", -7), step("Buddy", "manager", -3), step("Accept rules", "employee", 0,
                 "acknowledge"), step("Check IDs", "hr", 0), step("Week one", "buddy", 7))
    anchor = TODAY + timedelta(days=10)
    j = journeys.start(db, "onboarding", ravi, anchor, t)
    got = {x.title: (x.due_date, x.assignee_id) for x in j.tasks}
    assert got == {"Accounts": (anchor - timedelta(days=7), it_pune.id), "Buddy": (anchor - timedelta(days=3), boss.id),
                   "Accept rules": (anchor, ravi.id), "Check IDs": (anchor, None), "Week one": (anchor + timedelta(days=7), boss.id)}
    assert journeys.start(db, "onboarding", other, anchor, t).tasks[0].assignee_id == it_all.id
    with pytest.raises(HTTPException) as e:
        journeys.start(db, "onboarding", ravi, anchor, t)                       # one active per kind
    assert e.value.status_code == 409

    journeys.reschedule(db, j, anchor + timedelta(days=2))
    assert j.tasks[0].due_date == anchor - timedelta(days=5)


def test_each_step_type_checks_what_it_needs(db):
    hr, boss, it_pune, _, ravi = people(db)
    t = template(db, step("Tick", "manager"), step("PPE", "hr", 0, "issue_ppe", items=[{"item": "Safety shoes"},
                 {"item": "Helmet", "quantity": 2}]), step("Laptop", "it", 0, "issue_asset"),
                 step("Rules", "employee", 0, "acknowledge", text="I accept"), step("Permit", "hr", 0, "upload"))
    j = journeys.start(db, "onboarding", ravi, TODAY, t)
    tick, ppe, laptop, rules, permit = j.tasks
    with pytest.raises(HTTPException) as e:
        journeys.complete(db, tick, it_pune)                                     # not theirs
    assert e.value.status_code == 403
    journeys.complete(db, tick, boss, note="Buddy: Gopal")
    assert tick.status == "done" and tick.done_by == boss.id
    with pytest.raises(HTTPException):
        journeys.complete(db, tick, boss)                                        # already done

    journeys.complete(db, ppe, hr, values={"sizes": {"Safety shoes": "9"}})
    rows = {(r.item, r.size, r.quantity) for r in db.query(PPEIssue).filter_by(employee_id=ravi.id)}
    assert rows == {("Safety shoes", "9", 1), ("Helmet", None, 2)}
    with pytest.raises(HTTPException) as e:
        journeys.complete(db, laptop, it_pune)
    assert e.value.status_code == 422
    journeys.complete(db, laptop, it_pune, values={"asset_tag": "LT-0042"})
    assert laptop.evidence == {"asset_tag": "LT-0042"}
    with pytest.raises(HTTPException):
        journeys.complete(db, rules, hr)                                         # only Ravi accepts
    journeys.complete(db, rules, ravi)
    assert rules.evidence["accepted"]["text"] == "I accept"
    with pytest.raises(HTTPException) as e:
        journeys.complete(db, permit, hr)
    assert e.value.status_code == 409                                            # upload the file first
    assert j.status == "active"


def test_skipping_and_finishing(db):
    hr, boss, *_, ravi = people(db)
    t = template(db, step("Must", "manager"), step("Nice", "manager", required=False))
    j = journeys.start(db, "onboarding", ravi, TODAY, t)
    must, nice = j.tasks
    with pytest.raises(HTTPException) as e:
        journeys.skip(db, must, boss, "No time")
    assert e.value.status_code == 403                                            # required: HR only
    with pytest.raises(HTTPException) as e:
        journeys.skip(db, nice, boss, "  ")
    assert e.value.status_code == 422
    journeys.skip(db, nice, boss, "Not needed at this site")
    journeys.complete(db, must, boss)
    assert j.status == "completed" and j.completed_at is not None
    journeys.reopen(db, must)
    assert j.status == "active" and must.status == "open"


def test_the_daily_job_runs_auto_steps_reminds_and_escalates_once(db):
    hr, boss, it_pune, _, ravi = people(db)
    t = template(db, step("Tell IT", "it", -1, "webhook"), step("Welcome", "hr", 0, "whatsapp", message="hi"),
                 step("Today", "manager", 0), step("Late", "it", -2), step("Later", "hr", 5))
    j = journeys.start(db, "onboarding", ravi, TODAY, t)
    by = {x.title: x for x in j.tasks}
    assert by["Late"].due_date == TODAY and by["Tell IT"].due_date == TODAY   # never late on the day it starts
    by["Late"].due_date = TODAY - timedelta(days=2)                           # two days pass with it open
    db.commit()
    out = journeys.run_daily(db, TODAY)
    assert out == {"auto": 2, "reminders": 1, "escalations": 1}
    by = {x.title: x for x in j.tasks}
    assert by["Tell IT"].status == "done" and "webhook" in by["Tell IT"].evidence["auto"]
    assert "not sent" in by["Welcome"].evidence["auto"]                         # Ravi has not opted in
    assert {n.employee_id for n in db.query(Notification).filter_by(title="Task due today")} == {boss.id}
    late = {n.employee_id for n in db.query(Notification).filter_by(title="Overdue task")}
    assert late == {it_pune.id, hr.id}
    assert journeys.run_daily(db, TODAY) == {"auto": 0, "reminders": 0, "escalations": 0}
    assert by["Later"].reminded == 0


def test_tasks_in_the_inbox(db):
    hr, boss, *_, ravi = people(db)
    t = template(db, step("Buddy", "manager", 0), step("Laptop", "manager", 1, "issue_asset"),
                 step("Far away", "manager", 30), step("HR queue", "hr", 0))
    journeys.start(db, "onboarding", ravi, TODAY, t)
    mine = [i for i in inbox.items_for(db, boss) if i["kind"] == "journey_task"]
    assert [i["title"] for i in mine] == ["Buddy: Ravi", "Laptop: Ravi"]                    # not the one in 30 days
    assert mine[0]["actions"][0]["path"].endswith("/done") and mine[1]["actions"] == []   # an asset needs the form
    assert [i["title"] for i in inbox.items_for(db, hr) if i["kind"] == "journey_task"] == ["HR queue: Ravi"]


def test_an_automation_starts_a_journey(db):
    hr, boss, *_, ravi = people(db)
    t = template(db, step("Buddy", "manager", 0), name="Plant joiners")
    db.add(AutomationRule(name="Onboard", event="employee.created", conditions=[],
                          actions=[{"type": "start_journey", "to": "hr", "title": "x", "template_id": t.id}]))
    db.commit()
    webhooks.emit(db, "employee.created", {"employee_id": ravi.id, "name": "Ravi"})
    j = db.query(Journey).filter_by(employee_id=ravi.id).one()
    assert j.template_name == "Plant joiners" and j.tasks[0].assignee_id == boss.id
    webhooks.emit(db, "employee.created", {"employee_id": ravi.id, "name": "Ravi"})       # already has one
    runs = [r.ok for r in db.query(AutomationRun).order_by(AutomationRun.id)]
    assert runs == [True, False] and db.query(JourneyTask).count() == 1
