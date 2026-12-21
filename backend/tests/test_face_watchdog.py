"""
Face-model watchdog (app/services/face_watchdog.py), in-process: the model's
/health and the AI Ecosystem API are fakes, so nothing real is restarted.
"""
import httpx
import pytest

from app.core.config import settings
from app.services import face_watchdog as wd

pytestmark = pytest.mark.unit

MODEL = "http://model.test:9600"
AIE = "https://aie.test/api"


class Fake:
    """The model and the AI Ecosystem, recording what the watchdog asked."""

    def __init__(self):
        self.model_up = False
        self.token = "tok-1"
        self.calls = []            # ("login",) / ("stop"|"start", token)
        self.control_status = 200

    def get(self, url, timeout=None):
        assert url in (f"{MODEL}/api/v1/health", f"{MODEL}/health")
        if not self.model_up:
            raise httpx.ConnectError("refused")
        return httpx.Response(200, json={"status": "ok"})

    def post(self, url, json=None, headers=None, timeout=None):
        if url == f"{AIE}/users/login":
            self.calls.append(("login",))
            if json["password"] != "pw":
                return httpx.Response(401, json={"detail": "Invalid credentials"})
            return httpx.Response(202, json={"data": {"access_token": self.token}})
        assert url == f"{AIE}/projects/controll-models/77"
        sent = headers["X-Auth-Token"]
        self.calls.append((json["status"], sent))
        if sent != self.token:
            return httpx.Response(401, json={"detail": "expired"})
        return httpx.Response(self.control_status, json={"ok": True})


@pytest.fixture
def fake(monkeypatch):
    f = Fake()
    monkeypatch.setattr(wd.httpx, "get", f.get)
    monkeypatch.setattr(wd.httpx, "post", f.post)
    target = {"url": MODEL, "project": "77"}
    monkeypatch.setattr(wd, "_target", lambda: dict(target))
    f.target = target
    monkeypatch.setattr(wd, "STOP_START_GAP_SECONDS", 0)
    for key, value in dict(AIE_API_URL=AIE, AIE_EMAIL="hr@x.test", AIE_PASSWORD="pw",
                           FACE_WATCHDOG_FAILURES=3, FACE_WATCHDOG_RESTART_WAIT_SECONDS=600).items():
        monkeypatch.setattr(settings, key, value)
    monkeypatch.setattr(wd, "_token", None)
    monkeypatch.setattr(wd, "_last_restart_at", None)
    monkeypatch.setattr(wd, "_state", {k: (0 if k in ("failures", "restarts") else None) for k in wd._state})
    return f


def test_off_until_the_default_model_has_a_project(fake, monkeypatch):
    fake.target["project"] = ""
    wd.check()
    assert fake.calls == [] and wd.state()["enabled"] is False


def test_model_up_means_nothing_to_do(fake):
    fake.model_up = True
    wd.check()
    s = wd.state()
    assert fake.calls == [] and s["model_up"] is True and s["failures"] == 0


def test_restarts_after_three_failed_checks_then_waits_for_it_to_load(fake):
    wd.check(); wd.check()
    assert fake.calls == []                                  # one or two misses: no restart yet
    wd.check()
    assert fake.calls == [("login",), ("stop", "tok-1"), ("start", "tok-1")]
    wd.check(); wd.check()
    assert len(fake.calls) == 3                              # still loading: not restarted again
    s = wd.state()
    assert s["restarts"] == 1 and s["model_up"] is False and s["last_error"] is None


def test_counting_starts_over_once_the_model_answers(fake):
    wd.check(); wd.check()
    fake.model_up = True
    wd.check()
    fake.model_up = False
    wd.check(); wd.check()
    assert fake.calls == [] and wd.state()["failures"] == 2


def test_expired_session_signs_in_again_once(fake):
    for _ in range(3):
        wd.check()
    fake.token = "tok-2"                                     # platform session expired
    wd._last_restart_at = None                               # pretend the wait is over
    wd.check()
    assert fake.calls[3:] == [("stop", "tok-1"), ("login",), ("stop", "tok-2"), ("start", "tok-2")]


def test_failed_sign_in_is_reported_not_raised(fake, monkeypatch):
    monkeypatch.setattr(settings, "AIE_PASSWORD", "wrong")
    for _ in range(3):
        wd.check()
    s = wd.state()
    assert s["restarts"] == 0 and "sign-in as hr@x.test failed (HTTP 401: Invalid credentials)" in s["last_error"]


def test_refused_start_is_reported(fake):
    fake.control_status = 500
    for _ in range(3):
        wd.check()
    assert "refused 'start' for project 77 (HTTP 500)" in wd.state()["last_error"]
