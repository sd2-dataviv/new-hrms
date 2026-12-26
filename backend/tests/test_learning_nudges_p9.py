"""§75 (§66 phase 9): learning nudges. HR's reminder rules (steps, channels, escalation), once per step under two
runs, catch-up, the send hour, opt-out of optional courses, opened from the link, the delivery report, Meta's
delivered / read, Run Now for the HR's people, how a pass came, self-started courses becoming real ones.

    pytest tests/test_learning_nudges_p9.py -v
"""
import importlib.util
import json
import os
from datetime import date, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from app.core.errors import AppError
from app.models.app_setting import AppSetting
from app.models.employee import NO_EMAIL_DOMAIN
from app.models.learning import CourseAssignment
from app.models.learning_nudges import LearningLease, LearningNudge
from app.models.messaging import MessageLog
from app.models.notification import Notification
from app.services import learning, learning_nudges as nudges, org_scope
from app.services import wa_selfservice as wa
from test_learning import course, emp, hr  # noqa: F401  (fixture)
from test_org_scope import org  # noqa: F401  (fixture)
from test_punches import clock, db, make_employee  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit
TODAY = date.today()
TEXT = [{"kind": "text", "title": "Read", "body": "Lift with your legs."}]


def rule(db, hr, **kw):
    data = {"name": "Example", "before_days": [7], "on_due": False, "overdue_every": 3, "channels": ["app", "email"],
            "escalations": [{"after": 2, "to": "hr", "channels": ["app", "email"]}], **kw}
    return nudges.save_rule(db, hr, None, data)


def optional(db, hr, **kw):
    return course(db, hr, title=kw.pop("title", "Excel tips"), category="skill", items=TEXT + [
        {"kind": "question", "body": "Sum?", "q_kind": "single", "options": ["=SUM", "=ADD"], "answer": [0]}], **kw)


def given(db, hr, c, e, due):
    learning.assign(db, hr, c, [e.id], due)
    return db.query(CourseAssignment).filter_by(employee_id=e.id, course_id=c.id).one()


def steps(db, a, who=None):
    q = db.query(LearningNudge).filter_by(assignment_id=a.id)
    if who is not None:
        q = q.filter_by(recipient_id=who.id)
    return sorted((r.step, r.channel) for r in q)


# ─────────────────────────────────────────────── the rule in the requirement

def test_seven_before_every_three_overdue_email_and_app_hr_after_two(db, hr):
    r = rule(db, hr)
    c = course(db, hr, nudge_rule_id=r.id)
    e = emp(db, "Ravi")
    due = TODAY + timedelta(days=10)
    a = given(db, hr, c, e, due)
    assert nudges.run(db, due - timedelta(days=8))["reminders"] == 0
    assert nudges.run(db, due - timedelta(days=7))["reminders"] == 1
    assert nudges.run(db, due - timedelta(days=7))["reminders"] == 0           # once
    assert nudges.run(db, due)["reminders"] == 0                                # no "on the day" in this rule
    assert nudges.run(db, due + timedelta(days=1))["reminders"] == 1            # overdue 1
    assert nudges.run(db, due + timedelta(days=3))["reminders"] == 0
    assert nudges.run(db, due + timedelta(days=4))["reminders"] == 1            # overdue 2
    assert nudges.run(db, due + timedelta(days=6))["escalations"] == 0          # HR waits one interval
    out = nudges.run(db, due + timedelta(days=7))
    assert out["reminders"] == 1 and out["escalations"] == 2                    # overdue 3; HR by app and e-mail
    assert steps(db, a, e) == [("before:7", "app"), ("before:7", "email"), ("overdue:1", "app"),
                               ("overdue:1", "email"), ("overdue:2", "app"), ("overdue:2", "email"),
                               ("overdue:3", "app"), ("overdue:3", "email")]
    assert steps(db, a, hr) == [("esc:0", "app"), ("esc:0", "email")]
    assert nudges.run(db, due + timedelta(days=8))["escalations"] == 0          # once
    note = db.query(Notification).filter_by(employee_id=hr.id).order_by(Notification.id.desc()).first()
    assert note.title == "Training overdue: Ravi" and "Safety basics" in note.message
    mail = db.query(MessageLog).filter_by(employee_id=hr.id, event="training_escalation").one()
    assert mail.channel == "email" and mail.status == "test"
    learner_mail = db.query(MessageLog).filter_by(employee_id=e.id, channel="email").all()
    assert len(learner_mail) == 4 and learner_mail[0].body.startswith("Training due soon: Safety basics")


def test_standard_steps_and_the_old_days():
    due = date(2026, 3, 10)
    std = nudges.STANDARD
    at = lambda d: (nudges.current_step(std, due, d) or (None, None))[1]  # noqa: E731
    assert at(due - timedelta(days=4)) is None and at(due - timedelta(days=3)) == "before:3"
    assert at(due) == "due" and at(due + timedelta(days=1)) == "overdue:1"
    assert at(due + timedelta(days=7)) == "overdue:1" and at(due + timedelta(days=8)) == "overdue:2"
    assert at(due + timedelta(days=15)) == "overdue:3"
    assert nudges.esc_day(std, due, std["escalations"][0]) == due + timedelta(days=1)
    capped = {**std, "overdue_max": 2}
    assert nudges.current_step(capped, due, due + timedelta(days=40))[1] == "overdue:2"


def test_missed_days_send_only_the_latest_step_and_not_before_it_was_given(db, hr):
    r = rule(db, hr, before_days=[7, 3], on_due=True, escalations=[])
    c = course(db, hr, nudge_rule_id=r.id)
    e = emp(db, "Late")
    due = TODAY + timedelta(days=10)
    a = given(db, hr, c, e, due)
    nudges.run(db, due)
    assert {s for s, _ in steps(db, a)} == {"due"}
    soon = given(db, hr, course(db, hr, title="Soon", nudge_rule_id=r.id), e, TODAY + timedelta(days=1))
    assert nudges.run(db, TODAY)["reminders"] == 0                               # before:7 / before:3 days were earlier
    assert steps(db, soon) == []


# ─────────────────────────────────────────────── once per step

def test_a_second_claim_of_the_same_step_gets_nothing(db, hr):
    c = course(db, hr)
    e = emp(db, "Twice")
    a = given(db, hr, c, e, TODAY)
    std = nudges.default_rule(db)
    first = nudges._claim(db, a, "due", std, [(e.id, "app")], learner=True)
    assert first and first[0].status == "sending" and first[0].token
    assert nudges._claim(db, a, "due", std, [(e.id, "app")], learner=True) is None
    assert nudges.run(db, TODAY)["reminders"] == 0                               # claimed by "another run"


def test_a_row_left_sending_fails_and_is_never_sent_again(db, hr):
    c = course(db, hr)
    e = emp(db, "Stuck")
    a = given(db, hr, c, e, TODAY)
    db.add(LearningNudge(assignment_id=a.id, employee_id=e.id, course_id=c.id, step="due", recipient_id=e.id,
                         channel="app", status="sending", claimed_at=datetime.utcnow() - timedelta(hours=2)))
    db.commit()
    before = db.query(Notification).filter_by(employee_id=e.id).count()
    nudges.run(db, TODAY)
    row = db.query(LearningNudge).filter_by(assignment_id=a.id, step="due").one()
    assert row.status == "failed" and row.reason == "Stopped before sending"
    assert db.query(Notification).filter_by(employee_id=e.id).count() == before


def test_a_channel_added_later_starts_at_the_next_step(db, hr):
    r = rule(db, hr, before_days=[3], on_due=True, channels=["app"], escalations=[])
    c = course(db, hr, nudge_rule_id=r.id)
    e = emp(db, "Chan")
    due = TODAY + timedelta(days=5)
    a = given(db, hr, c, e, due)
    nudges.run(db, due - timedelta(days=3))
    nudges.save_rule(db, hr, r, {"channels": ["app", "email"]})
    assert nudges.run(db, due - timedelta(days=3))["reminders"] == 0
    nudges.run(db, due)
    assert steps(db, a) == [("before:3", "app"), ("due", "app"), ("due", "email")]


def test_an_escalation_goes_once_per_assignment_even_after_the_manager_changes(db, hr):
    m1, m2 = emp(db, "Boss1", role="manager"), emp(db, "Boss2", role="manager")
    e = emp(db, "Worker", manager=m1)
    a = given(db, hr, course(db, hr), e, TODAY)
    nudges.run(db, TODAY + timedelta(days=1))
    assert steps(db, a, m1) == [("esc:0", "app")]
    e.reporting_manager_id = m2.id
    db.commit()
    nudges.run(db, TODAY + timedelta(days=9))
    assert steps(db, a, m2) == []


def test_from_the_scheduler_a_step_waits_for_the_rules_hour_in_site_time(db, hr, clock):
    e = emp(db, "Morning")
    a = given(db, hr, course(db, hr), e, TODAY)
    clock(datetime.combine(TODAY, datetime.min.time()).replace(hour=8, minute=30))
    assert nudges.run(db)["reminders"] == 0
    clock(datetime.combine(TODAY, datetime.min.time()).replace(hour=9, minute=5))
    assert nudges.run(db)["reminders"] == 1 and {s for s, _ in steps(db, a)} == {"due"}


# ─────────────────────────────────────────────── channels

def test_a_channel_that_cannot_reach_the_person_is_skipped_with_the_reason(db, hr):
    r = rule(db, hr, before_days=[], on_due=True, channels=["app", "whatsapp", "email"], escalations=[])
    e = emp(db, "Noemail", email=f"x1@{NO_EMAIL_DOMAIN}", phone="9876543210", whatsapp_opt_in=False)
    a = given(db, hr, course(db, hr, nudge_rule_id=r.id), e, TODAY)
    assert nudges.run(db, TODAY)["reminders"] == 1
    got = {x.channel: (x.status, x.reason) for x in db.query(LearningNudge).filter_by(assignment_id=a.id)}
    assert got["app"] == ("sent", None)
    assert got["email"] == ("skipped", "No e-mail address")
    assert got["whatsapp"] == ("skipped", "Did not say yes to WhatsApp / SMS")


def test_only_email_and_no_address_falls_back_to_the_app(db, hr):
    r = rule(db, hr, before_days=[], on_due=True, channels=["email"], escalations=[])
    e = emp(db, "Shopfloor", email=f"x2@{NO_EMAIL_DOMAIN}")
    a = given(db, hr, course(db, hr, nudge_rule_id=r.id), e, TODAY)
    assert nudges.run(db, TODAY)["reminders"] == 1
    got = {x.channel: (x.status, x.reason) for x in db.query(LearningNudge).filter_by(assignment_id=a.id)}
    assert got == {"email": ("skipped", "No e-mail address"),
                   "app": ("sent", "Other channels could not reach the person")}


def test_email_not_set_up_is_skipped_not_failed(db, hr):
    db.add(AppSetting(key="messaging", value=json.dumps({"provider": "twilio"})))
    db.commit()
    r = rule(db, hr, before_days=[], on_due=True, channels=["app", "email"], escalations=[])
    e = emp(db, "Mailer")
    a = given(db, hr, course(db, hr, nudge_rule_id=r.id), e, TODAY)
    nudges.run(db, TODAY)
    got = {x.channel: (x.status, x.reason) for x in db.query(LearningNudge).filter_by(assignment_id=a.id)}
    assert got["email"] == ("skipped", "E-mail is not set up") and got["app"][0] == "sent"


# ─────────────────────────────────────────────── opt-out (L4)

def test_an_optional_course_can_be_turned_off_and_on_a_mandatory_one_cannot(db, hr):
    e = emp(db, "Choosy")
    opt = optional(db, hr)
    must = course(db, hr, title="POSH", category="posh")
    assert opt.mandatory is False and must.mandatory is True
    a = given(db, hr, opt, e, TODAY + timedelta(days=3))
    b = given(db, hr, must, e, TODAY + timedelta(days=3))
    with pytest.raises(AppError) as err:
        nudges.set_reminders(db, e, must.id, False)
    assert err.value.status_code == 409 and err.value.code == "mandatory_course"
    nudges.set_reminders(db, e, opt.id, False)
    nudges.run(db, TODAY + timedelta(days=3))
    assert steps(db, a) == [] and steps(db, b) != []
    assert nudges.run(db, TODAY + timedelta(days=4))["reminders"] == 1          # the mandatory one's overdue
    nudges.set_reminders(db, e, opt.id, True)
    nudges.run(db, TODAY + timedelta(days=4))
    assert {s for s, _ in steps(db, a)} == {"overdue:1"}                        # back on: from the next step
    with pytest.raises(AppError):
        nudges.set_reminders(db, emp(db, "Stranger"), opt.id, False)            # not their course


def test_an_opted_out_optional_course_gets_no_renewal_notice(db, hr):
    e = emp(db, "Renewer")
    c = optional(db, hr, validity_months=1)
    a = given(db, hr, c, e, TODAY + timedelta(days=3))
    learning.pass_assignment(db, a, 100, via="quiz")
    db.commit()
    nudges.set_reminders(db, e, c.id, False)
    before = db.query(Notification).filter_by(employee_id=e.id).count()
    learning.run_daily(db, a.valid_until - timedelta(days=10))
    assert db.query(CourseAssignment).filter_by(renewal_of_id=a.id).count() == 1
    assert db.query(Notification).filter_by(employee_id=e.id).count() == before
    assert nudges.opted_out(db, e.id, c.id)


# ─────────────────────────────────────────────── opened, the report

def test_opened_from_the_link_counts_once_and_only_for_its_recipient(db, hr):
    e, other = emp(db, "Opener"), emp(db, "Other")
    a = given(db, hr, course(db, hr), e, TODAY)
    nudges.run(db, TODAY)
    row = db.query(LearningNudge).filter_by(assignment_id=a.id, channel="app").one()
    note = db.get(Notification, row.notification_id)
    assert note.link == f"/learning/{a.id}?n={row.token}"
    with pytest.raises(AppError) as err:
        nudges.mark_opened(db, other, row.token)
    assert err.value.status_code == 404
    assert nudges.mark_opened(db, e, row.token) == {"opened": True, "assignment_id": a.id}
    first = db.get(LearningNudge, row.id).opened_at
    nudges.mark_opened(db, e, row.token)
    assert db.get(LearningNudge, row.id).opened_at == first


def test_the_report_counts_per_course_and_channel(db, hr):
    r = rule(db, hr, before_days=[], on_due=True, channels=["app", "email", "whatsapp"],
             escalations=[{"after": 0, "to": "hr", "channels": ["app"]}])
    c = course(db, hr, nudge_rule_id=r.id)
    e1 = emp(db, "Asha", phone="9876543210", whatsapp_opt_in=True)
    e2 = emp(db, "Bala", email=f"b@{NO_EMAIL_DOMAIN}")
    for e in (e1, e2):
        given(db, hr, c, e, TODAY)
    nudges.run(db, TODAY)
    nudges.run(db, TODAY + timedelta(days=1))                                   # overdue + one HR message for both
    tok = db.query(LearningNudge).filter_by(employee_id=e1.id, channel="app", step="due").one().token
    nudges.mark_opened(db, e1, tok)
    rep = nudges.report(db, TODAY - timedelta(days=1), TODAY + timedelta(days=1))
    rows = {(x["channel"], x["kind"]): x for x in rep["rows"]}
    assert rep["test_mode"] is True
    app = rows[("app", "reminder")]
    assert (app["sent"], app["delivered"], app["opened"], app["failed"]) == (4, 4, 1, 0)
    assert rows[("email", "reminder")]["sent"] == 2 and rows[("email", "reminder")]["skipped"] == 2
    assert rows[("email", "reminder")]["delivered"] is None                    # SMTP gives no receipt
    assert rows[("whatsapp", "reminder")]["sent"] == 2 and rows[("whatsapp", "reminder")]["skipped"] == 2
    assert rows[("app", "escalation")]["sent"] == 1                            # one message for both people
    people = nudges.report_people(db, TODAY - timedelta(days=1), TODAY + timedelta(days=1), channel="email",
                                  status="skipped")
    assert {p["name"] for p in people} == {"Bala"} and people[0]["reason"] == "No e-mail address"
    assert nudges.export(db, TODAY - timedelta(days=1), TODAY + timedelta(days=1))[:2] == b"PK"


def test_meta_statuses_are_kept_and_never_go_back(db):
    e = make_employee(db, "Wa")
    log = MessageLog(employee_id=e.id, channel="whatsapp", to="+919800000000", event="training_due", body="x",
                     provider="meta", provider_id="wamid.1", status="sent")
    other = MessageLog(employee_id=e.id, channel="whatsapp", to="+919800000000", event="training_due", body="x",
                       provider="meta", provider_id="wamid.2", status="sent")
    db.add_all([log, other])
    db.commit()
    wa.statuses(db, [{"id": "wamid.1", "status": "read"}])
    wa.statuses(db, [{"id": "wamid.1", "status": "delivered"}, {"id": "wamid.1", "status": "failed", "error": "x"}])
    wa.statuses(db, [{"id": "wamid.2", "status": "delivered"}])
    assert db.get(MessageLog, log.id).status == "read" and db.get(MessageLog, other.id).status == "delivered"


def test_a_scoped_hr_sees_their_peoples_rows_and_the_hr_messages(org):  # noqa: F811
    db = org.db
    c = learning.save_course(db, org.group, None, {"title": "Fire drill", "items": TEXT, "nudge_rule_id": None})
    r = nudges.save_rule(db, org.group, None, {"name": "HR copy", "before_days": [], "on_due": True,
                                                "channels": ["app"], "overdue_every": 1,
                                                "escalations": [{"after": 0, "to": "hr", "channels": ["email"]}]})
    c.nudge_rule_id = r.id
    db.commit()
    learning.assign(db, org.group, c, [org.raj.id, org.fatima.id], TODAY)
    nudges.run(db, TODAY + timedelta(days=1))
    org_scope.apply(db, org.uae_hr)
    try:
        rep = nudges.report(db, TODAY, TODAY + timedelta(days=1))
        rows = {(x["channel"], x["kind"]): x for x in rep["rows"]}
        assert rows[("app", "reminder")]["sent"] == 1                           # Fatima only
        assert rows[("email", "escalation")]["sent"] >= 1                       # the HR e-mail still counts
        assert {p["name"] for p in nudges.report_people(db, TODAY, TODAY + timedelta(days=1))} == {"Fatima"}
    finally:
        db.info.pop(org_scope.SCOPE_KEY, None)


# ─────────────────────────────────────────────── Run Now, the switch from the old reminders

def test_run_now_sends_in_the_background_for_the_asking_hrs_people_one_run_at_a_time(db, hr, monkeypatch):
    class Same:
        def __init__(self, s):
            self.s = s

        def __getattr__(self, k):
            return getattr(self.s, k)

        def close(self):
            pass
    monkeypatch.setattr(nudges, "session_factory", lambda: Same(db))
    monkeypatch.setattr(nudges, "spawn", lambda fn, *a: fn(*a))
    c = course(db, hr)
    mine, theirs = emp(db, "Mine"), emp(db, "Theirs")
    a1, a2 = given(db, hr, c, mine, TODAY), given(db, hr, c, theirs, TODAY)
    st = nudges.start_run(db, hr, [mine.id])
    assert st["running"] is False and st["counts"]["reminders"] == 1
    assert steps(db, a1) and steps(db, a2) == []
    assert nudges.take_lease(db, "nudges_run", 30, "someone")
    with pytest.raises(AppError) as err:
        nudges.start_run(db, hr, None)
    assert err.value.status_code == 409
    db.get(LearningLease, "nudges_run").lease_until = datetime.utcnow() - timedelta(minutes=1)
    db.commit()
    assert nudges.start_run(db, hr, None)["counts"]["reminders"] == 1


def test_the_old_reminder_rows_become_legacy_steps(db, hr):
    path = os.path.join(os.path.dirname(__file__), "..", "alembic", "versions", "85226480d5d7_learning_nudges_p9.py")
    spec = importlib.util.spec_from_file_location("mig_p9", path)
    mig = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mig)
    assert [mig._step(x) for x in (1, 2, 10, 11, 12, 5)] == ["before:3", "due", "overdue:1", "overdue:2",
                                                               "overdue:3", None]
    e = emp(db, "Legacy")
    a = given(db, hr, course(db, hr), e, TODAY + timedelta(days=3))
    db.add(LearningNudge(assignment_id=a.id, employee_id=e.id, course_id=a.course_id, step="before:3",
                         recipient_id=e.id, channel="app", status="legacy"))
    db.commit()
    assert nudges.run(db, TODAY)["reminders"] == 0
    assert nudges.report(db, TODAY - timedelta(days=1), TODAY)["rows"] == []   # legacy rows stay out


# ─────────────────────────────────────────────── how a pass came, self-started courses, course settings

def test_each_pass_records_how_it_came(db, hr):
    quiz = course(db, hr)
    e = emp(db, "Passer")
    a = given(db, hr, quiz, e, TODAY + timedelta(days=5))
    for it in quiz.items:
        if it.kind != "question":
            learning.mark_seen(db, e, a, it.id)
    learning.submit_quiz(db, e, a, {str(it.id): it.answer for it in quiz.items if it.kind == "question"})
    assert db.get(CourseAssignment, a.id).completed_via == "quiz"
    read = course(db, hr, title="Read only", items=TEXT)
    b = given(db, hr, read, e, TODAY + timedelta(days=5))
    learning.mark_seen(db, e, b, read.items[0].id)
    assert db.get(CourseAssignment, b.id).completed_via == "items"
    link = course(db, hr, title="Outside", items=TEXT + [{"kind": "link", "title": "Go", "url": "https://x.test/c"}])
    k = given(db, hr, link, e, TODAY + timedelta(days=5))
    learning.mark_completed(db, hr, k, "Certificate seen")
    assert db.get(CourseAssignment, k.id).completed_via == "hr"
    assert learning.assignment_row(db.get(CourseAssignment, k.id))["completed_via"] == "hr"


def test_a_self_started_course_becomes_the_real_assignment(db, hr):
    e = emp(db, "Starter", designation="Analyst")
    c = optional(db, hr)
    a = learning._new_assignment(db, c, e, None, "self")
    db.commit()
    assert nudges.run(db, TODAY)["reminders"] == 0                               # no due date: no reminders
    out = learning.assign(db, hr, c, [e.id], TODAY + timedelta(days=7))
    assert out == {"assigned": 1, "skipped": 0}
    a = db.get(CourseAssignment, a.id)
    assert (a.source, a.due_on, a.assigned_by) == ("hr", TODAY + timedelta(days=7), hr.id)
    assert db.query(CourseAssignment).filter_by(employee_id=e.id, course_id=c.id).count() == 1
    r2 = optional(db, hr, title="Rule course")
    b = learning._new_assignment(db, r2, e, None, "self")
    db.commit()
    learning.save_rule(db, hr, None, {"course_id": r2.id, "who": "everyone", "designations": ["analyst"],
                                      "due_days": 5, "starts_on": TODAY - timedelta(days=1)})
    learning.apply_rules(db, TODAY)
    b = db.get(CourseAssignment, b.id)
    assert b.source == "rule" and b.due_on is not None
    assert db.query(CourseAssignment).filter_by(employee_id=e.id, course_id=r2.id).count() == 1


def test_mandatory_by_category_and_before_work_always(db, hr):
    assert optional(db, hr).mandatory is False
    assert course(db, hr, title="Safety 2", category="safety").mandatory is True
    c = course(db, hr, title="Induction", category="other", required_before_work=True, mandatory=False)
    assert c.mandatory is True
    c2 = learning.save_course(db, hr, optional(db, hr, title="Was optional"), {"mandatory": True})
    assert c2.mandatory is True
    r = rule(db, hr, name="Weekly")
    c3 = learning.save_course(db, hr, c2, {"nudge_rule_id": r.id, "recommend": {"designations": [" Welder ", "Welder"],
                                                                                  "keywords": ["Excel"]}})
    assert c3.nudge_rule_id == r.id and c3.recommend == {"designations": ["Welder"], "department_ids": [],
                                                         "keywords": ["excel"]}
    with pytest.raises(AppError) as err:
        nudges.delete_rule(db, hr, r)
    assert err.value.code == "rule_in_use"


def test_rules_check_their_values(db, hr):
    for bad in ({"name": "x"}, {"before_days": [0]}, {"before_days": [1, 2, 3, 4, 5]}, {"overdue_every": 31},
                {"channels": []}, {"send_hour": 24}, {"escalations": [{"after": 1, "to": "boss", "channels": ["app"]}]},
                {"escalations": [{"after": 1, "to": "person", "person_id": 999, "channels": ["app"]}]}):
        with pytest.raises(AppError):
            nudges.save_rule(db, hr, None, {"name": "Ok name", **bad})
    a = rule(db, hr, name="One", is_default=True)
    b = rule(db, hr, name="Two", is_default=True)
    db.refresh(a)
    assert b.is_default and not a.is_default and nudges.default_rule(db)["id"] == b.id
    view = nudges.rules_view(db)
    assert view["default_id"] == b.id and view["standard"]["name"] == "Standard"


# ─────────────────────────────────────────────── the routes

def test_routes_group_hr_and_the_learner(org):  # noqa: F811
    from app.core.dependencies import get_current_user
    from app.routers import learning_nudges as routes
    from test_file_links_48 import _api
    db = org.db
    api = _api(db, routes.router)
    api.dependency_overrides[get_current_user] = lambda: org.uae_hr
    r = TestClient(api).post("/api/learning/admin/nudge-rules", json={"name": "Scoped", "channels": ["app"]})
    assert r.status_code == 403 and r.json()["code"] == "group_hr_only"
    assert TestClient(api).get("/api/learning/admin/nudge-rules").json()["group_hr"] is False
    api.dependency_overrides[get_current_user] = lambda: org.group
    r = TestClient(api).post("/api/learning/admin/nudge-rules", json={"name": "Group rule", "channels": ["app"]})
    assert r.status_code == 201 and r.json()["name"] == "Group rule"
    c = learning.save_course(db, org.group, None, {"title": "POSH", "category": "posh", "items": TEXT})
    learning.assign(db, org.group, c, [org.raj.id], TODAY)
    api.dependency_overrides[get_current_user] = lambda: org.raj
    r = TestClient(api).put(f"/api/learning/courses/{c.id}/reminders", json={"on": False})
    assert r.status_code == 409 and r.json()["code"] == "mandatory_course"
    assert TestClient(api).post("/api/learning/nudges/opened", json={"token": "nosuchtoken1"}).status_code == 404
    assert TestClient(api).get("/api/learning/me/recommendations").json() == {"items": []}
