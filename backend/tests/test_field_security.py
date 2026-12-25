"""Phase 17 C: HR sub-roles (assistant / payroll officer / auditor) and field-level security: who is kept out of
which area, the auditor reading only (and every export logged), who may give an HR sub-role, and the masking
contract (can_see / mask / apply) in the employee API, statutory details and the vault.

    pytest tests/test_field_security.py -v
"""
from datetime import date

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from starlette.requests import Request

import app.models.privacy  # noqa: F401  (the tables, before the db fixture's create_all)
from app.core.database import get_db
from app.core.dependencies import auditor_guard, hr_role
from app.core.permissions import hr_area_allowed, permissions_for_user
from app.core.security import create_access_token
from app.models.audit_log import AuditLog
from app.models.compliance import EmployeeStatutory
from app.models.org import EmployeeIdDocument
from app.services import field_security as fs
from app.services import vault
from test_punches import db, make_employee  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit


def hr(db, name, sub=None):
    e = make_employee(db, name, role="admin")
    e.hr_role = sub
    db.commit()
    return e


@pytest.fixture
def people(db):
    full = hr(db, "Hera")
    assistant = hr(db, "Asha", "assistant")
    payroll = hr(db, "Pavan", "payroll")
    auditor = hr(db, "Audrey", "auditor")
    boss = make_employee(db, "Boss", role="manager")
    ravi = make_employee(db, "Ravi", manager=boss)
    ravi.monthly_salary, ravi.phone, ravi.date_of_birth = 25000.0, "+919812345678", date(1990, 5, 17)
    assistant.monthly_salary = 40000.0
    db.add(EmployeeStatutory(employee_id=ravi.id, uan="100200300400", pan="ABCDE1234F", bank_account="123456789012",
                             bank_ifsc="HDFC0001234", payment_mode="bank"))
    db.commit()
    return dict(full=full, assistant=assistant, payroll=payroll, auditor=auditor, boss=boss, ravi=ravi)


@pytest.fixture
def client(db):
    from app.routers import compliance, employees, helpdesk, job_changes, payroll, performance, privacy, profile, tax
    api = FastAPI()
    for r in (employees, payroll, compliance, tax, job_changes, performance, helpdesk, profile, privacy):
        api.include_router(r.router, prefix="/api")
    api.dependency_overrides[get_db] = lambda: db
    return TestClient(api)


def auth(u):
    return {"Authorization": f"Bearer {create_access_token({'sub': str(u.id)})}"}


# ─────────────────────────────────────────────────────────────── the contract

def test_hr_role_and_areas(people):
    assert hr_role(people["full"]) == "full" and hr_role(people["ravi"]) is None
    assert hr_role(people["assistant"]) == "assistant"
    assert not hr_area_allowed(people["assistant"], "pay") and hr_area_allowed(people["assistant"], "performance")
    assert hr_area_allowed(people["payroll"], "pay") and not hr_area_allowed(people["payroll"], "helpdesk")
    assert not hr_area_allowed(people["ravi"], "pay")
    odd = people["auditor"]
    odd.hr_role = "typo"
    assert hr_role(odd) == "auditor"                     # an unknown value never widens access


def test_permissions_narrowed(people):
    assert "payroll.compute" in permissions_for_user(people["full"]) and "hr.full" in permissions_for_user(people["full"])
    a = permissions_for_user(people["assistant"])
    assert "payroll.compute" not in a and "payroll.read.all" not in a and "hr.assistant" in a
    assert "employee.write" not in permissions_for_user(people["auditor"])
    assert "employee.read.all" in permissions_for_user(people["auditor"])
    assert not any(p.startswith("hr.") for p in permissions_for_user(people["ravi"]))


def test_can_see_per_role(db, people):
    ravi = people["ravi"]
    for f in ("monthly_salary", "bank_account", "pan", "date_of_birth", "phone"):
        assert fs.can_see(db, people["full"], f, ravi.id)
        assert fs.can_see(db, people["auditor"], f, ravi.id)
        assert fs.can_see(db, people["payroll"], f, ravi.id)
        assert fs.can_see(db, ravi, f, ravi.id)                       # the person themselves
        if f != "phone":
            assert not fs.can_see(db, people["boss"], f, ravi.id)     # managers: nothing sensitive of the team
    assert fs.can_see(db, people["boss"], "phone", ravi.id)            # but their direct report's phone (policy)
    for f in ("monthly_salary", "pay_rate", "bank_account", "iban", "bank_ifsc", "pan", "uan", "esic_ip"):
        assert not fs.can_see(db, people["assistant"], f, ravi.id)
    for f in ("date_of_birth", "address", "phone", "id_number"):
        assert fs.can_see(db, people["assistant"], f, ravi.id)
    assert fs.can_see(db, people["boss"], "designation", ravi.id)       # not sensitive
    ravi.directory_show_phone = True                                    # shown in the directory: as today
    db.commit()
    assert fs.can_see(db, people["boss"], "phone", ravi.id) and not fs.can_see(db, people["boss"], "date_of_birth", ravi.id)
    assert not fs.can_see(db, None, "phone", ravi.id)


def test_mask():
    assert fs.mask("bank_account", "123456789012") == "••••9012"
    assert fs.mask("pan", "ABCDE1234F") == "••••234F"
    assert fs.mask("monthly_salary", 25000) == "••••"
    assert fs.mask("date_of_birth", date(1990, 5, 17)) == "••••"      # never even day and month
    assert fs.mask("address", {"city": "Pune"}) == "••••"
    assert fs.mask("uan", "123") == "••••" and fs.mask("pan", None) is None
    assert fs.SENSITIVE >= {"monthly_salary", "pay_rate", "bank_account", "iban", "bank_ifsc", "pan", "aadhaar", "uan",
                            "esic_ip", "id_number", "date_of_birth", "address", "phone_personal"}


def test_apply_and_cells(db, people):
    ravi, a = people["ravi"], people["assistant"]
    row = {"name": "Ravi", "monthly_salary": 25000.0, "bank_account": "123456789012", "phone": "+919812345678"}
    out = fs.apply(db, a, ravi.id, row)
    assert out == {"name": "Ravi", "monthly_salary": "••••", "bank_account": "••••9012", "phone": "+919812345678"}
    assert row["monthly_salary"] == 25000.0                              # a copy
    assert fs.apply(db, people["full"], ravi.id, row) == row
    deep = fs.apply_deep(db, a, None, {"rows": [{"employee_id": ravi.id, "pay_rate": 500}]})
    assert deep["rows"][0]["pay_rate"] == "••••"
    cells = fs.mask_cells(db, a, ["id", "name", "salary"], [[ravi.id, "Ravi", 25000]], {2: "monthly_salary"}, id_col=0)
    assert cells == [[ravi.id, "Ravi", "••••"]]
    assert fs.mask_cells(db, people["full"], ["id", "salary"], [[ravi.id, 25000]], {1: "monthly_salary"}, 0) == [[ravi.id, 25000]]


# ─────────────────────────────────────────────────────────────── the employee API and statutory details

def test_employee_api_masks_for_assistant(client, people):
    ravi, a = people["ravi"], people["assistant"]
    rows = {e["id"]: e for e in client.get("/api/employees", headers=auth(a)).json()}
    assert rows[ravi.id]["monthly_salary"] == "••••" and "monthly_salary" in rows[ravi.id]["masked_fields"]
    assert rows[ravi.id]["phone"] == "+919812345678"                       # personal: an assistant sees it
    assert rows[a.id]["monthly_salary"] == 40000.0                         # their own
    full = {e["id"]: e for e in client.get("/api/employees", headers=auth(people["full"])).json()}
    assert full[ravi.id]["monthly_salary"] == 25000.0 and full[ravi.id]["masked_fields"] == []
    assert full[ravi.id]["version"] == rows[ravi.id]["version"]            # the ETag is the same for every viewer
    assert full[a.id]["hr_role"] == "assistant" and full[people["full"].id]["hr_role"] == "full"
    assert full[ravi.id]["hr_role"] is None
    one = client.get(f"/api/employees/{ravi.id}", headers=auth(a)).json()
    assert one["monthly_salary"] == "••••" and one["date_of_birth"] == "1990-05-17"
    assert client.get(f"/api/employees/{ravi.id}", headers=auth(people["payroll"])).json()["monthly_salary"] == 25000.0


def test_assistant_cannot_change_pay(client, db, people):
    ravi, a = people["ravi"], people["assistant"]
    r = client.put(f"/api/employees/{ravi.id}", json={"monthly_salary": 30000}, headers=auth(a))
    assert r.status_code == 403
    r = client.put(f"/api/employees/{ravi.id}", json={"monthly_salary": 25000, "designation": "Fitter"}, headers=auth(a))
    assert r.status_code == 200 and r.json()["designation"] == "Fitter"   # the same pay sent back: fine
    db.refresh(ravi)
    assert ravi.monthly_salary == 25000.0
    r = client.post("/api/employees", headers=auth(a), json={"name": "New", "email": "new.person@example.com",
                                                               "password": "Str0ng-pass-99x", "monthly_salary": 9000})
    assert r.status_code == 403
    r = client.put(f"/api/employees/{ravi.id}", json={"monthly_salary": 30000}, headers=auth(people["full"]))
    assert r.status_code == 200 and r.json()["monthly_salary"] == 30000.0


def test_statutory_details_masked(client, people):
    ravi = people["ravi"]
    s = client.get(f"/api/compliance/employees/{ravi.id}/statutory", headers=auth(people["assistant"])).json()
    assert s["bank_account"] == "••••9012" and s["uan"] == "••••0400" and s["pan"] == "••••234F"
    s = client.get(f"/api/compliance/employees/{ravi.id}/statutory", headers=auth(people["full"])).json()
    assert s["bank_account"] == "••••9012" and s["uan"] == "••••0400"      # §66 phase 6: masked for full HR too
    assert {"bank_account", "uan", "pan"} <= set(s["can_reveal"])            # ... who may Show them (audited)
    s = client.get(f"/api/compliance/employees/{ravi.id}/statutory", headers=auth(ravi)).json()
    assert s["uan"] == "100200300400" and s["bank_account"].endswith("9012")   # their own: as before


def test_vault_number_uses_the_rule(db, people):
    ravi = people["ravi"]
    d = EmployeeIdDocument(employee_id=ravi.id, kind="passport", number="P1234567", status="verified", source="hr")
    db.add(d)
    db.commit()
    # §66 phase 6: masked for everyone but the person; the auditor may Show it, the assistant may not
    assert vault.doc_view(d, people["assistant"])["number"] == "••••4567" and not vault.doc_view(d, people["assistant"])["can_reveal"]
    assert vault.doc_view(d, people["auditor"])["number"] == "••••4567" and vault.doc_view(d, people["auditor"])["can_reveal"]
    assert vault.doc_view(d, ravi)["number"] == "P1234567"
    assert vault.doc_view(d, people["boss"])["number"].endswith("4567") and "•" in vault.doc_view(d, people["boss"])["number"]


# ─────────────────────────────────────────────────────────────── areas

def test_assistant_kept_out_of_pay(client, people):
    a, ravi = people["assistant"], people["ravi"]
    for path in ("/api/payroll/runs", f"/api/payroll/{ravi.id}", "/api/compliance/cash-register.xlsx?year=2026&month=1",
                 "/api/compliance/files?year=2026&month=1", "/api/tax/declarations", "/api/pay-grades",
                 "/api/pay-revisions"):
        assert client.get(path, headers=auth(a)).status_code == 403, path
    assert client.post(f"/api/payroll/compute/{ravi.id}/1/2026", headers=auth(a), json={}).status_code == 403
    assert client.get(f"/api/payroll/{a.id}", headers=auth(a)).status_code == 200      # their own payslips
    assert client.get("/api/performance/templates", headers=auth(a)).status_code == 200  # reviews: yes
    assert client.get("/api/payroll/runs", headers=auth(people["full"])).status_code == 200


def test_payroll_officer_kept_out_of_reviews_and_helpdesk(client, people):
    p = people["payroll"]
    assert client.get("/api/performance/templates", headers=auth(p)).status_code == 403
    assert client.get("/api/help/settings", headers=auth(p)).status_code == 403
    assert client.get("/api/help/admin/categories", headers=auth(p)).status_code == 403
    assert client.get("/api/payroll/runs", headers=auth(p)).status_code == 200
    assert client.get("/api/compliance/cash-register.xlsx?year=2026&month=1", headers=auth(p)).status_code == 200
    assert client.get("/api/help/settings", headers=auth(people["full"])).status_code == 200
    from app.services import helpdesk, performance
    assert not performance.is_hr(p) and performance.is_hr(people["full"]) and performance.is_hr(people["assistant"])
    assert not helpdesk._hr_handles(p) and helpdesk._hr_handles(people["full"])


def test_refusals_are_logged(client, db, people):
    client.get("/api/payroll/runs", headers=auth(people["assistant"]))
    row = db.query(AuditLog).filter(AuditLog.action == "authorization_denied").order_by(AuditLog.id.desc()).first()
    assert row.details["reason"] == "hr_role" and row.details["area"] == "pay"


# ─────────────────────────────────────────────────────────────── the auditor

def test_auditor_reads_but_never_changes(client, db, people):
    au, ravi = people["auditor"], people["ravi"]
    assert client.get("/api/employees", headers=auth(au)).status_code == 200
    assert client.get("/api/payroll/runs", headers=auth(au)).status_code == 200
    r = client.post("/api/employees", headers=auth(au), json={"name": "X", "email": "x.person@example.com", "password": "Str0ng-pass-99x"})
    assert r.status_code == 403 and "read only" in r.json()["detail"]
    assert client.put(f"/api/employees/{ravi.id}", json={"designation": "Boss"}, headers=auth(au)).status_code == 403
    assert client.delete(f"/api/employees/{ravi.id}", headers=auth(au)).status_code == 403
    # their own settings are theirs to change
    r = client.put("/api/profile/me/settings", json={"directory_show_phone": True}, headers=auth(au))
    assert r.status_code == 200


def _req(method, path):
    return Request({"type": "http", "method": method, "path": path, "headers": [], "query_string": b"",
                    "client": ("127.0.0.1", 1)})


def test_auditor_own_password_change_allowed(db, people):
    au = people["auditor"]
    auditor_guard(_req("POST", "/api/auth/change-password"), au, db)     # no exception
    auditor_guard(_req("POST", "/api/privacy/me/accept"), au, db)
    with pytest.raises(Exception):
        auditor_guard(_req("POST", "/api/privacy/notices"), au, db)


def test_auditor_exports_are_logged(client, db, people):
    au = people["auditor"]
    r = client.get("/api/compliance/cash-register.xlsx?year=2026&month=1", headers=auth(au))
    assert r.status_code == 200
    row = db.query(AuditLog).filter(AuditLog.action == "auditor_export").one()
    assert row.performed_by == au.id and row.details["path"] == "/api/compliance/cash-register.xlsx"
    client.get("/api/employees", headers=auth(au))                          # a plain read: not an export
    assert db.query(AuditLog).filter(AuditLog.action == "auditor_export").count() == 1
    client.get("/api/compliance/cash-register.xlsx?year=2026&month=1", headers=auth(people["full"]))
    assert db.query(AuditLog).filter(AuditLog.action == "auditor_export").count() == 1   # full HR: not this log


# ─────────────────────────────────────────────────────────────── who gives an HR sub-role

def test_hr_role_changes(client, db, people):
    full, a, ravi = people["full"], people["assistant"], people["ravi"]
    other = hr(db, "Omar")
    r = client.put(f"/api/employees/{other.id}", json={"hr_role": "payroll"}, headers=auth(full))
    assert r.status_code == 200 and r.json()["hr_role"] == "payroll"
    log = db.query(AuditLog).filter(AuditLog.action == "hr_role_changed").one()
    assert log.details == {"from": "full", "to": "payroll"} and log.resource_id == str(other.id)
    assert client.put(f"/api/employees/{other.id}", json={"hr_role": "full"}, headers=auth(a)).status_code == 403
    assert client.put(f"/api/employees/{full.id}", json={"hr_role": "auditor"}, headers=auth(full)).status_code == 400
    r = client.put(f"/api/employees/{ravi.id}", json={"hr_role": "assistant"}, headers=auth(full))
    assert r.status_code == 422 and r.json()["detail"][0]["loc"][-1] == "hr_role"
    r = client.put(f"/api/employees/{other.id}", json={"hr_role": "full"}, headers=auth(full))
    assert r.json()["hr_role"] == "full"
    db.refresh(other)
    assert other.hr_role is None                                         # full HR is stored as null
    # a sub-role goes when the person is no longer HR
    client.put(f"/api/employees/{other.id}", json={"hr_role": "assistant"}, headers=auth(full))
    client.put(f"/api/employees/{other.id}", json={"role": "employee"}, headers=auth(full))
    db.refresh(other)
    assert other.role == "employee" and other.hr_role is None
    # an employee can't give themselves one
    client.put(f"/api/employees/{ravi.id}", json={"hr_role": "full"}, headers=auth(ravi))
    db.refresh(ravi)
    assert ravi.hr_role is None


def test_auditor_kept_out_of_hr_security_actions(db, people):
    au = people["auditor"]
    auditor_guard(_req("POST", "/api/security/sessions/sign-out-all"), au, db)          # their own sessions
    auditor_guard(_req("POST", "/api/report-builder/preview"), au, db)                  # 17 D: a read
    for path in ("/api/security/employees/5/sign-out-everywhere", "/api/security/employees/5/reset-mfa"):
        with pytest.raises(Exception):
            auditor_guard(_req("POST", path), au, db)
    with pytest.raises(Exception):
        auditor_guard(_req("PUT", "/api/security/policy"), au, db)


def test_a_signed_out_session_ends_at_once(client, db, people):
    from datetime import datetime, timedelta
    from app.models.refresh_token import RefreshToken
    u = people["full"]
    rt = RefreshToken(employee_id=u.id, token_hash="a" * 64, expires_at=datetime.utcnow() + timedelta(days=1))
    db.add(rt)
    db.commit()
    tok = {"Authorization": f"Bearer {create_access_token({'sub': str(u.id), 'sid': rt.id})}"}
    assert client.get("/api/employees", headers=tok).status_code == 200
    rt.revoked_at = datetime.utcnow()
    db.commit()
    assert client.get("/api/employees", headers=tok).status_code == 401
    assert client.get("/api/employees", headers=auth(u)).status_code == 200          # a token without a session id


def test_every_hr_export_is_logged(client, db, people):
    """35 B7: full HR's files are logged too (not as auditor_export); a plain read is not."""
    full = people["full"]
    client.get("/api/compliance/cash-register.xlsx?year=2026&month=1", headers=auth(full))
    row = db.query(AuditLog).filter(AuditLog.action == "hr_export").one()
    assert row.performed_by == full.id and row.details["path"] == "/api/compliance/cash-register.xlsx"
    client.get("/api/employees", headers=auth(full))
    assert db.query(AuditLog).filter(AuditLog.action == "hr_export").count() == 1
