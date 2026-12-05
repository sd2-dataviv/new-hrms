"""Phase 7 B: WhatsApp / SMS to employees.

Numbers in E.164 by the entity's country, the text in the employee's language,
consent and the events HR turned on, test mode (nothing leaves the server),
and the Meta WhatsApp Cloud API and Twilio calls (with a fake HTTP client).

    pytest tests/test_messaging.py -v
"""
import pytest

from app.core.langs import LANGS
from app.models.messaging import MessageLog
from app.services import messaging
from test_punches import db, make_employee  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit


def worker(db, **kw):
    e = make_employee(db, kw.pop("name", "Ravi Kumar"))
    e.phone, e.whatsapp_opt_in = kw.pop("phone", "9876543210"), kw.pop("opt_in", True)
    for k, v in kw.items():
        setattr(e, k, v)
    db.commit()
    return e


def test_numbers_get_their_country_code():
    assert messaging.e164("98765 43210", "IN") == "+919876543210"
    assert messaging.e164("+971 50 123 4567", "IN") == "+971501234567"
    assert messaging.e164("0501234567", "AE") == "+971501234567"
    assert messaging.e164("00966501234567", None) == "+966501234567"
    assert messaging.e164("919876543210", "IN") == "+919876543210"
    assert messaging.e164("12", "IN") is None and messaging.e164(None, "IN") is None


def test_the_text_is_in_the_employees_language():
    assert messaging.render("payslip_ready", "en", {"name": "Ravi", "month": "10/2026", "net": "INR 25,000.00"}) == \
        "Hello Ravi, your payslip for 10/2026 is ready. Net pay: INR 25,000.00."
    hi = messaging.render("leave_approved", "hi", {"name": "रवि", "kind": "आकस्मिक", "dates": "05 Nov"})
    assert "मंज़ूर" in hi and "05 नव॰" in hi and "{" not in hi
    assert "{" not in messaging.render("shift_changed", "ar", {"name": "أحمد", "shift": "A 06:00", "from": "1 Dec"})
    for lang in LANGS:                                         # every event in every language
        assert set(messaging.TEXTS[lang]) == set(messaging.TEXTS["en"])


def test_test_mode_records_without_sending(db):
    e = worker(db, language="hi")
    log = messaging.notify_employee(db, e, "payslip_ready", month="10/2026", net="INR 100.00")
    assert log.status == "test" and log.provider == "test" and log.to == "+919876543210"
    assert log.language == "hi" and "रवि" not in log.body and "Ravi" in log.body and log.template == "hrms_payslip_ready"


def test_no_consent_no_phone_or_event_off_sends_nothing(db):
    assert messaging.notify_employee(db, worker(db, name="A", opt_in=False), "leave_approved", kind="x", dates="y") is None
    assert messaging.notify_employee(db, worker(db, name="B", phone=None), "leave_approved", kind="x", dates="y") is None
    e = worker(db, name="C")
    messaging.save_settings(db, {"events": {"leave_approved": False}})
    assert messaging.notify_employee(db, e, "leave_approved", kind="x", dates="y") is None
    messaging.save_settings(db, {"provider": "off"})
    assert messaging.notify_employee(db, e, "payslip_ready", month="m", net="n") is None
    assert db.query(MessageLog).count() == 0


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    """A test must never reach graph.facebook.com or api.twilio.com."""
    def refuse(*a, **kw):
        raise AssertionError("a test tried to call a real messaging API")
    monkeypatch.setattr(messaging.httpx, "post", refuse)


class FakeHttp:
    def __init__(self, status=200, body=None):
        self.status, self.body, self.calls = status, body or {}, []

    def post(self, url, **kw):
        self.calls.append((url, kw))
        import httpx
        return httpx.Response(self.status, json=self.body)


def test_whatsapp_cloud_api_template(db):
    e = worker(db, language="ar")
    messaging.save_settings(db, {"provider": "meta", "meta": {"phone_number_id": "1234567890"}}, meta_token="EAAtoken")
    http = FakeHttp(body={"messages": [{"id": "wamid.ABC"}]})      # never the real API from a test
    log = messaging.notify_employee(db, e, "overtime_approved", background=False, client=http, hours="2", date="05 Nov")
    url, kw = http.calls[0]
    assert url == "https://graph.facebook.com/v26.0/1234567890/messages"
    assert kw["headers"]["Authorization"] == "Bearer EAAtoken"
    t = kw["json"]["template"]
    assert (t["name"], t["language"]["code"]) == ("hrms_overtime_approved", "ar") and kw["json"]["to"] == "919876543210"
    assert [p["text"] for p in t["components"][0]["parameters"]] == ["Ravi", "2", "05 Nov"]
    assert (log.status, log.provider_id) == ("sent", "wamid.ABC")
    log = messaging.deliver(db, log, [], client=FakeHttp(400, {"error": {"message": "Template not approved"}}))
    assert log.status == "failed" and "Template not approved" in log.error


def test_twilio_sms_and_whatsapp(db):
    e = worker(db)
    messaging.save_settings(db, {"provider": "twilio", "channel": "sms",
                                 "twilio": {"account_sid": "AC1", "from_sms": "+15005550006", "from_whatsapp": "+14155238886"}},
                            twilio_token="tok")
    http = FakeHttp(201, {"sid": "SM1"})
    log = messaging.notify_employee(db, e, "test", background=False, client=http)
    url, kw = http.calls[0]
    assert url.endswith("/Accounts/AC1/Messages.json") and kw["auth"] == ("AC1", "tok")
    assert kw["data"]["To"] == "+919876543210" and kw["data"]["From"] == "+15005550006" and "test" in kw["data"]["Body"]
    assert (log.status, log.provider_id) == ("sent", "SM1")
    log.channel = "whatsapp"
    http = FakeHttp(201, {"sid": "SM2"})
    messaging.deliver(db, log, [], client=http)
    assert http.calls[0][1]["data"]["To"] == "whatsapp:+919876543210"
    assert http.calls[0][1]["data"]["From"] == "whatsapp:+14155238886"


def test_missing_credentials_fail_clearly(db):
    e = worker(db)
    messaging.save_settings(db, {"provider": "meta"})
    log = messaging.notify_employee(db, e, "test", background=False, client=FakeHttp())
    assert log.status == "failed" and "not set" in log.error
