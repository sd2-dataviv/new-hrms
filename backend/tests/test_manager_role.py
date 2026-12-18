"""Manager role: team-scoped access, and its limits.

The whole risk of this role is scope creep — a manager who can see one report
must not thereby see the organisation. Most of these tests assert what a
manager CANNOT do.

Fixture assumption: Carol (id 4) is a manager; Alice (2) and Bob (3) report to
her. Seeded by seed.py.
"""

import pytest

from conftest import auth, do_login, free_weekday, reject_if_pending

CAROL = ("carol@company.com", "employee123")


@pytest.fixture(scope="module")
def manager_token(client):
    return do_login(client, CAROL)["access_token"]


@pytest.fixture(scope="module")
def manager_id(client, manager_token):
    return client.get("/api/auth/me", headers=auth(manager_token)).json()["id"]


class TestManagerIdentity:
    def test_role_is_manager(self, client, manager_token):
        assert client.get("/api/auth/me", headers=auth(manager_token)).json()["role"] == "manager"

    def test_holds_team_permissions(self, client, manager_token):
        perms = client.get("/api/auth/me", headers=auth(manager_token)).json()["permissions"]
        for p in ("team.read", "team.analytics.read", "team.leave.approve", "team.task.assign"):
            assert p in perms

    def test_does_not_hold_org_permissions(self, client, manager_token):
        """The core containment property: team scope must not imply org scope."""
        perms = client.get("/api/auth/me", headers=auth(manager_token)).json()["permissions"]
        for forbidden in ("employee.read.all", "analytics.org.read", "audit.read",
                          "document.generate", "payroll.compute", "task.assign",
                          "notification.send", "employee.delete"):
            assert forbidden not in perms, f"manager wrongly holds {forbidden}"


class TestManagerSeesOwnTeam:
    def test_can_list_direct_reports(self, client, manager_token):
        body = client.get("/api/team/members", headers=auth(manager_token)).json()
        ids = [m["id"] for m in body["members"]]
        assert 2 in ids and 3 in ids
        assert body["team_size"] == len(ids)

    def test_team_listing_omits_salary(self, client, manager_token):
        body = client.get("/api/team/members", headers=auth(manager_token)).json()
        for m in body["members"]:
            assert "monthly_salary" not in m, "salary exposed to a manager"

    def test_can_read_a_direct_reports_attendance(self, client, manager_token):
        assert client.get("/api/attendance/summary/2", headers=auth(manager_token)).status_code == 200

    def test_can_read_a_direct_reports_leave_history(self, client, manager_token):
        assert client.get("/api/leaves/history/2", headers=auth(manager_token)).status_code == 200

    def test_team_member_detail_works_for_a_report(self, client, manager_token):
        body = client.get("/api/team/member/2", headers=auth(manager_token)).json()
        assert body["employee"]["id"] == 2
        assert "monthly_salary" not in body["employee"]

    def test_team_views_are_reachable(self, client, manager_token):
        for route in ("/api/team/attendance", "/api/team/tasks", "/api/team/leaves/pending"):
            assert client.get(route, headers=auth(manager_token)).status_code == 200


class TestManagerCannotEscapeTeamScope:
    def test_cannot_read_a_non_report(self, client, manager_token, outsider_id):
        assert client.get(f"/api/team/member/{outsider_id}", headers=auth(manager_token)).status_code == 403

    def test_cannot_read_a_non_reports_attendance(self, client, manager_token, outsider_id):
        assert client.get(f"/api/attendance/summary/{outsider_id}", headers=auth(manager_token)).status_code == 403

    def test_cannot_read_a_non_reports_leave(self, client, manager_token):
        assert client.get("/api/leaves/history/5", headers=auth(manager_token)).status_code == 403

    @pytest.mark.parametrize("route", [
        "/api/employees",
        "/api/analytics/dashboard",
        "/api/analytics/productivity",
        "/api/analytics/attrition",
        "/api/audit/logs",
        "/api/tasks",
        "/api/documents",
        "/api/leaves/pending",
    ])
    def test_cannot_reach_org_wide_routes(self, client, manager_token, route):
        assert client.get(route, headers=auth(manager_token)).status_code == 403, \
            f"manager reached org-wide route {route}"

    def test_cannot_read_a_reports_payroll(self, client, manager_token):
        """Compensation stays with HR — deliberately excluded from the role."""
        assert client.get("/api/payroll/2", headers=auth(manager_token)).status_code == 403

    def test_cannot_generate_documents(self, client, manager_token):
        r = client.post("/api/documents/generate", headers=auth(manager_token), json={
            "employee_id": 2, "document_type": "offer_letter",
            "position": "Engineer", "start_date": "2026-08-01",
        })
        assert r.status_code == 403


class TestManagerTaskAssignment:
    def test_can_assign_to_a_direct_report(self, client, manager_token):
        r = client.post("/api/tasks", headers=auth(manager_token), json={
            "employee_id": 2, "title": "Manager-assigned task", "priority": "low",
        })
        assert r.status_code == 201
        client.delete(f"/api/tasks/{r.json()['id']}", headers=auth(manager_token))

    def test_cannot_assign_outside_the_team(self, client, manager_token, outsider_id):
        r = client.post("/api/tasks", headers=auth(manager_token), json={
            "employee_id": outsider_id, "title": "Should be refused",
        })
        assert r.status_code == 403

    def test_cannot_delete_tasks(self, client, manager_token, admin_token):
        """Deletion stays admin-only — TASK_ASSIGN, which managers lack."""
        created = client.post("/api/tasks", headers=auth(admin_token), json={
            "employee_id": 2, "title": "admin-owned task",
        }).json()
        assert client.delete(f"/api/tasks/{created['id']}",
                             headers=auth(manager_token)).status_code == 403
        client.delete(f"/api/tasks/{created['id']}", headers=auth(admin_token))


class TestManagerLeaveApproval:
    @pytest.fixture
    def pending_leave(self, client, alice_token, alice_id, admin_token):
        day = free_weekday(client, alice_token, alice_id).isoformat()
        r = client.post("/api/leaves/request", headers=auth(alice_token), json={
            "leave_type": "casual", "start_date": day, "end_date": day, "reason": "personal",
        })
        # assert, never skip: a skipped authorization test reports green while
        # testing nothing.
        assert r.status_code in (200, 201), f"could not raise a leave request: {r.status_code} {r.text[:200]}"
        yield r.json()
        reject_if_pending(client, admin_token, r.json())

    def test_can_approve_a_direct_reports_leave(self, client, manager_token, pending_leave):
        r = client.put(f"/api/leaves/{pending_leave['id']}/approve", headers=auth(manager_token))
        assert r.status_code == 200
        # An unpaid (LOP) leave also needs HR after the manager (Phase 5): Alice's
        # balance for that year runs out over many test runs on the same stack.
        assert r.json()["status"] == ("pending_hr" if pending_leave["is_lop"] else "approved")

    def test_employee_cannot_approve_anything(self, client, alice_token, pending_leave):
        assert client.put(f"/api/leaves/{pending_leave['id']}/approve",
                          headers=auth(alice_token)).status_code == 403

    def test_manager_cannot_approve_their_own_leave(self, client, manager_token, manager_id, admin_token):
        """Holding the permission is not enough — self-approval must be blocked."""
        day = free_weekday(client, manager_token, manager_id).isoformat()
        own = client.post("/api/leaves/request", headers=auth(manager_token), json={
            "leave_type": "casual", "start_date": day, "end_date": day, "reason": "personal",
        })
        assert own.status_code in (200, 201), f"{own.status_code} {own.text[:200]}"
        r = client.put(f"/api/leaves/{own.json()['id']}/approve", headers=auth(manager_token))
        reject_if_pending(client, admin_token, own.json())
        assert r.status_code == 403
        assert "your own" in r.text.lower()


class TestEmployeeCannotUseTeamRoutes:
    @pytest.mark.parametrize("route", [
        "/api/team/members", "/api/team/attendance",
        "/api/team/tasks", "/api/team/leaves/pending", "/api/team/member/3",
    ])
    def test_plain_employee_refused(self, client, alice_token, route):
        assert client.get(route, headers=auth(alice_token)).status_code == 403


class TestManagerDashboardAndNotifications:
    def test_team_summary_is_manager_scoped(self, client, manager_token, admin_token):
        body = client.get("/api/team/summary", headers=auth(manager_token)).json()
        members = client.get("/api/team/members", headers=auth(manager_token)).json()
        members = members if isinstance(members, list) else members["members"]
        everyone = client.get("/api/employees", headers=auth(admin_token)).json()
        assert 2 <= body["team_size"] == len(members) < len(everyone)
        for section in ("attendance", "tasks", "goals"):
            assert section in body

    def test_employee_cannot_read_team_summary(self, client, alice_token):
        assert client.get("/api/team/summary", headers=auth(alice_token)).status_code == 403

    def test_leave_request_notifies_the_manager(self, client, alice_token, alice_id, manager_token, admin_token):
        """Without this the request just sits there — the approver has no way
        to know it arrived."""
        before = client.get("/api/notifications/me/unread-count",
                            headers=auth(manager_token)).json()["unread_count"]

        day = free_weekday(client, alice_token, alice_id).isoformat()
        r = client.post("/api/leaves/request", headers=auth(alice_token), json={
            "leave_type": "sick", "start_date": day, "end_date": day, "reason": "unwell",
        })
        assert r.status_code in (200, 201), r.text
        reject_if_pending(client, admin_token, r.json())

        after = client.get("/api/notifications/me/unread-count",
                           headers=auth(manager_token)).json()["unread_count"]
        assert after > before, "the manager was not notified of a report's leave request"

        titles = [n["title"] for n in
                  client.get("/api/notifications/me", headers=auth(manager_token)).json()["notifications"]]
        assert "Leave request awaiting approval" in titles

    def test_unrelated_employee_is_not_notified(self, client, alice_token, alice_id, bob_token, admin_token):
        before = client.get("/api/notifications/me/unread-count",
                            headers=auth(bob_token)).json()["unread_count"]
        day = free_weekday(client, alice_token, alice_id).isoformat()
        r = client.post("/api/leaves/request", headers=auth(alice_token), json={
            "leave_type": "casual", "start_date": day, "end_date": day, "reason": "personal",
        })
        # Without this, a refused request (e.g. overlap on a re-run) notifies
        # nobody and the test passes while testing nothing.
        assert r.status_code in (200, 201), r.text
        reject_if_pending(client, admin_token, r.json())
        after = client.get("/api/notifications/me/unread-count",
                           headers=auth(bob_token)).json()["unread_count"]
        assert after == before, "a peer was notified of someone else's leave request"
