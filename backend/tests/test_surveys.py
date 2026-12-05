"""Phase 16 A: surveys and eNPS: the templates, the audience, answering once (required questions, no edits), ANONYMITY
(no employee link in the stored answers, nothing to join an invite to a response), the rule of 5 everywhere (the whole
survey, groups by department / site / worker type, comments, the Excel export, the AI summary and the feed post), a
named survey showing names to HR, the eNPS maths and trend, reminders only to those who haven't answered (once each),
closing and the next round of a repeating survey, WhatsApp only when ticked, the AI summary and the feed (both faked),
the language fallback, the Inbox / dashboard count, scoped HR and the router.

    pytest tests/test_surveys.py -v
"""
import sys
import types
from datetime import date, timedelta
from io import BytesIO
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from openpyxl import load_workbook
from sqlalchemy import inspect

import app.models.survey  # noqa: F401  (the tables, before the db fixture's create_all)
import app.models.workflow  # noqa: F401
from app.models.audit_log import AuditLog
from app.models.department import Department
from app.models.employee import Employee
from app.models.location import Location
from app.models.notification import Notification
from app.models.survey import Survey, SurveyAnswer, SurveyInvite, SurveyQuestion, SurveyResponse
from app.models.workflow import ApprovalReminder
from app.services import surveys as svc
from test_punches import db, make_employee  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit
TODAY = date.today()


@pytest.fixture
def sent(monkeypatch):
    out = []
    monkeypatch.setattr(svc, "_whatsapp", lambda db, emp, text: out.append((emp.id, text)))   # never a real message
    return out


def err_fields(e):
    return [x["loc"][-1] for x in e.value.detail]


def dept(db, name):
    d = db.query(Department).filter_by(name=name).first()
    if d is None:
        d = Department(name=name)
        db.add(d)
        db.commit()
    return d


def crew(db, n, department="Assembly", worker=True, prefix=None, location=None, **kw):
    d = dept(db, department)
    out = []
    for i in range(n):
        e = make_employee(db, f"{prefix or department[:4]}{i}{d.id}")
        e.department, e.department_id = department, d.id
        if worker:
            e.pay_basis = "daily"
        if location is not None:
            e.location_id = location.id
        for k, v in kw.items():
            setattr(e, k, v)
        out.append(e)
    db.commit()
    return out


def make(db, hr, template="pulse", open_=True, today=None, **kw):
    d = {"template": template, "closes_on": (today or TODAY) + timedelta(days=6)}
    if today is not None:
        d["opens_on"] = today
    d.update(kw)
    s = svc.save_survey(db, hr, None, d)
    if open_:
        svc.open_survey(db, hr, s, today=today)
    return s


def qs(s, kind):
    return [q for q in s.questions if q.kind == kind]


def pulse_answers(s, rating=4, comment=None):
    a = {str(q.id): rating for q in qs(s, "rating")}
    if comment:
        a[str(qs(s, "text")[0].id)] = comment
    return a


def enps_answers(s, score, why=None):
    a = {str(qs(s, "enps")[0].id): score}
    if why:
        a[str(qs(s, "text")[0].id)] = why
    return a


def book(data):
    return load_workbook(BytesIO(data))


def all_cells(wb):
    return [str(c.value) for ws in wb.worksheets for row in ws.iter_rows() for c in row if c.value is not None]


# ─────────────────────────────────────────────────────────────── templates, building, the audience

def test_templates_in_three_languages():
    t = {x["key"]: x for x in svc.templates()}
    assert set(t) == {"pulse", "enps", "engagement"}
    assert len(t["pulse"]["questions"]) == 5
    assert [q["kind"] for q in t["enps"]["questions"]] == ["enps", "text"]
    assert len(t["engagement"]["questions"]) == 20
    assert sum(1 for q in t["engagement"]["questions"] if q["kind"] == "enps") == 1
    for x in t.values():
        for q in x["questions"]:
            assert all(q["text"].get(lang) for lang in ("en", "hi", "ar")), q


def test_building_checks(db, sent):
    hr = make_employee(db, "Hr", role="admin")
    base = {"title": "Pulse", "closes_on": TODAY + timedelta(days=5), "questions": [{"kind": "rating", "text": "I feel safe"}]}
    cases = [({"title": "P"}, "title"), ({"closes_on": None}, "closes_on"),
             ({"closes_on": TODAY - timedelta(days=1)}, "closes_on"), ({"questions": []}, "questions"),
             ({"questions": [{"kind": "slider", "text": "x"}]}, "kind"),
             ({"questions": [{"kind": "rating", "text": {"hi": "सुरक्षित"}}]}, "text"),
             ({"questions": [{"kind": "single", "text": "Shift?", "options": ["Day"]}]}, "options"),
             ({"repeat": "monthly", "closes_on": TODAY + timedelta(days=40)}, "closes_on"),
             ({"worker_type": "robots"}, "worker_type")]
    for change, field in cases:
        with pytest.raises(HTTPException) as e:
            svc.save_survey(db, hr, None, {**base, **change})
        assert err_fields(e)[0].split(".")[-1] == field, change
    s = svc.save_survey(db, hr, None, {**base, "questions": [
        {"kind": "single", "text": {"en": "Your shift?", "hi": "आपकी शिफ़्ट?"}, "options": ["Day", {"text": {"en": "Night"}}]},
        {"kind": "text", "text": "Anything else?"}]})
    assert s.status == "draft" and s.anonymous is True and s.whatsapp is False        # the defaults
    assert [o["key"] for o in s.questions[0].options] == ["o1", "o2"]
    assert s.questions[0].required is True and s.questions[1].required is False       # text optional by default
    with pytest.raises(HTTPException) as e:                                            # nobody in the audience
        svc.save_survey(db, hr, s, {"department_ids": [dept(db, "Nobody here").id]})
        svc.open_survey(db, hr, s)
    assert err_fields(e) == ["audience"]


def test_audience_filters(db, sent):
    from app.models.org import LegalEntity
    hr = make_employee(db, "Hr", role="admin")
    uae = LegalEntity(name="ABC FZE", country="AE", currency="AED", timezone="Asia/Dubai", weekend_days=[5, 6],
                      payroll_pack="uae", registration={})
    db.add(uae)
    db.flush()
    dubai = Location(name="Jebel Ali", timezone="Asia/Dubai", entity_id=uae.id, is_active=True)
    db.add(dubai)
    db.commit()
    line = crew(db, 3, "Assembly")                                             # workers (paid daily)
    office = crew(db, 2, "Accounts", worker=False)                             # staff
    agency = crew(db, 1, "Accounts", worker=False, prefix="Agy", skill_grade="semi_skilled")   # a skill grade: a worker
    gulf = crew(db, 2, "Assembly", prefix="Gulf", location=dubai)
    gone = crew(db, 1, "Assembly", prefix="Gone")
    gone[0].is_active = False
    db.commit()
    ids = lambda people: {e.id for e in people}  # noqa: E731
    assert ids(svc.audience(db, department_ids=[dept(db, "Assembly").id])) == ids(line + gulf)
    assert ids(svc.audience(db, worker_type="staff")) == ids(office + [hr])
    assert ids(svc.audience(db, department_ids=[dept(db, "Accounts").id], worker_type="worker")) == ids(agency)
    assert ids(svc.audience(db, location_ids=[dubai.id])) == ids(gulf)
    assert ids(svc.audience(db, entity_ids=[uae.id])) == ids(gulf)
    p = svc.audience_preview(db, {"department_ids": [dept(db, "Accounts").id]})
    assert p == {"count": 3, "workers": 1, "staff": 2, "small": True}
    s = make(db, hr, department_ids=[dept(db, "Assembly").id])
    assert {i.employee_id for i in db.query(SurveyInvite).filter_by(survey_id=s.id)} == ids(line + gulf)
    assert db.query(Notification).filter(Notification.link == f"/surveys/{s.id}").count() == 5


# ─────────────────────────────────────────────────────────────── answering

def test_answer_once_required_and_no_edits(db, sent):
    hr = make_employee(db, "Hr", role="admin")
    ravi, asha = crew(db, 2)
    outsider = make_employee(db, "Outsider")
    s = make(db, hr, department_ids=[ravi.department_id])
    ratings = qs(s, "rating")
    with pytest.raises(HTTPException) as e:                                    # the required ones are listed
        svc.respond(db, ravi, s, {str(ratings[0].id): 4})
    assert e.value.status_code == 422 and err_fields(e) == [str(q.id) for q in ratings[1:]]
    with pytest.raises(HTTPException) as e:
        svc.respond(db, ravi, s, {**pulse_answers(s), str(ratings[0].id): 9})   # out of 1-5
    assert err_fields(e) == [str(ratings[0].id)]
    with pytest.raises(HTTPException) as e:
        svc.respond(db, outsider, s, pulse_answers(s))
    assert e.value.status_code == 403
    assert db.query(SurveyResponse).count() == 0
    assert svc.respond(db, ravi, s, pulse_answers(s, comment="More fans on line 2"))["ok"]
    with pytest.raises(HTTPException) as e:                                    # once; no editing an answer
        svc.respond(db, ravi, s, pulse_answers(s, rating=1))
    assert e.value.status_code == 409
    assert db.query(SurveyResponse).count() == 1
    assert {a.number for a in db.query(SurveyAnswer).filter(SurveyAnswer.number.isnot(None))} == {4}
    svc.close_survey(db, s, by=hr)
    with pytest.raises(HTTPException) as e:
        svc.respond(db, asha, s, pulse_answers(s))
    assert e.value.status_code == 409


def test_anonymous_storage_has_no_employee_link(db, sent):
    hr = make_employee(db, "Hr", role="admin")
    people = crew(db, 6)
    s = make(db, hr, department_ids=[people[0].department_id])
    for i, e in enumerate(people):
        svc.respond(db, e, s, pulse_answers(s, rating=1 + i % 5, comment=f"comment {i}"))
    # the tables themselves: no employee column on the answers, no time on the invite or the response
    cols = lambda model: {c.name for c in inspect(model).columns}  # noqa: E731
    assert cols(SurveyInvite) == {"id", "survey_id", "employee_id", "answered"}
    assert "employee_id" not in cols(SurveyResponse) and "employee_id" not in cols(SurveyAnswer)
    assert not any("_at" in c for c in cols(SurveyResponse) | cols(SurveyAnswer))
    rows = db.query(SurveyResponse).all()
    assert len(rows) == 6
    for r in rows:
        assert r.respondent_id is None and r.submitted_on is None
        assert len(r.id) == 32 and not r.id.isdigit()                          # random, not the answering order
        assert (r.department, r.worker_type) == ("Assembly", "worker")
    assert len({a.response_id for a in db.query(SurveyAnswer)}) == 6
    assert all(i.answered for i in db.query(SurveyInvite).filter_by(survey_id=s.id))
    # nothing written about who answered: no audit row, no notification, no reminder row by the person
    ids = {e.id for e in people}
    assert db.query(AuditLog).filter(AuditLog.performed_by.in_(ids)).count() == 0
    assert db.query(Notification).filter(Notification.created_by.in_(ids)).count() == 0
    # and the results (and the Excel) have no names
    r = svc.results(db, s)
    assert r["people"] == [] and all("person" not in c for c in r["comments"])
    names = {e.name for e in people}
    assert not names & set(all_cells(book(svc.export(db, s))))


def test_fewer_than_5_hidden_everywhere(db, sent, monkeypatch):
    from app.services import llm_service
    monkeypatch.setattr(llm_service, "complete", lambda db, **kw: pytest.fail("the AI must not be asked"))
    hr = make_employee(db, "Hr", role="admin")
    people = crew(db, 5)
    s = make(db, hr, template="enps", department_ids=[people[0].department_id])
    for i, e in enumerate(people[:4]):
        svc.respond(db, e, s, enps_answers(s, 10 - i, why=f"secret reason {i}"))
    r = svc.results(db, s)
    assert r["hidden"] and r["note"] == "Fewer than 5 answers"
    assert r["answered"] == 4 and r["rate"] == 80                               # the response rate is fine to show
    assert r["answers"] is None and r["questions"] == [] and r["comments"] == [] and r["slices"] == {}
    assert r["enps"] is None and r["trend"][0]["hidden"] and r["trend"][0]["enps"] is None
    cells = all_cells(book(svc.export(db, s)))
    assert any("Fewer than 5 answers" in c for c in cells)
    assert not any("secret reason" in c for c in cells)
    assert len(book(svc.export(db, s)).worksheets) == 1
    for call in (lambda: svc.ai_summary(db, hr, s), lambda: svc.share(db, hr, s)):
        with pytest.raises(HTTPException) as e:
            call()
        assert e.value.status_code == 409 and e.value.detail == "Fewer than 5 answers"
    svc.respond(db, people[4], s, enps_answers(s, 3, why="secret reason 4"))
    r = svc.results(db, s)
    assert not r["hidden"] and r["answers"] == 5
    assert sorted(c["text"] for c in r["comments"]) == [f"secret reason {i}" for i in range(5)]
    assert r["enps"]["score"] == 20                                            # 10 9 8 7 3: (2 - 1) / 5
    wb = book(svc.export(db, s))
    assert "Comments" in wb.sheetnames


def test_groups_under_5_hidden_with_the_next_smallest(db, sent):
    hr = make_employee(db, "Hr", role="admin")
    assembly = crew(db, 6, "Assembly")
    packing = crew(db, 3, "Packing")
    s = make(db, hr)
    for e in assembly:
        svc.respond(db, e, s, pulse_answers(s, rating=5))
    for e in packing:
        svc.respond(db, e, s, pulse_answers(s, rating=1))
    r = svc.results(db, s)
    dep = {g["label"]: g for g in r["slices"]["department"]}
    # Packing (3) is hidden; on its own Assembly would give Packing away by subtraction, so it is hidden too
    assert dep["Packing"]["hidden"] and dep["Assembly"]["hidden"] and dep["Packing"]["count"] is None
    assert dep["Packing"]["note"] == "Fewer than 5 answers"
    assert r["slices"]["worker_type"] == [{"label": "Shop floor", "hidden": False, "note": None, "count": 9,
                                           "values": {str(q.id): round((6 * 5 + 3) / 9, 2) for q in qs(s, "rating")}}]
    by_group = book(svc.export(db, s))["By group"]
    rows = [[c.value for c in row] for row in by_group.iter_rows(min_row=2)]
    assert ["Department", "Packing", "Fewer than 5 answers"] == rows[1][:3]
    assert ["Department", "Assembly", "Fewer than 5 answers"] == rows[0][:3]
    stores = crew(db, 2, "Stores")                                             # not in the audience of s
    s2 = make(db, hr)
    for e in assembly + packing + stores:
        svc.respond(db, e, s2, pulse_answers(s2, rating=4 if e in assembly else 2))
    dep = {g["label"]: g for g in svc.results(db, s2)["slices"]["department"]}
    # the hidden ones (3 + 2) make 5: Assembly can be shown
    assert dep["Packing"]["hidden"] and dep["Stores"]["hidden"] and not dep["Assembly"]["hidden"]
    assert dep["Assembly"]["count"] == 6 and set(dep["Assembly"]["values"].values()) == {4.0}


def test_named_survey_shows_names_to_hr(db, sent):
    hr = make_employee(db, "Hr", role="admin")
    ravi, asha = crew(db, 2)
    s = make(db, hr, anonymous=False, title="Forklift training feedback")
    assert svc.answer_view(db, ravi, s)["anonymous"] is False                  # the page says so at the top
    svc.respond(db, ravi, s, pulse_answers(s, rating=5, comment="Good trainer"))
    svc.respond(db, asha, s, pulse_answers(s, rating=2))
    r = svc.results(db, s)
    assert not r["hidden"] and r["answers"] == 2                               # no rule of 5 for a named survey
    assert [p["person"]["name"] for p in r["people"]] == sorted([ravi.name, asha.name])
    assert r["comments"][0]["person"]["id"] == ravi.id and r["comments"][0]["text"] == "Good trainer"
    resp = db.query(SurveyResponse).filter_by(respondent_id=ravi.id).one()
    assert resp.submitted_on == TODAY
    wb = book(svc.export(db, s))
    assert "Answers" in wb.sheetnames and ravi.name in all_cells(wb)
    with pytest.raises(HTTPException) as e:                                    # can't turn it anonymous once open
        svc.save_survey(db, hr, s, {"anonymous": True})
    assert err_fields(e) == ["anonymous"]


# ─────────────────────────────────────────────────────────────── eNPS

def test_enps_maths():
    assert svc.enps_of([]) is None
    assert svc.enps_of([10, 10, 9, 8, 6])["score"] == 40                       # 60% - 20%
    e = svc.enps_of([10, 9, 9, 8, 7, 6, 0, 3])
    assert (e["score"], e["promoters"], e["passives"], e["detractors"]) == (0, 3, 2, 3)
    assert svc.enps_of([10, 9, 8, 7, 7, 6])["score"] == 17                     # 33.3 - 16.7 = 16.7
    assert svc.enps_of([0, 0, 10])["score"] == -33
    assert svc.enps_of([0] * 5)["score"] == -100 and svc.enps_of([9, 10])["score"] == 100
    assert svc.enps_of([7, 8, 8, 7, 7, 7, 8, 6])["score"] == -13                 # -12.5: half away from zero
    assert svc.enps_of([10, 9, 8, 3])["score"] == 25


def test_enps_trend_over_rounds(db, sent):
    hr = make_employee(db, "Hr", role="admin")
    people = crew(db, 5)
    d0 = TODAY
    s = make(db, hr, template="enps", today=d0, closes_on=d0 + timedelta(days=10))
    assert s.repeat == "quarterly" and s.series_id == s.id
    for e, score in zip(people, (10, 10, 9, 8, 6)):
        svc.respond(db, e, s, enps_answers(s, score), today=d0)
    out = svc.run_daily(db, today=d0 + timedelta(days=11))
    assert out["closed"] == 1 and out["next_rounds"] == 1
    r2 = db.query(Survey).filter_by(series_id=s.id, round_no=2).one()
    assert r2.status == "scheduled" and r2.opens_on == svc._add_months(d0, 3)
    svc.run_daily(db, today=r2.opens_on)
    assert r2.status == "open"
    for e, score in zip(people, (10, 3, 2, 1, 0)):
        svc.respond(db, e, r2, enps_answers(r2, score), today=r2.opens_on)
    t = svc.results(db, r2)["trend"]
    assert [(x["round_no"], x["enps"]) for x in t] == [(1, 40), (2, -60)]


# ─────────────────────────────────────────────────────────────── the daily job

def test_reminders_only_to_non_answerers_once_each(db, sent):
    hr = make_employee(db, "Hr", role="admin")
    people = crew(db, 4)
    d0 = TODAY
    s = make(db, hr, today=d0, closes_on=d0 + timedelta(days=9), department_ids=[people[0].department_id])
    svc.respond(db, people[0], s, pulse_answers(s), today=d0)
    reminders = lambda: db.query(Notification).filter(Notification.link == f"/surveys/{s.id}",  # noqa: E731
                                                      Notification.title.like("Reminder%"))
    assert svc.run_daily(db, today=d0 + timedelta(days=2))["reminders"] == 0       # too early
    assert svc.run_daily(db, today=d0 + timedelta(days=3))["reminders"] == 3
    assert svc.run_daily(db, today=d0 + timedelta(days=4))["reminders"] == 0       # once
    assert {n.employee_id for n in reminders()} == {e.id for e in people[1:]}
    svc.respond(db, people[1], s, pulse_answers(s), today=d0)
    assert svc.run_daily(db, today=d0 + timedelta(days=8))["reminders"] == 2       # the day before it closes
    assert svc.run_daily(db, today=d0 + timedelta(days=9))["reminders"] == 0
    assert reminders().filter(Notification.employee_id == people[0].id).count() == 0
    assert db.query(ApprovalReminder).filter_by(kind="survey").count() == 5
    assert sent == []                                                              # WhatsApp not ticked


def test_whatsapp_only_when_ticked(db, sent):
    hr = make_employee(db, "Hr", role="admin")
    people = crew(db, 2)
    make(db, hr, whatsapp=False)
    assert sent == []
    s = make(db, hr, whatsapp=True, title="Canteen survey")
    assert {pid for pid, _ in sent} == {e.id for e in people} | {hr.id}
    assert all("Canteen survey" in text for _, text in sent)
    sent.clear()
    svc.run_daily(db, today=s.closes_on - timedelta(days=1))
    assert len(sent) == 3 and all("reminder" in text for _, text in sent)


def test_whatsapp_goes_through_messaging_opt_in(db, monkeypatch):
    """The real _whatsapp calls messaging.notify_employee with the hr_message event (which checks the opt-in)."""
    from app.services import messaging
    calls = []
    monkeypatch.setattr(messaging, "notify_employee", lambda db, emp, event, **kw: calls.append((emp.id, event, kw)))
    hr = make_employee(db, "Hr", role="admin")
    (ravi,) = crew(db, 1)
    ravi.language = "hi"
    db.commit()
    make(db, hr, whatsapp=True, department_ids=[ravi.department_id], title="Pulse")
    assert calls[0][0] == ravi.id and calls[0][1] == "hr_message" and "सर्वे" in calls[0][2]["message"]


def test_close_and_next_round(db, sent):
    hr = make_employee(db, "Hr", role="admin")
    crew(db, 3)
    d0 = date(TODAY.year, 1, 31) if TODAY.month != 1 else TODAY
    s = make(db, hr, today=d0, closes_on=d0 + timedelta(days=6))
    assert s.repeat == "monthly" and s.status == "open"
    assert svc.run_daily(db, today=d0 + timedelta(days=6))["closed"] == 0           # the last day: still open
    out = svc.run_daily(db, today=d0 + timedelta(days=7))
    assert out == {"closed": 1, "next_rounds": 1, "opened": 0, "reminders": 0}
    assert s.status == "closed"
    r2 = db.query(Survey).filter_by(series_id=s.id, round_no=2).one()
    assert r2.opens_on == svc._add_months(d0, 1) and (r2.closes_on - r2.opens_on).days == 6
    assert [q.text for q in r2.questions] == [q.text for q in s.questions] and r2.anonymous
    assert svc.run_daily(db, today=d0 + timedelta(days=8))["next_rounds"] == 0      # no second copy
    assert svc.run_daily(db, today=r2.opens_on)["opened"] == 1
    assert db.query(SurveyInvite).filter_by(survey_id=r2.id).count() == 4
    nxt = svc.close_survey(db, r2, by=hr, stop_repeat=True)                         # HR stops the series
    assert nxt is None and r2.repeat == "none"
    once = make(db, hr, template="engagement", today=d0, closes_on=d0 + timedelta(days=3))
    svc.run_daily(db, today=d0 + timedelta(days=4))
    assert once.status == "closed" and db.query(Survey).filter_by(series_id=once.id).count() == 1


def test_open_in_the_future_is_scheduled(db, sent):
    hr = make_employee(db, "Hr", role="admin")
    crew(db, 2)
    s = make(db, hr, opens_on=TODAY + timedelta(days=2), closes_on=TODAY + timedelta(days=8))
    assert s.status == "scheduled" and db.query(SurveyInvite).count() == 0
    assert svc.run_daily(db, today=TODAY + timedelta(days=2))["opened"] == 1
    assert s.status == "open" and db.query(SurveyInvite).count() == 3


# ─────────────────────────────────────────────────────────────── AI summary, the feed

def test_ai_summary_and_saving_it(db, sent, monkeypatch):
    from app.services import llm_service
    hr = make_employee(db, "Hr", role="admin")
    people = crew(db, 5)
    s = make(db, hr)
    for i, e in enumerate(people):
        svc.respond(db, e, s, pulse_answers(s, comment=f"The canteen food is cold {i}" if i % 2 else None))
    seen = {}

    def fake(db, **kw):
        seen.update(kw)
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content="**Themes:**\n- Canteen\nTone: mixed"))])
    monkeypatch.setattr(llm_service, "complete", fake)                             # never the AI server
    text = svc.ai_summary(db, hr, s)
    assert text == "Themes:\n- Canteen\nTone: mixed"
    prompt = seen["messages"][1]["content"]
    assert "The canteen food is cold 1" in prompt and "max_tokens" in seen
    assert not any(e.name in prompt for e in people)                               # comments only, never who
    svc.save_summary(db, hr, s, "Themes: the canteen. Tone: mixed (edited by HR)")
    assert svc.results(db, s)["summary"].endswith("(edited by HR)")
    s2 = make(db, hr, template="enps")
    for e in people:
        svc.respond(db, e, s2, enps_answers(s2, 8))
    with pytest.raises(HTTPException) as e:
        svc.ai_summary(db, hr, s2)
    assert e.value.status_code == 409 and "no comments" in e.value.detail


def test_share_to_the_feed(db, sent, monkeypatch):
    import app.services as services_pkg
    hr = make_employee(db, "Hr", role="admin")
    people = crew(db, 5)
    s = make(db, hr, template="enps")
    for e in people:
        svc.respond(db, e, s, enps_answers(s, 10))
    posts = []
    fake = types.ModuleType("app.services.feed")
    fake.create_post = lambda db, author, kind, text, audience=None, ref=None: (
        posts.append((author.id, kind, text, audience, ref)) or SimpleNamespace(id=77))
    monkeypatch.setitem(sys.modules, "app.services.feed", fake)
    monkeypatch.setattr(services_pkg, "feed", fake, raising=False)
    out = svc.share(db, hr, s)
    assert out["post_id"] == 77 and s.shared_at is not None
    author, kind, text, audience, ref = posts[0]
    assert (author, kind, audience, ref) == (hr.id, "survey_result", None, {"survey_id": s.id})
    assert "eNPS is 100" in text and "5 of 6 answered" in text
    svc.share(db, hr, s, text="Thanks, everyone!")
    assert posts[1][2] == "Thanks, everyone!"
    # no feed module (16 B not there): a 409 in words
    monkeypatch.setitem(sys.modules, "app.services.feed", None)
    monkeypatch.delattr(services_pkg, "feed", raising=False)
    with pytest.raises(HTTPException) as e:
        svc.share(db, hr, s)
    assert e.value.status_code == 409 and e.value.detail == "The feed is not available"
    broken = types.ModuleType("app.services.feed")                                 # there, without create_post
    monkeypatch.setitem(sys.modules, "app.services.feed", broken)
    monkeypatch.setattr(services_pkg, "feed", broken, raising=False)
    with pytest.raises(HTTPException) as e:
        svc.share(db, hr, s)
    assert e.value.status_code == 409


# ─────────────────────────────────────────────────────────────── language, Inbox, scope

def test_language_fallback(db, sent):
    assert svc.pick({"en": "Safe?", "hi": "सुरक्षित?"}, "hi") == "सुरक्षित?"
    assert svc.pick({"en": "Safe?", "hi": ""}, "hi") == "Safe?"
    assert svc.pick({"en": "Safe?"}, "ar") == "Safe?"
    assert svc.pick("Plain", "ar") == "Plain"
    hr = make_employee(db, "Hr", role="admin")
    (ravi,) = crew(db, 1)
    ravi.language = "hi"
    db.commit()
    s = svc.save_survey(db, hr, None, {"title": "Mixed", "closes_on": TODAY + timedelta(days=3), "questions": [
        {"kind": "rating", "text": {"en": "I feel safe", "hi": "मैं सुरक्षित महसूस करता हूँ"}},
        {"kind": "single", "text": {"en": "Shift?"}, "options": [{"text": {"en": "Day", "ar": "نهار"}}, "Night"]}]})
    svc.open_survey(db, hr, s)
    v = svc.answer_view(db, ravi, s)
    assert v["lang"] == "hi" and v["questions"][0]["text"] == "मैं सुरक्षित महसूस करता हूँ"
    assert v["questions"][1]["text"] == "Shift?" and v["questions"][1]["options"][0]["text"] == "Day"
    v = svc.answer_view(db, ravi, s, lang="ar")
    assert v["questions"][0]["text"] == "I feel safe" and v["questions"][1]["options"][0]["text"] == "نهار"
    assert v["questions"][0]["texts"]["hi"]                                         # every language for the page
    assert v["can_answer"] and not v["answered"]


def test_inbox_items_and_count(db, sent):
    hr = make_employee(db, "Hr", role="admin")
    ravi, asha = crew(db, 2)
    outsider = make_employee(db, "Outsider")
    draft = make(db, hr, open_=False)
    assert svc.my_open_count(db, ravi) == 0 and draft.status == "draft"
    s = make(db, hr, department_ids=[ravi.department_id])
    items = svc.inbox_items(db, ravi)
    assert len(items) == 1 and set(items[0]) == {"kind", "id", "title", "subtitle", "employee", "created_at", "overdue",
                                                 "link", "actions"}
    assert items[0]["kind"] == "survey" and items[0]["link"] == f"/surveys/{s.id}" and items[0]["actions"] == []
    assert "anonymous" in items[0]["subtitle"]
    assert svc.my_open_count(db, ravi) == 1 and svc.my_open_count(db, outsider) == 0
    svc.respond(db, ravi, s, pulse_answers(s))
    assert svc.inbox_items(db, ravi) == [] and svc.my_open_count(db, ravi) == 0
    page = svc.my_page(db, ravi)
    assert page["open"] == [] and [x["id"] for x in page["answered"]] == [s.id]
    assert [x["id"] for x in svc.my_page(db, asha)["open"]] == [s.id]
    with pytest.raises(HTTPException) as e:
        svc.answer_view(db, outsider, s)
    assert e.value.status_code == 404
    assert svc.answer_view(db, hr, draft)["preview"] is True                       # HR can look at a draft


def test_scoped_hr_sees_only_their_entities_answers(db, sent):
    from app.models.org import HRScope, LegalEntity
    from app.services import org_scope
    india = LegalEntity(name="ABC India", country="IN", currency="INR", timezone="Asia/Kolkata", weekend_days=[6],
                        payroll_pack="india", registration={}, is_default=True)
    uae = LegalEntity(name="ABC FZE", country="AE", currency="AED", timezone="Asia/Dubai", weekend_days=[5, 6],
                      payroll_pack="uae", registration={})
    db.add_all([india, uae])
    db.flush()
    db.query(Location).filter_by(name="Head Office").one().entity_id = india.id
    dubai = Location(name="Jebel Ali", timezone="Asia/Dubai", entity_id=uae.id, is_active=True)
    db.add(dubai)
    db.commit()
    hr = make_employee(db, "Hr", role="admin")
    layla = make_employee(db, "Layla", role="admin")
    layla.location_id = dubai.id
    db.add(HRScope(employee_id=layla.id, entity_id=uae.id))
    db.commit()
    pune = crew(db, 6, "Assembly", prefix="Pune")
    gulf = crew(db, 4, "Assembly", prefix="Gulf", location=dubai)
    s = make(db, hr, department_ids=[pune[0].department_id])
    for e in pune + gulf:
        svc.respond(db, e, s, pulse_answers(s))
    assert {r.entity_id for r in db.query(SurveyResponse)} == {india.id, uae.id}
    assert svc.results(db, s)["answers"] == 10
    try:
        org_scope.apply(db, layla)
        r = svc.results(db, s)
        # only the 4 UAE answers count for her, so the rule of 5 hides them
        assert r["hidden"] and r["invited"] == 4 and r["answered"] == 4
    finally:
        db.info.pop(org_scope.SCOPE_KEY, None)


# ─────────────────────────────────────────────────────────────── the router (in-process)

def test_router_wiring(db, sent):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.core.database import get_db
    from app.core.dependencies import get_current_user
    from app.routers import surveys as router
    hr = make_employee(db, "Hr", role="admin")
    people = crew(db, 5)
    who = {"user": hr}
    api = FastAPI()
    api.include_router(router.router, prefix="/api")
    api.dependency_overrides[get_db] = lambda: db
    api.dependency_overrides[get_current_user] = lambda: who["user"]
    client = TestClient(api)
    as_ = lambda u: who.update(user=u)  # noqa: E731
    t = client.get("/api/surveys/admin/templates").json()
    assert {x["key"] for x in t["templates"]} == {"pulse", "enps", "engagement"} and t["min_group"] == 5
    assert client.get("/api/surveys/admin").json() == []                             # not read as a survey id
    r = client.post("/api/surveys/admin", json={"template": "pulse"})
    assert r.status_code == 422 and r.json()["detail"][0]["loc"] == ["body", "closes_on"]
    r = client.post("/api/surveys/admin", json={"template": "pulse", "department_ids": [people[0].department_id],
                                                "closes_on": str(TODAY + timedelta(days=5))})
    assert r.status_code == 201
    sid = r.json()["id"]
    assert r.json()["anonymous"] is True and len(r.json()["questions"]) == 5
    assert client.post("/api/surveys/admin/audience", json={"department_ids": [people[0].department_id]}).json()["count"] == 5
    assert client.post(f"/api/surveys/admin/{sid}/open").json()["invited"] == 5
    as_(people[0])
    assert client.get("/api/surveys/admin").status_code == 403
    assert client.get("/api/surveys/me/count").json() == {"count": 1}
    v = client.get(f"/api/surveys/{sid}?lang=ar").json()
    assert v["can_answer"] and v["lang"] == "ar" and v["questions"][0]["text"] == "أشعر بالأمان في العمل."
    answers = {str(q["id"]): 4 for q in v["questions"] if q["kind"] == "rating"}
    r = client.post(f"/api/surveys/{sid}/answer", json={"answers": {}})
    assert r.status_code == 422 and len(r.json()["detail"]) == 4
    assert client.post(f"/api/surveys/{sid}/answer", json={"answers": answers}).json()["ok"]
    assert client.post(f"/api/surveys/{sid}/answer", json={"answers": answers}).status_code == 409
    assert client.get(f"/api/surveys/admin/{sid}/results").status_code == 403
    for e in people[1:]:
        as_(e)
        assert client.post(f"/api/surveys/{sid}/answer", json={"answers": answers}).status_code == 200
    as_(hr)
    res = client.get(f"/api/surveys/admin/{sid}/results").json()
    assert res["answers"] == 5 and res["rate"] == 100 and not res["hidden"]
    x = client.get(f"/api/surveys/admin/{sid}/export")
    assert x.status_code == 200 and x.content[:2] == b"PK"
    assert client.put(f"/api/surveys/admin/{sid}/summary", json={"text": "All good"}).json()["summary"] == "All good"
    assert client.put(f"/api/surveys/admin/{sid}", json={"title": "Pulse (Nov)"}).json()["title"] == "Pulse (Nov)"
    assert client.post(f"/api/surveys/admin/{sid}/close", json={}).json()["next_round"]["round_no"] == 2
    d = client.post("/api/surveys/admin", json={"template": "enps", "closes_on": str(TODAY + timedelta(days=5))}).json()
    assert client.delete(f"/api/surveys/admin/{d['id']}").status_code == 204
    assert db.get(Survey, d["id"]) is None and db.query(SurveyQuestion).filter_by(survey_id=d["id"]).count() == 0
    assert db.query(Employee).count() == 6
