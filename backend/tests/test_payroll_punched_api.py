"""Pay by day and half-day leave, over HTTP against the running stack.

    HR_API_URL=http://localhost:8031 pytest tests/test_payroll_punched_api.py
    HR_API_URL=http://localhost:8032 pytest -m hr_only tests/test_payroll_punched_api.py

A new employee whose days have only check-in / check-out (as punches, kiosk
and CCTV leave them, no desktop agent) is paid by day: salary x paid days /
days in the month. Uses a past month nobody else touches.
"""
import uuid
from datetime import date, timedelta

import pytest

from conftest import auth, do_login

YEAR, MONTH, DAYS = 2025, 3, 31       # March 2025: a month no other test uses
SALARY = 31000.0


@pytest.fixture
def staff(client, admin_token):
    tag = uuid.uuid4().hex[:8]
    body = {"name": f"Payroll Day {tag}", "email": f"payroll.day.{tag}@company.com", "password": "Welcome@123",
            "role": "employee", "designation": "Floor staff", "monthly_salary": SALARY}
    r = client.post("/api/employees", headers=auth(admin_token), json=body)
    assert r.status_code == 201, r.text
    emp = {**r.json(), "password": body["password"]}
    yield emp
    if client.delete(f"/api/employees/{emp['id']}", headers=auth(admin_token)).status_code != 204:
        client.put(f"/api/employees/{emp['id']}", headers=auth(admin_token), json={"is_active": False})


def _log(client, token, emp_id, day, login, logout=None):
    body = {"employee_id": emp_id, "date": day, "login_time": f"{day}T{login}:00"}
    if logout:
        body["logout_time"] = f"{day}T{logout}:00"
    r = client.post("/api/attendance/log", headers=auth(token), json=body)
    assert r.status_code == 200, r.text


def _check(client, admin_token, emp):
    # The times below are for a shift from 10:00: moved to the shift of this person
    shift = client.get(f"/api/shifts/employee/{emp['id']}?date=2025-03-11", headers=auth(admin_token)).json()
    by = int(shift["next_7_days"][0]["hours"][:2]) - 10

    def at(clock):
        return f"{int(clock[:2]) + by:02d}{clock[2:]}"
    url = f"/api/payroll/compute/{emp['id']}/{MONTH}/{YEAR}"
    assert client.post(url, headers=auth(admin_token), json={}).status_code == 400    # nothing recorded yet
    _log(client, admin_token, emp["id"], "2025-03-11", at("10:00"), at("18:00"))
    _log(client, admin_token, emp["id"], "2025-03-12", at("10:00"), at("19:00"))
    _log(client, admin_token, emp["id"], "2025-03-13", at("10:00"))                       # never checked out
    _log(client, admin_token, emp["id"], "2025-03-14", at("11:00"), at("19:00"))              # late (grace ends 10:30): allowed
    for day in ("2025-03-17", "2025-03-18", "2025-03-19"):                           # 3 more late: the 4th is cut
        _log(client, admin_token, emp["id"], day, at("11:00"), at("19:00"))
    r = client.post(url, headers=auth(admin_token), json={})
    assert r.status_code == 200, r.text
    pay = r.json()
    assert pay["days_in_month"] == DAYS and pay["late_days"] == 4 and pay["late_allowed"] == 3
    # 7 days present (4 late, 3 of them allowed) + the Sundays and holidays; the rest absent
    assert 7 < pay["paid_days"] < DAYS and pay["lop_days"] == pytest.approx(DAYS - pay["paid_days"] - 2 / 9, abs=0.01)
    assert pay["basic_salary"] == pytest.approx(SALARY / DAYS * pay["paid_days"], abs=0.02)
    assert pay["late_deduction"] == pytest.approx(SALARY / DAYS * 2 / 9, abs=0.01)
    assert pay["leave_deduction"] == 0
    assert any("no check-out" in w and "13 Mar" in w for w in pay["warnings"])
    assert any("not signed off" in w for w in pay["warnings"])


def test_paid_by_day_without_a_desktop_agent(client, admin_token, staff):
    _check(client, admin_token, staff)


@pytest.mark.hr_only
def test_paid_by_day_without_a_desktop_agent_hr_only(client, admin_token, staff):
    _check(client, admin_token, staff)


def test_half_day_leave_uses_half_a_day(client, admin_token, staff):
    token = do_login(client, (staff["email"], staff["password"]))["access_token"]
    day = date.today() + timedelta(days=(7 - date.today().weekday()) % 7 or 7)      # next Monday
    two_days = {"leave_type": "casual", "start_date": str(day), "end_date": str(day + timedelta(days=1)),
                "half_day": "first"}
    assert client.post("/api/leaves/request", headers=auth(token), json=two_days).status_code == 422

    r = client.post("/api/leaves/request", headers=auth(token), json={
        "leave_type": "casual", "start_date": str(day), "end_date": str(day), "half_day": "first", "reason": "Doctor"})
    assert r.status_code == 201, r.text
    req = r.json()
    assert req["days_requested"] == 0.5 and req["half_day"] == "first"
    assert client.put(f"/api/leaves/{req['id']}/approve", headers=auth(admin_token)).status_code == 200

    bal = next(b for b in client.get(f"/api/leaves/balance/{staff['id']}", headers=auth(token)).json()
               if b["leave_type"] == "casual")
    assert bal["used_days"] == 0.5 and bal["remaining_days"] == bal["total_days"] - 0.5
