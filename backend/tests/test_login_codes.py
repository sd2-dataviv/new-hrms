"""Roadmap 17: sign in with a code (OTP) and "Forgot password".

Codes: 5 minutes, 5 tries, 60 s gap, 5 an hour per login / person, 20 an hour per address; the
same answer for unknown logins; a shared phone -> choose yourself; HR never signs in with a code
and resets only with the authenticator; the portal mode, SCIM and SSO-only blocks; the reset ends
every session, clears the lock, is audited and told; the code is masked in the log except in
"test" mode. Messaging is the "test" provider or a fake HTTP client: nothing is ever sent."""
import re
from datetime import datetime, timedelta

import pytest

import app.models.login_code  # noqa: F401
import app.models.security  # noqa: F401
from app.core.config import settings
from app.core.rate_limit import limiter
from app.core.security import hash_password, verify_password
from app.models.audit_log import AuditLog
from app.models.employee import NO_EMAIL_DOMAIN
from app.models.location import Location
from app.models.login_code import LoginCode
from app.models.messaging import MessageLog
from app.models.notification import Notification
from app.models.refresh_token import RefreshToken
from app.models.security import AccountSecurity, LoginEvent
from app.routers import auth as auth_router
from app.services import login_codes, login_security, messaging, mfa
from test_punches import db, make_employee  # noqa: F401

pytestmark = pytest.mark.unit

PW = "Factory@2026"
NEW_PW = "Saffron-Loom-77"


# ─────────────────────────────────────────────────────────────── fixtures

class Clock:
    def __init__(self, monkeypatch):
        self.offset = timedelta(0)
        real = datetime.utcnow
        self.now = lambda: real() + self.offset
        for mod in (login_codes, login_security, mfa):
            monkeypatch.setattr(mod, "_now", self.now)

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
    return sent


@pytest.fixture
def client(db, monkeypatch, clock, emails):  # noqa: F811
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.core.database import get_db
    from app.routers import security as security_router
    monkeypatch.setattr(settings, "PORTAL_MODE", "all_roles")
    monkeypatch.setattr(settings, "DEMO_MODE", False)
    monkeypatch.setattr(settings, "MFA_REQUIRED_FOR_HR", False)
    monkeypatch.setattr(limiter, "enabled", False)
    api = FastAPI()
    api.include_router(auth_router.router, prefix="/api")
    api.include_router(security_router.router, prefix="/api")
    api.dependency_overrides[get_db] = lambda: db
    return TestClient(api)


def turn_on(db, **kw):  # noqa: F811
    login_codes.save_settings(db, {"enabled": True, "reset_enabled": True, **kw})


def worker(db, name, phone=None, code=None, role="employee", email=None):  # noqa: F811
    emp = make_employee(db, name, role=role)
    emp.hashed_password = hash_password(PW)
    emp.phone = phone
    emp.employee_code = code
    if email is not None:
        emp.email = email
    db.commit()
    return emp


def send(client, login, purpose="login"):
    return client.post("/api/auth/code/send", json={"login": login, "purpose": purpose})


def verify(client, login, code, purpose="login", **extra):
    return client.post("/api/auth/code/verify", json={"login": login, "code": code, "purpose": purpose, **extra})


def last_code(db, event="login_code"):  # noqa: F811
    log = db.query(MessageLog).filter(MessageLog.event == event).order_by(MessageLog.id.desc()).first()
    assert log is not None, "no code message was recorded"
    return re.search(r"\b(\d{6})\b", log.body).group(1)


def codes_sent(db, event="login_code"):  # noqa: F811
    return db.query(MessageLog).filter(MessageLog.event == event).count()


def wrong(code):
    return f"{(int(code) + 1) % 1_000_000:06d}"


def field_msg(r, field="code"):
    return next(d["msg"] for d in r.json()["detail"] if d["loc"][-1] == field)


# ─────────────────────────────────────────────────────────────── on / off, the same answer

def test_off_by_default_send_refuses(db, client):  # noqa: F811
    worker(db, "Ravi", phone="+919876500001")
    r = send(client, "+919876500001")
    assert r.status_code == 403
    assert send(client, "+919876500001", "reset").status_code == 403
    assert codes_sent(db) == 0
    cfg = client.get("/api/auth/portal-config").json()
    assert cfg["otp_login"] is False and cfg["password_reset"] is False


def test_portal_config_says_when_it_is_on(db, client, monkeypatch):  # noqa: F811
    turn_on(db)
    cfg = client.get("/api/auth/portal-config").json()
    assert cfg["otp_login"] is True and cfg["password_reset"] is True
    monkeypatch.setattr(settings, "PORTAL_MODE", "hr_only")
    assert client.get("/api/auth/portal-config").json()["otp_login"] is False


def test_unknown_login_gets_the_same_answer(db, client):  # noqa: F811
    turn_on(db)
    worker(db, "Ravi", phone="+919876500001")
    known, unknown = send(client, "+919876500001"), send(client, "+919800000099")
    assert known.status_code == unknown.status_code == 200
    assert known.json() == unknown.json() == {"sent": True, "resend_after": 60, "expires_in": 300}
    assert codes_sent(db) == 2                       # one code, on WhatsApp AND SMS (roadmap 19); none for nobody
    row = db.query(LoginCode).filter(LoginCode.login_key == "+919800000099").one()
    assert row.employee_ids == "" and row.channel is None
    # and the gap answers alike too
    assert send(client, "+919876500001").status_code == send(client, "+919800000099").status_code == 429
    # a code for nobody can never be right
    assert verify(client, "+919800000099", "123456").status_code == 422


# ─────────────────────────────────────────────────────────────── sign in

def test_sign_in_with_a_code(db, client):  # noqa: F811
    turn_on(db)
    emp = worker(db, "Ravi", phone="9876500001", code="E100")       # saved without the country code
    assert send(client, "+91 98765 00001").status_code == 200
    logs = db.query(MessageLog).filter(MessageLog.event == "login_code").order_by(MessageLog.id).all()
    assert [(m.to, m.channel, m.status) for m in logs] == [("+919876500001", "whatsapp", "test"),
                                                           ("+919876500001", "sms", "test")]   # roadmap 19
    r = verify(client, "+91 98765 00001", last_code(db))
    assert r.status_code == 200, r.text
    tok = r.json()
    assert tok["employee_id"] == emp.id and tok["role"] == "employee" and tok["access_token"]
    assert db.query(RefreshToken).filter_by(employee_id=emp.id).one().method == "code"
    ev = db.query(LoginEvent).filter_by(employee_id=emp.id, ok=True).one()
    assert ev.method == "code"
    # single use
    assert verify(client, "+91 98765 00001", last_code(db)).status_code == 422


def test_employee_code_and_hindi(db, client):  # noqa: F811
    turn_on(db)
    emp = worker(db, "Sita Devi", phone="+919876500002", code="E200")
    emp.language = "hi"
    db.commit()
    assert send(client, "e200").status_code == 200
    logs = db.query(MessageLog).filter(MessageLog.event == "login_code").all()
    assert len(logs) == 2 and all("मिनट" in m.body for m in logs)
    assert verify(client, "E200", last_code(db)).json()["employee_id"] == emp.id


def test_email_only_for_people_without_a_phone_and_never_to_no_email(db, client, emails):  # noqa: F811
    turn_on(db, deliver_to="first")                                  # roadmap 18: 17's "first channel that works"
    worker(db, "Anil", code="E300")                                   # anil@example.test, no phone
    worker(db, "Bina", code="E301", email=f"e301@{NO_EMAIL_DOMAIN}")  # no phone, no real email
    worker(db, "Chet", phone="+919876500003", code="E302")            # a phone: no email
    for c in ("E300", "E301", "E302"):
        assert send(client, c).status_code == 200
    assert [e[0] for e in emails] == ["anil@example.test"]
    code = re.search(r"<b>(\d{6})</b>", emails[0][2]).group(1)
    assert verify(client, "E300", code).status_code == 200
    assert codes_sent(db) == 1                                        # Chet's, by WhatsApp


def test_a_code_runs_out_after_5_minutes(db, client, clock):  # noqa: F811
    turn_on(db)
    worker(db, "Ravi", phone="+919876500001")
    send(client, "+919876500001")
    code = last_code(db)
    clock.advance(minutes=5, seconds=1)
    r = verify(client, "+919876500001", code)
    assert r.status_code == 422 and "run out" in field_msg(r)


def test_five_wrong_tries_end_the_code(db, client):  # noqa: F811
    turn_on(db)
    login_security.save_policy(db, {"lockout_attempts": 10})
    worker(db, "Ravi", phone="+919876500001")
    send(client, "+919876500001")
    code = last_code(db)
    for left in (4, 3, 2, 1):
        r = verify(client, "+919876500001", wrong(code))
        assert r.status_code == 422 and f"{left} tr" in field_msg(r)
    r = verify(client, "+919876500001", wrong(code))
    assert "Too many wrong tries" in field_msg(r)
    r = verify(client, "+919876500001", code)                          # even the right one now
    assert r.status_code == 422 and "Too many wrong tries" in field_msg(r)


def test_wrong_codes_count_towards_the_lock(db, client):  # noqa: F811
    turn_on(db)
    emp = worker(db, "Ravi", phone="+919876500001")
    send(client, "+919876500001")
    code = last_code(db)
    for _ in range(4):
        assert verify(client, "+919876500001", wrong(code)).status_code == 422
    assert verify(client, "+919876500001", wrong(code)).status_code == 423
    assert db.get(AccountSecurity, emp.id).locked_until is not None
    # locked: the password is refused too, and so is the next code
    assert client.post("/api/auth/login", json={"email": emp.email, "password": PW}).status_code == 423


def test_resend_gap_and_only_the_newest_code_works(db, client, clock):  # noqa: F811
    turn_on(db)
    worker(db, "Ravi", phone="+919876500001")
    send(client, "+919876500001")
    first = last_code(db)
    r = send(client, "+919876500001")
    assert r.status_code == 429 and int(r.headers["Retry-After"]) > 0
    clock.advance(seconds=61)
    assert send(client, "+919876500001").status_code == 200
    second = last_code(db)
    if first != second:
        assert verify(client, "+919876500001", first).status_code == 422
    assert verify(client, "+919876500001", second).status_code == 200


def test_five_an_hour_per_login(db, client, clock):  # noqa: F811
    turn_on(db)
    worker(db, "Ravi", phone="+919876500001")
    for login in ("+919876500001", "+919800000099"):                  # known and unknown alike
        for _ in range(5):
            assert send(client, login).status_code == 200
            clock.advance(seconds=61)
        assert send(client, login).status_code == 429
    clock.advance(minutes=60)
    assert send(client, "+919876500001").status_code == 200


def test_five_an_hour_per_person_whatever_they_type(db, client, clock):  # noqa: F811
    turn_on(db)
    worker(db, "Ravi", phone="+919876500001", code="E100")
    for _ in range(5):
        send(client, "+919876500001")
        clock.advance(seconds=61)
    before = codes_sent(db)
    r = send(client, "E100")                                           # another login, the same person
    assert r.status_code == 200 and r.json()["sent"] is True          # the same answer...
    assert codes_sent(db) == before                                   # ...but nothing sent


def test_twenty_an_hour_per_network_address(db, client):  # noqa: F811
    turn_on(db)
    for i in range(20):
        assert send(client, f"+9198000001{i:02d}").status_code == 200
    r = send(client, "+919800000999")
    assert r.status_code == 429


# ─────────────────────────────────────────────────────────────── a shared phone

def test_shared_phone_choose_yourself(db, client):  # noqa: F811
    turn_on(db)
    a = worker(db, "Ravi Kumar", phone="+919876500005", code="E501")
    b = worker(db, "Sita Kumari", phone="+919876500005", code="E502")
    worker(db, "Hari", phone="+919876500005", code="H1", role="admin")   # HR on the same phone: never listed
    off = worker(db, "Old", phone="+919876500005", code="E503")
    off.is_active = False
    db.commit()
    send(client, "+919876500005")
    r = verify(client, "+919876500005", last_code(db))
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["choose"] == [{"id": a.id, "first_name": "Ravi", "employee_code": "E501"},
                             {"id": b.id, "first_name": "Sita", "employee_code": "E502"}]
    bad = client.post("/api/auth/code/choose", json={"choice_token": out["choice_token"], "employee_id": off.id})
    assert bad.status_code == 422
    r = client.post("/api/auth/code/choose", json={"choice_token": out["choice_token"], "employee_id": b.id})
    assert r.status_code == 200 and r.json()["employee_id"] == b.id
    again = client.post("/api/auth/code/choose", json={"choice_token": out["choice_token"], "employee_id": a.id})
    assert again.status_code == 401                                   # once only


# ─────────────────────────────────────────────────────────────── who may not

def test_hr_never_signs_in_with_a_code(db, client):  # noqa: F811
    turn_on(db)
    worker(db, "Hari", phone="+919876500006", code="H6", role="admin")
    for login in ("+919876500006", "H6", "hari@example.test"):
        assert send(client, login).json()["sent"] is True
    assert codes_sent(db) == 0
    assert verify(client, "H6", "123456").status_code == 422


def test_portal_hr_only_refuses_employees(db, client, monkeypatch):  # noqa: F811
    turn_on(db)
    worker(db, "Ravi", phone="+919876500001", code="E100")
    monkeypatch.setattr(settings, "PORTAL_MODE", "hr_only")
    assert send(client, "E100").status_code == 403                    # no code sign-in at all
    assert send(client, "E100", "reset").status_code == 200           # the same answer, nothing sent
    assert codes_sent(db, "reset_code") == 0


def test_scim_blocked_and_sso_only_are_refused(db, client, monkeypatch, clock):  # noqa: F811
    from app.services import sso
    turn_on(db)
    a = worker(db, "Scim", phone="+919876500007", code="S1")
    b = worker(db, "Ssoonly", phone="+919876500008", code="S2")
    monkeypatch.setattr(sso, "sign_in_blocked", lambda db, e: e.id == a.id)
    monkeypatch.setattr(sso, "password_login_blocked", lambda db, e: e.id == b.id)
    for login in ("S1", "S2"):
        send(client, login)
        send(client, login, "reset")
    assert codes_sent(db) == 0 and codes_sent(db, "reset_code") == 0
    # blocked after the code went: told after the right code
    monkeypatch.setattr(sso, "sign_in_blocked", lambda db, e: False)
    clock.advance(seconds=61)
    send(client, "S1")
    code = last_code(db)
    monkeypatch.setattr(sso, "sign_in_blocked", lambda db, e: e.id == a.id)
    r = verify(client, "S1", code)
    assert r.status_code == 403 and "identity provider" in r.json()["detail"]


def test_disabled_and_outside_the_sites(db, client):  # noqa: F811
    other = Location(name="Jebel Ali", timezone="Asia/Dubai", is_active=True)
    db.add(other)
    db.commit()
    turn_on(db, location_ids=[other.id])
    worker(db, "Ravi", phone="+919876500001")                         # Head Office (the default site)
    off = worker(db, "Gone", phone="+919876500009")
    off.is_active = False
    db.commit()
    send(client, "+919876500001")
    send(client, "+919876500009")
    assert codes_sent(db) == 0


# ─────────────────────────────────────────────────────────────── forgot password

def test_reset_by_code_ends_sessions_clears_the_lock_audits_and_tells(db, client, emails, monkeypatch):  # noqa: F811
    told = []
    monkeypatch.setattr(messaging, "notify_employee", lambda db, emp, event, **kw: told.append((emp.id, event, kw)))
    turn_on(db)
    emp = worker(db, "Ravi", phone="+919876500001", code="E100")
    assert client.post("/api/auth/login", json={"email": "E100", "password": PW}).status_code == 200
    for _ in range(5):                                                # locked
        login_security.record_failure(db, emp, None, "E100", "wrong_password")
    assert login_security.locked_minutes(db, emp)
    assert send(client, "E100", "reset").status_code == 200
    assert emails and emails[-1][0] == "ravi@example.test"            # a real email first for a reset
    code = re.search(r"<b>(\d{6})</b>", emails[-1][2]).group(1)
    r = verify(client, "E100", code, "reset")
    assert r.status_code == 200, r.text
    token = r.json()["reset_token"]
    weak = client.post("/api/auth/password/reset", json={"reset_token": token, "new_password": "short"})
    assert weak.status_code == 422
    r = client.post("/api/auth/password/reset", json={"reset_token": token, "new_password": NEW_PW})
    assert r.status_code == 200 and r.json() == {"reset": True}
    db.refresh(emp)
    assert verify_password(NEW_PW, emp.hashed_password)
    assert db.query(RefreshToken).filter_by(employee_id=emp.id, revoked_at=None).count() == 0
    assert not login_security.locked_minutes(db, emp)
    assert db.query(AuditLog).filter_by(action="password_reset_by_code", performed_by=emp.id).count() == 1
    assert db.query(Notification).filter_by(employee_id=emp.id, title="Your password was changed").count() == 1
    assert told and told[-1][1] == "hr_message" and "tell HR now" in told[-1][2]["message"]
    assert client.post("/api/auth/password/reset", json={"reset_token": token, "new_password": NEW_PW}).status_code == 401
    assert client.post("/api/auth/login", json={"email": "E100", "password": NEW_PW}).status_code == 200


def test_reset_by_phone_goes_to_the_phone(db, client):  # noqa: F811
    turn_on(db)
    worker(db, "Ravi", phone="+919876500001")
    send(client, "+919876500001", "reset")
    r = verify(client, "+919876500001", last_code(db, "reset_code"), "reset")
    assert r.status_code == 200 and "reset_token" in r.json()


def test_hr_reset_needs_the_authenticator(db, client, emails):  # noqa: F811
    turn_on(db)
    hr = worker(db, "Hema", role="admin", code="H9")
    _secret = mfa.start_setup(db, hr)["secret"]
    recovery = mfa.confirm_setup(db, hr, mfa.totp(_secret))
    assert send(client, "hema@example.test", "reset").status_code == 200
    code = re.search(r"<b>(\d{6})</b>", emails[-1][2]).group(1)
    first = verify(client, "hema@example.test", code, "reset")
    assert first.status_code == 200 and first.json() == {"mfa_required": True}
    bad = verify(client, "hema@example.test", code, "reset", mfa_code="000000")
    assert bad.status_code == 422 and field_msg(bad, "mfa_code")
    ok = verify(client, "hema@example.test", code, "reset", recovery_code=recovery[0])
    assert ok.status_code == 200 and ok.json()["reset_token"]
    assert client.post("/api/auth/password/reset", json={"reset_token": ok.json()["reset_token"],
                                                         "new_password": NEW_PW}).status_code == 200


def test_hr_without_an_authenticator_asks_another_hr(db, client, emails):  # noqa: F811
    turn_on(db)
    worker(db, "Hema", role="admin", code="H9")
    send(client, "H9", "reset")
    code = re.search(r"<b>(\d{6})</b>", emails[-1][2]).group(1)
    r = verify(client, "H9", code, "reset")
    assert r.status_code == 403 and r.json()["detail"] == login_codes.HR_ASK_OTHER


def test_code_sign_in_retires_a_temporary_password(db, client):  # noqa: F811
    turn_on(db)
    emp = worker(db, "Ravi", phone="+919876500001")
    emp.must_change_password = True
    db.commit()
    send(client, "+919876500001")
    r = verify(client, "+919876500001", last_code(db))
    assert r.status_code == 200 and r.json()["must_change_password"] is False
    db.refresh(emp)
    assert not verify_password(PW, emp.hashed_password)


# ─────────────────────────────────────────────────────────────── the message log

class FakeResponse:
    def __init__(self, status, data):
        self.status_code, self._data, self.content = status, data, b"x"

    def json(self):
        return self._data


class FakeTwilio:
    """WhatsApp refused, SMS accepted."""
    def __init__(self):
        self.calls = []

    def post(self, url, **kw):
        self.calls.append(kw["data"])
        if kw["data"]["To"].startswith("whatsapp:"):
            return FakeResponse(400, {"code": 63016, "message": "outside the window"})
        return FakeResponse(201, {"sid": "SM1"})


def test_code_masked_in_the_log_and_sms_after_whatsapp_fails(db):  # noqa: F811
    messaging.save_settings(db, {"provider": "twilio", "twilio": {"account_sid": "AC1", "from_sms": "+15550001",
                                                                   "from_whatsapp": "+15550002"}}, twilio_token="tok")
    fake = FakeTwilio()
    log = messaging.send_code(db, "+919876500001", "login_code", "482913", background=False, client=fake)
    assert log.channel == "sms" and log.status == "sent"
    logs = db.query(MessageLog).order_by(MessageLog.id).all()
    assert [m.channel for m in logs] == ["whatsapp", "sms"] and logs[0].status == "failed"
    assert all("482913" not in m.body and "••••••" in m.body for m in logs)
    assert "482913" in fake.calls[-1]["Body"]                        # the person gets the real code


def test_code_shown_in_the_log_in_test_mode(db):  # noqa: F811
    log = messaging.send_code(db, "+919876500001", "reset_code", "482913", background=False)
    assert log.status == "test" and "482913" in log.body


def test_send_with_a_real_provider_never_blocks_the_request(db, client, monkeypatch):  # noqa: F811
    turn_on(db)
    worker(db, "Ravi", phone="+919876500001")
    messaging.save_settings(db, {"provider": "twilio", "twilio": {"account_sid": "AC1", "from_sms": "+15550001"}},
                            twilio_token="tok")
    started = []
    monkeypatch.setattr(messaging.threading, "Thread", lambda **kw: type("T", (), {"start": lambda s: started.append(kw)})())
    assert send(client, "+919876500001").status_code == 200
    log = db.query(MessageLog).one()
    assert log.channel == "sms" and log.status == "queued" and "••••••" in log.body and started


# ─────────────────────────────────────────────────────────────── HR's settings

def _hr_headers(client, db):  # noqa: F811
    worker(db, "Boss", role="admin")
    tok = client.post("/api/auth/login", json={"email": "boss@example.test", "password": PW}).json()
    return {"Authorization": f"Bearer {tok['access_token']}"}


def test_hr_settings_today_and_data_check(db, client):  # noqa: F811
    h = _hr_headers(client, db)
    worker(db, "Nophone", code="N1")
    worker(db, "Badphone", phone="12", code="N2")
    worker(db, "Share1", phone="+919876500005", code="N3")
    worker(db, "Share2", phone="+919876500005", code="N4")
    r = client.put("/api/security/codes", headers=h, json={"enabled": True, "channels": ["sms", "whatsapp"]})
    assert r.status_code == 200, r.text
    assert r.json()["enabled"] is True and r.json()["channels"] == ["sms", "whatsapp"]
    send(client, "N3")
    view = client.get("/api/security/codes", headers=h).json()
    assert view["today"]["sent"] == 1 and view["today"]["by_channel"] == {"sms": 1, "whatsapp": 1}
    chk = view["check"]
    assert [p["name"] for p in chk["no_phone"]] == ["Nophone"]
    assert [p["name"] for p in chk["invalid_phone"]] == ["Badphone"]
    assert chk["shared_phones_total"] == 1 and chk["people_on_shared_phones"] == 2
    assert client.put("/api/security/codes", headers=h, json={"channels": ["fax"]}).status_code == 422
    assert db.query(AuditLog).filter_by(action="otp_settings_changed").count() == 1
    # not HR: no settings
    tok = client.post("/api/auth/login", json={"email": "nophone@example.test", "password": PW}).json()
    assert client.get("/api/security/codes", headers={"Authorization": f"Bearer {tok['access_token']}"}).status_code == 403
