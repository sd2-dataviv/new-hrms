"""Phase 13 over HTTP: resign → acknowledge → approve → clearance (a charge) → F&F → letters →
interview → access off → alumni login (payslips and letters only).

    HR_API_URL=http://localhost:8031 pytest tests/test_exits_api.py
    HR_API_URL=http://localhost:8032 pytest -m hr_only tests/test_exits_api.py
"""
import uuid
from datetime import date, timedelta

import httpx
import pytest

from conftest import BASE_URL, auth, do_login

TAG = uuid.uuid4().hex[:6]


@pytest.fixture
def people(client, admin_token):
    made = []

    def make(role="employee", manager_id=None):
        tag = uuid.uuid4().hex[:8]
        body = {"name": f"EX {role.title()} {tag}", "email": f"ex.{tag}@company.com", "password": "Welcome@123",
                "role": role, "designation": "QA", "reporting_manager_id": manager_id, "monthly_salary": 30000}
        r = client.post("/api/employees", headers=auth(admin_token), json=body)
        assert r.status_code == 201, r.text
        p = r.json()
        made.append(p["id"])
        p["creds"] = (body["email"], body["password"])
        p["token"] = do_login(client, p["creds"])["access_token"]
        return p
    yield make
    for eid in reversed(made):
        client.put(f"/api/employees/{eid}", headers=auth(admin_token), json={"is_active": False})


def test_a_resignation_from_start_to_alumni(client, admin_token, people):
    h = auth(admin_token)
    boss = people("manager")
    worker = people(manager_id=boss["id"])
    outsider = people()
    w = auth(worker["token"])

    me = client.get("/api/exits/me", headers=w).json()
    assert me["exit"] is None and me["notice_days"] >= 1
    earliest = date.fromisoformat(me["earliest_last_day"])
    bad = client.post("/api/exits/resign", headers=w, json={"requested_last_day": str(date.today() - timedelta(days=2))})
    assert bad.status_code == 422 and bad.json()["errors"][0]["field"] == "requested_last_day"
    r = client.post("/api/exits/resign", headers=w, json={"reason_code": "better_pay", "reason": f"Offer {TAG}",
                                                          "requested_last_day": str(date.today() + timedelta(days=5))})
    assert r.status_code == 201, r.text
    ex = r.json()
    assert client.post("/api/exits/resign", headers=w, json={}).status_code == 409
    assert client.get(f"/api/exits/{ex['id']}", headers=auth(outsider["token"])).status_code == 404

    item = next(i for i in client.get("/api/inbox", headers=auth(boss["token"])).json()["items"]
                if i["kind"] == "exit" and i["id"] == ex["id"])
    assert item["actions"][0]["label"] == "Acknowledge"
    assert client.post(item["actions"][0]["path"], headers=auth(boss["token"]), json={"note": "Tried to retain"}).status_code == 200
    assert client.post(f"/api/exits/{ex['id']}/approve", headers=auth(boss["token"]),
                       json={"last_day": str(earliest)}).status_code == 403             # HR approves
    short = date.today() + timedelta(days=5)
    no_choice = client.post(f"/api/exits/{ex['id']}/approve", headers=h, json={"last_day": str(short)})
    assert no_choice.status_code == 422 and no_choice.json()["errors"][0]["field"] == "shortfall"
    ok = client.post(f"/api/exits/{ex['id']}/approve", headers=h, json={"last_day": str(short), "shortfall": "recovered"})
    assert ok.status_code == 200 and ok.json()["status"] == "approved" and ok.json()["shortfall_days"] > 0
    assert client.get(f"/api/employees/{worker['id']}", headers=h).json().get("employment_status", "notice") == "notice"
    assert client.post(f"/api/exits/{ex['id']}/withdraw", headers=w, json={}).status_code == 409

    # clearance: a charge on the Stores step
    j = client.get(f"/api/journeys/{ok.json()['journey_id']}", headers=h).json()
    stores = next(t for t in j["tasks"] if t["owner"] == "stores")
    d = client.post(f"/api/journeys/tasks/{stores['id']}/done", headers=h,
                    json={"values": {"charge": "800", "charge_label": "Helmet not returned"}})
    assert d.status_code == 200 and d.json()["evidence"]["charge"]["amount"] == 800
    open_ = client.post(f"/api/exits/{ex['id']}/settlement", headers=h, json={})
    assert open_.status_code == 409 and "Clearance is not finished" in open_.json()["detail"]
    s = client.post(f"/api/exits/{ex['id']}/settlement", headers=h, json={"override": "IT finishes later"})
    assert s.status_code == 201, s.text
    labels = {i["label"]: i["amount"] for i in s.json()["items"]}
    assert labels.get("Clearance: Helmet not returned") == -800 and any(k.startswith("Notice") for k in labels)

    letters = client.post(f"/api/exits/{ex['id']}/letters", headers=h)
    assert letters.status_code == 200 and set(letters.json()["letters"]) == {"relieving", "experience"}

    iv = client.post(f"/api/exits/{ex['id']}/interview", headers=w, json={
        "main_reason": "better_pay", "ratings": {"pay": 2, "manager": 4}, "would_return": True,
        "comments": f"secret {TAG}", "anonymous": True})
    assert iv.status_code == 200
    assert client.get(f"/api/exits/{ex['id']}", headers=h).json()["interview"].get("comments") is None   # anonymous
    assert client.get(f"/api/exits/{ex['id']}", headers=auth(boss["token"])).json()["interview"] == {"done": True}
    assert client.get("/api/exits/interviews/summary", headers=h).json()["responses"] >= 1

    # access off now: login works as alumni, but only payslips / letters / F&F
    off = client.post(f"/api/exits/{ex['id']}/end-access", headers=h)
    assert off.status_code == 200 and off.json()["status"] == "completed" and off.json()["alumni_until"]
    alumni = auth(do_login(client, worker["creds"])["access_token"])
    me2 = client.get("/api/auth/me", headers=alumni).json()
    assert me2["alumni"] is True and me2["permissions"] == []
    assert client.get(f"/api/payroll/{worker['id']}", headers=alumni).status_code == 200
    assert client.get(f"/api/documents/list/{worker['id']}", headers=alumni).status_code == 200
    assert client.get("/api/exits/me", headers=alumni).status_code == 200
    blocked = client.get("/api/inbox", headers=alumni)
    assert blocked.status_code == 403 and "former employee" in blocked.json()["detail"]
    assert client.get(f"/api/employees/{worker['id']}", headers=alumni).status_code == 403


def test_hr_started_exits(client, admin_token, people, alice_token):
    h = auth(admin_token)
    p = people()
    assert client.post("/api/exits", headers=auth(alice_token), json={
        "employee_id": p["id"], "kind": "termination", "last_day": str(date.today())}).status_code == 403
    assert client.post("/api/exits", headers=h, json={"employee_id": p["id"], "kind": "resignation",
                                                     "last_day": str(date.today())}).status_code == 422
    r = client.post("/api/exits", headers=h, json={"employee_id": p["id"], "kind": "absconding",
                                                   "reason": "No show for 10 days", "last_day": str(date.today())})
    assert r.status_code == 201 and r.json()["status"] == "approved"
    assert client.post("/api/exits", headers=h, json={"employee_id": p["id"], "kind": "termination",
                                                     "last_day": str(date.today())}).status_code == 409
    client.post(f"/api/exits/{r.json()['id']}/end-access", headers=h)
    gone = httpx.post(f"{BASE_URL}/api/auth/login", json={"email": p["creds"][0], "password": p["creds"][1]})
    assert gone.status_code == 403                                   # absconding: no alumni login
    st = client.get("/api/exits/settings", headers=h).json()
    assert st["notice_days"]["IN"] >= 0 and client.get("/api/exits/settings", headers=auth(alice_token)).status_code == 403


@pytest.mark.hr_only
def test_exits_in_the_hr_only_portal(client, admin_token):
    assert client.get("/api/exits", headers=auth(admin_token)).status_code == 200
    assert client.get("/api/exits/suggestions", headers=auth(admin_token)).status_code == 200
