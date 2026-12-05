"""Phase 8 D over HTTP: the ERP writes with an API key (employees, punches, leave
requests), the rate limit, the new webhook events (to the test stub only), and the
Tally cost-centre option.

    HR_API_URL=http://localhost:8031 pytest tests/test_public_write_api.py
"""
import json
import os
import time
import uuid
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import httpx
import pytest

from conftest import auth

TAG = uuid.uuid4().hex[:6].upper()
FACE_STUB = os.environ.get("FACE_STUB_URL", "http://localhost:9031")
RECEIVER = f"http://face-stub:9000/stub/webhook/w{TAG}"


def _events(name=f"w{TAG}"):
    return [json.loads(d["body"]) for d in httpx.get(f"{FACE_STUB}/stub/webhook/{name}").json()]


def _wait_for(event, n=1):
    for _ in range(40):
        got = [e for e in _events() if e["event"] == event]
        if len(got) >= n:
            return got
        time.sleep(0.25)
    return [e for e in _events() if e["event"] == event]


@pytest.fixture(scope="module")
def erp(client, admin_token):
    h = auth(admin_token)
    k = client.post("/api/integrations/api-keys", headers=h, json={
        "name": f"ERP write {TAG}", "scopes": ["employees", "employees_write", "punches_write", "leaves_write"]})
    assert k.status_code == 201, k.text
    w = client.post("/api/integrations/webhooks", headers=h, json={
        "name": f"ERP events {TAG}", "url": RECEIVER,
        "events": ["employee.created", "employee.updated", "employee.deactivated", "punch.created", "leave.requested"]})
    assert w.status_code == 201, w.text
    yield {"h": h, "k": {"X-API-Key": k.json()["key"]}, "key_id": k.json()["id"], "hook": w.json()["id"]}
    client.delete(f"/api/integrations/webhooks/{w.json()['id']}", headers=h)
    client.delete(f"/api/integrations/api-keys/{k.json()['id']}", headers=h)
    emps = client.get("/api/employees?include_inactive=true", headers=h).json()
    for e in emps:
        if (e.get("employee_code") or "").startswith(f"API{TAG}"):
            client.put(f"/api/employees/{e['id']}", headers=h, json={"is_active": False})


def test_the_erp_creates_and_updates_an_employee(client, erp):
    h, k = erp["h"], erp["k"]
    code = f"API{TAG}1"
    bad = client.put(f"/api/v1/employees/{code}", headers=k, json={"name": "X", "monthly_salary": 99999})
    assert bad.status_code == 422                                   # pay is HR's: refused, not ignored
    assert client.put(f"/api/v1/employees/{code}", headers=k, json={"name": "X", "role": "admin"}).status_code == 422
    nosite = client.put(f"/api/v1/employees/{code}", headers=k, json={"name": "X", "site": "Plant 404"})
    assert nosite.status_code == 422 and nosite.json()["detail"][0]["field"] == "site"
    r = client.put(f"/api/v1/employees/{code.lower()}", headers=k, json={
        "name": f"Api Worker {TAG}", "designation": "Fitter", "department": "Maintenance", "join_date": "2024-06-01",
        "phone": "+919800012345"})
    assert r.status_code == 200, r.text
    new = r.json()
    assert new["created"] is True and new["employee_code"] == code and new["login_sheet_batch_id"]
    assert "password" not in json.dumps(new).lower().replace("temporary password is on a login sheet", "")
    sheet = client.get(f"/api/imports/batches/{new['login_sheet_batch_id']}/credentials.xlsx", headers=h)
    assert sheet.status_code == 200                                 # HR has the temporary password, once
    emp = client.get(f"/api/employees/{new['employee_id']}", headers=h).json()
    assert emp["must_change_password"] and emp["has_email"] is False and emp["department"] == "Maintenance"
    u = client.put(f"/api/v1/employees/{code}", headers=k, json={"designation": "Senior fitter"})
    assert u.status_code == 200 and u.json()["created"] is False and u.json()["login_sheet_batch_id"] is None
    assert client.get(f"/api/employees/{new['employee_id']}", headers=h).json()["designation"] == "Senior fitter"
    created = _wait_for("employee.created")
    assert created and created[0]["data"]["employee_code"] == code
    assert _wait_for("employee.updated")
    off = client.put(f"/api/v1/employees/{code}", headers=k, json={"is_active": False})
    assert off.status_code == 200 and off.json()["is_active"] is False
    assert _wait_for("employee.deactivated")[0]["data"]["employee_code"] == code
    client.put(f"/api/v1/employees/{code}", headers=k, json={"is_active": True})
    logs = client.get("/api/audit/logs?limit=50&action=employee_updated", headers=h)
    assert logs.status_code == 200
    assert any(f"ERP write {TAG}" in json.dumps(x) for x in logs.json()["logs"])   # audited as the key


def test_the_erp_sends_punches(client, erp):
    k, code = erp["k"], f"API{TAG}1"
    now = datetime.now(ZoneInfo("Asia/Kolkata")).replace(microsecond=0, tzinfo=None)
    cid = uuid.uuid4().hex
    body = {"employee_code": code, "time": now.isoformat(), "direction": "in", "device": "Gate 2 turnstile",
            "client_uuid": cid}
    r = client.post("/api/v1/punches", headers=k, json=body)
    assert r.status_code == 201, r.text
    again = client.post("/api/v1/punches", headers=k, json=body)
    assert again.status_code == 201 and again.json()["duplicate"] is True
    old = {**body, "client_uuid": uuid.uuid4().hex, "time": (now - timedelta(days=3)).isoformat()}
    assert client.post("/api/v1/punches", headers=k, json=old).status_code == 422
    assert client.post("/api/v1/punches", headers=k, json={**body, "employee_code": "NOPE404",
                                                            "client_uuid": uuid.uuid4().hex}).status_code == 404
    got = _wait_for("punch.created")
    assert got and got[0]["data"]["employee_code"] == code and got[0]["data"]["source"] == "api"


def test_the_erp_sends_a_leave_request(client, erp):
    k, code = erp["k"], f"API{TAG}1"
    d = date.today() + timedelta(days=40 + uuid.uuid4().int % 30)
    while d.weekday() >= 5:
        d += timedelta(days=1)
    r = client.post("/api/v1/leaves", headers=k, json={"employee_code": code, "leave_type": "casual",
                                                       "start_date": d.isoformat(), "end_date": d.isoformat()})
    assert r.status_code == 201, r.text
    assert r.json()["status"] == "pending" and r.json()["days"] == 1
    dup = client.post("/api/v1/leaves", headers=k, json={"employee_code": code, "leave_type": "casual",
                                                         "start_date": d.isoformat(), "end_date": d.isoformat()})
    assert dup.status_code == 400 and "overlaps" in dup.json()["detail"]
    assert _wait_for("leave.requested")[0]["data"]["leave_id"] == r.json()["id"]


def test_scopes_and_the_rate_limit(client, erp, admin_token):
    h = erp["h"]
    ro = client.post("/api/integrations/api-keys", headers=h, json={"name": f"RO {TAG}", "scopes": ["employees"]})
    rk = {"X-API-Key": ro.json()["key"]}
    assert client.put(f"/api/v1/employees/API{TAG}9", headers=rk, json={"name": "No"}).status_code == 403
    codes = [client.get("/api/v1/employees?limit=1", headers=rk).status_code for _ in range(125)]
    assert codes.count(200) == 120 and codes[-1] == 429
    client.delete(f"/api/integrations/api-keys/{ro.json()['id']}", headers=h)


def test_the_tally_cost_centre_option(client, erp):
    h = erp["h"]
    r = client.put("/api/integrations/accounting", headers=h, json={"tally_cost_centres": True, "cost_category": "Departments"})
    assert r.status_code == 200 and r.json()["tally_cost_centres"] is True and r.json()["cost_category"] == "Departments"
    r = client.put("/api/integrations/accounting", headers=h, json={"tally_cost_centres": False})
    assert r.json()["tally_cost_centres"] is False and r.json()["cost_category"] == "Departments"
    events = {e["event"] for e in client.get("/api/integrations/webhook-events", headers=h).json()}
    assert {"employee.deactivated", "device.offline", "safety.reported", "timesheet.signed"} <= events
