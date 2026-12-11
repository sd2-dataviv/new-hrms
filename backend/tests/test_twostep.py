"""Roadmap 18: two-step sign-in choices, official accounts and verified email.

Two ways for the second step (the authenticator, or a code to the verified email and phone), HR
satisfied by either unless "HR must use the authenticator"; codes to every channel at once (or the
first); only verified addresses (and the compatibility rule for people with none verified yet);
the allowed email domains on registration and email sign-in (employee-code workers unaffected);
registration only after the email code; verified marks set by a right code and cleared on a change;
remember-device and recovery codes with the code way; lockout and limits.
Messaging is the "test" provider (the code is in the message log); emails are recorded, never sent."""
import re
from datetime import datetime, timedelta

import pytest

import app.models.login_code  # noqa: F401
import app.models.security  # noqa: F401
from app.core.config import settings
from app.core.rate_limit import limiter
from app.core.security import hash_password
from app.models.department import Department
from app.models.audit_log import AuditLog
from app.models.employee import NO_EMAIL_DOMAIN, Employee
from app.models.login_code import LoginCode
from app.models.messaging import MessageLog
from app.models.notification import Notification
from app.models.security import LoginEvent
from app.routers import auth as auth_router
from app.services import login_codes, login_security, messaging, mfa
from test_punches import db, make_employee  # noqa: F401

pytestmark = pytest.mark.unit

PW = "Factory@2026"


class Clock:
    def __init__(self, monkeypatch):
        self.offset = timedelta(0)
        real = datetime.utcnow
        self.now = lambda: real() + self.offset
        for mod in (login_codes, login_security, mfa):
            monkeypatch.setattr(mod, "_now", self.now)
        import time as _t
        real_epoch = _t.time
        monkeypatch.setattr(mfa, "_epoch", lambda: real_epoch() + self.offset.total_seconds())

    def advance(self, **kw):
        self.offset += timedelta(**kw)


@pytest.fixture
def clock(monkeypatch):
    return Clock(monkeypatch)


@pytest.fixture
def emails(monkeypatch):
    """Emails never go out: recorded (to, subject, html)."""
    sent = []
    monkeypatch.setattr(login_codes, "_email", lambda to, subject, html: sent.append((to, subject, html)))
    from app.core.config import settings as cfg
    monkeypatch.setattr(cfg, "SMTP_USER", "codes@example.test")       # a mail server is set up
    monkeypatch.setattr(cfg, "SMTP_PASSWORD", "test-only")
    return sent


@pytest.fixture
def client(db, monkeypatch, clock, emails):  # noqa: F811
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.core.database import get_db
    from app.routers import employees as employees_router
    from app.routers import security as security_router
    from app.routers import access_requests as access_router
    monkeypatch.setattr(settings, "PORTAL_MODE", "all_roles")
    monkeypatch.setattr(settings, "DEMO_MODE", False)
    monkeypatch.setattr(settings, "ALLOW_SIGNUP", True)
    monkeypatch.setattr(settings, "MFA_REQUIRED_FOR_HR", True)
    monkeypatch.setattr(settings, "MFA_GRACE_DAYS", 7)
    monkeypatch.setattr(limiter, "enabled", False)
    monkeypatch.setattr(messaging, "notify_employee", lambda *a, **k: None)
    api = FastAPI()
    for r in (auth_router.router, security_router.router, employees_router.router, access_router.router):
        api.include_router(r, prefix="/api")
    api.dependency_overrides[get_db] = lambda: db
    return TestClient(api)


def person(db, name, role="employee", phone=None, code=None, email=None):  # noqa: F811
    emp = make_employee(db, name, role=role)
    emp.hashed_password = hash_password(PW)
    emp.phone, emp.employee_code = phone, code
    if email is not None:
        emp.email = email
    db.commit()
    return emp


def login(client, login_id, password=PW, **extra):
    return client.post("/api/auth/login", json={"email": login_id, "password": password, **extra})


def bearer(tokens):
    return {"Authorization": f"Bearer {tokens['access_token']}"}


def phone_code(db, event="login_code"):  # noqa: F811
    log = db.query(MessageLog).filter(MessageLog.event == event).order_by(MessageLog.id.desc()).first()
    assert log is not None, "no code message was recorded"
    return re.search(r"\b(\d{6})\b", log.body).group(1)


def email_code(emails, to=None):
    for addr, _, html in reversed(emails):
        if to is None or addr == to:
            return re.search(r"<b>(\d{6})</b>", html).group(1)
    raise AssertionError(f"no email code to {to}")


def wrong(code):
    return f"{(int(code) + 1) % 1_000_000:06d}"


def verified(db, emp, email=True, phone=True):  # noqa: F811
    if email:
        emp.email_verified_at = datetime.utcnow()
    if phone:
        emp.phone_verified_at = datetime.utcnow()
    db.commit()


def code_way(db, emp):  # noqa: F811
    """The code way on through the service (the person has a verified address)."""
    return mfa.enable_code(db, emp)


def field_msg(r, field="code"):
    return next(d["msg"] for d in r.json()["detail"] if d["loc"][-1] == field)


# ─────────────────────────────────────────────────────────────── A: the code way

def test_code_way_needs_a_verified_address_then_signs_in_with_the_code(db, client, emails):  # noqa: F811
    emp = person(db, "Ravi", phone="+919876500001")
    t = login(client, emp.email).json()
    assert t["verify_email"] is True                                       # decision 1: asked, not blocked
    me = client.get("/api/security/me", headers=bearer(t)).json()
    assert me["methods"]["code_ready"] is False and me["contacts"]["phone_verified"] is False
    assert client.post("/api/security/mfa/code/enable", headers=bearer(t)).status_code == 409
    # Verify my phone: the code that verifies it goes to the unverified phone (the exception)
    r = client.post("/api/security/verify/send", json={"channel": "phone"}, headers=bearer(t))
    assert r.status_code == 200 and r.json()["to"] == ["•••• 0001"]
    bad = client.post("/api/security/verify/confirm", json={"channel": "phone", "code": wrong(phone_code(db))}, headers=bearer(t))
    assert bad.status_code == 422 and "4 tries left" in field_msg(bad)
    ok = client.post("/api/security/verify/confirm", json={"channel": "phone", "code": phone_code(db)}, headers=bearer(t))
    assert ok.status_code == 200 and ok.json()["contacts"]["phone_verified"] is True
    on = client.post("/api/security/mfa/code/enable", headers=bearer(t))
    assert on.status_code == 200 and len(on.json()["recovery_codes"]) == 10
    assert on.json()["methods"]["default"] == "code" and on.json()["mfa"]["enabled"] is True
    # Sign-in: the code goes to the verified phone only (the email is not verified)
    n_emails = len(emails)
    ch = login(client, emp.email).json()
    assert ch["mfa_required"] and ch["method"] == "code" and ch["methods"] == ["code"] and ch["code_to"] == ["•••• 0001"]
    assert len(emails) == n_emails
    bad = client.post("/api/auth/mfa/verify", json={"mfa_token": ch["mfa_token"], "code": wrong(phone_code(db)), "method": "code"})
    assert bad.status_code == 422
    done = client.post("/api/auth/mfa/verify", json={"mfa_token": ch["mfa_token"], "code": phone_code(db)})
    assert done.status_code == 200, done.text                              # method defaults to code (no app)
    assert db.query(LoginEvent).filter_by(employee_id=emp.id, ok=True).order_by(LoginEvent.id.desc()).first().method == "mfa_code"


def test_codes_to_email_and_phone_at_once_or_the_first(db, client, emails):  # noqa: F811
    emp = person(db, "Meena", phone="+919876500002")
    verified(db, emp)
    code_way(db, emp)
    ch = login(client, emp.email).json()
    assert sorted(ch["code_to"]) == sorted(["•••• 0002", "me•••@example.test"])
    by_phone, by_email = phone_code(db), email_code(emails, "meena@example.test")
    row = db.query(LoginCode).filter_by(purpose="mfa").one()
    assert row.target == "+919876500002" and row.email_to == "meena@example.test" and row.email_hash != row.code_hash
    assert by_email not in row.code_hash and by_phone not in (row.email_hash or "")   # only hashes are kept
    ok = client.post("/api/auth/mfa/verify", json={"mfa_token": ch["mfa_token"], "code": by_email, "method": "code"})
    assert ok.status_code == 200                                           # whichever arrives first
    # "first channel that works": only the phone
    login_codes.save_settings(db, {"deliver_to": "first"})
    clock_skip(db)
    before = len(emails)
    ch = login(client, emp.email).json()
    assert ch["code_to"] == ["•••• 0002"] and len(emails) == before
    assert client.put("/api/security/codes", json={"deliver_to": "sometimes"},
                      headers=bearer(hr_tokens(client, db))).status_code == 422


def clock_skip(db):  # noqa: F811
    """Let the 60 s gap pass for every code (moves created_at back)."""
    for r in db.query(LoginCode).all():
        r.created_at -= timedelta(seconds=61)
    db.commit()


def hr_tokens(client, db, name="Boss"):  # noqa: F811
    login_security.save_policy(db, {"mfa_required_for_hr": False})
    emp = db.query(Employee).filter_by(name=name).first() or person(db, name, role="admin")
    return login(client, emp.email).json()


def test_only_verified_addresses_and_the_compatibility_rule(db, client, emails):  # noqa: F811
    login_codes.save_settings(db, {"enabled": True, "reset_enabled": True})
    emp = person(db, "Sita", phone="+919876500003", code="E300")
    # nothing verified yet (everyone before this release): 17 code sign-in as before, to every address
    assert client.post("/api/auth/code/send", json={"login": "E300"}).json()["sent"] is True
    row = db.query(LoginCode).filter_by(login_key="E300").one()
    assert row.target == "+919876500003" and row.email_to == "sita@example.test"
    r = client.post("/api/auth/code/verify", json={"login": "E300", "code": email_code(emails), "purpose": "login"})
    assert r.status_code == 200
    db.refresh(emp)
    assert emp.email_verified_at is not None and emp.phone_verified_at is None   # only the address it went to
    # now one address is verified: codes go to verified addresses only
    clock_skip(db)
    before = db.query(MessageLog).count()
    client.post("/api/auth/code/send", json={"login": "E300"})
    assert db.query(MessageLog).count() == before                          # no WhatsApp to the unverified phone
    assert email_code(emails) and emails[-1][0] == "sita@example.test"
    # the 2-step code way: verified addresses only
    assert login_codes.mfa_destinations(db, emp) == [("email", "sita@example.test")]
    # the internal no-email address never gets anything
    w = person(db, "Bina", code="E301", email=f"e301@{NO_EMAIL_DOMAIN}")
    assert login_codes.mfa_destinations(db, w) == [] and login_codes.contacts(db, w)["email"] is None


def test_hr_satisfied_by_either_way_and_the_authenticator_switch(db, client, emails, clock):  # noqa: F811
    hr = person(db, "Hema", role="admin", phone="+919876500004")
    login_security.save_policy(db, {"mfa_grace_days": 0})
    ch = login(client, hr.email).json()
    assert ch["setup_required"] and ch["setup_methods"] == ["app", "code"]
    assert ch["contacts"]["email"] == "he•••@example.test" and ch["contacts"]["email_verified"] is False
    # set up codes during sign-in: prove the email first
    sent = client.post("/api/auth/mfa/setup/code/send", json={"mfa_token": ch["mfa_token"], "channel": "email"})
    assert sent.status_code == 200 and sent.json()["to"] == ["he•••@example.test"]
    done = client.post("/api/auth/mfa/setup/code/confirm", json={"mfa_token": ch["mfa_token"], "channel": "email",
                                                                  "code": email_code(emails), "remember_device": True})
    assert done.status_code == 200, done.text
    assert len(done.json()["recovery_codes"]) == 10 and done.json()["device_token"]
    db.refresh(hr)
    assert hr.email_verified_at and mfa.has_code(db, hr) and not mfa.has_app(db, hr)
    assert login_security.requirement_met(db, hr)                          # HR satisfied by the code way
    # the remembered device skips the code
    assert login(client, hr.email, device_token=done.json()["device_token"]).json().get("access_token")
    # "HR must use the authenticator": the code is asked, then the authenticator set-up
    login_security.save_policy(db, {"hr_must_use_app": True})
    assert not login_security.requirement_met(db, hr)
    ch = login(client, hr.email, device_token=done.json()["device_token"]).json()
    assert ch["mfa_required"] and ch["method"] == "code"                  # the device no longer skips it
    nxt = client.post("/api/auth/mfa/verify", json={"mfa_token": ch["mfa_token"], "code": email_code(emails), "method": "code"})
    assert nxt.status_code == 200 and nxt.json()["setup_required"] and nxt.json()["setup_methods"] == ["app"]
    assert client.post("/api/auth/mfa/setup/code/send", json={"mfa_token": nxt.json()["mfa_token"],
                                                              "channel": "email"}).status_code == 409
    secret = client.post("/api/auth/mfa/setup/start", json={"mfa_token": nxt.json()["mfa_token"]}).json()["secret"]
    fin = client.post("/api/auth/mfa/setup/confirm", json={"mfa_token": nxt.json()["mfa_token"], "code": mfa.totp(secret)})
    assert fin.status_code == 200 and fin.json()["access_token"]
    clock.advance(seconds=61)
    ch = login(client, hr.email).json()
    assert ch["method"] == "app" and ch["methods"] == ["app", "code"]     # the authenticator is the default now


def test_use_another_way_and_recovery_codes(db, client, emails, clock):  # noqa: F811
    emp = person(db, "Arun", phone="+919876500005")
    verified(db, emp, phone=False)
    secret = mfa.start_setup(db, emp)["secret"]
    recovery = mfa.confirm_setup(db, emp, mfa.totp(secret))
    code_way(db, emp)                                                      # no new codes: they have 10
    assert mfa.codes_left(db, emp) == 10
    clock.advance(seconds=61)
    ch = login(client, emp.email).json()
    assert ch["method"] == "app" and ch["methods"] == ["app", "code"] and ch["code_to"] is None and ch["recovery"]
    sw = client.post("/api/auth/mfa/challenge/method", json={"mfa_token": ch["mfa_token"], "method": "code"})
    assert sw.status_code == 200 and sw.json()["code_to"] == ["ar•••@example.test"]
    again = client.post("/api/auth/mfa/challenge/method", json={"mfa_token": ch["mfa_token"], "method": "code"})
    assert again.status_code == 429 and int(again.headers["Retry-After"]) > 0      # 60 s between codes
    ok = client.post("/api/auth/mfa/verify", json={"mfa_token": ch["mfa_token"], "code": email_code(emails), "method": "code"})
    assert ok.status_code == 200
    # the code way alone still takes a recovery code
    mfa.turn_off_method(db, emp, "app")
    db.commit()
    ch = login(client, emp.email).json()
    assert ch["methods"] == ["code"]
    r = client.post("/api/auth/mfa/verify", json={"mfa_token": ch["mfa_token"], "recovery_code": recovery[0]})
    assert r.status_code == 200 and r.json()["recovery_codes_left"] == 9
    # no verified address left: only a recovery code (told why)
    emp.email = "arun.new@example.test"                                   # an email change clears the mark
    db.commit()
    ch = login(client, "arun.new@example.test").json()
    assert ch["methods"] == [] and ch["method"] is None and ch["code_error"] and ch["recovery"]


def test_wrong_codes_lock_and_the_limits(db, client, emails, clock):  # noqa: F811
    emp = person(db, "Lata")
    verified(db, emp, phone=False)
    code_way(db, emp)
    ch = login(client, emp.email).json()
    good = email_code(emails)
    for _ in range(4):
        clock.advance(seconds=10)                                         # 2026-12-08: the delay after 3 wrong tries
        assert client.post("/api/auth/mfa/verify", json={"mfa_token": ch["mfa_token"], "code": wrong(good),
                                                         "method": "code"}).status_code == 422
    clock.advance(seconds=10)
    assert client.post("/api/auth/mfa/verify", json={"mfa_token": ch["mfa_token"], "code": wrong(good),
                                                     "method": "code"}).status_code == 423
    assert login(client, emp.email).status_code == 423                    # locked like wrong passwords
    login_security.unlock(db, emp)
    db.commit()
    # 5 an hour per person
    for _ in range(4):
        clock_skip(db)
        login(client, emp.email)
    clock_skip(db)
    ch = login(client, emp.email).json()
    assert ch["code_error"] and "Too many" in ch["code_error"] and not ch["code_to"]


def test_removing_the_last_way_is_refused_for_hr_and_the_default(db, client, clock):  # noqa: F811
    hr = person(db, "Harish", role="admin")
    verified(db, hr, phone=False)
    code_way(db, hr)
    secret = mfa.start_setup(db, hr)["secret"]
    mfa.confirm_setup(db, hr, mfa.totp(secret))
    clock.advance(seconds=61)
    ch = login(client, hr.email).json()
    t = client.post("/api/auth/mfa/verify", json={"mfa_token": ch["mfa_token"], "code": mfa.totp(secret)}).json()
    assert client.post("/api/security/mfa/default", json={"method": "code"}, headers=bearer(t)).json()["methods"]["default"] == "code"
    r = client.post("/api/security/mfa/app/disable", json={"password": PW}, headers=bearer(t))
    assert r.status_code == 200 and r.json()["methods"]["app"] is False and r.json()["mfa"]["enabled"]
    last = client.post("/api/security/mfa/code/disable", json={"password": PW}, headers=bearer(t))
    assert last.status_code == 409                                         # HR: the last way stays
    w = person(db, "Optional")
    verified(db, w, phone=False)
    code_way(db, w)
    wt = client.post("/api/auth/mfa/verify", json={"mfa_token": login(client, w.email).json()["mfa_token"],
                                                   "code": "000000", "method": "code"})
    assert wt.status_code == 422
    assert db.query(AuditLog).filter_by(action="mfa_disabled", performed_by=hr.id).count() == 1


# ─────────────────────────────────────────────────────────────── C: official accounts

def test_allowed_domains_on_email_sign_in_and_employee_code_unaffected(db, client, emails, clock):  # noqa: F811
    hr = person(db, "Boss", role="admin", email="boss@dataviv.in")
    h = hr_tokens(client, db)
    bad = client.put("/api/security/accounts", json={"allowed_domains": ["dataviv.ae"]}, headers=bearer(h))
    assert bad.status_code == 422 and "Your own email" in field_msg(bad, "allowed_domains")   # no self lock-out
    assert client.put("/api/security/accounts", json={"allowed_domains": ["not a domain"]},
                      headers=bearer(h)).status_code == 422
    ok = client.put("/api/security/accounts", json={"allowed_domains": ["@DataViv.in", "dataviv.ae"]}, headers=bearer(h))
    assert ok.status_code == 200 and ok.json()["allowed_domains"] == ["dataviv.in", "dataviv.ae"]
    outsider = person(db, "Gmailer", code="E900", email="gmailer@gmail.com")
    r = login(client, "gmailer@gmail.com")
    assert r.status_code == 401 and r.json()["detail"] == login_security.BAD_LOGIN
    assert login(client, "gmailer@gmail.com", password="wrong-pass-1").json()["detail"] == login_security.BAD_LOGIN
    assert login(client, "nobody@gmail.com").json()["detail"] == login_security.BAD_LOGIN
    told = db.query(Notification).filter_by(employee_id=hr.id, title="Sign-in refused: Gmailer").count()
    assert told == 1                                                       # HR told once (throttled)
    login(client, "gmailer@gmail.com")
    assert db.query(Notification).filter_by(employee_id=hr.id, title="Sign-in refused: Gmailer").count() == 1
    assert db.query(LoginEvent).filter_by(employee_id=outsider.id, reason="domain_not_allowed").count() == 3
    # the employee code still signs in; so does an internal no-email worker
    clock.advance(seconds=10)                                             # 2026-12-08: the delay after 3 refused tries
    assert login(client, "E900").status_code == 200
    person(db, "Kiran", code="E901", email=f"e901@{NO_EMAIL_DOMAIN}")
    assert login(client, "E901").status_code == 200
    assert login(client, "boss@dataviv.in").status_code == 200
    # a code by email typed: the same answer, nothing sent; by the employee code it goes
    login_codes.save_settings(db, {"enabled": True})
    n = len(emails)
    assert client.post("/api/auth/code/send", json={"login": "gmailer@gmail.com"}).json()["sent"] is True
    assert len(emails) == n
    assert client.post("/api/auth/code/send", json={"login": "E900"}).json()["sent"] is True
    assert len(emails) == n + 1 and emails[-1][0] == "gmailer@gmail.com"
    view = client.get("/api/security/accounts", headers=bearer(h)).json()
    assert view["deliver_to"] == "all" and view["hr_must_use_app"] is False and view["unverified"]["email_total"] >= 2
    assert db.query(AuditLog).filter_by(action="official_accounts_changed").count() == 1


def test_hr_creating_someone_outside_the_domains_is_warned(db, client):  # noqa: F811
    person(db, "Boss", role="admin", email="boss@dataviv.in")
    h = hr_tokens(client, db)
    login_security.save_policy(db, {"allowed_domains": ["dataviv.in"]})
    db.add(Department(name="Ops", is_active=True))             # 37 B3
    db.commit()
    r = client.post("/api/employees", headers=bearer(h), json={"name": "New Hire", "email": "new.hire@gmail.com",
                                                               "password": "Welcome-2026x", "department": "Ops"})
    assert r.status_code == 201, r.text
    assert r.json()["warnings"] and "gmail.com" in r.json()["warnings"][0]
    fine = client.post("/api/employees", headers=bearer(h), json={"name": "Good Hire", "email": "good@dataviv.in",
                                                                  "password": "Welcome-2026x"})
    assert fine.status_code == 201 and not fine.json()["warnings"]


# ─────────────────────────────────────────────────────────────── D: registration and verified marks

SIGNUP = {"name": "Priya Sharma", "email": "priya@dataviv.in", "password": "Joiner@2026x"}


def test_registration_only_after_the_email_code(db, client, emails):  # noqa: F811
    login_security.save_policy(db, {"allowed_domains": ["dataviv.in"]})
    out = client.post("/api/auth/register/start", json={"email": "priya@gmail.com"})
    assert out.status_code == 422 and field_msg(out, "email") == "Use your company email address"
    assert client.post("/api/auth/register", json={**SIGNUP, "email": "priya@gmail.com", "code": "123456"}).status_code == 422
    assert client.post("/api/auth/register/start", json={"email": f"x@{NO_EMAIL_DOMAIN}"}).status_code == 422
    r = client.post("/api/auth/register/start", json={"email": "Priya@DataViv.in"})
    assert r.status_code == 200 and r.json() == {"sent": True, "resend_after": 60, "expires_in": 300}
    assert emails[-1][0] == "priya@dataviv.in" and "Confirm" in emails[-1][1]
    code = email_code(emails)
    no = client.post("/api/auth/register", json=SIGNUP)
    assert no.status_code == 422 and field_msg(no) == "Enter the 6-digit code we sent to your email"
    bad = client.post("/api/auth/register", json={**SIGNUP, "code": wrong(code)})
    assert bad.status_code == 422 and "4 tries left" in field_msg(bad)
    assert db.query(Employee).filter_by(email="priya@dataviv.in").count() == 0       # nothing before the code
    ok = client.post("/api/auth/register", json={**SIGNUP, "code": code})
    assert ok.status_code == 201, ok.text
    emp = db.query(Employee).filter_by(email="priya@dataviv.in").one()
    assert emp.email_verified_at is not None and emp.role == "employee"
    assert ok.json().get("verify_email") is None
    assert client.post("/api/auth/register", json={**SIGNUP, "code": code}).status_code == 422   # once only
    # an email that has an account: the code still goes (the same answer); after it, "sign in instead"
    clock_skip(db)
    assert client.post("/api/auth/register/start", json={"email": "priya@dataviv.in"}).status_code == 200
    taken = client.post("/api/auth/register", json={**SIGNUP, "code": email_code(emails)})
    assert taken.status_code == 400 and "already exists" in taken.json()["detail"]


def test_hr_only_registration_files_a_request_after_the_code(db, client, emails, monkeypatch):  # noqa: F811
    monkeypatch.setattr(settings, "PORTAL_MODE", "hr_only")
    client.post("/api/auth/register/start", json={"email": "hr.new@dataviv.in"})
    r = client.post("/api/auth/register", json={**SIGNUP, "email": "hr.new@dataviv.in", "code": email_code(emails)})
    assert r.status_code == 202 and r.json()["status"] == "pending"
    emp = db.query(Employee).filter_by(email="hr.new@dataviv.in").one()
    assert emp.access_requested_at and not emp.is_active and emp.email_verified_at
    monkeypatch.setattr(settings, "ALLOW_SIGNUP", False)
    assert client.post("/api/auth/register/start", json={"email": "z@dataviv.in"}).status_code == 403


def test_verified_marks_cleared_on_a_phone_or_email_change(db, client, emails):  # noqa: F811
    from app.models.profile_change import ProfileChangeRequest
    from app.services import profile_changes
    hr = person(db, "Boss", role="admin")
    emp = person(db, "Vijay", phone="+919876500006")
    verified(db, emp)
    h = hr_tokens(client, db)
    client.put(f"/api/employees/{emp.id}", headers=bearer(h), json={"phone": "+91 98765 00006"})   # the same number
    db.refresh(emp)
    assert emp.phone_verified_at is not None
    client.put(f"/api/employees/{emp.id}", headers=bearer(h), json={"phone": "+919876500016"})     # HR's direct edit
    db.refresh(emp)
    assert emp.phone_verified_at is None and emp.email_verified_at is not None
    verified(db, emp)
    req = ProfileChangeRequest(employee_id=emp.id, group="phone", new_values={"phone": "+919876500026"},
                               old_values={"phone": emp.phone}, status="pending")
    db.add(req)
    db.commit()
    profile_changes.approve(db, hr, req)                                  # 14 F: HR approves the new phone
    db.refresh(emp)
    assert emp.phone == "+919876500026" and emp.phone_verified_at is None
    emp.email = "vijay2@example.test"                                    # an import / SCIM changing the email
    db.commit()
    assert emp.email_verified_at is None
    # "Verify my email" on My profile / Sign-in security sets it again
    t = login(client, "vijay2@example.test").json()
    assert t["verify_email"] is True
    client.post("/api/security/verify/send", json={"channel": "email"}, headers=bearer(t))
    r = client.post("/api/security/verify/confirm", json={"channel": "email", "code": email_code(emails)}, headers=bearer(t))
    assert r.status_code == 200 and r.json()["contacts"]["email_verified"] is True
    assert client.get("/api/auth/me", headers=bearer(t)).json()["email_verified"] is True
    assert login(client, "vijay2@example.test").json().get("verify_email") is None


def test_no_mail_server_no_email_code_and_no_banner(db, client, emails, monkeypatch):  # noqa: F811
    from app.core.config import settings as cfg
    monkeypatch.setattr(cfg, "SMTP_PASSWORD", "")
    person(db, "Neha")
    t = login(client, "neha@example.test").json()
    assert t.get("verify_email") is None                                   # nothing could send the code
    r = client.post("/api/security/verify/send", json={"channel": "email"}, headers=bearer(t))
    assert r.status_code == 409 and "not set up" in r.json()["detail"] and not emails


def test_reset_by_code_verifies_and_hr_reset_with_a_recovery_code(db, client, emails):  # noqa: F811
    login_codes.save_settings(db, {"reset_enabled": True})
    hr = person(db, "Hari", role="admin", code="H1")
    verified(db, hr, phone=False)
    codes = code_way(db, hr)                                               # HR with the code way only
    client.post("/api/auth/code/send", json={"login": "H1", "purpose": "reset"})
    code = email_code(emails)
    first = client.post("/api/auth/code/verify", json={"login": "H1", "code": code, "purpose": "reset"})
    assert first.json() == {"mfa_required": True}
    ok = client.post("/api/auth/code/verify", json={"login": "H1", "code": code, "purpose": "reset",
                                                    "recovery_code": codes[0]})
    assert ok.status_code == 200 and ok.json()["reset_token"]



def test_access_request_approve_reject_and_duplicate(db, client, emails, monkeypatch, clock):  # noqa: F811
    """Go-live: the live-stack TestRequestAccess tests can't read the email code any more; the same flow here."""
    monkeypatch.setattr(settings, "PORTAL_MODE", "hr_only")
    h = bearer(hr_tokens(client, db))

    def file(email):
        clock.advance(minutes=2)                                         # past the 60 s gap between codes
        client.post("/api/auth/register/start", json={"email": email})
        return client.post("/api/auth/register", json={**SIGNUP, "email": email, "code": email_code(emails, email)})

    assert file("asha.hr@dataviv.in").status_code == 202
    dup = file("asha.hr@dataviv.in")                                     # the same email again: refused
    assert dup.status_code in (400, 409), dup.text
    asha = db.query(Employee).filter_by(email="asha.hr@dataviv.in").one()
    assert login(client, "asha.hr@dataviv.in", "Joiner@2026x").status_code in (401, 403)   # waiting: no sign-in
    r = client.post(f"/api/access-requests/{asha.id}/approve", headers=h)
    assert r.status_code == 200, r.text
    db.refresh(asha)
    assert asha.is_active and asha.role == "admin" and asha.access_requested_at is None
    assert login(client, "asha.hr@dataviv.in", "Joiner@2026x").status_code == 200

    assert file("ravi.hr@dataviv.in").status_code == 202
    ravi = db.query(Employee).filter_by(email="ravi.hr@dataviv.in").one()
    assert client.post(f"/api/access-requests/{ravi.id}/reject", headers=h).status_code == 200
    db.refresh(ravi)
    assert not ravi.is_active and ravi.access_requested_at is None
    assert login(client, "ravi.hr@dataviv.in", "Joiner@2026x").status_code in (401, 403)
    assert client.post("/api/access-requests/999999/approve", headers=h).status_code == 404
