"""Roadmap 34 J: learning (LMS): rules, due dates, the quiz (answers kept on the server), a pass setting the skill and
its expiry, renewal on expiry, reminders once, the induction flag on a punch (per company, off by default), the
certificate check, classroom sessions, journeys' "Assign course" step, the AI's draft questions, WhatsApp "My training".

    pytest tests/test_learning.py -v
"""
from datetime import date, datetime, time, timedelta

import pytest
from fastapi import HTTPException

from app.core.langs import LANGS
from app.models.attendance import AttendancePunch
from app.models.journey import Journey, JourneyTask
from app.models.learning import Course, CourseAssignment, CourseItem, CourseRule, QuizAttempt
from app.models.messaging import MessageLog
from app.models.notification import Notification
from app.models.org import LegalEntity
from app.models.shopfloor import EmployeeSkill, Skill
from app.services import journeys, learning, resume_parse
from app.services import wa_selfservice as wa
from test_punches import at, clock, db, make_employee, office, punch  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit
TODAY = date.today()


def course(db, hr, **kw):
    items = kw.pop("items", None)
    if items is None:
        items = [{"kind": "text", "title": "Read", "body": "Wear your helmet."},
                 {"kind": "question", "body": "Wear a helmet?", "q_kind": "single", "options": ["Yes", "No"], "answer": [0]},
                 {"kind": "question", "body": "Which are PPE?", "q_kind": "multi", "options": ["Gloves", "Shoes", "Phone"],
                  "answer": [0, 1]}]
    return learning.save_course(db, hr, None, {"title": kw.pop("title", "Safety basics"), "items": items, **kw})


def emp(db, name, **kw):
    e = make_employee(db, name, role=kw.pop("role", "employee"), manager=kw.pop("manager", None))
    for k, v in kw.items():
        setattr(e, k, v)
    db.commit()
    return e


@pytest.fixture
def hr(db):
    return make_employee(db, "Hr", role="admin")


def qid(c, n):
    return [it.id for it in c.items if it.kind == "question"][n]


def test_rules_assign_the_right_people(db, hr):
    c = course(db, hr)
    weld = emp(db, "Welder", designation="Welder", pay_basis="daily", join_date=datetime.combine(TODAY, time.min))
    clerk = emp(db, "Clerk", designation="Clerk", join_date=datetime.combine(TODAY, time.min))
    old = emp(db, "Oldtimer", designation="Welder", pay_basis="daily", join_date=datetime(2020, 1, 1))
    intern = emp(db, "Intern", employment_type="intern", join_date=datetime.combine(TODAY, time.min))
    future = emp(db, "Future", pay_basis="daily", join_date=datetime.combine(TODAY + timedelta(days=5), time.min))
    assert learning.worker_types_of(weld) == {"worker"} and learning.worker_types_of(clerk) == {"staff"}
    assert learning.worker_types_of(intern) == {"intern"}
    r = learning.save_rule(db, hr, None, {"course_id": c.id, "who": "new_joiners", "worker_types": ["worker"],
                                          "due_days": 3, "starts_on": TODAY - timedelta(days=10)})
    assert learning.apply_rules(db, TODAY) == 1
    got = {a.employee_id for a in db.query(CourseAssignment)}
    assert got == {weld.id}                       # not staff, not someone who joined before, not before joining
    assert learning.apply_rules(db, TODAY) == 0   # never twice
    r.who, r.worker_types, r.designations = "everyone", [], ["welder"]
    db.commit()
    learning.apply_rules(db, TODAY)
    assert {a.employee_id for a in db.query(CourseAssignment)} == {weld.id, old.id}
    ent = LegalEntity(name="Gulf Co", country="AE", currency="AED", timezone="Asia/Dubai", payroll_pack="uae",
                      weekend_days=[5], registration={}, rules={})
    db.add(ent)
    db.commit()
    r2 = learning.save_rule(db, hr, None, {"course_id": course(db, hr, title="Gulf only").id, "who": "everyone",
                                           "entity_ids": [ent.id]})
    assert learning.apply_rules(db, TODAY, rule=r2) == 0          # nobody works for that company
    assert future.id not in {a.employee_id for a in db.query(CourseAssignment)}


def test_due_dates(db, hr):
    c = course(db, hr)
    joined = TODAY - timedelta(days=2)
    e = emp(db, "Newbie", join_date=datetime.combine(joined, time.min))
    r = CourseRule(course_id=c.id, who="new_joiners", due_days=7, starts_on=TODAY - timedelta(days=30))
    assert learning.rule_due(r, e, TODAY) == joined + timedelta(days=7)
    r.who, r.starts_on = "everyone", TODAY
    old = emp(db, "Old", join_date=datetime(2019, 5, 1))
    assert learning.rule_due(r, old, TODAY) == TODAY + timedelta(days=7)
    r.starts_on = TODAY - timedelta(days=60)                        # matched late: N days from today
    assert learning.rule_due(r, old, TODAY) == TODAY + timedelta(days=7)
    out = learning.assign(db, hr, c, [old.id], None)
    a = db.query(CourseAssignment).filter_by(employee_id=old.id).one()
    assert out == {"assigned": 1, "skipped": 0} and a.due_on == TODAY + timedelta(days=learning.MANUAL_DUE_DAYS)
    assert learning.assign(db, hr, c, [old.id], None)["skipped"] == 1
    with pytest.raises(HTTPException):
        learning.assign(db, hr, c, [old.id], TODAY - timedelta(days=1))
    boss = emp(db, "Boss", role="manager")
    mine = emp(db, "Mine", manager=boss)
    assert learning.assign(db, boss, c, [mine.id], TODAY + timedelta(days=3))["assigned"] == 1
    with pytest.raises(HTTPException) as no:
        learning.assign(db, boss, c, [e.id])
    assert no.value.status_code == 403


def test_quiz_scoring_and_attempts_answers_stay_on_the_server(db, hr):
    c = course(db, hr)
    boss = emp(db, "Boss", role="manager")
    e = emp(db, "Ravi", manager=boss)
    learning.assign(db, hr, c, [e.id])
    a = db.query(CourseAssignment).one()
    view = learning.player(db, e, a)
    assert all("answer" not in it for it in view["items"]) and view["has_quiz"]
    with pytest.raises(HTTPException):
        learning.player(db, boss, a)                                # not theirs
    q1, q2 = qid(c, 0), qid(c, 1)
    assert learning.score_answers(c, {str(q1): [0], str(q2): [0]})[0] == 50      # multi: all the right ones
    learning.mark_seen(db, e, a, c.items[0].id)                     # the lessons before the quiz
    r = learning.submit_quiz(db, e, a, {str(q1): [0], str(q2): [0]})
    assert (r["score"], r["passed"], r["attempts_left"]) == (50, False, 2) and "correct" not in r
    learning.submit_quiz(db, e, a, {str(q1): [1]})
    with pytest.raises(HTTPException):
        learning.submit_quiz(db, e, a, {})                          # nothing answered: no attempt used
    r = learning.submit_quiz(db, e, a, {str(q2): [2]})
    assert r["attempts_left"] == 0 and a.status == "failed" and r["correct"] == {str(q1): [0], str(q2): [0, 1]}
    assert all("answer" in it for it in learning.player(db, e, a)["items"] if it["kind"] == "question")
    with pytest.raises(HTTPException):
        learning.submit_quiz(db, e, a, {str(q1): [0], str(q2): [0, 1]})
    learning.allow_retry(db, boss, a)
    r = learning.submit_quiz(db, e, a, {str(q1): [0], str(q2): [1, 0]})
    assert r["passed"] and r["score"] == 100 and a.status == "passed" and a.certificate_no == f"TRN-{TODAY.year}-{a.id:06d}"
    assert db.query(QuizAttempt).filter_by(assignment_id=a.id).count() == 4
    with pytest.raises(HTTPException):
        learning.submit_quiz(db, e, a, {})


def test_no_quiz_course_passes_when_everything_is_seen(db, hr):
    c = course(db, hr, items=[{"kind": "text", "body": "One"}, {"kind": "video", "url": "https://youtu.be/x"}])
    e = emp(db, "Sita")
    learning.assign(db, hr, c, [e.id])
    a = db.query(CourseAssignment).one()
    assert learning.mark_seen(db, e, a, c.items[0].id)["status"] == "in_progress"
    assert learning.mark_seen(db, e, a, c.items[1].id)["passed"] and a.status == "passed"


def test_a_pass_sets_the_skill_and_its_expiry(db, hr):
    fork = Skill(name="Forklift", needs_certificate=True)
    db.add(fork)
    db.commit()
    c = course(db, hr, title="Forklift", validity_months=12, skill_id=fork.id, skill_level=3)
    e = emp(db, "Driver")
    db.add(EmployeeSkill(employee_id=e.id, skill_id=fork.id, level=4))
    db.commit()
    learning.assign(db, hr, c, [e.id])
    a = db.query(CourseAssignment).one()
    learning.mark_seen(db, e, a, c.items[0].id)
    learning.submit_quiz(db, e, a, {str(qid(c, 0)): [0], str(qid(c, 1)): [0, 1]})
    s = db.query(EmployeeSkill).filter_by(employee_id=e.id).one()
    assert a.valid_until == learning.add_months(TODAY, 12) and s.certified_until == a.valid_until
    assert s.level == 4                                              # never lowered
    e2 = emp(db, "Driver2")
    learning.assign(db, hr, c, [e2.id])
    a2 = db.query(CourseAssignment).filter_by(employee_id=e2.id).one()
    learning.pass_assignment(db, a2, 80)
    db.commit()
    assert db.query(EmployeeSkill).filter_by(employee_id=e2.id).one().level == 3
    with pytest.raises(HTTPException):
        learning.save_course(db, hr, None, {"title": "Bad", "skill_id": fork.id})      # a level is needed


def test_reassigned_on_expiry(db, hr):
    c = course(db, hr, validity_months=12)
    e = emp(db, "Op")
    learning.assign(db, hr, c, [e.id])
    a = db.query(CourseAssignment).one()
    learning.pass_assignment(db, a, 90, when=datetime(2025, 1, 10, 9))
    db.commit()
    assert a.valid_until == date(2026, 1, 10)
    assert learning.run_daily(db, date(2025, 12, 1))["renewals"] == 0              # more than 30 days left
    out = learning.run_daily(db, date(2025, 12, 15))
    renew = db.query(CourseAssignment).filter_by(renewal_of_id=a.id).one()
    assert out["renewals"] == 1 and renew.due_on == date(2026, 1, 10) and renew.source == "renewal"
    assert learning.run_daily(db, date(2025, 12, 16))["renewals"] == 0             # once
    learning.run_daily(db, date(2026, 1, 11))
    assert a.status == "expired" and renew.status == "assigned"
    r = learning.save_rule(db, hr, None, {"course_id": c.id, "who": "everyone", "repeat": False})
    e2 = emp(db, "Op2")
    learning.apply_rules(db, TODAY, rule=r)
    a2 = db.query(CourseAssignment).filter_by(employee_id=e2.id).one()
    learning.pass_assignment(db, a2, 90, when=datetime.combine(TODAY - timedelta(days=350), time(9)))
    db.commit()
    learning.run_daily(db, TODAY)
    assert db.query(CourseAssignment).filter_by(renewal_of_id=a2.id).count() == 0    # the rule says no repeat


def test_reminders_are_sent_once(db, hr):
    c = course(db, hr)
    e = emp(db, "Ravi", phone="9876543210", whatsapp_opt_in=True)
    learning.assign(db, hr, c, [e.id], TODAY + timedelta(days=3))
    a = db.query(CourseAssignment).one()
    assert learning.reminder_level(a.due_on, TODAY) == (1, "soon")
    assert learning.reminder_level(a.due_on, a.due_on) == (2, "today")
    assert learning.reminder_level(a.due_on, a.due_on + timedelta(days=1)) == (10, "overdue")
    assert learning.reminder_level(a.due_on, a.due_on + timedelta(days=8)) == (11, "overdue")
    assert learning.reminder_level(a.due_on, TODAY - timedelta(days=1)) is None
    before = db.query(Notification).filter_by(employee_id=e.id).count()
    assert learning.run_daily(db, TODAY)["reminders"] == 1
    assert learning.run_daily(db, TODAY)["reminders"] == 0
    assert learning.run_daily(db, a.due_on)["reminders"] == 1
    assert learning.run_daily(db, a.due_on + timedelta(days=2))["reminders"] == 1
    assert learning.run_daily(db, a.due_on + timedelta(days=3))["reminders"] == 0
    assert db.query(Notification).filter_by(employee_id=e.id).count() == before + 3
    wa_logs = db.query(MessageLog).filter_by(employee_id=e.id, event="training_due").all()
    assert len(wa_logs) == 4 and "Safety basics" in wa_logs[-1].body            # assigned + 3 reminders


def test_induction_flag_on_a_punch_only_when_the_company_turns_it_on(db, hr, clock):
    c = course(db, hr, title="Safety induction", category="induction", required_before_work=True)
    boss = emp(db, "Boss", role="manager")
    e = emp(db, "Joiner", manager=boss)
    learning.assign(db, hr, c, [e.id], TODAY)
    punch(db, clock, e, "in", 10)
    p = db.query(AttendancePunch).filter_by(employee_id=e.id).one()
    assert not p.flagged                                            # off by default
    ent = LegalEntity(name="India Co", country="IN", currency="INR", timezone="Asia/Kolkata", payroll_pack="india",
                      weekend_days=[6], registration={}, rules={})
    db.add(ent)
    db.commit()
    office(db).entity_id = ent.id
    db.commit()
    learning.save_settings(db, {"induction_before_work": True, "induction_entity_ids": [ent.id + 1]})
    e2 = emp(db, "Joiner2", manager=boss)
    learning.assign(db, hr, c, [e2.id], TODAY)
    assert learning.induction_due(db, e2) is None                  # another company has it on
    learning.save_settings(db, {"induction_entity_ids": [ent.id]})
    assert learning.induction_due(db, e2) is not None
    punch(db, clock, e2, "in", 10, 5)
    p2 = db.query(AttendancePunch).filter_by(employee_id=e2.id).one()
    assert p2.flagged and "induction" in p2.flag_codes.split(",")
    assert db.query(Notification).filter_by(employee_id=boss.id).count() >= 1
    assert db.query(Notification).filter(Notification.employee_id == hr.id,
                                         Notification.title.like("%safety induction%")).count() == 1
    assert learning.my_summary(db, e2)["induction"]["id"] == learning.induction_due(db, e2).id
    a = learning.induction_due(db, e2)
    learning.pass_assignment(db, a, 100)
    db.commit()
    assert learning.induction_due(db, e2) is None and learning.my_summary(db, e2)["induction"] is None


def test_certificate_check_and_pdf(db, hr):
    c = course(db, hr, validity_months=6)
    e = emp(db, "Asha", language="hi")
    learning.assign(db, hr, c, [e.id])
    a = db.query(CourseAssignment).one()
    with pytest.raises(HTTPException):
        learning.certificate_pdf(db, a)
    learning.pass_assignment(db, a, 85)
    db.commit()
    num = a.certificate_no
    ok = learning.check_certificate(db, num, learning.cert_key(num))
    assert ok["found"] and ok["valid"] and ok["name"] == "Asha" and ok["course"] == "Safety basics"
    assert "score" not in ok
    assert learning.check_certificate(db, num, "0" * 12) == {"found": False, "number": num}
    assert learning.check_certificate(db, num, hr=True)["score"] == 85
    assert not learning.check_certificate(db, "TRN-1999-000001", hr=True)["found"]
    for lang in LANGS:
        assert learning.certificate_pdf(db, a, lang).startswith(b"%PDF")
    a.valid_until = TODAY - timedelta(days=1)
    db.commit()
    assert learning.check_certificate(db, num, learning.cert_key(num))["status"] == "expired"


def test_classroom_session_marks_a_pass(db, hr):
    c = course(db, hr)
    trainer = emp(db, "Trainer")
    w1, w2, other = emp(db, "Worker One"), emp(db, "Worker Two"), emp(db, "Other")
    learning.assign(db, hr, c, [w1.id])
    s = learning.save_session(db, hr, None, {"course_id": c.id, "trainer_id": trainer.id,
                                             "starts_at": f"{TODAY + timedelta(days=1)}T09:00",
                                             "minutes": 90, "employee_ids": [w1.id, w2.id]})
    assert len(s.attendees) == 2
    with pytest.raises(HTTPException):
        learning.mark_session(db, other, s, [{"employee_id": w1.id, "present": True}])
    with pytest.raises(HTTPException) as e:
        learning.mark_session(db, trainer, s, [{"employee_id": w1.id, "present": True}])
    assert e.value.status_code == 409                                       # not started yet
    s.starts_at = datetime.now() - timedelta(hours=2)
    db.commit()
    out = learning.mark_session(db, trainer, s, [{"employee_id": w1.id, "present": True, "score": 75},
                                                 {"employee_id": w2.id, "present": False}])
    assert out["passed"] == 1 and s.status == "done"
    a1 = db.query(CourseAssignment).filter_by(employee_id=w1.id).one()
    assert a1.status == "passed" and a1.score == 75 and a1.session_id == s.id and a1.certificate_no
    assert db.query(CourseAssignment).filter_by(employee_id=w2.id).count() == 0
    learning.mark_session(db, hr, s, [{"employee_id": w2.id, "present": True}])
    a2 = db.query(CourseAssignment).filter_by(employee_id=w2.id).one()
    assert a2.status == "passed" and a2.source == "session"
    assert learning.attendance_sheet_pdf(db, s).startswith(b"%PDF")


def test_journey_assign_course_step(db, hr):
    c = course(db, hr)
    e = emp(db, "Day One")
    j = Journey(kind="onboarding", employee_id=e.id, template_name="Joiners", anchor_date=TODAY, status="active")
    db.add(j)
    db.flush()
    t = JourneyTask(journey_id=j.id, sort=0, title="Safety course", owner="hr", type="assign_course", offset_days=0,
                    due_date=TODAY, config={"course_id": c.id, "due_days": 2}, status="open")
    db.add(t)
    db.commit()
    assert journeys.run_daily(db, TODAY)["auto"] == 1
    a = db.query(CourseAssignment).filter_by(employee_id=e.id).one()
    assert a.source == "journey" and a.due_on == TODAY + timedelta(days=2) and t.status == "done"
    assert t.evidence["assignment_id"] == a.id


def test_ai_drafts_questions(db, monkeypatch):
    calls = []

    def fake(db_, system, user, max_tokens=900):
        calls.append(user)
        return {"questions": [{"text": "What do you wear on the floor?", "kind": "single",
                               "options": ["Helmet", "Cap", "Nothing"], "answer": [0]},
                              {"text": "x", "options": ["a"], "answer": [0]},                    # dropped
                              {"text": "Which are exits?", "options": ["Door A", "Door B", "Window"], "answer": [0, 1]}]}
    monkeypatch.setattr(resume_parse, "ai_json", fake)
    got = learning.draft_questions(db, "Every worker wears a helmet and safety shoes. " * 3, 5)
    assert [q["q_kind"] for q in got] == ["single", "multi"] and got[1]["answer"] == [0, 1] and calls
    monkeypatch.setattr(resume_parse, "ai_json", lambda *a, **k: None)
    with pytest.raises(HTTPException) as down:
        learning.draft_questions(db, "Every worker wears a helmet and safety shoes. " * 3)
    assert down.value.status_code == 503


def test_whatsapp_my_training_in_english_and_hindi(db, hr):
    e = emp(db, "Ravi Kumar", phone="98765 43210", whatsapp_opt_in=True)
    wa.save_settings(db, {"enabled": True})
    first = wa.handle(db, "+919876543210", "hi", provider="test")[0]
    assert "m:training" not in [o[0] for o in first["options"]]      # nothing due: not in the menu
    assert "No training due" in wa.handle(db, "+919876543210", "training", provider="test")[0]["text"]
    c = course(db, hr, title="Fire safety", tr={"hi": {"title": "आग से सुरक्षा"}})
    learning.assign(db, hr, c, [e.id], TODAY + timedelta(days=5))
    m = wa.handle(db, "+919876543210", "menu", provider="test")[0]
    assert m["options"][0][0] == "m:training" and "1 course" in m["options"][0][2]
    out = wa.handle(db, "+919876543210", None, option_id="m:training", provider="test")[0]["text"]
    a = db.query(CourseAssignment).one()
    assert "Fire safety" in out and "due" in out and ("/learning/" in out or "Learning" in out)
    e.language = "hi"
    db.commit()
    hi = wa.handle(db, "+919876543210", "ट्रेनिंग", provider="test")[0]["text"]
    assert "आग से सुरक्षा" in hi and "आपकी ट्रेनिंग" in hi
    assert a.status == "assigned"
    for lang in LANGS:
        assert len(wa._t(lang, "m:training")) <= 24 and len(wa._t(lang, "d:training", n=12)) <= 72
    wa.save_settings(db, {"features": {"training": False}})
    assert "m:training" not in [o[0] for o in wa.handle(db, "+919876543210", "menu", provider="test")[0]["options"]]


def test_inbox_and_summary(db, hr):
    c = course(db, hr, required_before_work=True)
    e = emp(db, "Ravi")
    learning.assign(db, hr, c, [e.id], TODAY + timedelta(days=1))
    items = learning.inbox_items(db, e)
    assert items[0]["kind"] == "course" and items[0]["link"].startswith("/learning/") and "first shift" in items[0]["subtitle"]
    s = learning.my_summary(db, e)
    assert s["open"] == 1 and s["induction"] is None                 # the company rule is off
    rep = learning.report(db)
    assert rep["total"]["assigned"] == 1 and rep["by_course"][0]["pct"] == 0
    assert learning.export(db)[:2] == b"PK"
    learning.save_course(db, hr, c, {"items": [{"kind": "video", "title": "Clip"}]})
    it = db.query(CourseItem).filter_by(course_id=c.id).one()
    with pytest.raises(HTTPException) as bad:
        learning.add_file(db, it, "x.pdf", b"%PDF-1.4")
    assert bad.value.status_code == 415
    assert learning.delete_course(db, hr, c)["deactivated"] and db.get(Course, c.id).is_active is False
