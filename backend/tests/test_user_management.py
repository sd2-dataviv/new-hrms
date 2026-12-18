"""Creating users and assigning roles — the HR Head's "Create user" flow.

Covers what the form relies on (all three roles, department linking, first
sign-in) and the guard rails around it: only the HR Head creates users,
employees cannot re-place themselves in the organisation, and an HR Head cannot
lock themselves out.
"""

import uuid

import pytest

from conftest import add_department, auth, do_login, unique_name


def new_user_payload(role="employee", **extra):
    tag = uuid.uuid4().hex[:8]
    return {
        "name": f"Test User {tag}",
        "email": f"test.{tag}@company.com",
        "password": "Welcome@123",
        "role": role,
        "designation": "Tester",
        **extra,
    }


def remove_user(client, admin_token, user_id):
    """Delete the test user; if history (tokens, audit rows) pins the row,
    deactivate instead so it cannot sign in."""
    r = client.delete(f"/api/employees/{user_id}", headers=auth(admin_token))
    if r.status_code != 204:
        client.put(f"/api/employees/{user_id}", headers=auth(admin_token), json={"is_active": False})


@pytest.fixture
def created(client, admin_token):
    """Track users a test creates and remove them afterwards."""
    ids = []
    yield ids
    for user_id in ids:
        remove_user(client, admin_token, user_id)


class TestCreateUser:
    @pytest.mark.parametrize("role", ["admin", "manager", "employee"])
    def test_hr_head_can_create_every_role(self, client, admin_token, created, role):
        r = client.post("/api/employees", headers=auth(admin_token), json=new_user_payload(role))
        assert r.status_code == 201, r.text
        created.append(r.json()["id"])
        assert r.json()["role"] == role

    def test_new_user_can_sign_in_with_their_role(self, client, admin_token, created):
        payload = new_user_payload("manager")
        r = client.post("/api/employees", headers=auth(admin_token), json=payload)
        assert r.status_code == 201, r.text
        created.append(r.json()["id"])

        session = do_login(client, (payload["email"], payload["password"]))
        me = client.get("/api/auth/me", headers=auth(session["access_token"])).json()
        assert me["role"] == "manager"
        assert "team.read" in me["permissions"]

    def test_department_is_linked_not_just_named(self, client, admin_token, created):
        """A typed department name must join a real Department,
        otherwise the person is missing from its roster and headcount."""
        dept_name = unique_name("Dept")
        refused = client.post("/api/employees", headers=auth(admin_token), json=new_user_payload(department=dept_name))
        assert refused.status_code == 422                       # no new department from a typo
        add_department(client, admin_token, dept_name)
        r = client.post("/api/employees", headers=auth(admin_token),
                        json=new_user_payload(department=dept_name))
        assert r.status_code == 201, r.text
        user_id = r.json()["id"]
        created.append(user_id)

        depts = client.get("/api/departments", headers=auth(admin_token)).json()["departments"]
        dept = next((d for d in depts if d["name"] == dept_name), None)
        assert dept is not None, "department was not created"
        members = client.get(f"/api/departments/{dept['id']}/members", headers=auth(admin_token)).json()["members"]
        assert user_id in [m["id"] for m in members]

    def test_email_is_normalised(self, client, admin_token, created):
        payload = new_user_payload()
        payload["email"] = payload["email"].upper()
        r = client.post("/api/employees", headers=auth(admin_token), json=payload)
        assert r.status_code == 201, r.text
        created.append(r.json()["id"])
        assert r.json()["email"] == payload["email"].lower()

    def test_duplicate_email_rejected(self, client, admin_token, created):
        payload = new_user_payload()
        first = client.post("/api/employees", headers=auth(admin_token), json=payload)
        created.append(first.json()["id"])
        again = client.post("/api/employees", headers=auth(admin_token), json=payload)
        assert again.status_code == 400

    def test_short_password_rejected(self, client, admin_token):
        r = client.post("/api/employees", headers=auth(admin_token),
                        json=new_user_payload(password="short"))
        assert r.status_code == 422

    def test_unknown_role_rejected(self, client, admin_token):
        r = client.post("/api/employees", headers=auth(admin_token),
                        json=new_user_payload(role="superuser"))
        assert r.status_code == 422

    def test_creation_is_audited(self, client, admin_token, created):
        payload = new_user_payload()
        r = client.post("/api/employees", headers=auth(admin_token), json=payload)
        created.append(r.json()["id"])
        logs = client.get("/api/audit/logs", headers=auth(admin_token),
                          params={"action": "employee_created"}).json()
        rows = logs.get("logs", logs) if isinstance(logs, dict) else logs
        assert any(payload["email"] in str(row) for row in rows), "no employee_created audit entry"


class TestWhoCanCreate:
    def test_employee_cannot_create_users(self, client, alice_token):
        r = client.post("/api/employees", headers=auth(alice_token), json=new_user_payload())
        assert r.status_code == 403

    def test_manager_cannot_create_users(self, client):
        token = do_login(client, ("carol@company.com", "employee123"))["access_token"]
        r = client.post("/api/employees", headers=auth(token), json=new_user_payload())
        assert r.status_code == 403


class TestSelfServiceLimits:
    def test_employee_cannot_move_their_own_reporting_line(self, client, alice_token, alice_id, admin_token, admin_id):
        before = client.get(f"/api/employees/{alice_id}", headers=auth(admin_token)).json()
        client.put(f"/api/employees/{alice_id}", headers=auth(alice_token),
                   json={"reporting_manager_id": admin_id, "department": "Shadow Dept",
                         "designation": "CEO", "role": "admin", "monthly_salary": 999999})
        after = client.get(f"/api/employees/{alice_id}", headers=auth(admin_token)).json()
        for field in ("reporting_manager_id", "department", "designation", "role", "monthly_salary"):
            assert after[field] == before[field], f"employee changed their own {field}"

    def test_employee_can_update_personal_details(self, client, alice_token, alice_id, admin_token):
        before = client.get(f"/api/employees/{alice_id}", headers=auth(admin_token)).json()
        # Language stays self-service ...
        r = client.put(f"/api/employees/{alice_id}", headers=auth(alice_token), json={"language": "hi"})
        assert r.status_code == 200 and r.json()["language"] == "hi"
        client.put(f"/api/employees/{alice_id}", headers=auth(alice_token), json={"language": before.get("language") or "en"})
        # ... but a new phone goes to HR first (Phase 14 F: My profile → Ask to change)
        r = client.put(f"/api/employees/{alice_id}", headers=auth(alice_token), json={"phone": "+919876500000"})
        assert r.status_code == 422
        assert client.get(f"/api/employees/{alice_id}", headers=auth(admin_token)).json()["phone"] == before["phone"]


class TestHrHeadCannotLockThemselvesOut:
    def test_cannot_demote_self(self, client, admin_token, admin_id):
        r = client.put(f"/api/employees/{admin_id}", headers=auth(admin_token), json={"role": "employee"})
        assert r.status_code == 400
        assert client.get("/api/auth/me", headers=auth(admin_token)).json()["role"] == "admin"

    def test_cannot_deactivate_self(self, client, admin_token, admin_id):
        r = client.put(f"/api/employees/{admin_id}", headers=auth(admin_token), json={"is_active": False})
        assert r.status_code == 400

    def test_can_still_promote_someone_else(self, client, admin_token, created):
        r = client.post("/api/employees", headers=auth(admin_token), json=new_user_payload())
        user_id = r.json()["id"]
        created.append(user_id)
        r = client.put(f"/api/employees/{user_id}", headers=auth(admin_token), json={"role": "manager"})
        assert r.status_code == 200
        assert r.json()["role"] == "manager"
