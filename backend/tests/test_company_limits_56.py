"""Roadmap 56 (C): a company's own limits (employees, sites, HR accounts) and its modules off refusing their API.

    pytest tests/test_company_limits_56.py -v
"""
import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.core.errors import AppError
from app.core.security import create_access_token
from app.models.audit_log import AuditLog
from app.models.employee import Employee
from app.models.location import Location
from app.models.org import HRScope
from app.services import company_limits, monitoring, system_root
from test_company_kind_50e import company, env, fresh, hr_for, person, plan_of, site  # noqa: F401  (fixtures)
from test_punches import db  # noqa: F401
from test_system_overview_55 import GOOD

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def hooks():
    company_limits.install()


def hire(db, name, loc=None, role="employee"):  # noqa: F811
    db.info.pop("org_scope", None)
    emp = Employee(name=name, email=f"{name.lower().replace(' ', '.')}@example.test", hashed_password="x", role=role,
                   location_id=loc.id if loc is not None else None)
    db.add(emp)
    db.commit()
    return emp


def limit(db, e, **kw):  # noqa: F811
    company_limits.set_limits(e, kw)
    db.commit()


def refused(db, fn, text):  # noqa: F811
    with pytest.raises(AppError) as err:
        fn()
    db.rollback()
    assert err.value.status_code == 403 and err.value.code == "company_limit" and text in err.value.detail


def test_the_root_sets_limits_and_sees_the_usage(db, env):  # noqa: F811
    c = env["c"]
    co = company(db, "Shreeji", default=True)
    person(db, "Ravi")                                    # no site: the default company's
    person(db, "Asha", role="admin")                      # Group HR at no site: an HR account of it, not an employee
    r = c.put(f"/api/system/companies/{co.id}/limits", json={"employees": 10, "sites": None, "hr": 1})
    assert r.status_code == 200, r.text
    assert r.json()["limits"] == {"employees": {"used": 1, "limit": 10, "state": "ok"},
                                  "sites": {"used": 1, "limit": None, "state": "none"},
                                  "hr": {"used": 1, "limit": 1, "state": "full"}}
    row = db.query(AuditLog).filter(AuditLog.action == "company_limits_changed").one()
    assert row.details["after"] == {"employees": 10, "sites": None, "hr": 1}
    assert c.put(f"/api/system/companies/{co.id}/limits", json={"employees": 0}).status_code == 422
    assert c.put("/api/system/companies/999/limits", json={}).status_code == 404
    r = c.put(f"/api/system/companies/{co.id}/limits", json={})               # all blank: no limits
    assert r.status_code == 200 and "limits" not in (co.rules or {})
    assert {k: v["state"] for k, v in r.json()["limits"].items()} == {"employees": "none", "sites": "none", "hr": "none"}
    env["api"].dependency_overrides.pop(system_root.current)
    assert c.put(f"/api/system/companies/{co.id}/limits", json={}).status_code == 401


def test_employees_past_the_limit_are_refused_on_every_path(db):  # noqa: F811
    co = company(db, "Shreeji", default=True)
    plant = company(db, "Shreeji Plant")
    pune, nashik, plant_site = site(db, co, "Pune"), site(db, co, "Nashik"), site(db, plant, "Plant 1")
    limit(db, co, employees=2)
    ravi = hire(db, "Ravi", pune)
    hire(db, "Kiran")                                   # staff with no site count too
    hire(db, "Hema", role="admin")                      # HR is not an employee here
    refused(db, lambda: hire(db, "Om", nashik), "Shreeji's limit is 2 employees")    # add: two companies, so named
    assert company_limits.usage(db, co)["employees"] == {"used": 2, "limit": 2, "state": "full"}

    ravi.is_active = False                                # leaving is never refused
    db.commit()
    other = hire(db, "Gita", nashik)
    ravi.is_active = True
    refused(db, db.commit, "limit is 2 employees")       # reactivate

    moved = hire(db, "Meena", plant_site)               # another company: no limit there
    moved.location_id = pune.id
    refused(db, db.commit, "limit is 2 employees")       # moved in from another company
    other.location_id = pune.id                           # within the company: fine
    db.commit()

    limit(db, co, employees=1)                            # below today's count: nobody is removed
    assert company_limits.usage(db, co)["employees"]["state"] == "over"
    other.name = "Gita Rao"
    other.role = "manager"
    db.commit()                                           # editing someone is fine, a manager too
    limit(db, co)
    hire(db, "Om", nashik)                              # no limit: added
    assert company_limits.usage(db, co)["employees"] == {"used": 3, "limit": None, "state": "none"}


def test_sites_past_the_limit_are_refused(db, env):  # noqa: F811
    co = company(db, "Shreeji", default=True)
    limit(db, co, sites=2)
    site(db, co, "Pune")                                  # with the default Head Office: 2
    r = env["c"].post("/api/system/factories", json={"company_id": co.id, "name": "Nashik"})
    assert r.status_code == 403 and "limit is 2 sites" in r.json()["detail"]
    db.rollback()
    assert db.query(Location).filter(Location.name == "Nashik").first() is None
    off = Location(name="Old Yard", timezone="Asia/Kolkata", is_active=False, is_default=False, entity_id=co.id)
    db.add(off)
    db.commit()                                           # an inactive site does not count
    off.is_active = True
    refused(db, db.commit, "limit is 2 sites")           # reactivated


def test_hr_accounts_past_the_limit_are_refused(db, env):  # noqa: F811
    co = company(db, "Shreeji", default=True)
    plant = company(db, "Shreeji Plant")
    limit(db, plant, hr=1)
    asha = hr_for(db, "Asha", plant)
    refused(db, lambda: hr_for(db, "Om", plant), "Shreeji Plant's limit is 1 HR account")   # two companies: named
    r = env["c"].post("/api/system/admins", json={"name": "Ravi Head", "email": "ravi.head@example.com",
                                                  "company_ids": [plant.id]})
    assert r.status_code == 403 and "limit is 1 HR account" in r.json()["detail"]
    db.rollback()
    worker = hire(db, "Kiran", site(db, plant, "Plant 1"))
    worker.role = "admin"                                 # made HR of the plant (Group HR at its site)
    refused(db, db.commit, "limit is 1 HR account")
    assert hr_for(db, "Gita", co).id                      # the other company has no limit
    assert company_limits.usage(db, plant)["hr"] == {"used": 1, "limit": 1, "state": "full"}
    limit(db, plant, hr=1)
    hr_for(db, "Dev", co).id
    limit(db, co, hr=1)                                   # Dev, Gita and Om (Group HR at no site): over
    r = env["c"].put(f"/api/system/admins/{asha.id}", json={"name": "Asha Rao", "company_ids": [plant.id]})
    assert r.status_code == 200, r.text                   # the same companies again: no new HR account


def test_hr_sees_the_banner_and_the_root_sees_the_issue(db, env, monkeypatch):  # noqa: F811
    monkeypatch.setattr(monitoring, "details", lambda db: dict(GOOD))
    co = company(db, "Shreeji", default=True)
    pune = site(db, co, "Pune")
    for name in ("Ravi", "Kiran", "Om", "Gita", "Meena", "Arjun", "Nisha", "Dev", "Isha"):
        hire(db, name, pune)
    limit(db, co, employees=10, sites=2)
    hr = hr_for(db, "Asha", co)
    out = plan_of(env, hr)["company_limits"]
    assert out == [{"company_id": co.id, "company": "Shreeji", "key": "employees", "used": 9, "limit": 10, "state": "near"},
                   {"company_id": co.id, "company": "Shreeji", "key": "sites", "used": 2, "limit": 2, "state": "full"}]
    assert "company_limits" not in plan_of(env, hire(db, "Tara", pune))      # employees don't get it
    row = next(x for x in env["c"].get("/api/system/overview").json()["companies"] if x["id"] == co.id)
    assert row["limits"]["employees"]["used"] == 10                             # Tara is the tenth
    full = [i for i in row["issues"] if i["code"] == "limit_full"]
    assert [i["text"] for i in full] == ["Employees: 10 of 10, the limit is reached; new ones are refused.",
                                         "Sites: 2 of 2, the limit is reached; new ones are refused."]
    assert full[0]["level"] == "medium" and full[0]["who"] == "root" and full[0]["tab"] == "companies"


# ─────────────────────────────────────────────────────────────── C1: a module off for one company

@pytest.fixture
def gated(db):  # noqa: F811
    app = FastAPI()
    for path in ("/api/okrs", "/api/timesheets/mine", "/api/face/checkin", "/api/employees"):
        app.add_api_route(path, lambda: {"ok": True}, methods=["GET"], dependencies=[Depends(get_current_user)])
    app.dependency_overrides[get_db] = lambda: db
    c = TestClient(app)

    def call(user, path):
        db.info.pop("org_scope", None)
        return c.get(path, headers={"Authorization": f"Bearer {create_access_token({'sub': str(user.id)})}"})
    return call


def test_a_module_off_for_a_company_refuses_its_api_there_only(db, gated):  # noqa: F811
    office = company(db, "Shreeji Trading", "office", default=True)
    plant = company(db, "Shreeji Plant", "factory")      # goals, timesheets, interns off
    worker = person(db, "Ravi", site(db, plant, "Pune Plant"))
    clerk = person(db, "Asha", site(db, office, "Mumbai Office"))
    r = gated(worker, "/api/okrs")
    assert r.status_code == 403 and r.json()["detail"] == (
        "Goals & Check-ins is switched off for your company. Ask your system admin to switch it on.")
    assert gated(worker, "/api/timesheets/mine").status_code == 403
    assert gated(worker, "/api/employees").status_code == 200            # not a module
    assert gated(clerk, "/api/okrs").status_code == 200                  # on in the office company
    assert gated(hr_for(db, "Hema", plant), "/api/okrs").status_code == 403
    assert gated(hr_for(db, "Om", plant, office), "/api/okrs").status_code == 200   # on in one of theirs
    assert gated(person(db, "Gita", role="admin"), "/api/okrs").status_code == 200  # Group HR: on somewhere
    db.add(HRScope(employee_id=worker.id, entity_id=office.id))          # never mind: not HR
    db.commit()
    assert gated(worker, "/api/okrs").status_code == 403


def test_face_punches_are_never_refused(db, gated):  # noqa: F811
    plant = company(db, "Shreeji Plant", "office", off=["cameras", "goals"], default=True)
    worker = person(db, "Ravi", site(db, plant, "Pune Plant"))
    assert gated(worker, "/api/face/checkin").status_code == 200
    assert gated(worker, "/api/okrs").status_code == 403


def test_the_import_check_marks_the_rows_past_the_limit(db):  # noqa: F811
    from app.services import bulk_import
    from test_bulk_import import apply, run
    co = company(db, "Shreeji", default=True)
    hire(db, "Ravi")
    limit(db, co, employees=3)
    plan = run(db, "employees", [{"employee_code": f"E{i}", "name": f"Worker {i}"} for i in range(1, 5)])
    assert plan.view()["ok_rows"] == 2 and [e["row"] for e in plan.errors] == [4, 5]
    assert plan.errors[0]["message"] == "Your company's limit is 3 employees. Ask your system admin to raise it."
    apply(db, plan)
    assert company_limits.usage(db, co)["employees"]["state"] == "full"
    assert bulk_import.check(db, "employees", []).errors == []
