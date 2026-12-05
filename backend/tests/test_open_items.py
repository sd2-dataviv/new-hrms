"""Roadmap 22, part B: the open items.

- an HR Head with several sites must choose the site (Create user, bulk import)
- change an email (HR for employees, the root for Admins): unused, sessions end, old address
  told, a waiting invitation re-sent, the old email kept as a face alias for the cameras
- a joining day for self-registration
- bulk import warns about a blank joining day
- the rate limiter falls back to per-worker counting when the shared store can't be used

    pytest tests/test_open_items.py -v
"""
from datetime import datetime, timedelta

import pytest

from app.core.config import settings
from app.core.rate_limit import limiter
from app.core.security import hash_password
from app.models.device import FaceAlias
from app.models.employee import Employee
from app.models.location import Location
from app.models.notification import Notification
from app.models.org import HRScope, LegalEntity
from app.models.refresh_token import RefreshToken
from app.services import device_service, password_links
from test_punches import db  # noqa: F401

pytestmark = pytest.mark.unit
PW = "Saffron-Loom-77"


@pytest.fixture
def mails(monkeypatch):
    sent = []
    monkeypatch.setattr(password_links, "_send", lambda to, subject, html: sent.append((to, subject, html)))
    monkeypatch.setattr(password_links, "email_ready", lambda: True)
    monkeypatch.setattr(settings, "PUBLIC_APP_URL", "http://app.test")
    return sent


@pytest.fixture
def client(db, monkeypatch, mails):  # noqa: F811
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.core.database import get_db
    from app.routers import auth as auth_router
    from app.routers import employees as employees_router
    monkeypatch.setattr(settings, "PORTAL_MODE", "all_roles")
    monkeypatch.setattr(settings, "DEMO_MODE", False)
    monkeypatch.setattr(settings, "MFA_REQUIRED_FOR_HR", False)
    monkeypatch.setattr(limiter, "enabled", False)
    api = FastAPI()
    for r in (auth_router.router, employees_router.router):
        api.include_router(r, prefix="/api")
    api.dependency_overrides[get_db] = lambda: db
    return TestClient(api)


def hr(db, client, email="hr@company.com", scope_entity=None):  # noqa: F811
    e = Employee(name="HR", email=email, hashed_password=hash_password(PW), role="admin", is_active=True)
    db.add(e)
    db.commit()
    if scope_entity is not None:
        db.add(HRScope(employee_id=e.id, entity_id=scope_entity.id))
        db.commit()
    tok = client.post("/api/auth/login", json={"email": email, "password": PW}).json()["access_token"]
    return e, {"Authorization": f"Bearer {tok}"}


def company(db, name, sites=1):  # noqa: F811
    ent = LegalEntity(name=name, country="IN", currency="INR", timezone="Asia/Kolkata", weekend_days=[6],
                      payroll_pack="india")
    db.add(ent)
    db.commit()
    locs = []
    for i in range(sites):
        loc = Location(name=f"{name} Plant {i + 1}", timezone="Asia/Kolkata", is_active=True, is_default=False,
                       entity_id=ent.id)
        db.add(loc)
        locs.append(loc)
    db.commit()
    return ent, locs


# ─────────────────────────────────────────────────────────────── 7. several sites

def test_hr_with_several_sites_must_choose(db, client):  # noqa: F811
    ent, (a, b) = company(db, "Two Sites", sites=2)
    _, H = hr(db, client, "two@company.com", scope_entity=ent)
    r = client.post("/api/employees", headers=H, json={"name": "Meena Rao", "email": "meena@company.com",
                                                      "password": PW})
    assert r.status_code == 422 and r.json()["detail"][0]["loc"][-1] == "location_id"
    assert "more than one" in r.json()["detail"][0]["msg"]
    r = client.post("/api/employees", headers=H, json={"name": "Meena Rao", "email": "meena@company.com",
                                                      "password": PW, "location_id": b.id})
    assert r.status_code == 201 and r.json()["location_id"] == b.id


def test_bulk_import_row_without_a_site_when_several(db, client):  # noqa: F811
    from app.services import bulk_import, org_scope
    ent, _ = company(db, "Two Sites", sites=2)
    e, _H = hr(db, client, "two@company.com", scope_entity=ent)
    org_scope.apply(db, e)
    rows = [(2, {"employee_code": "N1", "name": "New One", "email": "n1@company.com", "role": "employee",
                 "join_date": "2026-11-01"}),
            (3, {"employee_code": "N2", "name": "New Two", "email": "n2@company.com", "role": "employee"})]
    view = bulk_import.check(db, "employees", rows).view()
    assert any(x["row"] == 2 and x["message"].startswith("Write the site") for x in view["errors"])
    assert any(w["row"] == 3 and w["message"].startswith("No joining day") for w in view["warnings"])


# ─────────────────────────────────────────────────────────────── 5. change an email

def test_hr_changes_an_email(db, client, mails):  # noqa: F811
    _, H = hr(db, client)
    emp = Employee(name="Ravi", email="ravi@company.com", hashed_password=hash_password(PW), role="employee",
                   is_active=True, email_verified_at=datetime.utcnow())
    db.add(emp)
    db.commit()
    db.add(RefreshToken(employee_id=emp.id, token_hash="x" * 64, expires_at=datetime.utcnow() + timedelta(days=5)))
    db.commit()
    r = client.post(f"/api/employees/{emp.id}/email", headers=H, json={"email": "Ravi.Kumar@company.com"})
    assert r.status_code == 200, r.text
    assert r.json()["email"] == "ravi.kumar@company.com" and r.json()["sessions_ended"] == 1
    db.refresh(emp)
    assert emp.email == "ravi.kumar@company.com" and emp.email_verified_at is None
    assert mails[-1][0] == "ravi@company.com" and "was changed" in mails[-1][1]          # the old address told
    assert device_service.employee_for_email(db, "ravi@company.com").id == emp.id          # cameras still match
    assert db.query(FaceAlias).filter_by(email="ravi@company.com", employee_id=emp.id).count() == 1
    assert db.query(Notification).filter_by(title="Enrol a face again").count() >= 1
    # the old password still works with the new email
    assert client.post("/api/auth/login", json={"email": "ravi.kumar@company.com", "password": PW}).status_code == 200
    # refused: taken, the same, an old alias of someone
    other = Employee(name="Sita", email="sita@company.com", hashed_password="x", role="employee", is_active=True)
    db.add(other)
    db.commit()
    assert client.post(f"/api/employees/{emp.id}/email", headers=H, json={"email": "sita@company.com"}).status_code == 400
    assert client.post(f"/api/employees/{emp.id}/email", headers=H,
                       json={"email": "ravi.kumar@company.com"}).status_code == 422
    assert client.post(f"/api/employees/{other.id}/email", headers=H, json={"email": "ravi@company.com"}).status_code == 400


def test_a_waiting_invitation_goes_to_the_new_email(db, client, mails):  # noqa: F811
    _, H = hr(db, client)
    r = client.post("/api/employees", headers=H, json={"name": "Meena Rao", "email": "meena@compnay.com",
                                                      "invite": True})
    assert r.status_code == 201 and mails[-1][0] == "meena@compnay.com"
    eid = r.json()["id"]
    out = client.post(f"/api/employees/{eid}/email", headers=H, json={"email": "meena@company.com"}).json()
    assert out["invite"]["emailed"] is True and mails[-1][0] == "meena@company.com" and "Hi Meena Rao!" in mails[-1][2]


def test_hr_cant_change_their_own_email(db, client):  # noqa: F811
    me, H = hr(db, client)
    assert client.post(f"/api/employees/{me.id}/email", headers=H, json={"email": "new@company.com"}).status_code == 403


# ─────────────────────────────────────────────────────────────── 4. joining day

def test_self_registration_gets_today_as_the_joining_day(db):  # noqa: F811
    from app.services.location_service import joining_today, now_in
    assert joining_today().date() == now_in("Asia/Kolkata").date() and joining_today().hour == 0


def test_bulk_import_warns_about_a_blank_joining_day():
    from app.services.bulk_import import Plan
    p = Plan(kind="employees")
    p.warn(3, "join_date", "No joining day")
    assert p.view()["warnings"][0]["row"] == 3 and not p.view()["errors"]


# ─────────────────────────────────────────────────────────────── 2. the rate limit store

def test_limiter_falls_back_when_the_shared_store_cant_be_used(monkeypatch, capsys):
    from app.core import rate_limit
    monkeypatch.setattr(settings, "RATE_LIMIT_STORAGE_URI", "nosuchstore://x")
    lim = rate_limit._make_limiter()
    assert lim is not None
    monkeypatch.setattr(settings, "RATE_LIMIT_STORAGE_URI", "")
    assert rate_limit._make_limiter() is not None
