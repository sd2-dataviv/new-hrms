"""Roadmap §66 phase 1: an offer above the band is signed by someone other than its maker; applicants without a
phone get e-mail; a course with an outside link and no quiz is marked complete by HR, not passed by opening it.

    pytest tests/test_phase1_66.py -v
"""
from datetime import date, timedelta

import pytest
from fastapi import HTTPException
from starlette.exceptions import HTTPException as HttpError

from app.models.audit_log import AuditLog
from app.models.learning import CourseAssignment
from app.models.location import Location
from app.models.messaging import MessageLog
from app.models.notification import Notification
from app.models.recruit import RecruitMessage, Vacancy
from app.routers import letters
from app.services import alert_service, learning, messaging, signatories
from app.services import candidates as cand
from app.services import recruit_applicants as ra
from app.services import recruit_core as rc
from app.services import recruit_interviews as ri
from signing import SIG
from test_learning import course, emp
from test_punches import db, make_employee  # noqa: F401  (fixture)
from test_signatories_48 import setup as letter_setup

pytestmark = pytest.mark.unit
TODAY = date.today()


@pytest.fixture(autouse=True)
def offers_dir(monkeypatch, tmp_path):
    monkeypatch.setattr(cand, "OFFERS_DIR", str(tmp_path / "offers"))


@pytest.fixture
def phone_sent(monkeypatch):
    out = []
    monkeypatch.setattr(messaging, "notify_phone", lambda db, phone, country, event, **kw: out.append(phone))
    return out


# ─────────────────────────────────────────────── offer above the band

def band_world(db, pay=50_000, vacancy=True):
    ent, hr, boss, other, c = letter_setup(db)
    c.monthly_salary = pay
    s_boss = signatories.add(db, hr, ent.id, boss.id, "Director", "Board resolution")
    s_hr = signatories.add(db, hr, ent.id, hr.id, "HR Head", "Board resolution")
    if vacancy:
        v = Vacancy(code="V-0101", entity_id=ent.id, location_id=c.location_id, designation="Engineer",
                    title="Engineer", openings=1, status="open", pay_basis="monthly", pay_min=30_000, pay_max=40_000)
        db.add(v)
        db.flush()
        a, _ = rc.upsert_applicant(db, ent.id, name=c.name, phone=c.phone, consent=True)
        app, _ = rc.apply(db, a, v, source="careers")
        app.candidate_id = c.id
    db.commit()
    return ent, hr, boss, c, s_boss, s_hr


def test_band_text_no_longer_promises_an_approval_that_never_came():
    v = Vacancy(pay_basis="monthly", currency="INR", pay_min=30_000, pay_max=40_000)
    above = ri.above_band(v, {"pay_basis": "monthly", "monthly_salary": 50_000})
    assert "authorised signatory other than the person who makes the offer" in above
    assert "will need approval" not in above
    assert ri.band_warning(v, {"pay_basis": "monthly", "monthly_salary": 50_000}) == above
    assert ri.above_band(v, {"pay_basis": "monthly", "monthly_salary": 20_000}) is None       # below: a warning only
    assert "below this job's band" in ri.band_warning(v, {"pay_basis": "monthly", "monthly_salary": 20_000})


def test_above_band_the_maker_cannot_sign_another_signatory_approves(db):
    ent, hr, boss, c, s_boss, s_hr = band_world(db)
    o = cand.make_offer(db, c, hr, None, 7)
    assert "above this job's band" in o.terms["above_band"]
    assert "above_band" not in cand.candidate_view(o)["terms"]                   # the candidate never sees it
    with pytest.raises(HttpError) as e:
        signatories.ask(db, o, hr, signatories.pick(db, c, hr, s_hr.id))
    assert e.value.status_code == 409 and e.value.code == "band_needs_other_signatory"
    db.rollback()
    signatories.ask(db, o, hr, signatories.pick(db, c, hr, s_boss.id))
    db.commit()
    assert any("pay above band" in x["subtitle"] for x in signatories.inbox_items(db, boss))
    note = db.query(Notification).filter_by(employee_id=boss.id, link=f"/letters/{o.id}").one()
    assert "above this job's band" in note.message
    assert "above this job's band" in letters._view(db, o)["above_band"]
    signatories.sign(db, o, boss, cand.drawing_bytes(SIG))
    assert o.terms["sign"]["above_band_seen"]
    cand.send_offer(db, o, hr, "https://hr.example")
    assert o.status == "sent"


def test_the_maker_signing_a_draft_is_stopped_at_sign_and_at_send(db):
    ent, hr, boss, c, s_boss, s_hr = band_world(db)
    o = cand.make_offer(db, c, hr, None, 7)
    who = signatories.pick(db, c, hr, s_hr.id)
    o.terms = {**o.terms, "signatory": who, "sign": {"status": "waiting", "asked_by": hr.id}}   # chosen before the rule
    db.commit()
    with pytest.raises(HttpError) as e:
        signatories.sign(db, o, hr, cand.drawing_bytes(SIG))
    assert e.value.code == "band_needs_other_signatory"
    db.rollback()
    o.terms = {**o.terms, "sign": {"status": "signed", "asked_by": hr.id}}                     # signed before the rule
    db.commit()
    with pytest.raises(HttpError) as e:
        cand.send_offer(db, o, hr, "https://hr.example")
    assert e.value.code == "band_needs_other_signatory"


def test_a_draft_from_before_the_rule_is_checked_when_sent(db):
    ent, hr, boss, c, s_boss, s_hr = band_world(db)
    o = cand.make_offer(db, c, hr, None, 7)
    t = {k: v for k, v in o.terms.items() if k != "above_band"}
    o.terms = {**t, "signatory": signatories.pick(db, c, hr, s_hr.id), "sign": {"status": "signed"}}
    db.commit()
    with pytest.raises(HttpError) as e:
        cand.send_offer(db, o, hr, "https://hr.example")
    assert e.value.code == "band_needs_other_signatory"


@pytest.mark.parametrize("pay, vacancy", [(35_000, True), (90_000, False)])
def test_within_band_or_without_a_vacancy_the_maker_may_sign_as_before(db, pay, vacancy):
    ent, hr, boss, c, s_boss, s_hr = band_world(db, pay=pay, vacancy=vacancy)
    o = cand.make_offer(db, c, hr, None, 7, signatory_id=s_hr.id)
    assert "above_band" not in o.terms
    signatories.sign(db, o, hr, cand.drawing_bytes(SIG))
    cand.send_offer(db, o, hr, "https://hr.example")
    assert o.status == "sent"


# ─────────────────────────────────────────────── e-mail to applicants without a phone

def applicant_world(db, **kw):
    from app.models.org import LegalEntity
    ent = LegalEntity(name="Shreeji", country="IN", currency="INR", timezone="Asia/Kolkata", payroll_pack="india",
                      is_default=True)
    db.add(ent)
    db.flush()
    loc = db.query(Location).first()
    loc.entity_id = ent.id
    v = Vacancy(code="V-0201", entity_id=ent.id, location_id=loc.id, designation="Clerk", title="Clerk", openings=1,
                status="open")
    db.add(v)
    db.flush()
    a, _ = rc.upsert_applicant(db, ent.id, name="Asha Rao", consent=True, **kw)
    app, _ = rc.apply(db, a, v, source="careers")
    db.commit()
    return ent, a, app


def test_no_phone_the_message_goes_by_email_and_the_thread_says_so(db, monkeypatch, phone_sent):
    monkeypatch.setattr(messaging, "settings_of", lambda db: {"provider": "test"})
    ent, a, app = applicant_world(db, email="asha@example.test", language="hi")
    m = rc.tell(db, a, "Your interview is on Monday.", application=app)
    log = db.query(MessageLog).filter_by(channel="email").one()
    assert log.to == "asha@example.test" and log.status == "test" and log.body == "Your interview is on Monday."
    assert m.channel == "email" and m.meta == {"delivery": "test"} and phone_sent == []
    view = ra.application_view(db, app)
    assert [x["delivery"] for x in view["messages"] if x["id"] == m.id] == ["test"]


def test_email_failures_and_no_contact_are_marked_not_sent(db, monkeypatch, phone_sent):
    monkeypatch.setattr(messaging, "settings_of", lambda db: {"provider": "meta"})
    sent = []

    def no_smtp(to, subject, body, attachments=None):
        sent.append(subject)
        return False
    monkeypatch.setattr(alert_service, "_send_email", no_smtp)
    ent, a, app = applicant_world(db, email="asha@example.test")
    assert rc.tell(db, a, "Hello", application=app).meta == {"delivery": "failed"}
    assert sent == ["A message from Shreeji"]
    assert db.query(MessageLog).filter_by(channel="email").one().status == "failed"
    a.email = None
    db.commit()
    assert rc.tell(db, a, "Hello again", application=app).meta == {"delivery": "no_contact"}


def test_with_a_phone_nothing_changes(db, monkeypatch, phone_sent):
    ent, a, app = applicant_world(db, phone="+919876543210", email="asha@example.test")
    m = rc.tell(db, a, "Hello", application=app)
    assert phone_sent == [a.phone] and m.channel == "whatsapp" and m.meta is None
    assert db.query(MessageLog).filter_by(channel="email").count() == 0
    assert db.query(RecruitMessage).count() >= 1


# ─────────────────────────────────────────────── outside-link courses

def link_course(db, hr):
    return course(db, hr, title="SV University: Customer Care",
                  items=[{"kind": "text", "body": "Do the course on the LMS."},
                         {"kind": "link", "url": "https://lms.example.test/course/42"}])


def test_opening_every_item_of_a_link_course_does_not_pass_it(db):
    hr = make_employee(db, "Hr", role="admin")
    c = link_course(db, hr)
    e = emp(db, "Sita")
    learning.assign(db, hr, c, [e.id], TODAY + timedelta(days=5))
    a = db.query(CourseAssignment).one()
    for it in c.items:
        out = learning.mark_seen(db, e, a, it.id)
    assert out["passed"] is False and a.status == "in_progress"
    row = learning.assignment_row(a)
    assert row["hr_marks"] is True and row["all_seen"] is True
    assert learning.player(db, e, a)["hr_marks"] is True                       # the learner sees why


def test_hr_marks_it_complete_with_a_note_and_it_is_audited(db):
    hr = make_employee(db, "Hr", role="admin")
    hr2 = make_employee(db, "Hr2", role="admin")
    c = link_course(db, hr)
    e = emp(db, "Sita")
    learning.assign(db, hr, c, [e.id, hr.id])
    a = db.query(CourseAssignment).filter_by(employee_id=e.id).one()
    learning.mark_completed(db, hr, a, "Certificate seen on the LMS")
    assert a.status == "passed" and a.certificate_no and a.completed_at
    log = db.query(AuditLog).filter_by(action="course_marked_completed").one()
    assert log.details["note"] == "Certificate seen on the LMS" and log.details["employee_id"] == e.id
    with pytest.raises(HTTPException) as err:                                     # passed: not open any more
        learning.mark_completed(db, hr, a, "Again")
    assert err.value.status_code == 409
    own = db.query(CourseAssignment).filter_by(employee_id=hr.id).one()
    with pytest.raises(HTTPException) as err:                                     # not your own course
        learning.mark_completed(db, hr, own, "Mine")
    assert err.value.status_code == 403
    learning.mark_completed(db, hr2, own, "Seen by another HR person")
    assert own.status == "passed"


def test_a_course_with_a_quiz_or_no_link_is_not_marked_by_hr(db):
    hr = make_employee(db, "Hr", role="admin")
    e = emp(db, "Sita")
    quiz = course(db, hr, title="With quiz", items=[{"kind": "link", "url": "https://lms.example.test/1"},
                                                   {"kind": "question", "body": "Done?", "q_kind": "single",
                                                    "options": ["Yes", "No"], "answer": [0]}])
    plain = course(db, hr, title="Plain", items=[{"kind": "text", "body": "Read this."}])
    learning.assign(db, hr, quiz, [e.id])
    learning.assign(db, hr, plain, [e.id])
    for c in (quiz, plain):
        a = db.query(CourseAssignment).filter_by(course_id=c.id).one()
        assert learning.assignment_row(a)["hr_marks"] is False
        with pytest.raises(HTTPException) as err:
            learning.mark_completed(db, hr, a, "Seen")
        assert err.value.status_code == 409
    a = db.query(CourseAssignment).filter_by(course_id=plain.id).one()
    assert learning.mark_seen(db, e, a, plain.items[0].id)["passed"] is True                # unchanged


def test_no_reminder_while_the_course_waits_for_hr(db):
    hr = make_employee(db, "Hr", role="admin")
    c = link_course(db, hr)
    done, todo = emp(db, "Done"), emp(db, "Todo")
    learning.assign(db, hr, c, [done.id, todo.id], TODAY)
    a = db.query(CourseAssignment).filter_by(employee_id=done.id).one()
    for it in c.items:
        learning.mark_seen(db, done, a, it.id)
    before = max([n.id for n in db.query(Notification)] or [0])                  # the "assigned" notes are older
    learning.run_daily(db, TODAY)
    told = {n.employee_id for n in db.query(Notification).filter(Notification.id > before,
                                                                  Notification.link.like("/learning%"))}
    assert todo.id in told and done.id not in told


def test_the_route_needs_a_note(db):
    from fastapi.testclient import TestClient

    from app.core.dependencies import get_current_user
    from app.routers import learning as routes
    from test_file_links_48 import _api
    hr = make_employee(db, "Hr", role="admin")
    c = link_course(db, hr)
    e = emp(db, "Sita")
    learning.assign(db, hr, c, [e.id])
    a = db.query(CourseAssignment).one()
    app = _api(db, routes.router)
    who = {"u": hr}
    app.dependency_overrides[get_current_user] = lambda: who["u"]
    api = TestClient(app)
    assert api.post(f"/api/learning/admin/assignments/{a.id}/complete", json={"note": ""}).status_code == 422
    r = api.post(f"/api/learning/admin/assignments/{a.id}/complete", json={"note": "Certificate seen"})
    assert r.status_code == 200 and r.json()["status"] == "passed"
    who["u"] = e
    assert api.post(f"/api/learning/admin/assignments/{a.id}/complete", json={"note": "Me"}).status_code == 403
