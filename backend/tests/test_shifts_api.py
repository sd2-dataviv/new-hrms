"""Shifts and roster over HTTP against a running stack (PORTAL_MODE=all_roles):
permissions, the audit trail and the employee-facing shift view.

    HR_API_URL=http://localhost:8031 pytest tests/test_shifts_api.py

Roster entries are made in 2031 and removed again, clear of the dates other
tests use (free_weekday() works about a year out).
"""
import pytest

from conftest import auth, unique_name

FAR_START, FAR_END = "2031-03-03", "2031-03-09"     # Mon .. Sun


def new_shift(name=None, **kw):
    body = dict(name=name or unique_name("QA Shift"), start_time="07:00", end_time="15:30", grace_minutes=5,
                lunch_start="11:00", lunch_end="12:00", checkout_from="14:00", half_day_minutes=240,
                overtime_after_minutes=480, overtime_multiplier=2.0, holiday_ot_multiplier=2.5, weekly_offs=[5, 6])
    body.update(kw)
    return body


@pytest.fixture
def shift(client, admin_token):
    r = client.post("/api/shifts", headers=auth(admin_token), json=new_shift())
    assert r.status_code == 201, r.text
    s = r.json()
    yield s
    # Remove roster entries first (a shift that was rostered can only be deactivated).
    grid = client.get(f"/api/shifts/roster?start={FAR_START}&days=7", headers=auth(admin_token)).json()
    for row in grid["rows"]:
        for cell in row["cells"]:
            if cell["assignment_id"] and cell["shift_id"] == s["id"]:
                client.delete(f"/api/shifts/assignments/{cell['assignment_id']}", headers=auth(admin_token))
    if client.delete(f"/api/shifts/{s['id']}", headers=auth(admin_token)).status_code != 204:
        client.put(f"/api/shifts/{s['id']}", headers=auth(admin_token), json={"is_active": False})


def test_exactly_one_active_default_shift(client, admin_token):
    shifts = client.get("/api/shifts", headers=auth(admin_token)).json()
    # One company-wide default; each entity (Phase 6 A) may have its own as well
    default = [s for s in shifts if s["is_default"] and s.get("entity_id") is None]
    assert len(default) == 1
    per_entity = [s["entity_id"] for s in shifts if s["is_default"] and s.get("entity_id") is not None]
    assert len(per_entity) == len(set(per_entity))
    d = default[0]
    assert d["is_active"] and sum(s["employee_count"] for s in shifts) >= 1
    # Its values are whatever HR last set; that the seed equals the old fixed
    # rules is checked in test_shifts.py. Here only the shape.
    assert d["start"] and d["end"] and d["late_after"] and all(0 <= x <= 6 for x in d["weekly_offs"])


@pytest.mark.parametrize("method, path", [
    ("get", "/api/shifts"),
    ("post", "/api/shifts"),
    ("put", "/api/shifts/1"),
    ("delete", "/api/shifts/1"),
    ("post", "/api/shifts/assign"),
    ("get", "/api/shifts/roster"),
    ("delete", "/api/shifts/assignments/1"),
])
def test_employees_cannot_manage_shifts(client, alice_token, method, path):
    kwargs = {"json": new_shift()} if method in ("post", "put") else {}
    r = getattr(client, method)(path, headers=auth(alice_token), **kwargs)
    assert r.status_code == 403


def test_manager_cannot_manage_shifts(client):
    from conftest import do_login
    carol = do_login(client, ("carol@company.com", "employee123"))["access_token"]
    assert client.get("/api/shifts", headers=auth(carol)).status_code == 403


def test_permission_is_exposed_to_the_frontend(client, admin_token, alice_token):
    assert "shift.manage" in client.get("/api/auth/me", headers=auth(admin_token)).json()["permissions"]
    assert "shift.manage" not in client.get("/api/auth/me", headers=auth(alice_token)).json()["permissions"]


def test_create_is_validated(client, admin_token):
    r = client.post("/api/shifts", headers=auth(admin_token), json=new_shift(lunch_start="05:00"))
    assert r.status_code == 400 and "Lunch" in r.json()["detail"]
    r = client.post("/api/shifts", headers=auth(admin_token), json=new_shift(weekly_offs=[0, 1, 2, 3, 4, 5, 6]))
    assert r.status_code == 422
    r = client.post("/api/shifts", headers=auth(admin_token), json=new_shift(start_time="7am"))
    assert r.status_code == 422


def test_assign_roster_and_employee_view(client, admin_token, alice_token, bob_token, alice_id, bob_id, shift):
    r = client.post("/api/shifts/assign", headers=auth(admin_token), json={
        "employee_ids": [alice_id], "shift_id": shift["id"], "start_date": FAR_START, "end_date": FAR_END})
    assert r.status_code == 201, r.text
    assert r.json()["assigned"] == 1

    grid = client.get(f"/api/shifts/roster?start={FAR_START}&days=8", headers=auth(admin_token)).json()
    rows = {row["employee_id"]: row for row in grid["rows"]}
    alice_cells = rows[alice_id]["cells"]
    assert [c["shift"] for c in alice_cells[:7]] == [shift["name"]] * 7
    assert [c["is_off"] for c in alice_cells[:7]] == [False] * 5 + [True, True]
    assert alice_cells[7]["rostered"] is False                       # after the end date: default again
    assert all(c["shift_id"] != shift["id"] for c in rows[bob_id]["cells"])   # Bob is not on it

    me = client.get(f"/api/shifts/employee/{alice_id}?date=2031-03-04", headers=auth(alice_token)).json()
    assert (me["name"], me["late_after"], me["rostered"]) == (shift["name"], "07:05", True)
    assert client.get(f"/api/shifts/employee/{alice_id}", headers=auth(bob_token)).status_code == 403
    assert client.get(f"/api/shifts/employee/{bob_id}", headers=auth(bob_token)).status_code == 200

    # A rostered shift can't be deleted, only deactivated.
    assert client.delete(f"/api/shifts/{shift['id']}", headers=auth(admin_token)).status_code == 409


def test_carol_sees_her_direct_reports_shift(client, alice_id):
    from conftest import do_login
    carol = do_login(client, ("carol@company.com", "employee123"))["access_token"]
    assert client.get(f"/api/shifts/employee/{alice_id}", headers=auth(carol)).status_code == 200


def test_shift_changes_are_audited(client, admin_token, alice_id, shift):
    client.put(f"/api/shifts/{shift['id']}", headers=auth(admin_token), json={"grace_minutes": 7})
    client.post("/api/shifts/assign", headers=auth(admin_token), json={
        "employee_ids": [alice_id], "shift_id": shift["id"], "start_date": FAR_START, "end_date": FAR_END})
    for action in ("shift_created", "shift_updated", "shift_assigned"):
        items = client.get(f"/api/audit/logs?action={action}&limit=20", headers=auth(admin_token)).json()["logs"]
        assert any(str(r["resource_id"]) == str(shift["id"]) and r["resource_type"] == "shift" for r in items), action


def test_default_shift_cannot_be_deactivated_or_deleted(client, admin_token):
    default = next(s for s in client.get("/api/shifts", headers=auth(admin_token)).json() if s["is_default"])
    assert client.put(f"/api/shifts/{default['id']}", headers=auth(admin_token),
                      json={"is_active": False}).status_code == 400
    assert client.delete(f"/api/shifts/{default['id']}", headers=auth(admin_token)).status_code == 400


def test_daily_punches_name_the_shift(client, admin_token):
    rows = client.get("/api/attendance/daily-punches", headers=auth(admin_token)).json()["punches"]
    assert rows and all(r["shift"] and r["shift_hours"] for r in rows)
