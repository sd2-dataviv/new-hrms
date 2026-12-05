"""Phase 14 A over HTTP: a claim with a receipt → the manager (from the Inbox) → HR cuts a line and
approves → "to pay"; who sees what; a trip with an advance set against its claim; the policy.

    HR_API_URL=http://localhost:8031 pytest tests/test_expenses_api.py
    HR_API_URL=http://localhost:8032 pytest -m hr_only tests/test_expenses_api.py
"""
import uuid
from datetime import date, timedelta

import pytest

from conftest import auth, do_login

JPG = b"\xff\xd8\xff\xe0" + b"0" * 300
YESTERDAY = str(date.today() - timedelta(days=1))


@pytest.fixture
def people(client, admin_token):
    made = []

    def make(role="employee", manager_id=None):
        tag = uuid.uuid4().hex[:8]
        body = {"name": f"XP {role.title()} {tag}", "email": f"xp.{tag}@company.com", "password": "Welcome@123",
                "role": role, "designation": "QA", "reporting_manager_id": manager_id, "monthly_salary": 30000}
        r = client.post("/api/employees", headers=auth(admin_token), json=body)
        assert r.status_code == 201, r.text
        p = r.json()
        made.append(p["id"])
        p["token"] = do_login(client, (body["email"], body["password"]))["access_token"]
        return p
    yield make
    for eid in reversed(made):
        client.put(f"/api/employees/{eid}", headers=auth(admin_token), json={"is_active": False})


def test_a_claim_from_the_phone_to_payroll(client, admin_token, people):
    h = auth(admin_token)
    boss = people("manager")
    worker = people(manager_id=boss["id"])
    outsider = people()
    w = auth(worker["token"])

    assert client.get("/api/expenses/meta", headers=w).json()["categories"]["mileage"]
    pol = client.get("/api/expenses/my-policy", headers=w).json()
    assert pol["receipt_above"] > 0 and "food" in pol["categories"]

    c = client.post("/api/expenses/claims", headers=w, json={"title": "Site visit"}).json()
    bad = client.post(f"/api/expenses/claims/{c['id']}/lines", headers=w,
                      json={"date": str(date.today() + timedelta(days=2)), "category": "food", "description": "Lunch",
                            "amount": 100})
    assert bad.status_code == 422 and bad.json()["errors"][0]["field"] == "date"
    r = client.post(f"/api/expenses/claims/{c['id']}/lines", headers=w,
                    json={"date": YESTERDAY, "category": "food", "description": "Team lunch", "merchant": "Cafe",
                          "amount": 1500})
    assert r.status_code == 201, r.text
    line = r.json()["line"]
    assert {f["code"] for f in r.json()["claim"]["flags"]} >= {"over_limit", "no_receipt"}
    km = client.post(f"/api/expenses/claims/{c['id']}/lines", headers=w,
                     json={"date": YESTERDAY, "category": "mileage", "description": "Bike to site", "km": 10,
                           "vehicle": "two_wheeler"}).json()["line"]
    assert km["amount"] == round(10 * pol["km_rates"]["two_wheeler"], 2)

    up = client.post(f"/api/expenses/claims/{c['id']}/lines/{line['id']}/receipt", headers=w,
                     files={"file": ("bill.jpg", JPG, "image/jpeg")})
    assert up.status_code == 200, up.text
    assert client.post(f"/api/expenses/claims/{c['id']}/lines/{line['id']}/receipt", headers=w,
                       files={"file": ("x.exe", b"MZ\x90", "application/octet-stream")}).status_code == 415
    got = client.get(f"/api/expenses/lines/{line['id']}/receipt", headers=w)
    assert got.status_code == 200 and got.content == JPG

    # a draft is the person's own: no one else sees it yet
    assert client.get(f"/api/expenses/claims/{c['id']}", headers=auth(boss["token"])).status_code == 404
    s = client.post(f"/api/expenses/claims/{c['id']}/submit", headers=w)
    assert s.status_code == 200 and s.json()["status"] == "submitted"
    assert client.post(f"/api/expenses/claims/{c['id']}/lines", headers=w,
                       json={"date": YESTERDAY, "category": "food", "description": "x", "amount": 5}).status_code == 409
    assert client.get(f"/api/expenses/claims/{c['id']}", headers=auth(outsider["token"])).status_code == 404
    assert client.get(f"/api/expenses/lines/{line['id']}/receipt", headers=auth(outsider["token"])).status_code == 404
    assert client.get("/api/expenses/claims?scope=all", headers=w).status_code == 403
    assert client.post(f"/api/expenses/claims/{c['id']}/hr/approve", headers=w, json={}).status_code == 403

    item = next(i for i in client.get("/api/inbox", headers=auth(boss["token"])).json()["items"]
                if i["kind"] == "expense" and i["id"] == c["id"])
    approve = next(a for a in item["actions"] if a["action"] == "approve")
    assert client.post(approve["path"], headers=auth(boss["token"]), json={}).status_code == 200
    assert any(x["id"] == c["id"] for x in client.get("/api/expenses/claims?scope=team", headers=auth(boss["token"])).json())

    cut = client.post(f"/api/expenses/claims/{c['id']}/hr/approve", headers=h,
                      json={"lines": [{"line_id": line["id"], "approved_amount": 1000}]})
    assert cut.status_code == 422 and cut.json()["errors"][0]["field"] == "lines.0.note"
    ok = client.post(f"/api/expenses/claims/{c['id']}/hr/approve", headers=h,
                     json={"lines": [{"line_id": line["id"], "approved_amount": 1000, "note": "Food limit"}]})
    assert ok.status_code == 200, ok.text
    v = ok.json()
    assert v["status"] == "approved" and v["approved_total"] == round(1000 + km["amount"], 2) == v["payable"]
    to_pay = client.get("/api/expenses/claims?scope=all&status=approved", headers=h).json()
    assert any(x["id"] == c["id"] for x in to_pay)
    rep = client.get(f"/api/expenses/report?start={YESTERDAY}&end={date.today()}&by=person", headers=h).json()
    assert any(r["key"] == worker["id"] and r["total"] == v["approved_total"] for r in rep["rows"])


def test_sent_back_then_sent_again(client, admin_token, people):
    boss = people("manager")
    worker = people(manager_id=boss["id"])
    w, b = auth(worker["token"]), auth(boss["token"])
    c = client.post("/api/expenses/claims", headers=w, json={"title": "Auto fares"}).json()
    client.post(f"/api/expenses/claims/{c['id']}/lines", headers=w,
                json={"date": YESTERDAY, "category": "local_conveyance", "description": "Auto", "amount": 120})
    client.post(f"/api/expenses/claims/{c['id']}/submit", headers=w)
    no_note = client.post(f"/api/expenses/claims/{c['id']}/manager/reject", headers=b, json={})
    assert no_note.status_code == 422 and no_note.json()["errors"][0]["field"] == "note"
    assert client.post(f"/api/expenses/claims/{c['id']}/manager/reject", headers=b,
                       json={"note": "Which site?"}).json()["status"] == "rejected"
    assert client.post(f"/api/expenses/claims/{c['id']}/reopen", headers=w).json()["status"] == "draft"
    assert client.post(f"/api/expenses/claims/{c['id']}/cancel", headers=w).json()["status"] == "cancelled"


def test_a_trip_with_an_advance(client, admin_token, people):
    h = auth(admin_token)
    boss = people("manager")
    worker = people(manager_id=boss["id"])
    w, b = auth(worker["token"]), auth(boss["token"])
    start = date.today() - timedelta(days=3)
    bad = client.post("/api/expenses/travel", headers=w, json={
        "from_place": "Pune", "to_place": "Delhi", "start_date": str(start), "end_date": str(start - timedelta(days=1)),
        "purpose": "Expo", "mode": "train", "estimated_cost": 5000, "advance_amount": 2000})
    assert bad.status_code == 422 and bad.json()["errors"][0]["field"] == "end_date"
    t = client.post("/api/expenses/travel", headers=w, json={
        "from_place": "Pune", "to_place": "Delhi", "start_date": str(start), "end_date": str(start + timedelta(days=1)),
        "purpose": "Expo", "mode": "train", "estimated_cost": 5000, "advance_amount": 2000}).json()
    assert t["status"] == "submitted"
    assert client.post(f"/api/expenses/travel/{t['id']}/hr/approve", headers=h, json={}).status_code == 409
    assert client.post(f"/api/expenses/travel/{t['id']}/manager/approve", headers=b, json={}).json()["status"] == "pending_hr"
    assert client.post(f"/api/expenses/travel/{t['id']}/hr/approve", headers=h, json={}).json()["status"] == "approved"
    assert client.post(f"/api/expenses/travel/{t['id']}/advance-paid", headers=w, json={"amount": 2000}).status_code == 403
    paid = client.post(f"/api/expenses/travel/{t['id']}/advance-paid", headers=h, json={"amount": 2000}).json()
    assert paid["advance_paid"] == 2000 and paid["advance_open"] == 2000

    c = client.post("/api/expenses/claims", headers=w, json={"title": "Delhi", "trip_id": t["id"]}).json()
    client.post(f"/api/expenses/claims/{c['id']}/lines", headers=w,
                json={"date": str(start), "category": "travel", "description": "Train", "amount": 450})
    client.post(f"/api/expenses/claims/{c['id']}/submit", headers=w)
    client.post(f"/api/expenses/claims/{c['id']}/manager/approve", headers=b, json={})
    v = client.post(f"/api/expenses/claims/{c['id']}/hr/approve", headers=h, json={}).json()
    assert (v["advance_offset"], v["payable"], v["status"]) == (450, 0, "paid")
    trip = client.get(f"/api/expenses/travel/{t['id']}", headers=w).json()
    assert trip["advance_open"] == 1550 and trip["can"]["settle"] is False
    rec = client.post(f"/api/expenses/travel/{t['id']}/recover", headers=h)
    assert rec.status_code == 200 and rec.json()["recovered_in_payroll"] == 1550 and rec.json()["status"] == "closed"


def test_the_policy_is_hr_only(client, admin_token, alice_token):
    h = auth(admin_token)
    assert client.get("/api/expenses/policy", headers=auth(alice_token)).status_code == 403
    p = client.get("/api/expenses/policy", headers=h).json()
    bad = client.put("/api/expenses/policy", headers=h, json={"categories": {"food": {"mode": "never"}}})
    assert bad.status_code == 422
    keep = p["categories"]["medical"]["limit_per_claim"]
    r = client.put("/api/expenses/policy", headers=h, json={"categories": {"medical": {"limit_per_claim": 2500}}})
    assert r.status_code == 200 and r.json()["categories"]["medical"]["limit_per_claim"] == 2500
    client.put("/api/expenses/policy", headers=h, json={"categories": {"medical": {"limit_per_claim": keep}}})


@pytest.mark.hr_only
def test_expenses_in_the_hr_only_portal(client, admin_token):
    assert client.get("/api/expenses/claims?scope=all", headers=auth(admin_token)).status_code == 200
    assert client.get("/api/expenses/policy", headers=auth(admin_token)).status_code == 200
