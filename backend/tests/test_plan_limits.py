"""34 D: the cloud plan. The signed endpoint, switched-off modules (403), read-only / suspended, the employee
limit, the first Admin made by the system root, and standalone (no plan) unchanged.

    pytest tests/test_plan_limits.py -v
"""
import json
import time
from datetime import datetime

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from app.core.config import settings
from app.core.plan_gate import PlanGateMiddleware
from app.models.employee import Employee
from app.models.org import LegalEntity
from app.models.system_user import SystemUser
from app.services import ai_model, cloud_plan, company_kind
from test_punches import db, make_employee  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit
SECRET = "s" * 43
PLAN = {"plan": "starter", "label": "Starter", "max_employees": 3, "state": "active",
        "modules": {"payroll": False, "hiring": True, "learning": True, "gate": False, "field": True, "ai": False}}


@pytest.fixture(autouse=True)
def fresh(monkeypatch):
    cloud_plan.forget()
    company_kind.forget()
    cloud_plan.install_limit()
    monkeypatch.setattr(settings, "CLOUD_SECRET", SECRET)
    yield
    cloud_plan.forget()
    company_kind.forget()


def signed_headers(method, path, body: bytes, secret=SECRET, ts=None):
    ts = str(int(ts if ts is not None else time.time()))
    return {"X-HRMS-Cloud-Time": ts, "X-HRMS-Cloud-Sig": cloud_plan.sign(secret, ts, method, path, body),
            "Content-Type": "application/json"}


@pytest.fixture
def api(db):
    from app.core.database import get_db
    from app.core.dependencies import get_current_user
    from app.routers import cloud
    app = FastAPI()
    app.add_middleware(PlanGateMiddleware)
    app.include_router(cloud.router, prefix="/api")
    hr = make_employee(db, "Hr", role="admin")
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_current_user] = lambda: hr
    company_kind.off_everywhere(db)                       # 50 E: the gate reads the test database, not SessionLocal
    for path in ("/api/payroll/runs", "/api/employees", "/api/gate/passes", "/api/llm/query", "/api/auth/me",
                 "/api/iclock/cdata"):
        app.add_api_route(path, lambda: {"ok": True}, methods=["GET", "POST"])
    return TestClient(app)


def push(api, plan, secret=SECRET, ts=None):
    body = json.dumps({"plan": plan}).encode()
    return api.post("/api/cloud/plan", content=body, headers=signed_headers("POST", "/api/cloud/plan", body, secret, ts))


def test_signed_endpoint(api, db, monkeypatch):
    assert push(api, PLAN, secret="wrong").status_code == 401
    assert push(api, PLAN, ts=time.time() - 3600).status_code == 401          # too old: no replay
    r = api.post("/api/cloud/plan", content=b"{}", headers={"Content-Type": "application/json"})
    assert r.status_code == 401
    r = push(api, PLAN)
    assert r.status_code == 200, r.text
    assert r.json()["plan"]["modules"]["payroll"] is False and r.json()["usage"]["employees"] == 1
    assert cloud_plan._load(db)["max_employees"] == 3
    body = json.dumps({"plan": {**PLAN, "state": "nonsense"}}).encode()
    assert api.post("/api/cloud/plan", content=body,
                    headers=signed_headers("POST", "/api/cloud/plan", body)).status_code == 422
    r = api.get("/api/cloud/usage", headers=signed_headers("GET", "/api/cloud/usage", b""))
    assert r.status_code == 200 and r.json()["plan"] == "starter"
    monkeypatch.setattr(settings, "CLOUD_SECRET", "")                        # standalone: not there at all
    assert push(api, PLAN).status_code == 404


def test_switched_off_modules_answer_403_and_the_menu_hides_them(api):
    push(api, PLAN)
    r = api.get("/api/payroll/runs")
    assert r.status_code == 403 and "Payroll module is not in your plan" in r.json()["detail"]
    assert r.json()["code"] == "module_off"
    assert api.post("/api/gate/passes").status_code == 403
    assert "AI module" in api.post("/api/llm/query").json()["detail"]
    assert api.get("/api/employees").status_code == 200
    me = api.get("/api/plan").json()
    assert me["cloud"] is True and set(me["modules_off"]) == {"payroll", "gate", "ai"}
    assert "not in your plan" in cloud_plan.check_ai()
    with pytest.raises(ai_model.AIUnavailable):
        ai_model.choose(None)


def test_read_only_and_suspended(api):
    push(api, {**PLAN, "modules": {}, "state": "read_only"})
    assert api.get("/api/employees").status_code == 200
    r = api.post("/api/employees")
    assert r.status_code == 403 and "read-only" in r.json()["detail"]
    assert api.post("/api/iclock/cdata").status_code == 200                  # machines still record punches
    assert api.post("/api/auth/me").status_code == 200
    push(api, {**PLAN, "modules": {}, "state": "suspended"})
    assert api.get("/api/employees").status_code == 403
    assert api.get("/api/plan").json()["state"] == "suspended"                # the Billing page still works
    push(api, {**PLAN, "modules": {}, "state": "active"})
    assert api.post("/api/employees").status_code == 200


def test_employee_limit(db, api):
    push(api, PLAN)                                       # 3 active; "Hr" is the first
    make_employee(db, "Two")
    gone = make_employee(db, "Three")
    with pytest.raises(HTTPException) as e:
        make_employee(db, "Four")
    assert e.value.status_code == 403 and "allows 3 active employees and you have 3" in e.value.detail
    db.rollback()
    gone.is_active = False
    db.commit()
    make_employee(db, "Four")                             # a leaver frees a seat
    gone = db.query(Employee).filter_by(name="Three").one()
    gone.is_active = True                                 # bringing one back counts too
    with pytest.raises(HTTPException):
        db.commit()
    db.rollback()


def test_standalone_is_unchanged(db, api):
    assert cloud_plan.plan(db) is None
    assert cloud_plan.gate("POST", "/api/payroll/runs", None) is None
    for i in range(6):
        make_employee(db, f"P{i}")
    assert api.get("/api/payroll/runs").status_code == 200
    assert api.post("/api/gate/passes").status_code == 200
    assert api.get("/api/plan").json() == {"cloud": False, "company_off": []}
    assert cloud_plan.check_ai(db) is None
    assert api.get("/api/billing").status_code == 404                        # Billing is for cloud accounts
    push(api, PLAN)
    push(api, None)                                                           # cleared: standalone again
    assert api.get("/api/plan").json() == {"cloud": False, "company_off": []}


def test_bootstrap_first_admin_by_the_system_root(api, db, monkeypatch):
    monkeypatch.setattr(settings, "PUBLIC_APP_URL", "http://127.0.0.1:5301")
    monkeypatch.setattr(settings, "SMTP_USER", "")
    db.add(LegalEntity(name="Acme (India)", country="IN", currency="INR", timezone="Asia/Kolkata",
                       weekend_days=[6], payroll_pack="india", is_default=True, is_active=True))
    db.commit()
    for emp in db.query(Employee).all():                 # a fresh stack has no people
        db.delete(emp)
    db.commit()
    body = json.dumps({"company": "Gulf Steel", "country": "AE", "admin_name": "Sara Khan",
                       "admin_email": "sara@gulfsteel.example.com"}).encode()
    hdr = lambda: signed_headers("POST", "/api/cloud/bootstrap", body)  # noqa: E731
    assert api.post("/api/cloud/bootstrap", content=body, headers=hdr()).status_code == 409   # no root yet
    db.add(SystemUser(name="Operator", email="ops@example.com", hashed_password="x", is_active=True,
                      created_at=datetime.utcnow()))
    db.commit()
    r = api.post("/api/cloud/bootstrap", content=body, headers=hdr())
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["created"] and out["invite"]["url"].startswith("http://127.0.0.1:5301/set-password?token=")
    admin = db.get(Employee, out["admin_id"])
    assert admin.role == "admin" and admin.hr_role == "full" and admin.password_pending_at is not None
    ent = db.query(LegalEntity).filter_by(is_default=True).one()
    assert (ent.name, ent.country, ent.currency) == ("Gulf Steel", "AE", "AED")
    again = api.post("/api/cloud/bootstrap", content=body, headers=hdr()).json()
    assert again["created"] is False and again["invite"]["url"] != out["invite"]["url"]   # a new link
