"""Phase 11 C over HTTP: from the accepted offer to "ready to join".

    HR_API_URL=http://localhost:8031 FACE_STUB_URL=http://localhost:9031 pytest tests/test_preboarding_api.py
    HR_API_URL=http://localhost:8032 pytest -m hr_only tests/test_preboarding_api.py

Messaging is set to "test" for the run (links and codes are read from the message log);
the face stub decides what the face model "sees".
"""
import io
import os
import random
import uuid
from datetime import date, timedelta

import httpx
import pytest
from PIL import Image

from conftest import auth
from signing import SIG  # noqa: E402  28 O: a drawn signature

TAG = uuid.uuid4().hex[:6]
STUB = os.environ.get("FACE_STUB_URL", "http://localhost:9031")
PERSONAL = {"name_as_id": f"Kiran {TAG} Rao", "dob": "1996-02-11", "gender": "female", "marital": "married",
            "father_or_spouse": "Arun Rao", "address": "4 Station Road, Hadapsar", "city": "Pune", "state": "Maharashtra",
            "postal_code": "411028", "emergency_name": "Arun Rao", "emergency_relation": "Husband",
            "emergency_phone": "+919811112222"}


def jpeg(light=150):
    buf = io.BytesIO()
    Image.new("RGB", (640, 640), (light, light - 10, light - 20)).save(buf, "JPEG")
    return buf.getvalue()


def stub_sees(email=None, score=0.3):
    httpx.post(f"{STUB}/stub/identity", json={"email": email, "score": score, "liveness": None}, timeout=10)


@pytest.fixture
def hr(client, admin_token):
    h = auth(admin_token)
    before = client.get("/api/messaging/settings", headers=h).json()
    client.put("/api/messaging/settings", headers=h, json={"provider": "test"})
    sites = client.get("/api/locations", headers=h).json()
    site = (sites if isinstance(sites, list) else sites.get("locations", []))[0]
    yield {"h": h, "site": site}
    stub_sees(None)
    client.put("/api/messaging/settings", headers=h, json={"provider": before.get("provider", "test")})


def log(client, hr, cid, event):
    return client.get(f"/api/messaging/log?candidate_id={cid}&event={event}", headers=hr["h"]).json()


def accepted_joiner(client, hr):
    """A joiner who has accepted their offer (through the candidate's own link)."""
    body = {"name": f"Kiran {TAG} Rao", "phone": f"+9197{random.randint(10_000_000, 99_999_999)}",
            "location_id": hr["site"]["id"], "designation": "QC inspector", "pay_basis": "monthly",
            "monthly_salary": 24000, "joining_date": str(date.today() + timedelta(days=9))}
    c = client.post("/api/candidates", headers=hr["h"], json=body).json()
    o = client.post(f"/api/candidates/{c['id']}/offer", headers=hr["h"], json={}).json()
    token = client.post(f"/api/offers/{o['id']}/send", headers=hr["h"]).json()["link"].rsplit("/", 1)[1]
    client.post(f"/api/public/offer/{token}/otp")
    code = log(client, hr, c["id"], "candidate_otp")[0]["body"][:6]
    s = {"X-Link-Session": client.post(f"/api/public/offer/{token}/verify", json={"code": code}).json()["session"]}
    acc = client.post(f"/api/public/offer/{token}/accept", headers=s, json={"full_name": c["name"], "drawing": SIG})
    assert acc.status_code == 200 and acc.json()["preboarding_link_sent"], acc.text
    return c


def open_join(client, hr, c):
    link = log(client, hr, c["id"], "preboarding_link")[0]["body"].rsplit(" ", 1)[1]
    token = link.rsplit("/", 1)[1]
    pub = f"/api/public/join/{token}"
    assert client.get(pub).json()["first_name"] == "Kiran"
    assert client.get(f"{pub}/form").status_code == 401                       # the code first
    client.post(f"{pub}/otp")
    code = log(client, hr, c["id"], "candidate_otp")[0]["body"][:6]
    s = {"X-Link-Session": client.post(f"{pub}/verify", json={"code": code}).json()["session"]}
    return pub, s


def fill(client, pub, s):
    for key, data in (("personal", PERSONAL),
                      ("bank", {"holder": "Kiran Rao", "account_number": "50100123456789",
                                "account_number_again": "50100123456789", "ifsc": "HDFC0000123", "bank_name": "HDFC"}),
                      ("ids", {"pan": "ABCPR1234K", "aadhaar_last4": "4321", "uan": ""}),
                      ("nominees", {"nominees": [{"name": "Arun Rao", "relation": "Husband", "share": 100}]}),
                      ("consent", {"accepted": True, "whatsapp_opt_in": True})):
        r = client.put(f"{pub}/sections/{key}", headers=s, json={"data": data})
        assert r.status_code == 200, (key, r.text)
    for kind in ("photo", "pan_card", "aadhaar_masked"):
        r = client.post(f"{pub}/files", headers=s, data={"kind": kind}, files={"file": (f"{kind}.jpg", jpeg(), "image/jpeg")})
        assert r.status_code == 200, r.text
    stub_sees(f"nobody.{TAG}@x.test", 0.3)                                     # a new face
    for slot in (1, 2, 3):
        r = client.post(f"{pub}/files", headers=s, data={"kind": "face", "slot": str(slot)},
                        files={"file": ("f.jpg", jpeg(), "image/jpeg")})
        assert r.json()["file"]["check"]["ok"] is True, r.text


def test_the_candidate_fills_in_and_the_checks_say_what_is_wrong(client, hr):
    c = accepted_joiner(client, hr)
    pub, s = open_join(client, hr, c)
    form = client.get(f"{pub}/form", headers=s).json()
    assert form["region"] == "IN" and form["missing"] and "pan_card" in form["required_documents"]
    bad = client.put(f"{pub}/sections/personal", headers=s, json={"data": {**PERSONAL, "postal_code": "12", "dob": ""}})
    assert bad.status_code == 422 and {e["field"] for e in bad.json()["errors"]} >= {"postal_code", "dob"}
    bank = client.put(f"{pub}/sections/bank", headers=s, json={"data": {"holder": "K", "account_number": "123",
                                                                         "ifsc": "HDFC123"}})
    assert {e["field"] for e in bank.json()["errors"]} >= {"holder", "account_number", "ifsc"}
    nom = client.put(f"{pub}/sections/nominees", headers=s, json={"data": {"nominees": [
        {"name": "A Rao", "relation": "Son", "share": 50}, {"name": "B Rao", "relation": "Daughter", "share": "x"}]}})
    assert "nominees.1.share" in {e["field"] for e in nom.json()["errors"]}
    exe = client.post(f"{pub}/files", headers=s, data={"kind": "photo"}, files={"file": ("x.exe", b"MZ..", "application/x")})
    assert exe.status_code == 415
    stub_sees(None)                                                            # the model finds no face
    noface = client.post(f"{pub}/files", headers=s, data={"kind": "face", "slot": "1"},
                         files={"file": ("f.jpg", jpeg(), "image/jpeg")}).json()
    assert noface["file"]["check"]["ok"] is False and noface["file"]["check"]["reason"].startswith("No face")
    stub_sees("admin@company.com", 0.95)                                       # someone already here
    dup = client.post(f"{pub}/files", headers=s, data={"kind": "face", "slot": "1"},
                      files={"file": ("f.jpg", jpeg(), "image/jpeg")}).json()
    assert "already registered" in dup["file"]["check"]["reason"]
    dark = client.post(f"{pub}/files", headers=s, data={"kind": "face", "slot": "1"},
                       files={"file": ("f.jpg", jpeg(light=25), "image/jpeg")}).json()
    assert "too dark" in dark["file"]["check"]["reason"]
    assert client.post(f"{pub}/submit", headers=s).status_code == 409          # not finished


def test_from_submitted_to_ready(client, hr, alice_token):
    h = hr["h"]
    c = accepted_joiner(client, hr)
    pub, s = open_join(client, hr, c)
    fill(client, pub, s)
    sub = client.post(f"{pub}/submit", headers=s)
    assert sub.status_code == 200 and sub.json()["missing"] == []
    assert client.get(f"/api/candidates/{c['id']}/preboarding", headers=auth(alice_token)).status_code == 403
    view = client.get(f"/api/candidates/{c['id']}/preboarding", headers=h).json()
    assert view["status"] == "preboarding" and view["data"]["bank"]["account_number"].endswith("6789")
    assert "•" in view["data"]["bank"]["account_number"] and "•" in view["data"]["ids"]["pan"]      # masked for HR
    face = next(f for f in view["files"] if f["kind"] == "face")
    assert client.get(f"/api/candidates/{c['id']}/files/{face['id']}", headers=h).content[:2] == b"\xff\xd8"

    assert client.post(f"/api/candidates/{c['id']}/preboarding/sections/bank/return", headers=h,
                       json={"note": " "}).status_code == 422
    client.post(f"/api/candidates/{c['id']}/preboarding/sections/bank/return", headers=h,
                json={"note": "Upload a cancelled cheque"})
    assert "cancelled cheque" in log(client, hr, c["id"], "preboarding_fix")[0]["body"]
    mine = client.get(f"{pub}/form", headers=s).json()
    assert mine["sections"]["bank"]["status"] == "returned" and mine["sections"]["bank"]["note"] == "Upload a cancelled cheque"
    assert client.put(f"{pub}/sections/personal", headers=s, json={"data": PERSONAL}).status_code == 409   # with HR
    client.put(f"{pub}/sections/bank", headers=s, json={"data": {"holder": "Kiran Rao", "account_number": "50100123456789",
                                                                   "account_number_again": "50100123456789",
                                                                   "ifsc": "HDFC0000123"}})
    client.post(f"{pub}/submit", headers=s)
    for key in view["sections"]:
        r = client.post(f"/api/candidates/{c['id']}/preboarding/sections/{key}/verify", headers=h)
        assert r.status_code == 200, (key, r.text)
    assert client.put(f"/api/candidates/{c['id']}/bgv", headers=h, json={"status": "discrepancy"}).status_code == 422
    r = client.put(f"/api/candidates/{c['id']}/bgv", headers=h, json={"status": "clear", "note": "Police + previous employer"})
    assert r.json()["readiness"]["bgv"] and not r.json()["readiness"]["ready"]
    a = client.post(f"/api/candidates/{c['id']}/appointment", headers=h)
    assert a.status_code == 201 and a.json()["kind"] == "appointment"
    assert client.post(f"/api/candidates/{c['id']}/appointment/countersign", headers=h).status_code == 409   # not signed yet
    letter = client.get(f"{pub}/appointment", headers=s)
    if letter.status_code == 401:                                              # the new link needs its own code
        pub, s = open_join(client, hr, c)
        letter = client.get(f"{pub}/appointment", headers=s)
    assert letter.status_code == 200 and letter.json()["pages"] >= 1 and "html" not in letter.json()   # 28 O
    assert client.post(f"{pub}/appointment/accept", headers=s, json={"full_name": "Kiran", "drawing": SIG}).status_code == 422
    assert client.post(f"{pub}/appointment/accept", headers=s, json={"full_name": c["name"], "drawing": SIG}).status_code == 200
    done = client.post(f"/api/candidates/{c['id']}/appointment/countersign", headers=h).json()
    assert done["readiness"]["ready"] and done["status"] == "ready"
    assert client.get(f"/api/candidates/{c['id']}", headers=h).json()["status"] == "ready"
    j = client.get(f"/api/journeys?q={TAG}&status=all", headers=h).json()
    assert any(x["candidate_id"] == c["id"] for x in j)                         # the onboarding journey started


@pytest.mark.hr_only
def test_preboarding_in_the_hr_only_portal(client, admin_token):
    assert client.get("/api/preboarding/settings", headers=auth(admin_token)).status_code == 200
    assert client.get("/api/public/join/not-a-real-token").status_code == 404
