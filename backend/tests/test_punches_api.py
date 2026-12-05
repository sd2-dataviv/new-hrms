"""Geofenced punches over HTTP against a running stack with the face stub
(docker-compose.e2e.yml): the /punch page's API end to end.

    HR_API_URL=http://localhost:8031 pytest tests/test_punches_api.py

Each test gets its own location (with a geofence) and its own new employee
there, so nothing here depends on, or changes, the shared demo accounts'
attendance. The face stub recognises a photo whose bytes start with
"FACE:<email>" as that person.
"""
import uuid

import pytest

from conftest import auth, do_login, unique_name

SITE = (17.4474, 78.3762)       # HITEC City, Hyderabad
NEAR = (17.4480, 78.3765)       # ~75 m away
FAR = (17.4600, 78.3762)        # ~1.4 km north


def photo_of(email: str) -> dict:
    return {"image": ("me.jpg", f"FACE:{email}".encode(), "image/jpeg")}


@pytest.fixture
def site(client, admin_token):
    r = client.post("/api/locations", headers=auth(admin_token), json={
        "name": unique_name("QA Site"), "timezone": "Asia/Kolkata",
        "latitude": SITE[0], "longitude": SITE[1], "radius_m": 200,
        "geofence_mode": "strict", "geofence_applies_to": "both"})
    assert r.status_code == 201, r.text
    yield r.json()
    client.put(f"/api/locations/{r.json()['id']}", headers=auth(admin_token), json={"is_active": False})


@pytest.fixture
def worker(client, admin_token, site):
    """A new employee at `site`, signed in."""
    tag = uuid.uuid4().hex[:8]
    body = {"name": f"Punch Tester {tag}", "email": f"punch.{tag}@company.com", "password": "Welcome@123",
            "role": "employee", "designation": "Field staff", "location_id": site["id"]}
    r = client.post("/api/employees", headers=auth(admin_token), json=body)
    assert r.status_code == 201, r.text
    emp = r.json()
    token = do_login(client, (body["email"], body["password"]))["access_token"]
    yield {**emp, "token": token}
    if client.delete(f"/api/employees/{emp['id']}", headers=auth(admin_token)).status_code != 204:
        client.put(f"/api/employees/{emp['id']}", headers=auth(admin_token), json={"is_active": False})


def punch(client, who, kind=None, at=None, accuracy=15, email=None, **extra):
    data = {**extra}
    if kind:
        data["kind"] = kind
    if at:
        data.update(lat=str(at[0]), lng=str(at[1]), accuracy=str(accuracy))
    return client.post("/api/face/checkin", headers=auth(who["token"]), data=data,
                       files=photo_of(email or who["email"]))


def state(client, who):
    r = client.get("/api/attendance/punch-state", headers=auth(who["token"]))
    assert r.status_code == 200, r.text
    return r.json()


# ── Location geofence settings ───────────────────────────────────────────────

def test_geofence_is_saved_and_shown(client, admin_token, site):
    assert (site["latitude"], site["longitude"], site["radius_m"]) == (SITE[0], SITE[1], 200)
    assert site["geofence_mode"] == "strict" and site["geofence_applies_to"] == "both"
    listed = next(l for l in client.get("/api/locations", headers=auth(admin_token)).json() if l["id"] == site["id"])
    assert listed["geofence_mode"] == "strict"


@pytest.mark.parametrize("body, code, text", [
    ({"radius_m": 5}, 422, None),
    ({"polygon": [[17.4, 78.3], [17.5, 78.3]]}, 422, None),
    ({"geofence_mode": "sometimes"}, 422, None),
    ({"latitude": 91}, 422, None),
    ({"latitude": None, "longitude": None}, 400, "position on the map"),   # still strict
    ({"latitude": None}, 400, "both latitude and longitude"),
])
def test_geofence_is_validated(client, admin_token, site, body, code, text):
    r = client.put(f"/api/locations/{site['id']}", headers=auth(admin_token), json=body)
    assert r.status_code == code, r.text
    if text:
        assert text in r.json()["detail"]


def test_a_new_location_cannot_be_fenced_without_a_centre(client, admin_token):
    r = client.post("/api/locations", headers=auth(admin_token), json={
        "name": unique_name("QA Nowhere"), "timezone": "Asia/Kolkata", "geofence_mode": "lenient"})
    assert r.status_code == 400 and "position on the map" in r.json()["detail"]


def test_employees_cannot_change_a_geofence(client, alice_token, site):
    r = client.put(f"/api/locations/{site['id']}", headers=auth(alice_token), json={"geofence_mode": "off"})
    assert r.status_code == 403


# ── Punching ─────────────────────────────────────────────────────────────────

def test_punch_state_starts_out_with_the_site(client, worker, site):
    st = state(client, worker)
    assert st["state"] == "out" and st["allowed"] == ["in"] and st["punches"] == []
    assert st["site"]["name"] == site["name"] and st["site"]["geofence_mode"] == "strict"
    assert st["site"]["has_fence"] and st["timezone"] == "Asia/Kolkata"


def test_strict_site_refuses_outside_and_no_location(client, admin_token, worker):
    r = punch(client, worker, "in", at=FAR)
    assert r.status_code == 403 and "1.4 km from" in r.json()["detail"]
    r = punch(client, worker, "in")
    assert r.status_code == 403 and "location is needed" in r.json()["detail"]
    r = punch(client, worker, "in", at=SITE, accuracy=900)
    assert r.status_code == 403 and "not precise enough" in r.json()["detail"]
    assert state(client, worker)["punches"] == []
    logs = client.get("/api/audit/logs?action=punch_refused&limit=200", headers=auth(admin_token)).json()
    rows = logs["logs"] if isinstance(logs, dict) else logs
    assert sum(1 for l in rows if l.get("performed_by") == worker["id"] or l.get("employee_id") == worker["id"]) >= 3


def test_a_day_of_punches_at_the_site(client, admin_token, worker):
    r = punch(client, worker, "in", at=NEAR)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["punch"] == "in" and body["state"] == "in" and body["allowed"] == ["break_start", "out"]
    assert body["record"]["inside_geofence"] is True and 50 < body["record"]["distance_m"] < 100
    assert body["record"]["source"] == "selfie" and not body["record"]["flagged"]

    assert punch(client, worker, "in", at=NEAR).status_code == 409           # already in
    r = punch(client, worker, "break_start", at=FAR)                          # breaks are never fenced
    assert r.status_code == 200 and r.json()["state"] == "break"
    assert punch(client, worker, "out", at=FAR).status_code == 403           # out is fenced
    assert punch(client, worker, "break_end", at=NEAR).status_code == 200
    r = punch(client, worker, "out", at=NEAR)
    assert r.status_code == 200 and r.json()["state"] == "out" and r.json()["worked_minutes"] is not None

    st = state(client, worker)
    assert [p["kind"] for p in st["punches"]] == ["in", "break_start", "break_end", "out"]
    assert st["state"] == "out" and st["check_in"] and st["check_out"]

    day = client.get("/api/attendance/daily-punches", headers=auth(admin_token)).json()
    row = next(p for p in day["punches"] if p["employee_id"] == worker["id"])
    assert len(row["punches"]) == 4 and row["state"] == "out" and not row["flagged"]
    assert row["punches"][0]["lat"] == NEAR[0]


def test_lenient_site_records_outside_punches_flagged_and_tells_hr(client, admin_token, worker, site):
    r = client.put(f"/api/locations/{site['id']}", headers=auth(admin_token), json={"geofence_mode": "lenient"})
    assert r.status_code == 200
    r = punch(client, worker, "in", at=FAR)
    assert r.status_code == 200, r.text
    rec = r.json()["record"]
    assert rec["flagged"] and rec["inside_geofence"] is False and "1.4 km" in rec["flag_reason"]

    day = client.get("/api/attendance/daily-punches", headers=auth(admin_token)).json()
    assert next(p for p in day["punches"] if p["employee_id"] == worker["id"])["flagged"]
    # No reporting manager: every HR Head is told
    notes = client.get("/api/notifications/me?limit=50", headers=auth(admin_token)).json()["notifications"]
    assert any(n["category"] == "attendance" and worker["name"] in n["title"] for n in notes)


def test_applies_to_in_only(client, admin_token, worker, site):
    client.put(f"/api/locations/{site['id']}", headers=auth(admin_token), json={"geofence_applies_to": "in"})
    assert punch(client, worker, "in", at=NEAR).status_code == 200
    assert punch(client, worker, "out", at=FAR).status_code == 200            # out is not checked


def test_off_site_records_gps_without_judging(client, admin_token, worker, site):
    client.put(f"/api/locations/{site['id']}", headers=auth(admin_token), json={"geofence_mode": "off"})
    r = punch(client, worker, "in", at=FAR)
    assert r.status_code == 200 and not r.json()["record"]["flagged"]
    assert r.json()["record"]["lat"] == FAR[0]


def test_retry_with_the_same_id_is_recorded_once(client, worker, alice_token):
    cid = str(uuid.uuid4())
    first = punch(client, worker, "in", at=NEAR, client_uuid=cid)
    again = punch(client, worker, "in", at=NEAR, client_uuid=cid)
    assert first.status_code == 200 and again.status_code == 200
    assert not first.json()["duplicate"] and again.json()["duplicate"]
    assert len(state(client, worker)["punches"]) == 1
    # Someone else can't reuse it
    r = client.post("/api/face/checkin", headers=auth(alice_token), data={"kind": "in", "client_uuid": cid},
                    files=photo_of("alice@company.com"))
    assert r.status_code == 409


def test_someone_elses_face_is_refused(client, worker):
    r = punch(client, worker, "in", at=NEAR, email="alice@company.com")
    assert r.status_code == 403 and "not you" in r.json()["detail"]
    assert state(client, worker)["punches"] == []


def test_bad_input_is_422(client, worker):
    assert punch(client, worker, "lunch", at=NEAR).status_code == 422
    r = client.post("/api/face/checkin", headers=auth(worker["token"]), data={"kind": "in", "lat": "17.4"},
                    files=photo_of(worker["email"]))
    assert r.status_code == 422


def test_employee_sees_only_their_own_punches(client, worker, alice_token):
    assert punch(client, worker, "in", at=NEAR).status_code == 200
    mine = client.get("/api/attendance/daily-punches", headers=auth(alice_token)).json()
    assert [p["employee_id"] for p in mine["punches"]] != [worker["id"]]
    assert all(p["employee_id"] != worker["id"] for p in mine["punches"])
