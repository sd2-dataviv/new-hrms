"""One person's one-time codes (sign-in, offer / joining link, applicant, e-sign) are masked in HR's message log."""
import pytest

from app.models.messaging import MessageLog
from app.routers.messaging import _log_view

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("event", ["login_code", "reset_code", "candidate_otp", "applicant_otp", "sign_code"])
def test_codes_are_masked(event):
    v = _log_view(MessageLog(id=1, channel="sms", to="+919845012345", event=event,
                             body="471070 is your code to open your letter."))
    assert "471070" not in v["body"] and v["body"].startswith("••••••")


def test_other_messages_are_shown():
    v = _log_view(MessageLog(id=2, channel="sms", to="+919845012345", event="offer_sent", body="Your offer: ref 123456"))
    assert "123456" in v["body"]
