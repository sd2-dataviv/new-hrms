"""Phase 8 B and 8 C over HTTP: the payroll journal (Tally / GL), API keys and the
ERP API, webhooks (to the test stub only), and the factory dashboard.

    HR_API_URL=http://localhost:8031 pytest tests/test_integrations_api.py
    HR_API_URL=http://localhost:8032 pytest -m hr_only tests/test_integrations_api.py

Webhooks go to the face stub's receiver (http://face-stub:9000/stub/webhook/...),
read back from FACE_STUB_URL; nothing is sent anywhere else.
"""
import hashlib
import hmac
import json
import os
import time
import uuid

import httpx
import pytest

from conftest import auth, do_login, unique_name

TAG = uuid.uuid4().hex[:6]
FACE_STUB = os.environ.get("FACE_STUB_URL", "http://localhost:9031")
RECEIVER = f"http://face-stub:9000/stub/webhook/{TAG}"
MONTH, YEAR = 2, 2025
DAYS = [f"2025-02-{d:02d}" for d in (3, 4, 5, 6, 7)]


def _stub(name=TAG):
    return httpx.get(f"{FACE_STUB}/stub/webhook/{name}").json()


@pytest.fixture(scope="module")
def setup(client, admin_token):
    h = auth(admin_token)
    made = {"emp": [], "site": [], "ent": [], "hook": [], "key": []}
    e = client.post("/api/org/entities", headers=h, json={"name": f"QA Books {TAG}", "country": "IN",
                                                          "rules": {"finalise_checker": False}})
    assert e.status_code == 201, e.text
    made["ent"].append(e.json()["id"])
    s = client.post("/api/locations", headers=h, json={"name": unique_name("QA Books site"), "timezone": "Asia/Kolkata",
                                                       "entity_id": e.json()["id"]})
    made["site"].append(s.json()["id"])
    yield {"h": h, "entity": e.json(), "site": s.json(), "made": made}
    for i in made["hook"]:
        client.delete(f"/api/integrations/webhooks/{i}", headers=h)
    for i in made["key"]:
        client.delete(f"/api/integrations/api-keys/{i}", headers=h)
    for i in made["emp"]:
        client.put(f"/api/employees/{i}", headers=h, json={"is_active": False})
    for i in made["site"]:
        client.put(f"/api/locations/{i}", headers=h, json={"is_active": False})
    for i in made["ent"]:
        client.put(f"/api/org/entities/{i}", headers=h, json={"is_active": False})


def test_webhooks_signed_to_the_receiver(client, setup):
    h = setup["h"]
    bad = client.post("/api/integrations/webhooks", headers=h, json={"name": "Bad", "url": "http://127.0.0.1:9/x",
                                                                    "events": ["employee.created"]})
    assert bad.status_code == 422
    assert client.post("/api/integrations/webhooks", headers=h, json={"name": "Bad", "url": RECEIVER,
                                                                      "events": ["nonsense"]}).status_code == 422
    r = client.post("/api/integrations/webhooks", headers=h, json={
        "name": f"ERP {TAG}", "url": RECEIVER, "events": ["employee.created", "payroll.finalised"]})
    assert r.status_code == 201, r.text
    hook, secret = r.json(), r.json()["secret"]
    setup["made"]["hook"].append(hook["id"])
    setup["secret"] = secret
    assert secret.startswith("whsec_") and "secret" not in client.get("/api/integrations/webhooks", headers=h).json()[0]
    t = client.post(f"/api/integrations/webhooks/{hook['id']}/test", headers=h).json()
    assert t == {"ok": True, "status_code": 200, "error": None}
    # A new employee -> employee.created, signed with the secret
    w = client.post("/api/employees", headers=h, json={
        "name": f"Books {TAG}", "email": f"books.{TAG}@company.com", "password": "Welcome@123", "role": "employee",
        "designation": "Operator", "monthly_salary": 30000, "location_id": setup["site"]["id"],
        "join_date": "2020-01-01", "employee_code": f"BK{TAG.upper()}"})
    assert w.status_code == 201, w.text
    setup["made"]["emp"].append(w.json()["id"])
    setup["worker"] = w.json()
    for _ in range(40):
        got = [d for d in _stub() if d["headers"].get("x-hrms-event") == "employee.created"]
        if got:
            break
        time.sleep(0.25)
    assert got, _stub()
    d = got[0]
    body = d["body"].encode()
    assert d["headers"]["x-hrms-signature"] == "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    data = json.loads(body)["data"]
    assert data["employee_code"] == f"BK{TAG.upper()}" and data["employee_id"] == w.json()["id"]
    assert any(p["headers"].get("x-hrms-event") == "ping" for p in _stub())
    dl = client.get(f"/api/integrations/webhooks/{hook['id']}/deliveries", headers=h).json()
    assert {x["event"] for x in dl} >= {"ping", "employee.created"} and all(x["ok"] for x in dl if x["ok"] is not None)


def test_the_payroll_journal(client, setup):
    h, worker = setup["h"], setup["worker"]
    ent = setup["entity"]["id"]
    r = client.get(f"/api/integrations/journal?entity_id={ent}&year={YEAR}&month={MONTH}", headers=h)
    assert r.status_code == 400 and "No final payroll" in r.json()["detail"]
    for d in DAYS:
        a = client.post("/api/attendance/log", headers=h, json={"employee_id": worker["id"], "date": d,
                                                               "login_time": f"{d}T10:00:00", "logout_time": f"{d}T19:00:00"})
        assert a.status_code == 200, a.text
    p = client.post(f"/api/payroll/compute/{worker['id']}/{MONTH}/{YEAR}", headers=h, json={})
    assert p.status_code == 200, p.text
    client.post("/api/payroll/finalise", headers=h, json={"record_ids": [p.json()["id"]]})
    j = client.get(f"/api/integrations/journal?entity_id={ent}&year={YEAR}&month={MONTH}", headers=h).json()
    assert j["records"] == 1 and j["balanced"] and j["total_debit"] == j["total_credit"] > 0
    assert any(l["ledger_key"] == "salary_payable" and l["credit"] == p.json()["net_salary"] for l in j["lines"])
    led = client.put("/api/integrations/accounting", headers=h, json={"ledgers": {"salaries": f"5100 Wages {TAG}"}})
    assert led.status_code == 200 and led.json()["ledgers"]["salaries"] == f"5100 Wages {TAG}"
    xml = client.get(f"/api/integrations/journal.xml?entity_id={ent}&year={YEAR}&month={MONTH}", headers=h)
    assert xml.status_code == 200 and f"<LEDGERNAME>5100 Wages {TAG}</LEDGERNAME>" in xml.text
    csv = client.get(f"/api/integrations/journal.csv?entity_id={ent}&year={YEAR}&month={MONTH}", headers=h)
    assert csv.status_code == 200 and csv.text.splitlines()[-1].startswith(",,TOTAL,")
    client.put("/api/integrations/accounting", headers=h, json={"ledgers": {"salaries": "Salaries & Wages"}})
    # the finalise went to the webhook too
    for _ in range(40):
        fin = [d for d in _stub() if d["headers"].get("x-hrms-event") == "payroll.finalised"]
        if fin:
            break
        time.sleep(0.25)
    assert fin and json.loads(fin[0]["body"])["data"]["records"][0]["employee_id"] == worker["id"]


def test_api_keys_and_the_erp_api(client, setup):
    h, worker = setup["h"], setup["worker"]
    r = client.post("/api/integrations/api-keys", headers=h, json={"name": f"ERP {TAG}", "scopes": ["employees", "attendance"]})
    assert r.status_code == 201, r.text
    key = r.json()["key"]
    setup["made"]["key"].append(r.json()["id"])
    assert key.startswith(r.json()["prefix"] + "_")
    assert all("key" not in k for k in client.get("/api/integrations/api-keys", headers=h).json())
    k = {"X-API-Key": key}
    assert client.get("/api/v1/employees").status_code == 401
    assert client.get("/api/v1/employees", headers={"X-API-Key": key[:-3] + "xyz"}).status_code == 401
    emp = client.get("/api/v1/employees", headers=k, params={"limit": 500})
    assert emp.status_code == 200 and emp.json()["total"] >= 1
    mine = [e for e in emp.json()["items"] if e["employee_code"] == f"BK{TAG.upper()}"]
    if not mine:                                      # beyond the first page
        all_items = []
        for off in range(0, emp.json()["total"], 500):
            all_items += client.get("/api/v1/employees", headers=k, params={"limit": 500, "offset": off}).json()["items"]
        mine = [e for e in all_items if e["employee_code"] == f"BK{TAG.upper()}"]
    assert mine and "monthly_salary" not in mine[0]
    att = client.get("/api/v1/attendance", headers=k, params={"from": "2025-02-01", "to": "2025-02-28", "limit": 500})
    assert att.status_code == 200 and any(a["employee_id"] == worker["id"] for a in att.json()["items"])
    assert client.get("/api/v1/attendance", headers=k, params={"from": "2025-01-01", "to": "2025-06-01"}).status_code == 400
    assert client.get("/api/v1/payroll", headers=k, params={"year": YEAR, "month": MONTH}).status_code == 403
    assert client.delete(f"/api/integrations/api-keys/{r.json()['id']}", headers=h).status_code == 204
    assert client.get("/api/v1/employees", headers=k).status_code == 401
    assert client.post("/api/integrations/api-keys", headers=h, json={"name": "x", "scopes": ["all"]}).status_code == 422


def test_the_factory_dashboard(client, setup, alice_token):
    h = setup["h"]
    d = client.get("/api/factory/dashboard", headers=h)
    assert d.status_code == 200, d.text
    t = d.json()["totals"]
    assert {"staff", "present", "absent", "late", "on_leave", "present_percent", "ot_hours_month"} <= t.keys()
    assert {"sites", "lines", "production", "safety", "late_list", "absent_list", "ot_cost_month"} <= d.json().keys()
    one = client.get(f"/api/factory/dashboard?date=2025-02-04&location_id={setup['site']['id']}", headers=h).json()
    assert one["totals"]["staff"] == 1 and one["totals"]["present"] == 1
    carol = auth(do_login(client, ("carol@company.com", "employee123"))["access_token"])
    c = client.get("/api/factory/dashboard", headers=carol)
    assert c.status_code == 200 and c.json()["totals"]["staff"] < t["staff"]
    assert client.get("/api/factory/dashboard", headers=auth(alice_token)).status_code == 403
    assert client.get("/api/integrations/webhooks", headers=carol).status_code == 403
    assert client.get("/api/integrations/journal?entity_id=1&year=2025&month=2", headers=auth(alice_token)).status_code == 403


@pytest.mark.hr_only
def test_integrations_in_the_hr_only_portal(client, admin_token):
    h = auth(admin_token)
    for path in ("/api/integrations/accounting", "/api/integrations/api-keys", "/api/integrations/webhooks",
                 "/api/integrations/webhook-events", "/api/factory/dashboard"):
        assert client.get(path, headers=h).status_code == 200, path
