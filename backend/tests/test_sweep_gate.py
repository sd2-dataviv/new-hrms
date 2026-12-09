"""QA sweep (gate and agencies): bad ids are 422s not 500s, the report's year, visitor fields, invites (own site,
language, daily cap), one asset on one open pass, the return date, the records' total and the late filter, agency
names, and the agency month summary with the staff who left.

    pytest tests/test_sweep_gate.py -v
"""
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.models.agency import Agency
from app.models.asset import Asset, AssetCategory
from app.models.attendance import AttendanceLog
from app.models.location import Location
from app.models.messaging import MessageLog
from app.routers import agencies as A
from app.routers import gate as gate_router
from app.services import gate, location_service, messaging
from test_punches import clock, db, make_employee, office  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit


@pytest.fixture
def people(db, clock, tmp_path, monkeypatch):
    monkeypatch.setattr(gate, "FILES_DIR", str(tmp_path / "gate"))
    clock(datetime(2026, 12, 2, 11, 0))
    boss = make_employee(db, "Boss", role="manager")
    ravi = make_employee(db, "Ravi", manager=boss)
    guard = make_employee(db, "Guard")
    hr = make_employee(db, "Hr", role="admin")
    site = office(db)
    other = Location(name="Far Plant", timezone="Asia/Kolkata", is_active=True)
    db.add(other)
    for e in (boss, ravi, guard, hr):
        e.location_id = site.id
    guard.gate_location_id = site.id
    db.commit()
    return {"boss": boss, "ravi": ravi, "guard": guard, "hr": hr, "site": site, "other": other}


def err(fn, *a, **kw):
    with pytest.raises(HTTPException) as e:
        fn(*a, **kw)
    return e.value


def field(e: HTTPException) -> str:
    return str(e.detail[0]["loc"][-1]).split(".")[-1] if isinstance(e.detail, list) else ""


def client(db, who):
    api = FastAPI()
    api.include_router(gate_router.router, prefix="/api")
    api.dependency_overrides[get_db] = lambda: db
    api.dependency_overrides[get_current_user] = lambda: who["u"]
    return TestClient(api)


def drill(db, tag="AST-1"):
    cat = db.query(AssetCategory).first() or AssetCategory(name="Tools", prefix="TL")
    db.add(cat)
    db.flush()
    a = Asset(tag=tag, name="Drill", category_id=cat.id, status="in_stock")
    db.add(a)
    db.commit()
    return a


def returnable(db, user, *items, back="2026-12-09"):
    return gate.create_material(db, user, {"kind": "returnable", "purpose": "Repair work", "expected_back": back,
                                           "items": list(items) or [{"description": "Motor", "qty": 1}]})


# ─────────────────────────────────────────────── QA-07 / QA-08: 422, never 500

def test_material_back_with_a_bad_item_id_is_a_422(db, people):
    hr, guard = people["hr"], people["guard"]
    mp = returnable(db, hr)
    gate.material_out(db, guard, mp)
    for bad in ({"abc": 1}, {"": 1}, {"-1": 1}, {"99999": 1}):
        e = err(gate.material_back, db, guard, mp, bad)
        assert e.status_code == 422 and field(e) == "items"
    assert err(gate.material_back, db, guard, mp, {str(mp.items[0].id): float("nan")}).status_code == 422
    gate.material_back(db, guard, mp, {str(mp.items[0].id): 1})
    assert mp.status == "back"


def test_bad_asset_id_or_quantity_is_a_422(db, people):
    hr = people["hr"]
    for bad in ("x", "1.5", True, -3):
        e = err(returnable, db, hr, {"description": "Drill", "asset_id": bad})
        assert e.status_code == 422 and field(e) == "asset_id", bad
    for qty in (float("nan"), float("inf"), 0, 2_000_000):
        e = err(returnable, db, hr, {"description": "Motor", "qty": qty})
        assert e.status_code == 422 and field(e) == "qty", qty


def test_month_report_year_out_of_range_is_a_422(db, people):
    assert err(gate.month_report, db, 0, 1).status_code == 422
    assert err(gate.month_report, db, 10000, 1).status_code == 422
    who = {"u": people["hr"]}
    c = client(db, who)
    for q in ({"year": 0, "month": 1}, {"year": 10000, "month": 1}, {"year": 2026, "month": 13}, {"year": 2026, "month": 0}):
        assert c.get("/api/gate/report", params=q).status_code == 422, q
    assert c.get("/api/gate/report", params={"year": 2026, "month": 12}).status_code == 200


# ─────────────────────────────────────────────── QA-25 / QA-38: visitor fields

def test_visitor_people_outside_1_to_50_is_refused(db, people):
    guard, boss, site = people["guard"], people["boss"], people["site"]
    for n in (0, -5, 51, 999, "2.5", 2.5, "many"):
        e = err(gate.register_visitor, db, guard, site.id, {"name": "Amit", "host_id": boss.id, "people": n})
        assert e.status_code == 422 and field(e) == "people", n
    assert gate.register_visitor(db, guard, site.id, {"name": "Amit", "host_id": boss.id, "people": 50}).people == 50
    assert gate.register_visitor(db, guard, site.id, {"name": "Amit", "host_id": boss.id, "people": ""}).people == 1


def test_visitor_phone_and_id_formats(db, people):
    guard, boss, site = people["guard"], people["boss"], people["site"]
    v = lambda **kw: gate.register_visitor(db, guard, site.id, {"name": "Amit", "host_id": boss.id, **kw})  # noqa: E731
    for bad in ("call me 98200", "98200x00000", "12345", "1234567890123456", "+91 (982) 000 0000"):
        e = err(v, phone=bad)
        assert e.status_code == 422 and field(e) == "phone", bad
    assert v(phone="+91 98200-00000").phone == "+91 98200-00000"
    for bad in ("ab", "1 2 3", "x"):
        e = err(v, id_last4=bad)
        assert e.status_code == 422 and field(e) == "id_last4", bad
    assert v(id_last4="1234 5678 9012").id_last4 == "9012"
    assert v(id_last4="AB12").id_last4 == "AB12"
    assert v(id_last4="").id_last4 is None


# ─────────────────────────────────────────────── QA-33: invites

def test_invite_only_to_the_hosts_own_sites_in_the_visitors_language(db, people):
    boss, hr, other = people["boss"], people["hr"], people["other"]
    messaging.save_settings(db, {"provider": "test"})
    e = err(gate.invite_visitor, db, boss, {"name": "Priya Rao", "location_id": other.id, "expected_on": "2026-12-03"})
    assert e.status_code == 422 and field(e) == "location_id"
    assert err(gate.invite_visitor, db, boss, {"name": "Priya Rao", "location_id": "abc"}).status_code == 422
    v, _ = gate.invite_visitor(db, boss, {"name": "Priya Rao", "phone": "9822222222", "language": "hi", "purpose": "Audit",
                                          "expected_on": "2026-12-03"})
    assert v.location_id == people["site"].id
    assert db.query(MessageLog).filter_by(event="visitor_invite").one().language == "hi"
    w, _ = gate.invite_visitor(db, hr, {"name": "Auditor", "purpose": "Audit", "location_id": other.id, "expected_on": "2026-12-03"})
    assert w.location_id == other.id                                                    # HR: any of their sites
    people["guard"].gate_location_id = other.id
    db.commit()
    assert set(gate.invite_site_ids(db, people["guard"])) == {people["site"].id, other.id}


def test_invites_have_a_daily_cap_and_the_route_is_rate_limited(db, people, monkeypatch):
    boss = people["boss"]
    monkeypatch.setattr(gate, "MAX_INVITES_A_DAY", 2)
    for i in range(2):
        gate.invite_visitor(db, boss, {"name": f"Guest {i}", "purpose": "Audit", "expected_on": "2026-12-03"})
    assert err(gate.invite_visitor, db, boss, {"name": "One more", "purpose": "Audit", "expected_on": "2026-12-03"}).status_code == 429
    who = {"u": people["hr"]}
    r = client(db, who).post("/api/gate/visitors/invite", json={"name": "Route Guest", "purpose": "Audit", "expected_on": "2026-12-03",
                                                                "language": "ar"})
    assert r.status_code == 201, r.text
    assert len(r.json()["code"]) == 6


# ─────────────────────────────────────────────── QA-34 / QA-37: material passes

def test_an_asset_can_be_on_one_open_pass_only(db, people):
    hr, guard = people["hr"], people["guard"]
    a = drill(db)
    e = err(returnable, db, hr, {"description": "Drill", "asset_id": a.id}, {"description": "Drill", "asset_id": a.id})
    assert e.status_code == 422 and field(e) == "asset_id"
    first = returnable(db, hr, {"description": "Drill", "asset_id": a.id})
    e = err(returnable, db, hr, {"description": "Drill again", "asset_id": a.id})
    assert e.status_code == 409 and first.number in e.detail
    gate.material_out(db, guard, first)
    assert err(returnable, db, hr, {"description": "Drill again", "asset_id": a.id}).status_code == 409
    gate.material_back(db, guard, first, {str(first.items[0].id): 1})
    assert returnable(db, hr, {"description": "Drill again", "asset_id": a.id}).status == "approved"


def test_a_cancelled_pass_frees_its_asset(db, people):
    hr = people["hr"]
    a = drill(db, "AST-2")
    first = returnable(db, hr, {"description": "Drill", "asset_id": a.id})
    gate.cancel_material(db, hr, first)
    assert returnable(db, hr, {"description": "Drill", "asset_id": a.id}).id != first.id


def test_return_date_within_a_year(db, people):
    hr = people["hr"]
    e = err(returnable, db, hr, back="2028-01-01")
    assert e.status_code == 422 and field(e) == "expected_back"
    assert returnable(db, hr, back="2027-12-01").expected_back == date(2027, 12, 1)


# ─────────────────────────────────────────────── QA-35: records

def test_records_say_the_total_and_late_filter_runs_before_the_cap(db, people, monkeypatch):
    hr, guard, boss = people["hr"], people["guard"], people["boss"]
    late = returnable(db, hr, back="2026-12-03")
    gate.material_out(db, guard, late)
    late.expected_back = date(2026, 11, 20)
    db.commit()
    for i in range(3):
        returnable(db, hr, {"description": f"Box {i}", "qty": 1})
    who = {"u": hr}
    c = client(db, who)
    monkeypatch.setattr(gate_router, "RECORDS_CAP", 2)
    r = c.get("/api/gate/records", params={"kind": "material"})
    assert r.status_code == 200 and len(r.json()) == 2 and r.headers["x-total-count"] == "4"
    r = c.get("/api/gate/records", params={"kind": "material", "over": True})
    assert [m["number"] for m in r.json()] == [late.number] and r.headers["x-total-count"] == "1"
    assert r.json()[0]["overdue"] and r.json()[0]["approver"] == "Hr"
    gate.register_visitor(db, guard, people["site"].id, {"name": "Amit", "host_id": boss.id})
    r = c.get("/api/gate/records", params={"kind": "visitors", "start": "2026-11-01", "end": "2026-12-31"})
    assert r.status_code == 200 and r.headers["x-total-count"] == str(len(r.json())) == "1"
    r = c.get("/api/gate/records", params={"kind": "passes", "start": "2026-12-01", "end": "2026-12-31"})
    assert r.status_code == 200 and r.json() == [] and r.headers["x-total-count"] == "0"


def test_records_endpoint_sanity(db, people):
    ravi, boss, guard, hr = people["ravi"], people["boss"], people["guard"], people["hr"]
    p = gate.request_pass(db, ravi, {"kind": "personal", "out_time": "12:00", "back_time": "13:00"})
    gate.decide_pass(db, boss, p, True)
    who = {"u": hr}
    c = client(db, who)
    rows = c.get("/api/gate/records", params={"kind": "passes", "start": "2026-12-01", "end": "2026-12-31"}).json()
    assert rows[0]["employee"]["name"] == "Ravi" and rows[0]["approver"] == "Boss"
    who["u"] = boss
    assert c.get("/api/gate/records", params={"kind": "passes", "start": "2026-12-01"}).json()[0]["id"] == p.id
    assert c.get("/api/gate/records", params={"kind": "visitors"}).status_code == 403
    who["u"] = guard
    assert c.get("/api/gate/records").status_code == 403
    who["u"] = hr
    assert c.get("/api/gate/records", params={"kind": "nope"}).status_code == 422


# ─────────────────────────────────────────────── QA-24 / QA-06: agencies

def test_agency_name_blank_or_spacing_duplicate_is_refused(db):
    with pytest.raises(ValidationError):
        A.AgencyIn(name="   ")
    with pytest.raises(ValidationError):
        A.AgencyUpdate(name=None)
    assert A.AgencyIn(name="  Acme   Labour ").name == "Acme Labour"
    a = A.add_agency(A.AgencyIn(name="Acme Labour"), request=None, db=db, current_user=make_employee(db, "Hq", role="admin"))
    e = err(A.add_agency, A.AgencyIn(name="acme  LABOUR"), request=None, db=db, current_user=None)
    assert e.status_code == 400 and "already exists" in e.detail
    b = Agency(name="Other  Co")
    db.add(b)
    db.commit()
    assert err(A.update_agency, b.id, A.AgencyUpdate(name="ACME labour"), request=None, db=db,
               current_user=None).status_code == 400
    assert A.update_agency(a["id"], A.AgencyUpdate(is_active=None), request=None, db=db,
                           current_user=make_employee(db, "Hq2", role="admin"))["is_active"] is True
    assert A.list_agencies(db=db, _=None)[0]["open_orders"] == 0


@pytest.fixture
def november(monkeypatch):
    now = datetime(2026, 11, 10, 12, tzinfo=ZoneInfo("Asia/Kolkata"))
    monkeypatch.setattr(location_service, "utc_now", lambda: now.astimezone(ZoneInfo("UTC")))


def test_agency_summary_keeps_staff_who_left_in_that_month(db, november):
    ag = Agency(name="Swift Staffing")
    db.add(ag)
    db.commit()

    def staff(name, active=True, last_day=None):
        e = make_employee(db, name)
        e.agency_id, e.pay_basis, e.pay_rate, e.is_active, e.last_working_day = ag.id, "daily", 1000, active, last_day
        db.commit()
        return e

    stay, left, gone, late = (staff("Stay"), staff("Left", False, date(2026, 10, 15)),
                              staff("Gone", False, date(2026, 8, 31)), staff("Late", False, None))
    for e, days in ((stay, (5, 6)), (left, (6, 7, 8)), (late, (9,))):
        for d in days:
            day = date(2026, 10, d)
            db.add(AttendanceLog(employee_id=e.id, date=day, login_time=datetime.combine(day, datetime.min.time())
                                 + timedelta(hours=10), logout_time=datetime.combine(day, datetime.min.time())
                                 + timedelta(hours=19)))
    db.commit()
    s = A._summary(db, ag, 2026, 10)
    rows = {r["name"]: r for r in s["rows"]}
    assert set(rows) == {"Stay", "Left", "Late"}                                       # Gone left in August
    assert rows["Left"]["days"] == 3 and rows["Late"]["days"] == 1
    assert s["total"] == sum(r["amount"] for r in s["rows"]) and s["total"] > rows["Stay"]["amount"]
    assert {r["name"] for r in A._summary(db, ag, 2026, 9)["rows"]} == {"Stay", "Left"}  # Left was still on the books
