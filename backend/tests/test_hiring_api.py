"""Phase 11 D over HTTP: the code series, Hire now (from a joiner made ready through the
real pre-boarding flow), the login sheet once, postpone, and the leave-reject reason.

    HR_API_URL=http://localhost:8041 FACE_STUB_URL=http://localhost:9041 pytest tests/test_hiring_api.py
"""
import random
from datetime import date, timedelta

import pytest

from conftest import auth
from test_preboarding_api import TAG, accepted_joiner, fill, hr, open_join  # noqa: F401  (hr is a fixture)
from signing import SIG  # noqa: E402  28 O: a drawn signature

PREFIX = f"T{TAG[:5].upper()}"


def ready_joiner(client, hr):
    h = hr["h"]
    c = accepted_joiner(client, hr)
    pub, s = open_join(client, hr, c)
    fill(client, pub, s)
    assert client.post(f"{pub}/submit", headers=s).status_code == 200
    view = client.get(f"/api/candidates/{c['id']}/preboarding", headers=h).json()
    for key in view["sections"]:
        assert client.post(f"/api/candidates/{c['id']}/preboarding/sections/{key}/verify", headers=h).status_code == 200
    client.put(f"/api/candidates/{c['id']}/bgv", headers=h, json={"status": "clear", "note": "Police check"})
    client.post(f"/api/candidates/{c['id']}/appointment", headers=h)
    letter = client.get(f"{pub}/appointment", headers=s)
    if letter.status_code == 401:
        pub, s = open_join(client, hr, c)
    assert client.post(f"{pub}/appointment/accept", headers=s, json={"full_name": c["name"], "drawing": SIG}).status_code == 200
    done = client.post(f"/api/candidates/{c['id']}/appointment/countersign", headers=h).json()
    assert done["status"] == "ready", done
    return c


@pytest.fixture
def series(client, hr):
    h = hr["h"]
    ent_id = hr["site"].get("entity_id")
    if ent_id is None:
        ent_id = next(e["id"] for e in client.get("/api/org/entities", headers=h).json() if e.get("is_default"))
    before = next((s for s in client.get("/api/hiring/code-series", headers=h).json() if s["entity_id"] == ent_id), None)
    yield ent_id
    if before and before.get("set"):
        client.put(f"/api/hiring/code-series/{ent_id}", headers=h, json={
            "prefix": before["prefix"], "with_year": before["with_year"], "digits": before["digits"],
            "is_active": before["is_active"], "next_seq": before["next_seq"]})
    else:
        client.put(f"/api/hiring/code-series/{ent_id}", headers=h, json={"prefix": PREFIX, "is_active": False})


def test_code_series_is_hr_only_and_checked(client, hr, series, alice_token):
    h = hr["h"]
    assert client.get("/api/hiring/code-series", headers=auth(alice_token)).status_code == 403
    bad = client.put(f"/api/hiring/code-series/{series}", headers=h, json={"prefix": "P-N!"})
    assert bad.status_code == 422 and bad.json()["errors"][0]["field"] == "prefix"
    r = client.put(f"/api/hiring/code-series/{series}", headers=h, json={"prefix": PREFIX.lower(), "digits": 4, "next_seq": 1})
    assert r.status_code == 200 and r.json()["next_code"] == f"{PREFIX}-{date.today().year}-0001"
    assert client.put("/api/hiring/code-series/999999", headers=h, json={"prefix": "ZZ"}).status_code == 404


def test_hire_now_from_a_ready_joiner(client, hr, series, alice_token):
    h = hr["h"]
    client.put(f"/api/hiring/code-series/{series}", headers=h, json={"prefix": PREFIX, "digits": 4, "next_seq": 1})
    c = ready_joiner(client, hr)
    assert client.post(f"/api/candidates/{c['id']}/hire", headers=auth(alice_token)).status_code == 403
    k = client.get(f"/api/candidates/{c['id']}/hire-check", headers=h).json()
    assert k["can_hire"] and k["code"].startswith(f"{PREFIX}-") and k["problems"] == []
    r = client.post(f"/api/candidates/{c['id']}/hire", headers=h)
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["employee_code"] == k["code"] and out["joining_date"] == date.today().isoformat()   # moved to today
    emp = client.get(f"/api/employees/{out['employee_id']}", headers=h).json()
    assert emp["employee_code"] == out["employee_code"] and emp["join_date"].startswith(date.today().isoformat())
    assert client.get(f"/api/candidates/{c['id']}", headers=h).json()["status"] == "hired"
    assert client.post(f"/api/candidates/{c['id']}/hire", headers=h).status_code == 409             # once
    sheet = client.get(f"/api/imports/batches/{out['batch_id']}/credentials.xlsx", headers=h)
    assert sheet.status_code == 200 and sheet.content[:2] == b"PK"
    assert client.get(f"/api/imports/batches/{out['batch_id']}/credentials.xlsx", headers=h).status_code == 410
    j = client.get(f"/api/journeys/{out['journey_id']}", headers=h).json()
    assert j["employee"]["id"] == out["employee_id"]
    nxt = client.get("/api/hiring/code-series", headers=h).json()
    assert next(s for s in nxt if s["entity_id"] == series)["next_code"] != out["employee_code"]


def test_postpone_is_checked(client, hr, series):
    h = hr["h"]
    c = accepted_joiner(client, hr)
    url = f"/api/candidates/{c['id']}/postpone"
    assert client.post(url, headers=h, json={"joining_date": str(date.today() - timedelta(days=1)),
                                             "reason": "x"}).status_code == 422
    r = client.post(url, headers=h, json={"joining_date": str(date.today() + timedelta(days=20)), "reason": " "})
    assert r.status_code == 422 and r.json()["errors"][0]["field"] == "reason"
    ok = client.post(url, headers=h, json={"joining_date": str(date.today() + timedelta(days=20)), "reason": "Notice period"})
    assert ok.status_code == 200 and ok.json()["joining_date"] == str(date.today() + timedelta(days=20))
    assert client.get(f"/api/candidates/{c['id']}/hire-check", headers=h).json()["can_hire"] is False   # not ready


def test_a_rejected_leave_carries_the_reason(client, admin_token, alice_token):
    day = date.today() + timedelta(days=random.randint(40, 300))       # a run on the same day picks another
    while day.weekday() == 6:
        day += timedelta(days=1)
    req = client.post("/api/leaves/request", headers=auth(alice_token), json={
        "leave_type": "casual", "start_date": str(day), "end_date": str(day), "reason": f"Family function {TAG}"})
    assert req.status_code in (200, 201), req.text
    lid = req.json()["id"]
    r = client.put(f"/api/leaves/{lid}/reject", headers=auth(admin_token), json={"note": "Audit week: everyone is needed"})
    assert r.status_code == 200 and r.json()["decision_note"] == "Audit week: everyone is needed"
    me = client.get("/api/auth/me", headers=auth(alice_token)).json()
    mine = client.get(f"/api/leaves/history/{me['id']}", headers=auth(alice_token)).json()
    assert next(x for x in mine if x["id"] == lid)["decision_note"] == "Audit week: everyone is needed"
    notes = client.get("/api/notifications/me", headers=auth(alice_token)).json()
    items = notes["notifications"] if isinstance(notes, dict) else notes
    assert any("Audit week" in (n.get("message") or "") for n in items)
