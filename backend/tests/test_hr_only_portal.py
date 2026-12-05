"""PORTAL_MODE=hr_only: only the HR team signs in to the web portal.

Runs only against an hr_only backend (the default); conftest skips it
otherwise. Employees and managers are records: they can't sign in or browse,
except the desktop attendance agent, whose token reaches attendance logging
and nothing else. "Request access" files a request an HR Head must approve.
"""

import time
import uuid

import pytest

from conftest import auth, do_login

pytestmark = pytest.mark.hr_only

HR_ONLY_MSG = "This portal is for the HR team"


def login(client, email, password, **headers):
    return client.post("/api/auth/login", json={"email": email, "password": password}, headers=headers)


def register(client, payload):
    """POST /register, waiting out its 5-per-minute rate limit once if needed."""
    for _ in range(2):
        r = client.post("/api/auth/register", json=payload)
        if r.status_code != 429:
            return r
        time.sleep(61)
    return r


def request_payload():
    tag = uuid.uuid4().hex[:8]
    return {"name": f"HR Applicant {tag}", "email": f"hr.applicant.{tag}@company.com",
            "password": "Applicant@2026", "department": "HR", "designation": "HR Executive"}


@pytest.fixture
def deactivate_after(client, admin_token):
    """Clean up accounts a test created. A still-pending request is REJECTED
    (deactivating it would leave it sitting in the HR Head's queue); an
    approved one is deactivated so it can no longer sign in."""
    ids = []
    yield ids
    for i in filter(None, ids):
        if client.post(f"/api/access-requests/{i}/reject", headers=auth(admin_token)).status_code == 404:
            client.put(f"/api/employees/{i}", headers=auth(admin_token), json={"is_active": False})


def pending_id(client, admin_token, email):
    rows = client.get("/api/access-requests", headers=auth(admin_token)).json()["requests"]
    return next((r["id"] for r in rows if r["email"] == email), None)


class TestWhoSignsIn:
    def test_mode_is_advertised(self, client):
        assert client.get("/api/auth/portal-config").json()["portal_mode"] == "hr_only"

    def test_hr_head_signs_in(self, client, admin_token):
        assert client.get("/api/auth/me", headers=auth(admin_token)).json()["role"] == "admin"

    @pytest.mark.parametrize("email", ["alice@company.com", "bob@company.com", "carol@company.com"])
    def test_employees_and_managers_cannot_sign_in(self, client, email):
        r = login(client, email, "employee123")
        assert r.status_code == 403
        assert HR_ONLY_MSG in r.json()["detail"]


class TestDesktopAgent:
    """Attendance tracking must keep working even though employees can't browse."""

    @pytest.fixture(scope="class")
    def agent(self, client):
        r = login(client, "alice@company.com", "employee123", **{"X-Client": "desktop-agent"})
        assert r.status_code == 200, r.text
        return r.json()

    def test_agent_can_upload_attendance(self, client, agent):
        from datetime import date
        r = client.post("/api/attendance/log", headers=auth(agent["access_token"]), json={
            "employee_id": agent["employee_id"], "date": date.today().isoformat(),
            "active_minutes": 1, "idle_minutes": 0,
        })
        assert r.status_code == 200, r.text
        # Go-live Stage 3: an agent (the employee) sends today only; a past day is a correction for HR
        r = client.post("/api/attendance/log", headers=auth(agent["access_token"]), json={
            "employee_id": agent["employee_id"], "date": "2025-01-04", "active_minutes": 1, "idle_minutes": 0,
        })
        assert r.status_code == 403

    @pytest.mark.parametrize("path", ["/api/auth/me", "/api/employees", "/api/payroll/2", "/api/leaves/balance/2"])
    def test_agent_token_reaches_nothing_else(self, client, agent, path):
        r = client.get(path, headers=auth(agent["access_token"]))
        assert r.status_code == 403
        assert HR_ONLY_MSG in r.json()["detail"]


# Roadmap 18 D: a request is filed only with the code sent to the email, which a live stack can't
# hand to a test (only its hash is kept). The request itself (202, inactive, waiting) is tested
# in-process (tests/test_twostep.py); approving / rejecting needs a request, so these wait for a
# stack that can read its email codes.
NEEDS_EMAIL_CODE = pytest.mark.skip(reason="roadmap 18: registering needs the email code, unreadable on a live "
                                           "stack; covered in-process by tests/test_twostep.py")


class TestRequestAccess:
    def test_request_without_the_email_code_is_refused(self, client, admin_token):
        payload = request_payload()
        r = register(client, payload)
        assert r.status_code == 422, r.text
        assert pending_id(client, admin_token, payload["email"]) is None

    @NEEDS_EMAIL_CODE
    def test_request_waits_for_approval(self, client, admin_token, deactivate_after):
        payload = request_payload()
        r = register(client, payload)
        assert r.status_code == 202, r.text
        assert r.json()["status"] == "pending"
        assert "access_token" not in r.json()

        r = login(client, payload["email"], payload["password"])
        assert r.status_code == 403
        assert "waiting for approval" in r.json()["detail"]

        request_id = pending_id(client, admin_token, payload["email"])
        assert request_id, "request not listed for the HR Head"
        deactivate_after.append(request_id)

    @NEEDS_EMAIL_CODE
    def test_approved_request_becomes_hr_head(self, client, admin_token, deactivate_after):
        payload = request_payload()
        register(client, payload)
        request_id = pending_id(client, admin_token, payload["email"])
        deactivate_after.append(request_id)

        r = client.post(f"/api/access-requests/{request_id}/approve", headers=auth(admin_token))
        assert r.status_code == 200, r.text

        session = do_login(client, (payload["email"], payload["password"]))
        assert session["role"] == "admin"
        assert pending_id(client, admin_token, payload["email"]) is None

    @NEEDS_EMAIL_CODE
    def test_rejected_request_cannot_sign_in(self, client, admin_token, deactivate_after):
        payload = request_payload()
        register(client, payload)
        request_id = pending_id(client, admin_token, payload["email"])
        deactivate_after.append(request_id)

        assert client.post(f"/api/access-requests/{request_id}/reject", headers=auth(admin_token)).status_code == 200
        assert login(client, payload["email"], payload["password"]).status_code == 403
        assert pending_id(client, admin_token, payload["email"]) is None

    @NEEDS_EMAIL_CODE
    def test_duplicate_request_rejected(self, client, admin_token, deactivate_after):
        payload = request_payload()
        register(client, payload)
        deactivate_after.append(pending_id(client, admin_token, payload["email"]))
        again = register(client, payload)
        assert again.status_code == 400
        assert "already waiting" in again.json()["detail"]

    def test_request_cannot_take_over_an_existing_account(self, client):
        payload = request_payload() | {"email": "alice@company.com"}
        assert register(client, payload).status_code == 422      # the email code comes first

    def test_approve_unknown_request_is_404(self, client, admin_token):
        assert client.post("/api/access-requests/999999/approve", headers=auth(admin_token)).status_code == 404
