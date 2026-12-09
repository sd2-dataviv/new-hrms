"""Phase 17 A: sign-in security. TOTP (RFC 6238), recovery codes, the two-step login,
MFA required for HR (grace period, set-up during sign-in, demo logins exempt), remember
this device, lockout, password policy, sessions, HR actions, the unusual sign-in alert."""
import base64
from datetime import datetime, timedelta

import pytest
from pydantic import ValidationError

import app.models.security  # noqa: F401  (models/__init__ is wired by the lead)
from app.core.config import settings
from app.core.rate_limit import limiter
from app.core.security import hash_password
from app.models.audit_log import AuditLog
from app.models.notification import Notification
from app.models.refresh_token import RefreshToken
from app.models.security import AccountSecurity, LoginEvent
from app.routers import auth as auth_router
from app.schemas.auth import ChangePasswordRequest, PasswordResetRequest, RegisterRequest
from app.services import login_security, messaging, mfa
from test_punches import db, make_employee  # noqa: F401

pytestmark = pytest.mark.unit

PW = "Factory@2026"
RFC_KEY = b"12345678901234567890"
RFC_SECRET = base64.b32encode(RFC_KEY).decode()
CHROME_WIN = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Safari/537.36"
FIREFOX_ANDROID = "Mozilla/5.0 (Android 14; Mobile; rv:131.0) Gecko/131.0 Firefox/131.0"


# ─────────────────────────────────────────────────────────────── fixtures

class Clock:
    """Moves every clock the sign-in code reads: datetimes and the TOTP unix time."""
    def __init__(self, monkeypatch):
        self.offset = timedelta(0)
        real = datetime.utcnow
        self.now = lambda: real() + self.offset
        for mod in (login_security, mfa):
            monkeypatch.setattr(mod, "_now", self.now)
        from app.routers import security as sec
        monkeypatch.setattr(sec, "_now", self.now)
        import time as _t
        real_epoch = _t.time
        monkeypatch.setattr(mfa, "_epoch", lambda: real_epoch() + self.offset.total_seconds())

    def advance(self, **kw):
        self.offset += timedelta(**kw)

    def code(self, secret, steps=0):
        return mfa.totp(secret, at=mfa._epoch() + steps * mfa.STEP)


@pytest.fixture
def clock(monkeypatch):
    return Clock(monkeypatch)


@pytest.fixture
def sent(monkeypatch):
    """WhatsApp / SMS never go out: notify_employee calls are recorded."""
    calls = []
    monkeypatch.setattr(messaging, "notify_employee", lambda db, emp, event, **kw: calls.append((emp.id, event, kw)))
    return calls


@pytest.fixture
def client(db, monkeypatch, sent, clock):  # noqa: F811
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.core.database import get_db
    from app.routers import security as security_router
    monkeypatch.setattr(settings, "PORTAL_MODE", "all_roles")
    monkeypatch.setattr(settings, "DEMO_MODE", False)
    monkeypatch.setattr(settings, "MFA_REQUIRED_FOR_HR", True)
    monkeypatch.setattr(settings, "MFA_GRACE_DAYS", 7)
    monkeypatch.setattr(limiter, "enabled", False)
    api = FastAPI()
    api.include_router(auth_router.router, prefix="/api")
    api.include_router(security_router.router, prefix="/api")
    api.dependency_overrides[get_db] = lambda: db
    return TestClient(api, headers={"User-Agent": CHROME_WIN})


def person(db, name, role="employee", password=PW):  # noqa: F811
    emp = make_employee(db, name, role=role)
    emp.hashed_password = hash_password(password)
    db.commit()
    return emp


def login(client, emp, password=PW, **extra):
    return client.post("/api/auth/login", json={"email": emp.email, "password": password, **extra})


def bearer(tokens):
    return {"Authorization": f"Bearer {tokens['access_token']}"}


def enable_mfa(db, emp):  # noqa: F811
    """MFA on through the service; returns (secret, recovery codes)."""
    secret = mfa.start_setup(db, emp)["secret"]
    codes = mfa.confirm_setup(db, emp, mfa.totp(secret))
    return secret, codes


# ─────────────────────────────────────────────────────────────── TOTP

def test_totp_matches_the_rfc_6238_vectors():
    assert mfa.totp(RFC_SECRET, at=59) == "287082"                       # 94287082 to 6 digits
    assert mfa.hotp(RFC_KEY, 59 // 30, digits=8) == "94287082"
    assert mfa.hotp(RFC_KEY, 1111111109 // 30, digits=8) == "07081804"
    assert mfa.hotp(RFC_KEY, 1234567890 // 30, digits=8) == "89005924"
    assert mfa.hotp(RFC_KEY, 2000000000 // 30, digits=8) == "69279037"


def test_one_step_either_side_and_never_twice():
    t = 1_700_000_000
    code = mfa.totp(RFC_SECRET, at=t)
    step = mfa.match_step(RFC_SECRET, code, at=t)
    assert step == t // 30
    assert mfa.match_step(RFC_SECRET, code, at=t + 30) == step            # the phone 30 s behind
    assert mfa.match_step(RFC_SECRET, code, at=t - 30) == step            # or ahead
    assert mfa.match_step(RFC_SECRET, code, at=t + 90) is None            # too far
    assert mfa.match_step(RFC_SECRET, code, at=t, last_step=step) is None  # already used
    assert mfa.match_step(RFC_SECRET, "12345", at=t) is None
    assert mfa.match_step(RFC_SECRET, f"{code[:3]} {code[3:]}", at=t) == step   # spaces are fine


def test_a_code_once_used_is_refused(db, clock):  # noqa: F811
    emp = person(db, "Reuse")
    secret, _ = enable_mfa(db, emp)
    clock.advance(seconds=60)
    code = clock.code(secret)
    assert mfa.check(db, emp, code=code) == "mfa"
    assert mfa.check(db, emp, code=code) is None


def test_secret_is_sealed_and_the_qr_is_an_svg(db):  # noqa: F811
    emp = person(db, "Sealed")
    started = mfa.start_setup(db, emp)
    assert started["qr"].startswith("data:image/svg+xml")
    assert started["otpauth_uri"].startswith("otpauth://totp/") and f"secret={started['secret']}" in started["otpauth_uri"]
    st = db.get(AccountSecurity, emp.id)
    assert started["secret"] not in (st.mfa_pending_secret or "")
    with pytest.raises(Exception):
        mfa.confirm_setup(db, emp, "000000" if mfa.totp(started["secret"]) != "000000" else "111111")
    mfa.confirm_setup(db, emp, mfa.totp(started["secret"]))
    assert mfa.is_enabled(db, emp) and started["secret"] not in db.get(AccountSecurity, emp.id).mfa_secret


def test_recovery_codes_are_single_use(db):  # noqa: F811
    emp = person(db, "Codes")
    _, codes = enable_mfa(db, emp)
    assert len(codes) == 10 and len(set(codes)) == 10
    assert mfa.check(db, emp, recovery_code=codes[0].upper()) == "recovery"
    assert mfa.check(db, emp, recovery_code=codes[0]) is None
    assert mfa.codes_left(db, emp) == 9
    new = mfa.new_recovery_codes(db, emp)
    db.commit()
    assert mfa.check(db, emp, recovery_code=codes[1]) is None             # the old set is gone
    assert mfa.check(db, emp, recovery_code=new[0]) == "recovery"


def test_mfa_token_is_not_an_access_token(db):  # noqa: F811
    emp = person(db, "Token")
    tok = mfa.mfa_token(emp, setup=False)
    assert "sub" not in mfa.jwt.decode(tok, options={"verify_signature": False})
    assert mfa.read_mfa_token(db, tok) == (emp, False)
    with pytest.raises(Exception):
        mfa.read_mfa_token(db, "nonsense")


# ─────────────────────────────────────────────────────────────── the two-step login

def test_worker_without_mfa_signs_in_normally(client, db):  # noqa: F811
    emp = person(db, "Ravi")
    r = login(client, emp)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["access_token"] and body["refresh_token"] and not body.get("mfa_required")
    assert body["mfa_setup_due"] is None
    me = client.get("/api/security/me", headers=bearer(body)).json()
    assert me["mfa"] == {"enabled": False, "enabled_at": None, "required": False, "setup_due": None,
                         "enforced": False, "recovery_codes_left": 0}


def test_login_asks_for_the_code_then_signs_in(client, db, clock):  # noqa: F811
    emp = person(db, "Meena")
    secret, codes = enable_mfa(db, emp)
    clock.advance(seconds=60)
    r = login(client, emp)
    assert r.status_code == 200
    ch = r.json()
    assert ch["mfa_required"] is True and ch["setup_required"] is False and "access_token" not in ch
    bad = client.post("/api/auth/mfa/verify", json={"mfa_token": ch["mfa_token"], "code": "000000"
                                                    if clock.code(secret) != "000000" else "111111"})
    assert bad.status_code == 422 and bad.json()["detail"][0]["loc"] == ["body", "code"]
    ok = client.post("/api/auth/mfa/verify", json={"mfa_token": ch["mfa_token"], "code": clock.code(secret)})
    assert ok.status_code == 200, ok.text
    tokens = ok.json()
    assert client.get("/api/security/me", headers=bearer(tokens)).json()["mfa"]["enabled"] is True
    # the mfa token itself opens nothing
    assert client.get("/api/security/me", headers={"Authorization": f"Bearer {ch['mfa_token']}"}).status_code == 401
    # a recovery code works once, and says how many are left
    r2 = client.post("/api/auth/mfa/verify", json={"mfa_token": login(client, emp).json()["mfa_token"],
                                                   "recovery_code": codes[3]})
    assert r2.status_code == 200 and r2.json()["recovery_codes_left"] == 9
    methods = [e.method for e in db.query(LoginEvent).filter_by(employee_id=emp.id, ok=True)]
    assert methods == ["mfa", "recovery"]


def test_hr_gets_a_grace_period_then_sets_up_during_sign_in(client, db, clock):  # noqa: F811
    hr = person(db, "Hema", role="admin")
    r = login(client, hr)
    assert r.status_code == 200 and r.json()["access_token"]
    due = r.json()["mfa_setup_due"]
    assert due == (clock.now() + timedelta(days=7)).date().isoformat()
    me = client.get("/api/security/me", headers=bearer(r.json())).json()["mfa"]
    assert me["required"] and not me["enforced"] and me["setup_due"] == due

    clock.advance(days=8)                                                 # the grace period is over
    ch = login(client, hr).json()
    assert ch["mfa_required"] and ch["setup_required"]
    assert client.post("/api/auth/mfa/verify", json={"mfa_token": ch["mfa_token"], "code": "123456"}).status_code == 409
    started = client.post("/api/auth/mfa/setup/start", json={"mfa_token": ch["mfa_token"]})
    assert started.status_code == 200
    secret = started.json()["secret"]
    done = client.post("/api/auth/mfa/setup/confirm", json={"mfa_token": ch["mfa_token"], "code": clock.code(secret)})
    assert done.status_code == 200, done.text
    assert len(done.json()["recovery_codes"]) == 10 and done.json()["access_token"]
    # from now on the code is asked; the set-up can't be started again with a normal challenge
    ch2 = login(client, hr).json()
    assert ch2["mfa_required"] and not ch2["setup_required"]
    assert client.post("/api/auth/mfa/setup/start", json={"mfa_token": ch2["mfa_token"]}).status_code == 409
    assert db.query(AuditLog).filter_by(action="mfa_enabled", performed_by=hr.id).count() == 1


def test_policy_off_or_demo_login_is_never_forced(client, db, clock, monkeypatch):  # noqa: F811
    hr = person(db, "Harish", role="admin")
    login_security.save_policy(db, {"mfa_grace_days": 0})
    assert login(client, hr).json()["setup_required"] is True
    login_security.save_policy(db, {"mfa_required_for_hr": False})
    assert login(client, hr).json()["access_token"]
    login_security.save_policy(db, {"mfa_required_for_hr": True})
    demo = person(db, "Demo", role="admin")
    demo.email = "admin@company.com"
    db.commit()
    monkeypatch.setattr(settings, "DEMO_MODE", True)
    r = login(client, demo)
    assert r.json()["access_token"] and r.json()["mfa_setup_due"] is None


def test_required_mfa_cant_be_turned_off_but_optional_can(client, db, clock):  # noqa: F811
    hr = person(db, "Hari", role="admin")
    worker = person(db, "Wasim")
    for emp in (hr, worker):
        enable_mfa(db, emp)
    clock.advance(seconds=60)
    h = client.post("/api/auth/mfa/verify", json={"mfa_token": login(client, hr).json()["mfa_token"],
                                                  "code": mfa.totp(mfa.secretbox.open_(db.get(AccountSecurity, hr.id).mfa_secret))}).json()
    assert client.post("/api/security/mfa/disable", json={"password": PW}, headers=bearer(h)).status_code == 409
    clock.advance(seconds=60)
    w = client.post("/api/auth/mfa/verify", json={"mfa_token": login(client, worker).json()["mfa_token"],
                                                  "code": mfa.totp(mfa.secretbox.open_(db.get(AccountSecurity, worker.id).mfa_secret))}).json()
    assert client.post("/api/security/mfa/disable", json={"password": "wrong-one!!"}, headers=bearer(w)).status_code == 422
    r = client.post("/api/security/mfa/disable", json={"password": PW}, headers=bearer(w))
    assert r.status_code == 200 and r.json()["mfa"]["enabled"] is False
    assert login(client, worker).json()["access_token"]


def test_my_page_sets_up_mfa_and_new_codes(client, db, clock):  # noqa: F811
    emp = person(db, "Selfie")
    t = login(client, emp).json()
    s = client.post("/api/security/mfa/setup/start", headers=bearer(t)).json()
    done = client.post("/api/security/mfa/setup/confirm", json={"code": clock.code(s["secret"])}, headers=bearer(t))
    assert done.status_code == 200 and len(done.json()["recovery_codes"]) == 10
    new = client.post("/api/security/mfa/recovery-codes", json={"password": PW}, headers=bearer(t))
    assert new.status_code == 200 and set(new.json()["recovery_codes"]).isdisjoint(done.json()["recovery_codes"])


# ─────────────────────────────────────────────────────────────── remember this device

def test_remembered_device_skips_the_code_and_can_be_revoked(client, db, clock):  # noqa: F811
    emp = person(db, "Device")
    secret, _ = enable_mfa(db, emp)
    clock.advance(seconds=60)
    ch = login(client, emp).json()
    t = client.post("/api/auth/mfa/verify", json={"mfa_token": ch["mfa_token"], "code": clock.code(secret),
                                                  "remember_device": True}).json()
    device = t["device_token"]
    assert device
    straight = login(client, emp, device_token=device).json()
    assert straight.get("access_token") and not straight.get("mfa_required")
    # someone else's device token is no use
    other = person(db, "Other")
    enable_mfa(db, other)
    assert login(client, other, device_token=device).json()["mfa_required"]
    devices = client.get("/api/security/devices", headers=bearer(t)).json()
    assert len(devices) == 1 and devices[0]["label"] == "Chrome on Windows"
    assert client.delete(f"/api/security/devices/{devices[0]['id']}", headers=bearer(t)).status_code == 200
    assert login(client, emp, device_token=device).json()["mfa_required"]
    # and it runs out after 30 days
    clock.advance(seconds=60)
    t2 = client.post("/api/auth/mfa/verify", json={"mfa_token": login(client, emp).json()["mfa_token"],
                                                   "code": clock.code(secret), "remember_device": True}).json()
    clock.advance(days=31)
    assert login(client, emp, device_token=t2["device_token"]).json()["mfa_required"]


# ─────────────────────────────────────────────────────────────── lockout

def test_five_wrong_tries_lock_for_fifteen_minutes(client, db, clock, sent):  # noqa: F811
    hr = person(db, "Lock HR", role="admin")
    emp = person(db, "Locky")
    for i in range(4):
        clock.advance(seconds=10)                                         # 2026-12-08: the delay after 3 wrong tries
        assert login(client, emp, password=f"wrong-{i}-pass").status_code == 401
    clock.advance(seconds=10)
    fifth = login(client, emp, password="wrong-5-pass")
    assert fifth.status_code == 423 and "15 more minutes" in fifth.json()["detail"]
    assert login(client, emp).status_code == 423                         # the right password too
    titles = {(n.employee_id, n.title) for n in db.query(Notification).all()}
    assert (emp.id, "Your account was locked") in titles
    assert (hr.id, "Account locked: Locky") in titles
    assert [c[1] for c in sent if c[0] == emp.id] == ["hr_message"]
    clock.advance(minutes=10)
    assert login(client, emp).status_code == 423
    clock.advance(minutes=6)
    assert login(client, emp).status_code == 200                          # unlocked after the time
    # a success clears the count: 4 more mistakes don't lock
    for i in range(4):
        clock.advance(seconds=10)
        login(client, emp, password=f"oops-{i}-again")
    clock.advance(seconds=10)
    assert login(client, emp).status_code == 200
    reasons = [e.reason for e in db.query(LoginEvent).filter_by(employee_id=emp.id, ok=False)]
    assert reasons.count("locked_now") == 1 and "locked" in reasons and "wrong_password" in reasons


def test_wrong_codes_count_towards_the_lock_and_hr_can_unlock(client, db, clock):  # noqa: F811
    hr = person(db, "Unlock HR", role="admin")
    enable_mfa(db, hr)
    emp = person(db, "Coder")
    secret, _ = enable_mfa(db, emp)
    tok = login(client, emp).json()["mfa_token"]
    wrong = "000000" if clock.code(secret) != "000000" else "111111"
    for _ in range(4):
        clock.advance(seconds=10)
        assert client.post("/api/auth/mfa/verify", json={"mfa_token": tok, "code": wrong}).status_code == 422
    clock.advance(seconds=10)
    assert client.post("/api/auth/mfa/verify", json={"mfa_token": tok, "code": wrong}).status_code == 423
    assert login(client, emp).status_code == 423
    clock.advance(seconds=60)
    h = client.post("/api/auth/mfa/verify", json={"mfa_token": login(client, hr).json()["mfa_token"],
                                                  "code": mfa.totp(mfa.secretbox.open_(db.get(AccountSecurity, hr.id).mfa_secret))}).json()
    card = client.get(f"/api/security/employees/{emp.id}", headers=bearer(h)).json()
    assert card["locked_minutes"] in (14, 15)
    assert client.post(f"/api/security/employees/{emp.id}/unlock", headers=bearer(h)).status_code == 200
    assert login(client, emp).json()["mfa_required"]


# ─────────────────────────────────────────────────────────────── password policy

def test_password_policy_for_new_passwords_only(client, db):  # noqa: F811
    assert login_security.password_problem("short1!") == "Password must be at least 10 characters"
    assert "too common" in login_security.password_problem("Password123")
    assert "too common" in login_security.password_problem("aaaaaaaaaaaa")
    for fine in ("Welcome@123", "employee123", "Applicant@2026", "Factory@2026"):
        assert login_security.password_problem(fine) is None
    for model, field in ((ChangePasswordRequest, {"current_password": "x"}), (PasswordResetRequest, {})):
        with pytest.raises(ValidationError):
            model(**field, new_password="Short@12")
        with pytest.raises(ValidationError):
            model(**field, new_password="qwertyuiop")
    with pytest.raises(ValidationError):
        RegisterRequest(name="N", email="n@example.test", password="iloveyou123")
    from app.schemas.employee import EmployeeCreate
    with pytest.raises(ValidationError):
        EmployeeCreate(name="N", email="n@example.test", password="admin123")
    # an existing short password still signs in (the policy is for new ones)
    old = person(db, "Oldpw", password="admin123")
    assert login(client, old, password="admin123").status_code == 200
    t = login(client, old, password="admin123").json()
    r = client.post("/api/auth/change-password", json={"current_password": "admin123", "new_password": "admin1234"},
                    headers=bearer(t))
    assert r.status_code == 422
    r = client.post("/api/auth/change-password", json={"current_password": "admin123", "new_password": "Brand-new-2026"},
                    headers=bearer(t))
    assert r.status_code == 200
    assert db.get(AccountSecurity, old.id).password_changed_at is not None


def test_optional_password_expiry(client, db, clock):  # noqa: F811
    emp = person(db, "Expiry")
    assert login(client, emp).json()["must_change_password"] is False
    login_security.save_policy(db, {"password_expiry_days": 30})
    assert login(client, emp).json()["must_change_password"] is False    # the clock starts now
    clock.advance(days=31)
    assert login(client, emp).json()["must_change_password"] is True
    with pytest.raises(Exception):
        login_security.save_policy(db, {"password_expiry_days": 5})


# ─────────────────────────────────────────────────────────────── sessions

def test_sessions_list_and_sign_out_one_or_all(client, db):  # noqa: F811
    emp = person(db, "Sessions")
    a = login(client, emp).json()
    b = client.post("/api/auth/login", json={"email": emp.email, "password": PW},
                    headers={"User-Agent": FIREFOX_ANDROID}).json()
    c = login(client, emp).json()
    rows = client.get("/api/security/sessions", headers=bearer(a)).json()
    assert len(rows) == 3 and rows[0]["current"] and sum(r["current"] for r in rows) == 1
    assert {r["device"] for r in rows} == {"Chrome on Windows", "Firefox on Android"}
    # rotation keeps one row per session, and the start
    b2 = client.post("/api/auth/refresh", json={"refresh_token": b["refresh_token"]}).json()
    rows = client.get("/api/security/sessions", headers=bearer(a)).json()
    assert len(rows) == 3
    firefox = next(r for r in rows if r["device"] == "Firefox on Android")
    assert client.delete(f"/api/security/sessions/{firefox['id']}", headers=bearer(a)).status_code == 200
    assert client.post("/api/auth/refresh", json={"refresh_token": b2["refresh_token"]}).status_code == 401
    assert client.delete(f"/api/security/sessions/{firefox['id']}", headers=bearer(a)).status_code == 404
    # someone else's session can't be ended
    other = login(client, person(db, "Stranger")).json()
    mine = client.get("/api/security/sessions", headers=bearer(a)).json()
    assert client.delete(f"/api/security/sessions/{mine[0]['id']}", headers=bearer(other)).status_code == 404
    assert client.post("/api/security/sessions/sign-out-all", json={}, headers=bearer(a)).json()["ended"] == 1
    assert client.post("/api/auth/refresh", json={"refresh_token": c["refresh_token"]}).status_code == 401
    assert client.post("/api/auth/refresh", json={"refresh_token": a["refresh_token"]}).status_code == 200


def test_sign_in_history_shows_the_last_twenty(client, db, clock):  # noqa: F811
    emp = person(db, "History")
    for i in range(3):
        login(client, emp, password=f"nope-{i}-nope")
    clock.advance(seconds=10)
    t = None
    for _ in range(20):
        t = login(client, emp).json()
    rows = client.get("/api/security/sign-ins", headers=bearer(t)).json()
    assert len(rows) == 20 and all(r["ok"] for r in rows) and rows[0]["device"] == "Chrome on Windows"


# ─────────────────────────────────────────────────────────────── HR actions

def test_hr_signs_someone_out_everywhere_and_resets_mfa(client, db, clock):  # noqa: F811
    hr = person(db, "Head", role="admin")
    emp = person(db, "Target")
    secret, _ = enable_mfa(db, emp)
    clock.advance(seconds=60)
    t = client.post("/api/auth/mfa/verify", json={"mfa_token": login(client, emp).json()["mfa_token"],
                                                  "code": clock.code(secret), "remember_device": True}).json()
    h = login(client, hr).json()
    assert client.get(f"/api/security/employees/{emp.id}", headers=bearer(t)).status_code == 403   # not for workers
    card = client.get(f"/api/security/employees/{emp.id}", headers=bearer(h)).json()
    assert card["mfa"]["enabled"] and card["sessions"] == 1 and card["devices"] == 1 and card["sign_ins"]

    out = client.post(f"/api/security/employees/{emp.id}/sign-out-everywhere", headers=bearer(h))
    assert out.status_code == 200 and out.json() == {"sessions_ended": 1, "devices_forgotten": 1}
    assert client.post("/api/auth/refresh", json={"refresh_token": t["refresh_token"]}).status_code == 401
    assert login(client, emp, device_token=t["device_token"]).json()["mfa_required"]

    reset = client.post(f"/api/security/employees/{emp.id}/reset-mfa", headers=bearer(h))
    assert reset.status_code == 200 and reset.json()["mfa"]["enabled"] is False
    assert login(client, emp).json()["access_token"]                     # a worker: optional, so straight in
    for action in ("hr_sign_out_everywhere", "hr_mfa_reset"):
        row = db.query(AuditLog).filter_by(action=action, performed_by=hr.id).one()
        assert row.resource_id == str(emp.id)
    # never on yourself
    assert client.post(f"/api/security/employees/{hr.id}/reset-mfa", headers=bearer(h)).status_code == 403
    assert client.post(f"/api/security/employees/{hr.id}/sign-out-everywhere", headers=bearer(h)).status_code == 403


def test_policy_is_hr_only_and_checked(client, db):  # noqa: F811
    hr = person(db, "Pol HR", role="admin")
    w = login(client, person(db, "Pol W")).json()
    h = login(client, hr).json()
    assert client.get("/api/security/policy", headers=bearer(w)).status_code == 403
    assert client.get("/api/security/policy", headers=bearer(h)).json()["lockout_attempts"] == 5
    bad = client.put("/api/security/policy", json={"lockout_attempts": 1}, headers=bearer(h))
    assert bad.status_code == 422 and bad.json()["detail"][0]["loc"] == ["body", "lockout_attempts"]
    ok = client.put("/api/security/policy", json={"lockout_attempts": 3, "mfa_grace_days": 14}, headers=bearer(h))
    assert ok.json()["lockout_attempts"] == 3 and ok.json()["mfa_grace_days"] == 14
    assert db.query(AuditLog).filter_by(action="signin_policy_changed").count() == 1


# ─────────────────────────────────────────────────────────────── unusual sign-in

def test_unusual_sign_in_alerts_once(client, db, sent):  # noqa: F811
    emp = person(db, "Traveller")
    assert login(client, emp).status_code == 200                          # the first ever: nothing to compare
    login(client, emp)
    assert sent == []
    assert client.post("/api/auth/login", json={"email": emp.email, "password": PW},
                       headers={"User-Agent": FIREFOX_ANDROID}).status_code == 200
    assert [c[1] for c in sent] == ["hr_message"] and "Firefox on Android" in sent[0][2]["message"]
    client.post("/api/auth/login", json={"email": emp.email, "password": PW}, headers={"User-Agent": FIREFOX_ANDROID})
    assert len(sent) == 1                                                 # once: the device is known now
    # a new country (from the proxy's header)
    client.post("/api/auth/login", json={"email": emp.email, "password": PW}, headers={"CF-IPCountry": "IN"})
    assert len(sent) == 1                                                 # no country seen before: not unusual
    client.post("/api/auth/login", json={"email": emp.email, "password": PW}, headers={"CF-IPCountry": "AE"})
    assert len(sent) == 2 and "in AE" in sent[1][2]["message"]
    alerts = db.query(Notification).filter_by(employee_id=emp.id, title="New sign-in to your account").count()
    assert alerts == 2
    assert db.query(LoginEvent).filter_by(employee_id=emp.id, unusual=True).count() == 2


def test_device_names():
    assert login_security.device_of(CHROME_WIN) == "Chrome on Windows"
    assert login_security.device_of(FIREFOX_ANDROID) == "Firefox on Android"
    iphone = "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1"
    assert login_security.device_of(iphone) == "Safari on iOS"
    edge = CHROME_WIN + " Edg/130.0"
    assert login_security.device_of(edge) == "Edge on Windows"
    assert login_security.device_of(None) is None
    assert login_security.device_of("x", client="desktop-agent") == "Attendance agent"


# ─────────────────────────────────────────────────────────────── SSO callers

def test_issue_still_works_without_the_new_arguments(db, sent):  # noqa: F811
    """platform_sso and the OIDC router call _issue(db, employee, request) as before."""
    emp = person(db, "Sso")
    t = auth_router._issue(db, emp)
    assert t.access_token and t.refresh_token and t.employee_id == emp.id and t.device_token is None
    t2 = auth_router._issue(db, emp, None)
    assert t2.refresh_token != t.refresh_token
    rows = db.query(RefreshToken).filter_by(employee_id=emp.id).all()
    assert len(rows) == 2 and all(r.started_at for r in rows)
    assert db.query(LoginEvent).filter_by(employee_id=emp.id, ok=True).count() == 2
    t3 = auth_router._issue(db, emp, None, method="sso")
    assert t3.access_token
    assert db.query(LoginEvent).filter_by(employee_id=emp.id, method="sso").count() == 1
