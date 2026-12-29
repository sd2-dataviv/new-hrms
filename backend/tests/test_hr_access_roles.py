"""Roadmap 28 K (K1): custom HR roles. Every HR route has an area; a custom role is held to its areas
(View for reads, Change for changes), the approve and download switches, the sensitive-field switches;
only full Group HR manages roles and gives them; the built-in sub-roles are unchanged."""
import pytest
from fastapi import FastAPI, HTTPException
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient
from starlette.requests import Request

from app.core import access_areas as aa
from app.core import dependencies as D
from app.core import permissions as P
from sqlalchemy import text

from app.core.database import get_db
from app.core.security import create_access_token
from app.models.audit_log import AuditLog
from app.services.audit_service import AUTHZ_DENIED
from app.models.hr_access_role import HRAccessRole
from app.services import field_security as fs
from app.services import hr_access_roles as svc
from test_punches import db, make_employee  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit


def _deps(d, out):
    for s in d.dependencies:
        out.append(s.call)
        _deps(s, out)
    return out


def _walk(routes, prefix=""):
    for r in routes:
        if isinstance(r, APIRoute):
            yield prefix + r.path, r
        elif hasattr(r, "original_router"):
            yield from _walk(r.original_router.routes, prefix + (r.include_context.prefix or ""))


def _is_hr(route) -> bool:
    for c in _deps(route.dependant, []):
        q = getattr(c, "__qualname__", "")
        if c in (D.require_admin, D.require_hr_access_admin) or q.startswith("require_hr_area"):
            return True
        if q.startswith("require_permission"):
            perm = [x.cell_contents for x in (c.__closure__ or []) if isinstance(x.cell_contents, str)][0]
            if perm not in P.MANAGER_PERMISSIONS:
                return True
    return False


@pytest.fixture(scope="module")
def hr_routes():
    from app.main import app
    out = [(m, p) for p, r in _walk(app.routes) if _is_hr(r) for m in r.methods]
    assert len(out) > 500
    return out


def _req(method, path):
    return Request({"type": "http", "method": method, "path": path, "headers": [], "query_string": b"",
                    "client": ("127.0.0.1", 1)})


def _role(db, name="Checker", areas=None, switches=None):
    r = HRAccessRole(name=name, areas=areas or {}, switches=switches or {})
    db.add(r)
    db.commit()
    return r


def _person(db, name, role):
    e = make_employee(db, name, role="admin")
    e.hr_role, e.hr_access_role_id = "custom", role.id
    db.commit()
    db.refresh(e)
    return e


def auth(u):
    return {"Authorization": f"Bearer {create_access_token({'sub': str(u.id)})}"}


@pytest.fixture
def full(db):
    return make_employee(db, "Hera", role="admin")


@pytest.fixture
def client(db):
    from app.routers import auth, compliance, employees, holidays, hr_access_roles, leaves, payroll
    api = FastAPI()
    for r in (auth, employees, holidays, payroll, compliance, hr_access_roles, leaves):
        api.include_router(r.router, prefix="/api")
    api.dependency_overrides[get_db] = lambda: db
    return TestClient(api)


# ── the route map

def test_every_hr_route_has_an_area(hr_routes):
    missing = sorted({p for _, p in hr_routes if aa.area_for_path(p) is None})
    assert not missing, missing


def test_every_approve_rule_matches_a_real_route(hr_routes):
    paths = {p for _, p in hr_routes}
    real = {p.replace("{", "").replace("}", "") for p in paths}
    hits = [p for p in real if aa._APPROVE.match(p)]
    for want in ("payroll/finalise", "payouts/batches/bid/approve", "expenses/claims/claim_id/pay-now",
                 "advances/aid/approve", "payroll/holds/hid/release"):
        assert any(h.endswith(want) for h in hits), want


def test_need_levels():
    assert aa.need("GET", "/api/payroll/records") == ("payroll", "view", None)
    assert aa.need("POST", "/api/payroll/run") == ("payroll", "change", None)
    assert aa.need("POST", "/api/payroll/finalise") == ("payroll", "change", "approve")
    assert aa.need("GET", "/api/compliance/ecr.txt") == ("compliance", "view", "download")
    assert aa.need("POST", "/api/report-builder/preview") == ("reports", "view", None)
    assert aa.need("GET", "/api/nowhere") == (None, "view", None)
    assert aa.area_for_path("/api/org/employees/5") == "employees"          # longest prefix wins
    assert aa.area_for_path("/api/org/entities") == "organisation"


def test_a_role_with_one_area_is_refused_everywhere_else(db, hr_routes):
    p = _person(db, "Lina", _role(db, areas={"learning": "view"}))
    allowed = []
    for m, path in hr_routes:
        if m == "HEAD":
            continue
        try:
            D.custom_role_guard(_req(m, path), p, db)
            allowed.append((m, path))
        except HTTPException as e:
            assert e.status_code == 403
    assert allowed and all(aa.area_for_path(x) == "learning" for _, x in allowed)
    assert all(m == "GET" or aa._READ_POST.match(x) for m, x in allowed)
    assert db.query(AuditLog).filter(AuditLog.action == AUTHZ_DENIED).count() > 0


# ── on real routes

def test_view_reads_but_does_not_change(db, client):
    p = _person(db, "Vik", _role(db, areas={"employees": "view", "leave": "view"}))
    assert client.get("/api/employees", headers=auth(p)).status_code == 200
    r = client.post("/api/holidays", json={"date": "2026-12-25", "name": "Xmas"}, headers=auth(p))
    assert r.status_code == 403 and "Leave and holidays" in r.json()["detail"]
    assert client.get("/api/compliance/challans", headers=auth(p)).status_code == 403


def test_change_lets_them_change(db, client):
    p = _person(db, "Chandra", _role(db, areas={"leave": "change"}))
    r = client.post("/api/holidays", json={"date": "2026-12-25", "name": "Xmas"}, headers=auth(p))
    assert r.status_code == 201, r.text


def test_approve_switch(db, client):
    maker = _person(db, "Maker", _role(db, "Payroll maker", areas={"payroll": "change"}))
    r = client.post("/api/payroll/finalise", json={"record_ids": [1]}, headers=auth(maker))
    assert r.status_code == 403 and "approving" in r.json()["detail"]
    checker = _person(db, "Checker", _role(db, "Payroll checker", areas={"payroll": "change"},
                                           switches={"approve": True}))
    assert client.post("/api/payroll/finalise", json={"record_ids": [1]}, headers=auth(checker)).status_code != 403


def test_download_switch(db):
    no = _person(db, "Nodl", _role(db, "No files", areas={"compliance": "view"}))
    yes = _person(db, "Dl", _role(db, "Files", areas={"compliance": "view"}, switches={"download": True}))
    with pytest.raises(HTTPException) as e:
        D.custom_role_guard(_req("GET", "/api/compliance/ecr.txt"), no, db)
    assert "downloading" in e.value.detail
    D.custom_role_guard(_req("GET", "/api/compliance/ecr.txt"), yes, db)


def test_a_changed_role_applies_on_the_next_request(db, client):
    role = _role(db, areas={"employees": "view"})
    p = _person(db, "Next", role)
    assert client.get("/api/employees", headers=auth(p)).status_code == 200
    role.areas = {"leave": "view"}
    db.commit()
    assert client.get("/api/employees", headers=auth(p)).status_code == 403


# ── permissions, 17 C areas, fields

def test_permissions_follow_the_areas(db):
    p = _person(db, "Perm", _role(db, areas={"employees": "view", "payroll": "change"},
                                  switches={"approve": True}))
    perms = P.permissions_for_user(p)
    assert {"employee.read.all", "payroll.compute", "payroll.read.all", "hr.custom", "area.payroll.change",
            "area.employees.view", "switch.approve"} <= perms
    assert not {"employee.write", "leave.approve", "audit.read", "area.employees.change", "hr.full"} & perms
    assert "team.read" in perms                                    # team and self ones stay


def test_custom_never_gives_hr_access(db):
    p = _person(db, "Esc", _role(db, areas={k: "change" for k in aa.AREAS}, switches={"approve": True}))
    assert not P.hr_area_allowed(p, "hr_roles")
    assert P.hr_area_allowed(p, "pay")
    q = _person(db, "Nopay", _role(db, "No pay", areas={"employees": "change"}))
    assert not P.hr_area_allowed(q, "pay") and not P.hr_area_allowed(q, "privacy")


def test_sensitive_fields_follow_the_switches(db):
    ravi = make_employee(db, "Ravi")
    p = _person(db, "Sens", _role(db, areas={"employees": "view"}, switches={"sens_personal": True}))
    assert fs.can_see(db, p, "date_of_birth", ravi.id)
    assert not fs.can_see(db, p, "monthly_salary", ravi.id)
    assert not fs.can_see(db, p, "bank_account", ravi.id) and not fs.can_see(db, p, "pan", ravi.id)
    assert not fs.sees_all(p)
    allf = _person(db, "All", _role(db, "All fields", areas={"employees": "view"},
                                    switches={k: True for k in ("sens_pay", "sens_bank", "sens_tax", "sens_personal")}))
    assert fs.sees_all(allf) and fs.can_see(db, allf, "monthly_salary", ravi.id)


def test_built_in_sub_roles_are_unchanged(db):
    a = make_employee(db, "Asha", role="admin")
    a.hr_role = "assistant"
    db.commit()
    assert P.hr_role_of(a) == "assistant" and "payroll.compute" not in P.permissions_for_user(a)
    D.require_admin(_req("POST", "/api/payroll/finalise"), a, db)      # no custom check for built-ins


# ── managing roles

def test_save_checks(db, full):
    with pytest.raises(HTTPException):
        svc.save(db, full, {"name": "", "areas": {"leave": "view"}})
    with pytest.raises(HTTPException):
        svc.save(db, full, {"name": "Auditor (read only)", "areas": {"leave": "view"}})
    with pytest.raises(HTTPException):
        svc.save(db, full, {"name": "Empty", "areas": {"nope": "change", "leave": "edit"}})
    with pytest.raises(HTTPException):
        svc.save(db, full, {"name": "Payer", "areas": {"payroll": "view"}, "switches": {"approve": True}})
    v = svc.save(db, full, {"name": "  Leave  desk ", "areas": {"leave": "change", "x": "view"},
                            "switches": {"download": True, "bogus": True}})
    assert v["name"] == "Leave desk" and v["areas"] == {"leave": "change"} and v["switches"] == {"download": True}
    with pytest.raises(HTTPException):
        svc.save(db, full, {"name": "leave DESK", "areas": {"leave": "view"}})
    assert db.query(AuditLog).filter(AuditLog.action == "hr_access_role_created").count() == 1


def test_a_role_in_use_cannot_be_deleted(db, full):
    role = _role(db)
    p = _person(db, "User", role)
    with pytest.raises(HTTPException) as e:
        svc.delete(db, full, role.id)
    assert e.value.status_code == 409
    p.hr_role, p.hr_access_role_id = None, None
    db.commit()
    svc.delete(db, full, role.id)
    assert db.get(HRAccessRole, role.id) is None


def test_only_full_group_hr_manages_roles(db, client, full):
    sec = _person(db, "Sec", _role(db, areas={"security": "change"}))
    body = {"name": "New", "areas": {"leave": "view"}}
    assert client.post("/api/hr-access-roles", json=body, headers=auth(sec)).status_code == 403
    assert client.get("/api/hr-access-roles", headers=auth(sec)).status_code == 200
    r = client.post("/api/hr-access-roles", json=body, headers=auth(full))
    assert r.status_code == 201, r.text
    worker = make_employee(db, "Worker")
    assert client.get("/api/hr-access-roles", headers=auth(worker)).status_code == 403


def test_giving_a_role(db, client, full):
    role = _role(db, "Payroll maker", areas={"payroll": "change"})
    ana = make_employee(db, "Ana", role="admin")
    r = client.put(f"/api/employees/{ana.id}", json={"hr_role": f"custom:{role.id}"}, headers=auth(full))
    assert r.status_code == 200, r.text
    assert r.json()["hr_role"] == f"custom:{role.id}" and r.json()["hr_role_label"] == "Payroll maker"
    db.refresh(ana)
    assert ana.hr_access_role_id == role.id and P.hr_role_of(ana) == "custom"
    log = db.query(AuditLog).filter(AuditLog.action == "hr_role_changed").one()
    assert log.details["to"] == "custom:Payroll maker"
    # a custom-role person can't give roles, not even with every area
    boss = _person(db, "Boss", _role(db, "All", areas={k: "change" for k in aa.AREAS}))
    other = make_employee(db, "Other", role="admin")
    assert client.put(f"/api/employees/{other.id}", json={"hr_role": f"custom:{role.id}"},
                      headers=auth(boss)).status_code == 403
    assert client.put(f"/api/employees/{ana.id}", json={"hr_role": "custom:99999"},
                      headers=auth(full)).status_code == 422
    r = client.put(f"/api/employees/{ana.id}", json={"hr_role": "auditor"}, headers=auth(full))
    db.refresh(ana)
    assert r.status_code == 200 and ana.hr_access_role_id is None and P.hr_role_of(ana) == "auditor"


def test_nobody_gives_themselves_a_role(db, client, full):
    role = _role(db)
    r = client.put(f"/api/employees/{full.id}", json={"hr_role": f"custom:{role.id}"}, headers=auth(full))
    assert r.status_code == 400


def test_leaving_hr_drops_the_role(db, client, full):
    p = _person(db, "Gone", _role(db))
    r = client.put(f"/api/employees/{p.id}", json={"role": "employee"}, headers=auth(full))
    assert r.status_code == 200, r.text
    db.refresh(p)
    assert p.hr_access_role_id is None and p.hr_role is None


def test_catalogue_and_options(db, full):
    c = svc.catalogue()
    assert len(c["areas"]) == len(aa.AREAS) == 23                     # 68: cctv; §74: succession; §76: supplies; §80: disclosures
    assert {t["key"] for t in c["templates"]} == {"full", "assistant", "payroll", "auditor"}
    _role(db, "Zed")
    opts = svc.options(db)
    assert opts[-1]["label"] == "Zed" and opts[-1]["value"].startswith("custom:")


# ── K2: routes shared by "my own" and "everyone"

def test_without_the_area_they_see_only_their_own(db, client):
    p = _person(db, "Own", _role(db, areas={"employees": "view"}))
    other = make_employee(db, "Other")
    assert client.get(f"/api/leaves/history/{other.id}", headers=auth(p)).status_code == 403
    assert client.get(f"/api/leaves/history/{p.id}", headers=auth(p)).status_code == 200
    assert client.get(f"/api/employees/{other.id}", headers=auth(p)).status_code == 200      # employees: view
    r = client.put(f"/api/employees/{other.id}", json={"designation": "Boss"}, headers=auth(p))
    assert r.status_code == 403                                                              # no change
    db.refresh(p)
    assert db.execute(text("select role from employees where id=:i"), {"i": p.id}).scalar() == "admin"


def test_with_the_area_they_act_as_hr(db, client):
    p = _person(db, "Lead", _role(db, areas={"leave": "change", "employees": "change"}))
    other = make_employee(db, "Other")
    assert client.get(f"/api/leaves/history/{other.id}", headers=auth(p)).status_code == 200
    r = client.put(f"/api/employees/{other.id}", json={"designation": "Fitter"}, headers=auth(p))
    assert r.status_code == 200, r.text


def test_an_hr_only_route_gives_the_roles_reason(db, client):
    p = _person(db, "Why", _role(db, "Front desk", areas={"employees": "view"}))
    r = client.post("/api/holidays", json={"date": "2026-12-25", "name": "Xmas"}, headers=auth(p))
    assert r.status_code == 403 and "Front desk" in r.json()["detail"]


def test_sign_in_pages_keep_the_hr_role(db, client):
    p = _person(db, "Me", _role(db, areas={"learning": "view"}))
    me = client.get("/api/auth/me", headers=auth(p)).json()
    assert me["role"] == "admin" and "hr.custom" in me["permissions"]


def test_narrowed_stays_after_a_commit_and_is_never_written(db):
    from app.core.dependencies import _NARROWED, narrow_for_role
    p = _person(db, "Commit", _role(db, areas={"learning": "view"}))
    narrow_for_role(_req("GET", "/api/leaves/pending"), p, db)
    assert p.role == "employee"
    db.commit()                                          # expires p; the reload keeps the narrowed role
    assert p.role == "employee"
    assert db.execute(text("select role from employees where id=:i"), {"i": p.id}).scalar() == "admin"
    db.info[_NARROWED].pop(p.id)
    db.expire(p)
    assert p.role == "admin"


def test_a_manager_stays_a_manager(db):
    from app.core.dependencies import narrow_for_role
    p = _person(db, "Mgr", _role(db, areas={"learning": "view"}))
    make_employee(db, "Report", manager=p)
    narrow_for_role(_req("GET", "/api/leaves/pending"), p, db)
    assert p.role == "manager"


def test_report_builder_datasets_follow_the_areas(db):
    from app.services import report_builder as rb
    p = _person(db, "Rep", _role(db, areas={"reports": "view", "leave": "view"}))
    ds = {d.key: d for d in (rb._employees(), rb._leave(), rb._payroll())}
    assert rb.dataset_allowed(p, ds["leave"], team=False) is None
    assert "include payroll" in rb.dataset_allowed(p, ds["payroll"], team=False)
    assert "HR role" in rb.dataset_allowed(p, ds["employees"], team=False)


def test_report_export_needs_the_download_switch():
    assert aa.need("POST", "/api/report-builder/run") == ("reports", "view", "download")
    assert aa.need("POST", "/api/report-builder/preview") == ("reports", "view", None)


def test_the_inbox_shows_only_their_areas(db):
    from app.services import inbox
    p = _person(db, "Box", _role(db, areas={"payroll": "view"}))
    items = [{"kind": "leave", "employee": {"id": 999}}, {"kind": "payroll_draft"}, {"kind": "course_due"}]
    kinds = [i["kind"] for i in inbox._for_custom_role(db, p, items)]
    assert kinds == ["payroll_draft", "course_due"]
    rep = make_employee(db, "Rep", manager=p)
    kinds = [i["kind"] for i in inbox._for_custom_role(db, p, [{"kind": "leave", "employee": {"id": rep.id}}])]
    assert kinds == ["leave"]
