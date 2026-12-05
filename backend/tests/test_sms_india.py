"""Roadmap 24: an Indian SMS provider with DLT (MSG91 built in, any other through generic HTTP).

A fake HTTP client stands in for the aggregators: nothing is ever sent.

    pytest tests/test_sms_india.py -v
"""
import json
from urllib.parse import parse_qs, urlparse

import httpx
import pytest

from app.models.messaging import MessageLog
from app.services import messaging
from test_punches import db, make_employee  # noqa: F401

pytestmark = pytest.mark.unit
PHONE = "+919953675155"


class R:
    def __init__(self, status, data=None, text=None):
        self.status_code, self._data = status, data
        self.text = text if text is not None else json.dumps(data or {})
        self.content = self.text.encode()

    def json(self):
        return self._data if self._data is not None else json.loads(self.text)


class FakeHttp:
    def __init__(self, answer=None, down=False):
        self.calls, self.answer, self.down = [], answer, down

    def post(self, url, headers=None, json=None, content=None, timeout=None, **kw):
        if self.down:
            raise httpx.ConnectTimeout("timed out")
        self.calls.append(("POST", url, headers or {}, json if json is not None else (content or b"").decode()))
        if "msg91" in url or url.endswith("/api/v5/flow"):
            return self.answer or R(200, {"type": "success", "message": "req-123"})
        return self.answer or R(200, text='{"status": "ok", "id": "g-77"}')

    def get(self, url, timeout=None, **kw):
        self.calls.append(("GET", url, {}, None))
        return self.answer or R(200, text='{"status": "ok", "id": "g-88"}')


def msg91(db, templates=None):  # noqa: F811
    messaging.save_settings(db, {"provider": "off", "sms_via": "india",
                                 "india": {"mode": "msg91", "header": "ACMEHR", "pe_id": "1201000000000001",
                                           "templates": templates if templates is not None
                                           else {"login_code:en": "tpl-en", "login_code:hi": "tpl-hi"}}},
                            india_key="msg91-key")


def code(db, http, lang="en", event="login_code"):  # noqa: F811
    messaging.send_code(db, PHONE, event, "482913", lang=lang, channels=("sms",), background=False, client=http)
    return db.query(MessageLog).order_by(MessageLog.id.desc()).first()


def test_dlt_texts_and_values():
    rows = {(r["event"], r["language"]): r for r in messaging.dlt_rows()}
    en = rows[("login_code", "en")]
    assert en["text"].startswith("{#var#} is your code to sign in") and en["vars"] == ["code"] and not en["unicode"]
    assert rows[("login_code", "hi")]["unicode"] and "{#var#}" in rows[("login_code", "hi")]["text"]
    assert {e for e, _ in rows} == {"login_code", "reset_code", "candidate_otp", "applicant_otp"}


def test_msg91_sends_with_its_template_and_the_code_as_var1(db):  # noqa: F811
    msg91(db)
    http = FakeHttp()
    log = code(db, http)
    assert log.provider == "india" and log.status == "sent" and log.provider_id == "req-123", log.error
    _, url, headers, body = http.calls[-1]
    assert url.endswith("/api/v5/flow") and headers["authkey"] == "msg91-key"
    assert body == {"template_id": "tpl-en", "short_url": "0", "recipients": [{"mobiles": "919953675155", "VAR1": "482913"}]}
    assert "482913" not in log.body                                        # masked in the log


def test_hindi_uses_its_own_template(db):  # noqa: F811
    msg91(db)
    http = FakeHttp()
    code(db, http, lang="hi")
    assert http.calls[-1][3]["template_id"] == "tpl-hi"


def test_no_template_for_the_language_is_not_sent(db):  # noqa: F811
    msg91(db)
    http = FakeHttp()
    log = code(db, http, lang="ar")
    assert log.status == "failed" and "No DLT template for login_code (ar)" in log.error and not http.calls


def test_msg91_error_and_unreachable(db):  # noqa: F811
    msg91(db)
    log = code(db, FakeHttp(answer=R(401, {"type": "error", "message": "Authentication failure"})))
    assert log.status == "failed" and "MSG91 401: Authentication failure" in log.error
    log = code(db, FakeHttp(down=True))
    assert log.status == "failed" and "didn't answer" in log.error


def test_generic_post_json_with_placeholders(db):  # noqa: F811
    messaging.save_settings(db, {"provider": "off", "sms_via": "india", "india": {
        "mode": "generic", "header": "ACMEHR", "pe_id": "PE1", "templates": {"login_code:en": "DLT-77"},
        "generic": {"method": "POST", "url": "https://sms.example.in/send", "content_type": "json",
                    "body": '{"to": "{to}", "msg": "{text}", "tpl": "{template_id}", "from": "{header}", '
                            '"pe": "{pe_id}", "key": "{key}"}', "success_text": "ok"}}}, india_key="k1")
    http = FakeHttp()
    log = code(db, http)
    assert log.status == "sent" and log.provider_id == "g-77", log.error
    sent = json.loads(http.calls[-1][3])
    assert sent["to"] == "919953675155" and sent["tpl"] == "DLT-77" and sent["from"] == "ACMEHR" and sent["pe"] == "PE1"
    assert "482913" in sent["msg"] and sent["key"] == "k1"
    log = code(db, FakeHttp(answer=R(200, text='{"status": "error"}')))
    assert log.status == "failed" and "SMS provider said" in log.error


def test_generic_get_url_encodes_values(db):  # noqa: F811
    messaging.save_settings(db, {"provider": "off", "sms_via": "india", "india": {
        "mode": "generic", "templates": {"login_code:hi": "DLT-HI"},
        "generic": {"method": "GET", "url": "https://sms.example.in/send?to={to}&text={text}&dlt={template_id}&u={unicode}"}}},
        india_key="k1")
    http = FakeHttp()
    code(db, http, lang="hi")
    q = parse_qs(urlparse(http.calls[-1][1]).query)
    assert q["dlt"] == ["DLT-HI"] and q["u"] == ["1"] and "482913" in q["text"][0]


def test_other_messages_do_not_go_by_dlt_sms(db):  # noqa: F811
    msg91(db)
    emp = make_employee(db, "Ravi")
    emp.phone, emp.whatsapp_opt_in = PHONE, True
    db.commit()
    log = messaging.notify_employee(db, emp, "leave_approved", background=False, client=FakeHttp(),
                                    kind="casual", dates="1 Dec")
    assert log is None                                     # no WhatsApp set up, and leave isn't on DLT


def test_delivery_reports(db):  # noqa: F811
    msg91(db)
    a = code(db, FakeHttp(answer=R(200, {"type": "success", "message": "req-A"})))
    b = code(db, FakeHttp(answer=R(200, {"type": "success", "message": "req-B"})))
    n = messaging.india_report(db, [{"requestId": "req-A", "status": "1"},
                                    {"requestId": "req-B", "status": "17", "failureReason": "Blocked number"},
                                    {"requestId": "unknown", "status": "1"}])
    assert n == 2
    db.refresh(a)
    db.refresh(b)
    assert a.status == "delivered" and b.status == "failed" and b.error == "Blocked number"


def test_report_address_is_secret(db):  # noqa: F811
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.core.database import get_db
    from app.routers import messaging as messaging_router
    msg91(db)
    log = code(db, FakeHttp(answer=R(200, {"type": "success", "message": "req-Z"})))
    secret = messaging.settings_of(db)["india"]["report_secret"]
    assert len(secret) >= 24
    api = FastAPI()
    api.include_router(messaging_router.router, prefix="/api")
    api.dependency_overrides[get_db] = lambda: db
    c = TestClient(api)
    assert c.post("/api/messaging/sms-report/wrong", json={"requestId": "req-Z", "status": "1"}).status_code == 404
    assert c.post(f"/api/messaging/sms-report/{secret}", json={"requestId": "req-Z", "status": "1"}).json() == {"updated": 1}
    db.refresh(log)
    assert log.status == "delivered"
