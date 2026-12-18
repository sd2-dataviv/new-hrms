"""Phase 7 D over HTTP: the shop floor.

Piece rates, lines and staffing, production entry (supervisor for their own
team, HR for anyone), the skills matrix, canteen meals, safety incidents and
PPE, and piece-rate pay landing in payroll.

    HR_API_URL=http://localhost:8031 pytest tests/test_shopfloor_api.py
    HR_API_URL=http://localhost:8032 pytest -m hr_only tests/test_shopfloor_api.py
"""
import uuid
from datetime import date, datetime, timedelta

import pytest
from zoneinfo import ZoneInfo

from conftest import auth, do_login

CAROL = ("carol@company.com", "employee123")      # manager; Alice and Bob report to her
TAG = uuid.uuid4().hex[:6].upper()
# A past month nobody signs off; a weekday (a Sunday is the weekly off: no attendance to pay)
DAY = [d for d in (date(2025, 3, x) for x in range(3, 29)) if d.weekday() < 5][uuid.uuid4().int % 20]


@pytest.fixture(scope="module")
def h(admin_token):
    return auth(admin_token)


@pytest.fixture(scope="module")
def carol(client):
    return auth(do_login(client, CAROL)["access_token"])


@pytest.fixture(scope="module")
def setup(client, h):
    r = client.post("/api/shopfloor/piece-rates", headers=h,
                    json={"code": f"ST{TAG}", "name": f"Stitch {TAG}", "rate": 2.5, "target_per_day": 300,
                          "incentive_rate": 1.5})
    assert r.status_code == 201, r.text
    rate = r.json()
    s = client.post("/api/shopfloor/skills", headers=h, json={"name": f"Forklift {TAG}", "needs_certificate": True})
    assert s.status_code == 201, s.text
    line = client.post("/api/shopfloor/lines", headers=h, json={
        "name": f"Line {TAG}", "headcount": 2, "requirements": [{"skill_id": s.json()["id"], "min_level": 2, "count": 1}]})
    assert line.status_code == 201, line.text
    w = client.post("/api/employees", headers=h, json={
        "name": f"Piece Worker {TAG}", "email": f"piece.{TAG.lower()}@company.com", "password": "Welcome@123",
        "role": "employee", "designation": "Tailor", "pay_basis": "piece", "monthly_salary": 0,
        "join_date": "2020-01-15", "line_id": line.json()["id"]})
    assert w.status_code == 201, w.text
    yield {"rate": rate, "skill": s.json(), "line": line.json(), "worker": w.json()}
    client.put(f"/api/employees/{w.json()['id']}", headers=h, json={"is_active": False})
    client.put(f"/api/shopfloor/lines/{line.json()['id']}", headers=h, json={"is_active": False})
    client.put(f"/api/shopfloor/piece-rates/{rate['id']}", headers=h, json={"is_active": False})


def test_config_is_hrs(client, h, carol, alice_token, setup):
    a = auth(alice_token)
    assert client.post("/api/shopfloor/piece-rates", headers=carol, json={"code": "X", "name": "Xx", "rate": 1}).status_code == 403
    assert client.post("/api/shopfloor/lines", headers=carol, json={"name": "Nope"}).status_code == 403
    assert client.post("/api/shopfloor/skills", headers=a, json={"name": "Nope"}).status_code == 403
    dup = client.post("/api/shopfloor/piece-rates", headers=h, json={"code": f"st{TAG}", "name": "Again", "rate": 1})
    assert dup.status_code == 409
    assert any(r["code"] == f"ST{TAG}" for r in client.get("/api/shopfloor/piece-rates", headers=a).json())
    assert client.get("/api/shopfloor/lines", headers=a).status_code == 403        # employees: no shop floor
    line = next(l for l in client.get("/api/shopfloor/lines", headers=carol).json() if l["id"] == setup["line"]["id"])
    assert line["members"] == 1
    emp = client.get(f"/api/employees/{setup['worker']['id']}", headers=h).json()
    assert emp["pay_basis"] == "piece" and emp["line_id"] == setup["line"]["id"]


def test_production_and_piece_rate_pay(client, h, setup):
    rate, worker = setup["rate"], setup["worker"]
    a = client.post("/api/attendance/log", headers=h, json={"employee_id": worker["id"], "date": DAY.isoformat(),
                    "login_time": f"{DAY}T10:00:00", "logout_time": f"{DAY}T19:00:00"})
    assert a.status_code == 200, a.text                               # payroll needs a day of attendance
    r = client.put("/api/shopfloor/production", headers=h, json={"date": DAY.isoformat(), "line_id": setup["line"]["id"],
                   "entries": [{"employee_id": worker["id"], "piece_rate_id": rate["id"], "quantity": 400, "rejected": 10}]})
    assert r.status_code == 200 and r.json()["saved"] == 1, r.text
    day = client.get(f"/api/shopfloor/production?date={DAY}&line_id={setup['line']['id']}", headers=h).json()
    assert [p["id"] for p in day["people"]] == [worker["id"]]
    assert day["entries"] == [{"employee_id": worker["id"], "piece_rate_id": rate["id"], "quantity": 400, "rejected": 10}]
    # Saving again replaces, not adds
    client.put("/api/shopfloor/production", headers=h, json={"date": DAY.isoformat(),
               "entries": [{"employee_id": worker["id"], "piece_rate_id": rate["id"], "quantity": 380, "rejected": 0}]})
    pay = client.post(f"/api/payroll/compute/{worker['id']}/{DAY.month}/{DAY.year}", headers=h)
    assert pay.status_code == 200, pay.text
    p = pay.json()
    assert p["production_pay"] == 380 * 2.5 and p["basic_salary"] == 0
    assert p["production_items"][0]["good"] == 380 and p["gross_salary"] >= 950
    # 0 good and 0 rejected removes the entry
    gone = client.put("/api/shopfloor/production", headers=h, json={"date": DAY.isoformat(),
                      "entries": [{"employee_id": worker["id"], "piece_rate_id": rate["id"], "quantity": 0}]})
    assert gone.json()["removed"] == 1


def test_a_supervisor_enters_only_for_their_team(client, carol, alice_id, setup):
    other = setup["worker"]["id"]                                    # reports to nobody
    r = client.put("/api/shopfloor/production", headers=carol, json={"date": DAY.isoformat(),
                   "entries": [{"employee_id": other, "piece_rate_id": setup["rate"]["id"], "quantity": 5}]})
    assert r.status_code == 403
    ok = client.put("/api/shopfloor/production", headers=carol, json={"date": DAY.isoformat(),
                    "entries": [{"employee_id": alice_id, "piece_rate_id": setup["rate"]["id"], "quantity": 5}]})
    assert ok.status_code == 200, ok.text
    people = client.get(f"/api/shopfloor/production?date={DAY}", headers=carol).json()["people"]
    assert alice_id in [p["id"] for p in people] and other not in [p["id"] for p in people]
    client.put("/api/shopfloor/production", headers=carol, json={"date": DAY.isoformat(),
               "entries": [{"employee_id": alice_id, "piece_rate_id": setup["rate"]["id"], "quantity": 0}]})


def test_alice_cannot_enter_production(client, alice_token, alice_id, setup):
    r = client.put("/api/shopfloor/production", headers=auth(alice_token), json={"date": DAY.isoformat(),
                   "entries": [{"employee_id": alice_id, "piece_rate_id": setup["rate"]["id"], "quantity": 999}]})
    assert r.status_code == 403
    mine = client.get(f"/api/shopfloor/production/mine?year={DAY.year}&month={DAY.month}", headers=auth(alice_token))
    assert mine.status_code == 200 and "pay" in mine.json()


def test_skills_matrix_and_staffing(client, h, setup):
    worker, skill = setup["worker"], setup["skill"]
    no_cert = client.put("/api/shopfloor/skills/matrix", headers=h,
                         json={"employee_id": worker["id"], "skill_id": skill["id"], "level": 3})
    assert no_cert.status_code == 400                                 # needs a certificate date
    soon = (date.today() + timedelta(days=10)).isoformat()
    r = client.put("/api/shopfloor/skills/matrix", headers=h,
                   json={"employee_id": worker["id"], "skill_id": skill["id"], "level": 3, "certified_until": soon})
    assert r.status_code == 200 and r.json()["level"] == 3, r.text
    m = client.get(f"/api/shopfloor/skills/matrix?line_id={setup['line']['id']}", headers=h).json()
    assert {"employee_id": worker["id"], "skill_id": skill["id"], "level": 3, "certified_until": soon} in m["cells"]
    exp = client.get("/api/shopfloor/skills/expiring?days=30", headers=h).json()
    assert any(e["employee_id"] == worker["id"] and e["days_left"] == 10 for e in exp)
    st = next(l for l in client.get("/api/shopfloor/staffing", headers=h).json()["lines"] if l["line_id"] == setup["line"]["id"])
    assert st["members"] == 1 and st["headcount"] == 2 and not st["ok"]        # 1 short; nobody present today
    assert client.put("/api/shopfloor/skills/matrix", headers=h, json={"employee_id": worker["id"],
                      "skill_id": skill["id"], "level": 0}).json() == {"removed": True}


def test_canteen_meals(client, h, carol, setup, alice_id):
    worker = setup["worker"]["id"]
    body = {"date": DAY.isoformat(), "meal": "dinner", "price": 35, "employee_ids": [worker, alice_id]}
    assert client.put("/api/shopfloor/canteen", headers=carol, json=body).status_code == 403
    r = client.put("/api/shopfloor/canteen", headers=h, json=body)
    assert r.status_code == 200 and r.json()["count"] == 2, r.text
    day = client.get(f"/api/shopfloor/canteen?date={DAY}&meal=dinner", headers=h).json()
    assert set(day["employee_ids"]) >= {worker, alice_id} and day["price"] == 35
    # The list replaces the day's list
    client.put("/api/shopfloor/canteen", headers=h, json={**body, "employee_ids": [worker]})
    client.put("/api/shopfloor/production", headers=h, json={"date": DAY.isoformat(), "entries": [
        {"employee_id": worker, "piece_rate_id": setup["rate"]["id"], "quantity": 100}]})   # pay to deduct from
    month = client.get(f"/api/shopfloor/canteen/month?year={DAY.year}&month={DAY.month}", headers=h).json()
    row = next(r for r in month["rows"] if r["employee_id"] == worker)
    assert row["meals"] == 1 and row["amount"] == 35
    pay = client.post(f"/api/payroll/compute/{worker}/{DAY.month}/{DAY.year}", headers=h).json()
    assert {"kind": "canteen", "label": "Canteen (1 meals)", "amount": 35.0} in pay["deduction_items"]
    assert pay["deductions"] == 35 and pay["net_salary"] < 250 - 35 + 0.01
    client.put("/api/shopfloor/canteen", headers=h, json={**body, "employee_ids": []})
    client.put("/api/shopfloor/production", headers=h, json={"date": DAY.isoformat(), "entries": [
        {"employee_id": worker, "piece_rate_id": setup["rate"]["id"], "quantity": 0}]})


def test_safety_incidents_and_ppe(client, h, carol, alice_token, alice_id):
    a = auth(alice_token)
    when = (datetime.now(ZoneInfo("Asia/Kolkata")) - timedelta(hours=2)).replace(microsecond=0, tzinfo=None).isoformat()
    r = client.post("/api/shopfloor/incidents", headers=a, json={
        "occurred_at": when, "kind": "near_miss", "description": f"Forklift reversed close to a worker {TAG}",
        "people": [alice_id]})
    assert r.status_code == 201, r.text                               # anyone may report
    inc = r.json()
    assert inc["status"] == "open" and inc["kind_label"]
    assert client.get("/api/shopfloor/incidents", headers=a).status_code == 403
    assert any(i["id"] == inc["id"] for i in client.get("/api/shopfloor/incidents?status=open", headers=carol).json())
    assert client.put(f"/api/shopfloor/incidents/{inc['id']}", headers=carol, json={"status": "closed"}).status_code == 403
    closed = client.put(f"/api/shopfloor/incidents/{inc['id']}", headers=h,
                        json={"status": "closed", "actions": "Reversing alarm fixed"})
    assert closed.status_code == 200 and closed.json()["closed_at"], closed.text
    future = (datetime.now(ZoneInfo("Asia/Kolkata")) + timedelta(days=2)).replace(tzinfo=None).isoformat()
    assert client.post("/api/shopfloor/incidents", headers=a, json={"occurred_at": future, "kind": "first_aid",
                       "description": "Not yet happened"}).status_code == 400
    # PPE: Carol issues to her own report
    bad = client.post("/api/shopfloor/ppe", headers=carol, json={"employee_id": alice_id, "item": "Gloves",
                      "issued_on": "2026-11-01", "replace_by": "2026-10-01"})
    assert bad.status_code == 400
    ok = client.post("/api/shopfloor/ppe", headers=carol, json={"employee_id": alice_id, "item": f"Gloves {TAG}",
                     "issued_on": "2026-11-01", "replace_by": "2027-05-01"})
    assert ok.status_code == 201, ok.text
    s = client.get("/api/shopfloor/safety", headers=h).json()
    assert {"days_since_lost_time", "this_month", "open", "ppe_due"} <= s.keys()


@pytest.mark.hr_only
def test_shop_floor_in_the_hr_only_portal(client, admin_token):
    h = auth(admin_token)
    for path in ("/api/shopfloor/piece-rates", "/api/shopfloor/lines", "/api/shopfloor/staffing",
                 "/api/shopfloor/skills", "/api/shopfloor/safety", f"/api/shopfloor/production?date={DAY}"):
        assert client.get(path, headers=h).status_code == 200, path
