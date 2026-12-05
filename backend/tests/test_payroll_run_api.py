"""Run payroll over HTTP: start a run for one site, watch it finish, finalise,
the lock, reopen, and what the employee sees.

    HR_API_URL=http://localhost:8031 pytest tests/test_payroll_run_api.py
    HR_API_URL=http://localhost:8032 pytest -m hr_only tests/test_payroll_run_api.py
"""
import time
import uuid

import pytest

from conftest import auth, do_login, unique_name

MONTH, YEAR = 2, 2025


@pytest.fixture(scope="module")
def site(client, admin_token):
    h = auth(admin_token)
    tag = uuid.uuid4().hex[:6]
    s = client.post("/api/locations", headers=h, json={"name": unique_name("QA Run Site"), "timezone": "Asia/Kolkata"})
    assert s.status_code == 201, s.text
    people = []
    for name, days in (("Kiran", ["2025-02-03", "2025-02-04"]), ("Leela", ["2025-02-05"]), ("Mohan", [])):
        r = client.post("/api/employees", headers=h, json={
            "name": f"{name} {tag}", "email": f"{name.lower()}.{tag}@company.com", "password": "Welcome@123",
            "role": "employee", "designation": "Operator", "monthly_salary": 28000, "location_id": s.json()["id"]})
        assert r.status_code == 201, r.text
        for d in days:
            client.post("/api/attendance/log", headers=h, json={"employee_id": r.json()["id"], "date": d,
                                                                "login_time": f"{d}T10:00:00", "logout_time": f"{d}T19:00:00"})
        people.append({**r.json(), "password": "Welcome@123"})
    yield {"site": s.json(), "people": people, "h": h}
    for p in people:
        client.put(f"/api/employees/{p['id']}", headers=h, json={"is_active": False})
    client.put(f"/api/locations/{s.json()['id']}", headers=h, json={"is_active": False})


def _wait(client, h, run_id):
    for _ in range(60):
        r = client.get(f"/api/payroll/runs/{run_id}", headers=h).json()
        if r["status"] != "running":
            return r
        time.sleep(1)
    pytest.fail("the payroll run did not finish in 60 s")


def test_run_finalise_lock_reopen(client, site):
    h = site["h"]
    kiran, leela, mohan = site["people"]
    r = client.post("/api/payroll/run", headers=h, json={"year": YEAR, "month": MONTH, "location_id": site["site"]["id"]})
    assert r.status_code == 202 and r.json()["status"] == "running", r.text
    run = _wait(client, h, r.json()["id"])
    by = {x["employee_id"]: x for x in run["results"]}
    assert run["status"] == "done" and run["total"] == 3 and set(by) == {kiran["id"], leela["id"], mohan["id"]}
    assert by[mohan["id"]]["status"] == "failed" and by[kiran["id"]]["record_status"] == "draft"
    assert run["id"] in [x["id"] for x in client.get("/api/payroll/runs", headers=h).json()]
    x = client.get(f"/api/payroll/runs/{run['id']}.xlsx", headers=h)
    assert x.status_code == 200 and x.content[:2] == b"PK"

    # The employee doesn't see a draft
    tok = auth(do_login(client, (kiran["email"], kiran["password"]))["access_token"])
    assert client.get(f"/api/payroll/{kiran['id']}", headers=tok).json() == []
    assert client.get(f"/api/payroll/record/{by[kiran['id']]['record_id']}", headers=tok).status_code == 404

    f = client.post("/api/payroll/finalise", headers=h, json={"record_ids": [by[kiran["id"]]["record_id"]]})
    assert f.status_code == 200 and f.json()["finalised"] == 1
    mine = client.get(f"/api/payroll/{kiran['id']}", headers=tok).json()
    assert [m["status"] for m in mine] == ["final"]
    # Locked: computing again is refused; a new run leaves it alone
    c = client.post(f"/api/payroll/compute/{kiran['id']}/{MONTH}/{YEAR}", headers=h, json={})
    assert c.status_code == 409 and "Reopen" in c.json()["detail"]
    run2 = _wait(client, h, client.post("/api/payroll/run", headers=h, json={
        "year": YEAR, "month": MONTH, "location_id": site["site"]["id"]}).json()["id"])
    assert {x["employee_id"]: x["status"] for x in run2["results"]}[kiran["id"]] == "final" and run2["locked"] == 1
    # Reopen: a draft again, and computing works
    assert client.post(f"/api/payroll/records/{by[kiran['id']]['record_id']}/reopen", headers=h).json()["status"] == "draft"
    assert client.post(f"/api/payroll/compute/{kiran['id']}/{MONTH}/{YEAR}", headers=h, json={}).json()["status"] == "draft"


def test_employees_cannot_run_or_finalise(client, alice_token):
    t = auth(alice_token)
    assert client.post("/api/payroll/run", headers=t, json={"year": YEAR, "month": MONTH}).status_code == 403
    assert client.post("/api/payroll/finalise", headers=t, json={"record_ids": [1]}).status_code == 403
    assert client.get("/api/payroll/runs", headers=t).status_code == 403


@pytest.mark.hr_only
def test_run_history_in_the_hr_only_portal(client, admin_token):
    assert client.get("/api/payroll/runs", headers=auth(admin_token)).status_code == 200
