"""Days outside employment are not "absent"; an HR Head of some companies adds people at their own site.

- before the joining date: "not_joined"; after the last working day: "left"; a punch on such a
  day still counts (the punch wins); no joining date known: as before (absent)
- the monthly report leaves those days out (working days, absent, attendance %)
- payroll is unchanged: days before joining were already unpaid
- Create user by a scoped HR Head with no site: their first site; no site at all: a clear error
  on the site field; Group HR: the default site as before
- the system root's Admin gets today as the joining day unless one is given

    pytest tests/test_employment_window.py -v
"""
from datetime import date, datetime, time

import pytest

from app.core.config import settings
from app.core.rate_limit import limiter
from app.core.security import hash_password
from app.models.attendance import AttendanceLog
from app.models.employee import Employee
from app.models.location import Location
from app.models.org import HRScope, LegalEntity
from app.services import attendance_status
from test_punches import db, make_employee  # noqa: F401

pytestmark = pytest.mark.unit

PW = "Saffron-Loom-77"
NOW = datetime(2026, 11, 19, 20, 0)          # after check-out time: a day without punches is absent


def status(day, log=None, **kw):
    return attendance_status.resolve(day, log, holiday=None, leave=None, now_local=NOW, **kw).status


def test_before_joining_and_after_leaving_are_not_absent():
    joined, left = date(2026, 11, 16), date(2026, 11, 18)
    assert status(date(2026, 11, 13), joined=joined) == "not_joined"          # a Friday before joining
    assert status(date(2026, 11, 17), joined=joined, left=left) == "absent"   # employed, no punch
    assert status(date(2026, 11, 19), joined=joined, left=left) == "left"
    assert status(date(2026, 11, 13)) == "absent"                             # no joining date: as before
    punched = AttendanceLog(date=date(2026, 11, 13), login_time=datetime(2026, 11, 13, 10, 0),
                            logout_time=datetime(2026, 11, 13, 19, 0))
    assert status(date(2026, 11, 13), punched, joined=joined) in attendance_status.PUNCH_STATUSES


def test_employment_window_of_an_employee(db):  # noqa: F811
    e = make_employee(db, "Ravi")
    assert attendance_status.employment_window(e) == (None, None)
    e.join_date, e.last_working_day = datetime(2026, 11, 16, 0, 0), date(2026, 11, 30)
    assert attendance_status.employment_window(e) == (date(2026, 11, 16), date(2026, 11, 30))


@pytest.fixture
def client(db, monkeypatch):  # noqa: F811
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.core.database import get_db
    from app.routers import attendance as attendance_router
    from app.routers import auth as auth_router
    from app.routers import employees as employees_router
    monkeypatch.setattr(settings, "PORTAL_MODE", "all_roles")
    monkeypatch.setattr(settings, "DEMO_MODE", False)
    monkeypatch.setattr(settings, "MFA_REQUIRED_FOR_HR", False)
    monkeypatch.setattr(limiter, "enabled", False)
    api = FastAPI()
    for r in (auth_router.router, employees_router.router, attendance_router.router):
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


def company(db, name, with_site=True):  # noqa: F811
    ent = LegalEntity(name=name, country="IN", currency="INR", timezone="Asia/Kolkata", weekend_days=[6],
                      payroll_pack="india")
    db.add(ent)
    db.commit()
    site = None
    if with_site:
        site = Location(name=f"{name} Plant", timezone="Asia/Kolkata", is_active=True, is_default=False,
                        entity_id=ent.id)
        db.add(site)
        db.commit()
    return ent, site


def test_monthly_report_leaves_out_days_before_joining(db, client):  # noqa: F811
    _, H = hr(db, client)
    emp = make_employee(db, "Meena")
    month = date.today().replace(day=1)
    r = client.get(f"/api/attendance/monthly-report/{emp.id}", headers=H,
                   params={"month": month.month, "year": month.year}).json()
    emp.join_date = datetime.combine(date.today(), time())        # joined today
    db.commit()
    r2 = client.get(f"/api/attendance/monthly-report/{emp.id}", headers=H,
                    params={"month": month.month, "year": month.year}).json()
    assert r2["absent_days"] <= 1 and r2["working_days"] <= r["working_days"]   # only today can be absent
    assert r2["absent_days"] <= r["absent_days"]


def test_scoped_hr_create_user_goes_to_their_first_site(db, client):  # noqa: F811
    ent, site = company(db, "UI Test India")
    _, H = hr(db, client, "sahil@company.com", scope_entity=ent)
    r = client.post("/api/employees", headers=H, json={"name": "Meena Rao", "email": "meena@company.com",
                                                      "password": PW})
    assert r.status_code == 201, r.text
    assert r.json()["location_id"] == site.id


def test_scoped_hr_with_no_site_gets_a_clear_error(db, client):  # noqa: F811
    ent, _ = company(db, "No Site Co", with_site=False)
    _, H = hr(db, client, "nosite@company.com", scope_entity=ent)
    r = client.post("/api/employees", headers=H, json={"name": "Meena Rao", "email": "meena@company.com",
                                                      "password": PW})
    assert r.status_code == 422
    d = r.json()["detail"][0]
    assert d["loc"][-1] == "location_id" and "no site yet" in d["msg"]


def test_group_hr_keeps_the_default_site(db, client):  # noqa: F811
    _, H = hr(db, client)
    r = client.post("/api/employees", headers=H, json={"name": "Meena Rao", "email": "meena@company.com",
                                                      "password": PW, "join_date": "2026-11-19"})
    assert r.status_code == 201 and r.json()["location_id"] is None
    assert str(r.json()["join_date"]).startswith("2026-11-19")


def test_root_admin_gets_today_as_the_joining_day(db, monkeypatch):  # noqa: F811
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.core.database import get_db
    from app.routers import system as system_router
    from app.services import location_service, system_root
    ent, _ = company(db, "ABC India")
    api = FastAPI()
    api.include_router(system_router.router, prefix="/api")
    api.dependency_overrides[get_db] = lambda: db
    api.dependency_overrides[system_root.current] = lambda: type("R", (), {"id": None})()
    monkeypatch.setattr(system_router.password_links, "issue",
                        lambda *a, **k: {"url": None, "emailed": True, "expires_at": "x"})
    c = TestClient(api)
    r = c.post("/api/system/admins", json={"name": "Sahil Gupta", "email": "sahil@company.com",
                                           "company_ids": [ent.id]})
    assert r.status_code == 201, r.text
    emp = db.query(Employee).filter_by(email="sahil@company.com").one()
    assert emp.join_date.date() == location_service.now_in("Asia/Kolkata").date()
    r = c.post("/api/system/admins", json={"name": "Old Hand", "email": "old@company.com",
                                           "company_ids": [ent.id], "join_date": "2019-04-01"})
    assert db.query(Employee).filter_by(email="old@company.com").one().join_date.date() == date(2019, 4, 1)
