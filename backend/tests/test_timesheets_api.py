"""Corrections, timesheet sign-off, TimeGuard and the payroll warning over HTTP
against the disposable stack (docker-compose.e2e.yml).

    HR_API_URL=http://localhost:8031 pytest tests/test_timesheets_api.py

Each test makes its own manager and reports (and retires them afterwards), so
the demo accounts' data and sign-offs are untouched. Dates are relative to
the server's today: "yesterday" for corrections, and the last day of the
previous month (ended, so it can be signed off, and inside the 31-day
correction window) for locks.
"""
import uuid
from datetime import date, timedelta

import pytest

from conftest import auth, do_login


def _today(client, token):
    return date.fromisoformat(client.get("/api/attendance/punch-state", headers=auth(token)).json()["date"])


def new_person(client, admin_token, role="employee", manager_id=None, salary=50000):
    tag = uuid.uuid4().hex[:8]
    body = {"name": f"TS {role.title()} {tag}", "email": f"ts.{tag}@company.com", "password": "Welcome@123",
            "role": role, "designation": "QA", "monthly_salary": salary, "reporting_manager_id": manager_id}
    r = client.post("/api/employees", headers=auth(admin_token), json=body)
    assert r.status_code == 201, r.text
    person = r.json()
    person["token"] = do_login(client, (body["email"], body["password"]))["access_token"]
    return person


@pytest.fixture
def team(client, admin_token):
    """{manager, worker (reports to manager), loner (no manager), today, prev_last}."""
    made = []
    boss = new_person(client, admin_token, "manager")
    made.append(boss)
    worker = new_person(client, admin_token, manager_id=boss["id"])
    loner = new_person(client, admin_token)
    made += [worker, loner]
    today = _today(client, worker["token"])
    yield {"boss": boss, "worker": worker, "loner": loner, "today": today,
           "prev_last": today.replace(day=1) - timedelta(days=1)}
    for p in made:
        if client.delete(f"/api/employees/{p['id']}", headers=auth(admin_token)).status_code != 204:
            client.put(f"/api/employees/{p['id']}", headers=auth(admin_token), json={"is_active": False})


def ask(client, who, day, login="09:55", logout="19:05", lunch=None, reason="Face camera was down"):
    return client.post("/api/attendance/corrections", headers=auth(who["token"]), json={
        "date": day.isoformat(), "login_time": login, "lunch_time": lunch, "logout_time": logout, "reason": reason})


def day_row(client, admin_token, emp_id, day):
    rows = client.get(f"/api/attendance/daily-punches?date={day}", headers=auth(admin_token)).json()["punches"]
    return next(r for r in rows if r["employee_id"] == emp_id)


# ── Corrections ──────────────────────────────────────────────────────────────

def test_request_and_manager_approval(client, admin_token, team):
    boss, worker = team["boss"], team["worker"]
    yesterday = team["today"] - timedelta(days=1)
    r = ask(client, worker, yesterday)
    assert r.status_code == 201, r.text
    c = r.json()
    assert c["status"] == "pending" and c["login_time"] == "09:55"

    queue = client.get("/api/attendance/corrections?scope=team&status=pending", headers=auth(boss["token"])).json()
    assert [q["id"] for q in queue] == [c["id"]]
    notes = client.get("/api/notifications/me", headers=auth(boss["token"])).json()["notifications"]
    assert any(n["category"] == "attendance" and worker["name"] in n["message"] for n in notes)

    r = client.post(f"/api/attendance/corrections/{c['id']}/approve", headers=auth(boss["token"]),
                    json={"note": "Confirmed with security"})
    assert r.status_code == 200 and r.json()["status"] == "approved"
    row = day_row(client, admin_token, worker["id"], yesterday)
    assert (row["check_in"], row["check_out"]) == ("09:55", "19:05")
    mine = client.get("/api/attendance/corrections?scope=mine", headers=auth(worker["token"])).json()
    assert mine[0]["decision_note"] == "Confirmed with security"

    audit = client.get("/api/audit/logs?action=correction_approved&limit=50", headers=auth(admin_token)).json()["logs"]
    assert any((a.get("details") or {}).get("correction_id") == c["id"] for a in audit)


def test_who_may_decide(client, admin_token, alice_token, team):
    boss, worker, loner = team["boss"], team["worker"], team["loner"]
    day = team["today"] - timedelta(days=2)
    c_loner = ask(client, loner, day).json()
    c_worker = ask(client, worker, day).json()
    # An employee can't decide or see the queue
    assert client.post(f"/api/attendance/corrections/{c_worker['id']}/approve", headers=auth(worker["token"]),
                       json={}).status_code == 403
    assert client.get("/api/attendance/corrections?scope=team", headers=auth(worker["token"])).status_code == 403
    # The manager only for his own report
    assert client.post(f"/api/attendance/corrections/{c_loner['id']}/approve", headers=auth(boss["token"]),
                       json={}).status_code == 403
    carol = do_login(client, ("carol@company.com", "employee123"))["access_token"]
    assert client.post(f"/api/attendance/corrections/{c_worker['id']}/reject", headers=auth(carol),
                       json={}).status_code == 403
    # HR decides anyone's; a decided request can't be decided again
    assert client.post(f"/api/attendance/corrections/{c_loner['id']}/reject", headers=auth(admin_token),
                       json={"note": "No evidence"}).json()["status"] == "rejected"
    assert client.post(f"/api/attendance/corrections/{c_loner['id']}/approve", headers=auth(admin_token),
                       json={}).status_code == 400
    # The worker withdraws theirs; someone else can't
    assert client.post(f"/api/attendance/corrections/{c_worker['id']}/cancel",
                       headers=auth(alice_token)).status_code == 403
    assert client.post(f"/api/attendance/corrections/{c_worker['id']}/cancel",
                       headers=auth(worker["token"])).json()["status"] == "cancelled"


def test_request_rules(client, team):
    worker, today = team["worker"], team["today"]
    assert ask(client, worker, today + timedelta(days=1)).status_code == 400
    assert ask(client, worker, today - timedelta(days=40)).status_code == 400
    assert ask(client, worker, today - timedelta(days=3), login="19:00", logout="10:00").status_code == 400
    assert ask(client, worker, today - timedelta(days=3), reason="x").status_code == 422
    assert ask(client, worker, today - timedelta(days=3)).status_code == 201
    assert ask(client, worker, today - timedelta(days=3), login="09:00").status_code == 409


# ── Sign-off, locks, payroll warning ─────────────────────────────────────────

def test_sign_off_locks_the_month_until_hr_reopens(client, admin_token, team):
    boss, worker, prev_last = team["boss"], team["worker"], team["prev_last"]
    y, m = prev_last.year, prev_last.month
    r = client.post("/api/attendance/log", headers=auth(admin_token), json={
        "employee_id": worker["id"], "date": prev_last.isoformat(), "login_time": f"{prev_last}T10:00:00",
        "logout_time": f"{prev_last}T19:00:00", "active_minutes": 480, "idle_minutes": 0})
    assert r.status_code == 200, r.text
    pay = client.post(f"/api/payroll/compute/{worker['id']}/{m}/{y}", headers=auth(admin_token), json={})
    assert pay.status_code == 200 and "not signed off" in pay.json()["warnings"][0]

    # Only an ended month; only your own reports
    assert client.post("/api/timesheets/sign", headers=auth(boss["token"]), json={
        "year": team["today"].year, "month": team["today"].month, "employee_ids": [worker["id"]]}).status_code == 400
    assert client.post("/api/timesheets/sign", headers=auth(boss["token"]), json={
        "year": y, "month": m, "employee_ids": [team["loner"]["id"]]}).status_code == 403
    r = client.post("/api/timesheets/sign", headers=auth(boss["token"]),
                    json={"year": y, "month": m, "employee_ids": [worker["id"]]})
    assert r.status_code == 200 and r.json()["signed"] == 1

    sheet = client.get(f"/api/timesheets?year={y}&month={m}", headers=auth(boss["token"])).json()
    mine = next(row for row in sheet["rows"] if row["employee_id"] == worker["id"])
    assert mine["signed"] and mine["signed_by"] == boss["name"] and mine["present"] >= 1
    assert not sheet["can_reopen"]

    # Locked: HR's edit, the manual log and a correction request are refused
    edit = client.put("/api/attendance/day", headers=auth(admin_token), json={
        "employee_id": worker["id"], "date": prev_last.isoformat(), "login_time": "09:00", "logout_time": "19:00"})
    assert edit.status_code == 409 and "signed off" in edit.json()["detail"]
    assert client.post("/api/attendance/log", headers=auth(admin_token), json={
        "employee_id": worker["id"], "date": prev_last.isoformat(), "active_minutes": 1, "idle_minutes": 0}).status_code == 409
    assert ask(client, worker, prev_last).status_code == 409
    assert day_row(client, admin_token, worker["id"], prev_last)["locked"] is True
    assert client.post(f"/api/payroll/compute/{worker['id']}/{m}/{y}", headers=auth(admin_token),
                       json={}).json()["warnings"] == []

    # Only HR reopens
    assert client.post("/api/timesheets/reopen", headers=auth(boss["token"]),
                       json={"year": y, "month": m, "employee_ids": [worker["id"]]}).status_code == 403
    r = client.post("/api/timesheets/reopen", headers=auth(admin_token),
                    json={"year": y, "month": m, "employee_ids": [worker["id"]], "reason": "Late correction"})
    assert r.json() == {"reopened": 1}
    assert ask(client, worker, prev_last, login="09:45").status_code == 201
    for action in ("timesheet_signed", "timesheet_reopened"):
        assert client.get(f"/api/audit/logs?action={action}&limit=5", headers=auth(admin_token)).json()["logs"]


def test_employees_cannot_use_timesheets(client, alice_token):
    assert client.get("/api/timesheets?year=2026&month=1", headers=auth(alice_token)).status_code == 403
    assert client.post("/api/timesheets/sign", headers=auth(alice_token),
                       json={"year": 2026, "month": 1, "employee_ids": [1]}).status_code == 403
    assert client.get("/api/timeguard/exceptions", headers=auth(alice_token)).status_code == 403
    me = client.get("/api/auth/me", headers=auth(alice_token)).json()["permissions"]
    assert "team.timesheet.approve" not in me


# ── TimeGuard ────────────────────────────────────────────────────────────────

def test_exceptions_review_and_summary(client, admin_token, team):
    boss, worker = team["boss"], team["worker"]
    day = team["today"] - timedelta(days=1)
    # A check-in with no check-out on a past day: "missing check-out"
    r = client.post("/api/attendance/log", headers=auth(admin_token), json={
        "employee_id": worker["id"], "date": day.isoformat(), "login_time": f"{day}T10:00:00",
        "active_minutes": 0, "idle_minutes": 0})
    assert r.status_code == 200, r.text

    q = f"/api/timeguard/exceptions?start={day}&end={day}"
    mine = client.get(q, headers=auth(boss["token"])).json()["exceptions"]
    exc = next(e for e in mine if e["employee_id"] == worker["id"] and e["rule"] == "missing_checkout")
    assert exc["severity"] == "medium" and "never checked out" in exc["detail"]
    assert all(e["employee_id"] == worker["id"] for e in mine)          # the manager's team only
    carol = do_login(client, ("carol@company.com", "employee123"))["access_token"]
    assert all(e["employee_id"] != worker["id"]
               for e in client.get(q, headers=auth(carol)).json()["exceptions"])

    r = client.post("/api/timeguard/review", headers=auth(boss["token"]), json={
        "key": exc["key"], "employee_id": worker["id"], "status": "ok", "note": "Left via the side gate"})
    assert r.status_code == 200
    assert all(e["key"] != exc["key"] for e in client.get(q, headers=auth(boss["token"])).json()["exceptions"])
    reviewed = client.get(q + "&status=all", headers=auth(admin_token)).json()["exceptions"]
    assert next(e for e in reviewed if e["key"] == exc["key"])["review"]["status"] == "ok"
    assert client.post("/api/timeguard/review", headers=auth(worker["token"]), json={
        "key": exc["key"], "employee_id": worker["id"], "status": "open"}).status_code == 403

    s = client.post("/api/timeguard/summary", headers=auth(admin_token),
                    json={"start": day.isoformat(), "end": day.isoformat()}).json()
    assert isinstance(s["ai"], bool) and s["summary"]
