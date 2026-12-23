"""Roadmap 28 L: self-service on WhatsApp: the webhook signatures and payloads, who it is, the menu and its
features (payslip, balance, a leave step by step, requests, attendance, holidays, claims, a ticket, stop /
start), managers approving, duplicates, the hourly limit, the step expiry, the language, Meta's and Twilio's
formats, the routes and the blanking of old messages.

    pytest tests/test_wa_selfservice.py -v
"""
import base64
import hashlib
import hmac
import json
from datetime import date, datetime, timedelta

import pytest

from app.models.helpdesk import HelpTicket
from app.models.holiday import Holiday
from app.models.leave import LeaveRequest
from app.models.messaging import MessageLog, WaSession
from app.models.payroll import PayrollRecord
from app.services import payslip_pdf
from app.services import wa_selfservice as svc
from test_punches import db, make_employee  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit
PHONE = "+919876543210"


@pytest.fixture
def ravi(db):
    boss = make_employee(db, "Boss", role="manager")
    boss.phone, boss.whatsapp_opt_in = "9811111111", True
    e = make_employee(db, "Ravi Kumar", manager=boss)
    e.phone, e.whatsapp_opt_in = "98765 43210", True
    svc.save_settings(db, {"enabled": True})
    db.commit()
    return e


def say(db, text=None, option=None, mid=None, phone=PHONE):
    return svc.handle(db, phone, text, option, mid, provider="test")


def ids(reply):
    return [o[0] for o in reply["options"]]


def test_signatures_and_payloads():
    raw = b'{"a":1}'
    good = "sha256=" + hmac.new(b"s3cret", raw, hashlib.sha256).hexdigest()
    assert svc.verify_meta(raw, good, "s3cret")
    assert not svc.verify_meta(raw + b" ", good, "s3cret") and not svc.verify_meta(raw, None, "s3cret")
    assert not svc.verify_meta(raw, good, None)
    form = {"From": "whatsapp:+919876543210", "Body": "hi", "MessageSid": "SM1"}
    url = "https://x.example/api/messaging/whatsapp/twilio"
    data = url + "Bodyhi" + "Fromwhatsapp:+919876543210" + "MessageSidSM1"
    sig = base64.b64encode(hmac.new(b"tok", data.encode(), hashlib.sha1).digest()).decode()
    assert svc.verify_twilio(url, form, sig, "tok") and not svc.verify_twilio(url, {**form, "Body": "x"}, sig, "tok")
    payload = {"object": "whatsapp_business_account", "entry": [{"changes": [{"value": {
        "messaging_product": "whatsapp", "metadata": {"phone_number_id": "1"},
        "messages": [{"from": "919876543210", "id": "wamid.1", "type": "text", "text": {"body": "payslip"}},
                     {"from": "919876543210", "id": "wamid.2", "type": "interactive",
                      "interactive": {"type": "list_reply", "list_reply": {"id": "m:balance", "title": "Leave balance"}}}],
        "statuses": [{"id": "wamid.9", "status": "failed", "errors": [{"code": 131047, "title": "Re-engagement"}]}]}}]}]}
    msgs, stats = svc.parse_meta(payload)
    assert [(m["from"], m["text"], m["option"]) for m in msgs] == [(PHONE, "payslip", None),
                                                                   (PHONE, "Leave balance", "m:balance")]
    assert stats == [{"id": "wamid.9", "status": "failed", "error": "Re-engagement"}]


def test_who_it_is(db, ravi):
    assert "not registered" in say(db, "hi", phone="+919000000000")[0]["text"]
    twin = make_employee(db, "Twin")
    twin.phone = "+91 98765-43210"
    db.commit()
    assert "not registered" in say(db, "hi")[0]["text"]          # two people on one number
    twin.phone = None
    ravi.is_active = False
    db.commit()
    assert "ended" in say(db, "hi")[0]["text"]
    ravi.is_active, ravi.whatsapp_opt_in = True, False
    db.commit()
    assert say(db, "balance")[0]["text"].startswith("Your leave balance")    # writing first: always answered
    out = say(db, "START")
    assert ravi.whatsapp_opt_in and out[1]["kind"] == "options"
    assert "won't send" in say(db, "stop")[0]["text"] and not ravi.whatsapp_opt_in


def test_menu_formats_and_numbers(db, ravi):
    m = say(db, "hi")[0]
    assert ids(m) == ["m:payslip", "m:balance", "m:apply", "m:myleaves", "m:attendance", "m:holidays", "m:claims", "m:help",
                      "m:gatepass"]
    body = svc.meta_body(PHONE, m)
    assert body["interactive"]["type"] == "list" and body["to"] == "919876543210"
    assert len(body["interactive"]["action"]["sections"][0]["rows"]) == 9
    assert all(len(r["title"]) <= 24 for r in body["interactive"]["action"]["sections"][0]["rows"])
    text = svc.as_text(m)
    assert "1. Payslip" in text and "8. Talk to HR" in text
    assert say(db, "2")[0]["text"].startswith("Your leave balance")      # a number picks from the menu
    assert "didn't understand" in say(db, "blah blah")[0]["text"]
    svc.save_settings(db, {"features": {"payslip": False}})
    assert "m:payslip" not in ids(say(db, "menu")[0])
    assert "not available" in say(db, option="m:payslip")[0]["text"]
    ravi.language = "hi"
    db.commit()
    assert say(db, "hi")[0]["text"].startswith("नमस्ते Ravi")


def test_apply_for_leave_step_by_step(db, ravi):
    lt = say(db, "chhutti chahiye")[0]
    assert ids(lt) == ["lt:casual", "lt:sick", "lt:earned", "lt:unpaid"]
    assert "Which dates" in say(db, option="lt:casual")[0]["text"]
    assert "couldn't read" in say(db, "someday")[0]["text"]
    day = date.today() + timedelta(days=3)
    while day.weekday() >= 5:                      # a working day, not a weekend
        day += timedelta(days=1)
    half = say(db, f"{day.day} {day.strftime('%b')}")[0]
    assert ids(half) == ["hd:full", "hd:first", "hd:second"]
    assert ids(say(db, option="hd:first")[0]) == ["rs:skip"]
    conf = say(db, "family function")[0]
    assert ids(conf) == ["cf:yes", "cf:no"] and "(first half)" in conf["text"]
    sent = say(db, option="cf:yes")[0]["text"]
    assert sent.startswith("Sent:")
    req = db.query(LeaveRequest).filter_by(employee_id=ravi.id).one()
    assert (req.start_date, req.half_day, req.days_requested, req.reason, req.status) == \
           (day, "first", 0.5, "family function", "pending")
    # the same day again: the app's own rule refuses it
    say(db, "leave")
    say(db, option="lt:casual")
    say(db, f"{day.day} {day.strftime('%b')}")
    say(db, option="hd:full")
    say(db, option="rs:skip")
    assert "overlaps" in say(db, option="cf:yes")[0]["text"]
    say(db, "leave")
    say(db, option="lt:sick")
    say(db, "tomorrow")
    say(db, option="hd:full")
    say(db, option="rs:skip")
    assert say(db, option="cf:no")[0]["text"].startswith("Cancelled")
    mine = say(db, option="m:myleaves")[0]["text"]
    assert "Casual" in mine and "waiting" in mine


def test_parse_dates():
    t = date(2026, 12, 20)
    assert svc.parse_dates("12-14 Jan", t) == (date(2027, 1, 12), date(2027, 1, 14))
    assert svc.parse_dates("24 dec", t) == (date(2026, 12, 24), date(2026, 12, 24))
    assert svc.parse_dates("25/12/2026", t) == (date(2026, 12, 25), date(2026, 12, 25))
    assert svc.parse_dates("kal", t) == (date(2026, 12, 21), date(2026, 12, 21))
    assert svc.parse_dates("31 feb", t) is None and svc.parse_dates("14-12 dec", t) is None


def test_payslip_balance_attendance_holidays_claims(db, ravi, monkeypatch):
    monkeypatch.setattr(payslip_pdf, "render", lambda rec, emp, ent, lang: b"%PDF-1.4 fake")
    assert "No payslip yet" in say(db, "payslip")[0]["text"]
    db.add_all([PayrollRecord(employee_id=ravi.id, year=2026, month=9, net_salary=21_000, status="final"),
                PayrollRecord(employee_id=ravi.id, year=2026, month=10, net_salary=22_500, status="final"),
                PayrollRecord(employee_id=ravi.id, year=2026, month=11, net_salary=23_000, status="draft")])
    db.commit()
    doc = say(db, "payslip")[0]
    assert doc["kind"] == "document" and "October 2026" in doc["text"] and "22,500.00" in doc["text"]
    assert doc["pdf"].startswith(b"%PDF")
    assert "September 2026" in say(db, "payslip september")[0]["text"]
    assert "No payslip for November" in say(db, "salary nov")[0]["text"]
    bal = say(db, "leave balance")[0]["text"]
    assert "Casual" in bal and "Sick" in bal
    assert "no punch yet" in say(db, "hajri")[0]["text"]
    db.add(Holiday(date=date.today() + timedelta(days=5), name="Founders Day"))
    db.commit()
    assert "Founders Day" in say(db, "holidays")[0]["text"]
    assert "No claims" in say(db, "claim")[0]["text"]


def test_ticket_duplicates_limit_and_expiry(db, ravi):
    assert "one message" in say(db, "talk to hr")[0]["text"]
    out = say(db, "My PF number is wrong on the payslip")[0]["text"]
    t = db.query(HelpTicket).one()
    assert f"#{t.id}" in out and t.employee_id == ravi.id
    assert say(db, "hi", mid="wamid.X") and say(db, "hi", mid="wamid.X") == []      # a duplicate
    s = db.query(WaSession).filter_by(phone=PHONE).one()
    say(db, "leave")
    s.expires_at = datetime.utcnow() - timedelta(minutes=1)
    db.commit()
    assert "didn't understand" in say(db, option="lt:casual")[0]["text"]               # the step expired
    svc.save_settings(db, {})
    cfg = svc.settings_of(db)
    for i in range(cfg["per_hour"] - db.query(MessageLog).filter_by(direction="in").count()):
        say(db, "balance")
    assert "Too many" in say(db, "balance")[0]["text"]
    assert say(db, "balance") == []


def test_manager_approves_and_rejects(db, ravi):
    boss = db.get(type(ravi), ravi.reporting_manager_id)
    other = make_employee(db, "Other")
    day = date.today() + timedelta(days=4)
    r1 = LeaveRequest(employee_id=ravi.id, leave_type="casual", start_date=day, end_date=day, days_requested=1,
                      status="pending", reason="Wedding")
    r2 = LeaveRequest(employee_id=ravi.id, leave_type="sick", start_date=day + timedelta(days=2),
                      end_date=day + timedelta(days=2), days_requested=1, status="pending")
    r3 = LeaveRequest(employee_id=other.id, leave_type="casual", start_date=day, end_date=day, days_requested=1,
                      status="pending")
    db.add_all([r1, r2, r3])
    db.commit()
    bp = "+919811111111"
    m = say(db, "hi", phone=bp)[0]
    assert "m:approvals" in ids(m)
    lst = say(db, option="m:approvals", phone=bp)[0]
    assert ids(lst) == [f"ap:{r1.id}", f"ap:{r2.id}"]                 # not someone else's report
    card = say(db, option=f"ap:{r1.id}", phone=bp)[0]
    assert "Wedding" in card["text"] and ids(card) == ["ad:approve", "ad:reject"]
    assert say(db, option="ad:approve", phone=bp)[0]["text"].startswith("Approved")
    db.refresh(r1)
    assert r1.status == "approved"
    say(db, option="m:approvals", phone=bp)
    say(db, option=f"ap:{r2.id}", phone=bp)
    assert "Why" in say(db, option="ad:reject", phone=bp)[0]["text"]
    assert say(db, "Short of people that week", phone=bp)[0]["text"].startswith("Rejected")
    db.refresh(r2)
    assert r2.status == "rejected"
    say(db, option="m:approvals", phone=bp)
    assert "Nothing" in say(db, option=f"ap:{r3.id}", phone=bp)[0]["text"]
    assert "m:approvals" not in ids(say(db, "hi")[0])                    # Ravi is no manager


def test_send_meta_document_and_list(db, ravi):
    from app.services import messaging
    messaging.save_settings(db, {"provider": "meta", "meta": {"phone_number_id": "123"}}, meta_token="T")
    calls = []

    class R:
        def __init__(self, code, data):
            self.status_code, self._d, self.content, self.text = code, data, b"x", json.dumps(data)

        def json(self):
            return self._d

    class Fake:
        def post(self, url, **kw):
            calls.append(("post", url, kw.get("json"), kw.get("data")))
            return R(200, {"id": "MEDIA1"} if url.endswith("/media") else {"messages": [{"id": "wamid.out"}]})

        def delete(self, url, **kw):
            calls.append(("delete", url, None, None))
            return R(200, {"success": True})

    doc = {"kind": "document", "pdf": b"%PDF", "filename": "p.pdf", "text": "Your payslip", "record_id": 1}
    svc.send_meta(db, PHONE, [doc, say(db, "hi")[0]], ravi.id, "en", client=Fake())
    assert [c[0] for c in calls] == ["post", "post", "delete", "post"]
    assert calls[0][1].endswith("/123/media") and calls[1][2]["document"]["id"] == "MEDIA1"
    assert calls[2][1].endswith("/MEDIA1") and calls[3][2]["interactive"]["type"] == "list"
    outs = db.query(MessageLog).filter_by(direction="out", provider="meta").all()
    assert [o.status for o in outs] == ["sent", "sent"] and outs[0].provider_id == "wamid.out"
    svc.statuses(db, [{"id": "wamid.out", "status": "failed", "error": "Re-engagement"}])
    db.refresh(outs[0])
    assert outs[0].status == "failed"


def test_routes_and_blanking(db, ravi, monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.core.database import get_db
    from app.core.dependencies import get_current_user
    from app.routers import wa_selfservice as router_mod
    from app.services import messaging
    from app.services.central_settings import Actor
    hr = make_employee(db, "Hr", role="admin")
    api = FastAPI()
    api.include_router(router_mod.router, prefix="/api")
    api.dependency_overrides[get_db] = lambda: db
    api.dependency_overrides[get_current_user] = lambda: hr
    c = TestClient(api)
    assert "verify_token" not in c.get("/api/messaging/self-service").json()        # 57: the link is the root's
    assert c.put("/api/messaging/self-service", json={"app_secret": "appsec"}).status_code == 403
    v = router_mod.save_link(db, Actor(hr), "appsec", False)
    assert v["meta_webhook"].endswith("/api/messaging/whatsapp/webhook") and v["verify_token"] and v["has_app_secret"]
    ok = c.get("/api/messaging/whatsapp/webhook", params={"hub.mode": "subscribe", "hub.verify_token": v["verify_token"],
                                                          "hub.challenge": "12345"})
    assert ok.status_code == 200 and ok.text == "12345"
    assert c.get("/api/messaging/whatsapp/webhook", params={"hub.mode": "subscribe", "hub.verify_token": "x",
                                                            "hub.challenge": "1"}).status_code == 403
    messaging.save_settings(db, {"provider": "meta"})
    sent = []
    monkeypatch.setattr(svc, "send_meta_later", lambda to, replies, emp_id, lang: sent.append((to, replies)))
    raw = json.dumps({"entry": [{"changes": [{"value": {"messages": [
        {"from": "919876543210", "id": "wamid.R1", "type": "text", "text": {"body": "balance"}}]}}]}]}).encode()
    sig = "sha256=" + hmac.new(b"appsec", raw, hashlib.sha256).hexdigest()
    assert c.post("/api/messaging/whatsapp/webhook", content=raw, headers={"X-Hub-Signature-256": sig}).status_code == 200
    assert sent and sent[0][0] == PHONE and sent[0][1][0]["text"].startswith("Your leave balance")
    assert c.post("/api/messaging/whatsapp/webhook", content=raw,
                  headers={"X-Hub-Signature-256": "sha256=00"}).status_code == 403
    messaging.save_settings(db, {}, twilio_token="tok")
    form = {"From": "whatsapp:+919876543210", "Body": "hi", "MessageSid": "SM9"}
    url = "http://testserver/api/messaging/whatsapp/twilio"
    data = url + "".join(k + form[k] for k in sorted(form))
    tsig = base64.b64encode(hmac.new(b"tok", data.encode(), hashlib.sha1).digest()).decode()
    t = c.post("/api/messaging/whatsapp/twilio", data=form, headers={"X-Twilio-Signature": tsig})
    assert t.status_code == 200 and "<Response><Message><Body>Hello Ravi" in t.text and "1. Payslip" in t.text
    assert c.post("/api/messaging/whatsapp/twilio", data=form, headers={"X-Twilio-Signature": "bad"}).status_code == 403
    chat = c.post("/api/messaging/self-service/test", json={"employee_id": ravi.id, "text": "hi"}).json()
    assert chat[0]["options"][0]["id"] == "m:payslip"
    conv = c.get("/api/messaging/self-service/conversations").json()
    assert {x["phone"] for x in conv} >= {PHONE, f"test-{ravi.id}"}
    old = db.query(MessageLog).filter_by(direction="in").first()
    old.created_at = datetime.utcnow() - timedelta(days=91)
    db.commit()
    assert svc.blank_old(db) == 1 and db.get(MessageLog, old.id).body == "—"
