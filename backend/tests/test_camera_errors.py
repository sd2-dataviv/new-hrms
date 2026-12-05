"""Roadmap 25: clear camera errors (off, network, password, path).

The face model's reason codes in words with what to do, an older model's text, the same camera added
twice, "Retry now" (and an older model without it), the device health keeping the reason, and the live
view telling "the face model server" apart from the camera. Nothing real is called.

    pytest tests/test_camera_errors.py -v
"""
import asyncio
from datetime import datetime, timedelta
from types import SimpleNamespace

import httpx
import pytest
import websockets.exceptions
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core.database import get_db
from app.core.dependencies import get_current_user, require_admin
from app.models.device import Camera, DeviceOutage
from app.models.location import Location
from app.models.notification import Notification
from app.routers import devices as devices_router
from app.routers import face as face_router
from app.services import camera_status, device_service, face_model, secretbox
from test_punches import db, make_employee  # noqa: F401

pytestmark = pytest.mark.unit

OLD_TEXT = ("Can't open the camera. Check its address, user name / password and network. "
            "Trying again in 900s.")


# ── words for each state ────────────────────────────────────────────────────

@pytest.mark.parametrize("code,label,tone,todo", [
    ("unreachable", "Offline", "bad", "power"),
    ("port_closed", "Port closed", "bad", "turn RTSP on"),
    ("auth_failed", "Wrong password", "bad", "Retry now"),
    ("path_not_found", "Wrong path", "bad", "/Streaming/Channels/101"),
    ("bad_address", "Wrong address", "bad", "rtsp://"),
    ("stream_failed", "No video", "bad", "H.264"),
    ("video_lost", "Video lost", "warn", "reconnects by itself"),
])
def test_each_reason_has_a_label_and_what_to_do(code, label, tone, todo):
    s = camera_status.describe("error", code, f"Some reason. Trying again in 30s.", "Some reason.")
    assert (s["code"], s["label"], s["tone"], s["text"]) == (code, label, tone, "Some reason.")
    assert todo in s["todo"]


def test_the_retry_note_is_left_out_of_the_text():
    s = camera_status.describe("error", "unreachable", "The camera isn't answering. Trying again in 2 min.")
    assert s["text"] == "The camera isn't answering."


def test_an_older_model_text_is_still_explained():
    s = camera_status.describe("error", None, OLD_TEXT)
    assert s["code"] == "cant_open" and s["label"] == "Can't connect"
    assert s["text"].startswith("Can't open the camera") and "Trying again" not in s["text"]
    assert "192.168.x" in s["todo"] and "updated face model" in s["todo"]
    lost = camera_status.describe("reconnecting", None, "No video from the camera for 15s.")
    assert lost["code"] == "video_lost"


def test_running_connecting_and_the_hrms_own_states():
    assert camera_status.describe("running")["label"] == "Connected"
    assert camera_status.describe("running")["tone"] == "ok"
    assert camera_status.describe("connecting")["label"] == "Connecting"
    down = camera_status.describe("server_down", None, "The face-model server is not answering")
    assert down["label"] == "Model offline" and "camera itself may be fine" in down["todo"]
    assert camera_status.describe("missing")["label"] == "Not on its server"
    assert camera_status.describe("error", "something_new", "x")["code"] == "cant_open"


# ── the same camera twice ───────────────────────────────────────────────────

def test_the_same_camera_however_written():
    a = "rtsp://admin:***@192.168.0.12:554/Streaming/Channels/101"
    assert camera_status.camera_key(a) == camera_status.camera_key("rtsp://other:x@192.168.0.12/streaming/channels/101/")
    assert camera_status.camera_key(a) != camera_status.camera_key("rtsp://admin:***@192.168.0.12:554/Streaming/Channels/102")
    same = camera_status.same_cameras([("p1", "Platform camera 1", a),
                                       ("p2", "Platform camera 2", "rtsp://admin:***@192.168.0.12:554/streaming/channels/101"),
                                       ("g", "Gate", "rtsp://10.0.0.5/x")])
    assert same == {"p1": ["Platform camera 2"], "p2": ["Platform camera 1"]}


# ── Retry now through the model ─────────────────────────────────────────────

def fake_model(monkeypatch, status, body):
    calls = []

    def request(method, url, **kw):
        calls.append((method, url))
        return httpx.Response(status, json=body, request=httpx.Request(method, url))
    monkeypatch.setattr(face_model.httpx, "request", request)
    monkeypatch.setattr(face_model, "get_config", lambda db: {"url": "http://model:8000", "api_key": "k", "camera_url": ""})
    return calls


def test_retry_calls_the_model(db, monkeypatch):  # noqa: F811
    calls = fake_model(monkeypatch, 200, {"retried": True, "id": "c1", "state": "error"})
    assert face_model.retry_camera(db, "c1")["retried"] is True
    assert calls == [("POST", "http://model:8000/api/v1/cameras/c1/retry")]


def test_an_older_model_without_retry_says_so(db, monkeypatch):  # noqa: F811
    fake_model(monkeypatch, 404, {"detail": "Not Found"})
    with pytest.raises(face_model.FaceModelError) as err:
        face_model.retry_camera(db, "c1")
    assert err.value.status_code == 409 and "older version" in err.value.detail


def test_an_unknown_camera_stays_a_404(db, monkeypatch):  # noqa: F811
    fake_model(monkeypatch, 404, {"detail": "No camera 'zz'."})
    with pytest.raises(face_model.FaceModelError) as err:
        face_model.retry_camera(db, "zz")
    assert err.value.status_code == 404 and err.value.detail == "No camera 'zz'."


def app_for(db, hr, *routers):  # noqa: F811
    api = FastAPI()
    for r, prefix in routers:
        api.include_router(r, prefix=prefix)
    api.dependency_overrides[get_db] = lambda: db
    api.dependency_overrides[require_admin] = lambda: hr
    api.dependency_overrides[get_current_user] = lambda: hr
    return TestClient(api)


def test_face_page_list_has_status_duplicates_and_retry(db, monkeypatch):  # noqa: F811
    hr = make_employee(db, "HR", role="admin")
    cams = {"cameras": [
        {"id": "p1", "name": "Platform camera 1", "url": "rtsp://admin:***@192.168.0.12:554/Streaming/Channels/101",
         "state": "error", "error": OLD_TEXT},
        {"id": "p2", "name": "Platform camera 2", "url": "rtsp://admin:***@192.168.0.12:554/streaming/channels/101",
         "state": "error", "error_code": "unreachable", "reason": "The camera isn't answering.",
         "error": "The camera isn't answering. Trying again in 30s.", "next_try_at": "2026-11-20T10:00:30+05:30",
         "can_retry": True}]}
    monkeypatch.setattr(face_model, "cameras", lambda db, server=None: cams)
    monkeypatch.setattr(face_model, "retry_camera", lambda db, cid, server=None: {"retried": True, "id": cid})
    c = app_for(db, hr, (face_router.router, "/api"))
    got = {x["id"]: x for x in c.get("/api/face/cameras").json()["cameras"]}
    assert got["p1"]["status"]["label"] == "Can't connect" and got["p1"]["can_retry"] is False
    assert got["p2"]["status"]["label"] == "Offline" and got["p2"]["can_retry"] is True
    assert got["p1"]["same_as"] == ["Platform camera 2"]
    assert c.post("/api/face/cameras/p2/retry").json()["retried"] is True


# ── Devices: the health check keeps the reason ──────────────────────────────

def test_health_keeps_the_reason_and_the_next_try(db):  # noqa: F811
    hr = make_employee(db, "HR", role="admin")
    site = db.query(Location).first()
    cam = Camera(name="Gate in", location_id=site.id, direction="entry", model_camera_id="c1", is_active=True,
                 url_enc=secretbox.seal("rtsp://admin:pw@192.168.0.12:554/Streaming/Channels/101"))
    db.add(cam)
    db.commit()
    t0 = datetime(2026, 11, 20, 3, 0)
    listed = {"cameras": [{"id": "c1", "state": "error", "error_code": "unreachable",
                           "reason": "The camera isn't answering at 192.168.0.12:554.",
                           "error": "The camera isn't answering at 192.168.0.12:554. Trying again in 2 min.",
                           "next_try_at": "2026-11-20T08:42:00+05:30"}]}
    device_service.check_health(db, now=t0 + timedelta(minutes=11), fetch=lambda s: listed)
    db.refresh(cam)
    assert cam.last_error_code == "unreachable" and cam.next_try_at == datetime(2026, 11, 20, 3, 12)
    outage = db.query(DeviceOutage).one()
    assert outage.reason == "The camera isn't answering at 192.168.0.12:554."
    assert any("isn't answering at 192.168.0.12" in n.message for n in db.query(Notification).filter_by(employee_id=hr.id))

    view = devices_router._camera_view(db, cam)
    assert view["status"]["label"] == "Offline" and view["next_try_at"] == "2026-11-20T03:12:00"
    # back: the code and next try are cleared
    ok = {"cameras": [{"id": "c1", "state": "running", "last_frame_at": (t0 + timedelta(minutes=20)).isoformat() + "+00:00"}]}
    device_service.check_health(db, now=t0 + timedelta(minutes=20), fetch=lambda s: ok)
    db.refresh(cam)
    assert cam.last_error_code is None and cam.next_try_at is None and cam.offline_since is None


def test_devices_list_marks_the_same_camera_and_retries(db, monkeypatch):  # noqa: F811
    hr = make_employee(db, "HR", role="admin")
    site = db.query(Location).first()
    for i, url in enumerate(["rtsp://a:b@10.0.0.5/Streaming/Channels/101", "rtsp://a:b@10.0.0.5:554/streaming/channels/101"]):
        db.add(Camera(name=f"Cam {i}", location_id=site.id, direction="both", model_camera_id=f"m{i}", is_active=True,
                      url_enc=secretbox.seal(url), state="error", last_error_code="auth_failed",
                      last_error="The camera's user name or password is wrong. Trying again in 15 min."))
    db.commit()
    asked = []
    monkeypatch.setattr(face_model, "retry_camera", lambda db, cid, server=None: asked.append(cid) or {"retried": True})
    c = app_for(db, hr, (devices_router.router, "/api"))
    cams = c.get("/api/devices/cameras").json()
    assert [x["same_as"] for x in cams] == [["Cam 1"], ["Cam 0"]]
    assert cams[0]["status"]["label"] == "Wrong password" and cams[0]["status"]["text"].endswith("is wrong.")
    r = c.post(f"/api/devices/cameras/{cams[0]['id']}/retry").json()
    assert r["retried"] is True and r["camera"]["state"] == "connecting" and asked == ["m0"]


# ── the live view: the model server vs the camera ───────────────────────────

URL = "wss://project-212.example.in/ws/cv/1/camera/stream"


class Refused(Exception):
    def __init__(self, status):
        self.response = SimpleNamespace(status_code=status)


@pytest.mark.parametrize("err,words", [
    (Refused(403), "refused the live view (HTTP 403)"),
    (Refused(404), "no live view (HTTP 404)"),
    (Refused(502), "isn't running or is restarting"),
    (ConnectionRefusedError(), "isn't answering (ConnectionRefusedError)"),
    (asyncio.TimeoutError(), "didn't answer in 10 seconds"),
    (websockets.exceptions.ConnectionClosedError(None, None), "closed the live view"),
])
def test_live_view_errors_name_the_model_server(err, words):
    out = face_router._stream_error(err, URL)
    assert out["error_kind"] == "model" and words in out["error"]
    if isinstance(err, Refused) and err.response.status_code != 502:
        assert "https://project-212.example.in" in out["error"]
