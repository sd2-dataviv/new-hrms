"""The core guarantee: an employee reaches only their own data; an admin reaches all.

Every case here corresponds to something verified by hand during the RBAC work.
The point of the file is that it stays verified without anyone re-running that
audit by hand.
"""

from datetime import date

import pytest

from conftest import auth

# Routes that take an employee id in the path. An employee must be able to read
# their own and must be refused someone else's.
OWNED_ROUTES = [
    "/api/employees/{id}",
    "/api/payroll/{id}",
    "/api/leaves/balance/{id}",
    "/api/leaves/history/{id}",
    "/api/attendance/summary/{id}",
    "/api/documents/list/{id}",
    "/api/employees/{id}/documents",
]

# Organisation-wide routes: admin only, no exceptions.
ADMIN_ONLY_ROUTES = [
    "/api/employees",
    "/api/analytics/dashboard",
    "/api/analytics/productivity",
    "/api/analytics/anomalies",
    "/api/analytics/attrition",
    "/api/audit/logs",
    "/api/audit/security-events",
    "/api/leaves/pending",
    "/api/tasks",
    "/api/alerts/preview",
]

# Personal analytics: reachable by any authenticated user, subject taken from
# the JWT. These accept no employee id at all — that is the design.
SELF_ROUTES = [
    "/api/analytics/me/summary",
    "/api/analytics/me/attendance",
    "/api/analytics/me/trend",
    "/api/analytics/me/leave",
    "/api/analytics/me/activity",
    "/api/tasks/me",
    "/api/notifications/me",
    "/api/notifications/me/unread-count",
]


class TestEmployeeCannotReachOthers:
    @pytest.mark.parametrize("route", OWNED_ROUTES)
    def test_denied_for_another_employee(self, client, alice_token, bob_id, route):
        r = client.get(route.format(id=bob_id), headers=auth(alice_token))
        assert r.status_code == 403, f"{route} leaked to a non-owner: {r.status_code}"

    @pytest.mark.parametrize("route", OWNED_ROUTES)
    def test_allowed_for_self(self, client, alice_token, alice_id, route):
        r = client.get(route.format(id=alice_id), headers=auth(alice_token))
        assert r.status_code == 200, f"{route} refused the owner: {r.status_code} {r.text[:120]}"

    def test_monthly_report_requires_ownership(self, client, alice_token, alice_id, bob_id):
        # Regression guard: this endpoint needs query params, so a naive probe
        # returns 422 and looks like a pass without ever testing authorization.
        params = {"month": 7, "year": 2026}
        own = client.get(f"/api/attendance/monthly-report/{alice_id}",
                         params=params, headers=auth(alice_token))
        other = client.get(f"/api/attendance/monthly-report/{bob_id}",
                           params=params, headers=auth(alice_token))
        assert own.status_code == 200
        assert other.status_code == 403

    def test_upload_to_another_employee_denied(self, client, alice_token, bob_id):
        # Same trap: without a valid multipart body this 422s before authz runs.
        r = client.post(
            f"/api/employees/{bob_id}/upload-document",
            headers=auth(alice_token),
            files={"file": ("probe.pdf", b"%PDF-1.4 probe", "application/pdf")},
            data={"document_label": "aadhaar"},
        )
        assert r.status_code == 403

    def test_payroll_record_ownership_uses_record_owner(self, client, alice_token, admin_token, bob_id):
        """The record route takes a record id, not an employee id — ownership
        must be decided by the record's owner, not by anything the caller sends.

        The record is created here rather than skipping when none exists: a
        security test that quietly skips is worse than no test, because the
        suite still reports green.
        """
        records = client.get(f"/api/payroll/{bob_id}", headers=auth(admin_token)).json()
        if not records:
            # Payroll needs attendance in that month, so compute it for the most
            # recent month in which Bob actually has attendance — not a fixed
            # month that may be empty in this database.
            today = date.today()
            for back in range(12):
                m, y = (today.month - back - 1) % 12 + 1, today.year + (today.month - back - 1) // 12
                report = client.get(f"/api/attendance/monthly-report/{bob_id}",
                                    params={"month": m, "year": y}, headers=auth(admin_token)).json()
                if report.get("present_days"):
                    client.post(f"/api/payroll/compute/{bob_id}/{m}/{y}", headers=auth(admin_token), json={})
                    break
            records = client.get(f"/api/payroll/{bob_id}", headers=auth(admin_token)).json()
        assert records, "could not create a payroll record to probe with (no attendance in the last 12 months?)"

        record_id = records[0]["id"]
        assert client.get(f"/api/payroll/record/{record_id}", headers=auth(alice_token)).status_code == 403
        # ...and the owner's admin can still read it, proving the 403 is about
        # ownership rather than the record being unreadable.
        assert client.get(f"/api/payroll/record/{record_id}", headers=auth(admin_token)).status_code == 200


class TestAdminOnlyRoutes:
    @pytest.mark.parametrize("route", ADMIN_ONLY_ROUTES)
    def test_employee_refused(self, client, alice_token, route):
        r = client.get(route, headers=auth(alice_token))
        assert r.status_code == 403, f"{route} was reachable by an employee"

    @pytest.mark.parametrize("route", ADMIN_ONLY_ROUTES)
    def test_admin_allowed(self, client, admin_token, route):
        r = client.get(route, headers=auth(admin_token))
        assert r.status_code == 200, f"{route} refused an admin: {r.status_code}"


class TestSelfServiceRoutes:
    @pytest.mark.parametrize("route", SELF_ROUTES)
    def test_reachable_by_employee(self, client, alice_token, route):
        assert client.get(route, headers=auth(alice_token)).status_code == 200

    def test_summary_returns_only_the_caller(self, client, alice_token, alice_id):
        body = client.get("/api/analytics/me/summary", headers=auth(alice_token)).json()
        assert body["employee"]["id"] == alice_id

    def test_identity_cannot_be_overridden_by_query_param(self, client, alice_token, alice_id, bob_id):
        """Defence in depth: even if someone adds an employee_id param later,
        the response must still describe the caller."""
        body = client.get(f"/api/analytics/me/summary?employee_id={bob_id}",
                          headers=auth(alice_token)).json()
        assert body["employee"]["id"] == alice_id


class TestDocumentGeneration:
    """Regression guard for a real vulnerability: employees could issue
    themselves offer / experience / relieving letters on company letterhead."""

    @pytest.mark.parametrize("doc_type", ["offer_letter", "experience_letter", "relieving_letter"])
    def test_employee_cannot_generate_for_self(self, client, alice_token, alice_id, doc_type):
        r = client.post("/api/documents/generate", headers=auth(alice_token), json={
            "employee_id": alice_id, "document_type": doc_type,
            "position": "Senior Engineer", "start_date": "2026-08-01",
            "last_working_day": "2026-09-01",
        })
        assert r.status_code == 403
        assert "document.generate" in r.text

    def test_employee_cannot_generate_for_others(self, client, alice_token, bob_id):
        r = client.post("/api/documents/generate", headers=auth(alice_token), json={
            "employee_id": bob_id, "document_type": "offer_letter",
            "position": "Engineer", "start_date": "2026-08-01",
        })
        assert r.status_code == 403

    def test_html_to_pdf_is_equally_gated(self, client, alice_token):
        # Renders arbitrary HTML to PDF — leaving it open is the same forgery
        # by a longer route.
        r = client.post("/api/documents/from-html", headers=auth(alice_token),
                        json={"html": "<h1>Offer Letter</h1>"})
        assert r.status_code == 403

    def test_admin_can_generate(self, client, admin_token, alice_id):
        r = client.post("/api/documents/generate", headers=auth(admin_token), json={
            "employee_id": alice_id, "document_type": "offer_letter",
            "position": "Senior Engineer", "start_date": "2026-08-01",
        })
        assert r.status_code == 200
        assert r.content[:4] == b"%PDF"


class TestUnauthenticated:
    @pytest.mark.parametrize("route", ADMIN_ONLY_ROUTES + SELF_ROUTES)
    def test_no_token_is_rejected(self, client, route):
        assert client.get(route).status_code == 401
