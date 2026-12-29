"""§80 (phase 14) onboarding: the join link by e-mail too (D6, criterion 6), yearly disclosures with reminders, the
overdue list and restricted answers (D7, criterion 7), grade levels for "this level and above" (D9, criterion 9), and
refusals that change nothing (criterion 17).

    pytest tests/test_p14_onboarding.py -v
"""
from datetime import date, datetime, timedelta

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.core import access_areas as aa
from app.core.security import create_access_token
from app.models.audit_log import AuditLog
from app.models.disclosure import DisclosureAnswer, DisclosureForm, DisclosureRound
from app.models.holiday import Holiday
from app.models.hr_access_role import HRAccessRole
from app.models.job import PayGrade
from app.models.location import Location
from app.models.messaging import MessageLog
from app.models.notification import Notification
from app.models.org import LegalEntity
from app.models.workflow import ApprovalReminder
from app.routers import disclosures as disc_routes
from app.routers import job_changes as job_routes
from app.routers import journeys as journey_routes
from app.routers import preboarding as pre_routes
from app.services import disclosures as svc
from app.services import journeys, messaging, privacy
from app.services import preboarding as pre
from test_file_links_48 import _api
from test_journeys import step, template
from test_preboarding import setup as joiner
from test_punches import db, make_employee  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit
BASE = "https://hr.example"
TODAY = date.today()
JAN_1, JAN_4 = date(2027, 1, 1), date(2027, 1, 4)        # a Friday (a holiday here) and the Monday after the weekend

RPT = [{"key": "any", "kind": "yes_no", "text": "Do you or a close relative deal with the company?"},
       {"key": "list", "kind": "table", "text": "List each dealing", "columns": ["Name", "Relationship", "Value"],
        "when_yes": "any"},
       {"key": "other", "kind": "text", "text": "Anything else to disclose", "required": False}]


def auth(u):
    return {"Authorization": f"Bearer {create_access_token({'sub': str(u.id)})}"}


@pytest.fixture
def org(db):
    ent = LegalEntity(name="Caribbean Co", country="JM", currency="JMD", timezone="America/Jamaica",
                      payroll_pack="jamaica", is_default=True, weekend_days=[5, 6], registration={}, rules={})
    db.add(ent)
    db.flush()
    db.query(Location).update({Location.entity_id: ent.id})
    grades = {}
    for name, level in (("Officer", 3), ("Manager", 5), ("AVP", 7), ("SVP", 8), ("Trainee", None)):
        g = PayGrade(name=name, min_pay=1, mid_pay=2, max_pay=3, level=level, is_active=True)
        db.add(g)
        db.flush()
        grades[name] = g
    hr = make_employee(db, "Hera", role="admin")
    people = {n: make_employee(db, n) for n in ("Asha", "Bina", "Chen", "Dev", "Esi")}
    for n, g in (("Asha", "AVP"), ("Bina", "SVP"), ("Chen", "Manager"), ("Dev", "Trainee")):
        people[n].grade_id = grades[g].id                                       # Esi: no grade
    people["Bina"].language = "hi"
    db.commit()
    return {"ent": ent, "hr": hr, "g": grades, **people}


def form(db, hr, **kw):
    data = {"title": "Related-Party Transactions", "intro": "Tell us about dealings with the company.",
            "questions": RPT, "yearly": "first_business_day", "yearly_month": 1, **kw}
    return svc.save_form(db, hr, data)


def api(db):
    return TestClient(_api(db, disc_routes.router))


# ─────────────────────────────────────────────────────────────── D6: the welcome e-mail (criterion 6)

def test_the_join_link_also_goes_by_email_with_the_joining_date_and_the_documents(db):
    hr, boss, c = joiner(db)
    c.email = "ravi@mail.example"
    db.commit()
    out = pre.send_link(db, c, BASE)
    assert out["message"] == "test" and out["email"] == "test"                # WhatsApp as before, and the e-mail
    phone = db.query(MessageLog).filter_by(candidate_id=c.id, event="preboarding_link", channel="whatsapp").one()
    mail = db.query(MessageLog).filter_by(candidate_id=c.id, event="preboarding_link", channel="email").one()
    assert mail.to == "ravi@mail.example" and out["link"] in mail.body and out["link"] in phone.body
    assert f"{c.joining_date:%d %b %Y}" in mail.body and "Your joining date" in mail.body
    assert "Documents to send on the link:" in mail.body and "- Photo" in mail.body and "- PAN card" in mail.body
    pre.send_link(db, c, BASE)                                                 # sent again: one more of each
    assert db.query(MessageLog).filter_by(candidate_id=c.id, channel="email").count() == 2


def test_the_email_is_in_the_joiners_language_and_only_when_there_is_an_address(db):
    hr, boss, c = joiner(db)
    out = pre.send_link(db, c, BASE)
    assert out["email"] is None and not db.query(MessageLog).filter_by(channel="email").count()   # no address
    c.email, c.language = "ravi@mail.example", "hi"
    db.commit()
    assert pre.send_link(db, c, BASE)["email"] == "test"
    mail = db.query(MessageLog).filter_by(candidate_id=c.id, channel="email").one()
    assert mail.language == "hi" and "जॉइनिंग की तारीख़" in mail.body and "स्वागत" in mail.body
    messaging.save_settings(db, {"events": {"preboarding_link": False}})       # HR switched the message off
    assert pre.send_link(db, c, BASE)["email"] is None
    assert db.query(MessageLog).filter_by(candidate_id=c.id, channel="email").count() == 1


def test_hr_sending_the_link_sees_and_audits_the_email(db):
    hr, boss, c = joiner(db)
    c.email = "ravi@mail.example"
    db.commit()
    r = TestClient(_api(db, pre_routes.router)).post(f"/api/candidates/{c.id}/preboarding/link", headers=auth(hr))
    assert r.status_code == 200, r.text
    assert r.json()["email"] == "test"
    log = db.query(AuditLog).filter_by(action="preboarding_link_sent").one()
    assert (log.details or {}).get("email") == "test"
    emp = make_employee(db, "Emp")
    r = TestClient(_api(db, pre_routes.router)).post(f"/api/candidates/{c.id}/preboarding/link", headers=auth(emp))
    assert r.status_code == 403
    assert db.query(MessageLog).filter_by(channel="email").count() == 1        # nothing more was sent


# ─────────────────────────────────────────────────────────────── D9: grade levels (criterion 9)

def test_a_step_for_avp_and_above_goes_to_avp_svp_and_higher_only(db, org):
    t = template(db, step("Buddy", "manager"), step("Home security", "hr", min_level=7))
    got = {}
    for n in ("Asha", "Bina", "Chen", "Dev", "Esi"):
        j = journeys.start(db, "onboarding", org[n], TODAY, t)
        got[n] = sorted(x.title for x in j.tasks)
    assert got["Asha"] == got["Bina"] == ["Buddy", "Home security"]           # AVP (7), SVP (8)
    assert got["Chen"] == got["Dev"] == got["Esi"] == ["Buddy"]                # Manager (5), no level, no grade
    gl = PayGrade(name="EVP", min_pay=1, mid_pay=2, max_pay=3, level=9, is_active=True)
    db.add(gl)
    db.commit()
    faye = make_employee(db, "Faye")                                           # a grade above AVP
    faye.grade_id = gl.id
    db.commit()
    j = journeys.start(db, "onboarding", faye, TODAY, t)
    assert "Home security" in [x.title for x in j.tasks]


def test_the_grade_level_is_saved_and_shown_in_the_journey_editor(db, org):
    c = TestClient(_api(db, job_routes.router, journey_routes.router))
    g = org["g"]["Officer"]
    r = c.put(f"/api/pay-grades/{g.id}", json={"level": 4}, headers=auth(org["hr"]))
    assert r.status_code == 200 and r.json()["level"] == 4
    assert c.put(f"/api/pay-grades/{g.id}", json={"is_active": True}, headers=auth(org["hr"])).json()["level"] == 4
    assert c.put(f"/api/pay-grades/{g.id}", json={"level": 100}, headers=auth(org["hr"])).status_code == 422
    assert c.put(f"/api/pay-grades/{g.id}", json={"level": 9}, headers=auth(org["Asha"])).status_code == 403
    assert db.get(PayGrade, g.id).level == 4                                   # refused: nothing changed
    assert c.put(f"/api/pay-grades/{g.id}", json={"level": None}, headers=auth(org["hr"])).json()["level"] is None
    meta = c.get("/api/journeys/meta", headers=auth(org["hr"])).json()
    assert {x["name"]: x["level"] for x in meta["grades"]}["AVP"] == 7
    s = journey_routes.StepIn(title="Credit card", owner="finance", config={"min_level": 8})
    assert s.config == {"min_level": 8}
    with pytest.raises(ValidationError):
        journey_routes.StepIn(title="Credit card", owner="finance", config={"min_level": 100})
    t = template(db, step("Credit card", "hr", min_level=8))
    pv = c.get(f"/api/journeys/templates/{t.id}/preview", params={"employee_id": org["Bina"].id}, headers=auth(org["hr"]))
    assert pv.json()["steps"][0]["applies"] is True                           # SVP: the level counts in the preview
    pv = c.get(f"/api/journeys/templates/{t.id}/preview", params={"employee_id": org["Asha"].id}, headers=auth(org["hr"]))
    assert pv.json()["steps"][0]["applies"] is False


# ─────────────────────────────────────────────────────────────── D7: yearly disclosures (criterion 7)

def test_on_the_first_business_day_of_january_everyone_in_scope_is_asked_and_reminded_until_done(db, org):
    db.add(Holiday(date=JAN_1, name="New Year's Day"))
    db.commit()
    f = form(db, org["hr"])
    assert svc.first_business_day(db, 2027, 1, None) == JAN_4
    assert svc.form_view(db, f)["next_yearly"] == JAN_4.isoformat()
    assert svc.run_daily(db, JAN_1)["rounds"] == 0                             # the holiday: not yet
    out = svc.run_daily(db, JAN_4)
    active = db.query(DisclosureAnswer).count()
    assert out["rounds"] == 1 and out["asked"] == active == 6                 # everyone active (HR too)
    r = db.query(DisclosureRound).one()
    assert r.key == "yearly-2027" and r.kind == "yearly" and r.due_on == JAN_4 + timedelta(days=14)
    asha_note = db.query(Notification).filter_by(employee_id=org["Asha"].id).one()
    assert "Related-Party Transactions" in asha_note.title and asha_note.link == "/disclosures"
    bina_note = db.query(Notification).filter_by(employee_id=org["Bina"].id).one()
    assert bina_note.title.startswith("भरने के लिए एक घोषणा")                 # in Bina's language
    assert svc.run_daily(db, JAN_4) == {"rounds": 0, "asked": 0, "reminders": 0, "overdue_told": 0}   # once only
    # three days on: a reminder to each who has not answered
    db.query(DisclosureAnswer).update({DisclosureAnswer.reminded_at: datetime.utcnow() - timedelta(days=4)})
    db.commit()
    a = db.query(DisclosureAnswer).filter_by(employee_id=org["Asha"].id).one()
    svc.submit(db, org["Asha"], a.id, {"any": False})
    assert svc.run_daily(db, JAN_4 + timedelta(days=3))["reminders"] == 5      # Asha answered: not reminded
    assert db.query(Notification).filter_by(employee_id=org["Asha"].id).count() == 1
    # past the due date: HR is told once and sees the overdue list
    late = JAN_4 + timedelta(days=15)
    assert svc.run_daily(db, late)["overdue_told"] == 5
    assert db.query(ApprovalReminder).filter_by(kind="disclosure_overdue").count() == 5
    hr_note = db.query(Notification).filter(Notification.employee_id == org["hr"].id,
                                            Notification.title.like("Disclosures overdue%")).one()
    assert hr_note.link == f"/disclosures/admin?round={r.id}"
    assert svc.run_daily(db, late)["overdue_told"] == 0
    view = svc.round_view(db, r)
    assert view["submitted"] == 1 and view["pending"] == 5 and view["asked"] == 6
    assert view["people"][-1]["employee"]["name"] == "Asha" and view["people"][-1]["status"] == "submitted"


def test_who_is_asked_a_level_and_above_named_people_or_one_company(db, org):
    lv = form(db, org["hr"], title="Connected Parties", audience="level", min_level=7, yearly="none")
    assert sorted(e.name for e in svc.in_scope(db, lv)) == ["Asha", "Bina"]
    named = form(db, org["hr"], title="Named", audience="people", people=[org["Chen"].id, org["Esi"].id], yearly="none")
    assert sorted(e.name for e in svc.in_scope(db, named)) == ["Chen", "Esi"]
    other = LegalEntity(name="Other Co", country="IN", currency="INR", timezone="Asia/Kolkata", payroll_pack="india",
                        registration={}, rules={})
    db.add(other)
    db.commit()
    elsewhere = form(db, org["hr"], title="Elsewhere", entity_id=other.id, yearly="none")
    assert svc.in_scope(db, elsewhere) == []
    org["Dev"].is_active = False
    db.commit()
    assert "Dev" not in [e.name for e in svc.in_scope(db, form(db, org["hr"], title="All", yearly="none"))]
    with pytest.raises(HTTPException) as e:
        form(db, org["hr"], title="Bad", audience="level", min_level=None)
    assert e.value.detail[0]["loc"] == ["body", "min_level"]
    with pytest.raises(HTTPException):
        form(db, org["hr"], title="Bad", yearly="date", yearly_month=2, yearly_day=None)
    with pytest.raises(HTTPException) as e:
        form(db, org["hr"], title="Bad", questions=[{"kind": "table", "text": "Who?", "columns": []}])
    assert e.value.detail[0]["loc"] == ["body", "questions", 0, "columns"]


def test_new_joiners_get_the_on_joining_form_at_hire_and_hr_can_ask_now(db, org):
    f = form(db, org["hr"], on_joining=True, yearly="none", due_days=10)
    emp = make_employee(db, "Newbie")
    emp.join_date = datetime.combine(TODAY, datetime.min.time())
    db.commit()
    assert svc.at_hire(db, emp) == 1
    db.commit()
    a = db.query(DisclosureAnswer).filter_by(employee_id=emp.id).one()
    assert a.round.kind == "joining" and a.due_on == TODAY + timedelta(days=10)
    assert svc.at_hire(db, emp) == 0                                           # once
    assert not db.query(Notification).filter_by(employee_id=emp.id).count()    # told by the next hourly run
    late = make_employee(db, "Added")                                          # added by HR, not hired
    late.join_date = datetime.combine(TODAY, datetime.min.time())
    db.commit()
    assert svc.run_daily(db, TODAY)["asked"] == 1                              # the daily job catches them
    told = db.query(Notification).filter_by(employee_id=emp.id).one()
    assert told.title.startswith("A disclosure to fill") and "under Disclosures" in told.message
    assert svc.run_daily(db, TODAY)["asked"] == 0
    out = svc.ask_now(db, org["hr"], f, [org["Chen"].id], note="Your role changed")
    assert out["asked"] == 1
    r = db.get(DisclosureRound, out["round_id"])
    assert r.kind == "request" and r.note == "Your role changed" and r.opened_by == org["hr"].id
    assert db.query(AuditLog).filter_by(action="disclosure_round_opened").count() == 1


def test_the_day1_hire_asks_the_on_joining_form_that_fits_the_grade(db, monkeypatch):
    from app.models.employee import Employee
    from app.services import hiring
    from test_hiring import no_face, setup as ready_joiner
    hr, boss, ent, loc, c = ready_joiner(db)
    avp = PayGrade(name="AVP", min_pay=1, mid_pay=2, max_pay=3, level=7, is_active=True)
    db.add(avp)
    db.commit()
    c.grade_id = avp.id
    db.commit()
    svc.save_form(db, hr, {"title": "Connected Parties", "questions": RPT, "audience": "level", "min_level": 7,
                           "on_joining": True})
    svc.save_form(db, hr, {"title": "Officers only", "questions": RPT, "audience": "level", "min_level": 8,
                           "on_joining": True})
    no_face(monkeypatch)
    emp = db.get(Employee, hiring.hire(db, c.id, hr)["employee_id"])
    rows = db.query(DisclosureAnswer).filter_by(employee_id=emp.id).all()
    assert [r.round.form.title for r in rows] == ["Connected Parties"]           # AVP: level 7, not 8
    assert rows[0].due_on == TODAY + timedelta(days=14) and rows[0].round.key == f"joining-{TODAY.year}"


def test_the_person_answers_in_my_space_and_sending_is_checked_and_final(db, org):
    f = form(db, org["hr"], yearly="none")
    svc.ask_now(db, org["hr"], f)
    c = api(db)
    mine = c.get("/api/disclosures/mine", headers=auth(org["Asha"])).json()
    assert len(mine["pending"]) == 1 and mine["done"] == [] and mine["pending"][0]["questions"][1]["when_yes"] == "any"
    aid = mine["pending"][0]["id"]
    assert c.get("/api/disclosures/mine/count", headers=auth(org["Asha"])).json() == {"count": 1}
    r = c.post(f"/api/disclosures/mine/{aid}", json={"answers": {}}, headers=auth(org["Asha"]))
    assert r.status_code == 422 and r.json()["detail"][0]["loc"] == ["body", "answers", "any"]
    r = c.post(f"/api/disclosures/mine/{aid}", json={"answers": {"any": True, "list": [["", "", ""]]}}, headers=auth(org["Asha"]))
    assert r.status_code == 422 and r.json()["detail"][0]["loc"] == ["body", "answers", "list"]
    r = c.post(f"/api/disclosures/mine/{aid}", json={"answers": {"any": True}}, headers=auth(org["Bina"]))
    assert r.status_code == 404                                                # not Bina's
    body = {"any": True, "list": [["Ravi Traders", "Brother", "JMD 400,000"], ["", "", ""]], "other": ""}
    r = c.post(f"/api/disclosures/mine/{aid}", json={"answers": body}, headers=auth(org["Asha"]))
    assert r.status_code == 200, r.text
    a = db.get(DisclosureAnswer, aid)
    assert a.status == "submitted" and a.answers == {"any": True, "list": [["Ravi Traders", "Brother", "JMD 400,000"]]}
    assert a.questions == f.questions                                          # kept as answered
    r = c.post(f"/api/disclosures/mine/{aid}", json={"answers": body}, headers=auth(org["Asha"]))
    assert r.status_code == 409
    log = db.query(AuditLog).filter_by(action="disclosure_submitted").one()
    assert "Ravi Traders" not in str(log.details)                              # the audit names the answer, not its words
    f.questions = [*f.questions, {"key": "new", "kind": "text", "text": "A new question"}]
    db.commit()
    done = c.get("/api/disclosures/mine", headers=auth(org["Asha"])).json()["done"][0]
    assert [q["key"] for q in done["questions"]] == ["any", "list", "other"]   # the questions as answered
    no = db.query(DisclosureAnswer).filter_by(employee_id=org["Chen"].id).one()
    got = svc.submit(db, org["Chen"], no.id, {"any": False, "list": [["x", "y", "z"]], "new": "Nothing"}).answers
    assert got == {"any": False, "new": "Nothing"}                             # the table only after a yes


def test_answers_are_seen_only_by_hr_with_the_disclosures_access_and_each_view_is_audited(db, org):
    f = form(db, org["hr"], yearly="none")
    svc.ask_now(db, org["hr"], f)
    a = db.query(DisclosureAnswer).filter_by(employee_id=org["Asha"].id).one()
    svc.submit(db, org["Asha"], a.id, {"any": False})
    r = db.query(DisclosureRound).one()
    c = api(db)
    assert c.get("/api/disclosures/forms", headers=auth(org["hr"])).json()[0]["in_scope"] == 6
    got = c.get(f"/api/disclosures/answers/{a.id}", headers=auth(org["hr"]))
    assert got.status_code == 200 and got.json()["answers"] == {"any": False}
    assert db.query(AuditLog).filter_by(action="disclosure_answer_viewed").count() == 1
    assert c.get(f"/api/disclosures/rounds/{r.id}", headers=auth(org["hr"])).json()["submitted"] == 1
    payroll = make_employee(db, "Pay", role="admin")
    payroll.hr_role = "payroll"
    looker = make_employee(db, "Looker", role="admin")
    looker.hr_access_role_id = _role(db, "Disclosure viewer", {"disclosures": "view"}).id
    keeper = make_employee(db, "Keeper", role="admin")
    keeper.hr_access_role_id = _role(db, "Disclosure keeper", {"disclosures": "change"}).id
    other = make_employee(db, "Leaver", role="admin")
    other.hr_access_role_id = _role(db, "People only", {"employees": "change"}).id
    db.commit()
    from app.core.dependencies import current_permissions
    assert "disclosures.manage" in current_permissions(org["hr"], db)
    assert "disclosures.manage" not in current_permissions(payroll, db)
    assert "disclosures.manage" in current_permissions(looker, db)
    assert "disclosures.manage" not in current_permissions(other, db)
    for who in (payroll, other, org["Chen"]):
        for path in ("/api/disclosures/forms", f"/api/disclosures/rounds/{r.id}", f"/api/disclosures/answers/{a.id}",
                     "/api/disclosures/meta"):
            assert c.get(path, headers=auth(who)).status_code == 403, (who.name, path)
    assert c.get(f"/api/disclosures/answers/{a.id}", headers=auth(looker)).status_code == 200
    assert c.post(f"/api/disclosures/forms/{f.id}/ask", json={}, headers=auth(looker)).status_code == 403
    assert c.post(f"/api/disclosures/forms/{f.id}/ask", json={}, headers=auth(keeper)).status_code == 200
    assert db.query(AuditLog).filter_by(action="disclosure_answer_viewed").count() == 2


def _role(db, name, areas):
    r = HRAccessRole(name=name, areas=areas, switches={})
    db.add(r)
    db.commit()
    return r


def test_refused_saves_change_nothing(db, org):
    c = api(db)
    payroll = make_employee(db, "Pay", role="admin")
    payroll.hr_role = "payroll"
    db.commit()
    body = {"title": "Conflicts of Interest", "questions": [{"kind": "yes_no", "text": "Any conflict of interest?"}]}
    for who in (payroll, org["Asha"]):
        assert c.post("/api/disclosures/forms", json=body, headers=auth(who)).status_code == 403
    assert db.query(DisclosureForm).count() == 0
    r = c.post("/api/disclosures/forms", json=body, headers=auth(org["hr"]))
    assert r.status_code == 201, r.text
    fid = r.json()["id"]
    assert r.json()["questions"][0]["key"] == "q1" and r.json()["yearly"] == "none"
    assert c.put(f"/api/disclosures/forms/{fid}", json={"title": "Changed"}, headers=auth(payroll)).status_code == 403
    assert c.post(f"/api/disclosures/forms/{fid}/ask", json={}, headers=auth(org["Asha"])).status_code == 403
    assert db.get(DisclosureForm, fid).title == "Conflicts of Interest" and db.query(DisclosureRound).count() == 0
    r = c.put(f"/api/disclosures/forms/{fid}", json={"title": "Conflicts of Interest 2027"}, headers=auth(org["hr"]))
    assert r.status_code == 200 and r.json()["questions"][0]["key"] == "q1"   # the rest kept
    saved = db.query(AuditLog).filter_by(action="disclosure_form_saved").order_by(AuditLog.id).all()
    assert len(saved) == 2 and saved[1].details["before"]["title"] == "Conflicts of Interest"
    assert db.query(AuditLog).filter(AuditLog.action == "authorization_denied").count() >= 4


def test_the_area_inbox_my_data_and_retention(db, org):
    assert aa.need("GET", "/api/disclosures/forms") == ("disclosures", "view", None)
    assert aa.need("POST", "/api/disclosures/forms/3/ask") == ("disclosures", "change", None)
    assert "disclosures" in aa.TEMPLATES["full"]["areas"]
    assert all("disclosures" not in aa.TEMPLATES[t]["areas"] for t in ("assistant", "payroll", "auditor"))
    f = form(db, org["hr"], yearly="none", due_days=1)
    svc.ask_now(db, org["hr"], f)
    a = db.query(DisclosureAnswer).filter_by(employee_id=org["Asha"].id).one()
    from app.services import inbox
    mine = [i for i in inbox.items_for(db, org["Asha"]) if i["kind"] == "disclosure"]
    assert len(mine) == 1 and mine[0]["link"] == "/disclosures" and mine[0]["actions"] == []
    db.query(DisclosureAnswer).update({DisclosureAnswer.due_on: TODAY - timedelta(days=1)})
    db.commit()
    hr_items = [i for i in inbox.items_for(db, org["hr"]) if i["kind"] == "disclosure_overdue"]
    assert hr_items and hr_items[0]["overdue"] and "6 people" in hr_items[0]["subtitle"]
    assert not [i for i in inbox.items_for(db, org["Chen"]) if i["kind"] == "disclosure_overdue"]
    svc.submit(db, org["Asha"], a.id, {"any": False})
    data, _ = privacy.my_data_sections(db, org["Asha"])
    own = data["requests.json"]["disclosure_answers"]
    assert len(own) == 1 and own[0]["answers"] == {"any": False}
    old = db.query(DisclosureAnswer).filter_by(employee_id=org["Bina"].id).one()
    old.created_at = datetime.utcnow() - timedelta(days=365 * 7 + 10)
    db.commit()
    assert svc.purge_old(db, TODAY, held={org["Bina"].id}) == 0                # on legal hold: kept
    assert svc.purge_old(db, TODAY) == 1 and db.get(DisclosureAnswer, old.id) is None
    from app.services import retention
    assert "disclosure_answers" in retention.run_daily(db, TODAY)

