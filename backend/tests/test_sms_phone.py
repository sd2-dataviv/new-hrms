"""Roadmap 23: SMS through an Android phone (SMS Gateway for Android), WhatsApp through Meta, together.

A fake HTTP client stands in for the phone and for Meta: nothing is ever sent.

    pytest tests/test_sms_phone.py -v
"""
from datetime import datetime, timedelta

import httpx
import pytest

from app.models.employee import Employee
from app.models.messaging import MessageLog
from app.models.notification import Notification
from app.services import messaging
from test_punches import db, make_employee  # noqa: F401

pytestmark = pytest.mark.unit
PHONE = "+919953675155"
URL = "http://192.168.1.50:8080"


class R:
    def __init__(self, status, data=None):
        self.status_code, self._data = status, data or {}
        self.content, self.text, self.headers = b"x", str(data), {"content-type": "application/json"}

    def json(self):
        return self._data


class FakeHttp:
    """The phone at URL (Basic auth sms / pw) and Meta's Graph API."""
    def __init__(self, phone_down=False, wrong_auth=False, old_path=False):
        self.posts, self.phone_down, self.wrong_auth, self.old_path = [], phone_down, wrong_auth, old_path
        self.states = {}

    def post(self, url, auth=None, json=None, headers=None, timeout=None, **kw):
        self.posts.append((url, auth, json))
        if url.startswith(URL):
            if self.phone_down:
                raise httpx.ConnectError("no route to host")
            if self.wrong_auth:
                return R(401, {"message": "Unauthorized"})
            if self.old_path and url.endswith("/messages"):
                return R(404, {"message": "Not found"})
            self.states[json["id"]] = "Delivered"
            return R(202, {"id": json["id"], "state": "Pending", "recipients": [{"phoneNumber": json["phoneNumbers"][0],
                                                                               "state": "Pending"}]})
        return R(200, {"messages": [{"id": "wamid.1"}]})                       # Meta

    def get(self, url, auth=None, timeout=None, **kw):
        mid = url.rsplit("/", 1)[1]
        state = self.states.get(mid, "Failed")
        return R(200, {"id": mid, "state": state, "recipients": [{"state": state,
                                                                   **({"error": "No signal"} if state == "Failed" else {})}]})


def phone_setup(db, provider="off", **android):  # noqa: F811
    messaging.save_settings(db, {"provider": provider, "sms_via": "android",
                                 "android": {"url": URL, "username": "sms", **android}}, android_password="pw")


def person(db):  # noqa: F811
    e = make_employee(db, "Ravi")
    e.phone, e.whatsapp_opt_in = PHONE, True
    db.commit()
    return e


def test_who_sends_which_channel(db):  # noqa: F811
    assert messaging.phone_channels(db) == ["whatsapp", "sms"]                       # default: Test mode
    phone_setup(db)                                                                  # provider off, SMS phone
    assert messaging.provider_for(db, "sms") == "android" and messaging.provider_for(db, "whatsapp") is None
    messaging.save_settings(db, {"provider": "meta", "meta": {"phone_number_id": "123"}}, meta_token="t")
    assert messaging.phone_channels(db) == ["whatsapp", "sms"]                       # Meta + the phone
    assert messaging.provider_for(db, "whatsapp") == "meta" and messaging.provider_for(db, "sms") == "android"
    messaging.save_settings(db, {"provider": "test"})
    assert messaging.provider_for(db, "sms") == "test"                               # Test mode: nothing leaves
    messaging.save_settings(db, {"provider": "meta", "sms_via": "off"})
    assert messaging.phone_channels(db) == ["whatsapp"]


def test_an_sms_through_the_phone(db):  # noqa: F811
    phone_setup(db)
    emp = person(db)
    http = FakeHttp()
    log = messaging.notify_employee(db, emp, "test", background=False, client=http, channel="sms")
    assert log.provider == "android" and log.channel == "sms" and log.status == "sent", log.error
    url, auth, body = http.posts[-1]
    assert url == f"{URL}/messages" and auth == ("sms", "pw")
    assert body["phoneNumbers"] == [PHONE] and body["withDeliveryReport"] is True and body["textMessage"]["text"]
    assert log.provider_id == f"hrms-{log.id}"
    # read back: delivered
    assert messaging.refresh_android(db, client=http) == 1
    db.refresh(log)
    assert log.status == "delivered"


def test_older_app_path_and_a_failed_sms(db):  # noqa: F811
    phone_setup(db)
    emp = person(db)
    http = FakeHttp(old_path=True)
    log = messaging.notify_employee(db, emp, "test", background=False, client=http, channel="sms")
    assert log.status == "sent" and http.posts[-1][0] == f"{URL}/message"
    http.states[log.provider_id] = "Failed"
    messaging.refresh_android(db, client=http)
    db.refresh(log)
    assert log.status == "failed" and log.error == "No signal"


def test_phone_down_or_wrong_password(db):  # noqa: F811
    phone_setup(db)
    emp = person(db)
    for _ in range(2):
        log = messaging.notify_employee(db, emp, "test", background=False, client=FakeHttp(phone_down=True), channel="sms")
        assert log.status == "failed" and "didn't answer" in log.error
    hr = db.query(Employee).filter_by(role="admin").all()
    if hr:                                                                       # HR told once an hour, not per SMS
        assert db.query(Notification).filter_by(title="The SMS phone is not answering").count() == len(hr)
    log = messaging.notify_employee(db, emp, "test", background=False, client=FakeHttp(wrong_auth=True), channel="sms")
    assert log.status == "failed" and "username / password" in log.error


def test_hr_is_told_once_when_the_phone_is_down(db):  # noqa: F811
    make_employee(db, "Hr", role="admin")
    phone_setup(db)
    emp = person(db)
    for _ in range(3):
        messaging.notify_employee(db, emp, "test", background=False, client=FakeHttp(phone_down=True), channel="sms")
    assert db.query(Notification).filter_by(title="The SMS phone is not answering").count() == 1


def test_the_sim_limits(db):  # noqa: F811
    phone_setup(db, limit_minute=2, limit_day=300)
    emp = person(db)
    http = FakeHttp()
    out = [messaging.notify_employee(db, emp, "test", background=False, client=http, channel="sms").status
           for _ in range(3)]
    assert out == ["sent", "sent", "failed"]
    last = db.query(MessageLog).order_by(MessageLog.id.desc()).first()
    assert "2 a minute" in last.error and len(http.posts) == 2


def test_a_code_goes_by_meta_whatsapp_and_phone_sms_together(db):  # noqa: F811
    phone_setup(db, )
    messaging.save_settings(db, {"provider": "meta", "meta": {"phone_number_id": "123"}}, meta_token="t")
    http = FakeHttp()
    first = messaging.send_code(db, PHONE, "login_code", "482913", channels=("whatsapp", "sms"),
                                background=False, client=http, together=True)
    rows = db.query(MessageLog).filter_by(event="login_code").order_by(MessageLog.id).all()
    assert [(m.channel, m.provider, m.status) for m in rows] == [("whatsapp", "meta", "sent"), ("sms", "android", "sent")]
    assert first.channel_summary == "both"
    sms_body = next(b for u, a, b in http.posts if u.startswith(URL))
    assert "482913" in sms_body["textMessage"]["text"]                         # the real code goes to the phone
    assert all("482913" not in m.body for m in rows)                           # masked in the log


def test_meta_test_message_uses_hello_world(db):  # noqa: F811
    messaging.save_settings(db, {"provider": "meta", "meta": {"phone_number_id": "123"}}, meta_token="t")
    emp = person(db)
    http = FakeHttp()
    log = messaging.notify_employee(db, emp, "test", background=False, client=http, channel="whatsapp")
    assert log.template == "hello_world" and log.status == "sent"
    tpl = http.posts[-1][2]["template"]
    assert tpl == {"name": "hello_world", "language": {"code": "en_US"}}


def test_whatsapp_not_set_up_falls_back_to_sms(db):  # noqa: F811
    phone_setup(db)                                                            # provider off: no WhatsApp
    emp = person(db)
    log = messaging.notify_employee(db, emp, "test", background=False, client=FakeHttp())
    assert log.channel == "sms" and log.provider == "android"
