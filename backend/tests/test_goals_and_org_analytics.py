"""Goals / KPIs and organisation-wide analytics."""

import pytest

from conftest import auth, do_login

CAROL = ("carol@company.com", "employee123")


@pytest.fixture(scope="module")
def manager_token(client):
    return do_login(client, CAROL)["access_token"]


@pytest.fixture(scope="module")
def alice_goal(client, admin_token, alice_id):
    r = client.post("/api/goals", headers=auth(admin_token), json={
        "employee_id": alice_id, "title": "Ship the RBAC audit",
        "category": "performance", "target_value": 10, "unit": "tickets",
        "weight": 3, "due_date": "2026-12-31",
    })
    assert r.status_code == 201, r.text
    goal = r.json()
    yield goal


class TestGoalIsolation:
    def test_employee_sees_own_goal(self, client, alice_token, alice_goal):
        ids = [g["id"] for g in client.get("/api/goals/me", headers=auth(alice_token)).json()["goals"]]
        assert alice_goal["id"] in ids

    def test_other_employee_does_not(self, client, bob_token, alice_goal, bob_id):
        body = client.get("/api/goals/me", headers=auth(bob_token)).json()
        assert alice_goal["id"] not in [g["id"] for g in body["goals"]]
        assert all(g["employee_id"] == bob_id for g in body["goals"])

    def test_other_employee_cannot_update_progress(self, client, bob_token, alice_goal):
        r = client.patch(f"/api/goals/{alice_goal['id']}/progress",
                         headers=auth(bob_token), json={"current_value": 10})
        assert r.status_code == 403

    def test_employee_cannot_reach_org_register(self, client, alice_token):
        assert client.get("/api/goals", headers=auth(alice_token)).status_code == 403

    def test_employee_cannot_assign_goals(self, client, alice_token, bob_id):
        r = client.post("/api/goals", headers=auth(alice_token),
                        json={"employee_id": bob_id, "title": "nope"})
        assert r.status_code == 403


class TestProgressAndScoring:
    def test_owner_can_record_progress(self, client, alice_token, alice_goal):
        r = client.patch(f"/api/goals/{alice_goal['id']}/progress",
                         headers=auth(alice_token), json={"current_value": 5})
        assert r.status_code == 200
        assert r.json()["progress_percentage"] == 50.0
        assert r.json()["status"] == "active"

    def test_reaching_the_target_marks_it_achieved(self, client, alice_token, alice_goal):
        r = client.patch(f"/api/goals/{alice_goal['id']}/progress",
                         headers=auth(alice_token), json={"current_value": 10})
        assert r.json()["status"] == "achieved"
        assert r.json()["achieved_at"]

    def test_progress_is_capped_at_100(self, client, alice_token, alice_goal):
        """Exceeding a target is good, but 250% would mask missed goals in the
        weighted average."""
        r = client.patch(f"/api/goals/{alice_goal['id']}/progress",
                         headers=auth(alice_token), json={"current_value": 25})
        assert r.json()["progress_percentage"] == 100.0

    def test_employee_cannot_self_declare_achieved(self, client, alice_token, alice_goal):
        """The progress endpoint takes a value, never a status — otherwise the
        metric would be a self-assessment."""
        r = client.patch(f"/api/goals/{alice_goal['id']}/progress",
                         headers=auth(alice_token), json={"status": "achieved"})
        assert r.status_code == 422

    def test_score_appears_in_personal_analytics(self, client, alice_token):
        body = client.get("/api/analytics/me/summary", headers=auth(alice_token)).json()
        assert "goals" in body
        assert "weighted_score" in body["goals"]


class TestManagerGoals:
    def test_manager_can_set_a_report_goal(self, client, manager_token):
        r = client.post("/api/goals", headers=auth(manager_token), json={
            "employee_id": 2, "title": "Manager-set KPI", "category": "kpi",
            "target_value": 5, "weight": 1,
        })
        assert r.status_code == 201

    def test_manager_cannot_set_goals_outside_team(self, client, manager_token, outsider_id):
        r = client.post("/api/goals", headers=auth(manager_token),
                        json={"employee_id": outsider_id, "title": "Out of scope"})
        assert r.status_code == 403

    def test_manager_sees_team_goal_scores(self, client, manager_token):
        body = client.get("/api/goals/team", headers=auth(manager_token)).json()
        ids = [m["employee_id"] for m in body["members"]]
        assert 2 in ids and 3 in ids

    def test_manager_cannot_reach_org_register(self, client, manager_token):
        assert client.get("/api/goals", headers=auth(manager_token)).status_code == 403


class TestOrgAnalytics:
    ROUTES = ["/api/analytics/org/headcount", "/api/analytics/org/attendance",
              "/api/analytics/org/leave", "/api/analytics/org/filters"]

    @pytest.mark.parametrize("route", ROUTES)
    def test_admin_can_read(self, client, admin_token, route):
        assert client.get(route, headers=auth(admin_token)).status_code == 200

    @pytest.mark.parametrize("route", ROUTES)
    def test_employee_refused(self, client, alice_token, route):
        assert client.get(route, headers=auth(alice_token)).status_code == 403

    @pytest.mark.parametrize("route", ROUTES)
    def test_manager_refused(self, client, manager_token, route):
        """Team scope must not reach organisation-wide analytics."""
        assert client.get(route, headers=auth(manager_token)).status_code == 403

    def test_headcount_reports_the_spec_metrics(self, client, admin_token):
        body = client.get("/api/analytics/org/headcount", headers=auth(admin_token)).json()
        for key in ("total_employees", "active_employees", "inactive_employees",
                    "new_joiners_this_month", "growth_percentage_30d",
                    "department_distribution", "designation_distribution",
                    "tenure_distribution", "salary_distribution"):
            assert key in body, f"missing metric: {key}"

    def test_attendance_reports_today_and_trend(self, client, admin_token):
        body = client.get("/api/analytics/org/attendance", headers=auth(admin_token)).json()
        for key in ("present", "absent", "late_check_ins"):
            assert key in body["today"]
        assert isinstance(body["trend"], list)
        assert isinstance(body["by_department"], dict)

    def test_leave_reports_outcomes_and_utilisation(self, client, admin_token):
        body = client.get("/api/analytics/org/leave", headers=auth(admin_token)).json()
        for key in ("pending", "approved", "rejected"):
            assert key in body["requests"]
        assert "utilisation_percentage" in body["utilisation"]

    def test_department_filter_narrows_results(self, client, admin_token):
        all_body = client.get("/api/analytics/org/headcount", headers=auth(admin_token)).json()
        eng = client.get("/api/analytics/org/headcount",
                         headers=auth(admin_token), params={"department": "Engineering"}).json()
        assert eng["active_employees"] <= all_body["active_employees"]
        assert set(eng["department_distribution"]) <= {"Engineering"}

    def test_manager_filter_narrows_to_that_team(self, client, admin_token):
        body = client.get("/api/analytics/org/headcount",
                          headers=auth(admin_token), params={"manager_id": 4}).json()
        people = client.get("/api/employees", headers=auth(admin_token)).json()
        team = [p for p in people if p["reporting_manager_id"] == 4 and p["is_active"]]
        assert 2 <= body["active_employees"] == len(team) < len(people)

    def test_filters_endpoint_lists_real_values(self, client, admin_token):
        body = client.get("/api/analytics/org/filters", headers=auth(admin_token)).json()
        assert body["departments"]
        assert any(m["id"] == 4 for m in body["managers"])
