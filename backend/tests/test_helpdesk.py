"""Phase 14 B: helpdesk — working-hours SLAs (weekend, holiday, the pause), who sees what (grievances only
for the committee, internal notes never for the person), reminders / escalation / closing, the AI
suggestion and its fallback.

    pytest tests/test_helpdesk.py -v
"""
from datetime import date, datetime, timedelta
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app.models.helpdesk import HelpArticle, HelpCategory, HelpCommittee
from app.models.holiday import Holiday
from app.models.notification import Notification
from app.services import helpdesk as svc
from app.services import llm_service
from test_punches import db, make_employee  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def setup(monkeypatch, tmp_path):
    monkeypatch.setattr(svc, "FILES_DIR", str(tmp_path))
    monkeypatch.setattr(svc, "_whatsapp", lambda db, emp, text: None)          # never a real message


def cat(db, name):
    svc.ensure_defaults(db)
    return db.query(HelpCategory).filter(HelpCategory.name == name).one()


def people(db):
    hr = make_employee(db, "Hr", role="admin")
    it = make_employee(db, "Itguy", role="employee")
    ravi = make_employee(db, "Ravi")
    return hr, it, ravi


def test_working_hours_skip_the_weekend_and_holidays(db):
    c = svc.Clock(db, None)                                       # Mon-Sat 09:30-18:30, Asia/Kolkata
    sat = datetime(2026, 11, 14, 12, 0)                           # Sat 17:30 IST
    assert c.add(sat, 120) == datetime(2026, 11, 16, 5, 0)        # 1 h Sat + Sunday off + 1 h Mon -> Mon 10:30 IST
    db.add(Holiday(date=date(2026, 11, 16), name="Diwali"))
    db.commit()
    c = svc.Clock(db, None)
    assert c.add(sat, 120) == datetime(2026, 11, 17, 5, 0)        # Monday is a holiday: Tuesday 10:30
    assert c.between(datetime(2026, 11, 14, 4, 0), datetime(2026, 11, 17, 5, 0)) == 9 * 60 + 60
    with pytest.raises(HTTPException):
        svc.save_settings(db, {"start": "18:00", "end": "09:00"})
    svc.save_settings(db, {"days": [0, 1, 2, 3, 4]})              # Saturday off now
    assert svc.Clock(db, None).add(sat, 60) == datetime(2026, 11, 17, 5, 0)


def test_a_ticket_its_owner_the_reply_and_internal_notes(db):
    hr, it, ravi = people(db)
    other = make_employee(db, "Other")
    c = cat(db, "IT")
    c.owners = {"all": [it.id]}
    db.commit()
    with pytest.raises(HTTPException) as e:
        svc.create(db, ravi, c.id, "PC fan", "x")
    assert e.value.detail[0]["loc"][-1] == "description"
    with pytest.raises(HTTPException) as e:
        svc.create(db, ravi, c.id, "Laptop", "The laptop won't start", anonymous=True)
    assert e.value.detail[0]["loc"][-1] == "anonymous"
    t = svc.create(db, ravi, c.id, "Laptop", "The laptop won't start since morning",
                   files=[("photo.jpg", b"\xff\xd8\xff" + b"0" * 50)])
    assert t.number.startswith("HD-") and t.status == "open" and t.response_due > t.created_at
    assert db.query(Notification).filter(Notification.employee_id == it.id).count() == 1
    assert svc.can_see(db, it, t) and svc.can_see(db, hr, t) and not svc.can_see(db, other, t)
    with pytest.raises(HTTPException):
        svc.create(db, ravi, c.id, "Virus", "A file", files=[("x.exe", b"MZ\x90")])
    svc.reply(db, it, t, "Checking with the vendor", internal=True)
    with pytest.raises(HTTPException) as e:
        svc.reply(db, ravi, t, "secret?", internal=True)
    assert e.value.status_code == 403
    svc.reply(db, it, t, "Please restart it holding the power button")
    assert t.first_response_at and t.status == "in_progress" and t.assignee_id == it.id and not t.response_breached
    seen = svc.ticket_view(db, t, ravi)
    assert [m["kind"] for m in seen["messages"]] == ["message", "message"]          # the note is not there
    assert any(m["kind"] == "note" for m in svc.ticket_view(db, t, it)["messages"])
    assert svc.ticket_view(db, t, ravi)["can"]["note"] is False


def test_waiting_for_the_person_pauses_the_resolution_clock(db, monkeypatch):
    hr, it, ravi = people(db)
    t = svc.create(db, ravi, cat(db, "Payroll").id, "Payslip", "My October payslip is missing")
    due = t.resolution_due
    t0 = datetime(2026, 11, 18, 5, 0)                                            # a Wednesday 10:30 IST
    monkeypatch.setattr(svc, "_now", lambda: t0)
    svc.set_status(db, hr, t, "waiting", "Which bank account?")
    assert t.status == "waiting" and t.paused_at == t0
    monkeypatch.setattr(svc, "_now", lambda: t0 + timedelta(hours=3))           # 3 working hours later
    svc.reply(db, ravi, t, "HDFC ending 4321")
    assert t.status == "in_progress" and t.paused_at is None
    assert t.resolution_due == svc.Clock(db, None).add(due, 180)
    with pytest.raises(HTTPException):
        svc.set_status(db, ravi, t, "waiting")                                   # only the team


def test_solve_rate_reopen_and_close(db):
    hr, it, ravi = people(db)
    t = svc.create(db, ravi, cat(db, "HR").id, "Letter", "I need an address proof letter")
    svc.set_status(db, hr, t, "resolved", "Sent to your email")
    assert t.status == "resolved"
    with pytest.raises(HTTPException) as e:
        svc.set_status(db, ravi, t, "reopen", "")
    assert e.value.detail[0]["loc"][-1] == "note"
    svc.set_status(db, ravi, t, "reopen", "It has the old address")
    assert t.status == "open" and t.reopened == 1
    svc.set_status(db, hr, t, "resolved")
    with pytest.raises(HTTPException):
        svc.rate(db, ravi, t, 7, None)
    svc.rate(db, ravi, t, 4, "Quick")
    assert t.status == "closed" and t.rating == 4
    t2 = svc.create(db, ravi, cat(db, "HR").id, "Form 16", "When is Form 16 issued?")
    svc.set_status(db, hr, t2, "resolved")
    out = svc.run_due(db, now=t2.resolved_at + timedelta(days=8))
    assert out["closed"] == 1 and t2.status == "closed"


def test_reminder_then_escalation_once(db):
    hr, it, ravi = people(db)
    boss = make_employee(db, "Boss", role="manager")
    it.reporting_manager_id = boss.id
    c = cat(db, "IT")
    c.owners = {"all": [it.id]}
    db.commit()
    t = svc.create(db, ravi, c.id, "VPN", "The VPN does not connect from home")
    svc.assign(db, it, t, it.id)
    before = db.query(Notification).filter(Notification.employee_id == boss.id).count()
    r = svc.run_due(db, now=t.response_remind_at + timedelta(minutes=1))
    assert r["reminders"] == 1 and r["escalations"] == 0
    r = svc.run_due(db, now=t.response_due + timedelta(minutes=1))
    assert r["escalations"] == 1 and t.response_breached
    assert db.query(Notification).filter(Notification.employee_id == boss.id).count() == before + 1
    assert svc.run_due(db, now=t.response_due + timedelta(hours=1))["escalations"] == 0      # once
    with pytest.raises(HTTPException):
        svc.assign(db, it, t, ravi.id)                                            # not a handler
    item = [i for i in svc.inbox_items(db, it) if i["id"] == t.id][0]
    assert item["kind"] == "help" and item["overdue"]


def test_grievances_only_for_the_committee_even_hr_cannot_see(db):
    hr, it, ravi = people(db)
    member = make_employee(db, "Member", role="manager")
    db.add(HelpCommittee(member_id=member.id))
    db.commit()
    g = cat(db, "Grievance (confidential)")
    t = svc.create(db, ravi, g.id, "Shift lead", "He shouts at us every day", anonymous=True)
    assert svc.can_see(db, member, t) and not svc.can_see(db, hr, t) and svc.can_see(db, ravi, t)
    v = svc.ticket_view(db, t, member)
    assert v["employee"] is None and v["anonymous"]
    assert svc.ticket_view(db, t, ravi)["employee"]["id"] == ravi.id
    assert [x.id for x in svc.queue(db, hr)] == [] and [x.id for x in svc.queue(db, member)] == [t.id]
    assert {e.id for e in svc.handlers_for(db, t)} == {member.id}
    assert db.query(Notification).filter(Notification.employee_id == hr.id).count() == 0
    r = svc.run_due(db, now=t.response_due + timedelta(minutes=1))
    assert r["escalations"] == 1 and db.query(Notification).filter(Notification.employee_id == hr.id).count() == 0


def test_suggestions_from_articles_with_the_ai_and_without(db, monkeypatch):
    hr, it, ravi = people(db)
    db.add(HelpArticle(title="How do I download my payslip?", body="Open Payroll, then My payslips, and tap Download.",
                       status="published"))
    db.add(HelpArticle(title="Draft about payslips", body="not yet", status="draft"))
    db.commit()
    calls = []

    def fake(db, **kw):
        calls.append(kw)
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content="Open Payroll → My payslips. [1]"))])

    monkeypatch.setattr(llm_service, "complete", fake)
    s = svc.suggest(db, ravi, "where is my payslip download", cat(db, "Payroll").id)
    assert [r["title"] for r in s["results"]] == ["How do I download my payslip?"] and s["ai"] == "ok"
    assert calls[0]["timeout"] == svc.AI_TIMEOUT and "Payroll" in s["answer"]

    def slow(db, **kw):
        raise TimeoutError("timed out")

    monkeypatch.setattr(llm_service, "complete", slow)
    s = svc.suggest(db, ravi, "payslip download", None)
    assert s["ai"] == "timeout" and s["results"] and s["answer"] is None
    calls.clear()
    monkeypatch.setattr(llm_service, "complete", fake)
    s = svc.suggest(db, ravi, "payslip download harassment", cat(db, "Grievance (confidential)").id)
    assert s["ai"] == "skipped" and calls == []                                  # never sent to the AI
    svc.deflect(db, ravi, "payslip download", [s["results"][0]["id"]], None, True)
    assert db.query(HelpArticle).filter(HelpArticle.status == "published").one().helpful == 1
