"""Roadmap 53: the company profile (the root's setup checklist) and what it hides.

    pytest tests/test_company_profile_53.py -v
"""
import pytest

from app.models.audit_log import AuditLog
from app.services import company_kind, company_profile as cp
from test_company_kind_50e import company, env, fresh, person, plan_of, site  # noqa: F401  (fixtures)
from test_punches import db  # noqa: F401

pytestmark = pytest.mark.unit


def test_every_preset_is_a_whole_profile_and_all_hides_nothing():
    for key in cp.PRESETS:
        p = cp.preset_profile(key)
        assert set(cp.KEYS) <= set(p) and p["preset"] == key and "en" in p["languages"]
    assert cp.derive(cp.preset_profile("all")) == []
    small = cp.derive(cp.preset_profile("small_office"))
    assert {"factory", "cameras", "hiring", "insights", "orgchart", "shifts"} <= set(small)
    assert "payroll" not in small and "expenses" not in small
    factory = cp.derive(cp.preset_profile("factory_in"))
    assert not {"factory", "cameras", "contract", "shifts", "gate", "tax_in"} & set(factory)
    assert "tax_in" in cp.derive(cp.preset_profile("gulf"), "AE")           # India's income tax is India's


def test_clean_keeps_only_known_answers():
    p = cp.clean({"preset": "it", "size": "huge", "languages": ["hi", "zz", "hi"], "language": "ta",
                  "people": ["hiring", "spaceships"], "overtime": 1, "states": ["MH"], "secret": "x"}, "AE")
    assert p["size"] == "s" and p["languages"] == ["en", "hi"] and p["language"] == "en"
    assert p["people"] == ["hiring"] and p["overtime"] is True and p["states"] == [] and "secret" not in p
    assert cp.clean(None)["preset"] == "all" and cp.clean({"preset": "nope"})["preset"] == "all"
    assert cp.clean({"states": ["MH", "XX"]}, "IN")["states"] == ["MH"]


def test_the_root_fills_the_checklist_and_the_menu_follows(db, env):  # noqa: F811
    c = env["c"]
    co = company(db, "Pune Plant Pvt Ltd", default=True)
    worker = person(db, "Ravi", site(db, co, "Pune"))
    assert plan_of(env, worker)["company_off"] == ["cctv", "supplies"]              # not set up: everything but opt-in (68)
    cat = c.get("/api/system/profile-catalog").json()
    assert [p["key"] for p in cat["presets"]][0] == "small_office" and len(cat["questions"]) == len(cp.KEYS)
    assert {"code": "MH", "name": "Maharashtra"} in cat["states"] and len(cat["languages"]) == 10

    profile = {**cp.preset_profile("small_office"), "languages": ["en", "hi", "mr"]}
    pre = c.post(f"/api/system/companies/{co.id}/profile/preview", json={"profile": profile}).json()
    assert pre["pages"]["hr"] > pre["pages"]["manager"] > pre["pages"]["employee"] > 5
    assert "hiring" in pre["modules_off"] and {"key": "hiring", "label": "Hiring"} in pre["hidden"]
    assert not db.get(type(co), co.id).rules                            # a preview saves nothing

    r = c.put(f"/api/system/companies/{co.id}/profile", json={"profile": profile, "on": ["hiring"], "off": ["ai"]})
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["setup_done"] and out["kind"] == "office" and out["on"] == ["hiring"] and out["off"] == ["ai"]
    assert "hiring" not in out["modules_off"] and "ai" in out["modules_off"]
    plan = plan_of(env, worker)
    assert plan["company_off"] == out["modules_off"] and plan["languages"] == ["en", "hi", "mr"]
    row = next(x for x in c.get("/api/system/companies").json() if x["id"] == co.id)
    assert row["setup_done"] and row["profile_preset"] == "small_office"
    log = db.query(AuditLog).filter(AuditLog.action == "company_setup_saved").one()
    assert log.details["after"]["profile"]["preset"] == "small_office" and log.details["before"]["profile"] is None

    # nothing is deleted: back to All Features shows everything again
    c.put(f"/api/system/companies/{co.id}/profile", json={"profile": {"preset": "all"}})
    assert plan_of(env, worker)["company_off"] == ["cctv", "supplies"] and "languages" not in plan_of(env, worker)  # opt-in stays off


def test_only_the_root_and_only_a_real_company(db, env):  # noqa: F811
    from app.core.dependencies import get_current_user
    from app.services import system_root
    c = env["c"]
    assert c.get("/api/system/companies/999/profile").status_code == 404
    assert c.put("/api/system/companies/999/profile", json={"profile": {}}).status_code == 404
    env["api"].dependency_overrides.pop(system_root.current)
    env["who"]["user"] = person(db, "Hr Asha", role="admin")
    assert env["api"].dependency_overrides[get_current_user]() is not None
    co = company(db, "Other Co")
    assert c.put(f"/api/system/companies/{co.id}/profile", json={"profile": {}}).status_code in (401, 403)
    assert c.get("/api/system/profile-catalog").status_code in (401, 403)


def test_hr_sees_every_language_and_unknown_modules_are_dropped(db, env):  # noqa: F811
    co = company(db, "Gulf Co", default=True)
    cp.apply(co, {"preset": "gulf"}, on=["warp-drive"], off=["bogus", "feed"])
    db.commit()
    assert co.rules["profile_on"] == [] and co.rules["profile_off"] == ["feed"]
    hr = person(db, "Hr Lina", role="admin")
    assert "languages" not in plan_of(env, hr)
    assert company_kind.check_modules(["feed", "tax_in"]) == ["feed", "tax_in"]


def test_new_people_get_the_setup_language():
    class E:
        rules = {"profile": {"language": "hi"}}
    assert cp.language_for_new(E) == "hi"
    E.rules = {"profile": {"language": "en"}}
    assert cp.language_for_new(E) is None and cp.language_for_new(None) is None
    E.rules = {"profile": {"language": "xx"}}
    assert cp.language_for_new(E) is None


def test_a_new_pay_answer_sets_the_salary_mode_once():
    class E:
        country, rules = "IN", {}
    cp.apply(E, cp.preset_profile("it"))
    assert E.rules["pay_mode"] == "fixed"
    E.rules = {**E.rules, "pay_mode": "attendance"}                 # changed later in Edit Company
    cp.apply(E, cp.preset_profile("it"))
    assert E.rules["pay_mode"] == "attendance"
    cp.apply(E, {**cp.preset_profile("it"), "pay": "daily"})
    assert E.rules["pay_mode"] == "attendance"
