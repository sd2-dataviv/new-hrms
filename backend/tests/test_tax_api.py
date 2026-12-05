"""Phase 14 E over HTTP: the person's declaration (regime lock, rent PAN rule), proofs and HR's review,
who sees what, the settings and rules, and the year-end downloads.

    HR_API_URL=http://localhost:8031 pytest tests/test_tax_api.py
    HR_API_URL=http://localhost:8032 pytest -m hr_only tests/test_tax_api.py
"""
import uuid

import pytest

from conftest import auth, do_login

JPG = b"\xff\xd8\xff\xe0" + b"7" * 200


@pytest.fixture
def person(client, admin_token):
    made = []

    def make(role="employee"):
        tag = uuid.uuid4().hex[:8]
        body = {"name": f"TX {tag}", "email": f"tx.{tag}@company.com", "password": "Welcome@123", "role": role,
                "designation": "QA", "monthly_salary": 60000}
        r = client.post("/api/employees", headers=auth(admin_token), json=body)
        assert r.status_code == 201, r.text
        p = r.json()
        made.append(p["id"])
        p["token"] = do_login(client, (body["email"], body["password"]))["access_token"]
        return p
    yield make
    for eid in reversed(made):
        client.put(f"/api/employees/{eid}", headers=auth(admin_token), json={"is_active": False})


def test_a_declaration_with_a_proof_checked_by_hr(client, admin_token, person):
    h = auth(admin_token)
    p = person()
    w = auth(p["token"])
    me = client.get("/api/tax/me", headers=w).json()
    assert me["applies"] is True and me["regime"] == "new" and me["computation"]["better"] in ("new", "old")
    fy = me["fy"]
    assert me["limits"]["80c"] == 150000 and me["dates"]["proof_end"].startswith(str(int(fy[:4]) + 1))

    r = client.put(f"/api/tax/me?fy={fy}", headers=w, json={"items": {"80c_ppf": 50000}})
    assert r.status_code == 200 and r.json()["items"] == {"80c_ppf": 50000}
    if r.json()["regime_locked"]:                                  # past 30 Apr: HR unlocks for one change
        bad = client.put(f"/api/tax/me?fy={fy}", headers=w, json={"regime": "old"})
        assert bad.status_code == 422 and bad.json()["errors"][0]["field"] == "regime"
        assert client.post(f"/api/tax/declarations/{r.json()['id']}/unlock", headers=w).status_code == 403
        assert client.post(f"/api/tax/declarations/{r.json()['id']}/unlock", headers=h).json()["regime_unlocked"]
    nopan = client.put(f"/api/tax/me?fy={fy}", headers=w, json={
        "regime": "old", "rent": {"monthly": 30000, "months": 12, "metro": True, "landlord_name": "R. Shah"}})
    assert nopan.status_code == 422 and nopan.json()["errors"][0]["field"] == "rent.landlord_pan"
    ok = client.put(f"/api/tax/me?fy={fy}", headers=w, json={
        "regime": "old", "rent": {"monthly": 30000, "months": 12, "metro": True, "landlord_name": "R. Shah",
                                  "landlord_pan": "abcde1234f"}})
    assert ok.status_code == 200, ok.text
    v = ok.json()
    assert v["regime"] == "old" and v["rent"]["landlord_pan"] == "ABCDE1234F"
    codes = {line["code"] for line in v["computation"]["regimes"]["old"]["lines"]}
    assert {"hra", "80c"} <= codes

    up = client.post(f"/api/tax/me/proofs?fy={fy}", headers=w, data={"item": "80c_ppf", "amount": "50000"},
                     files={"file": ("ppf.jpg", JPG, "image/jpeg")})
    assert up.status_code == 201, up.text
    proof = up.json()["proof"]
    assert client.post(f"/api/tax/me/proofs?fy={fy}", headers=w, data={"item": "80c_ppf", "amount": "5"},
                       files={"file": ("a.txt", b"hello", "text/plain")}).status_code == 415
    assert client.get(f"/api/tax/proofs/{proof['id']}/file", headers=w).content == JPG
    other = person()
    assert client.get(f"/api/tax/proofs/{proof['id']}/file", headers=auth(other["token"])).status_code == 404
    assert client.post(f"/api/tax/me/submit?fy={fy}", headers=w).json()["status"] == "submitted"

    assert client.get(f"/api/tax/declarations?fy={fy}", headers=w).status_code == 403
    rows = client.get(f"/api/tax/declarations?fy={fy}", headers=h).json()["rows"]
    row = next(x for x in rows if x["employee"]["id"] == p["id"])
    assert row["proofs_pending"] == 1 and row["regime"] == "old"
    part = client.post(f"/api/tax/proofs/{proof['id']}/review", headers=h, json={"status": "accepted", "accepted_amount": 40000})
    assert part.status_code == 422 and part.json()["errors"][0]["field"] == "note"
    done = client.post(f"/api/tax/proofs/{proof['id']}/review", headers=h,
                       json={"status": "accepted", "accepted_amount": 40000, "note": "One receipt is from last year"})
    assert done.status_code == 200 and done.json()["proofs"][0]["accepted_amount"] == 40000
    assert client.delete(f"/api/tax/me/proofs/{proof['id']}", headers=w).status_code == 409

    pdf = client.get(f"/api/tax/me/statement.pdf?fy={fy}", headers=w)
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")
    assert client.get(f"/api/tax/statement/{p['id']}.pdf?fy={fy}", headers=h).content.startswith(b"%PDF")
    csv = client.get(f"/api/tax/24q.csv?fy={fy}&quarter=1", headers=h)
    assert csv.status_code == 200 and csv.text.startswith("Employee code,Name,PAN")


def test_settings_and_rules_are_hr_only(client, admin_token, alice_token):
    h = auth(admin_token)
    assert client.get("/api/tax/settings", headers=auth(alice_token)).status_code == 403
    cur = client.get("/api/tax/settings", headers=h).json()
    bad = client.put("/api/tax/settings", headers=h, json={"proof_end": "02-31"})
    assert bad.status_code == 422 and bad.json()["errors"][0]["field"] == "proof_end"
    r = client.put("/api/tax/settings", headers=h, json={"proof_end": "02-20"})
    assert r.status_code == 200 and r.json()["proof_end"] == "02-20"
    client.put("/api/tax/settings", headers=h, json=cur)
    rules = client.get("/api/tax/rules", headers=h).json()
    assert rules["limits"]["80c"] == 150000 and rules["new"]["slabs"]
    bad = client.put(f"/api/tax/rules?fy={rules['fy']}", headers=h, json={"limits": {"80c": -1}})
    assert bad.status_code == 422 and bad.json()["errors"][0]["field"] == "limits.80c"
    assert client.put("/api/tax/rules", headers=auth(alice_token), json={}).status_code == 403


@pytest.mark.hr_only
def test_tax_in_the_hr_only_portal(client, admin_token):
    assert client.get("/api/tax/declarations", headers=auth(admin_token)).status_code == 200
    assert client.get("/api/tax/rules", headers=auth(admin_token)).status_code == 200
