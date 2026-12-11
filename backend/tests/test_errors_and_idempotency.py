"""Phase 10 A: one error format (RFC 9457), request ids, and Idempotency-Key.

    pytest tests/test_errors_and_idempotency.py -v
"""
import threading

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from pydantic import BaseModel, Field
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core import errors, idempotency
from app.core.idempotency import IdempotencyMiddleware, IdempotencyRecord

pytestmark = pytest.mark.unit


class Body(BaseModel):
    email: str = Field(..., min_length=5)
    days: int = Field(..., ge=1)


def make_app():
    app = FastAPI()
    errors.install(app)
    app.add_middleware(IdempotencyMiddleware)
    app.add_middleware(errors.RequestIdMiddleware)
    count = {"n": 0}

    @app.get("/api/missing")
    def missing():
        raise HTTPException(404, "Employee not found")

    @app.get("/api/conflict")
    def conflict():
        raise errors.AppError(412, "Changed by someone else", code="edit_conflict")

    @app.get("/api/boom")
    def boom():
        raise RuntimeError("secret internals that must not leak")

    @app.post("/api/leave")
    def leave(body: Body):
        count["n"] += 1
        return {"id": count["n"], "days": body.days}

    @app.post("/api/fail")
    def fail():
        count["n"] += 1
        raise HTTPException(503, "Down")

    @app.get("/api/own-422")
    def own_422():
        raise HTTPException(422, [{"loc": ["body", "custom", "blood_group"], "msg": "One of A+, B+", "type": "value_error"}])

    @app.get("/api/password")
    def password():
        raise HTTPException(403, "Change your password first")

    return app, count


@pytest.fixture
def client(monkeypatch):
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    IdempotencyRecord.__table__.create(engine)
    monkeypatch.setattr(idempotency, "_session", sessionmaker(bind=engine))
    from app.services import monitoring
    monkeypatch.setattr(monitoring, "server_error", lambda *a, **k: None)   # no alert (nor database) from the 500 test
    app, count = make_app()
    c = TestClient(app, raise_server_exceptions=False)
    c.count = count
    return c


def test_errors_are_problem_details_and_keep_detail(client):
    r = client.get("/api/missing")
    assert r.status_code == 404 and r.headers["content-type"].startswith("application/problem+json")
    body = r.json()
    assert body["detail"] == "Employee not found"                       # unchanged for existing callers
    assert body["code"] == "not_found" and body["type"] == "/errors/not_found" and body["status"] == 404
    assert body["instance"] == "/api/missing" and body["request_id"] == r.headers["x-request-id"]
    assert client.get("/api/conflict").json()["code"] == "edit_conflict"
    assert client.get("/api/password").json()["code"] == "password_change_required"


def test_validation_errors_name_the_fields(client):
    r = client.post("/api/leave", json={"email": "x", "days": 0})
    assert r.status_code == 422
    body = r.json()
    assert isinstance(body["detail"], list) and body["code"] == "validation_error"     # the old list stays
    assert {e["field"] for e in body["errors"]} == {"email", "days"}
    assert all(e["message"] for e in body["errors"])
    own = client.get("/api/own-422").json()                             # a handler's own field list
    assert own["code"] == "validation_error" and own["errors"] == [{"field": "custom.blood_group", "message": "One of A+, B+"}]


def test_an_unexpected_error_is_polite_and_has_a_reference(client, caplog):
    r = client.get("/api/boom", headers={"X-Request-ID": "trace-abc-123"})
    assert r.status_code == 500 and r.headers["x-request-id"] == "trace-abc-123"     # a sane incoming id is kept
    body = r.json()
    assert body["code"] == "internal_error" and "trace-abc-123" in body["detail"]
    assert "secret internals" not in r.text                             # nothing leaks to the user
    assert any("trace-abc-123" in rec.getMessage() for rec in caplog.records)        # ... but it is logged
    odd = client.get("/api/missing", headers={"X-Request-ID": "bad id with spaces!"})
    assert odd.headers["x-request-id"] != "bad id with spaces!" and len(odd.headers["x-request-id"]) == 16


def test_a_retried_write_runs_once(client):
    h = {"Idempotency-Key": "k-1234567890"}
    a = client.post("/api/leave", json={"email": "a@b.co", "days": 2}, headers=h)
    b = client.post("/api/leave", json={"email": "a@b.co", "days": 2}, headers=h)
    assert a.status_code == b.status_code == 200 and a.json() == b.json() == {"id": 1, "days": 2}
    assert b.headers.get("idempotency-replayed") == "true" and client.count["n"] == 1
    other = client.post("/api/leave", json={"email": "a@b.co", "days": 3}, headers=h)
    assert other.status_code == 422 and other.json()["code"] == "idempotency_key_reused"
    assert client.post("/api/leave", json={"email": "a@b.co", "days": 2},
                       headers={"Idempotency-Key": "k-other-0001"}).json()["id"] == 2      # a new key: runs
    no_key = client.post("/api/leave", json={"email": "a@b.co", "days": 2})
    assert no_key.json()["id"] == 3                                     # without the header: as before
    assert client.post("/api/leave", json={"email": "a@b.co", "days": 2},
                       headers={"Idempotency-Key": "short"}).status_code == 400


def test_a_failed_write_is_not_kept_so_a_retry_runs(client):
    h = {"Idempotency-Key": "k-fail-000001"}
    assert client.post("/api/fail", headers=h).status_code == 503
    assert client.post("/api/fail", headers=h).status_code == 503
    assert client.count["n"] == 2


def test_the_same_request_at_the_same_moment(client, monkeypatch):
    """While the first is still running, the second gets 409 instead of running twice."""
    started, release = threading.Event(), threading.Event()
    app, count = make_app()

    @app.post("/api/slow")
    def slow():
        started.set()
        release.wait(5)
        count["n"] += 1
        return {"ok": True}
    c = TestClient(app, raise_server_exceptions=False)
    out = {}
    t = threading.Thread(target=lambda: out.setdefault("first", c.post("/api/slow", headers={"Idempotency-Key": "same-key-01"})))
    t.start()
    started.wait(5)
    second = c.post("/api/slow", headers={"Idempotency-Key": "same-key-01"})
    release.set()
    t.join(5)
    assert second.status_code == 409 and second.json()["code"] == "idempotency_in_progress"
    assert out["first"].status_code == 200 and count["n"] == 1


def test_input_the_database_refuses_is_a_4xx_not_a_500():
    """35 B6 API scan: NUL bytes, unknown ids and duplicates were 500s."""
    from sqlalchemy import Column, ForeignKey, Integer, String, event
    from sqlalchemy.exc import TimeoutError as PoolTimeout
    from sqlalchemy.orm import declarative_base
    Base = declarative_base()

    class Parent(Base):
        __tablename__ = "parent"
        id = Column(Integer, primary_key=True)
        name = Column(String, unique=True)

    class Child(Base):
        __tablename__ = "child"
        id = Column(Integer, primary_key=True)
        parent_id = Column(Integer, ForeignKey("parent.id"), nullable=False)

    eng = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    event.listen(eng, "connect", lambda c, _r: c.execute("PRAGMA foreign_keys=ON"))
    Base.metadata.create_all(eng)
    S = sessionmaker(bind=eng)
    with S() as db:
        db.add(Parent(id=1, name="a"))
        db.commit()
    app = FastAPI()
    errors.install(app)

    def write(obj):
        with S() as db:
            db.add(obj)
            db.commit()

    @app.post("/child")
    def child():
        write(Child(parent_id=999))

    @app.post("/dup")
    def dup():
        write(Parent(name="a"))

    @app.get("/nul")
    def nul():
        raise ValueError("A string literal cannot contain NUL (0x00) characters.")

    @app.get("/pool")
    def pool():
        raise PoolTimeout("QueuePool limit of size 10 overflow 20 reached")

    c = TestClient(app, raise_server_exceptions=False)
    r = c.post("/child")
    assert r.status_code == 422 and r.json()["code"] == "bad_reference"
    r = c.post("/dup")
    assert r.status_code == 409 and r.json()["code"] == "already_exists"
    r = c.get("/nul")
    assert r.status_code == 400 and r.json()["code"] == "bad_characters"
    r = c.get("/pool")
    assert r.status_code == 503 and r.headers["retry-after"] == "5"
    assert "QueuePool" not in r.text


def test_nan_and_infinity_in_json_are_a_422_with_the_field():
    app = FastAPI()
    errors.install(app)
    app.add_middleware(errors.NonFiniteJsonGuard)
    app.add_middleware(errors.RequestIdMiddleware)

    @app.post("/api/pay")
    def pay(body: dict):
        return {"ok": True, "body": body}

    c = TestClient(app, raise_server_exceptions=False)
    hdr = {"Content-Type": "application/json"}
    for raw, field in ((b'{"amount": NaN}', "amount"), (b'{"pay": {"max": -Infinity}}', "max"), (b"[Infinity]", None)):
        r = c.post("/api/pay", content=raw, headers=hdr)
        assert r.status_code == 422, raw
        assert r.json()["errors"][0]["field"] == field
        assert "NaN and Infinity" in r.json()["errors"][0]["message"]
    ok = c.post("/api/pay", content=b'{"note": "NaN is a word here", "n": 1.5}', headers=hdr)
    assert ok.status_code == 200 and ok.json()["body"]["n"] == 1.5
    assert c.post("/api/pay", content=b'{"bad json', headers=hdr).status_code == 422


def test_an_unexpected_error_is_answered_inside_the_app(monkeypatch):
    """It never goes on up to the server, which dropped the connection (other calls through a proxy failed)."""
    from app.services import monitoring
    monkeypatch.setattr(monitoring, "server_error", lambda *a, **k: None)
    app, _ = make_app()
    r = TestClient(app).get("/api/boom")                 # raise_server_exceptions is on: nothing is raised
    assert r.status_code == 500 and r.json()["code"] == "internal_error" and r.headers["x-request-id"]
