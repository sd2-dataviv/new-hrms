"""Roadmap 43 A: the leave register (each person's entitled, used, waiting and available leave by type), its
flags, filters, Excel, the upcoming leave card, and the Leave balances dataset of the report builder."""
import io
from datetime import date, datetime, timedelta

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from openpyxl import load_workbook

from app.core.database import get_db
from app.core.security import create_access_token
from app.models.leave import LeaveBalance, LeaveRequest
from app.services import leave_register as svc
from app.services import report_builder as rb
from test_punches import db, make_employee  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit

TODAY = date.today()
Y = TODAY.year


@pytest.fixture(autouse=True)
def lapse_all_year(monkeypatch):
    monkeypatch.setattr(svc, "LAPSE_MONTH", 1)


def auth(u):
    return {"Authorization": f"Bearer {create_access_token({'sub': str(u.id)})}"}


@pytest.fixture
def client(db):
    from app.routers import leaves
    api = FastAPI()
    api.include_router(leaves.router, prefix="/api")
    api.dependency_overrides[get_db] = lambda: db
    return TestClient(api)


def person(db, name, role="employee", manager=None, joined=None, dept="Production", code=None):
    e = make_employee(db, name, role=role, manager=manager)
    e.join_date = datetime.combine(joined or date(Y - 2, 1, 1), datetime.min.time())
    e.department, e.employee_code = dept, code or name[:3].upper()
    db.commit()
    return e


def bal(db, e, kind, total, used=0.0, carried=0.0, lop=0.0, year=Y):
    db.add(LeaveBalance(employee_id=e.id, leave_type=kind, year=year, total_days=total, used_days=used,
                        carried_days=carried, lop_days=lop))
    db.commit()


def leave(db, e, kind, start, days, status="approved"):
    r = LeaveRequest(employee_id=e.id, leave_type=kind, start_date=start, end_date=start + timedelta(days=days - 1),
                     days_requested=days, status=status, reason="x")
    db.add(r)
    db.commit()
    return r


@pytest.fixture
def team(db):
    hr = person(db, "Hema", role="admin", dept="HR")
    boss = person(db, "Bala", role="manager")
    ravi = person(db, "Ravi", manager=boss, code="P1")
    sita = person(db, "Sita", manager=boss, code="P2")
    amir = person(db, "Amir", dept="Stores", code="P3")
    bal(db, ravi, "casual", 12, used=11)                     # 1 left: low
    bal(db, ravi, "earned", 40, used=2, carried=5)           # 38 left: 8 above the 30-day cap, earned is encashable
    leave(db, ravi, "casual", TODAY - timedelta(days=20), 1)
    leave(db, sita, "sick", min(TODAY + timedelta(days=3), date(Y, 12, 30)), 2, status="pending")   # this year's
    return {"hr": hr, "boss": boss, "ravi": ravi, "sita": sita, "amir": amir}


def row(data, e):
    return next(r for r in data["rows"] if r["employee_id"] == e.id)


def test_figures_and_nothing_written(db, team):
    before = db.query(LeaveBalance).count()
    data = svc.build(db, team["hr"])
    assert data["year"] == Y and {c["code"] for c in data["columns"]} >= {"casual", "sick", "earned"}
    r = row(data, team["ravi"])
    assert r["types"]["casual"] == {"entitled": 12.0, "carried": 0.0, "used": 11.0, "pending": 0.0, "lop": 0.0,
                                    "available": 1.0, "lapse": 1.0}          # no carry-forward cap set: it all lapses
    assert r["types"]["earned"]["carried"] == 5.0 and r["types"]["earned"]["available"] == 38.0
    s = row(data, team["sita"])["types"]["sick"]          # no balance yet: the default, less what is waiting
    assert s["entitled"] == 6.0 and s["pending"] == 2.0 and s["available"] == 4.0
    assert db.query(LeaveBalance).count() == before       # a register never makes balances


def test_flags(db, team):
    data = svc.build(db, team["hr"])
    ravi = row(data, team["ravi"])
    assert "low" in ravi["flags"] and "no_leave" not in ravi["flags"]
    assert ravi["types"]["earned"]["encash"] == 8.0 and "encash" in ravi["flags"]    # above the 30-day cap
    assert "lapse" in ravi["flags"]                                              # casual carries 0: its 1 day lapses
    amir = row(data, team["amir"])
    assert "no_leave" in amir["flags"]                                           # joined 2 years ago, never off
    bal(db, team["amir"], "sick", 6, used=2, year=TODAY.year)
    assert "no_leave" not in row(svc.build(db, team["hr"]), team["amir"])["flags"]       # opening balance used days: when is unknown
    new = person(db, "Neha", joined=TODAY - timedelta(days=30))
    assert "no_leave" not in row(svc.build(db, team["hr"]), new)["flags"]          # too new to say
    assert data["flag_counts"]["low"] == 1
    last = svc.build(db, team["hr"], Y - 1)
    assert not any(k in c for r in last["rows"] for c in r["types"].values() for k in ("lapse", "encash"))


def test_lapse_only_near_the_year_end(db, team, monkeypatch):
    monkeypatch.setattr(svc, "LAPSE_MONTH", 10)
    monkeypatch.setattr(svc, "today_of", lambda db, v: date(Y, 6, 1))
    ravi = row(svc.build(db, team["hr"]), team["ravi"])
    assert "lapse" not in ravi["types"]["casual"] and "lapse" not in ravi["flags"]
    assert ravi["types"]["earned"]["encash"] == 8.0                                # encashable days show all year
    monkeypatch.setattr(svc, "today_of", lambda db, v: date(Y, 10, 1))
    assert "lapse" in row(svc.build(db, team["hr"]), team["ravi"])["flags"]


def test_filters_totals_and_paging(db, team):
    hr = team["hr"]
    assert [r["name"] for r in svc.build(db, hr, flag="low")["rows"]] == ["Ravi"]
    assert [r["name"] for r in svc.build(db, hr, department="Stores")["rows"]] == ["Amir"]
    assert [r["name"] for r in svc.build(db, hr, q="p2")["rows"]] == ["Sita"]
    only = svc.build(db, hr, leave_type="earned")
    assert [c["code"] for c in only["columns"]] == ["earned"] and all(set(r["types"]) == {"earned"} for r in only["rows"])
    data = svc.build(db, hr)
    assert data["totals"]["casual"]["used"] == 11.0
    assert data["totals"]["casual"]["entitled"] == sum(r["types"]["casual"]["entitled"] for r in data["rows"])
    p1, p2 = svc.build(db, hr, size=2), svc.build(db, hr, page=2, size=2)
    assert p1["total"] == data["total"] and len(p1["rows"]) == 2
    assert {r["employee_id"] for r in p1["rows"]}.isdisjoint(r["employee_id"] for r in p2["rows"])
    assert "Stores" in data["options"]["departments"]


def test_who_sees_what(client, db, team):
    r = client.get("/api/leaves/register", headers=auth(team["boss"]))
    assert r.status_code == 200 and {x["name"] for x in r.json()["rows"]} == {"Ravi", "Sita"}
    assert client.get("/api/leaves/register", headers=auth(team["ravi"])).status_code == 403
    assert client.get("/api/leaves/register.xlsx", headers=auth(team["ravi"])).status_code == 403
    r = client.get("/api/leaves/register", headers=auth(team["hr"]), params={"flag": "nope"})
    assert r.status_code == 422


def test_excel(client, db, team):
    r = client.get("/api/leaves/register.xlsx", headers=auth(team["hr"]))
    assert r.status_code == 200 and r.headers["content-disposition"].endswith(f'leave_register_{Y}.xlsx"')
    ws = load_workbook(io.BytesIO(r.content)).active
    rows = list(ws.iter_rows(values_only=True))
    head = rows[2]
    assert head[:4] == ("Employee code", "Name", "Department", "Site") and "Casual Leave entitled" in head
    assert rows[-1][1] == "Total"
    assert any(x[1] == "Ravi" and "Low balance" in (x[-1] or "") for x in rows)


def test_upcoming(client, db, team):
    leave(db, team["ravi"], "casual", TODAY + timedelta(days=30), 1)          # too far
    r = client.get("/api/leaves/register/upcoming", headers=auth(team["boss"]))
    assert r.status_code == 200
    items = r.json()["items"]
    assert [(x["name"], x["status"]) for x in items] == [("Sita", "pending")]
    assert "reason" not in items[0]


def test_leave_balances_dataset(db, team):
    res = rb.execute(db, team["hr"], {"dataset": "leave_balances",
                                      "fields": ["employee_name", "leave_type", "entitled", "used", "pending",
                                                 "available", "this_year"],
                                      "filters": [{"field": "leave_type", "op": "in", "value": ["casual"]}]},
                     today=TODAY)
    keys = [c.key for c in res.columns]
    got = [dict(zip(keys, x)) for x in res.rows]
    assert got == [{"employee_name": "Ravi", "leave_type": "casual", "entitled": 12.0, "used": 11.0, "pending": 0.0,
                    "available": 1.0, "this_year": True}]
    leave(db, team["ravi"], "casual", date(Y, 12, 31) if TODAY < date(Y, 12, 31) else TODAY, 1, status="pending")
    res = rb.execute(db, team["hr"], {"dataset": "leave_balances", "fields": ["employee_name", "pending", "available"],
                                      "filters": [{"field": "leave_type", "op": "in", "value": ["casual"]}]},
                     today=TODAY)
    assert list(res.rows[0][1:]) == [1.0, 0.0]
