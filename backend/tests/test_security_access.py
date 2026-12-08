"""Stage 3 security review, area A (sign-in, sessions, access control): each test is an attack that
used to work and must now fail.

    pytest tests/test_security_access.py -v
"""
from datetime import date, datetime, timedelta

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from starlette.requests import Request

import app.models  # noqa: F401  (every table, before the db fixture's create_all)
from app.core.config import settings
from app.core.database import get_db
from app.core.dependencies import get_current_user, is_manager_of, team_member_ids
from app.core.rate_limit import limiter
from app.core.security import hash_password
from app.models.document import Document
from app.models.employee import Employee
from app.models.job import JobChange
from app.models.location import Location
from app.models.org import HRScope, LegalEntity
from app.services import login_security, org_scope
from test_punches import db, make_employee  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit
PW = "Factory@2026-x"


# ─────────────────────────────────────────────────────────────── harness

def api(db, actor, *routers):  # noqa: F811
    """The routers, signed in as `actor` (HR scope applied as get_current_user does)."""
    app = FastAPI()
    for r in routers:
        app.include_router(r, prefix="/api")
    app.dependency_overrides[get_db] = lambda: db

    def _me():
        if actor is not None:
            org_scope.apply(db, actor)
        return actor
    if actor is not None:
        app.dependency_overrides[get_current_user] = _me
    return TestClient(app)


def hr(db, name, sub=None):  # noqa: F811
    e = make_employee(db, name, role="admin")
    e.hr_role = sub
    db.commit()
    return e


@pytest.fixture
def people(db, monkeypatch):  # noqa: F811
    monkeypatch.setattr(settings, "PORTAL_MODE", "all_roles")
    monkeypatch.setattr(limiter, "enabled", False)
    full = hr(db, "Head")
    asst = hr(db, "Asst", "assistant")
    payroll = hr(db, "Payofficer", "payroll")
    worker = make_employee(db, "Worker")
    return type("P", (), dict(full=full, asst=asst, payroll=payroll, worker=worker))


def scoped_hr(db):  # noqa: F811
    """A full HR Head limited to a second entity (UAE) with its own site."""
    india = LegalEntity(name="India", country="IN", currency="INR", timezone="Asia/Kolkata", weekend_days=[6],
                        payroll_pack="india", registration={}, is_default=True)
    uae = LegalEntity(name="FZE", country="AE", currency="AED", timezone="Asia/Dubai", weekend_days=[5, 6],
                      payroll_pack="uae", registration={})
    db.add_all([india, uae])
    db.flush()
    db.query(Location).filter_by(is_default=True).update({"entity_id": india.id})
    dubai = Location(name="Jebel Ali", timezone="Asia/Dubai", entity_id=uae.id, is_active=True)
    db.add(dubai)
    db.flush()
    layla = make_employee(db, "Layla", role="admin")
    layla.location_id = dubai.id
    db.add(HRScope(employee_id=layla.id, entity_id=uae.id))
    db.commit()
    return layla, dubai


# ─────────────────────────────────────────────────────────────── sign-in

def test_platform_sign_in_is_off_on_a_standalone_server(db, people, monkeypatch):  # noqa: F811
    """Unconfigured WorkflowHub sign-in: no session from a "platform token", and a password typed
    for an unknown email is never sent to the default PLATFORM_LOGIN_URL."""
    import httpx

    from app.routers import auth, platform_sso
    calls = []
    monkeypatch.setattr(httpx, "get", lambda *a, **k: calls.append(a) or httpx.Response(200, json={"email": "head@company.com"}))
    monkeypatch.setattr(httpx, "post", lambda *a, **k: calls.append(a) or httpx.Response(200, json={"access_token": "x"}))
    c = api(db, None, auth.router, platform_sso.router)
    r = c.post("/api/auth/platform-session", json={"token": "anything"})
    assert r.status_code == 404 and not platform_sso.enabled()
    assert c.get("/api/auth/platform-config").json() == {"sso_enabled": False, "auth_mode": "none"}
    r = c.post("/api/auth/login", json={"email": "stranger@company.com", "password": "whatever-123"})
    assert r.status_code == 401 and calls == []
    assert db.query(Employee).filter_by(email="stranger@company.com").first() is None


def test_unknown_login_costs_a_password_check_too(db, people, monkeypatch):  # noqa: F811
    """No timing difference between an unknown email / code and a wrong password."""
    from app.routers import auth
    checked = []
    real = auth.verify_password
    monkeypatch.setattr(auth, "verify_password", lambda p, h: checked.append(h) or real(p, h))
    c = api(db, None, auth.router)
    for who in ("nobody@company.com", "E-NOPE"):
        assert c.post("/api/auth/login", json={"email": who, "password": "whatever-123"}).status_code == 401
    assert len(checked) == 2


def _req(peer, xff=None):
    headers = [(b"x-forwarded-for", xff.encode())] if xff else []
    return Request({"type": "http", "method": "GET", "path": "/", "headers": headers, "client": (peer, 1234),
                    "query_string": b""})


def test_sign_in_history_ip_is_not_the_callers_choice():
    assert login_security.client_ip(_req("172.18.0.5", "6.6.6.6, 203.0.113.9")) == "203.0.113.9"
    assert login_security.client_ip(_req("8.8.4.4", "6.6.6.6")) == "8.8.4.4"
    assert login_security.where(_req("172.18.0.5", "1.2.3.4, 203.0.113.9"))["ip"] == "203.0.113.9"


# ─────────────────────────────────────────────────────────────── HR sub-roles can't become full HR

def test_hr_assistant_cannot_create_or_promote_an_hr_account(db, people):  # noqa: F811
    from app.routers import employees
    body = {"name": "Shadow", "email": "shadow@company.com", "password": PW, "role": "admin"}
    for who in (people.asst, people.payroll):
        assert api(db, who, employees.router).post("/api/employees", json=body).status_code == 403
        r = api(db, who, employees.router).put(f"/api/employees/{people.worker.id}", json={"role": "admin"})
        assert r.status_code == 403
    db.refresh(people.worker)
    assert people.worker.role == "employee" and db.query(Employee).filter_by(email="shadow@company.com").first() is None
    # demoting or switching off the full HR Head: refused too
    c = api(db, people.asst, employees.router)
    assert c.put(f"/api/employees/{people.full.id}", json={"role": "employee"}).status_code == 403
    assert c.put(f"/api/employees/{people.full.id}", json={"is_active": False}).status_code == 403
    # full Group HR: allowed
    assert api(db, people.full, employees.router).post("/api/employees", json=body).status_code == 201


def test_hr_assistant_cannot_take_over_a_full_hr_account(db, people):  # noqa: F811
    from app.routers import employees, security
    c = api(db, people.asst, employees.router, security.router)
    assert c.put(f"/api/employees/{people.full.id}/password", json={"new_password": PW}).status_code == 403
    assert c.post(f"/api/security/employees/{people.full.id}/reset-mfa").status_code == 403
    assert c.post(f"/api/security/employees/{people.full.id}/sign-out-everywhere").status_code == 403
    assert c.put("/api/security/policy", json={"mfa_required_for_hr": False}).status_code == 403
    c.put(f"/api/employees/{people.full.id}", json={"email": "mine@company.com"})     # not an editable field
    db.refresh(people.full)
    assert people.full.email != "mine@company.com"
    # an employee's password: still fine for an assistant
    assert c.put(f"/api/employees/{people.worker.id}/password", json={"new_password": PW}).status_code == 204


def test_access_requests_sso_and_hr_scopes_are_full_group_hr_only(db, people):  # noqa: F811
    from app.routers import access_requests, org, sso
    pending = make_employee(db, "Requester", role="admin")
    pending.is_active, pending.access_requested_at = False, datetime.utcnow()
    db.commit()
    c = api(db, people.asst, access_requests.router, sso.router, org.router)
    assert c.post(f"/api/access-requests/{pending.id}/approve").status_code == 403
    provider = {"name": "Evil IdP", "issuer": "https://idp.attacker.example", "client_id": "x"}
    assert c.post("/api/sso/admin/providers", json=provider).status_code == 403
    assert c.put(f"/api/org/hr-access/{people.full.id}", json={"scopes": []}).status_code == 403
    db.refresh(pending)
    assert not pending.is_active
    assert api(db, people.full, access_requests.router).post(f"/api/access-requests/{pending.id}/approve").status_code == 200


def test_an_hr_head_of_one_entity_cannot_mint_group_hr(db, people):  # noqa: F811
    from app.routers import employees, integrations
    layla, dubai = scoped_hr(db)
    c = api(db, layla, employees.router, integrations.router)
    body = {"name": "Groupie", "email": "groupie@company.com", "password": PW, "role": "admin",
            "location_id": dubai.id}
    assert c.post("/api/employees", json=body).status_code == 403            # would have no scope = Group HR
    assert c.post("/api/integrations/api-keys", json={"name": "ERP", "scopes": ["employees"]}).status_code == 403


def test_api_keys_need_the_access_their_scopes_give(db, people):  # noqa: F811
    from app.routers import integrations
    c = api(db, people.asst, integrations.router)
    assert c.post("/api/integrations/api-keys", json={"name": "Pay", "scopes": ["payroll"]}).status_code == 403
    assert c.post("/api/integrations/api-keys", json={"name": "IdP", "scopes": ["scim"]}).status_code == 403
    assert c.post("/api/integrations/api-keys", json={"name": "ERP", "scopes": ["employees"]}).status_code == 201


def test_public_api_never_changes_an_hr_account(db, people, monkeypatch):  # noqa: F811
    from app.models.integrations import ApiKey
    from app.routers import integrations, public_api
    people.full.employee_code = "HR001"
    raw = "hrms_abcd1234_secretsecretsecret"
    db.add(ApiKey(name="ERP", prefix="hrms_abcd1234", key_hash=integrations.hash_key(raw), scopes=["employees_write"]))
    db.commit()
    c = api(db, None, public_api.router)
    r = c.put("/api/v1/employees/HR001", headers={"X-API-Key": raw}, json={"is_active": False})
    assert r.status_code == 403
    r = c.put("/api/v1/employees/NEW1", headers={"X-API-Key": raw}, json={"email": people.full.email, "name": "X"})
    assert r.status_code == 403
    db.refresh(people.full)
    assert people.full.is_active


# ─────────────────────────────────────────────────────────────── pay stays with pay access

def test_hr_assistant_pay_areas_are_closed(db, people):  # noqa: F811
    from app.routers import compliance, employees, exits
    c = api(db, people.asst, compliance.router, exits.router, employees.router)
    wage = {"state": "Maharashtra", "skill_grade": "skilled", "monthly": 20000, "effective_from": "2026-04-01"}
    assert c.post("/api/compliance/minimum-wages", json=wage).status_code == 403
    assert c.post("/api/exits/1/settlement", json={}).status_code == 403
    assert c.put(f"/api/employees/{people.worker.id}", json={"pay_basis": "unpaid"}).status_code == 403
    db.refresh(people.worker)
    assert people.worker.pay_basis in (None, "monthly")


def test_salary_stats_hide_pay_from_an_assistant(db, people):  # noqa: F811
    from app.routers import analytics_org
    people.worker.monthly_salary = 250000
    people.worker.designation = "CFO"
    db.commit()
    r = api(db, people.asst, analytics_org.router).get("/api/analytics/org/headcount?designation=CFO")
    assert r.status_code == 200 and r.json()["salary_median"] is None and r.json()["salary_distribution"] is None
    full = api(db, people.full, analytics_org.router).get("/api/analytics/org/headcount?designation=CFO").json()
    assert full["salary_median"] == 250000


def test_payroll_officer_writes_no_reviews_and_assistant_gets_no_pay_in_them(db, people, monkeypatch):  # noqa: F811
    from app.routers import reviews
    body = {"employee_id": people.worker.id, "review_period": "Q1", "year": 2026}
    assert api(db, people.payroll, reviews.router).post("/api/reviews/generate", json=body).status_code == 403
    prompts = []

    def fake(db, messages, **kw):
        prompts.append(messages[-1]["content"])
        raise RuntimeError("no model in a unit test")
    monkeypatch.setattr(reviews, "complete", fake)
    api(db, people.asst, reviews.router).post("/api/reviews/generate", json=body)
    api(db, people.full, reviews.router).post("/api/reviews/generate", json=body)
    assert len(prompts) == 2 and "PAYROLL SUMMARY" not in prompts[0] and "PAYROLL SUMMARY" in prompts[1]


def test_pay_letters_need_pay_access(db, people, tmp_path, monkeypatch):  # noqa: F811
    from app.routers import documents
    c = api(db, people.asst, documents.router)
    r = c.post("/api/documents/generate", json={"employee_id": people.worker.id, "document_type": "payslip",
                                                "month": 10, "year": 2026})
    assert r.status_code == 403
    db.add(Document(employee_id=people.worker.id, document_type="payslip", filename="payslip_x.pdf",
                    status="published", file_path="x.pdf", created_by=people.full.id))
    db.commit()
    assert c.get("/api/documents/download/payslip_x.pdf").status_code == 403


def test_hr_of_one_entity_cannot_open_another_entitys_files(db, people, tmp_path, monkeypatch):  # noqa: F811
    from app.routers import documents, employees
    layla, _ = scoped_hr(db)
    india_worker = people.worker                       # no site: the default (India) entity
    db.add(Document(employee_id=india_worker.id, document_type="experience_letter", filename="exp_x.pdf",
                    status="published", file_path="x.pdf", created_by=people.full.id))
    db.commit()
    monkeypatch.setattr(employees, "EMPLOYEE_DOCS_DIR", str(tmp_path))
    (tmp_path / str(india_worker.id)).mkdir()
    (tmp_path / str(india_worker.id) / "id_proof_1_2.pdf").write_bytes(b"%PDF-1.4")
    c = api(db, layla, documents.router, employees.router)
    assert c.get("/api/documents/download/exp_x.pdf").status_code == 404
    assert c.get(f"/api/employees/{india_worker.id}/documents").status_code == 404
    assert c.get(f"/api/employees/{india_worker.id}/documents/download/id_proof_1_2.pdf").status_code == 404
    group = api(db, people.full, employees.router).get(f"/api/employees/{india_worker.id}/documents")
    assert group.status_code == 200 and len(group.json()) == 1


def test_bulk_import_needs_the_same_rights_as_a_hand_edit(db, people):  # noqa: F811
    from app.routers import imports
    from app.services import bulk_import

    class Plan:
        items = [(1, "update", {"existing": people.worker, "monthly_salary": 99999, "role": None, "email": None})]
    with pytest.raises(Exception) as e:
        imports._guard_import(db, "employees", Plan, people.asst, None)
    assert getattr(e.value, "status_code", None) == 403
    with pytest.raises(Exception):
        imports._guard_import(db, "loans", type("P", (), {"items": []}), people.asst, None)

    class Demote:
        items = [(1, "update", {"existing": people.full, "role": "employee", "email": None})]
    with pytest.raises(Exception) as e:
        imports._guard_import(db, "employees", Demote, people.asst, None)
    assert getattr(e.value, "status_code", None) == 403
    imports._guard_import(db, "employees", Plan, people.full, None)         # full Group HR: fine
    assert bulk_import  # the module the plan comes from


# ─────────────────────────────────────────────────────────────── managers

def test_nobody_manages_themselves(db, people):  # noqa: F811
    from app.routers import employees
    boss = make_employee(db, "Boss", role="manager")
    boss.reporting_manager_id = boss.id                 # an old record pointing at itself
    db.commit()
    assert not is_manager_of(boss, boss.id, db)
    r = api(db, people.full, employees.router).put(f"/api/employees/{people.worker.id}",
                                                   json={"reporting_manager_id": people.worker.id})
    assert r.status_code == 422


def test_an_employee_role_supervisor_gets_no_team(db, people):  # noqa: F811
    lead = make_employee(db, "Lead")
    make_employee(db, "Helper", manager=lead)
    assert team_member_ids(lead, db) == []


def test_a_manager_never_sees_a_reports_salary_in_job_changes(db, people):  # noqa: F811
    from app.services import job_changes
    boss = make_employee(db, "Boss", role="manager")
    ravi = make_employee(db, "Ravi", manager=boss)
    ravi.monthly_salary = 31000
    jc = JobChange(employee_id=ravi.id, kind="pay_change", effective_date=date.today(), status="pending",
                   before={"monthly_salary": 31000}, after={"monthly_salary": 40000}, proposed_by=people.full.id,
                   arrears=[{"month": 1, "amount": 9000}], arrears_total=9000)
    db.add(jc)
    db.commit()
    v = job_changes.change_view(db, jc, boss)
    pay = next(c for c in v["changes"] if c["field"] == "monthly_salary")
    assert 31000 not in (pay["before"], pay["after"]) and 40000 not in (pay["before"], pay["after"])
    assert v["arrears_total"] is None and v["arrears"] == []
    t = job_changes.timeline(db, boss, ravi)
    assert t["compa_ratio"] is None
    full = job_changes.change_view(db, jc, people.full)
    assert next(c for c in full["changes"] if c["field"] == "monthly_salary")["before"] == 31000


def test_mentor_and_manager_dont_see_an_interns_stipend(db, people, monkeypatch):  # noqa: F811
    from app.services import internship
    mentor = make_employee(db, "Mentor")
    riya = make_employee(db, "Riya")
    riya.employment_type = "intern"
    i = internship.create(db, riya, end_date=date.today() + timedelta(days=60), mentor_id=mentor.id, stipend=8000,
                          by=people.full)
    assert internship.view(db, i, mentor)["stipend"] is None
    assert internship.view(db, i, riya, full=False)["stipend"] == 8000
    assert internship.view(db, i, people.full)["stipend"] == 8000

