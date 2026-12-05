"""The live link to the face model (2026-11-24): a real WebSocket server on 127.0.0.1 plays the model.

The HRMS connects with the API key; the first time it starts from now (nothing old replayed); each new
identification becomes a punch at once, through the camera's entry / exit; after a break it reconnects with
after=<last id> and gets what it missed; other companies' people are skipped; a wrong key is reported.

    pytest tests/test_model_link.py -v
"""
import asyncio
import json
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs, urlparse

import pytest
import websockets
from sqlalchemy.orm import sessionmaker

from app.models.attendance import AttendanceLog
from app.models.device import Camera, UnmatchedFace
from app.models.location import Location
from app.services import model_link
from test_punches import db, make_employee  # noqa: F401

pytestmark = pytest.mark.unit
IST = timezone(timedelta(hours=5, minutes=30))
KEY = "model-key"


class FakeModel:
    """/ws/detections as the model does it: key, hello, what was missed (after=), then new ones as added."""

    def __init__(self, log_id="L1"):
        self.items, self.log_id, self.clients, self.queries, self.waiting = [], log_id, set(), [], None

    def add(self, **fields):
        item = {"type": "detection", "id": len(self.items) + 1, **fields}
        self.items.append(item)
        for ws in list(self.clients):
            asyncio.ensure_future(ws.send(json.dumps(item)))
        return item

    async def handler(self, ws):
        path = ws.request.path
        self.queries.append(parse_qs(urlparse(path).query))
        if ws.request.headers.get("X-API-Key") != KEY:
            await ws.send(json.dumps({"type": "error", "error": "Missing or wrong X-API-Key"}))
            await ws.close(4401)
            return
        q = self.queries[-1]
        after = int(q["after"][0]) if "after" in q else None
        if q.get("log_id", [self.log_id])[0] != self.log_id:
            after = 0
        await ws.send(json.dumps({"type": "hello", "log_id": self.log_id, "last_id": len(self.items)}))
        for item in self.items:
            if after is not None and item["id"] > after:
                await ws.send(json.dumps(item))
        self.clients.add(ws)
        try:
            await ws.wait_closed()
        finally:
            self.clients.discard(ws)


def now_ist(minutes_ago=0):
    return (datetime.now(IST) - timedelta(minutes=minutes_ago)).isoformat(timespec="seconds")


async def until(check, seconds=5.0):
    end = asyncio.get_running_loop().time() + seconds
    while asyncio.get_running_loop().time() < end:
        if check():
            return True
        await asyncio.sleep(0.05)
    return False


@pytest.fixture
def setup(db, monkeypatch):  # noqa: F811
    monkeypatch.setattr(model_link, "BACKOFF", (0.1,))
    factory = sessionmaker(bind=db.get_bind())
    site = db.query(Location).first()
    gate_in = Camera(name="Check In", location_id=site.id, direction="entry", model_camera_id="m18", is_active=True)
    gate_out = Camera(name="Check Out", location_id=site.id, direction="exit", model_camera_id="m12", is_active=True)
    db.add_all([gate_in, gate_out])
    db.commit()
    sahil = make_employee(db, "Sahil")
    return {"factory": factory, "sahil": sahil}


def run(coro):
    return asyncio.run(asyncio.wait_for(coro, timeout=30))


def day_of(db, who):  # noqa: F811
    db.expire_all()
    return db.query(AttendanceLog).filter_by(employee_id=who.id).one_or_none()


def test_live_link_end_to_end(db, setup):  # noqa: F811
    factory, sahil = setup["factory"], setup["sahil"]
    model = FakeModel()
    model.items.append({"type": "detection", "id": 1, "email": sahil.email, "name": "Sahil",
                        "seen_at": now_ist(120), "camera_id": "m18"})          # before the HRMS ever connected

    async def scenario():
        async with websockets.serve(model.handler, "127.0.0.1", 0) as server:
            port = server.sockets[0].getsockname()[1]
            target = {"key": "default", "name": "Face model", "url": f"http://127.0.0.1:{port}", "api_key": KEY,
                      "server_id": None}
            stop = asyncio.Event()
            task = asyncio.create_task(model_link.run_link(target, stop, session_factory=factory))
            assert await until(lambda: model.clients)
            assert "after" not in model.queries[0]                     # first time: only new ones
            assert await until(lambda: model_link.load_cursor(factory(), "default") == {"log_id": "L1", "last_id": 1})
            assert day_of(db, sahil) is None                           # the old one was not replayed

            model.add(email=sahil.email, name="Sahil", seen_at=now_ist(), camera_id="m12", camera_name="Platform 1")
            assert await until(lambda: (day_of(db, sahil) or AttendanceLog()).login_time is not None)
            assert await until(lambda: model_link.load_cursor(factory(), "default")["last_id"] == 2)
            assert await until(lambda: (model_link.status(factory())["default"].get("last_detection") or {}).get("punch") == "check_in")
            assert model_link.status(factory())["default"]["state"] == "connected"

            for ws in list(model.clients):                             # the connection breaks ...
                await ws.close()
            model.add(email=sahil.email, name="Sahil", seen_at=now_ist(), camera_id="m12")   # ... meanwhile
            assert await until(lambda: len(model.queries) >= 2 and model.clients)
            assert model.queries[1]["after"] == ["2"] and model.queries[1]["log_id"] == ["L1"]
            assert await until(lambda: model_link.load_cursor(factory(), "default")["last_id"] == 3)

            model.add(email="nathan@other-company.com", name="Nathan", seen_at=now_ist(), camera_id="m18")
            model.add(email="newperson@example.test", name="New", seen_at=now_ist(), camera_id="m18")
            assert await until(lambda: model_link.load_cursor(factory(), "default")["last_id"] == 5)
            db.expire_all()
            assert [u.email for u in db.query(UnmatchedFace)] == ["newperson@example.test"]   # our domain only
            stop.set()
            await task
        assert model_link.status(factory())["default"]["state"] == "stopped"

    run(scenario())


def test_a_wrong_key_is_reported(db, setup):  # noqa: F811
    factory = setup["factory"]
    model = FakeModel()

    async def scenario():
        async with websockets.serve(model.handler, "127.0.0.1", 0) as server:
            port = server.sockets[0].getsockname()[1]
            target = {"key": "server:7", "name": "Plant 2", "url": f"http://127.0.0.1:{port}", "api_key": "wrong",
                      "server_id": None}
            stop = asyncio.Event()
            task = asyncio.create_task(model_link.run_link(target, stop, session_factory=factory))
            assert await until(lambda: (model_link.status(factory()).get("server:7") or {}).get("state") == "reconnecting")
            st = model_link.status(factory())["server:7"]
            assert "X-API-Key" in st["error"] and st["next_try_at"]
            stop.set()
            await task

    run(scenario())


def test_cannot_reach_the_model(db, setup):  # noqa: F811
    factory = setup["factory"]

    async def scenario():
        target = {"key": "default", "name": "Face model", "url": "http://127.0.0.1:9", "api_key": KEY, "server_id": None}
        stop = asyncio.Event()
        task = asyncio.create_task(model_link.run_link(target, stop, session_factory=factory))
        assert await until(lambda: (model_link.status(factory()).get("default") or {}).get("state") == "reconnecting")
        assert "Can't reach the model" in model_link.status(factory())["default"]["error"]
        stop.set()
        await task

    run(scenario())


def test_targets_and_the_url(db, monkeypatch):  # noqa: F811
    from app.services import face_model
    monkeypatch.setattr(face_model, "get_config", lambda db: {"url": "https://project-322.example.in", "api_key": "k"})
    got = model_link.targets(db)
    assert [(t["key"], t["url"]) for t in got] == [("default", "https://project-322.example.in")]
    assert model_link.ws_url(got[0], None) == "wss://project-322.example.in/ws/detections"
    assert model_link.ws_url(got[0], {"log_id": "L1", "last_id": 42}) == \
        "wss://project-322.example.in/ws/detections?after=42&log_id=L1"


def test_why_the_link_is_down_in_words():
    class Refused(Exception):
        def __init__(self, status):
            self.response = type("R", (), {"status_code": status})()
    url = "https://project-322.example.in"
    assert "no live link" in model_link._explain(Refused(403), url) and "2026-11-24" in model_link._explain(Refused(403), url)
    assert "no live link" in model_link._explain(Refused(404), url)
    assert "check its API key" in model_link._explain(Refused(401), url)
    assert "Can't reach the model" in model_link._explain(ConnectionRefusedError(), url)


def test_unmatched_off_skips_even_our_domain(db, setup, monkeypatch):  # noqa: F811
    from app.core.config import settings
    from app.services import face_events
    monkeypatch.setattr(settings, "MODEL_LINK_UNMATCHED", "off")
    r = face_events.process(db, None, {"email": "newperson@example.test", "name": "New", "camera_id": "m18"}, via="link")
    assert r["skipped"] is True and db.query(UnmatchedFace).count() == 0
    monkeypatch.setattr(settings, "MODEL_LINK_UNMATCHED", "domain")
    r = face_events.process(db, None, {"email": "newperson@example.test", "name": "New", "camera_id": "m18"}, via="link")
    assert r["recorded"] is False and not r.get("skipped") and db.query(UnmatchedFace).count() == 1


def test_one_link_per_model_address(db, monkeypatch):  # noqa: F811
    from app.models.device import FaceServer
    from app.services import device_service, face_model
    a = FaceServer(name="Plant AI", url="http://face:9000", secret_enc="x", location_ids=[])
    b = FaceServer(name="Plant AI copy", url="http://face:9000/", secret_enc="x", location_ids=[])
    db.add_all([a, b]); db.flush()
    monkeypatch.setattr(face_model, "get_config", lambda db: {"url": "http://FACE:9000/", "api_key": ""})
    monkeypatch.setattr(face_model, "server_config", lambda s: {"url": s.url, "api_key": ""})
    got = model_link.targets(db)
    assert [t["key"] for t in got] == [f"server:{a.id}"] and got[0]["covers_default"]
    # a camera added under the default model still counts on the one link left
    cam = Camera(name="Gate", model_camera_id="c1", server_id=None)
    db.add(cam); db.flush()
    assert device_service.camera_for(db, a, "c1") is None
    assert device_service.camera_for(db, a, "c1", also_default=True).id == cam.id
    monkeypatch.setattr(face_model, "get_config", lambda db: {"url": "http://other:9000", "api_key": ""})
    assert [t["key"] for t in model_link.targets(db)] == ["default", f"server:{a.id}"]
