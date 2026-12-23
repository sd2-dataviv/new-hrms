"""The AI model choice (services/ai_model.py) and the AI settings endpoints.

In-process, with the Ollama server replaced by a fake /api/tags answer, so
nothing leaves the machine.

    pytest tests/test_ai_model.py -v
"""

import os

os.environ.setdefault("DATABASE_URL", "sqlite://")
os.environ.setdefault("SECRET_KEY", "unit-test")

import httpx
import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import app.models  # noqa: F401
from app.core.config import settings
from app.core.database import Base
from app.models.audit_log import AuditLog
from app.models.employee import Employee
from app.routers import ai_settings
from app.services import ai_model, timeguard

pytestmark = pytest.mark.unit

SERVER = "https://ollama.example.test"
TAGS = {"models": [
    {"name": "bge-m3:latest", "details": {"parameter_size": "566.70M", "context_length": 8192},
     "capabilities": ["embedding"]},
    {"name": "small:3b", "details": {"parameter_size": "3.1B", "context_length": 32768},
     "capabilities": ["completion", "tools"]},
    {"name": "thinker:9b", "details": {"parameter_size": "9.0B", "context_length": 262144},
     "capabilities": ["completion", "vision", "tools", "thinking"]},
    {"name": "big:26b", "details": {"parameter_size": "25.8B", "context_length": 262144},
     "capabilities": ["completion", "tools", "thinking"]},
    {"name": "notools:70b", "details": {"parameter_size": "70B", "context_length": 8192},
     "capabilities": ["completion"]},
]}


@pytest.fixture
def db():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    yield session
    session.close()
    engine.dispose()


@pytest.fixture
def server(monkeypatch):
    """A fake Ollama server: `server.tags` is what /api/tags returns, `server.calls` what was asked."""
    class Fake:
        tags = TAGS
        status = 200
        calls = []
    def get(url, headers=None, timeout=None):
        Fake.calls.append((url, headers))
        if Fake.status is None:
            raise httpx.ConnectError("refused")
        return httpx.Response(Fake.status, json=Fake.tags, request=httpx.Request("GET", url))
    monkeypatch.setattr(ai_model.httpx, "get", get)
    monkeypatch.setattr(settings, "OLLAMA_URL", SERVER)
    monkeypatch.setattr(settings, "OLLAMA_API_KEY", "")
    monkeypatch.setattr(settings, "OLLAMA_MODEL", "")
    ai_model._cache.clear()
    yield Fake
    ai_model._cache.clear()


@pytest.fixture
def admin(db):
    e = Employee(name="Admin", email="admin@example.test", hashed_password="x", role="admin")
    db.add(e)
    db.commit()
    return e


def test_parameter_sizes():
    assert ai_model.param_billions("9.0B") == 9.0
    assert ai_model.param_billions("566.70M") == pytest.approx(0.5667)
    assert ai_model.param_billions("70B") == 70.0
    assert ai_model.param_billions(None) == 0.0


def test_only_chat_models_with_tools_are_usable(server):
    models = ai_model.list_models(SERVER)
    usable = [m["name"] for m in models if m["usable"]]
    assert usable == ["big:26b", "thinker:9b", "small:3b"]          # largest first
    assert {m["name"] for m in models if not m["usable"]} == {"bge-m3:latest", "notools:70b"}


def test_auto_picks_the_largest_usable_model(db, server):
    c = ai_model.choose(db)
    assert (c.model, c.auto, c.thinking, c.warning) == ("big:26b", True, True, None)
    assert ai_model.model_kwargs(c) == {"model": "big:26b", "reasoning_effort": "none"}


def test_a_pinned_model_wins_and_a_missing_one_falls_back(db, server):
    ai_model.save_config(db, model="small:3b")
    c = ai_model.choose(db)
    assert (c.model, c.auto) == ("small:3b", False)
    assert ai_model.model_kwargs(c) == {"model": "small:3b"}          # no thinking switch for it
    server.tags = {"models": [m for m in TAGS["models"] if m["name"] != "small:3b"]}
    ai_model._cache.clear()
    c = ai_model.choose(db)
    assert c.model == "big:26b" and c.auto and "no longer on the server" in c.warning


def test_ollama_model_in_env_is_the_default_until_hr_chooses(db, server, monkeypatch):
    monkeypatch.setattr(settings, "OLLAMA_MODEL", "small:3b")       # e.g. the test stack: a light, fast model
    c = ai_model.choose(db)
    assert (c.model, c.auto, c.source, c.warning) == ("small:3b", False, "env", None)
    ai_model.save_config(db, model="thinker:9b")                   # HR's choice wins
    assert ai_model.choose(db).source == "chosen"
    ai_model.save_config(db, model="")
    monkeypatch.setattr(settings, "OLLAMA_MODEL", "bge-m3:latest")  # not a chat model: Auto, with a warning
    c = ai_model.choose(db)
    assert c.model == "big:26b" and c.auto and "OLLAMA_MODEL=bge-m3:latest" in c.warning


def test_saved_server_and_key_override_env(db, server):
    ai_model.save_config(db, url="https://other.example.test/", api_key="secret-key-1234")
    ai_model.choose(db)
    url, headers = server.calls[-1]
    assert url == "https://other.example.test/api/tags"
    assert headers == {"Authorization": "Bearer secret-key-1234"}
    ai_model.save_config(db, url="")                                  # back to OLLAMA_URL
    assert ai_model.get_config(db)["url"] == SERVER


def test_list_is_cached_for_a_minute(server):
    ai_model.list_models(SERVER)
    ai_model.list_models(SERVER)
    assert len(server.calls) == 1
    ai_model.list_models(SERVER, force=True)
    assert len(server.calls) == 2


def test_a_server_that_is_down_is_not_asked_again_at_once(server, monkeypatch):
    """Plan G: every page asks whether the AI is there."""
    server.status = None
    for _ in range(3):
        with pytest.raises(ai_model.AIUnavailable, match="Can't reach the AI server"):
            ai_model.list_models(SERVER)
    assert len(server.calls) == 1
    with pytest.raises(ai_model.AIUnavailable):
        ai_model.list_models(SERVER, force=True)                    # HR's Check button asks again
    assert len(server.calls) == 2
    server.status = 200
    clock = ai_model.time.monotonic()
    monkeypatch.setattr(ai_model.time, "monotonic", lambda: clock + ai_model.DOWN_SECONDS + 1)
    assert ai_model.list_models(SERVER) and len(server.calls) == 3    # and again once the wait is over


@pytest.mark.parametrize("status, text", [
    (None, "Can't reach the AI server"),
    (401, "refused the API key"),
    (500, "answered 500"),
])
def test_server_problems_are_explained(db, server, status, text):
    server.status = status
    with pytest.raises(ai_model.AIUnavailable) as err:
        ai_model.choose(db)
    assert text in str(err.value)


def test_no_server_set(db, monkeypatch):
    monkeypatch.setattr(settings, "OLLAMA_URL", "")
    with pytest.raises(ai_model.AIUnavailable) as err:
        ai_model.choose(db)
    assert "No AI server is set" in str(err.value)


def test_no_usable_model(db, server):
    server.tags = {"models": [TAGS["models"][0], TAGS["models"][4]]}
    with pytest.raises(ai_model.AIUnavailable) as err:
        ai_model.choose(db)
    assert "no model that can chat and use tools" in str(err.value)


def test_error_words():
    import openai
    req = httpx.Request("POST", "https://x/v1/chat/completions")
    assert "took too long" in ai_model.describe_error(openai.APITimeoutError(request=req))
    assert "Can't reach" in ai_model.describe_error(openai.APIConnectionError(request=req))
    not_found = openai.NotFoundError("nope", response=httpx.Response(404, request=req), body=None)
    assert "isn't available" in ai_model.describe_error(not_found)


# ── Settings endpoints ───────────────────────────────────────────────────────

def put(db, admin, **kw):
    """Roadmap 57: the server's part is the system root's (System Console -> Settings); the same save()."""
    from app.services.central_settings import Actor
    changed = ai_settings.save(db, ai_settings.AISettingsIn(**kw), Actor(admin))
    return ai_settings._view(db, refresh=changed, root=True)


def test_settings_view_lists_models_and_the_active_one(db, server, admin):
    hr = ai_settings.get_settings(refresh=False, db=db, _=admin)
    assert hr["managed"] and "url" not in hr and "models" not in hr and hr["active"]["model"] == "big:26b"
    v = ai_settings._view(db, root=True)
    assert v["url"] == SERVER and v["pinned_model"] == "" and v["error"] is None
    assert v["active"] == {"model": "big:26b", "auto": True, "thinking": True, "source": "auto"}
    assert [m["name"] for m in v["models"]][:3] == ["big:26b", "thinker:9b", "small:3b"]


def test_pinning_and_validation(db, server, admin):
    v = put(db, admin, model="thinker:9b")
    assert v["pinned_model"] == "thinker:9b" and v["active"]["model"] == "thinker:9b" and not v["active"]["auto"]
    for bad, text in (("missing:1b", "not on the AI server"), ("notools:70b", "can't chat with tools"),
                      ("bge-m3:latest", "can't chat with tools")):
        with pytest.raises(HTTPException) as err:
            put(db, admin, model=bad)
        assert err.value.status_code == 400 and text in err.value.detail
    with pytest.raises(HTTPException):
        put(db, admin, url="ftp://nope")
    assert put(db, admin, model="")["active"]["auto"] is True          # back to Auto
    assert db.query(AuditLog).filter_by(action="ai_settings_updated").count() == 2


def test_key_is_never_shown(db, server, admin):
    v = put(db, admin, api_key="abcdefgh-SECRET-9876")
    assert v["api_key_set"] and v["api_key_hint"] == "…9876"
    assert "SECRET" not in str(v)


def test_timeguard_summary_falls_back_when_the_ai_fails(db, monkeypatch):
    monkeypatch.setattr(settings, "OLLAMA_URL", "")
    exc = [{"severity": "high", "date": "2026-11-02", "employee_name": "Alice", "title": "Punch outside the geofence",
            "detail": "1.4 km away", "rule": "outside_geofence"}]
    from datetime import date
    out = timeguard.summarise(db, exc, date(2026, 11, 1), date(2026, 11, 30))
    assert out["ai"] is False and "1 open exceptions" in out["summary"]
