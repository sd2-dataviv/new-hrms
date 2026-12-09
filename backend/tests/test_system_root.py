"""Roadmap 20: the system root (super user) and "set your password" links.

The first root from SYSTEM_ROOT_EMAIL; root sign-in (password + email code / authenticator), its own
token (no employee API with it, no system API with an employee token), companies, factories and
Admins scoped to companies; the invitation email and link (2 days, once, a new one ends the old,
"send me a new link"); no sign-in before the password is set; HR's "email a link" choice; the
last root stays; every root action audited. Emails are recorded, never sent.

    pytest tests/test_system_root.py -v
"""
import re
from datetime import datetime, timedelta

import pytest

import app.models.login_code  # noqa: F401
import app.models.security  # noqa: F401
from app.core.config import settings
from app.core.rate_limit import limiter
from app.core.security import hash_password
from app.models.audit_log import AuditLog
from app.models.employee import Employee
from app.models.location import Location
from app.models.org import HRScope, LegalEntity
from app.models.system_user import PasswordLink, SystemUser
from app.services import mfa, password_links, system_root
from test_punches import db  # noqa: F401

pytestmark = pytest.mark.unit

ROOT = "root@company.com"
PW = "Saffron-Loom-77"
APP = "http://app.test"


class Clock:
    def __init__(self, monkeypatch):
        self.offset = timedelta(0)
        real = datetime.utcnow
        self.now = lambda: real() + self.offset
        for mod in (password_links, system_root):
            monkeypatch.setattr(mod, "_now", self.now)

    def advance(self, **kw):
        self.offset += timedelta(**kw)


@pytest.fixture
def clock(monkeypatch):
    return Clock(monkeypatch)


@pytest.fixture
def mails(monkeypatch):
    """(to, subject, html) of every email; email counts as set up."""
    sent = []
    monkeypatch.setattr(password_links, "_send", lambda to, subject, html: sent.append((to, subject, html)))
    monkeypatch.setattr(password_links, "email_ready", lambda: True)
    return sent


@pytest.fixture
def client(db, monkeypatch, clock, mails):  # noqa: F811
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.core.database import get_db
    from app.routers import auth as auth_router
    from app.routers import employees as employees_router
    from app.routers import system as system_router
    monkeypatch.setattr(settings, "PORTAL_MODE", "all_roles")
    monkeypatch.setattr(settings, "DEMO_MODE", False)
    monkeypatch.setattr(settings, "MFA_REQUIRED_FOR_HR", False)
    monkeypatch.setattr(settings, "PUBLIC_APP_URL", APP)
    monkeypatch.setattr(settings, "SYSTEM_ALLOW_IPS", "")
    monkeypatch.setattr(limiter, "enabled", False)
    api = FastAPI()
    for r in (auth_router.router, employees_router.router, system_router.router, system_router.links_router):
        api.include_router(r, prefix="/api")
    api.dependency_overrides[get_db] = lambda: db
    return TestClient(api)


def token_of(html: str) -> str:
    return re.search(r"set-password\?token=([A-Za-z0-9_\-]+)", html).group(1)


def code_of(html: str) -> str:
    return re.search(r"<b>(\d{6})</b>", html).group(1)


def first_root(db, monkeypatch, mails):  # noqa: F811
    monkeypatch.setattr(settings, "SYSTEM_ROOT_EMAIL", ROOT)
    monkeypatch.setattr(settings, "SYSTEM_ROOT_NAME", "Abhishek Root")
    monkeypatch.setattr(settings, "PUBLIC_APP_URL", APP)
    return system_root.ensure_first_root(db)


def root_session(client, db, monkeypatch, mails):  # noqa: F811
    """The first root, its password set from the link, signed in: the Authorization header."""
    first_root(db, monkeypatch, mails)
    r = client.post("/api/auth/password-link/set", json={"token": token_of(mails[-1][2]), "password": PW})
    assert r.status_code == 200, r.text
    ch = client.post("/api/system/auth/login", json={"email": ROOT, "password": PW}).json()
    assert ch["method"] == "email" and ch["code_to"] == "ro•••@company.com"
    tok = client.post("/api/system/auth/verify", json={"challenge_token": ch["challenge_token"],
                                                       "code": code_of(mails[-1][2])})
    assert tok.status_code == 200, tok.text
    return {"Authorization": f"Bearer {tok.json()['access_token']}"}


def company(client, h, name="ABC India", country="IN"):
    r = client.post("/api/system/companies", headers=h, json={"name": name, "country": country})
    assert r.status_code == 201, r.text
    return r.json()


def factory(client, h, company_id, name):
    r = client.post("/api/system/factories", headers=h, json={"company_id": company_id, "name": name})
    assert r.status_code == 201, r.text
    return r.json()


# ─────────────────────────────────────────────────────────────── the first root

def test_first_root_from_settings_is_invited_not_given_a_password(db, monkeypatch, mails, clock):  # noqa: F811
    user = first_root(db, monkeypatch, mails)
    assert user.email == ROOT and user.password_pending_at is not None
    to, subject, html = mails[-1]
    assert to == ROOT and subject == "Set your password"
    assert f"{APP}/set-password?token=" in html and "valid for 2 days" in html
    link = db.query(PasswordLink).one()
    assert link.subject == "system" and token_of(html) not in link.token_hash      # only the hash is kept
    assert system_root.ensure_first_root(db) is None                               # once
    assert db.query(SystemUser).count() == 1


def test_root_sign_in_with_the_email_code(client, db, monkeypatch, mails):  # noqa: F811
    h = root_session(client, db, monkeypatch, mails)
    me = client.get("/api/system/me", headers=h).json()
    assert me["email"] == ROOT and me["status"] == "active" and me["email_ready"] is True
    actions = [a for (a,) in db.query(AuditLog.action).filter(AuditLog.system_user_id.isnot(None))]
    assert "password_set_by_link" in actions and "system_login" in actions


def test_no_root_sign_in_before_the_password_is_set(client, db, monkeypatch, mails):  # noqa: F811
    first_root(db, monkeypatch, mails)
    r = client.post("/api/system/auth/login", json={"email": ROOT, "password": "anything-at-all"})
    assert r.status_code == 401                                   # no password exists: any one is wrong


def test_root_and_employee_tokens_never_cross(client, db, monkeypatch, mails):  # noqa: F811
    h = root_session(client, db, monkeypatch, mails)
    assert client.get("/api/auth/me", headers=h).status_code == 401
    assert client.get("/api/employees", headers=h).status_code == 401
    hr = Employee(name="HR", email="hr@example.test", hashed_password=hash_password(PW), role="admin", is_active=True)
    db.add(hr)
    db.commit()
    emp_tok = client.post("/api/auth/login", json={"email": "hr@example.test", "password": PW}).json()["access_token"]
    assert client.get("/api/system/me", headers={"Authorization": f"Bearer {emp_tok}"}).status_code == 401
    assert client.get("/api/system/me").status_code == 401


def test_wrong_codes_lock_the_root(client, db, monkeypatch, mails):  # noqa: F811
    root_session(client, db, monkeypatch, mails)
    ch = client.post("/api/system/auth/login", json={"email": ROOT, "password": PW}).json()
    right = code_of(mails[-1][2])
    wrong = f"{(int(right) + 1) % 1_000_000:06d}"
    codes = [client.post("/api/system/auth/verify", json={"challenge_token": ch["challenge_token"], "code": wrong})
             for _ in range(5)]
    assert [r.status_code for r in codes[:4]] == [422] * 4 and codes[4].status_code == 423
    assert client.post("/api/system/auth/login", json={"email": ROOT, "password": PW}).status_code == 423


def test_authenticator_app_for_the_root(client, db, monkeypatch, mails, clock):  # noqa: F811
    h = root_session(client, db, monkeypatch, mails)
    s = client.post("/api/system/me/app/start", headers=h).json()
    assert client.post("/api/system/me/app/confirm", headers=h,
                       json={"setup_token": s["setup_token"], "code": mfa.totp(s["secret"])}).json()["app"] is True
    ch = client.post("/api/system/auth/login", json={"email": ROOT, "password": PW}).json()
    assert ch["method"] == "app" and ch["methods"] == ["email", "app"]
    nxt = mfa.totp(s["secret"], at=mfa._epoch() + 30)              # the next step (the last one is used)
    assert client.post("/api/system/auth/verify", json={"challenge_token": ch["challenge_token"],
                                                        "code": nxt}).status_code == 200


def test_ip_allow_list(client, db, monkeypatch, mails):  # noqa: F811
    first_root(db, monkeypatch, mails)
    monkeypatch.setattr(settings, "SYSTEM_ALLOW_IPS", "10.0.0.0/8")
    assert client.post("/api/system/auth/login", json={"email": ROOT, "password": PW}).status_code == 403


# ─────────────────────────────────────────────────────────────── companies, factories, admins

def test_company_factory_and_its_admin_who_sees_only_that_company(client, db, monkeypatch, mails):  # noqa: F811
    h = root_session(client, db, monkeypatch, mails)
    a = company(client, h, "ABC India")
    b = company(client, h, "ABC Gulf", "AE")
    fa, fb = factory(client, h, a["id"], "Pune Plant"), factory(client, h, b["id"], "Dubai Plant")
    assert fa["timezone"] == "Asia/Kolkata" and fb["timezone"] == "Asia/Dubai" and fb["company"] == "ABC Gulf"
    for name, site in (("Ravi", fa["id"]), ("Omar", fb["id"])):
        db.add(Employee(name=name, email=f"{name.lower()}@example.test", hashed_password="x", role="employee",
                        is_active=True, location_id=site))
    db.commit()
    r = client.post("/api/system/admins", headers=h, json={"name": "Sahil Gupta", "email": "te2@company.com",
                                                           "company_ids": [a["id"]]})
    assert r.status_code == 201, r.text
    adm = r.json()
    assert adm["companies"] == ["ABC India"] and adm["group"] is False and adm["status"] == "invited"
    assert adm["invite"] == {"emailed": True, "url": None, "expires_at": adm["invite"]["expires_at"]}
    to, subject, html = mails[-1]
    assert to == "te2@company.com"
    for text in ("Hi Sahil Gupta!", "The Administrator created an account for you.", "te2@company.com",
                 "Click here to set your password",
                 "This link is valid for 2 days. After it expires, you can request a new one."):
        assert text in html
    # no sign-in before the password is set
    r = client.post("/api/auth/login", json={"email": "te2@company.com", "password": PW})
    assert r.status_code == 401 and "Forgot Password" in r.json()["detail"]   # 2026-12-08: the same answer as a wrong password
    view = client.get("/api/auth/password-link", params={"token": token_of(html)}).json()
    assert view == {"state": "ok", "name": "Sahil Gupta", "login": "te2@company.com", "kind": "employee",
                    "expires_at": view["expires_at"]}
    assert client.post("/api/auth/password-link/set", json={"token": token_of(html), "password": PW}).status_code == 200
    emp = db.query(Employee).filter_by(email="te2@company.com").one()
    assert emp.password_pending_at is None and emp.email_verified_at is not None and emp.role == "admin"
    assert [s.entity_id for s in db.query(HRScope).filter_by(employee_id=emp.id)] == [a["id"]]
    tok = client.post("/api/auth/login", json={"email": "te2@company.com", "password": PW}).json()["access_token"]
    names = {e["name"] for e in client.get("/api/employees", headers={"Authorization": f"Bearer {tok}"}).json()}
    assert "Ravi" in names and "Omar" not in names                     # only ABC India's people
    assert client.get("/api/system/admins", headers=h).json()[0]["status"] == "active"


def test_group_admin_and_changes(client, db, monkeypatch, mails):  # noqa: F811
    h = root_session(client, db, monkeypatch, mails)
    a = company(client, h)
    r = client.post("/api/system/admins", headers=h, json={"name": "Group Head", "email": "g@company.com",
                                                           "group": True})
    assert r.status_code == 201 and r.json()["group"] is True and r.json()["companies"] == []
    gid = r.json()["id"]
    assert client.post("/api/system/admins", headers=h, json={"name": "Nobody", "email": "n@company.com"}
                       ).status_code == 422                                  # a company, or Group
    assert client.post("/api/system/admins", headers=h, json={"name": "Again", "email": "g@company.com",
                                                              "group": True}).status_code == 400
    ch = client.put(f"/api/system/admins/{gid}", headers=h, json={"group": False, "company_ids": [a["id"]],
                                                                  "hr_role": "payroll"}).json()
    assert ch["companies"] == ["ABC India"] and ch["hr_role"] == "payroll"
    off = client.post(f"/api/system/admins/{gid}/deactivate", headers=h).json()
    assert off["is_active"] is False
    assert client.post(f"/api/system/admins/{gid}/reactivate", headers=h).json()["is_active"] is True


def test_without_email_the_root_gets_the_link_to_copy(client, db, monkeypatch, mails):  # noqa: F811
    h = root_session(client, db, monkeypatch, mails)
    a = company(client, h)
    monkeypatch.setattr(password_links, "email_ready", lambda: False)
    before = len(mails)
    r = client.post("/api/system/admins", headers=h, json={"name": "Sahil Gupta", "email": "te2@company.com",
                                                           "company_ids": [a["id"]]}).json()
    assert r["invite"]["emailed"] is False and r["invite"]["url"].startswith(f"{APP}/set-password?token=")
    assert len(mails) == before
    again = client.post(f"/api/system/admins/{r['id']}/resend", headers=h).json()
    assert again["invite"]["url"] != r["invite"]["url"]                     # a new link ...
    old = r["invite"]["url"].split("token=")[1]
    assert client.get("/api/auth/password-link", params={"token": old}).json()["state"] == "used"   # ... ends the old


# ─────────────────────────────────────────────────────────────── the link

def test_link_works_once_and_ends_after_two_days(client, db, monkeypatch, mails, clock):  # noqa: F811
    first_root(db, monkeypatch, mails)
    tok = token_of(mails[-1][2])
    clock.advance(days=2, seconds=1)
    assert client.get("/api/auth/password-link", params={"token": tok}).json()["state"] == "expired"
    r = client.post("/api/auth/password-link/set", json={"token": tok, "password": PW})
    assert r.status_code == 410
    # "Send me a new link": to the account's own email
    before = len(mails)
    assert client.post("/api/auth/password-link/new", json={"token": tok}).json() == {"sent": True}
    assert len(mails) == before + 1 and mails[-1][0] == ROOT and "Here is a new link" in mails[-1][2]
    new = token_of(mails[-1][2])
    assert client.post("/api/auth/password-link/set", json={"token": new, "password": PW}).status_code == 200
    assert client.post("/api/auth/password-link/set", json={"token": new, "password": PW}).status_code == 410
    assert client.get("/api/auth/password-link", params={"token": new}).json()["state"] == "used"


def test_new_link_same_answer_and_limits(client, db, monkeypatch, mails, clock):  # noqa: F811
    first_root(db, monkeypatch, mails)
    tok = token_of(mails[-1][2])
    assert client.post("/api/auth/password-link/new", json={"token": "not-a-real-token"}).json() == {"sent": True}
    assert client.get("/api/auth/password-link", params={"token": "nope"}).json() == {"state": "invalid"}
    clock.advance(seconds=61)
    before = len(mails)
    client.post("/api/auth/password-link/new", json={"token": tok})
    tok2 = token_of(mails[-1][2])
    client.post("/api/auth/password-link/new", json={"token": tok2})          # within 60 s: nothing
    assert len(mails) == before + 1


def test_weak_password_refused(client, db, monkeypatch, mails):  # noqa: F811
    first_root(db, monkeypatch, mails)
    r = client.post("/api/auth/password-link/set", json={"token": token_of(mails[-1][2]), "password": "password"})
    assert r.status_code == 422 and r.json()["detail"][0]["loc"][-1] == "password"


# ─────────────────────────────────────────────────────────────── roots

def test_other_roots_and_the_last_root_stays(client, db, monkeypatch, mails):  # noqa: F811
    h = root_session(client, db, monkeypatch, mails)
    me = client.get("/api/system/me", headers=h).json()
    assert client.post(f"/api/system/roots/{me['id']}/deactivate", headers=h).status_code == 409
    r = client.post("/api/system/roots", headers=h, json={"name": "Second Root", "email": "r2@company.com"})
    assert r.status_code == 201 and r.json()["status"] == "invited" and mails[-1][0] == "r2@company.com"
    # an invited root (no password yet) does not count as another active root
    assert client.post(f"/api/system/roots/{me['id']}/deactivate", headers=h).status_code == 409
    client.post("/api/auth/password-link/set", json={"token": token_of(mails[-1][2]), "password": PW})
    assert client.post(f"/api/system/roots/{r.json()['id']}/deactivate", headers=h).json()["is_active"] is False
    audit = client.get("/api/system/audit", headers=h).json()
    assert {"system_root_created", "system_root_deactivated"} <= {a["action"] for a in audit}


# ─────────────────────────────────────────────────────────────── HR's "email a link"

def test_hr_create_user_with_the_email_link(client, db, monkeypatch, mails):  # noqa: F811
    hr = Employee(name="HR", email="hr@example.test", hashed_password=hash_password(PW), role="admin", is_active=True)
    db.add(hr)
    db.commit()
    tok = client.post("/api/auth/login", json={"email": "hr@example.test", "password": PW}).json()["access_token"]
    H = {"Authorization": f"Bearer {tok}"}
    r = client.post("/api/employees", headers=H, json={"name": "Meena Rao", "email": "meena@company.com",
                                                      "invite": True})
    assert r.status_code in (200, 201), r.text
    assert r.json()["invite"]["emailed"] is True and r.json()["password_pending_at"]
    assert mails[-1][0] == "meena@company.com" and "Hi Meena Rao!" in mails[-1][2]
    eid = r.json()["id"]
    assert client.post(f"/api/employees/{eid}/invite", headers=H).json()["emailed"] is True
    assert client.post("/api/employees", headers=H, json={"name": "No Pass", "email": "np@company.com"}
                       ).status_code == 422                                   # a password, or the link
    client.post("/api/auth/password-link/set", json={"token": token_of(mails[-1][2]), "password": PW})
    assert client.post(f"/api/employees/{eid}/invite", headers=H).status_code == 409
    assert client.post("/api/auth/login", json={"email": "meena@company.com", "password": PW}).status_code == 200


def test_new_link_right_after_the_invitation_works(client, db, monkeypatch, mails, clock):  # noqa: F811
    """Roadmap 22: the 60 s gap counts only "new link" requests, not the invitation itself."""
    first_root(db, monkeypatch, mails)
    tok = token_of(mails[-1][2])
    before = len(mails)
    client.post("/api/auth/password-link/new", json={"token": tok})            # seconds after the invite
    assert len(mails) == before + 1 and "Here is a new link" in mails[-1][2]


def test_root_fixes_a_mistyped_admin_email(client, db, monkeypatch, mails):  # noqa: F811
    """Roadmap 22: the waiting invitation goes to the corrected address."""
    h = root_session(client, db, monkeypatch, mails)
    a = company(client, h)
    adm = client.post("/api/system/admins", headers=h, json={"name": "Sahil Gupta", "email": "sahil@compnay.com",
                                                             "company_ids": [a["id"]]}).json()
    r = client.post(f"/api/system/admins/{adm['id']}/email", headers=h, json={"email": "sahil@company.com"})
    assert r.status_code == 200, r.text
    assert r.json()["email"] == "sahil@company.com" and r.json()["invite"]["emailed"] is True
    assert mails[-1][0] == "sahil@company.com" and "Hi Sahil Gupta!" in mails[-1][2]
    audit = client.get("/api/system/audit", headers=h).json()
    assert any(x["action"] == "admin_email_changed" for x in audit)
