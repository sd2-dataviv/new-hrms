"""§66 phase 3 (roadmap 69): offboarding playbooks by kind of exit.

    pytest tests/test_offboarding_69.py -v
"""
from datetime import date, datetime, time, timedelta
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from starlette.exceptions import HTTPException

from app.core.dependencies import get_current_user
from app.core.errors import AppError
from app.models.attendance import AttendanceLog
from app.models.audit_log import AuditLog
from app.models.benefits import BenefitEnrolment
from app.models.compliance import EmployeeLoan, FinalSettlement, LoanRecovery
from app.models.document import Document
from app.models.exit import ExitAlert, ExitCase
from app.models.feed import FeedPost
from app.models.journey import JourneyOwner
from app.models.notification import Notification
from app.models.refresh_token import RefreshToken
from app.routers import compliance as compliance_routes
from app.routers import exits as exit_routes
from app.routers import journeys as journey_routes
from app.services import benefits, exit_playbooks, exits, face_model, india_compliance, messaging, push, webhooks
from test_benefits import plan, person
from test_file_links_48 import _api
from test_punches import db, make_employee  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit
TODAY = date.today()


@pytest.fixture(autouse=True)
def quiet(monkeypatch):
    sent = SimpleNamespace(hooks=[], whatsapp=[], emails=[], faces=[])
    monkeypatch.setattr(face_model, "delete", lambda db, label: sent.faces.append(label))
    monkeypatch.setattr(webhooks, "emit", lambda db, event, data: sent.hooks.append(event))
    monkeypatch.setattr(messaging, "notify_employee", lambda db, emp, *a, **k: sent.whatsapp.append(emp.id))
    monkeypatch.setattr(messaging, "notify_email", lambda db, to, event, subject, text, **k: sent.emails.append(
        (to, event, k.get("attachments"))))
    return sent


def team(db):
    hr = make_employee(db, "Hr", role="admin")
    hr2 = make_employee(db, "Hrtwo", role="admin")
    boss = make_employee(db, "Boss", role="manager")
    ravi = make_employee(db, "Ravi", manager=boss)
    ravi.monthly_salary, ravi.employment_status = 26000, "confirmed"
    ravi.join_date = datetime.combine(TODAY - timedelta(days=7 * 365 + 220), time())
    ravi.emergency_contact = {"name": "Sita", "relation": "Wife", "phone": "+919800000001"}
    db.commit()
    return SimpleNamespace(hr=hr, hr2=hr2, boss=boss, ravi=ravi)


def told(db, emp) -> list[str]:
    return [n.title for n in db.query(Notification).filter(Notification.employee_id == emp.id)]


def owners(db, **people):
    for owner, p in people.items():
        db.add(JourneyOwner(owner=owner, location_id=None, person_id=p.id))
    db.commit()


def client(db, who, *routers):
    api = _api(db, *(routers or (exit_routes.router,)))
    api.dependency_overrides[get_current_user] = lambda: who["u"]
    return TestClient(api)


# ─────────────────────────────────────────────────────────────── kinds and steps

def test_redundancy_runs_its_own_steps_and_security_is_an_owner(db):
    t = team(db)
    guard = make_employee(db, "Guard")
    owners(db, security=guard)
    c = exits.start_by_hr(db, t.hr, t.ravi, "redundancy", "Role closed", TODAY + timedelta(days=30), notice_pay_days=30)
    titles = {x.title for x in c.journey.tasks}
    assert {"Notice to the labour office", "Redundancy letter handed over",
            "Security: switch off the badge, gate and building access", "Handover done"} <= titles
    assert "Contact the next of kin" not in titles and "Documents posted to the last known address" not in titles
    sec = next(x for x in c.journey.tasks if x.owner == "security")
    assert sec.assignee_id == guard.id and c.notice_pay_days == 30
    step = journey_routes.StepIn(title="Badge", owner="security", config={"exit_kinds": ["death", "nope", "death"]})
    assert step.config == {"exit_kinds": ["death"]}                       # kept on save, unknown kinds dropped
    assert journey_routes.StepIn(title="Any", config={}).config == {}


# ─────────────────────────────────────────────────────────────── confidential termination

def test_confidential_termination_is_hidden_until_released(db, quiet, monkeypatch):
    t = team(db)
    owners(db, security=make_employee(db, "Guard"), it=make_employee(db, "Techie"))
    with pytest.raises(HTTPException) as e:
        exits.start_by_hr(db, t.hr, t.ravi, "death", None, TODAY, confidential=True)
    assert e.value.status_code == 422
    c = exits.start_by_hr(db, t.hr, t.ravi, "termination", "Misconduct", TODAY + timedelta(days=5), confidential=True)
    assert c.hidden and c.status == "approved"
    assert t.ravi.employment_status == "confirmed" and t.ravi.last_working_day is None     # profile untouched
    assert {x.owner for x in c.journey.tasks} == {"security", "it"}
    assert told(db, t.ravi) == [] and told(db, t.boss) == [] and "Confidential exit" in told(db, t.hr2)
    assert quiet.hooks == [] and quiet.whatsapp == []
    assert c.journey_id in exits.hidden_journey_ids(db)
    who = {"u": t.ravi}
    api = client(db, who, exit_routes.router, journey_routes.router)
    assert api.get("/api/exits/me").json()["exit"] is None
    assert api.get(f"/api/exits/{c.id}").status_code == 404
    assert api.get(f"/api/journeys/{c.journey_id}").status_code in (403, 404)
    assert all(j["id"] != c.journey_id for j in api.get("/api/journeys").json())
    who["u"] = t.boss
    assert api.get("/api/exits").json() == [] and api.get(f"/api/exits/{c.id}").status_code == 404
    from app.services import privacy
    from app.services import report_builder as rb
    sections, _ = privacy.my_data_sections(db, t.ravi)
    assert sections["requests.json"]["exit_cases"] == []
    report = {"dataset": "exits", "fields": ["employee_name", "kind"]}
    assert rb.execute(db, t.hr, report, today=TODAY).total == 0           # a shared report never shows it
    who["u"] = t.hr
    assert api.get(f"/api/exits/{c.id}").json()["hidden"] is True
    assert db.query(AuditLog).filter(AuditLog.action == "exit_confidential_viewed").count() == 1
    cancelled = []
    monkeypatch.setattr(exits, "close_open_requests", lambda db, emp, last, by, note: cancelled.append(last) or [])
    r = api.post(f"/api/exits/{c.id}/release")
    assert r.status_code == 200 and r.json()["hidden"] is False
    db.refresh(t.ravi)
    assert t.ravi.employment_status == "notice" and t.ravi.last_working_day == TODAY + timedelta(days=5)
    assert {"manager", "finance", "hr"} & {x.owner for x in c.journey.tasks} and cancelled == [c.last_day]
    assert "Exit approved" in told(db, t.ravi) and "exit.started" in quiet.hooks
    assert api.post(f"/api/exits/{c.id}/release").json()["code"] == "exit_not_confidential"
    assert exits.hidden_journey_ids(db) == set()
    assert rb.execute(db, t.hr, report, today=TODAY).total == 1


def test_a_confidential_exit_cancelled_tells_nobody_but_hr(db, quiet):
    t = team(db)
    c = exits.start_by_hr(db, t.hr, t.ravi, "redundancy", None, TODAY + timedelta(days=10), confidential=True)
    exits.cancel(db, c, t.hr, "Role kept after all")
    assert c.status == "cancelled" and told(db, t.ravi) == [] and told(db, t.boss) == []
    assert t.ravi.employment_status == "confirmed" and quiet.hooks == []


# ─────────────────────────────────────────────────────────────── End Access Now

def test_end_access_now_cuts_everything_and_tells_it_security_finance(db, quiet):
    t = team(db)
    it, guard, money = make_employee(db, "Techie"), make_employee(db, "Guard"), make_employee(db, "Money")
    owners(db, it=it, security=guard, finance=money)
    db.add(RefreshToken(employee_id=t.ravi.id, token_hash="h" * 64, expires_at=datetime.utcnow() + timedelta(days=1)))
    db.commit()
    c = exits.start_by_hr(db, t.hr, t.ravi, "termination", "Theft", TODAY + timedelta(days=20), confidential=True)
    who = {"u": t.hr}
    api = client(db, who)
    r = api.post(f"/api/exits/{c.id}/end-access", json={"urgent": True})
    assert r.status_code == 200, r.text
    db.refresh(c)
    db.refresh(t.ravi)
    assert not t.ravi.is_active and c.status == "completed" and c.last_day == exits.today_for(db, t.ravi)
    assert c.released_at is not None                                       # released: the person will notice
    assert c.alumni_until is None and not exits.is_alumni(db, t.ravi)      # no alumni sign-in either
    assert db.query(RefreshToken).filter_by(employee_id=t.ravi.id).count() == 0 and quiet.faces
    urgent = [x for x in c.journey.tasks if x.title.startswith("Urgent exit")]
    assert {(x.owner, x.assignee_id) for x in urgent} == {("it", it.id), ("security", guard.id), ("finance", money.id)}
    assert "Urgent exit" in told(db, guard)
    assert api.post(f"/api/exits/{c.id}/end-access", json={"urgent": True}).status_code == 200
    db.refresh(c)
    assert len([x for x in c.journey.tasks if x.title.startswith("Urgent exit")]) == 3     # pressed twice: no change
    assert db.query(AuditLog).filter(AuditLog.action == "exit_access_ended_urgent").count() == 1


# ─────────────────────────────────────────────────────────────── death and absconding

def test_death_never_messages_them_and_pays_the_next_of_kin(db, quiet):
    t = team(db)
    db.add(EmployeeLoan(employee_id=t.ravi.id, kind="advance", amount=5000, instalment=1000,
                        start_year=TODAY.year, start_month=TODAY.month))
    db.commit()
    c = exits.start_by_hr(db, t.hr, t.ravi, "death", None, TODAY - timedelta(days=1))
    assert told(db, t.ravi) == [] and quiet.whatsapp == [] and "Exit recorded" in told(db, t.boss)
    assert c.next_of_kin == {"name": "Sita", "relation": "Wife", "phone": "+919800000001"}
    post = db.get(FeedPost, c.letters["notice_post"])
    assert post.hidden and post.subject_id == t.ravi.id and post.kind == "announcement"
    titles = {x.title for x in c.journey.tasks}
    assert "Contact the next of kin" in titles and "Handover done" not in titles and "Exit interview offered" not in titles
    with pytest.raises(AppError) as e:
        exits.make_letters(db, c, t.hr)
    assert e.value.code == "letters_refused"
    with pytest.raises(HTTPException):
        exit_playbooks.save_meeting(db, c, t.hr, datetime.combine(TODAY + timedelta(days=1), time(10)), 30, None, None, False)
    made = exits.make_settlement(db, c, t.hr, "Family asked to settle now")
    s = db.get(FinalSettlement, made["settlement_id"])
    assert s.payee["name"] == "Sita"
    loan = next(i for i in s.items if i["code"].startswith("loan:"))
    assert loan["pending_decision"] and loan["amount"] == 0.0 and loan["worth"] == 5000.0
    api = client(db, {"u": t.hr2}, compliance_routes.router)
    r = api.post(f"/api/compliance/settlements/{s.id}/approve")
    assert r.status_code == 409 and r.json()["code"] == "loan_decision_needed"
    loan_id = int(loan["code"].split(":")[1])
    r = api.post(f"/api/compliance/settlements/{s.id}/loan-decision",
                 json={"loan_id": loan_id, "choice": "waive", "reason": "Family hardship"})
    assert r.status_code == 200 and r.json()["payee"]["name"] == "Sita"
    r = api.post(f"/api/compliance/settlements/{s.id}/approve")
    assert r.status_code == 200, r.text
    assert db.get(EmployeeLoan, loan_id).status == "closed" and db.query(LoanRecovery).count() == 0
    db.refresh(c)
    letter = db.get(Document, c.letters["final"])
    assert "Sita" in letter.html_content and "next of kin" in letter.html_content


def test_absconding_gets_no_letters_and_records_the_documents_posted(db):
    t = team(db)
    c = exits.start_by_hr(db, t.hr, t.ravi, "absconding", "Stopped coming", TODAY - timedelta(days=3))
    titles = {x.title for x in c.journey.tasks}
    assert "Documents posted to the last known address" in titles and "Handover done" not in titles
    assert c.next_of_kin["name"] == "Sita"
    with pytest.raises(AppError) as e:
        exits.make_letters(db, c, t.hr)
    assert e.value.code == "letters_refused"
    with pytest.raises(HTTPException):
        exit_playbooks.save_posted(db, c, t.hr, TODAY, "x")
    exit_playbooks.save_posted(db, c, t.hr, TODAY, "12 MG Road, Pune 411001")
    assert c.letters["posted"]["address"] == "12 MG Road, Pune 411001"


# ─────────────────────────────────────────────────────────────── alerts

def test_absent_run_skips_offs_and_stops_at_leave_or_a_punch():
    st = lambda s: (SimpleNamespace(status=s), None)                      # noqa: E731
    d = date(2026, 12, 1)
    days = {d + timedelta(days=i): st(s) for i, s in enumerate(
        ["present", "absent", "weekend", "absent", "holiday", "absent", "absent"])}
    assert exit_playbooks.absent_run(days) == (4, d + timedelta(days=1))
    days[d + timedelta(days=3)] = st("casual_leave")
    assert exit_playbooks.absent_run(days)[0] == 2
    assert exit_playbooks.absent_run({d: st("not_joined")})[0] == 0


def test_abandonment_alert_opens_once_and_closes_when_they_come_back(db, monkeypatch):
    t = team(db)
    for e in (t.boss, t.hr, t.hr2):
        e.is_active = e is not t.boss                                      # only Ravi and HR in the run
    db.commit()
    out = exit_playbooks.run_alerts(db)
    a = db.query(ExitAlert).filter_by(employee_id=t.ravi.id, kind="abandonment").one()
    assert out["absent_opened"] == 1 and a.status == "open" and a.days > 3
    assert "Absent with no word" in told(db, t.hr)
    exit_playbooks.run_alerts(db)
    assert db.query(ExitAlert).filter_by(employee_id=t.ravi.id, kind="abandonment").count() == 1
    for back in (1, 2, 3):                     # the last working day is one of these (yesterday may be a weekly off)
        db.add(AttendanceLog(employee_id=t.ravi.id, date=TODAY - timedelta(days=back),
                             login_time=datetime.combine(TODAY - timedelta(days=back), time(9))))
    db.commit()
    assert exit_playbooks.run_alerts(db)["absent_closed"] == 1
    db.refresh(a)
    assert a.status == "closed" and a.close_reason == "Present again"
    exits.save_settings(db, {"abandon_days": 0})
    assert exit_playbooks.run_alerts(db)["absent_opened"] == 0


def test_retirement_alert_then_start_the_case(db):
    from app.services import org_scope
    t = team(db)
    for e in (t.boss,):
        e.is_active = False
    day = TODAY + timedelta(days=30)
    t.ravi.date_of_birth = day.replace(year=day.year - 60)
    db.commit()
    exits.save_settings(db, {"abandon_days": 0})
    assert exit_playbooks.run_alerts(db)["retirement"] == 1
    assert exit_playbooks.run_alerts(db)["retirement"] == 0                # once for that day
    a = db.query(ExitAlert).filter_by(employee_id=t.ravi.id, kind="retirement").one()
    assert a.on_date == day
    api = client(db, {"u": t.hr})
    assert [x["kind"] for x in api.get("/api/exits/alerts").json()] == ["retirement"]
    r = api.post(f"/api/exits/alerts/{a.id}/start", json={})
    assert r.status_code == 201, r.text
    c = db.get(ExitCase, r.json()["exit_id"])
    assert c.kind == "retirement" and c.last_day == day
    from app.models.org import LegalEntity
    ent = org_scope.entity_of(db, t.ravi)
    if ent is None:                                                        # a company of their own
        ent = LegalEntity(name="Acme", country="IN", currency="INR", timezone="Asia/Kolkata", payroll_pack="india",
                          registration={}, rules={}, is_default=True)
        db.add(ent)
        db.commit()
        assert org_scope.entity_of(db, t.ravi).id == ent.id
    exits.save_settings(db, {"retirement_ages": {str(ent.id): 0}})
    assert exits.retirement_age_for(db, t.ravi) == 0
    exits.save_settings(db, {"retirement_ages": {str(ent.id): None}})
    assert exits.retirement_age_for(db, t.ravi) == 60


def test_settings_are_checked(db):
    for bad in ({"abandon_days": 31}, {"retirement_age": 30}, {"cover_months": {"holiday": 2}},
                {"cover_months": {"redundancy": 30}}, {"retirement_ages": {"99999": 60}}):
        with pytest.raises(HTTPException) as e:
            exits.save_settings(db, bad)
        assert e.value.status_code == 422
    s = exits.save_settings(db, {"abandon_days": 5, "retirement_age": 58, "cover_months": {"death": 12}})
    assert (s["abandon_days"], s["retirement_age"], s["cover_months"]["death"], s["cover_months"]["redundancy"]) == \
        (5, 58, 12, 3)


# ─────────────────────────────────────────────────────────────── cover after the exit

def test_health_cover_runs_on_after_redundancy_not_after_resignation(db):
    hr = make_employee(db, "Hr", role="admin")
    p = plan(db, hr, mandatory=True, eligibility={"exclude_esi": False})
    kept, gone = person(db, "Kept"), person(db, "Gone")
    assert benefits.enrol_eligible(db, p, date(2026, 11, 10)) >= 2
    lwd = date(2026, 11, 5)
    for e, kind in ((kept, "redundancy"), (gone, "resignation")):
        e.last_working_day = lwd
        db.add(ExitCase(employee_id=e.id, kind=kind, status="approved", last_day=lwd))
    db.commit()
    benefits.run_daily(db, date(2026, 11, 10))
    assert db.query(BenefitEnrolment).filter_by(employee_id=kept.id).one().to_date == date(2027, 2, 5)
    assert db.query(BenefitEnrolment).filter_by(employee_id=gone.id).one().to_date == lwd


# ─────────────────────────────────────────────────────────────── settlement

def test_redundancy_pay_and_notice_pay_in_lieu(db):
    from app.services import salary_structure
    t = team(db)
    lwd = TODAY - timedelta(days=1)
    p = compliance_routes.SettlementIn(employee_id=t.ravi.id, last_working_day=lwd, reason="redundancy",
                                       notice_pay_days=30)
    items, _, _ = compliance_routes._settlement(db, t.ravi, p)
    by = {i["code"]: i for i in items}
    assert by["notice_pay"]["amount"] == 26000.0
    basic = salary_structure.wages_monthly(db, t.ravi, lwd)
    worked, _ = india_compliance.retrenchment(basic, t.ravi.join_date.date(), lwd)
    assert by["redundancy"]["amount"] == worked and worked == round(basic * 15 / 26 * 8, 2)   # 7 y 7 m: 8 years
    with pytest.raises(ValidationError):
        compliance_routes.SettlementIn(employee_id=t.ravi.id, last_working_day=lwd, reason="redundancy",
                                       redundancy_amount=1000)
    p = compliance_routes.SettlementIn(employee_id=t.ravi.id, last_working_day=lwd, reason="redundancy",
                                       redundancy_amount=90000, redundancy_reason="Agreed with the union")
    line = next(i for i in compliance_routes._settlement(db, t.ravi, p)[0] if i["code"] == "redundancy")
    assert line["amount"] == 90000 and line["detail"].startswith("Changed by HR: Agreed with the union")
    assert india_compliance.retrenchment(10000, None, lwd)[0] == 0.0


# ─────────────────────────────────────────────────────────────── letters, meeting, notices

def test_acknowledgement_letter_meeting_invite_and_a_neutral_push(db, quiet):
    t = team(db)
    t.ravi.email = "ravi@example.test"
    db.add(EmployeeLoan(employee_id=t.ravi.id, kind="advance", amount=4000, instalment=1000,
                        start_year=TODAY.year, start_month=TODAY.month))
    db.commit()
    c = exits.resign(db, t.ravi, "relocation", None, None)
    exits.approve(db, c, t.hr, c.earliest_last_day, "none", None)
    doc = db.get(Document, c.letters["acknowledgement"])
    assert doc.document_type == "exit_acknowledgement_letter" and "4,000.00" in doc.html_content
    at = datetime.combine(TODAY + timedelta(days=3), time(15))
    exit_playbooks.save_meeting(db, c, t.hr, at, 45, "HR Room 2", "Bring the laptop", True)
    to, event, files = quiet.emails[-1]
    assert (to, event) == ("ravi@example.test", "exit_meeting") and files[0][0] == "exit-meeting.ics"
    ics = files[0][1].decode()
    assert "BEGIN:VEVENT" in ics and "SUMMARY:Exit meeting" in ics and "LOCATION:HR Room 2" in ics
    assert c.meeting["sent_at"] and "Exit meeting" in told(db, t.ravi)
    exit_playbooks.save_meeting(db, c, t.hr, at, 45, "HR Room 2", "Bring the laptop and the badge", False)
    assert c.meeting["sent_at"]                                            # only the note changed
    exit_playbooks.save_meeting(db, c, t.hr, at + timedelta(hours=1), 45, "HR Room 2", None, False)
    assert c.meeting["sent_at"] is None                                    # a new time: send it again
    exit_playbooks.save_meeting(db, c, t.hr, at, 45, "HR Room 2", "Bring the laptop", True)
    assert exit_playbooks.meetings_for(db, t.ravi, TODAY, TODAY + timedelta(days=7))[0][1] == at
    assert push.push_key("exit_update", "approval") == "exit_update"
    assert "Resignation" in told(db, t.boss)                               # pushed as "waiting for approval"
    hidden = exits.start_by_hr(db, t.hr, t.boss, "termination", None, TODAY + timedelta(days=9), confidential=True)
    with pytest.raises(AppError) as e:
        exit_playbooks.save_meeting(db, hidden, t.hr, at, 30, None, None, True)
    assert e.value.code == "exit_confidential"


def test_a_confidential_exit_past_its_last_day_ends_access_and_hr_tells_them(db):
    t = team(db)
    c = exits.start_by_hr(db, t.hr, t.ravi, "termination", None, TODAY - timedelta(days=1), confidential=True)
    assert exits.run_due(db) == 1
    db.refresh(c)
    assert c.status == "completed" and not t.ravi.is_active and not c.hidden
    note = db.query(Notification).filter(Notification.employee_id == t.hr2.id, Notification.title == "Access ended").one()
    assert "never released" in note.message and told(db, t.ravi) == []


def test_no_letter_reaches_their_documents_before_the_release(db):
    t = team(db)
    c = exits.start_by_hr(db, t.hr, t.ravi, "termination", None, TODAY - timedelta(days=2), confidential=True)
    with pytest.raises(AppError) as e:
        exits.make_letters(db, c, t.hr)
    assert e.value.code == "exit_confidential"
    made = exits.make_settlement(db, c, t.hr, "Settle before telling")
    api = client(db, {"u": t.hr2}, compliance_routes.router, exit_routes.router)
    assert api.post(f"/api/compliance/settlements/{made['settlement_id']}/approve").status_code == 200
    db.refresh(c)
    assert "final" not in (c.letters or {}) and db.query(Document).filter_by(employee_id=t.ravi.id).count() == 0
    from app.services import privacy
    assert privacy.my_data_sections(db, t.ravi)[0]["requests.json"]["final_settlements"] == []
    assert api.post(f"/api/exits/{c.id}/release").status_code == 200
    db.refresh(c)
    assert db.get(Document, c.letters["final"]).document_type == "final_settlement_letter"
    assert len(privacy.my_data_sections(db, t.ravi)[0]["requests.json"]["final_settlements"]) == 1
