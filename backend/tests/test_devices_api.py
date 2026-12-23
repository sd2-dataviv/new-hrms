"""Phase 7 A over HTTP: cameras on the (stub) face model, entry / exit punches
from the webhook, a camera going offline, unknown faces, a ZKTeco machine.

    HR_API_URL=http://localhost:8031 pytest tests/test_devices_api.py
    HR_API_URL=http://localhost:8032 pytest -m hr_only tests/test_devices_api.py

Uses the e2e stack's face stub (FACE_STUB_URL, default http://localhost:9031) and
its webhook secret. Attendance is for today, for people this test makes.
"""
import base64
import os
import uuid
from datetime import datetime, timedelta, timezone

import httpx
import pytest

from conftest import auth, do_login, unique_name

STUB = os.getenv("FACE_STUB_URL", "http://localhost:9031")
SECRET = os.getenv("E2E_WEBHOOK_SECRET", "e2e-webhook-secret")
JPEG = base64.b64encode(b"\xff\xd8\xff\xe0" + b"0" * 100).decode()


@pytest.fixture(scope="module")
def plant(client, admin_token):
    h = auth(admin_token)
    tag = uuid.uuid4().hex[:6]
    site = client.post("/api/locations", headers=h, json={"name": unique_name("QA Gate Site"), "timezone": "Asia/Kolkata"})
    assert site.status_code == 201, site.text
    people = []
    for name in ("Gopal", "Hema"):
        r = client.post("/api/employees", headers=h, json={
            "name": f"{name} {tag}", "email": f"{name.lower()}.{tag}@company.com", "password": "Welcome@123",
            "role": "employee", "designation": "Operator", "location_id": site.json()["id"],
            "device_user_id": f"{tag}{len(people)}"})
        assert r.status_code == 201, r.text
        people.append(r.json())
    cams = []
    yield {"h": h, "tag": tag, "site": site.json(), "people": people, "cams": cams}
    for c in cams:
        client.delete(f"/api/devices/cameras/{c}", headers=h)
    for p in people:
        client.put(f"/api/employees/{p['id']}", headers=h, json={"is_active": False, "device_user_id": None})
    client.put(f"/api/locations/{site.json()['id']}", headers=h, json={"is_active": False})


def _add_camera(client, plant, name, direction):
    r = client.post("/api/devices/cameras", headers=plant["h"], json={
        "name": f"{name} {plant['tag']}", "location_id": plant["site"]["id"], "direction": direction,
        "url": "rtsp://admin:secret123@192.168.1.20:554/Streaming/Channels/101"})
    assert r.status_code == 201, r.text
    plant["cams"].append(r.json()["id"])
    return r.json()


def _seen(client, email, cam, photo=None):
    return client.post("/api/attendance/detected", headers={"X-Webhook-Secret": SECRET},
                       json={"email": email, "camera_id": cam["model_camera_id"], "photo": photo})


def test_cameras_entry_exit_and_the_punch_picture(client, plant):
    h = plant["h"]
    gate_in, gate_out = _add_camera(client, plant, "Gate in", "entry"), _add_camera(client, plant, "Gate out", "exit")
    assert gate_in["url"] == "rtsp://admin:***@192.168.1.20:554/Streaming/Channels/101"     # never the password
    listed = {c["id"]: c for c in client.get("/api/devices/cameras", headers=h).json()}
    assert listed[gate_in["id"]]["direction"] == "entry" and listed[gate_in["id"]]["model_camera_id"]
    snap = client.get(f"/api/devices/cameras/{gate_in['id']}/snapshot", headers=h)
    assert snap.status_code == 200 and snap.content[:2] == b"\xff\xd8"

    gopal = plant["people"][0]
    r = _seen(client, gopal["email"], gate_in, JPEG)
    assert r.status_code == 200 and r.json()["punch"] == "check_in" and r.json()["camera"] == gate_in["name"], r.text
    assert _seen(client, gopal["email"], gate_in).json()["duplicate"] is True          # within 2 minutes
    r = _seen(client, gopal["email"], gate_out)
    assert r.json()["punch"] == "check_out"
    day = client.get(f"/api/attendance/daily-punches?date={r.json()['date']}", headers=h).json()["punches"]
    row = next(x for x in day if x["employee_id"] == gopal["id"])
    punch = next(p for p in row["punches"] if p.get("camera_id") == gate_in["id"])
    assert punch["device"] == gate_in["name"] and punch["has_photo"]
    pic = client.get(f"/api/attendance/punches/{punch['id']}/photo", headers=h)
    assert pic.status_code == 200 and pic.content[:2] == b"\xff\xd8"
    # The employee sees their own picture; a colleague doesn't
    tok = auth(do_login(client, (gopal["email"], "Welcome@123"))["access_token"])
    assert client.get(f"/api/attendance/punches/{punch['id']}/photo", headers=tok).status_code == 200
    hema = auth(do_login(client, (plant["people"][1]["email"], "Welcome@123"))["access_token"])
    assert client.get(f"/api/attendance/punches/{punch['id']}/photo", headers=hema).status_code in (403, 404)


def test_a_watch_only_camera_and_a_bad_secret(client, plant):
    cam = _add_camera(client, plant, "Store", "watch")
    r = _seen(client, plant["people"][1]["email"], cam)
    assert r.json()["recorded"] is False
    bad = client.post("/api/attendance/detected", headers={"X-Webhook-Secret": "nope"}, json={"email": "x@company.com"})
    assert bad.status_code == 401


def test_a_camera_going_offline_opens_an_outage(client, plant):
    h = plant["h"]
    cam = _add_camera(client, plant, "Yard", "both")
    old = (datetime.now(timezone.utc) - timedelta(minutes=30)).isoformat()
    assert httpx.post(f"{STUB}/stub/cameras/{cam['model_camera_id']}",
                      json={"state": "error", "error": "Can't connect", "last_frame_at": old}).status_code == 200
    r = client.post("/api/devices/check", headers=h)
    assert r.status_code == 200 and r.json()["offline"] >= 1
    listed = {c["id"]: c for c in client.get("/api/devices/cameras", headers=h).json()}
    assert listed[cam["id"]]["offline_since"] and listed[cam["id"]]["online"] is False
    outages = client.get("/api/devices/outages", headers=h).json()
    assert any(o["name"] == cam["name"] and o["ended_at"] is None for o in outages)
    httpx.post(f"{STUB}/stub/cameras/{cam['model_camera_id']}", json={"state": "running", "error": None,
                                                                      "last_frame_at": "now"})
    client.post("/api/devices/check", headers=h)
    outages = client.get("/api/devices/outages", headers=h).json()
    assert any(o["name"] == cam["name"] and o["ended_at"] for o in outages)


def test_an_unknown_face_waits_and_is_linked(client, plant):
    h = plant["h"]
    cam = _add_camera(client, plant, "Gate B", "entry")
    email = f"vendor.{plant['tag']}@contractor-co.com"
    r = _seen(client, email, cam, JPEG)
    assert r.json()["recorded"] is False and "Not matched" in r.json()["reason"]
    waiting = [u for u in client.get("/api/devices/unmatched", headers=h).json() if u["email"] == email]
    assert len(waiting) == 1 and waiting[0]["has_photo"]
    assert client.get(f"/api/devices/unmatched/{waiting[0]['id']}/photo", headers=h).status_code == 200
    hema = plant["people"][1]
    link = client.post(f"/api/devices/unmatched/{waiting[0]['id']}/link", headers=h, json={"employee_id": hema["id"]})
    assert link.status_code == 200 and link.json()["recorded"] == 1, link.text
    assert _seen(client, email, cam).json()["employee_id"] == hema["id"]                # an alias now


def test_a_zkteco_machine_and_a_csv_import(client, plant):
    h = plant["h"]
    sn = f"ZK{plant['tag']}"
    hello = client.get(f"/iclock/cdata?SN={sn}&options=all")
    assert hello.status_code == 200 and f"GET OPTION FROM: {sn}" in hello.text
    machine = next(m for m in client.get("/api/devices/biometric", headers=h).json() if m["serial"] == sn)
    assert machine["is_active"] is False
    assert client.put(f"/api/devices/biometric/{machine['id']}", headers=h, json={"is_active": True}).status_code == 400
    on = client.put(f"/api/devices/biometric/{machine['id']}", headers=h,
                    json={"is_active": True, "location_id": plant["site"]["id"], "direction": "both"})
    assert on.status_code == 200 and on.json()["is_active"], on.text
    gopal_pin = plant["people"][0]["device_user_id"]
    yday = (datetime.now() - timedelta(days=1)).strftime("%Y-%m-%d")
    body = f"{gopal_pin}\t{yday} 09:01:00\t0\t1\t0\t0\n{gopal_pin}\t{yday} 18:02:00\t1\t1\t0\t0\n"
    assert client.post(f"/iclock/cdata?SN={sn}&table=ATTLOG&Stamp=9", content=body).text == "OK: 2"
    day = client.get(f"/api/attendance/daily-punches?date={yday}", headers=h).json()["punches"]
    row = next(x for x in day if x["employee_id"] == plant["people"][0]["id"])
    assert (row["check_in"], row["check_out"]) == ("09:01", "18:02")
    # The same through the frontend's address (/iclock is proxied there too) works as well
    hema_pin = plant["people"][1]["device_user_id"]
    csv = f"User ID,DateTime,Direction\n{hema_pin},{yday} 08:55:00,in\n999999,{yday} 09:00:00,in\n"
    r = client.post("/api/devices/biometric/import", headers=h, files={"file": ("punches.csv", csv, "text/csv")})
    assert r.status_code == 200 and r.json()["recorded"] == 1 and len(r.json()["skipped"]) == 1, r.text
    client.put(f"/api/devices/biometric/{machine['id']}", headers=h, json={"is_active": False})


def test_device_user_ids_are_unique(client, plant):
    h = plant["h"]
    dup = client.put(f"/api/employees/{plant['people'][1]['id']}", headers=h,
                     json={"device_user_id": plant["people"][0]["device_user_id"]})
    assert dup.status_code == 400 and "already belongs" in dup.json()["detail"]


def test_employees_cannot_manage_devices(client, alice_token):
    t = auth(alice_token)
    for path in ("/api/devices/cameras", "/api/devices/servers", "/api/devices/biometric", "/api/devices/unmatched"):
        assert client.get(path, headers=t).status_code == 403, path


@pytest.mark.hr_only
def test_devices_in_the_hr_only_portal(client, admin_token):
    h = auth(admin_token)
    assert client.get("/api/devices/cameras", headers=h).status_code == 200
    r = client.get("/api/devices/servers", headers=h)
    assert r.status_code == 200 and isinstance(r.json(), list) and all("url" not in s for s in r.json())   # 57
