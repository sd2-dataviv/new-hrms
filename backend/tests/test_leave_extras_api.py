"""Phase 5 A over HTTP against the running stack: two-level approval, short
leave, comp-off, weekly-off scheduler, year-end carry-forward.

    HR_API_URL=http://localhost:8031 pytest tests/test_leave_extras_api.py
    HR_API_URL=http://localhost:8032 pytest -m hr_only tests/test_leave_extras_api.py

Each test makes its own manager and staff member (retired afterwards).
"""
import uuid
from datetime import date, timedelta

import pytest

from conftest import auth, do_login


def next_monday(weeks=0):
    d = date.today() + timedelta(days=1)
    while d.weekday() != 0:
        d += timedelta(days=1)
    return d + timedelta(weeks=weeks)


@pytest.fixture
def team(client, admin_token):
    """A manager and one report, both signed in (all-roles portal)."""
    made, tag = [], uuid.uuid4().hex[:8]

    def make(role, manager_id=None, sign_in=True):
        body = {"name": f"Leave {role.title()} {tag}", "email": f"leave.{role}.{tag}@company.com",
                "password": "Welcome@123", "role": role, "designation": role, "reporting_manager_id": manager_id}
        r = client.post("/api/employees", headers=auth(admin_token), json=body)
        assert r.status_code == 201, r.text
        made.append(r.json()["id"])
        emp = r.json()
        if sign_in:
            emp["token"] = do_login(client, (body["email"], body["password"]))["access_token"]
        return emp
    yield make
    for eid in reversed(made):
        if client.delete(f"/api/employees/{eid}", headers=auth(admin_token)).status_code != 204:
            client.put(f"/api/employees/{eid}", headers=auth(admin_token), json={"is_active": False})


def request(client, who, **body):
    return client.post("/api/leaves/request", headers=auth(who["token"]), json=body)


def test_long_leave_goes_manager_then_hr(client, admin_token, team):
    boss = team("manager")
    staff = team("employee", boss["id"])
    mon = next_monday(1)
    r = request(client, staff, leave_type="casual", start_date=str(mon), end_date=str(mon + timedelta(days=3)))
    assert r.status_code == 201, r.text
    lid = r.json()["id"]
    r = client.put(f"/api/leaves/{lid}/approve", headers=auth(boss["token"]))
    assert r.status_code == 200 and r.json()["status"] == "pending_hr" and r.json()["manager_approved_by"] == boss["id"]
    assert client.put(f"/api/leaves/{lid}/approve", headers=auth(boss["token"])).status_code == 403
    assert any(x["id"] == lid for x in client.get("/api/leaves/pending", headers=auth(admin_token)).json())
    r = client.put(f"/api/leaves/{lid}/approve", headers=auth(admin_token))
    assert r.status_code == 200 and r.json()["status"] == "approved"
    logs = client.get("/api/audit/logs?action=leave_manager_approved&limit=5", headers=auth(admin_token)).json()["logs"]
    assert logs


def test_short_leave_hours_and_allowance(client, team):
    staff = team("employee")
    mon = next_monday(1)
    r = request(client, staff, leave_type="short", start_date=str(mon), end_date=str(mon),
                start_time="10:00", end_time="12:30", reason="Bank")
    assert r.status_code == 201, r.text
    assert r.json()["hours"] == 2.5 and r.json()["days_requested"] == 0
    again = request(client, staff, leave_type="short", start_date=str(mon + timedelta(days=1)),
                    end_date=str(mon + timedelta(days=1)), start_time="16:00", end_time="19:00")
    if (mon + timedelta(days=1)).month == mon.month:
        assert again.status_code == 400 and "left in" in again.json()["detail"]
    extras = client.get(f"/api/leaves/extras/{staff['id']}", headers=auth(staff["token"])).json()
    assert extras["short"]["hours_per_month"] == 4


def test_comp_off_claim_approve_and_use(client, admin_token, team):
    boss = team("manager")
    staff = team("employee", boss["id"])
    sunday = date.today() - timedelta(days=(date.today().weekday() + 1) % 7 or 7)       # the last Sunday
    r = client.post("/api/attendance/log", headers=auth(admin_token), json={
        "employee_id": staff["id"], "date": str(sunday), "login_time": f"{sunday}T10:00:00",
        "logout_time": f"{sunday}T19:00:00"})
    assert r.status_code == 200, r.text
    eligible = client.get("/api/leaves/comp-off/eligible", headers=auth(staff["token"])).json()
    assert [(e["date"], e["days"]) for e in eligible] == [(str(sunday), 1.0)]
    c = client.post("/api/leaves/comp-off/claim", headers=auth(staff["token"]), json={"worked_date": str(sunday)})
    assert c.status_code == 201, c.text
    cid = c.json()["id"]
    assert client.post(f"/api/leaves/comp-off/{cid}/approve", headers=auth(staff["token"]), json={}).status_code == 403
    team_claims = client.get("/api/leaves/comp-off?scope=team&status=pending", headers=auth(boss["token"])).json()
    assert [x["id"] for x in team_claims] == [cid]
    assert client.post(f"/api/leaves/comp-off/{cid}/approve", headers=auth(boss["token"]), json={}).status_code == 200
    assert client.get(f"/api/leaves/extras/{staff['id']}", headers=auth(staff["token"])).json()["comp_off"]["remaining_days"] == 1

    use = next_monday(1)
    r = request(client, staff, leave_type="comp_off", start_date=str(use), end_date=str(use))
    assert r.status_code == 201, r.text
    assert client.put(f"/api/leaves/{r.json()['id']}/approve", headers=auth(boss["token"])).json()["status"] == "approved"
    assert client.get(f"/api/leaves/extras/{staff['id']}", headers=auth(staff["token"])).json()["comp_off"]["remaining_days"] == 0
    more = request(client, staff, leave_type="comp_off", start_date=str(use + timedelta(days=1)),
                   end_date=str(use + timedelta(days=1)))
    assert more.status_code == 400 and "Not enough comp-off" in more.json()["detail"]


def _weekly_off(client, token, staff, sunday):
    r = client.put("/api/shifts/roster/weekly-off", headers=auth(token),
                   json={"employee_id": staff["id"], "date": str(sunday), "is_off": False})
    assert r.status_code == 200, r.text
    assert r.json() == {"employee_id": staff["id"], "date": str(sunday), "is_off": False, "override": "working"}
    monday = sunday - timedelta(days=6)
    return client.get(f"/api/shifts/roster?start={monday}&days=7", headers=auth(token)).json()


def test_weekly_off_can_be_moved_for_one_person(client, admin_token, alice_token, team):
    boss = team("manager")
    staff = team("employee", boss["id"])
    sunday = next_monday(2) - timedelta(days=1)
    roster = _weekly_off(client, admin_token, staff, sunday)
    cell = next(c for row in roster["rows"] if row["employee_id"] == staff["id"]
                for c in row["cells"] if c["date"] == str(sunday))
    assert cell["is_off"] is False and cell["override"] == "working"
    r = client.put("/api/shifts/roster/weekly-off", headers=auth(boss["token"]),             # their manager may too
                   json={"employee_id": staff["id"], "date": str(sunday), "is_off": None})
    assert r.status_code == 200 and r.json()["is_off"] is True and r.json()["override"] is None
    assert client.put("/api/shifts/roster/weekly-off", headers=auth(alice_token),
                      json={"employee_id": staff["id"], "date": str(sunday), "is_off": False}).status_code == 403


def test_year_end_is_hr_only(client, admin_token, alice_token):
    year = date.today().year + 1
    assert client.post("/api/leaves/year-end", headers=auth(alice_token), json={"year": year}).status_code == 403
    r = client.post("/api/leaves/year-end", headers=auth(admin_token), json={"year": year})
    assert r.status_code == 200 and r.json()["from_year"] == year - 1 and r.json()["caps"]["earned"] == 30
    assert client.post("/api/leaves/year-end", headers=auth(admin_token), json={"year": 1999}).status_code == 400


@pytest.mark.hr_only
def test_hr_runs_year_end_and_moves_weekly_offs_in_the_hr_only_portal(client, admin_token, team):
    staff = team("employee", sign_in=False)                  # staff can't sign in here; HR manages them
    _weekly_off(client, admin_token, staff, next_monday(2) - timedelta(days=1))
    r = client.post("/api/leaves/year-end", headers=auth(admin_token), json={"year": date.today().year + 1})
    assert r.status_code == 200
