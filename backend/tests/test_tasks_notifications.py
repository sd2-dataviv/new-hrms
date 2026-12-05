"""Isolation for the Tasks and Notifications modules."""

import pytest

from conftest import auth


@pytest.fixture(scope="module")
def alice_task(client, admin_token, alice_id):
    """A task assigned to Alice, used by the cross-access tests below."""
    r = client.post("/api/tasks", headers=auth(admin_token), json={
        "employee_id": alice_id,
        "title": "RBAC regression fixture",
        "priority": "low",
    })
    assert r.status_code == 201
    task = r.json()
    yield task
    client.delete(f"/api/tasks/{task['id']}", headers=auth(admin_token))


class TestTaskIsolation:
    def test_assignee_sees_own_task(self, client, alice_token, alice_task):
        ids = [t["id"] for t in client.get("/api/tasks/me", headers=auth(alice_token)).json()["tasks"]]
        assert alice_task["id"] in ids

    def test_other_employee_does_not_see_it(self, client, bob_token, alice_task, bob_id):
        body = client.get("/api/tasks/me", headers=auth(bob_token)).json()
        assert alice_task["id"] not in [t["id"] for t in body["tasks"]]
        # Nothing in Bob's feed may belong to anyone else.
        assert all(t["employee_id"] == bob_id for t in body["tasks"])

    def test_other_employee_cannot_change_its_status(self, client, bob_token, alice_task):
        r = client.patch(f"/api/tasks/{alice_task['id']}/status",
                         headers=auth(bob_token), json={"status": "completed"})
        assert r.status_code == 403

    def test_assignee_can_change_own_status(self, client, alice_token, alice_task):
        r = client.patch(f"/api/tasks/{alice_task['id']}/status",
                         headers=auth(alice_token), json={"status": "in_progress"})
        assert r.status_code == 200
        assert r.json()["status"] == "in_progress"

    def test_assignee_cannot_use_admin_only_status(self, client, alice_token, alice_task):
        r = client.patch(f"/api/tasks/{alice_task['id']}/status",
                         headers=auth(alice_token), json={"status": "cancelled"})
        assert r.status_code == 400

    def test_employee_cannot_assign_tasks(self, client, alice_token, bob_id):
        r = client.post("/api/tasks", headers=auth(alice_token),
                        json={"employee_id": bob_id, "title": "should not exist"})
        assert r.status_code == 403


class TestNotificationIsolation:
    def test_assignment_notifies_the_assignee(self, client, alice_token, alice_task):
        titles = [n["title"] for n in
                  client.get("/api/notifications/me", headers=auth(alice_token)).json()["notifications"]]
        assert "New task assigned" in titles

    def test_feed_is_per_recipient(self, client, alice_token, bob_token):
        alice_ids = {n["id"] for n in
                     client.get("/api/notifications/me", headers=auth(alice_token)).json()["notifications"]}
        bob_ids = {n["id"] for n in
                   client.get("/api/notifications/me", headers=auth(bob_token)).json()["notifications"]}
        assert not (alice_ids & bob_ids), "notification rows shared between employees"

    def test_cannot_mark_someone_elses_notification_read(self, client, alice_token, bob_token):
        feed = client.get("/api/notifications/me", headers=auth(alice_token)).json()["notifications"]
        if not feed:
            pytest.skip("alice has no notifications to probe")
        # 404 rather than 403 on purpose: a foreign row must not even be
        # confirmed to exist.
        r = client.post(f"/api/notifications/me/{feed[0]['id']}/read", headers=auth(bob_token))
        assert r.status_code == 404

    def test_employee_cannot_broadcast(self, client, alice_token):
        r = client.post("/api/notifications", headers=auth(alice_token),
                        json={"title": "company-wide spam"})
        assert r.status_code == 403

    def test_admin_cannot_inject_offsite_link(self, client, admin_token, alice_id):
        """An absolute URL would let an announcement bounce staff off-site from
        inside the trusted UI."""
        r = client.post("/api/notifications", headers=auth(admin_token), json={
            "employee_id": alice_id, "title": "click me",
            "link": "https://evil.example.com",
        })
        assert r.status_code == 400
