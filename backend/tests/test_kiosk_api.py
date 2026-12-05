"""Phase 4 B + C: tablet kiosks and liveness over HTTP against the running stack
with the face stub (docker-compose.e2e.yml).

    HR_API_URL=http://localhost:8031 pytest tests/test_kiosk_api.py            # all roles
    HR_API_URL=http://localhost:8032 pytest -m hr_only tests/test_kiosk_api.py  # HR-only portal

Each test makes its own site, employee and kiosk. The stub recognises a photo
whose bytes are "FACE:<email>[:<score>[:<liveness>]]".
"""
import uuid

import pytest

from conftest import auth, unique_name

SITE = (17.4474, 78.3762)
NEAR = (17.4480, 78.3765)
FAR = (17.4600, 78.3762)


def face(email: str, score: float = 0.9, live: float | None = None) -> dict:
    marker = f"FACE:{email}:{score}" + (f":{live}" if live is not None else "")
    return {"image": ("frame.jpg", marker.encode(), "image/jpeg")}


def kh(token: str) -> dict:
    return {"X-Kiosk-Token": token}


@pytest.fixture
def make_site(client, admin_token):
    made = []

    def make(mode="off"):
        r = client.post("/api/locations", headers=auth(admin_token), json={
            "name": unique_name("Kiosk Site"), "timezone": "Asia/Kolkata",
            "latitude": SITE[0], "longitude": SITE[1], "radius_m": 200,
            "geofence_mode": mode, "geofence_applies_to": "both"})
        assert r.status_code == 201, r.text
        made.append(r.json()["id"])
        return r.json()
    yield make
    for sid in made:
        client.put(f"/api/locations/{sid}", headers=auth(admin_token), json={"is_active": False})


@pytest.fixture
def make_staff(client, admin_token):
    made = []

    def make(site):
        tag = uuid.uuid4().hex[:8]
        r = client.post("/api/employees", headers=auth(admin_token), json={
            "name": f"Kiosk Staff {tag}", "email": f"kiosk.{tag}@company.com", "password": "Welcome@123",
            "role": "employee", "designation": "Floor staff", "location_id": site["id"]})
        assert r.status_code == 201, r.text
        made.append(r.json()["id"])
        return r.json()
    yield make
    for eid in made:
        if client.delete(f"/api/employees/{eid}", headers=auth(admin_token)).status_code != 204:
            client.put(f"/api/employees/{eid}", headers=auth(admin_token), json={"is_active": False})


@pytest.fixture
def make_kiosk(client, admin_token):
    made = []

    def make(site, name=None):
        r = client.post("/api/kiosks", headers=auth(admin_token),
                        json={"name": name or unique_name("Tablet"), "location_id": site["id"]})
        assert r.status_code == 201, r.text
        k = r.json()
        made.append(k["id"])
        p = client.post("/api/kiosk/pair", json={"code": k["pair_code"]})
        assert p.status_code == 200, p.text
        return {**k, "token": p.json()["token"]}
    yield make
    for kid in made:
        client.delete(f"/api/kiosks/{kid}", headers=auth(admin_token))


def identify(client, kiosk, email, **kw):
    r = client.post("/api/kiosk/identify", headers=kh(kiosk["token"]), files=face(email, **kw),
                    data={"lat": str(NEAR[0]), "lng": str(NEAR[1])})
    assert r.status_code == 200, r.text
    return r.json()


def tap(client, kiosk, ticket, kind, at=NEAR):
    body = {"ticket": ticket, "kind": kind, "client_uuid": uuid.uuid4().hex}
    if at:
        body.update(lat=at[0], lng=at[1], accuracy=10)
    return client.post("/api/kiosk/punch", headers=kh(kiosk["token"]), json=body)


def punches_of(client, admin_token, employee_id, day):
    rows = client.get(f"/api/attendance/daily-punches?date={day}", headers=auth(admin_token)).json()["punches"]
    return next(r for r in rows if r["employee_id"] == employee_id)["punches"]


def _pair_identify_punch(client, admin_token, make_site, make_staff, make_kiosk):
    site = make_site()
    staff = make_staff(site)
    kiosk = make_kiosk(site)
    me = client.get("/api/kiosk/me", headers=kh(kiosk["token"])).json()
    assert me["site"]["name"] == site["name"] and me["kiosk"]["status"] == "paired"

    person = identify(client, kiosk, staff["email"])["person"]
    assert person["name"] == staff["name"] and person["allowed"] == ["in"] and person["ticket"]
    r = tap(client, kiosk, person["ticket"], "in")
    assert r.status_code == 200, r.text
    rec = r.json()["record"]
    assert rec["source"] == "kiosk" and rec["kiosk_id"] == kiosk["id"] and not rec["flagged"]
    [p] = punches_of(client, admin_token, staff["id"], r.json()["date"])
    assert p["source"] == "kiosk"

    again = identify(client, kiosk, staff["email"])["person"]      # within the minute
    assert again["allowed"] == [] and "recorded" in again["message"]
    listed = next(k for k in client.get("/api/kiosks", headers=auth(admin_token)).json() if k["id"] == kiosk["id"])
    assert listed["status"] == "paired" and listed["last_seen_at"] and listed["last_lat"] == NEAR[0]
    return kiosk


# ── All roles ────────────────────────────────────────────────────────────────

def test_pair_recognise_and_tap(client, admin_token, make_site, make_staff, make_kiosk):
    _pair_identify_punch(client, admin_token, make_site, make_staff, make_kiosk)


def test_pairing_code_works_once(client, admin_token, make_site):
    site = make_site()
    k = client.post("/api/kiosks", headers=auth(admin_token), json={"name": unique_name("Tablet"),
                                                                     "location_id": site["id"]}).json()
    try:
        assert client.post("/api/kiosk/pair", json={"code": k["pair_code"]}).status_code == 200
        again = client.post("/api/kiosk/pair", json={"code": k["pair_code"]})
        assert again.status_code == 400 and "wrong or has expired" in again.json()["detail"]
    finally:
        client.delete(f"/api/kiosks/{k['id']}", headers=auth(admin_token))


def test_unpaired_kiosk_and_other_tokens_are_refused(client, admin_token, alice_token, make_site, make_staff,
                                                     make_kiosk):
    site = make_site()
    staff = make_staff(site)
    kiosk = make_kiosk(site)
    ticket = identify(client, kiosk, staff["email"])["person"]["ticket"]
    # Neither the kiosk token nor a ticket is a sign-in token, and a sign-in token is no kiosk token
    assert client.get("/api/auth/me", headers=auth(kiosk["token"])).status_code == 401
    assert client.get("/api/auth/me", headers=auth(ticket)).status_code == 401
    assert client.get("/api/kiosk/me", headers=kh(admin_token)).status_code == 401
    # Employees can't manage kiosks
    assert client.get("/api/kiosks", headers=auth(alice_token)).status_code == 403

    assert client.post(f"/api/kiosks/{kiosk['id']}/revoke", headers=auth(admin_token)).status_code == 200
    r = client.get("/api/kiosk/me", headers=kh(kiosk["token"]))
    assert r.status_code == 401 and "unpaired" in r.json()["detail"]
    assert tap(client, kiosk, ticket, "in").status_code == 401
    logs = client.get("/api/audit/logs?action=kiosk_revoked&limit=5", headers=auth(admin_token)).json()["logs"]
    assert logs


def test_a_moved_tablet_is_judged_by_its_own_gps(client, make_site, make_staff, make_kiosk):
    site = make_site(mode="strict")
    staff = make_staff(site)
    kiosk = make_kiosk(site)
    ticket = identify(client, kiosk, staff["email"])["person"]["ticket"]
    far = tap(client, kiosk, ticket, "in", at=FAR)
    assert far.status_code == 403 and "kiosk is not at its site" in far.json()["detail"]
    assert tap(client, kiosk, ticket, "in", at=NEAR).status_code == 200


def test_staff_of_another_site_are_flagged(client, admin_token, make_site, make_staff, make_kiosk):
    home, other = make_site(), make_site()
    staff = make_staff(home)
    kiosk = make_kiosk(other)
    r = tap(client, kiosk, identify(client, kiosk, staff["email"])["person"]["ticket"], "in")
    rec = r.json()["record"]
    assert rec["flagged"] and rec["flag_codes"] == ["other_site"] and other["name"] in rec["flag_reason"]
    day = r.json()["date"]
    exc = client.get(f"/api/timeguard/exceptions?start={day}&end={day}", headers=auth(admin_token)).json()["exceptions"]
    assert any(e["rule"] == "other_site" and e["employee_id"] == staff["id"] for e in exc)


@pytest.fixture
def liveness_mode(client, admin_token):
    def set_mode(mode):
        r = client.put("/api/face/settings", headers=auth(admin_token), json={"liveness_mode": mode})
        assert r.status_code == 200 and r.json()["liveness"]["mode"] == mode, r.text
    yield set_mode
    set_mode("flag")


def test_liveness_flags_or_blocks_a_photo_of_a_face(client, admin_token, make_site, make_staff, make_kiosk,
                                                    liveness_mode):
    site = make_site()
    flagged_staff, blocked_staff = make_staff(site), make_staff(site)
    kiosk = make_kiosk(site)
    liveness_mode("flag")
    person = identify(client, kiosk, flagged_staff["email"], live=0.2)["person"]
    rec = tap(client, kiosk, person["ticket"], "in").json()["record"]
    assert rec["flag_codes"] == ["liveness"] and rec["liveness_score"] == 0.2
    day = client.get("/api/kiosk/me", headers=kh(kiosk["token"])).json()["now"][:10]
    exc = client.get(f"/api/timeguard/exceptions?start={day}&end={day}", headers=auth(admin_token)).json()["exceptions"]
    assert any(e["rule"] == "spoof_suspected" and e["severity"] == "high" for e in exc)

    liveness_mode("block")
    person = identify(client, kiosk, blocked_staff["email"], live=0.2)["person"]
    assert person["ticket"] is None and "photo or a screen" in person["message"]
    real = identify(client, kiosk, blocked_staff["email"], live=0.97)["person"]
    assert real["ticket"] and tap(client, kiosk, real["ticket"], "in").json()["record"]["liveness_score"] == 0.97

    items = client.get("/api/notifications/me?limit=50", headers=auth(admin_token)).json()["notifications"]
    assert any(n["title"].startswith("Face spoofing alert") for n in items)


def test_liveness_settings_are_validated(client, admin_token, alice_token):
    assert client.put("/api/face/settings", headers=auth(admin_token), json={"liveness_mode": "maybe"}).status_code == 422
    assert client.put("/api/face/settings", headers=auth(admin_token), json={"liveness_threshold": 1.5}).status_code == 422
    assert client.put("/api/face/settings", headers=auth(alice_token), json={"liveness_mode": "off"}).status_code == 403
    v = client.get("/api/face/settings", headers=auth(admin_token)).json()
    assert v["liveness"]["mode"] in ("off", "flag", "block") and 0.3 <= v["liveness"]["threshold"] <= 0.99


# ── HR-only portal: staff can't sign in, but the kiosk punches for them ──────

@pytest.mark.hr_only
def test_kiosk_works_in_the_hr_only_portal(client, admin_token, make_site, make_staff, make_kiosk):
    _pair_identify_punch(client, admin_token, make_site, make_staff, make_kiosk)
