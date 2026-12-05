"""Roadmap 19: a code to the phone goes on WhatsApp AND SMS at once (the same code), when HR's
"Send one-time codes" is "to every verified channel at once" (the default). "The first that works"
keeps the old chain (WhatsApp, then SMS when WhatsApp fails). Nothing is ever sent: the "test"
provider, or a fake HTTP client in place of httpx.

    pytest tests/test_codes_together.py -v
"""
import re

import pytest

from app.models.login_code import LoginCode
from app.models.messaging import MessageLog
from app.services import login_codes, messaging
from test_login_codes import client, clock, emails, send, turn_on, verify, worker  # noqa: F401
from test_punches import db  # noqa: F401

pytestmark = pytest.mark.unit

PHONE = "+919876500001"


class FakeResponse:
    def __init__(self, status, data):
        self.status_code, self._data, self.content = status, data, b"x"

    def json(self):
        return self._data


class FakeHttp:
    """Stands in for httpx: records each Twilio / Meta call; `refuse` = channels the provider refuses."""
    def __init__(self, refuse=()):
        self.calls, self.refuse = [], set(refuse)

    def post(self, url, **kw):
        body = kw.get("data") or kw.get("json") or {}
        to = str(body.get("To") or body.get("to") or "")
        channel = "whatsapp" if (to.startswith("whatsapp:") or "messaging_product" in body) else "sms"
        self.calls.append((channel, body))
        if channel in self.refuse:
            return FakeResponse(400, {"code": 63016, "message": "refused"})
        return FakeResponse(201, {"sid": "SM1", "messages": [{"id": "wamid.1"}]})


@pytest.fixture
def http(monkeypatch):
    fake = FakeHttp()
    monkeypatch.setattr(messaging, "httpx", fake)
    return fake


def twilio(db, whatsapp=True, sms=True):  # noqa: F811
    tw = {"account_sid": "AC1", "from_sms": "+15550001" if sms else "", "from_whatsapp": "+15550002" if whatsapp else ""}
    messaging.save_settings(db, {"provider": "twilio", "twilio": tw}, twilio_token="tok")


def logs(db):  # noqa: F811
    return db.query(MessageLog).filter(MessageLog.event == "login_code").order_by(MessageLog.id).all()


def code_row(db):  # noqa: F811
    return db.query(LoginCode).filter(LoginCode.purpose == "login").order_by(LoginCode.id.desc()).first()


def codes_in(calls):
    return [re.search(r"\d{6}", str(body)).group(0) for _, body in calls]


def test_test_provider_one_code_on_whatsapp_and_sms(db, client):  # noqa: F811
    turn_on(db)
    emp = worker(db, "Ravi", phone=PHONE)
    assert send(client, PHONE).status_code == 200
    rows = logs(db)
    assert [m.channel for m in rows] == ["whatsapp", "sms"] and {m.status for m in rows} == {"test"}
    code_a, code_b = (re.search(r"\d{6}", m.body).group(0) for m in rows)
    assert code_a == code_b                                           # the same code on both
    assert code_row(db).channel == "both"
    assert db.query(LoginCode).count() == 1                           # one code, counted once
    r = verify(client, PHONE, code_b)                                 # the SMS one works (it is the same)
    assert r.status_code == 200 and r.json()["employee_id"] == emp.id
    db.refresh(emp)
    assert emp.phone_verified_at is not None                          # and it proves the phone


def test_twilio_both_senders_get_it(db, http):  # noqa: F811
    turn_on(db)
    worker(db, "Ravi", phone=PHONE)
    twilio(db)
    login_codes.send(db, PHONE, "login", background=False)
    assert [c for c, _ in http.calls] == ["whatsapp", "sms"]
    assert len(set(codes_in(http.calls))) == 1
    assert [m.status for m in logs(db)] == ["sent", "sent"]
    assert all("••••••" in m.body for m in logs(db))                 # masked in the log with a real provider
    assert code_row(db).channel == "both"


def test_one_channel_failing_does_not_stop_the_other_and_nothing_is_resent(db, http):  # noqa: F811
    turn_on(db)
    worker(db, "Ravi", phone=PHONE)
    twilio(db)
    http.refuse = {"whatsapp"}
    login_codes.send(db, PHONE, "login", background=False)
    assert [c for c, _ in http.calls] == ["whatsapp", "sms"]          # two calls, no extra SMS
    assert [(m.channel, m.status) for m in logs(db)] == [("whatsapp", "failed"), ("sms", "sent")]
    assert code_row(db).channel == "sms"


def test_twilio_with_only_one_sender_uses_that_one(db, http):  # noqa: F811
    turn_on(db)
    worker(db, "Ravi", phone=PHONE)
    twilio(db, whatsapp=False)
    login_codes.send(db, PHONE, "login", background=False)
    assert [c for c, _ in http.calls] == ["sms"]
    assert code_row(db).channel == "sms"


def test_meta_sends_whatsapp_only(db, http):  # noqa: F811
    turn_on(db)
    worker(db, "Ravi", phone=PHONE)
    messaging.save_settings(db, {"provider": "meta", "meta": {"phone_number_id": "123"}}, meta_token="tok")
    login_codes.send(db, PHONE, "login", background=False)
    assert [c for c, _ in http.calls] == ["whatsapp"]
    assert [m.channel for m in logs(db)] == ["whatsapp"]


def test_first_that_works_keeps_the_old_chain(db, http):  # noqa: F811
    turn_on(db, deliver_to="first")
    worker(db, "Ravi", phone=PHONE)
    twilio(db)
    login_codes.send(db, PHONE, "login", background=False)
    assert [c for c, _ in http.calls] == ["whatsapp"]                 # WhatsApp worked: no SMS
    http.calls.clear()
    http.refuse = {"whatsapp"}
    login_codes.send(db, "+919876500009", "login", background=False)  # nobody: nothing sent
    assert http.calls == []


def test_first_that_works_falls_back_to_sms(db, http, clock):  # noqa: F811
    turn_on(db, deliver_to="first")
    worker(db, "Ravi", phone=PHONE)
    twilio(db)
    http.refuse = {"whatsapp"}
    login_codes.send(db, PHONE, "login", background=False)
    assert [c for c, _ in http.calls] == ["whatsapp", "sms"]
    assert code_row(db).channel == "sms"


def test_hr_unticked_sms_means_whatsapp_only(db, client):  # noqa: F811
    turn_on(db, channels=["whatsapp", "email"])
    worker(db, "Ravi", phone=PHONE)
    assert send(client, PHONE).status_code == 200
    assert [m.channel for m in logs(db)] == ["whatsapp"]
    assert code_row(db).channel == "whatsapp"


def test_limits_count_one_code_once(db, client, clock):  # noqa: F811
    turn_on(db)
    worker(db, "Ravi", phone=PHONE)
    for _ in range(5):
        assert send(client, PHONE).status_code == 200
        clock.advance(seconds=61)
    assert len(logs(db)) == 10                                         # 5 codes, each on two channels
    assert send(client, PHONE).status_code == 429                      # the 6th code in the hour


def test_codes_today_counts_both_channels(db, client):  # noqa: F811
    turn_on(db)
    worker(db, "Ravi", phone=PHONE)
    send(client, PHONE)
    today = login_codes.today(db)
    assert today["sent"] == 1 and today["by_channel"] == {"whatsapp": 1, "sms": 1, "email": 1}   # and the email
