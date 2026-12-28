"""§78 L (ADR 0020), criteria 40-43: live video from a site gateway, or none.

The mode (relay / gateway / off) is Group HR's, audited; the gateway's sign-in is sealed and never sent back; the
browser's WebRTC offer goes through the HRMS to the gateway (rights, audit once per viewer, camera and 10 minutes,
the hang-up); with the gateway or none the relayed live view refuses and one camera picture still works.
The gateway is a mock transport: nothing real is called.

    pytest tests/test_p12_live_video.py -v
"""
import base64
import json
import sys
from datetime import datetime
from pathlib import Path

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.core import access_areas as aa
from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.core.security import create_access_token, hash_password
from app.models.audit_log import AuditLog
from app.models.device import Camera, FaceServer
from app.models.location import Location
from app.models.org import HRScope, LegalEntity
from app.models.system_user import SystemUser
from app.routers import devices as devices_router
from app.routers import face as face_router
from app.routers import face_live as live_router
from app.services import audit_service, face_live, face_model, org_scope, secretbox
from app.services.central_settings import Actor
from test_hr_access_roles import _person, _role
from test_punches import db, make_employee  # noqa: F401

pytestmark = pytest.mark.unit

OFFER = "v=0\r\no=- 46117 2 IN IP4 127.0.0.1\r\ns=-\r\nt=0 0\r\nm=video 9 UDP/TLS/RTP/SAVPF 96\r\na=recvonly\r\n"
ANSWER = "v=0\r\no=- 1 1 IN IP4 10.0.0.5\r\ns=-\r\nt=0 0\r\nm=video 8189 UDP/TLS/RTP/SAVPF 96\r\na=sendonly\r\n"
SECRET = "hrms:gw-pass-0001"
SDP = {"Content-Type": "application/sdp"}


class FakeGateway:
    """A WHEP server: records each request; `reply` answers it (or raises)."""

    def __init__(self):
        self.calls: list[httpx.Request] = []
        self.reply = lambda req: httpx.Response(201, text=ANSWER, headers={"Location": "/gate-1/whep/abc-123",
                                                                           "Content-Type": "application/sdp"})

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.calls.append(request)
        return self.reply(request)


@pytest.fixture(autouse=True)
def _fresh_views():
    audit_service._seen.clear()
    yield
    audit_service._seen.clear()


@pytest.fixture
def gw(monkeypatch):
    fake = FakeGateway()
    monkeypatch.setattr(face_live, "_client", lambda: httpx.Client(transport=httpx.MockTransport(fake.handle)))
    return fake


@pytest.fixture
def env(db):  # noqa: F811
    hr = make_employee(db, "Hira", role="admin")
    site = db.query(Location).first()
    s = FaceServer(name="Plant Model", url="http://model.site:8000", location_ids=[], secret_enc=secretbox.seal("w" * 32),
                   is_default=True, is_active=True)
    db.add(s)
    db.flush()
    cam = Camera(name="Gate 1", server_id=s.id, location_id=site.id, direction="entry", model_camera_id="m1",
                 is_active=True, url_enc=secretbox.seal("rtsp://admin:cam-pass@192.168.1.20:554/ch1"))
    db.add(cam)
    db.commit()
    who = {"user": hr}

    def signed_in():
        org_scope.apply(db, who["user"])                    # as get_current_user does
        return who["user"]

    api = FastAPI()
    for r in (live_router.router, devices_router.router, face_router.router):
        api.include_router(r, prefix="/api")
    api.dependency_overrides[get_db] = lambda: db
    api.dependency_overrides[get_current_user] = signed_in
    return {"c": TestClient(api), "hr": hr, "server": s, "cam": cam, "site": site, "who": who}


def gateway_ready(db, env, secret=SECRET, path="gate-1"):  # noqa: F811
    env["server"].gateway_url = "http://gw.site:8889"
    env["server"].gateway_secret_enc = secretbox.seal(secret) if secret else None
    env["cam"].live_path = path
    face_live.save_mode(db, "gateway")
    db.commit()


def views(db):  # noqa: F811
    return db.query(AuditLog).filter(AuditLog.action == "camera_live_viewed").count()


def entity(db, name):  # noqa: F811
    e = LegalEntity(name=name, country="IN", currency="INR", timezone="Asia/Kolkata", weekend_days=[6],
                    payroll_pack="india", registration={}, rules={})
    db.add(e)
    db.commit()
    return e


def person(db, name, role="employee"):  # noqa: F811
    db.info.pop(org_scope.SCOPE_KEY, None)                  # the last request's scope
    return make_employee(db, name, role=role)


def scoped_hr(db, name, ent):  # noqa: F811
    hr = person(db, name, role="admin")
    db.add(HRScope(employee_id=hr.id, entity_id=ent.id))
    db.commit()
    return hr


# ── 40: Group HR picks the mode, audited ────────────────────────────────────

def test_the_mode_is_relay_until_group_hr_changes_it_audited(env, db):  # noqa: F811
    c = env["c"]
    r = c.get("/api/face/live")
    assert r.status_code == 200 and r.json()["mode"] == "relay" and r.json()["modes"] == ["relay", "gateway", "off"]
    assert face_live.stream_refusal(db) is None

    env["who"]["user"] = scoped_hr(db, "Sana", entity(db, "Gulf Branch"))
    r = c.put("/api/face/live", json={"mode": "gateway"})
    assert r.status_code == 403 and face_live.mode(db) == "relay"          # an HR Head with entity limits

    env["who"]["user"] = person(db, "Esha")
    assert c.put("/api/face/live", json={"mode": "off"}).status_code == 403
    assert c.get("/api/face/live").status_code == 403

    env["who"]["user"] = env["hr"]
    assert c.put("/api/face/live", json={"mode": "cloud"}).status_code == 422
    r = c.put("/api/face/live", json={"mode": "gateway"})
    assert r.status_code == 200 and r.json()["mode"] == "gateway" and face_live.mode(db) == "gateway"
    row = db.query(AuditLog).filter(AuditLog.action == "face_live_mode_changed").one()
    assert row.details == {"from": "relay", "to": "gateway"} and row.performed_by == env["hr"].id
    assert "site's video gateway" in face_live.stream_refusal(db)
    assert c.put("/api/face/live", json={"mode": "off"}).json()["mode"] == "off"
    assert "turned off" in face_live.stream_refusal(db)
    assert c.put("/api/face/live", json={"mode": "relay"}).json()["mode"] == "relay"
    assert face_live.stream_refusal(db) is None
    assert db.query(AuditLog).filter(AuditLog.action == "face_live_mode_changed").count() == 3


def test_a_custom_role_may_watch_with_view_but_not_change_the_mode(env, db, gw):  # noqa: F811
    assert aa.need("POST", "/api/face/live/7/whep") == ("attendance", "view", None)
    assert aa.need("DELETE", "/api/face/live/session") == ("attendance", "view", None)
    assert aa.need("PUT", "/api/face/live") == ("attendance", "change", None)
    gateway_ready(db, env)
    watcher = _person(db, "Vikram", _role(db, "Watcher", areas={"attendance": "view"}))
    env["who"]["user"] = watcher
    assert env["c"].post(f"/api/face/live/{env['cam'].id}/whep", content=OFFER, headers=SDP).status_code == 201
    r = env["c"].put("/api/face/live", json={"mode": "relay"})
    assert r.status_code == 403 and "Watcher" in r.json()["detail"] and face_live.mode(db) == "gateway"
    env["who"]["user"] = _person(db, "Nobody", _role(db, "Payroll Only", areas={"payroll": "change"}))
    assert env["c"].post(f"/api/face/live/{env['cam'].id}/whep", content=OFFER, headers=SDP).status_code == 403


# ── 43: the gateway's sign-in is sealed and never sent back ─────────────────

def test_gateway_fields_are_sealed_and_never_returned(env, db):  # noqa: F811
    c, s = env["c"], env["server"]
    r = c.put(f"/api/devices/servers/{s.id}", json={"gateway_url": "http://10.0.0.5:8889/", "gateway_secret": SECRET})
    assert r.status_code == 200, r.text
    assert r.json()["gateway_url"] == "http://10.0.0.5:8889" and r.json()["gateway_secret_set"] is True
    db.refresh(s)
    assert s.gateway_secret_enc and SECRET not in s.gateway_secret_enc and secretbox.open_(s.gateway_secret_enc) == SECRET
    seen = [r.text, c.get("/api/devices/servers").text, json.dumps(devices_router.server_list(db, root=True))]
    seen.append(json.dumps([a.details for a in db.query(AuditLog).all()], default=str))
    assert all(SECRET not in t and "gw-pass-0001" not in t for t in seen)
    row = db.query(AuditLog).filter(AuditLog.action == "face_server_updated").one()
    assert row.details["gateway_secret_changed"] is True and row.details["gateway_url"] == "http://10.0.0.5:8889/"

    # a blank save keeps it; an explicit clear removes it
    assert c.put(f"/api/devices/servers/{s.id}", json={"gateway_secret": ""}).json()["gateway_secret_set"] is True
    assert c.put(f"/api/devices/servers/{s.id}", json={"gateway_url": "http://10.0.0.5:8889"}).json()["gateway_secret_set"]
    assert c.put(f"/api/devices/servers/{s.id}", json={"gateway_secret_clear": True}).json()["gateway_secret_set"] is False
    # a new address never gets the old sign-in
    c.put(f"/api/devices/servers/{s.id}", json={"gateway_secret": "tok-0002"})
    r = c.put(f"/api/devices/servers/{s.id}", json={"gateway_url": "http://10.0.0.6:8889"})
    assert r.json()["gateway_url"] == "http://10.0.0.6:8889" and r.json()["gateway_secret_set"] is False
    r = c.put(f"/api/devices/servers/{s.id}", json={"gateway_url": ""})
    assert r.json()["gateway_url"] == "" and r.json()["gateway_secret_set"] is False


@pytest.mark.parametrize("body,field", [
    ({"gateway_url": "ftp://10.0.0.5"}, "gateway_url"),
    ({"gateway_url": "http://169.254.169.254"}, "gateway_url"),
    ({"gateway_url": "http://user:pw@10.0.0.5:8889"}, "gateway_url"),
    ({"gateway_url": "http://10.0.0.5:8889/gate-1/whep"}, "gateway_url"),
    ({"gateway_secret": "hrms:pa\nss"}, "gateway_secret"),
])
def test_a_wrong_gateway_is_refused_on_its_field(env, db, body, field):  # noqa: F811
    r = env["c"].put(f"/api/devices/servers/{env['server'].id}", json=body)
    assert r.status_code == 422 and r.json()["detail"][0]["loc"] == ["body", field], r.text
    db.refresh(env["server"])
    assert env["server"].gateway_url is None and env["server"].gateway_secret_enc is None


def test_the_own_password_is_not_taken_as_the_gateway_sign_in(env, db):  # noqa: F811
    env["hr"].hashed_password = hash_password("Own-Sign-In-77")
    db.commit()
    for typed in ("hrms:Own-Sign-In-77", "Own-Sign-In-77"):
        r = env["c"].put(f"/api/devices/servers/{env['server'].id}", json={"gateway_secret": typed})
        assert r.status_code == 422 and "your own sign-in password" in r.json()["detail"]
    db.refresh(env["server"])
    assert env["server"].gateway_secret_enc is None


def test_the_root_and_group_hr_share_the_gateway_fields_not_the_model_address(env, db):  # noqa: F811
    r = env["c"].put(f"/api/devices/servers/{env['server'].id}", json={"url": "http://other:8000",
                                                                        "gateway_url": "http://10.0.0.5:8889"})
    assert r.status_code == 403                                     # roadmap 57: the model's address is the root's
    db.refresh(env["server"])
    assert env["server"].gateway_url is None
    root = SystemUser(name="Root", email="root@example.test", hashed_password="x", is_active=True,
                      created_at=datetime.utcnow())
    db.add(root)
    db.commit()
    out = devices_router.update(db, env["server"].id, devices_router.ServerUpdate(
        gateway_url="http://10.0.0.7:8889", gateway_secret="tok-root-0003"), Actor(root, root=True))
    assert out["gateway_url"] == "http://10.0.0.7:8889" and out["gateway_secret_set"] is True
    assert "tok-root-0003" not in json.dumps(out)
    row = db.query(AuditLog).filter(AuditLog.action == "face_server_updated").one()
    assert row.system_user_id == root.id and "tok-root-0003" not in json.dumps(row.details)


def test_a_camera_keeps_its_stream_name(env, db):  # noqa: F811
    c, cam = env["c"], env["cam"]
    r = c.put(f"/api/devices/cameras/{cam.id}", json={"live_path": " /site-1/gate_1.main/ "})
    assert r.status_code == 200 and r.json()["live_path"] == "site-1/gate_1.main"
    for bad in ("../admin", "gate 1", "a/../b", "gate?x=1", "x" * 121):
        r = c.put(f"/api/devices/cameras/{cam.id}", json={"live_path": bad})
        assert r.status_code == 422 and r.json()["detail"][0]["loc"] == ["body", "live_path"], bad
    assert c.put(f"/api/devices/cameras/{cam.id}", json={"live_path": ""}).json()["live_path"] == ""
    db.refresh(cam)
    assert cam.live_path is None
    assert face_live.clean_path("cam~2") == "cam~2" and face_live.clean_path(None) is None


def test_a_new_camera_with_a_stream_name(env, db, monkeypatch):  # noqa: F811
    added = []
    monkeypatch.setattr(face_model, "add_camera", lambda db, name, url, server=None: added.append(name) or
                        {"id": "m9", "state": "connecting"})
    body = {"name": "Dock", "location_id": env["site"].id, "url": "rtsp://10.0.0.9/ch1", "live_path": "../dock"}
    r = env["c"].post("/api/devices/cameras", json=body)
    assert r.status_code == 422 and added == []                    # refused before the model is asked
    r = env["c"].post("/api/devices/cameras", json={**body, "live_path": "dock"})
    assert r.status_code == 201 and r.json()["live_path"] == "dock" and added == ["Dock"]


# ── 41: the offer through the HRMS, the video around it ─────────────────────

def test_the_offer_goes_to_the_gateway_with_its_sign_in_and_is_audited_once(env, db, gw):  # noqa: F811
    gateway_ready(db, env)
    c, cam = env["c"], env["cam"]
    r = c.post(f"/api/face/live/{cam.id}/whep", content=OFFER, headers=SDP)
    assert r.status_code == 201, r.text
    assert r.text == ANSWER and r.headers["content-type"].startswith("application/sdp")
    assert r.headers["cache-control"] == "no-store"
    handle = r.headers["x-live-session"]
    sent = gw.calls[0]
    assert (sent.method, str(sent.url)) == ("POST", "http://gw.site:8889/gate-1/whep")
    assert sent.headers["authorization"] == "Basic " + base64.b64encode(SECRET.encode()).decode()
    assert sent.headers["content-type"] == "application/sdp" and sent.content.decode() == OFFER
    data = face_live.unsign(handle)
    assert data["url"] == "http://gw.site:8889/gate-1/whep/abc-123" and data["v"] == env["hr"].id
    assert SECRET not in r.text and "gw-pass" not in handle

    # once per viewer, camera and 10 minutes
    assert c.post(f"/api/face/live/{cam.id}/whep", content=OFFER, headers=SDP).status_code == 201
    assert views(db) == 1
    row = db.query(AuditLog).filter(AuditLog.action == "camera_live_viewed").one()
    assert (row.resource_type, row.resource_id, row.details) == ("camera", str(cam.id), {"camera": "Gate 1"})
    for k in list(audit_service._seen):
        audit_service._seen[k] -= 601
    assert c.post(f"/api/face/live/{cam.id}/whep", content=OFFER, headers=SDP).status_code == 201
    assert views(db) == 2
    other = person(db, "Omar", role="admin")
    env["who"]["user"] = other
    assert c.post(f"/api/face/live/{cam.id}/whep", content=OFFER, headers=SDP).status_code == 201
    assert views(db) == 3                                           # another viewer: their own row

    # the hang-up: only the viewer's own handle, sent to the gateway's session
    assert c.request("DELETE", "/api/face/live/session", headers={"X-Live-Session": handle}).status_code == 400
    env["who"]["user"] = env["hr"]
    gw.calls.clear()
    r = c.request("DELETE", "/api/face/live/session", headers={"X-Live-Session": handle})
    assert r.status_code == 204
    assert [(x.method, str(x.url)) for x in gw.calls] == [("DELETE", "http://gw.site:8889/gate-1/whep/abc-123")]
    assert gw.calls[0].headers["authorization"].startswith("Basic ")
    body, sig = handle.split(".")
    for bad in (f"{body}.{'0' * 64}", f"{body}x.{sig}", "", "nonsense"):
        assert c.request("DELETE", "/api/face/live/session", headers={"X-Live-Session": bad}).status_code == 400


def test_a_token_goes_as_bearer_and_no_sign_in_as_none(env, db, gw):  # noqa: F811
    gateway_ready(db, env, secret="eyJhbGciOiJIUzI1NiJ9.tok.sig")
    assert env["c"].post(f"/api/face/live/{env['cam'].id}/whep", content=OFFER, headers=SDP).status_code == 201
    assert gw.calls[-1].headers["authorization"] == "Bearer eyJhbGciOiJIUzI1NiJ9.tok.sig"
    gateway_ready(db, env, secret=None)
    assert env["c"].post(f"/api/face/live/{env['cam'].id}/whep", content=OFFER, headers=SDP).status_code == 201
    assert "authorization" not in gw.calls[-1].headers


def test_a_hang_up_that_fails_at_the_gateway_is_ignored(env, db, gw):  # noqa: F811
    gateway_ready(db, env)
    handle = env["c"].post(f"/api/face/live/{env['cam'].id}/whep", content=OFFER, headers=SDP).headers["x-live-session"]

    def down(req):
        raise httpx.ConnectError("gone", request=req)
    gw.reply = down
    assert env["c"].request("DELETE", "/api/face/live/session", headers={"X-Live-Session": handle}).status_code == 204


def test_a_session_on_another_address_is_never_called(env, db, gw):  # noqa: F811
    gateway_ready(db, env)
    gw.reply = lambda req: httpx.Response(201, text=ANSWER, headers={"Location": "http://evil.example/steal"})
    r = env["c"].post(f"/api/face/live/{env['cam'].id}/whep", content=OFFER, headers=SDP)
    assert r.status_code == 201 and face_live.unsign(r.headers["x-live-session"])["url"] is None
    gw.calls.clear()
    assert env["c"].request("DELETE", "/api/face/live/session",
                            headers={"X-Live-Session": r.headers["x-live-session"]}).status_code == 204
    assert gw.calls == []
    # the address changed after the view began: the old session's sign-in is not sent there
    handle = face_live.sign(env["server"].id, env["cam"].id, env["hr"].id, "http://gw.site:8889/gate-1/whep/abc")
    env["server"].gateway_url = "http://gw2.site:8889"
    db.commit()
    assert env["c"].request("DELETE", "/api/face/live/session", headers={"X-Live-Session": handle}).status_code == 204
    assert gw.calls == []


def test_the_e2e_face_stub_answers_like_a_whep_gateway(env, db, monkeypatch):  # noqa: F811
    sys.path.insert(0, str(Path(__file__).parent / "face_stub"))
    import face_stub
    face_stub._whep.clear()
    monkeypatch.setattr(face_live, "_client", lambda: TestClient(face_stub.app))
    gateway_ready(db, env)
    r = env["c"].post(f"/api/face/live/{env['cam'].id}/whep", content=OFFER, headers=SDP)
    assert r.status_code == 201 and r.text.startswith("v=0") and "stub-gateway" in r.text
    handle = r.headers["x-live-session"]
    assert face_live.unsign(handle)["url"].startswith("http://gw.site:8889/gate-1/whep/")
    assert env["c"].request("DELETE", "/api/face/live/session", headers={"X-Live-Session": handle}).status_code == 204
    assert [(x["method"], x["stream"], x["auth"], x.get("user")) for x in face_stub._whep] == [
        ("POST", "gate-1", "Basic", "hrms"), ("DELETE", "gate-1", "Basic", "hrms")]
    assert TestClient(face_stub.app).post("/gate-1/whep", content="hello", headers=SDP).status_code == 400


def test_the_handle_is_signed_and_expires(monkeypatch):
    h = face_live.sign(1, 2, 3, "http://gw:8889/a/whep/x", now=1_000_000)
    assert face_live.unsign(h, now=1_000_000 + 60)["c"] == 2
    assert face_live.unsign(h, now=1_000_000 + face_live.HANDLE_SECONDS + 1) is None
    monkeypatch.setattr(face_live.settings, "SECRET_KEY", "another-secret-key-for-this-test-only")
    assert face_live.unsign(h, now=1_000_000 + 60) is None


@pytest.mark.parametrize("reply,status,words", [
    (lambda req: httpx.Response(401, json={"status": "error", "error": "authentication failed"}), 502,
     "refused the HRMS's sign-in (HTTP 401)"),
    (lambda req: httpx.Response(404, json={"status": "error", "error": "no one is publishing to path 'gate-1'"}), 502,
     "no stream called \u201cgate-1\u201d (HTTP 404: no one is publishing to path 'gate-1')"),
    (lambda req: httpx.Response(400, text="codecs not supported"), 502, "answered HTTP 400: codecs not supported"),
    (lambda req: httpx.Response(500), 502, "answered HTTP 500."),
    (lambda req: httpx.Response(201, text="<html>proxy login</html>"), 502, "did not answer with a video connection"),
])
def test_gateway_errors_are_said_plainly(env, db, gw, reply, status, words):  # noqa: F811
    gateway_ready(db, env)
    gw.reply = reply
    r = env["c"].post(f"/api/face/live/{env['cam'].id}/whep", content=OFFER, headers=SDP)
    assert r.status_code == status and words in r.json()["detail"], r.text
    assert "gw.site" not in r.json()["detail"] and views(db) == 0          # no view without video


@pytest.mark.parametrize("exc,status,words", [
    (httpx.ConnectError, 502, "Can't reach the site's video gateway (ConnectError)"),
    (httpx.ReadTimeout, 504, "didn't answer in time"),
])
def test_a_gateway_that_does_not_answer(env, db, gw, exc, status, words):  # noqa: F811
    gateway_ready(db, env)

    def fail(req):
        raise exc("no", request=req)
    gw.reply = fail
    r = env["c"].post(f"/api/face/live/{env['cam'].id}/whep", content=OFFER, headers=SDP)
    assert r.status_code == status and words in r.json()["detail"]


def test_the_offer_is_refused_before_the_gateway_is_asked(env, db, gw):  # noqa: F811
    c, cam = env["c"], env["cam"]
    url = f"/api/face/live/{cam.id}/whep"
    assert c.post(url, content=OFFER, headers=SDP).status_code == 409             # mode: relay
    gateway_ready(db, env, path=None)
    r = c.post(url, content=OFFER, headers=SDP)
    assert r.status_code == 409 and "no stream name" in r.json()["detail"]
    gateway_ready(db, env)
    env["server"].gateway_url = None
    db.commit()
    r = c.post(url, content=OFFER, headers=SDP)
    assert r.status_code == 409 and "no video gateway address" in r.json()["detail"]
    gateway_ready(db, env)
    assert c.post(url, content=OFFER, headers={"Content-Type": "application/json"}).status_code == 415
    assert c.post(url, content="hello", headers=SDP).status_code == 422
    assert c.post(url, content="v=0\r\n" + "a" * face_live.MAX_SDP, headers=SDP).status_code == 413
    assert c.post("/api/face/live/9999/whep", content=OFFER, headers=SDP).status_code == 404
    env["cam"].is_active = False
    db.commit()
    assert c.post(url, content=OFFER, headers=SDP).status_code == 404
    env["cam"].is_active = True
    db.commit()
    env["who"]["user"] = person(db, "Asha")
    assert c.post(url, content=OFFER, headers=SDP).status_code == 403
    assert gw.calls == []


def test_a_scoped_hr_head_watches_only_their_sites(env, db, gw):  # noqa: F811
    gateway_ready(db, env)
    mine, theirs = entity(db, "India Co"), entity(db, "Other Co")
    env["site"].entity_id = theirs.id
    db.commit()
    env["who"]["user"] = scoped_hr(db, "Ravi", mine)
    assert env["c"].post(f"/api/face/live/{env['cam'].id}/whep", content=OFFER, headers=SDP).status_code == 404
    assert gw.calls == []
    env["who"]["user"] = scoped_hr(db, "Rani", theirs)
    assert env["c"].post(f"/api/face/live/{env['cam'].id}/whep", content=OFFER, headers=SDP).status_code == 201


def test_face_attendance_learns_the_default_models_live_camera(env, db):  # noqa: F811
    assert env["c"].get("/api/face/live").json()["live_camera"] is None
    env["server"].live_camera_id = env["cam"].id
    env["cam"].live_path = "gate-1"
    db.commit()
    assert env["c"].get("/api/face/live").json()["live_camera"] == {"id": env["cam"].id, "name": "Gate 1",
                                                                     "live_path": "gate-1"}


# ── 42: the relay refuses; one picture still works ──────────────────────────

def _stream(env, db, monkeypatch):  # noqa: F811
    monkeypatch.setattr(face_router, "SessionLocal", lambda: db)
    monkeypatch.setattr(db, "close", lambda: None)
    token = create_access_token({"sub": str(env["hr"].id)})
    with env["c"].websocket_connect("/api/face/stream") as ws:
        ws.send_json({"token": token})
        first = ws.receive_json()
        with pytest.raises(WebSocketDisconnect) as closed:
            ws.receive_json()
    return first, closed.value.code


@pytest.mark.parametrize("mode,words", [("gateway", "site's video gateway"), ("off", "turned off")])
def test_the_relayed_live_view_refuses_with_the_gateway_or_none(env, db, monkeypatch, mode, words):  # noqa: F811
    asked = []
    monkeypatch.setattr(face_model, "stream_url", lambda db, camera_url=None: asked.append(1) or "ws://model/x")
    face_live.save_mode(db, mode)
    db.commit()
    first, code = _stream(env, db, monkeypatch)
    assert words in first["error"] and first["error_kind"] == "mode" and code == 4409
    assert asked == []                                              # the model is never asked


def test_the_relay_still_opens_in_relay_mode(env, db, monkeypatch):  # noqa: F811
    def no_model(db, camera_url=None):
        raise face_model.FaceModelError(400, "no model here")
    monkeypatch.setattr(face_model, "stream_url", no_model)
    first, code = _stream(env, db, monkeypatch)
    assert first == {"error": "no model here"}                      # past the mode check, to the model


@pytest.mark.parametrize("mode", ["gateway", "off"])
def test_one_camera_picture_still_works(env, db, monkeypatch, mode):  # noqa: F811
    monkeypatch.setattr(face_model, "camera_snapshot", lambda db, cid, server=None: b"\xff\xd8jpeg")
    face_live.save_mode(db, mode)
    db.commit()
    r = env["c"].get(f"/api/devices/cameras/{env['cam'].id}/snapshot")
    assert r.status_code == 200 and r.content[:2] == b"\xff\xd8" and r.headers["content-type"] == "image/jpeg"
