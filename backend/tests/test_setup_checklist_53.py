"""Roadmap 53 S3: the HR first-run checklist follows the company's setup and its data.

    pytest tests/test_setup_checklist_53.py -v
"""
from datetime import date

import pytest

from app.models.audit_log import AuditLog
from app.models.holiday import Holiday
from app.routers import setup_checklist
from app.services import company_profile as cp
from test_company_kind_50e import company, env, fresh, person, site  # noqa: F401  (fixtures)
from test_punches import db  # noqa: F401

pytestmark = pytest.mark.unit


def _as(env, user):
    if not getattr(env["api"], "_s3", False):
        env["api"].include_router(setup_checklist.router, prefix="/api")
        env["api"]._s3 = True
    env["who"]["user"] = user
    return env["c"]


def test_the_list_follows_the_setup_and_the_data(db, env):  # noqa: F811
    co = company(db, "Pune Plant Pvt Ltd", default=True)
    pune = site(db, co, "Pune")
    hr = person(db, "Asha", pune, role="admin")
    c = _as(env, hr)

    out = c.get("/api/setup-checklist").json()
    keys = [i["key"] for i in out["items"]]
    assert keys == ["sites", "departments", "holidays", "leave_types", "shifts", "managers", "people",
                    "salary", "statutory", "cameras"]                    # not set up: every item
    assert out["company"]["name"] == "Pune Plant Pvt Ltd" and not out["hidden"] and out["done"] < out["total"]

    c2 = env["c"]                                                       # the root picks a small office
    env["who"]["user"] = hr
    cp.apply(co, {**cp.preset_profile("small_office"), "approvals": "none", "pay": "none"})
    db.commit()
    keys = [i["key"] for i in c2.get("/api/setup-checklist").json()["items"]]
    assert "cameras" not in keys and "salary" not in keys and "managers" not in keys and "shifts" not in keys

    db.add(Holiday(date=date(date.today().year, 1, 26), name="Republic Day"))
    person(db, "Ravi", pune)
    db.commit()
    env["who"]["user"] = hr
    items = {i["key"]: i for i in c2.get("/api/setup-checklist").json()["items"]}
    assert items["holidays"]["done"] and items["holidays"]["count"] == 1 and items["people"]["done"]
    assert not items["sites"]["done"]                                   # no address / punch area yet
    assert items["leave_types"]["manual"] and not items["leave_types"]["done"]


def test_hr_marks_and_hides_and_it_is_audited(db, env):  # noqa: F811
    co = company(db, "Nexora IT", default=True)
    hr = person(db, "Meera", site(db, co, "Noida"), role="admin")
    c = _as(env, hr)
    r = c.post("/api/setup-checklist/mark", json={"key": "leave_types", "done": True})
    assert r.status_code == 200, r.text
    lt = next(i for i in r.json()["items"] if i["key"] == "leave_types")
    assert lt["done"] and lt["marked"]
    env["who"]["user"] = hr
    lt = next(i for i in c.post("/api/setup-checklist/mark", json={"key": "leave_types", "done": False}).json()["items"]
              if i["key"] == "leave_types")
    assert not lt["done"]
    env["who"]["user"] = hr
    assert c.post("/api/setup-checklist/hide", json={"hidden": True}).json()["hidden"]
    env["who"]["user"] = hr
    assert c.post("/api/setup-checklist/mark", json={"key": "nope", "done": True}).status_code == 422
    assert {a.action for a in db.query(AuditLog).all()} >= {"setup_checklist_marked", "setup_checklist_hidden"}


def test_only_hr(db, env):  # noqa: F811
    co = company(db, "Shreeji", default=True)
    c = _as(env, person(db, "Worker", site(db, co, "Surat")))
    assert c.get("/api/setup-checklist").status_code == 403


def test_people_with_no_site_count_for_the_default_company(db):  # noqa: F811
    from app.services import company_firstrun as fr
    co = company(db, "Dataviv", default=True)
    site(db, co, "Delhi HQ")
    person(db, "Asha", role="admin")
    person(db, "Ravi")                                       # no site, as on an install that never set one
    items = {i["key"]: i for i in fr.view(db, co)["items"]}
    assert items["people"]["count"] == 1 and items["people"]["done"]
