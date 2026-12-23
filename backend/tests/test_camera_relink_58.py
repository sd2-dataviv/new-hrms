"""58 follow-up: a face-model server that was changed (or reset) runs the same cameras under new ids.

The minute health check takes the camera with the same address as this one (audited); another camera's id is never
taken; a server without the camera gets it added again (at most every 10 min); Save on a missing camera adds it
again. Nothing real is called.
"""
from datetime import datetime, timedelta

import pytest

from app.models.audit_log import AuditLog
from app.models.device import Camera, FaceServer
from app.models.location import Location
from app.routers import devices as devices_router
from app.services import device_service, face_model, secretbox
from test_camera_errors import app_for
from test_punches import db, make_employee  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit
T0 = datetime(2026, 12, 23, 9, 0)
GATE = "rtsp://admin:pw@10.0.0.5/Streaming/Channels/101"


@pytest.fixture(autouse=True)
def _fresh():
    device_service._READDED.clear()


def no_add(srv, name, url):
    pytest.fail("added a camera")


def cam(db, name, mid, url=GATE):
    c = Camera(name=name, location_id=db.query(Location).first().id, direction="both", model_camera_id=mid,
               is_active=True, url_enc=secretbox.seal(url))
    db.add(c)
    db.commit()
    return c


def on_server(*rows):
    body = {"cameras": [{"id": i, "url": u, "state": "running", "last_frame_at": T0.isoformat() + "+00:00"} for i, u in rows]}
    return lambda srv: body


def test_the_same_address_under_a_new_id_is_this_camera(db):
    gate = cam(db, "Office Gate", "platform-old")
    device_service.check_health(db, now=T0, fetch=on_server(("platform-new", "rtsp://10.0.0.5:554/streaming/channels/101")),
                                add=no_add)
    db.refresh(gate)
    assert (gate.model_camera_id, gate.state, gate.offline_since) == ("platform-new", "running", None)
    a = db.query(AuditLog).filter(AuditLog.action == "camera_relinked").one()
    assert a.details == {"camera": "Office Gate", "from": "platform-old", "to": "platform-new",
                         "why": "the same address on its face-model server"}
    assert "pw" not in str(a.details)


def test_a_server_without_it_gets_it_added_again(db):
    gate = cam(db, "Office Gate", "platform-old")
    added = []
    add = lambda srv, name, url: added.append((name, url)) or {"id": "made-1", "state": "connecting"}  # noqa: E731
    device_service.check_health(db, now=T0, fetch=on_server(("platform-x", "rtsp://10.0.0.9/stream")), add=add)
    db.refresh(gate)
    assert added == [("Office Gate", GATE)]
    assert (gate.model_camera_id, gate.state, gate.last_error) == ("made-1", "connecting", None)
    a = db.query(AuditLog).filter(AuditLog.action == "camera_readded").one()
    assert a.details["to"] == "made-1" and "pw" not in str(a.details)


def test_a_failed_add_stays_missing_and_waits_ten_minutes(db):
    gate = cam(db, "Office Gate", "platform-old")
    tries = []

    def add(srv, name, url):
        tries.append(1)
        raise face_model.FaceModelError(502, "camera unreachable")
    for minute in (0, 1, 9, 10):
        device_service.check_health(db, now=T0 + timedelta(minutes=minute), fetch=on_server(), add=add)
    db.refresh(gate)
    assert len(tries) == 2 and (gate.model_camera_id, gate.state) == ("platform-old", "missing")
    assert gate.last_error == "Could not add it to its face-model server: camera unreachable"


def test_an_id_another_camera_holds_is_never_taken(db):
    cam(db, "Gate A", "platform-new")
    twin = cam(db, "Gate B", "platform-old")
    device_service.check_health(db, now=T0, fetch=on_server(("platform-new", GATE)), add=lambda *a: {})
    db.refresh(twin)
    assert (twin.model_camera_id, twin.state) == ("platform-old", "missing")


def test_save_on_a_missing_camera_adds_it_again(db, monkeypatch):
    hr = make_employee(db, "HR", role="admin")
    gate = cam(db, "Office Gate", "platform-old")
    gate.state = "missing"
    db.commit()
    added = []
    monkeypatch.setattr(face_model, "cameras", lambda db, server=None: {"cameras": []})
    monkeypatch.setattr(face_model, "add_camera", lambda db, name, url, server=None: added.append((name, url)) or {"id": "made-1"})
    r = app_for(db, hr, (devices_router.router, "/api")).put(f"/api/devices/cameras/{gate.id}", json={"name": "Office Gate"})
    assert r.status_code == 200, r.text
    assert added == [("Office Gate", GATE)] and r.json()["state"] == "connecting"
    db.refresh(gate)
    assert gate.model_camera_id == "made-1"


def test_save_takes_the_camera_the_server_already_runs(db, monkeypatch):
    hr = make_employee(db, "HR", role="admin")
    srv = FaceServer(name="Gurugram", url="https://model.example", secret_enc=secretbox.seal("x"), is_default=True)
    db.add(srv)
    db.commit()
    gate = cam(db, "Office Gate", "platform-old")
    gate.server_id, gate.state = srv.id, "missing"
    db.commit()
    monkeypatch.setattr(face_model, "cameras", lambda db, server=None: {"cameras": [{"id": "platform-new", "url": GATE}]})
    monkeypatch.setattr(face_model, "add_camera", lambda *a, **k: pytest.fail("added a second copy"))
    r = app_for(db, hr, (devices_router.router, "/api")).put(f"/api/devices/cameras/{gate.id}", json={"name": "Office Gate"})
    assert r.status_code == 200, r.text
    db.refresh(gate)
    assert gate.model_camera_id == "platform-new"
