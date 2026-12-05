"""Roadmap 28 P, part 3: Slack / Teams channels: the address checked (Slack / Teams hosts, https, no user / password),
sealed and shown masked; only the chosen events posted; safe texts (no reason, pay or personal details); the Slack
and Teams (Adaptive Card) bodies; full HR only for set-up; the test message.

    pytest tests/test_chat_channels.py -v
"""
import json

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.models.integrations import ChatChannel
from app.services import chat_channels, secretbox, webhooks
from test_punches import db, make_employee  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit
SLACK = "https://hooks.slack.com/services/T000/B000/XXXXXXXXXXXX"
TEAMS = "https://prod-12.westeurope.logic.azure.com/workflows/abc/triggers/manual/paths/invoke?sig=zzz"


class FakeClient:
    sent: list = []

    def __init__(self, *a, **k):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def post(self, url, json=None, **k):
        FakeClient.sent.append((url, json))
        return type("R", (), {"status_code": 200})()


@pytest.fixture(autouse=True)
def fake(monkeypatch):
    FakeClient.sent = []
    monkeypatch.setattr(webhooks, "client_factory", FakeClient)
    monkeypatch.setattr(webhooks._pool, "submit", lambda fn, *a: fn(*a))          # at once, in the test
    from app.core.config import settings
    monkeypatch.setattr(settings, "PUBLIC_APP_URL", "https://hr.example", raising=False)


def test_address_checks():
    assert chat_channels.check_url("slack", SLACK) == SLACK
    assert chat_channels.check_url("teams", TEAMS) == TEAMS
    for kind, url in (("slack", "https://evil.example/hook"), ("slack", "http://hooks.slack.com/services/x"),
                      ("teams", "https://hooks.slack.com/services/x"), ("slack", "https://u:p@hooks.slack.com/x")):
        with pytest.raises(webhooks.BadUrl):
            chat_channels.check_url(kind, url)


def test_only_chosen_events_posted_with_safe_text(db, monkeypatch):
    from app.core import database
    monkeypatch.setattr(database, "SessionLocal", lambda: db)
    monkeypatch.setattr(db, "close", lambda: None)
    db.add(ChatChannel(kind="slack", name="#hr", url_sealed=secretbox.seal(SLACK),
                       events=["leave.requested", "payout.batch_done"]))
    db.add(ChatChannel(kind="teams", name="HR team", url_sealed=secretbox.seal(TEAMS), events=["payout.batch_done"]))
    db.commit()
    webhooks.emit(db, "leave.requested", {"name": "Ravi Kumar", "start_date": "2026-12-01", "end_date": "2026-12-02",
                                          "reason": "Wife's surgery", "leave_type": "sick"})
    webhooks.emit(db, "punch.flagged", {"name": "Ravi Kumar"})                  # nobody chose it
    assert len(FakeClient.sent) == 1
    url, body = FakeClient.sent[0]
    assert url == SLACK and "Ravi Kumar asked for leave 2026-12-01 to 2026-12-02" in body["text"]
    assert "surgery" not in json.dumps(body) and "sick" not in json.dumps(body)
    assert "<https://hr.example|Open in the HRMS>" in body["text"]
    webhooks.emit(db, "payout.batch_done", {"batch_id": 7, "label": "Salaries Nov", "status": "done", "total": 999999,
                                            "lines": {"paid": 3}})
    bodies = {u: b for u, b in FakeClient.sent[1:]}
    assert "Payment batch #7 (Salaries Nov) finished: done" in bodies[SLACK]["text"]
    card = bodies[TEAMS]["attachments"][0]
    assert card["contentType"] == "application/vnd.microsoft.card.adaptive"
    assert card["content"]["body"][0]["text"].startswith("Payment batch #7") and "999999" not in json.dumps(bodies[TEAMS])
    ch = db.query(ChatChannel).filter_by(kind="slack").one()
    assert ch.last_status == "200" and ch.failures == 0


def test_unknown_event_uses_its_name():
    assert chat_channels.text_for("employee.deactivated", {"salary": 50000}) == webhooks.EVENTS["employee.deactivated"]


def test_routes_full_hr_only_masked_and_test(db):
    from app.core.database import get_db
    from app.core.dependencies import get_current_user
    from app.routers import integrations as routes
    hr = make_employee(db, "Hr", role="admin")
    assistant = make_employee(db, "Asst", role="admin")
    assistant.hr_role = "assistant"
    db.commit()
    api = FastAPI()
    api.include_router(routes.router, prefix="/api")
    who = {"u": hr}
    api.dependency_overrides[get_db] = lambda: db
    api.dependency_overrides[get_current_user] = lambda: who["u"]
    c = TestClient(api)
    bad = c.post("/api/integrations/chat-channels", json={"kind": "slack", "name": "#hr", "url": "https://x.example/a",
                                                          "events": ["leave.requested"]})
    assert bad.status_code == 422 and bad.json()["detail"][0]["loc"][-1] == "url"
    r = c.post("/api/integrations/chat-channels", json={"kind": "slack", "name": "#hr", "url": SLACK,
                                                        "events": ["leave.requested", "nope"]})
    assert r.status_code == 422
    r = c.post("/api/integrations/chat-channels", json={"kind": "slack", "name": "#hr", "url": SLACK,
                                                        "events": ["leave.requested"]})
    assert r.status_code == 201 and "XXXXXX" not in r.json()["url"][:-6] and r.json()["url"].startswith("https://hooks.slack.com/")
    cid = r.json()["id"]
    assert c.post(f"/api/integrations/chat-channels/{cid}/test").json() == {"ok": True, "status": "200"}
    who["u"] = assistant
    assert c.post("/api/integrations/chat-channels", json={"kind": "slack", "name": "#x", "url": SLACK,
                                                           "events": ["leave.requested"]}).status_code == 403
    assert c.delete(f"/api/integrations/chat-channels/{cid}").status_code == 403
