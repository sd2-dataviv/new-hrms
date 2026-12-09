"""Roadmap 42 sweep, channels and people: the helpdesk team changes a ticket's priority, "Other" as a resign reason,
a key result is not edited as a plain goal, the inline key results of a new objective, MCP errors in plain words and
a half-day leave over MCP, dependant names, document numbers, and the author told when HR hides their post.

    pytest tests/test_sweep42_channels.py -v
"""
import asyncio
from datetime import date, timedelta

import httpx
import pytest
from fastapi import HTTPException

import app.models.benefits  # noqa: F401
import app.models.feed  # noqa: F401
import app.models.okr  # noqa: F401
from app.mcp import hr_client, leaves_tools
from app.models.helpdesk import HelpCategory, HelpMessage
from app.models.notification import Notification
from app.routers import goals as goals_router
from app.services import benefits, exits, feed, helpdesk, okr, vault
from test_punches import db, make_employee  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit
PDF = b"%PDF-1.4 test"


@pytest.fixture(autouse=True)
def setup(monkeypatch, tmp_path):
    monkeypatch.setattr(helpdesk, "FILES_DIR", str(tmp_path / "help"))
    monkeypatch.setattr(helpdesk, "_whatsapp", lambda db, emp, text: None)
    monkeypatch.setattr(vault, "FILES_DIR", str(tmp_path / "vault"))
    monkeypatch.setattr(vault, "_whatsapp", lambda db, emp, text: None)
    monkeypatch.setattr(feed, "FILES_DIR", str(tmp_path / "feed"))


# ─────────────────────────────────────────────────────────────── helpdesk: Change Priority

def test_the_helpdesk_team_changes_a_tickets_priority(db):
    hr = make_employee(db, "Hr", role="admin")
    ravi = make_employee(db, "Ravi")
    helpdesk.ensure_defaults(db)
    cat = db.query(HelpCategory).filter(HelpCategory.name == "HR").one()
    t = helpdesk.create(db, ravi, cat.id, "Payslip wrong", "The PF on my payslip is wrong", priority="high")
    assert helpdesk.ticket_view(db, t, hr)["can"]["priority"] is True
    assert helpdesk.ticket_view(db, t, ravi)["can"]["priority"] is False
    with pytest.raises(HTTPException) as e:                                  # the person can't make it urgent later
        helpdesk.set_priority(db, ravi, t, "urgent")
    assert e.value.status_code == 403
    with pytest.raises(HTTPException) as e:
        helpdesk.set_priority(db, hr, t, "critical")
    assert e.value.detail[0]["loc"][-1] == "priority"
    helpdesk.set_priority(db, hr, t, "urgent")
    helpdesk.set_priority(db, hr, t, "urgent")                               # the same again: no second event
    events = [m.body for m in db.query(HelpMessage).filter(HelpMessage.ticket_id == t.id, HelpMessage.kind == "event")]
    assert t.priority == "urgent" and events == ["Priority changed to Urgent"]
    helpdesk.set_status(db, hr, t, "resolved")
    with pytest.raises(HTTPException) as e:                                  # a solved ticket: reopen it first
        helpdesk.set_priority(db, hr, t, "low")
    assert e.value.status_code == 409


# ─────────────────────────────────────────────────────────────── exits: "Other" needs words

def test_other_as_the_resign_reason_needs_a_few_words(db):
    make_employee(db, "Hr", role="admin")
    ravi = make_employee(db, "Ravi")
    for words in (None, "abc"):
        with pytest.raises(HTTPException) as e:
            exits.resign(db, ravi, "other", words, None)
        assert e.value.detail[0]["loc"][-1] == "reason"
    c = exits.resign(db, ravi, "other", "Moving to my village farm", date.today() + timedelta(days=40))
    assert c.reason_code == "other" and c.reason == "Moving to my village farm"


# ─────────────────────────────────────────────────────────────── goals / OKR

def test_a_key_result_is_not_edited_as_a_plain_goal(db):
    hr = make_employee(db, "Hr", role="admin")
    ravi = make_employee(db, "Ravi", manager=hr)
    o = okr.create_objective(db, ravi, {"title": "Fewer rejects on line 2", "period": "Q4 2026", "key_results": [
        {"title": "Rejects under 2%", "target_value": 2, "lower_is_better": True, "start_value": 8, "unit": "%"},
        {"title": "Audits done", "target_value": 4}]})
    krs = sorted(okr.key_results(db, o), key=lambda g: g.id)
    assert [(g.lower_is_better, g.start_value, g.current_value) for g in krs] == [(True, 8, 8), (False, None, 0)]
    with pytest.raises(HTTPException) as e:
        goals_router.edit_goal(goal_id=krs[0].id, payload=goals_router.GoalUpdate(target_value=50), request=None,
                               db=db, current_user=hr)
    assert e.value.status_code == 409
    db.refresh(krs[0])
    assert krs[0].target_value == 2
    with pytest.raises(HTTPException) as e:                                  # inline: the start above the target
        okr.create_objective(db, ravi, {"title": "Zero escapes", "period": "Q4 2026", "key_results": [
            {"title": "Customer escapes", "target_value": 0, "lower_is_better": True}]})
    assert e.value.detail[0]["loc"][-1] == "start_value" and "key_results" in e.value.detail[0]["loc"][1]


# ─────────────────────────────────────────────────────────────── MCP

def test_mcp_errors_read_as_plain_words():
    detail = [{"loc": ["body", "login_time"], "msg": "Value error, Enter at least one time to correct",
               "type": "value_error"}, {"loc": ["body", "key_results", 1, "start_value"], "msg": "Above the target"}]
    assert hr_client._plain(detail) == "login_time: Enter at least one time to correct; key_results.1.start_value: Above the target"
    assert hr_client._plain("Not found") == "Not found"
    r = httpx.Response(422, json={"detail": detail[:1]}, request=httpx.Request("POST", "http://x/api/attendance/corrections"))
    with pytest.raises(Exception) as e:
        hr_client.HRClient._check(r)
    assert str(e.value).startswith("API error 422") and str(e.value).endswith("login_time: Enter at least one time to correct")


def test_mcp_asks_for_half_a_day(monkeypatch):
    sent = []

    async def fake(token, payload):
        sent.append(payload)
        return {"id": 1}
    monkeypatch.setattr(leaves_tools.client, "request_leave", fake)
    monkeypatch.setattr(leaves_tools, "_get_access_token", lambda ctx: "t")
    asyncio.run(leaves_tools.request_leave("casual", "2026-12-14", "2026-12-14", None, half_day="second"))
    asyncio.run(leaves_tools.request_leave("casual", "2026-12-15", "2026-12-15", None))
    assert sent[0]["half_day"] == "second" and "half_day" not in sent[1]


# ─────────────────────────────────────────────────────────────── dependants and documents

def test_dependant_names_follow_the_person_name_rules(db):
    ravi = make_employee(db, "Ravi")
    for bad in ("<b>Sita</b>", "=HYPERLINK(1)"):
        with pytest.raises(HTTPException) as e:
            benefits.save_dependant(db, ravi, {"name": bad, "relation": "spouse"})
        assert e.value.detail[0]["loc"][-1] == "name"
    assert benefits.save_dependant(db, ravi, {"name": "Sita Devi", "relation": "spouse"}).id


def test_preboarding_brings_one_spouse(db):
    ravi = make_employee(db, "Ravi")
    n = benefits.from_preboarding(db, ravi, [{"relation": "Wife", "name": "Sita"}, {"relation": "wife", "name": "Gita"},
                                             {"relation": "Son", "name": "Anu"}])
    assert n == 2


def test_a_document_number_has_letters_or_digits(db):
    make_employee(db, "Hr", role="admin")
    ravi = make_employee(db, "Ravi")
    for bad in ("@@@", "<script>1</script>"):
        with pytest.raises(HTTPException) as e:
            vault.add_mine(db, ravi, {"kind": "degree", "number": bad}, "d.pdf", PDF)
        assert e.value.detail[0]["loc"][-1] == "number"
    assert vault.add_mine(db, ravi, {"kind": "degree", "number": "BE/2014-77"}, "d.pdf", PDF).number == "BE/2014-77"


# ─────────────────────────────────────────────────────────────── feed: the author is told

def test_the_author_is_told_when_hr_hides_their_post(db):
    hr = make_employee(db, "Hr", role="admin")
    ravi = make_employee(db, "Ravi")
    p = feed.create_post(db, ravi, "award", "Thanks Sita for staying late")
    feed.set_post_hidden(db, hr, p.id, True, "Names a person without asking")
    feed.set_post_hidden(db, hr, p.id, True, "Again")                        # hidden already: nothing new
    told = db.query(Notification).filter(Notification.employee_id == ravi.id).all()
    assert [(n.title, n.message, n.link) for n in told] == [("HR hid your post", "Names a person without asking", "/feed")]
    feed.set_post_hidden(db, hr, p.id, False)
    assert db.query(Notification).filter(Notification.employee_id == ravi.id,
                                         Notification.title == "Your post is back in the feed").count() == 1
    own = feed.announce(db, hr, {"text": "Canteen closed on Friday", "audience": None})["post"]
    before = db.query(Notification).filter(Notification.employee_id == hr.id).count()
    feed.set_post_hidden(db, hr, own.id, True)                               # HR's own post: no note to themselves
    assert db.query(Notification).filter(Notification.employee_id == hr.id).count() == before


def test_a_key_result_is_due_inside_its_objectives_period(db):
    ravi = make_employee(db, "Ravi")
    o = okr.create_objective(db, ravi, {"title": "Fewer rejects on line 2", "period": "Q4 2026"})
    for bad in (date(2026, 9, 30), date(2027, 1, 1), "31-12-2026"):
        with pytest.raises(HTTPException) as e:
            okr.add_key_result(db, ravi, o, {"title": "Rejects under 2%", "target_value": 2, "due_date": bad})
        assert e.value.detail[0]["loc"][-1] == "due_date"
    g = okr.add_key_result(db, ravi, o, {"title": "Rejects under 2%", "target_value": 2, "due_date": date(2026, 11, 30)})
    assert g.due_date == date(2026, 11, 30)
    with pytest.raises(HTTPException) as e:
        okr.update_key_result(db, ravi, g.id, {"due_date": date(2027, 3, 1)})
    assert e.value.detail[0]["loc"][-1] == "due_date"
    okr.update_key_result(db, ravi, g.id, {"due_date": None})               # cleared: the period's end
    db.refresh(g)
    assert g.due_date == date(2026, 12, 31)
