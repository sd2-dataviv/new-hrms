"""Phase 5 B over HTTP: agencies, contract pay and the agency's month summary.

    HR_API_URL=http://localhost:8031 pytest tests/test_contractors_api.py
    HR_API_URL=http://localhost:8032 pytest -m hr_only tests/test_contractors_api.py

Uses May 2025 (a month no other test uses) for the staff's days.
"""
import uuid

import pytest

from conftest import auth, unique_name

YEAR, MONTH = 2025, 5


@pytest.fixture
def agency(client, admin_token):
    r = client.post("/api/agencies", headers=auth(admin_token),
                    json={"name": unique_name("Agency"), "gstin": "27aapfu0939f1zv", "contact_person": "Ravi"})
    assert r.status_code == 201, r.text
    a = r.json()
    yield a
    client.put(f"/api/agencies/{a['id']}", headers=auth(admin_token), json={"is_active": False})


@pytest.fixture
def make_staff(client, admin_token):
    made = []

    def make(agency_id, basis="daily", rate=1000):
        tag = uuid.uuid4().hex[:8]
        r = client.post("/api/employees", headers=auth(admin_token), json={
            "name": f"Contract {tag}", "email": f"contract.{tag}@company.com", "password": "Welcome@123",
            "role": "employee", "employment_type": "contract", "agency_id": agency_id,
            "pay_basis": basis, "pay_rate": rate})
        assert r.status_code == 201, r.text
        made.append(r.json()["id"])
        return r.json()
    yield make
    for eid in made:
        if client.delete(f"/api/employees/{eid}", headers=auth(admin_token)).status_code != 204:
            client.put(f"/api/employees/{eid}", headers=auth(admin_token), json={"is_active": False})


def work(client, token, emp_id, days, login="09:00", logout="18:00"):
    for d in days:
        day = f"{YEAR}-{MONTH:02d}-{d:02d}"
        r = client.post("/api/attendance/log", headers=auth(token), json={
            "employee_id": emp_id, "date": day, "login_time": f"{day}T{login}:00", "logout_time": f"{day}T{logout}:00"})
        assert r.status_code == 200, r.text


def _contract_pay(client, admin_token, agency, make_staff):
    assert agency["gstin"] == "27AAPFU0939F1ZV"
    staff = make_staff(agency["id"])
    assert (staff["agency_id"], staff["pay_basis"], staff["pay_rate"]) == (agency["id"], "daily", 1000)
    work(client, admin_token, staff["id"], [5, 6, 7, 8, 9])                      # Mon-Fri
    r = client.post(f"/api/payroll/compute/{staff['id']}/{MONTH}/{YEAR}", headers=auth(admin_token), json={})
    assert r.status_code == 200, r.text
    p = r.json()
    assert p["is_contractor"] and p["pay_basis"] == "daily" and p["paid_days"] == 5
    assert p["basic_salary"] == 5000 and p["hra"] == 0 and p["employee_pf"] == p["esi"] == p["tds"] == 0

    s = client.get(f"/api/agencies/{agency['id']}/summary?year={YEAR}&month={MONTH}", headers=auth(admin_token)).json()
    [row] = s["rows"]
    assert row["employee_id"] == staff["id"] and row["days"] == 5 and row["amount"] == 5000 and s["total"] == 5000
    x = client.get(f"/api/agencies/{agency['id']}/summary.xlsx?year={YEAR}&month={MONTH}", headers=auth(admin_token))
    assert x.status_code == 200 and x.headers["content-type"].startswith("application/vnd.openxmlformats")
    assert x.content[:2] == b"PK"


def test_agency_staff_are_paid_by_day_with_no_statutory_deductions(client, admin_token, agency, make_staff):
    _contract_pay(client, admin_token, agency, make_staff)


@pytest.mark.hr_only
def test_contract_pay_in_the_hr_only_portal(client, admin_token, agency, make_staff):
    _contract_pay(client, admin_token, agency, make_staff)


def test_agency_rules(client, admin_token, alice_token, agency):
    assert client.get("/api/agencies", headers=auth(alice_token)).status_code == 403
    dup = client.post("/api/agencies", headers=auth(admin_token), json={"name": agency["name"].upper()})
    assert dup.status_code == 400 and "already exists" in dup.json()["detail"]
    assert client.post("/api/agencies", headers=auth(admin_token),
                       json={"name": unique_name("Agency"), "gstin": "BAD"}).status_code == 422
    no_rate = client.post("/api/employees", headers=auth(admin_token), json={
        "name": "No Rate", "email": f"norate.{uuid.uuid4().hex[:6]}@company.com", "password": "Welcome@123",
        "agency_id": agency["id"], "pay_basis": "hourly"})
    assert no_rate.status_code == 400 and "hourly rate" in no_rate.json()["detail"]
    listed = next(a for a in client.get("/api/agencies", headers=auth(admin_token)).json() if a["id"] == agency["id"])
    assert listed["contact_person"] == "Ravi"
