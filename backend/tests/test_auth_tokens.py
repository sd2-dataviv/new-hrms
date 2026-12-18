"""Token lifecycle: rotation, theft detection, revocation, permissions.

These tests each perform a login, so they consume the /api/auth/login rate
limit budget. Kept deliberately few for that reason — see conftest for why
token fixtures are session-scoped.
"""

import time
import uuid

import pytest

from conftest import ALICE, auth, do_login


@pytest.fixture(scope="module")
def throwaway(client, admin_token):
    """An employee of this module's own. Replaying a rotated refresh token revokes EVERY session of
    that person, and since Phase 17 their access tokens die at once too, so these tests must never
    use a shared demo account (Alice's session-wide token would stop working for all later tests)."""
    tag = uuid.uuid4().hex[:8]
    creds = (f"tok.{tag}@company.com", f"Tok-{tag}-Pass!")
    r = client.post("/api/employees", headers=auth(admin_token),
                    json={"name": f"Token Test {tag}", "email": creds[0], "password": creds[1], "role": "employee"})
    assert r.status_code == 201, r.text
    yield creds
    client.put(f"/api/employees/{r.json()['id']}", headers=auth(admin_token), json={"is_active": False})


@pytest.fixture
def fresh_session(client, throwaway):
    """A login consumed by exactly one test.

    Function-scoped because these tests rotate or revoke the token, which would
    corrupt any shared fixture. Used sparingly — each one spends login rate
    limit budget.
    """
    return do_login(client, throwaway)


@pytest.fixture(scope="module")
def sample_session(client):
    """One login shared by the read-only shape assertions below, which inspect
    a token without consuming it."""
    return do_login(client, ALICE)


class TestTokenShape:
    def test_login_returns_access_and_refresh(self, sample_session):
        assert sample_session["access_token"]
        assert sample_session["refresh_token"]
        assert sample_session["expires_in"] > 0

    def test_refresh_token_is_opaque_not_a_jwt(self, sample_session):
        # A JWT refresh token cannot be revoked before expiry without a
        # server-side blocklist; this one is a random value looked up in the DB.
        assert "." not in sample_session["refresh_token"]

    def test_access_token_is_short_lived(self, sample_session):
        assert sample_session["expires_in"] <= 3600, "access token lifetime crept back up"


class TestRotation:
    def test_refresh_rotates_the_token(self, client, fresh_session):
        r = client.post("/api/auth/refresh",
                        json={"refresh_token": fresh_session["refresh_token"]})
        assert r.status_code == 200
        assert r.json()["refresh_token"] != fresh_session["refresh_token"]

    def test_new_access_token_works(self, client, fresh_session):
        new = client.post("/api/auth/refresh",
                          json={"refresh_token": fresh_session["refresh_token"]}).json()
        r = client.get("/api/analytics/me/summary", headers=auth(new["access_token"]))
        assert r.status_code == 200

    def test_replaying_a_rotated_token_revokes_the_family(self, client, fresh_session):
        """Reuse means someone holds a copy they shouldn't. The response is to
        kill every live session for the account, not just refuse the request."""
        original = fresh_session["refresh_token"]
        successor = client.post("/api/auth/refresh", json={"refresh_token": original}).json()["refresh_token"]

        # Seconds later it is another tab of the same browser: refused, nothing ended
        assert client.post("/api/auth/refresh", json={"refresh_token": original}).status_code == 409
        time.sleep(11)
        replay = client.post("/api/auth/refresh", json={"refresh_token": original})
        assert replay.status_code == 401
        assert "reuse" in replay.text.lower()

        # The successor must die too — that is the whole point.
        assert client.post("/api/auth/refresh", json={"refresh_token": successor}).status_code == 401

    def test_unknown_token_rejected(self, client):
        assert client.post("/api/auth/refresh", json={"refresh_token": "not-a-real-token"}).status_code == 401


class TestLogout:
    def test_logout_revokes_server_side(self, client, fresh_session):
        # Clearing localStorage alone would leave this alive for 14 days.
        assert client.post("/api/auth/logout",
                           headers=auth(fresh_session["access_token"]),
                           json={"refresh_token": fresh_session["refresh_token"]}).status_code == 204
        assert client.post("/api/auth/refresh",
                           json={"refresh_token": fresh_session["refresh_token"]}).status_code == 401


class TestPermissions:
    def test_admin_holds_org_permissions(self, client, admin_token):
        perms = client.get("/api/auth/me", headers=auth(admin_token)).json()["permissions"]
        for p in ("analytics.org.read", "document.generate", "audit.read", "task.assign"):
            assert p in perms

    def test_employee_holds_only_self_permissions(self, client, alice_token):
        perms = client.get("/api/auth/me", headers=auth(alice_token)).json()["permissions"]
        assert all(p.startswith("self.") for p in perms), f"employee granted org permission: {perms}"

    def test_denial_names_the_missing_permission(self, client, alice_token):
        r = client.get("/api/analytics/dashboard", headers=auth(alice_token))
        assert r.status_code == 403
        assert "analytics.org.read" in r.text
