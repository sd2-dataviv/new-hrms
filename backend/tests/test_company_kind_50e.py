"""Roadmap 50 E: the kind of company (factory, office, IT, all) and the feature modules it switches off.

The presets; an old company is "all" with nothing off; the menu's list (an employee: their company's; HR: off in
every company they cover); only the system root changes it; the API refuses a module off in every active company.

    pytest tests/test_company_kind_50e.py -v
"""
from datetime import datetime

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from app.core import database
from app.core.config import settings
from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.core.plan_gate import PlanGateMiddleware
from app.models.audit_log import AuditLog
from app.models.location import Location
from app.models.org import HRScope, LegalEntity
from app.models.system_user import SystemUser
from app.routers import org as org_router
from app.services import ai_model, cloud_plan, company_kind, org_scope, system_root
from test_punches import db, make_employee  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit
OFFICE_OFF = ["factory", "cameras", "contract", "manpower"]
IT_OFF = ["factory", "cameras", "contract", "manpower", "gate", "field"]
FACTORY_OFF = ["timesheets", "goals", "interns"]
OPT = list(company_kind.OPT_IN)                     # 68: opt-in modules, off until switched on


def now_off(*lists):
    """What is off now: the lists plus the opt-in modules nobody switched on."""
    return company_kind.ordered(set(OPT).union(*lists))


@pytest.fixture(autouse=True)
def fresh(db, monkeypatch):  # noqa: F811
    cloud_plan.forget()
    company_kind.forget()
    monkeypatch.setattr(database, "SessionLocal", sessionmaker(bind=db.get_bind()))   # the gate's own session
    monkeypatch.setattr(settings, "SYSTEM_ALLOW_IPS", "")
    yield
    cloud_plan.forget()
    company_kind.forget()


def company(db, name, kind=None, off=None, default=False, active=True) -> LegalEntity:  # noqa: F811
    rules = {} if kind is None else {"kind": kind, "modules_off": list(company_kind.PRESETS[kind] if off is None else off)}
    e = LegalEntity(name=name, country="IN", currency="INR", timezone="Asia/Kolkata", weekend_days=[6],
                    payroll_pack="india", registration={}, rules=rules, is_default=default, is_active=active)
    db.add(e)
    db.commit()
    return e


def site(db, ent, name) -> Location:  # noqa: F811
    loc = Location(name=name, timezone="Asia/Kolkata", is_active=True, is_default=False, entity_id=ent.id)
    db.add(loc)
    db.commit()
    return loc


def person(db, name, loc=None, role="employee"):  # noqa: F811
    db.info.pop(org_scope.SCOPE_KEY, None)                # the last HR request's scope
    emp = make_employee(db, name, role=role)
    emp.location_id = loc.id if loc is not None else None
    db.commit()
    return emp


def hr_for(db, name, *ents):  # noqa: F811
    hr = person(db, name, role="admin")
    for e in ents:
        db.add(HRScope(employee_id=hr.id, entity_id=e.id))
    db.commit()
    return hr


@pytest.fixture
def env(db):  # noqa: F811
    from app.routers import cloud, system
    root = SystemUser(name="Root", email="root@example.test", hashed_password="x", is_active=True,
                      created_at=datetime.utcnow())
    db.add(root)
    db.commit()
    who = {"user": None}

    def signed_in():
        org_scope.apply(db, who["user"])                  # as get_current_user does
        return who["user"]

    def the_root():
        db.info.pop(org_scope.SCOPE_KEY, None)
        return root

    api = FastAPI()
    api.add_middleware(PlanGateMiddleware)
    for r in (org_router.router, cloud.router, system.router):
        api.include_router(r, prefix="/api")
    for path in ("/api/timesheets/mine", "/api/face/checkin", "/api/auth/me", "/api/okrs", "/api/agencies"):
        api.add_api_route(path, lambda: {"ok": True}, methods=["GET", "POST"])
    api.dependency_overrides[get_db] = lambda: db
    api.dependency_overrides[get_current_user] = signed_in
    api.dependency_overrides[system_root.current] = the_root
    return {"c": TestClient(api), "who": who, "root": root, "api": api}


def plan_of(env, user):
    env["who"]["user"] = user
    r = env["c"].get("/api/plan")
    assert r.status_code == 200, r.text
    return r.json()


# ─────────────────────────────────────────────────────────────── the list and the presets

def test_presets_and_the_catalog(env):
    assert company_kind.PRESETS == {"factory": ("timesheets", "goals", "interns"),
                                    "office": ("factory", "cameras", "contract", "manpower"),
                                    "it": ("factory", "cameras", "contract", "manpower", "gate", "field"),
                                    "firm": ("factory", "cameras", "contract", "manpower", "gate", "field", "shifts"),
                                    "retail": ("factory", "contract", "manpower", "timesheets", "goals", "interns"),
                                    "construction": ("factory", "timesheets", "goals"),
                                    "all": ()}
    r = env["c"].get("/api/system/company-kinds")
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["kinds"] == [
        {"key": "factory", "label": "Factory", "description": "Plant, workshop, warehouse"},
        {"key": "office", "label": "Office", "description": "Trading, services, sales"},
        {"key": "it", "label": "IT & Software", "description": "Projects and teams"},
        {"key": "firm", "label": "Firm", "description": "CA, law, consultancy"},
        {"key": "retail", "label": "Retail & Shops", "description": "Shops and outlets"},
        {"key": "construction", "label": "Construction & Sites", "description": "Project sites and field crews"},
        {"key": "all", "label": "All Features", "description": "Everything, as today"}]
    assert [m["key"] for m in out["modules"]][:12] == ["factory", "cameras", "contract", "manpower", "gate", "field",
                                                       "timesheets", "goals", "interns", "hiring", "learning", "ai"]
    assert len(out["modules"]) == 29                                     # 53: 16 more, menu only; 68: cctv
    assert {m["key"]: m["label"] for m in out["modules"]}["cameras"] == "Face & CCTV Attendance"
    assert {k: out["presets"][k] for k in ("factory", "office", "it", "all")} == {
        "factory": FACTORY_OFF, "office": OFFICE_OFF, "it": IT_OFF, "all": []}
    assert {k: out["pay_mode"][k] for k in ("factory", "office", "it")} == {"factory": "attendance", "office": "fixed",
                                                                              "it": "fixed"}
    # the cloud's prefixes are reused, not copied; cameras has none
    for m in ("hiring", "learning", "gate", "field", "ai"):
        assert company_kind.PREFIXES[m][:len(cloud_plan.MODULES[m])] == cloud_plan.MODULES[m]
    assert company_kind.PREFIXES["cameras"] == ()
    assert set(cloud_plan.MODULES) == {"payroll", "hiring", "learning", "gate", "field", "ai"}   # left as it was


def test_the_catalog_is_for_the_root_only(env):
    env["api"].dependency_overrides.pop(system_root.current)
    assert env["c"].get("/api/system/company-kinds").status_code == 401


def test_an_existing_company_is_all_features_with_nothing_off(db, env):  # noqa: F811
    old = company(db, "Old Co", default=True)
    assert company_kind.kind_of(old) == "all" and company_kind.off_of(old) == OPT
    view = org_router._entity_view(old)
    assert view["kind"] == "all" and view["modules_off"] == OPT
    assert company_kind.off_of(LegalEntity(rules={"kind": "office"})) == now_off(OFFICE_OFF)     # a kind alone: its preset
    assert company_kind.off_of(LegalEntity(rules={"kind": "nonsense"})) == OPT
    assert plan_of(env, person(db, "Pat"))["company_off"] == OPT
    assert company_kind.off_everywhere(db) == frozenset(OPT)


# ─────────────────────────────────────────────────────────────── who sees what (GET /api/plan)

def test_an_employee_sees_their_own_companys_list(db, env):  # noqa: F811
    office = company(db, "Shreeji Trading", "office", default=True)
    plant = company(db, "Shreeji Plant", "factory")
    tech = company(db, "Nexora IT", "it")
    assert plan_of(env, person(db, "Ravi", site(db, plant, "Pune Plant")))["company_off"] == now_off(FACTORY_OFF)
    assert plan_of(env, person(db, "Asha", site(db, tech, "Nexora Office")))["company_off"] == now_off(IT_OFF)
    mgr = person(db, "Meena", site(db, tech, "Nexora Annex"), role="manager")
    assert plan_of(env, mgr)["company_off"] == now_off(IT_OFF)
    no_site = person(db, "Kiran")                         # no site: the default company's
    assert plan_of(env, no_site)["company_off"] == now_off(OFFICE_OFF)
    assert office.is_default


def test_hr_over_a_factory_and_an_it_company_sees_both(db, env):  # noqa: F811
    company(db, "Head Co", default=True)
    plant = company(db, "Shreeji Plant", "factory")
    tech = company(db, "Nexora IT", "it")
    office = company(db, "Shreeji Trading", "office")
    gone = company(db, "Closed Co", "office", off=["ai"], active=False)
    assert plan_of(env, hr_for(db, "Hema", plant, tech))["company_off"] == OPT       # nothing else is off in both
    assert plan_of(env, hr_for(db, "Ishaan", tech))["company_off"] == now_off(IT_OFF)
    assert plan_of(env, hr_for(db, "Om", office, tech))["company_off"] == now_off(OFFICE_OFF)
    assert plan_of(env, hr_for(db, "Gita", tech, gone))["company_off"] == now_off(IT_OFF)     # an inactive one doesn't count


def test_group_hr_sees_what_is_off_in_every_active_company(db, env):  # noqa: F811
    company(db, "Nexora IT", "it", default=True)
    company(db, "Shreeji Trading", "office")
    company(db, "Old Plant", "factory", active=False)
    group = person(db, "Grace", role="admin")
    assert org_scope.is_group_hr(db, group)
    assert plan_of(env, group)["company_off"] == now_off(OFFICE_OFF)
    assert company_kind.off_everywhere(db) == frozenset(now_off(OFFICE_OFF))


def test_the_cloud_plans_modules_off_stays_apart(db, env):  # noqa: F811
    company(db, "Nexora IT", "it", default=True)
    cloud_plan.set_plan(db, {"plan": "starter", "modules": {"payroll": False}})
    out = plan_of(env, person(db, "Asha"))
    assert out["cloud"] is True and out["modules_off"] == ["payroll"]
    assert out["company_off"] == now_off(IT_OFF)
    cloud_plan.set_plan(db, None)
    assert plan_of(env, person(db, "Bina")) == {"cloud": False, "company_off": now_off(IT_OFF)}


# ─────────────────────────────────────────────────────────────── the system root sets it

def test_root_adds_a_company_with_a_kind(db, env):  # noqa: F811
    c = env["c"]
    r = c.post("/api/system/companies", json={"name": "Nexora IT", "country": "IN", "kind": "it"})
    assert r.status_code == 201, r.text
    assert r.json()["kind"] == "it" and r.json()["modules_off"] == now_off(IT_OFF)
    e = db.get(LegalEntity, r.json()["id"])
    assert e.rules["kind"] == "it" and e.rules["modules_off"] == IT_OFF and e.rules["go_live"]
    r = c.post("/api/system/companies", json={"name": "Shreeji Plant", "country": "IN", "kind": "factory",
                                              "modules_off": ["ai", "goals", "ai"], "pay_mode": "attendance"})
    assert r.status_code == 201 and r.json()["kind"] == "factory" and r.json()["modules_off"] == ["goals", "ai"]
    assert r.json()["pay_mode"] == "attendance"
    r = c.post("/api/system/companies", json={"name": "Plain Co", "country": "AE"})
    assert r.status_code == 201 and r.json()["kind"] == "all" and r.json()["modules_off"] == OPT
    assert db.get(LegalEntity, r.json()["id"]).rules["kind"] == "all"
    listed = {x["name"]: x for x in c.get("/api/system/companies").json()}
    assert listed["Nexora IT"]["kind"] == "it" and listed["Shreeji Plant"]["modules_off"] == ["goals", "ai"]
    log = db.query(AuditLog).filter_by(action="entity_created").order_by(AuditLog.id).first()
    assert log.details["kind"] == "it" and log.details["modules_off"] == now_off(IT_OFF)
    assert log.system_user_id == env["root"].id


def test_root_refuses_an_unknown_module_or_kind(env):
    c = env["c"]
    r = c.post("/api/system/companies", json={"name": "Bad Co", "country": "IN", "modules_off": ["gate", "warp"]})
    assert r.status_code == 422
    err = r.json()["detail"][0]
    assert err["loc"] == ["body", "modules_off"] and "Unknown module warp" in err["msg"]
    r = c.post("/api/system/companies", json={"name": "Bad Co", "country": "IN", "kind": "shipyard"})
    assert r.status_code == 422 and r.json()["detail"][0]["loc"] == ["body", "kind"]


def test_root_edits_the_kind_and_single_modules(db, env):  # noqa: F811
    c = env["c"]
    e = company(db, "Nexora IT", default=True)
    e.rules = {"pay_mode": "fixed"}
    db.commit()
    r = c.put(f"/api/system/companies/{e.id}", json={"kind": "office"})
    assert r.status_code == 200, r.text
    assert r.json()["kind"] == "office" and r.json()["modules_off"] == now_off(OFFICE_OFF) and r.json()["pay_mode"] == "fixed"
    r = c.put(f"/api/system/companies/{e.id}", json={"modules_off": ["cameras", "ai"]})
    assert r.json()["kind"] == "office" and r.json()["modules_off"] == ["cameras", "ai"]
    r = c.put(f"/api/system/companies/{e.id}", json={"kind": "it", "modules_off": []})
    assert r.json()["kind"] == "it" and r.json()["modules_off"] == []
    r = c.put(f"/api/system/companies/{e.id}", json={"modules_off": ["nope"]})
    assert r.status_code == 422 and "Unknown module nope" in r.json()["detail"][0]["msg"]
    r = c.put(f"/api/system/companies/{e.id}", json={"name": "Nexora Labs"})      # other fields keep the kind
    assert r.json()["kind"] == "it" and r.json()["modules_off"] == []
    logs = db.query(AuditLog).filter_by(action="entity_updated").order_by(AuditLog.id).all()
    assert logs[0].details["kind"] == "office" and logs[0].details["modules_off"] == str(OFFICE_OFF)
    assert "kind" not in logs[1].details and logs[1].details["modules_off"] == str(["cameras", "ai"])


# ─────────────────────────────────────────────────────────────── HR sees it, never sets it

def test_hr_cannot_set_the_kind(db, env):  # noqa: F811
    c = env["c"]
    e = company(db, "Nexora IT", "it", default=True)
    env["who"]["user"] = person(db, "Grace", role="admin")           # Group HR
    r = c.post("/api/org/entities", json={"name": "New Co", "country": "IN", "kind": "all"})
    assert r.status_code == 403 and r.json()["detail"] == company_kind.ONLY_ROOT
    r = c.post("/api/org/entities", json={"name": "New Co", "country": "IN", "modules_off": []})
    assert r.status_code == 403
    for body in ({"kind": "all"}, {"modules_off": []}, {"kind": None}):
        r = c.put(f"/api/org/entities/{e.id}", json=body)
        assert r.status_code == 403 and "Only the system admin" in r.json()["detail"]
    own = hr_for(db, "Hema", e)                                     # a company's own Full HR Admin
    env["who"]["user"] = own
    assert c.put(f"/api/org/entities/{e.id}", json={"modules_off": ["ai"]}).status_code == 403
    r = c.put(f"/api/org/entities/{e.id}", json={"rules": {"kind": "all", "modules_off": []}, "pay_mode": "fixed"})
    assert r.status_code == 200, r.text                            # sent in rules: skipped, never set
    db.refresh(e)
    assert e.rules["kind"] == "it" and e.rules["modules_off"] == IT_OFF and e.rules["pay_mode"] == "fixed"
    r = c.post("/api/org/entities", json={"name": "Plain Co", "country": "IN"})
    assert r.status_code == 403                                     # only Group HR adds companies (as before)
    env["who"]["user"] = person(db, "Gopal", role="admin")
    r = c.post("/api/org/entities", json={"name": "Plain Co", "country": "IN"})
    assert r.status_code == 201 and r.json()["kind"] == "all" and r.json()["modules_off"] == OPT


def test_hr_sees_the_kind_and_rules_hide_its_keys(db, env):  # noqa: F811
    e = company(db, "Nexora IT", "it", default=True)
    env["who"]["user"] = person(db, "Grace", role="admin")
    r = env["c"].get("/api/org/entities")
    assert r.status_code == 200, r.text
    view = next(x for x in r.json() if x["id"] == e.id)
    assert view["kind"] == "it" and view["modules_off"] == now_off(IT_OFF)
    assert "kind" not in view["rules"] and "modules_off" not in view["rules"] and "pay_mode" not in view["rules"]
    assert org_router.EntityUpdate(rules={"kind": "all", "modules_off": ["x"]}).rules == {}


# ─────────────────────────────────────────────────────────────── the API gate

def test_the_gate_refuses_a_module_off_in_every_company(db, env):  # noqa: F811
    c = env["c"]
    plant = company(db, "Shreeji Plant", "factory", default=True)
    company(db, "Shreeji Forge", "factory")
    company(db, "Closed IT", "it", active=False)                     # inactive: does not count
    env["who"]["user"] = person(db, "Ravi")
    r = c.get("/api/timesheets/mine")
    assert r.status_code == 403 and r.headers["content-type"] == "application/problem+json"
    assert r.json() == {"type": "/errors/module_off_company", "title": "Switched Off", "status": 403,
                        "code": "module_off_company", "instance": "/api/timesheets/mine",
                        "detail": "Project Timesheets is switched off for every company. "
                                  "The system admin can switch it on in the System Console."}
    assert c.post("/api/okrs").status_code == 403                    # Goals & Check-ins
    assert c.get("/api/agencies").status_code == 200                 # Contract Labour is on
    assert c.get("/api/plan").json()["company_off"] == now_off(FACTORY_OFF)
    # one company switches it on: allowed at once (the root's change clears the cache)
    r = c.put(f"/api/system/companies/{plant.id}", json={"modules_off": ["goals", "interns"]})
    assert r.status_code == 200, r.text
    assert c.get("/api/timesheets/mine").status_code == 200
    assert c.post("/api/okrs").status_code == 403


def test_the_gate_never_refuses_capture_sign_in_or_the_console(db, env):  # noqa: F811
    c = env["c"]
    every = list(company_kind.MODULES)
    company(db, "Nothing Co", "it", off=every, default=True)
    company(db, "Nothing Two", "office", off=every)
    assert company_kind.off_everywhere(db) == frozenset(every)
    env["who"]["user"] = person(db, "Ravi")
    assert c.post("/api/face/checkin").status_code == 200            # face punches and capture
    assert c.get("/api/auth/me").status_code == 200
    assert c.get("/api/system/companies").status_code == 200
    assert c.get("/api/plan").status_code == 200
    assert c.get("/api/timesheets/mine").status_code == 403
    for path in ("/api/face/checkin", "/api/iclock/cdata", "/api/kiosk/punch", "/api/attendance/detected",
                 "/api/auth/login", "/api/system/companies", "/api/plan", "/api/cloud/plan"):
        assert company_kind.module_of(path) is None and company_kind.gate(path) is None
    assert company_kind.module_of("/api/recruit/vacancies") == "hiring"
    assert company_kind.module_of("/api/contract-labour/wages/x") == "contract"
    assert company_kind.module_of("/mcp") == "ai"


def test_the_off_everywhere_list_is_cached_and_cleared_on_a_change(db, env):  # noqa: F811
    a = company(db, "Nexora IT", "it", default=True)
    b = company(db, "Nexora Two", "it")
    assert company_kind.off_everywhere(db) == frozenset(now_off(IT_OFF))
    b.rules = {"kind": "all", "modules_off": []}                     # behind the API's back: still cached
    db.commit()
    assert company_kind.off_everywhere(db) == frozenset(now_off(IT_OFF))
    company_kind.forget()
    assert company_kind.off_everywhere(db) == frozenset(OPT)
    r = env["c"].put(f"/api/system/companies/{b.id}", json={"kind": "it"})
    assert r.status_code == 200
    assert company_kind._cache["at"] == 0.0                          # cleared by the root's change
    assert company_kind.off_everywhere(db) == frozenset(now_off(IT_OFF))
    env["who"]["user"] = person(db, "Grace", role="admin")           # HR switching a company off clears it too
    assert env["c"].put(f"/api/org/entities/{a.id}", json={"is_active": False}).status_code == 400   # default
    assert env["c"].put(f"/api/org/entities/{b.id}", json={"is_active": False}).status_code == 200
    assert company_kind._cache["at"] == 0.0


def test_ai_off_in_every_company_turns_the_ai_off(db):  # noqa: F811
    a = company(db, "Nexora IT", "it", off=["ai"], default=True)
    company(db, "Shreeji Plant", "factory", off=["ai", "goals"])
    assert cloud_plan.check_ai(db) == ("AI is switched off for every company. "
                                       "The system admin can switch it on in the System Console.")
    with pytest.raises(ai_model.AIUnavailable):
        ai_model.choose(db)
    a.rules = {"kind": "it", "modules_off": []}
    db.commit()
    company_kind.forget()
    assert cloud_plan.check_ai(db) is None
