"""Login page: "Create account" (self sign-up) and the "Test accounts" card.

Sign-up is public, so the important properties are the limits: it can only
ever create an Employee, and it cannot overwrite an existing account.
"""

import time
import uuid

import pytest

from conftest import auth, do_login

# Must match frontend/src/services/demoAccounts.js — the logins the login page
# prints. If this test fails, the page is advertising a login that doesn't work.
TEST_ACCOUNTS = [
    ("admin@company.com", "admin123",    "admin"),
    ("carol@company.com", "employee123", "manager"),
    ("alice@company.com", "employee123", "employee"),
    ("bob@company.com",   "employee123", "employee"),
]


@pytest.mark.parametrize("email,password,role", TEST_ACCOUNTS)
def test_printed_test_account_signs_in_with_its_role(client, email, password, role):
    session = do_login(client, (email, password))
    me = client.get("/api/auth/me", headers=auth(session["access_token"])).json()
    assert me["role"] == role


# ── Create account ───────────────────────────────────────────────────────────

def signup_payload(**extra):
    tag = uuid.uuid4().hex[:8]
    return {"name": f"New Joiner {tag}", "email": f"joiner.{tag}@company.com",
            "password": "Joiner@2026", **extra}


def register(client, payload):
    """POST /register, waiting out the sign-up rate limit once if needed."""
    for attempt in range(2):
        r = client.post("/api/auth/register", json=payload)
        if r.status_code != 429:
            return r
        time.sleep(61)
    return r


def test_signup_is_offered(client):
    assert client.get("/api/auth/signup-config").json()["allow_signup"] is True


# Roadmap 18 D: an account is made only with the code sent to the email (/auth/register/start).
# A live stack can't hand that code to a test (only its hash is kept, and no mailbox is read), so
# the successful sign-up (employee role only, details kept, signed in, the password works) is
# tested in-process: tests/test_twostep.py (test_registration_only_after_the_email_code).

def test_signup_without_the_email_code_creates_nothing(client):
    payload = signup_payload(phone="+919812345678", department="Engineering", designation="Intern")
    r = register(client, payload)
    assert r.status_code == 422, r.text
    assert any(d["loc"][-1] == "code" for d in r.json()["detail"])
    # nothing was made: the password doesn't sign in
    assert client.post("/api/auth/login", json={"email": payload["email"], "password": payload["password"]}).status_code in (401, 429)


def test_signup_cannot_grant_a_higher_role_or_skip_the_code(client):
    """Anything role-like in the request is ignored, and a made-up code is refused."""
    r = register(client, signup_payload(role="admin", monthly_salary=999999, reporting_manager_id=1, code="123456"))
    assert r.status_code == 422, r.text


def test_signup_cannot_take_over_an_existing_account(client):
    r = register(client, signup_payload(email="admin@company.com"))
    assert r.status_code == 422          # the email code first: nobody learns the account exists
    # The real admin's password is untouched.
    do_login(client, ("admin@company.com", "admin123"))


def test_signup_rejects_short_password(client):
    r = client.post("/api/auth/register", json=signup_payload(password="short"))
    assert r.status_code == 422
