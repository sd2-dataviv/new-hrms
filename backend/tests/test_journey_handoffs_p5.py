"""Phase 5 journey work: steps by grade (acceptance 3) and the refit after a grade change; Facilities, Payroll and an
outside vendor as owners (acceptance 4, the vendor's e-mailed link); a HelpDesk ticket for a joiner before Day 1
(acceptance 6); orientation meetings (acceptance 7); the joiner's own view and evidence by role; the template's
document set.

    pytest tests/test_journey_handoffs_p5.py -v
"""
import re
from datetime import date, datetime, timedelta

import pytest
from fastapi import HTTPException
from pydantic import ValidationError
from starlette.exceptions import HTTPException as HttpError

from app.models.audit_log import AuditLog
from app.models.candidate import Candidate
from app.models.helpdesk import HelpTicket
from app.models.job import PayGrade
from app.models.journey import Journey, JourneyOwner, JourneyTask, TaskLink
from app.models.location import Location
from app.models.messaging import MessageLog
from app.models.preboarding import JoinerDocument
from app.routers import journeys as router
from app.services import calendar_feeds, helpdesk, journey_links, journeys, joiner_documents, preboarding
from test_journeys import step, template
from test_punches import db, make_employee  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit
TODAY = date.today()


def grades(db):
    out = {}
    for name in ("M2", "M3", "M4"):
        g = PayGrade(name=name, min_pay=1, mid_pay=2, max_pay=3, is_active=True)
        db.add(g)
        db.flush()
        out[name] = g.id
    db.commit()
    return out


def world(db):
    hr = make_employee(db, "Hr", role="admin")
    boss = make_employee(db, "Boss", role="manager")
    fin_pune, fin_all = make_employee(db, "FinPune"), make_employee(db, "FinAll")
    pune = Location(name="Pune", timezone="Asia/Kolkata", is_active=True)
    db.add(pune)
    db.commit()
    db.add_all([JourneyOwner(owner="finance", location_id=pune.id, person_id=fin_pune.id),
                JourneyOwner(owner="finance", location_id=None, person_id=fin_all.id),
                JourneyOwner(owner="facilities", location_id=None, person_id=fin_all.id),
                JourneyOwner(owner="vendor", location_id=pune.id, contact_name="Landlord Desk",
                             contact_email="desk@landlord.example")])
    db.commit()
    return hr, boss, fin_pune, fin_all, pune


def joiner(db, pune, boss, grade_id=None, **kw):
    c = Candidate(name="Ravi Kumar", phone="+919800000001", location_id=pune.id, designation="Sales Manager",
                  department="Sales", joining_date=TODAY + timedelta(days=20), reporting_manager_id=boss.id,
                  status="accepted", grade_id=grade_id, **kw)
    db.add(c)
    db.commit()
    return c


# ─────────────────────────────────────────────── grades (acceptance 3)

def test_a_step_for_some_grades_and_the_refit_after_a_grade_change(db):
    g = grades(db)
    hr, boss, fin_pune, fin_all, pune = world(db)
    t = template(db, step("Buddy", "manager"), step("Company card", "finance", -2, grade_ids=[g["M3"], g["M4"]]))
    m2 = joiner(db, pune, boss, g["M2"])
    j = journeys.start(db, "onboarding", m2, m2.joining_date, t)
    assert [x.title for x in j.tasks] == ["Buddy"]                                # M2: no company card
    m2.grade_id = g["M3"]
    db.commit()
    assert journeys.refit(db, j, by=hr.id) == {"added": 1, "skipped": 0}
    card = next(x for x in j.tasks if x.title == "Company card")
    assert card.assignee_id == fin_pune.id                                        # the Finance owner of the site
    m2.grade_id = g["M2"]
    db.commit()
    assert journeys.refit(db, j, by=hr.id) == {"added": 0, "skipped": 1}
    assert card.status == "skipped" and card.note == "No longer applies (grade changed)"
    assert db.query(AuditLog).filter_by(action="journey_refit").count() == 2
    nobody = joiner(db, pune, boss, None, email="x@example.test")
    nobody.phone = "+919800000002"
    db.commit()
    assert [x.title for x in journeys.start(db, "onboarding", nobody, nobody.joining_date, t).tasks] == ["Buddy"]


def test_done_steps_stay_and_templates_can_be_per_grade(db):
    g = grades(db)
    hr, boss, fin_pune, fin_all, pune = world(db)
    t = template(db, step("Company card", "finance", grade_ids=[g["M3"]]))
    c = joiner(db, pune, boss, g["M3"])
    j = journeys.start(db, "onboarding", c, c.joining_date, t)
    journeys.complete(db, j.tasks[0], hr)
    c.grade_id = g["M2"]
    db.commit()
    assert journeys.refit(db, j) == {"added": 0, "skipped": 0} and j.tasks[0].status == "done"
    f = journeys.facts(db, c)
    assert f["grade_id"] == g["M2"] and journeys.fits({"grade_id": [g["M2"]]}, f)
    assert not journeys.fits({"grade_id": [g["M3"]]}, f)
    emp = make_employee(db, "Graded")
    emp.grade_id = g["M2"]
    db.commit()
    assert [r["applies"] for r in router.preview(t.id, emp.id, None, db, hr)["steps"]] == [False]


def test_the_step_editor_keeps_rules_and_checks_the_new_step_kinds(db):
    s = router.StepIn(title="Company card", owner="finance", type="checklist", config={"grade_ids": ["7", 3]})
    assert s.config == {"grade_ids": [3, 7]}                                      # kept on a plain step
    with pytest.raises(ValidationError):
        router.StepIn(title="Pass", owner="vendor", type="upload", config={})     # a vendor's step is a tick box
    v = router.StepIn(title="Building pass", owner="vendor", config={"contact": {"name": "Desk", "email": "D@X.example"}})
    assert v.config == {"contact": {"name": "Desk", "email": "d@x.example"}}
    m = router.StepIn(title="Meet the head of HR", owner="hr", type="meeting", offset_days=0,
                      config={"time": "10:30", "minutes": 45, "place": "HR room, 2nd floor"})
    assert m.config == {"time": "10:30", "minutes": 45, "place": "HR room, 2nd floor"}
    for bad in ({"time": "25:00", "place": "Room"}, {"time": "10:00", "place": "x"}, {"time": "10:00", "minutes": 5,
                                                                                     "place": "Room"}):
        with pytest.raises(ValidationError):
            router.StepIn(title="Meeting", owner="hr", type="meeting", config=bad)
    h = router.StepIn(title="Laptop and e-mail", owner="it", type="helpdesk",
                      config={"systems": ["E-mail", " ERP ", ""], "devices": ["Laptop"], "note": "Sales CRM"})
    assert h.config == {"systems": ["E-mail", "ERP"], "devices": ["Laptop"], "note": "Sales CRM"}
    with pytest.raises(HTTPException):
        router._check_set(db, "exit", [h], None)                                  # HelpDesk: for joiners only
    with pytest.raises(HTTPException):
        router._check_set(db, "onboarding", [s], None)                            # grades that do not exist
    with pytest.raises(ValidationError):
        router.OwnerIn(owner="vendor", location_id=None)                          # a vendor needs an e-mail
    assert router.OwnerIn(owner="vendor", contact_email="a@b.example", person_id=9).person_id is None


def test_a_template_keeps_its_document_set(db):
    g = grades(db)
    items = router._check_set(db, "onboarding", [], [{"key": "police_rec", "label": "Police record", "due_days": 42,
                                                      "grade_ids": [g["M3"]]}])
    assert items[0]["grade_ids"] == [g["M3"]] and items[0]["vault_kind"] == "other"
    with pytest.raises(HTTPException):
        router._check_set(db, "exit", [], [{"key": "pan_card"}])
    t = template(db, step("Buddy", "manager"))
    t.documents = items
    db.commit()
    assert journeys.template_view(t)["documents"] == items


def test_document_items_for_some_grades(db):
    g = grades(db)
    hr, boss, fin_pune, fin_all, pune = world(db)
    c = joiner(db, pune, boss, g["M2"])
    t = template(db, step("Buddy", "manager"), name="Sales",
                 conditions={"location_id": pune.id, "pay_basis": "monthly", "employment_type": "full_time"})
    t.documents = [{"key": "pan_card", "due_days": 0}, {"key": "car_rc", "label": "Car registration", "due_days": 30,
                                                       "grade_ids": [g["M3"]]}]
    db.commit()
    assert [i["key"] for i in joiner_documents.items_for(db, c)] == ["pan_card"]
    c.grade_id = g["M3"]
    db.commit()
    assert [i["key"] for i in joiner_documents.items_for(db, c)] == ["pan_card", "car_rc"]


# ─────────────────────────────────────────────── owners and the vendor's link (acceptance 4)

def test_facilities_and_payroll_owners_per_site(db):
    hr, boss, fin_pune, fin_all, pune = world(db)
    pay = make_employee(db, "PayPerson")
    db.add(JourneyOwner(owner="payroll", location_id=pune.id, person_id=pay.id))
    db.commit()
    c = joiner(db, pune, boss)
    t = template(db, step("Desk and chair", "facilities"), step("Salary set-up", "payroll"))
    j = journeys.start(db, "onboarding", c, c.joining_date, t)
    assert [x.assignee_id for x in j.tasks] == [fin_all.id, pay.id]


def vendor_journey(db):
    hr, boss, fin_pune, fin_all, pune = world(db)
    c = joiner(db, pune, boss)
    t = template(db, step("Building pass", "vendor", -2))
    j = journeys.start(db, "onboarding", c, c.joining_date, t)
    return hr, c, j, j.tasks[0]


def token_from(db) -> str:
    log = db.query(MessageLog).filter_by(event="vendor_task").order_by(MessageLog.id.desc()).first()
    return re.search(r"/task/([\w-]+)", log.body).group(1)


def test_the_vendor_gets_a_link_once_and_marks_the_step_done(db):
    hr, c, j, task = vendor_journey(db)
    assert task.assignee_id is None                                               # HR's queue is the back-up
    out = journeys.run_daily(db)
    assert out["vendor_links"] == 1 and "vendor_links" not in journeys.run_daily(db)   # once
    log = db.query(MessageLog).filter_by(event="vendor_task").one()
    assert log.to == "desk@landlord.example" and "Building pass" in log.body
    raw = token_from(db)
    page = journey_links.page(db, raw)
    assert page["joiner"] == {"name": "Ravi Kumar", "designation": "Sales Manager", "site": "Pune",
                              "joining_date": c.joining_date.isoformat()}
    assert "phone" not in str(page) and c.phone not in str(page)
    with pytest.raises(HTTPException):
        journey_links.done(db, raw, "ok")                                         # a note of 3+ characters
    journey_links.done(db, raw, "Pass printed, collect at reception")
    db.refresh(task)
    assert task.status == "done" and task.done_by is None and task.evidence["by_vendor"] == "desk@landlord.example"
    later = journey_links.page(db, raw)
    assert later["status"] == "done" and later["done_at"] == datetime.utcnow().date().isoformat()
    with pytest.raises(HTTPException) as e:
        journey_links.done(db, raw, "Again")
    assert e.value.status_code == 409
    assert db.query(AuditLog).filter_by(action="journey_task_done_by_vendor").count() == 1
    with pytest.raises(HTTPException) as e:
        journey_links.page(db, "not-a-token")
    assert e.value.status_code == 404


def test_send_again_stops_the_old_link_and_links_expire(db):
    hr, c, j, task = vendor_journey(db)
    journey_links.send(db, task, by=hr.id)
    old = token_from(db)
    journey_links.send(db, task, by=hr.id)
    new = token_from(db)
    with pytest.raises(HTTPException) as e:
        journey_links.page(db, old)
    assert e.value.status_code == 410
    assert journey_links.page(db, new)["status"] == "open"
    link = db.query(TaskLink).filter(TaskLink.revoked_at.is_(None)).one()
    link.expires_at = datetime.utcnow() - timedelta(minutes=1)
    db.commit()
    with pytest.raises(HTTPException) as e:
        journey_links.page(db, new)
    assert e.value.status_code == 410


def test_the_vendor_gets_the_link_again_on_the_due_day(db):
    hr, c, j, task = vendor_journey(db)
    journey_links.send(db, task)
    task.due_date = TODAY
    db.commit()
    journeys.run_daily(db, TODAY)
    mails = db.query(MessageLog).filter_by(event="vendor_task").all()
    assert len(mails) == 2 and mails[1].body.startswith("Reminder:")


def test_an_unreleased_confidential_exit_mails_no_vendor(db, monkeypatch):
    from app.services import exits
    hr, c, j, task = vendor_journey(db)
    monkeypatch.setattr(exits, "hidden_journey_ids", lambda db: {j.id})
    assert journey_links.send_new(db) == 0 and db.query(MessageLog).filter_by(event="vendor_task").count() == 0


# ─────────────────────────────────────────────── a HelpDesk ticket before Day 1 (acceptance 6)

def helpdesk_journey(db):
    hr, boss, fin_pune, fin_all, pune = world(db)
    c = joiner(db, pune, boss)
    t = template(db, step("Laptop and e-mail", "it", -10, "helpdesk", systems=["E-mail", "CRM"], devices=["Laptop"]))
    j = journeys.start(db, "onboarding", c, c.joining_date, t)
    return hr, boss, c, j, j.tasks[0]


def test_the_ticket_opens_from_the_hourly_job_before_the_employee_exists(db):
    hr, boss, c, j, task = helpdesk_journey(db)
    assert not (task.evidence or {}).get("ticket_id")                             # not inside journeys.start
    out = journeys.run_daily(db)
    assert out["joiner_tickets"] == 1
    t = db.query(HelpTicket).one()
    assert t.employee_id == boss.id and t.candidate_id == c.id and t.location_id == c.location_id
    assert t.subject.startswith("Access and devices for Ravi Kumar") and "Systems: E-mail, CRM" in t.description
    assert f"Needed by: {task.due_date:%d %b %Y}" in t.description and c.phone not in t.description
    assert task.evidence["ticket_number"] == t.number
    assert "joiner_tickets" not in journeys.run_daily(db)                         # one ticket only
    it = make_employee(db, "ItDesk", role="admin")
    assert helpdesk.ticket_view(db, t, it)["joiner"]["name"] == "Ravi Kumar"     # the handler sees the joiner
    assert "joiner" not in helpdesk.ticket_view(db, t, boss)                      # the requester does not need it
    helpdesk.set_status(db, it, t, "resolved", "Laptop ready")
    db.refresh(task)
    assert task.status == "done" and task.evidence["ticket_status"] == "resolved"
    helpdesk.set_status(db, boss, t, "reopen", "No VPN yet")
    db.refresh(task)
    assert task.status == "open"


def test_postponing_and_dropping_tell_the_ticket(db):
    from app.routers import candidates as cand_router
    from app.services import hiring
    hr, boss, c, j, task = helpdesk_journey(db)
    journeys.run_daily(db)
    t = db.query(HelpTicket).one()
    hiring.postpone(db, c, c.joining_date + timedelta(days=5), "Notice period", hr)
    assert any("joining day moved" in m.body for m in t.messages)
    from starlette.requests import Request
    req = Request({"type": "http", "method": "POST", "path": "/", "headers": [], "query_string": b"",
                   "client": ("127.0.0.1", 1)})
    cand_router.drop_candidate(c.id, cand_router.ReasonIn(reason="Took another job"), req, db, hr)
    db.refresh(t)
    assert t.status == "closed" and any("not joining" in m.body for m in t.messages)


# ─────────────────────────────────────────────── orientation meetings (acceptance 7)

def test_meetings_have_a_host_a_place_a_time_and_attendance(db):
    hr, boss, fin_pune, fin_all, pune = world(db)
    head = make_employee(db, "HeadOfHr", role="admin")
    c = joiner(db, pune, boss)
    t = template(db, step("Meet the head of HR", "hr", 0, "meeting", time="10:30", minutes=45, place="HR room",
                          host_id=head.id), step("Meet your manager", "manager", 1, "meeting", time="11:00",
                                                 minutes=30, place="Sales floor"))
    j = journeys.start(db, "onboarding", c, c.joining_date, t)
    first, second = j.tasks
    assert first.assignee_id == head.id and second.assignee_id == boss.id
    from app.routers import preboarding as pb_router
    plan = pb_router._schedule(db, c)
    assert [(p["title"], p["time"], p["host"]) for p in plan] == [("Meet the head of HR", "10:30", "HeadOfHr"),
                                                                  ("Meet your manager", "11:00", "Boss")]
    with pytest.raises(HTTPException):
        journeys.complete(db, first, head)                                        # attended or not?
    journeys.complete(db, first, head, values={"attended": False})
    assert first.status == "done" and first.evidence == {"attended": False}
    journeys.move(db, first, head, c.joining_date + timedelta(days=2))
    assert first.status == "open" and first.due_date == c.joining_date + timedelta(days=2) and first.offset_days == 2
    journeys.reschedule(db, j, c.joining_date + timedelta(days=7))               # the joining day moves: it follows
    assert first.due_date == c.joining_date + timedelta(days=9)
    journeys.complete(db, first, head, values={"attended": True})
    with pytest.raises(HTTPException) as e:                                       # attended: reopened first
        journeys.move(db, first, head, c.joining_date + timedelta(days=10))
    assert e.value.status_code == 409 and first.evidence == {"attended": True}
    with pytest.raises(HTTPException):
        journeys.move(db, first, make_employee(db, "Stranger"), c.joining_date)  # not theirs
    feed = calendar_feeds._orientation(db, head, TODAY - timedelta(days=1), TODAY + timedelta(days=60),
                                       datetime.utcnow())
    assert len(feed) == 1 and any(x.startswith("LOCATION:HR room") for x in feed[0])
    assert any(x.startswith("SUMMARY:Meet the head of HR: Ravi Kumar") for x in feed[0])


# ─────────────────────────────────────────────── the joiner's view and evidence

def test_the_joiner_sees_their_steps_and_meetings_and_owners_only_their_role(db):
    hr, boss, fin_pune, fin_all, pune = world(db)
    ravi = make_employee(db, "Ravi", manager=boss)
    ravi.location_id = pune.id
    db.commit()
    t = template(db, step("Laptop", "it"), step("Read the policies", "employee", type_="acknowledge"),
                 step("Meet HR", "hr", 0, "meeting", time="10:00", minutes=30, place="HR room"),
                 step("Company card", "finance"))
    j = journeys.start(db, "onboarding", ravi, TODAY, t)
    view = router.get_journey(j.id, db, ravi)
    assert [x["title"] for x in view["tasks"]] == ["Read the policies", "Meet HR"]   # no internal steps
    assert view["open"] == 2 and router.get_journey(j.id, db, hr)["open"] == 4      # counts of what they see
    mine = router.list_journeys(None, "active", None, None, db, ravi)
    assert [x["open"] for x in mine] == [2]
    card = next(x for x in j.tasks if x.title == "Company card")
    laptop = next(x for x in j.tasks if x.title == "Laptop")
    assert router._sees_evidence(db, fin_pune, card)                              # Finance at the person's site
    assert not router._sees_evidence(db, fin_pune, laptop)                        # not IT's files
    other = Location(name="Delhi", timezone="Asia/Kolkata", is_active=True)
    db.add(other)
    db.commit()
    fin_delhi, fac_pune = make_employee(db, "FinDelhi"), make_employee(db, "FacPune")
    db.add_all([JourneyOwner(owner="finance", location_id=other.id, person_id=fin_delhi.id),
                JourneyOwner(owner="facilities", location_id=pune.id, person_id=fac_pune.id)])
    ravi.location_id = other.id
    db.commit()
    assert router._sees_evidence(db, fin_delhi, card) and router._sees_evidence(db, fin_all, card)
    assert router._sees_evidence(db, fin_pune, card)                              # still its assignee
    assert not router._sees_evidence(db, fac_pune, card)                          # another role


def test_hr_changing_a_joiners_grade_refits_the_journey_and_the_hire_keeps_it(db, monkeypatch):
    from starlette.requests import Request

    from app.routers import candidates as cand_router
    from app.services import hiring
    from test_hiring import no_face, setup as hire_setup
    g = grades(db)
    hr, boss, ent, loc, c = hire_setup(db)
    t = template(db, step("Company card", "finance", grade_ids=[g["M3"]]))
    j = journeys.start(db, "onboarding", c, c.joining_date, t)
    assert j.tasks == []
    req = Request({"type": "http", "method": "PUT", "path": "/", "headers": [], "query_string": b"",
                   "client": ("127.0.0.1", 1)})
    out = cand_router.update_candidate(c.id, cand_router.CandidateUpdate(grade_id=g["M3"]), req, None, db, hr)
    assert out["grade_id"] == g["M3"] and [x.title for x in j.tasks] == ["Company card"]
    with pytest.raises(HTTPException):
        cand_router.update_candidate(c.id, cand_router.CandidateUpdate(grade_id=999), req, None, db, hr)
    db.rollback()
    no_face(monkeypatch)
    emp_id = hiring.hire(db, c.id, hr)["employee_id"]
    from app.models.employee import Employee
    assert db.get(Employee, emp_id).grade_id == g["M3"]
