"""Pre-round-3 sweep (gate, money): night-shift passes, lapsed passes, < > on gate text, the records range,
expense caps and km at sending, the policy's unusual amount, trip places, the advance with no salary set.

    pytest tests/test_sweep42_gate_money.py -v
"""
from datetime import date, datetime, time, timedelta

import pytest
from fastapi import FastAPI, HTTPException, Response
from fastapi.testclient import TestClient

from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.models.gate import GatePass
from app.models.shift import Shift, ShiftAssignment
from app.routers import advances as adv_router
from app.routers import gate as gate_router
from app.services import expenses, gate, salary_advances
from test_punches import clock, db, make_employee, office  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit

WED = datetime(2026, 12, 2, 11, 0)          # a Wednesday, 11:00 at the site (IST)


def err(fn, *a, **kw):
    with pytest.raises(HTTPException) as e:
        fn(*a, **kw)
    return e.value


def field(e: HTTPException) -> str:
    return e.detail[0]["loc"][-1] if isinstance(e.detail, list) else ""


@pytest.fixture
def team(db, clock, tmp_path, monkeypatch):
    monkeypatch.setattr(gate, "FILES_DIR", str(tmp_path / "gate"))
    monkeypatch.setattr(expenses, "FILES_DIR", str(tmp_path / "exp"))
    monkeypatch.setattr(expenses, "_whatsapp", lambda db, emp, text: None)
    clock(WED)
    boss = make_employee(db, "Boss", role="manager")
    ravi = make_employee(db, "Ravi", manager=boss)
    guard = make_employee(db, "Guard")
    hr = make_employee(db, "Hr", role="admin")
    site = office(db)
    for e in (boss, ravi, guard, hr):
        e.location_id = site.id
    guard.gate_location_id = site.id
    db.commit()
    return {"boss": boss, "ravi": ravi, "guard": guard, "hr": hr, "site": site}


def night_shift(db, emp, offs=(6,)):
    s = Shift(name="Night", start_time=time(22), end_time=time(6), grace_minutes=15, lunch_start=time(1),
              lunch_end=time(2), checkout_from=time(5), half_day_minutes=240, overtime_after_minutes=480,
              overtime_multiplier=1.5, holiday_ot_multiplier=1.5, weekly_offs=list(offs), is_active=True)
    db.add(s)
    db.flush()
    db.add(ShiftAssignment(employee_id=emp.id, shift_id=s.id, start_date=date(2026, 12, 1)))
    db.commit()
    return s


# ─────────────────────────────────────────────── gate passes

def test_a_night_pass_after_midnight_is_not_back_at_that_nights_end(db, team):
    ravi, boss, guard = team["ravi"], team["boss"], team["guard"]
    night_shift(db, ravi)
    p = gate.request_pass(db, ravi, {"kind": "personal", "day": "2026-12-04", "out_time": "02:00", "back_time": "03:00"})
    gate.decide_pass(db, boss, p, True)
    p.status, p.out_at = "out", datetime(2026, 12, 3, 20, 35)                     # 02:05 IST on 4 Dec
    db.commit()
    assert gate.check_not_back(db, now=datetime(2026, 12, 4, 0, 0)) == 0           # 05:30 IST: the night runs to 06:00
    assert gate.check_not_back(db, now=datetime(2026, 12, 4, 0, 45)) == 1          # 06:15 IST, not a day later
    assert p.status == "not_back"


def test_after_midnight_the_nights_weekly_off_and_hours_count(db, team):
    ravi = team["ravi"]
    night_shift(db, ravi, offs=(3,))                                              # Thursday night off
    ask = lambda day, out, back: gate.request_pass(db, ravi, {"kind": "personal", "day": day,  # noqa: E731
                                                              "out_time": out, "back_time": back})
    e = err(ask, "2026-12-04", "02:00", "03:00")                                  # Friday 02:00: Thursday's night
    assert field(e) == "day" and "The night of Thu 03 Dec" in e.detail[0]["msg"]
    assert field(err(ask, "2026-12-05", "05:30", "06:30")) == "back_time"         # out inside, back after 06:00
    assert ask("2026-12-05", "02:00", "03:00").status == "pending"


def test_a_pass_whose_day_is_over_lapses(db, team, clock):
    ravi, boss = team["ravi"], team["boss"]
    p = gate.request_pass(db, ravi, {"kind": "personal", "out_time": "12:00", "back_time": "14:00"})
    assert gate.personal_hours(db, ravi.id, 2026, 12) == 2.0
    assert [x.id for x in gate.approvals_for(db, boss)["passes"]] == [p.id]
    clock(datetime(2026, 12, 3, 9, 0))                                            # the next morning, never used
    assert gate.personal_hours(db, ravi.id, 2026, 12) == 0.0                      # it gives the hours back
    assert gate.approvals_for(db, boss)["passes"] == []
    assert gate.pass_view(db, p)["status"] == "unused"
    assert err(gate.decide_pass, db, boss, p, True).status_code == 409
    assert gate.decide_pass(db, boss, p, False, "Too late").status == "rejected"


def test_gate_text_refuses_tags(db, team):
    ravi = team["ravi"]
    e = err(gate.request_pass, db, ravi, {"kind": "personal", "out_time": "12:00", "back_time": "13:00",
                                          "reason": "<script>x</script>"})
    assert field(e) == "reason"
    mp = {"kind": "non_returnable", "purpose": "Scrap sale", "items": [{"description": "Copper wire", "qty": 2}]}
    assert field(err(gate.create_material, db, ravi, {**mp, "purpose": "<b>Scrap</b>"})) == "purpose"
    assert field(err(gate.create_material, db, ravi, {**mp, "party": "A > B Traders"})) == "party"
    assert field(err(gate.create_material, db, ravi, {**mp, "items": [{"description": "<i>wire</i>"}]})) == \
        "items.0.description"
    assert field(err(gate.invite_visitor, db, ravi, {"name": "Om", "purpose": "Audit", "vehicle": "<MH12>"})) == "vehicle"
    assert gate.create_material(db, ravi, mp).number


def test_records_from_after_to_is_a_422(db, team):
    e = err(gate_router.records, Response(), start=date(2026, 12, 9), end=date(2026, 12, 1), db=db, user=team["hr"])
    assert e.status_code == 422 and e.detail[0]["loc"] == ["query", "start"]
    assert gate_router.records(Response(), start=date(2026, 12, 1), end=date(2026, 12, 9), location_id=None,
                               status=None, over=False, db=db, user=team["hr"]) == []


# ─────────────────────────────────────────────── expenses

def test_a_line_over_the_cap_cant_be_sent_however_it_got_there(db, team):
    ravi = team["ravi"]
    day = WED.date() - timedelta(days=1)
    c = expenses.create_claim(db, ravi, "Pune visit")
    ln = expenses.add_line(db, c, {"date": day, "category": "travel", "description": "Flight", "amount": 9_000})
    ln.amount = ln.base_amount = 15_000_000.0                                     # as a misread bill fills it
    expenses._recount(c)
    db.commit()
    assert any(f["code"] == "over_cap" and f["block"] for f in expenses.check(db, c))
    e = err(expenses.submit, db, c, ravi)
    assert e.status_code == 422 and "more than" in e.detail[0]["msg"]
    ln.amount = ln.base_amount = 9_000.0
    db.commit()
    assert expenses.submit(db, c, ravi).status in ("submitted", "pending_hr")


def test_a_bill_read_over_the_cap_says_so_and_cant_be_sent(db, team):
    from app.services import bill_ocr
    ravi = team["ravi"]
    c = expenses.create_claim(db, ravi, "Bills, December")
    ln = expenses.add_line(db, c, {"date": WED.date(), "category": "other", "description": "Reading", "amount": 1})
    ln.ocr_fields = {"blank": ["amount"]}                                         # as a WhatsApp bill starts
    bill_ocr._fill(db, ln, {"total": 2_500_000, "currency": None, "merchant": "Big Shop"})
    db.commit()
    assert ln.base_amount == 2_500_000 and "allowed on one line" in ln.ocr_fields["note"]
    assert {f["code"] for f in expenses.check(db, c) if f["block"]} == {"over_cap"}
    assert err(expenses.submit, db, c, ravi).status_code == 422


def test_km_a_day_is_checked_again_when_sent(db, team):
    ravi, boss = team["ravi"], team["boss"]
    day = WED.date() - timedelta(days=1)
    a = expenses.create_claim(db, ravi, "Site A")
    expenses.add_line(db, a, {"date": day, "category": "mileage", "description": "Site A", "km": 600})
    expenses.submit(db, a, ravi)
    expenses.manager_decide(db, a, boss, False, "Wrong project")                 # sent back
    b = expenses.create_claim(db, ravi, "Site B")
    expenses.add_line(db, b, {"date": day, "category": "mileage", "description": "Site B", "km": 600})
    expenses.reopen(db, a, ravi)                                                  # 1,200 km that day now
    e = err(expenses.submit, db, a, ravi)
    assert e.status_code == 422 and "1,200 km" in e.detail[0]["msg"]


def test_the_unusual_amount_is_below_the_largest_line(db, team):
    ent = expenses._entity(db, team["ravi"])
    assert field(err(expenses.save_policy, db, ent, {"categories": {}, "max_line": 50_000,
                                                     "unusual_above": 50_000})) == "unusual_above"
    assert field(err(expenses.save_policy, db, ent, {"categories": {}, "unusual_above": 2_000_000})) == "unusual_above"
    assert expenses.save_policy(db, ent, {"categories": {}, "max_line": 50_000, "unusual_above": 20_000})["unusual_above"] == 20_000


def test_a_trip_place_has_letters(db, team):
    trip = {"from_place": "123", "to_place": "Mumbai", "start_date": "2026-12-10", "end_date": "2026-12-11",
            "purpose": "Customer visit", "mode": "train", "estimated_cost": 100, "advance_amount": 0}
    assert field(err(expenses.create_trip, db, team["ravi"], trip)) == "from_place"
    assert field(err(expenses.create_trip, db, team["ravi"], {**trip, "from_place": "Pune", "to_place": "--"})) == "to_place"
    assert expenses.create_trip(db, team["ravi"], {**trip, "from_place": "Navi Mumbai 2", "to_place": "Pune"}).id


def test_a_trip_claims_hotel_outside_the_trip_is_flagged(db, team, clock):
    ravi, boss, hr = team["ravi"], team["boss"], team["hr"]
    t = expenses.create_trip(db, ravi, {"from_place": "Pune", "to_place": "Delhi", "start_date": "2026-11-25",
                                        "end_date": "2026-11-27", "purpose": "Customer visit", "mode": "air",
                                        "estimated_cost": 20_000})
    expenses.trip_manager_decide(db, t, boss, True, None)
    expenses.trip_hr_decide(db, t, hr, True, None)
    c = expenses.create_claim(db, ravi, "Delhi trip", trip_id=t.id)
    ticket = expenses.add_line(db, c, {"date": date(2026, 11, 20), "category": "travel", "description": "Flight",
                                       "amount": 6_000})
    hotel = expenses.add_line(db, c, {"date": date(2026, 11, 26), "category": "lodging", "description": "Hotel",
                                      "amount": 3_000, "days": 2})
    food = expenses.add_line(db, c, {"date": date(2026, 11, 29), "category": "food", "description": "Dinner",
                                     "amount": 400})
    out = {f["line_id"] for f in expenses.check(db, c) if f["code"] == "outside_trip"}
    assert out == {food.id} and ticket.id not in out and hotel.id not in out


# ─────────────────────────────────────────────── salary advance

def test_no_salary_set_says_so(db, team, monkeypatch):
    ravi = team["ravi"]
    monkeypatch.setattr(salary_advances, "why_not", lambda *a, **k: None)
    monkeypatch.setattr(salary_advances, "earned", lambda *a, **k: {"net": 0.0, "gross": 0.0, "paid_days": 6.0,
                                                                    "days_in_month": 31, "deductions": 0.0,
                                                                    "currency": "INR"})
    assert salary_advances.available(db, ravi)["why_not"] == "Your salary isn't set up yet: ask HR"


def test_the_advance_list_filters_are_checked(db, team):
    api = FastAPI()
    api.include_router(adv_router.router, prefix="/api")
    api.dependency_overrides[get_db] = lambda: db
    api.dependency_overrides[get_current_user] = lambda: team["hr"]
    from app.core.dependencies import require_pay_hr
    api.dependency_overrides[require_pay_hr] = lambda: team["hr"]
    c = TestClient(api)
    assert c.get("/api/advances", params={"status": "bogus"}).status_code == 422
    assert c.get("/api/advances", params={"year": 2026, "month": 13}).status_code == 422
    assert c.get("/api/advances", params={"status": "requested"}).status_code == 200
