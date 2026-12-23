"""Phase 7 B over HTTP, in test mode only (nothing leaves the server):
consent, the settings, a test message, and decisions recorded as messages.

    HR_API_URL=http://localhost:8031 pytest tests/test_messaging_api.py
    HR_API_URL=http://localhost:8032 pytest -m hr_only tests/test_messaging_api.py
"""
import uuid
from datetime import date, timedelta

import pytest

from conftest import auth, do_login, use_test_messaging


@pytest.fixture(scope="module")
def staff(client, admin_token):
    h = auth(admin_token)
    # Always test mode here: a real provider must never be called from the tests (roadmap 57: the root sets it)
    use_test_messaging(client, channel="whatsapp")
    tag = uuid.uuid4().hex[:6]
    made = []
    for name, lang in (("Kavya", "hi"), ("Nasser", "ar")):
        r = client.post("/api/employees", headers=h, json={
            "name": f"{name} {tag}", "email": f"{name.lower()}.{tag}@company.com", "password": "Welcome@123",
            "role": "employee", "designation": "Operator", "phone": "+919800000000" if lang == "hi" else "0501234567"})
        assert r.status_code == 201, r.text
        tok = auth(do_login(client, (r.json()["email"], "Welcome@123"))["access_token"])
        client.put(f"/api/employees/{r.json()['id']}", headers=tok, json={"language": lang})
        made.append({**r.json(), "token": tok})
    yield {"h": h, "people": made}
    for p in made:
        client.put(f"/api/employees/{p['id']}", headers=h, json={"is_active": False})


def _log_for(client, h, emp_id):
    return [m for m in client.get("/api/messaging/log", headers=h).json() if m["employee_id"] == emp_id]


def test_settings_and_a_test_message(client, staff):
    h = staff["h"]
    cfg = client.get("/api/messaging/settings", headers=h).json()
    assert cfg["provider"] == "test" and "payslip_ready" in cfg["event_labels"] and cfg["has_meta_token"] in (True, False)
    assert client.put("/api/messaging/settings", headers=h, json={"events": {"nonsense": True}}).status_code == 422
    assert client.put("/api/messaging/settings", headers=h, json={"provider": "off"}).status_code == 403   # the root's
    assert "twilio" not in cfg and cfg["managed"]
    kavya = staff["people"][0]
    r = client.post("/api/messaging/test", headers=h, json={"employee_id": kavya["id"]})
    assert r.status_code == 200 and r.json()["status"] == "test", r.text
    assert r.json()["to"].endswith("0000") and "•" in r.json()["to"]          # masked
    assert "टेस्ट" in r.json()["body"]                                          # in her language


def test_consent_decides_who_gets_a_decision(client, staff):
    h = staff["h"]
    kavya, nasser = staff["people"]
    # Kavya says yes; Nasser doesn't
    r = client.put(f"/api/employees/{kavya['id']}", headers=kavya["token"], json={"whatsapp_opt_in": True})
    assert r.status_code == 200 and r.json()["whatsapp_opt_in"] is True
    assert client.get("/api/auth/me", headers=kavya["token"]).json()["whatsapp_opt_in"] is True
    day = (date.today() + timedelta(days=2 + uuid.uuid4().int % 25)).isoformat()
    for p in (kavya, nasser):
        ot = client.post("/api/overtime", headers=h, json={"employee_id": p["id"], "date": day, "hours": 2, "reason": "Dispatch"})
        assert ot.status_code == 201, ot.text
    got = [m for m in _log_for(client, h, kavya["id"]) if m["event"] == "overtime_approved"]
    assert got and got[0]["language"] == "hi" and got[0]["status"] == "test" and "2 घंटे" in got[0]["body"]
    assert not [m for m in _log_for(client, h, nasser["id"]) if m["event"] != "test"]


def test_employees_cannot_see_or_change_messaging(client, alice_token):
    t = auth(alice_token)
    assert client.get("/api/messaging/settings", headers=t).status_code == 403
    assert client.get("/api/messaging/log", headers=t).status_code == 403
    assert client.put("/api/messaging/settings", headers=t, json={"provider": "off"}).status_code == 403


@pytest.mark.hr_only
def test_messaging_in_the_hr_only_portal(client, admin_token):
    assert client.get("/api/messaging/settings", headers=auth(admin_token)).status_code == 200
