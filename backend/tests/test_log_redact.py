"""2026-11-30: tokens kept out of the logs: the live camera's socket takes its token in the first message, and
uvicorn's lines lose tokens, codes and the secret part of link paths.

    pytest tests/test_log_redact.py -v
"""
import logging

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core import log_redact
from app.routers import face

pytestmark = pytest.mark.unit


def test_query_tokens_and_link_secrets_are_hidden():
    r = log_redact.redact
    assert r('"WebSocket /api/face/stream?token=eyJhbGciOi.abc.def" [accepted]') == \
        '"WebSocket /api/face/stream?token=***" [accepted]'
    assert r("GET /set-password?token=Zx9_kk-12345678901234&next=/home HTTP/1.1") == \
        "GET /set-password?token=***&next=/home HTTP/1.1"
    assert r("GET /api/x?a=1&code=123456") == "GET /api/x?a=1&code=***"
    assert r("POST /api/public/sign/Gsrx37NcgxmiXYniPhESHxcekcYDQA4J/verify HTTP/1.1") == \
        "POST /api/public/sign/***/verify HTTP/1.1"
    assert r("GET /api/public/offer/_eO8kL8OLoea5olc8oxRGaHpQZ-Vg27SW HTTP/1.1") == "GET /api/public/offer/*** HTTP/1.1"
    assert r("GET /api/public/calendar/abcdefghijklmnop1234.ics") == "GET /api/public/calendar/***.ics"
    assert r("GET /api/agreements/mine/12/pages/0 HTTP/1.1") == "GET /api/agreements/mine/12/pages/0 HTTP/1.1"
    assert r("GET /api/employees?search=alice HTTP/1.1") == "GET /api/employees?search=alice HTTP/1.1"


def test_the_filter_rewrites_uvicorns_records():
    rec = logging.LogRecord("uvicorn.access", logging.INFO, __file__, 1, '%s - "%s %s HTTP/%s" %d', (
        "1.2.3.4:5", "GET", "/api/face/stream?token=secret.jwt.value", "1.1", 101), None)
    assert log_redact.RedactFilter().filter(rec) is True
    assert "secret" not in rec.getMessage() and "token=***" in rec.getMessage()
    log_redact.install()
    log_redact.install()
    assert sum(isinstance(f, log_redact.RedactFilter) for f in logging.getLogger("uvicorn.access").filters) == 1


@pytest.fixture
def ws_client():
    app = FastAPI()
    app.include_router(face.router, prefix="/api")
    return TestClient(app)


def test_the_camera_socket_takes_its_token_in_the_first_message(ws_client):
    with ws_client.websocket_connect("/api/face/stream") as ws:
        ws.send_json({"token": "not-a-real-token"})
        assert ws.receive_json() == {"error": "Sign in again."}
    with ws_client.websocket_connect("/api/face/stream?token=also-wrong") as ws:     # a URL token is not read
        ws.send_json({})
        assert ws.receive_json() == {"error": "Sign in again."}
    with ws_client.websocket_connect("/api/face/stream") as ws:
        ws.send_text("not json")
        assert ws.receive_json() == {"error": "Sign in again."}
