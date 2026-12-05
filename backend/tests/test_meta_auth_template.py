"""Sign-in / reset codes through Meta WhatsApp go as "Authentication" templates: the code in the text AND in
the "Copy code" button. Other events (and candidate codes) keep the plain body-only template.

    pytest tests/test_meta_auth_template.py -v
"""
import pytest

from app.models.messaging import MessageLog
from app.services import messaging
from test_punches import db  # noqa: F401  (fixture)

pytestmark = pytest.mark.unit


class FakeHttp:
    def __init__(self):
        self.sent = []

    def post(self, url, headers=None, json=None, timeout=None, **kw):
        self.sent.append(json)

        class R:
            status_code, content = 200, b"{}"

            @staticmethod
            def json():
                return {"messages": [{"id": "wamid.test"}]}
        return R()


def send(db, event, values):
    messaging.save_settings(db, {"provider": "meta", "meta": {"phone_number_id": "123"}}, meta_token="test-token")
    log = MessageLog(event=event, to="+919953675155", channel="whatsapp", provider="meta",
                     template=f"hrms_{event}", language="en", body="x", status="queued")
    db.add(log)
    db.commit()
    http = FakeHttp()
    messaging.deliver(db, log, values, client=http)
    return http.sent[0]["template"]["components"], log


def test_login_and_reset_codes_carry_the_copy_code_button(db):
    for event in ("login_code", "reset_code"):
        comps, log = send(db, event, ["482913"])
        assert comps[0] == {"type": "body", "parameters": [{"type": "text", "text": "482913"}]}
        assert comps[1] == {"type": "button", "sub_type": "url", "index": "0",
                            "parameters": [{"type": "text", "text": "482913"}]}
        assert log.status != "failed"


def test_other_events_stay_body_only(db):
    comps, _ = send(db, "candidate_otp", ["Ravi", "482913"])
    assert [c["type"] for c in comps] == ["body"]
