"""Roadmap 42 B (employee-login QA): resignation reason, expense caps and the unusual-amount flag, overtime
reason and leave days, trips to the same place, gate passes inside the working day, visitor fields,
ticket subject and priority.

    pytest tests/test_qa42_b.py -v
"""
from datetime import date, datetime, time, timedelta

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.models.helpdesk import HelpCategory
from app.models.holiday import Holiday
from app.models.leave import LeaveRequest
from app.models.shift import Shift, ShiftAssignment
from app.routers import exits as exits_router
from app.routers import overtime as ot_router
from app.services import exits, expenses, gate, helpdesk
from test_punches import clock, db, make_employee, office  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit

WED = datetime(2026, 12, 2, 11, 0)          # a Wednesday, 11:00 at the site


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
    monkeypatch.setattr(helpdesk, "FILES_DIR", str(tmp_path / "help"))
    monkeypatch.setattr(helpdesk, "_whatsapp", lambda db, emp, text: None)
    clock(WED)
    boss = make_employee(db, "Boss", role="manager")
    ravi = make_employee(db, "Ravi", manager=boss)
    hr = make_employee(db, "Hr", role="admin")
    site = office(db)
    for e in (boss, ravi, hr):
        e.location_id = site.id
    ravi.monthly_salary, ravi.employment_status = 30000, "confirmed"
    db.commit()
    return {"boss": boss, "ravi": ravi, "hr": hr, "site": site}


def leave(db, emp, day, half=None, kind="casual", status="pending"):
    db.add(LeaveRequest(employee_id=emp.id, leave_type=kind, start_date=day, end_date=day, days_requested=0.5 if half else 1,
                        half_day=half, status=status))
    db.commit()


# ─────────────────────────────────────────────── EMP-02 resignation

def test_a_resignation_needs_a_reason_and_no_unknown_fields(db, team):
    ravi = team["ravi"]
    assert field(err(exits.resign, db, ravi, None, None, None)) == "reason_code"
    assert field(err(exits.resign, db, ravi, None, "bye", None)) == "reason"
    with pytest.raises(ValidationError):
        exits_router.ResignIn(reason="Moving to Pune", last_working_day="2028-12-01")
    c = exits.resign(db, ravi, None, "Moving to my home town", None)
    assert c.requested_last_day == c.earliest_last_day                    # blank: the notice end


# ─────────────────────────────────────────────── EMP-09/10 expenses

def test_a_line_over_the_cap_and_too_many_km_in_a_day_are_refused(db, team):
    ravi = team["ravi"]
    day = WED.date() - timedelta(days=1)
    c = expenses.create_claim(db, ravi, "Pune visit")
    e = err(expenses.add_line, db, c, {"date": day, "category": "travel", "description": "Flight", "amount": 10_000_000})
    assert e.status_code == 422 and field(e) == "amount"
    expenses.add_line(db, c, {"date": day, "category": "mileage", "description": "Site visit", "km": 600})
    e = err(expenses.add_line, db, c, {"date": day, "category": "mileage", "description": "Back", "km": 500})
    assert field(e) == "km" and "1,000 km a day" in e.detail[0]["msg"]
    expenses.add_line(db, c, {"date": day - timedelta(days=1), "category": "mileage", "description": "Other day", "km": 500})
    ent = expenses._entity(db, ravi)
    expenses.save_policy(db, ent, {"categories": {}, "max_line": 50_000, "max_km_day": 2000, "unusual_above": 2000})
    p = expenses.policy_for(db, ravi)
    assert (p["max_line"], p["max_km_day"], p["unusual_above"]) == (50_000, 2000, 2000)
    assert field(err(expenses.add_line, db, c, {"date": day, "category": "travel", "description": "Flight",
                                                "amount": 60_000})) == "amount"
    expenses.add_line(db, c, {"date": day, "category": "mileage", "description": "Back", "km": 500})   # 1,100 of 2,000
    big = expenses.add_line(db, c, {"date": day, "category": "travel", "description": "Train", "amount": 4_000})
    codes = {(f["code"], f["line_id"]) for f in expenses.check(db, c)}
    assert ("unusual_amount", big.id) in codes
    assert field(err(expenses.save_policy, db, ent, {"categories": {}, "max_km_day": 0})) == "max_km_day"


# ─────────────────────────────────────────────── EMP-11/25 overtime

def ot_client(db, who):
    api = FastAPI()
    api.include_router(ot_router.router, prefix="/api")
    api.dependency_overrides[get_db] = lambda: db
    api.dependency_overrides[get_current_user] = lambda: who
    return TestClient(api)


def test_overtime_needs_a_reason_and_not_on_a_leave_day(db, team):
    ravi = team["ravi"]
    c = ot_client(db, ravi)
    thu, fri = date(2026, 12, 3), date(2026, 12, 4)
    r = c.post("/api/overtime", json={"date": thu.isoformat(), "hours": 2})
    assert r.status_code == 422 and r.json()["detail"][0]["loc"][-1] == "reason"
    leave(db, ravi, thu)
    r = c.post("/api/overtime", json={"date": thu.isoformat(), "hours": 2, "reason": "Order due"})
    assert r.status_code == 422 and "leave" in r.json()["detail"][0]["msg"]
    leave(db, ravi, fri, half="first")                                   # a half day: overtime is fine
    assert c.post("/api/overtime", json={"date": fri.isoformat(), "hours": 2, "reason": "Order due"}).status_code == 201


# ─────────────────────────────────────────────── EMP-26 travel

def test_a_trip_goes_somewhere_else(db, team):
    trip = {"from_place": "Pune", "to_place": " pune ", "start_date": "2026-12-10", "end_date": "2026-12-11",
            "purpose": "Customer visit", "mode": "train", "estimated_cost": 100, "advance_amount": 0}
    assert field(err(expenses.create_trip, db, team["ravi"], trip)) == "to_place"
    assert expenses.create_trip(db, team["ravi"], {**trip, "to_place": "Mumbai"}).id


# ─────────────────────────────────────────────── EMP-12/27/28/29 gate passes

def test_a_gate_pass_is_inside_a_working_day_of_the_shift(db, team):
    ravi = team["ravi"]
    ask = lambda day, out, back: gate.request_pass(db, ravi, {"kind": "personal", "day": day, "out_time": out,  # noqa: E731
                                                              "back_time": back})
    e = err(ask, "2026-12-03", "20:00", "21:00")                          # the shift is 10:00-19:00
    assert field(e) == "out_time" and "10:00" in e.detail[0]["msg"]
    assert field(err(ask, "2026-12-03", "18:30", "19:30")) == "back_time"
    assert field(err(ask, "2026-12-06", "11:00", "12:00")) == "day"           # Sunday: the weekly off
    db.add(Holiday(date=date(2026, 12, 4), name="Site day", location_id=team["site"].id))
    db.commit()
    assert "holiday" in err(ask, "2026-12-04", "11:00", "12:00").detail[0]["msg"]
    leave(db, ravi, date(2026, 12, 7), status="approved")
    assert "leave" in err(ask, "2026-12-07", "11:00", "12:00").detail[0]["msg"]
    assert ask("2026-12-03", "11:00", "12:00").status == "pending"


def test_a_night_shift_pass_after_midnight_counts_in_last_nights_shift(db, team):
    ravi = team["ravi"]
    night = Shift(name="Night", start_time=time(22), end_time=time(6), grace_minutes=15, lunch_start=time(1),
                  lunch_end=time(2), checkout_from=time(5), half_day_minutes=240, overtime_after_minutes=480,
                  overtime_multiplier=1.5, holiday_ot_multiplier=1.5, weekly_offs=[6], is_active=True)
    db.add(night)
    db.flush()
    db.add(ShiftAssignment(employee_id=ravi.id, shift_id=night.id, start_date=date(2026, 12, 1)))
    db.commit()
    p = gate.request_pass(db, ravi, {"kind": "personal", "day": "2026-12-04", "out_time": "02:00", "back_time": "03:00"})
    assert p.status == "pending"
    assert field(err(gate.request_pass, db, ravi, {"kind": "personal", "day": "2026-12-05", "out_time": "12:00",
                                                   "back_time": "13:00"})) == "out_time"


# ─────────────────────────────────────────────── EMP-15/30 visitors

def test_visitor_fields_refuse_tags_and_an_invite_says_why(db, team):
    ravi = team["ravi"]
    e = err(gate.invite_visitor, db, ravi, {"name": "<b>QA</b> Visitor", "purpose": "Meeting"})
    assert field(e) == "name"
    assert field(err(gate.invite_visitor, db, ravi, {"name": "Om", "company": "A>B"})) == "company"
    assert field(err(gate.invite_visitor, db, ravi, {"name": "Om"})) == "purpose"
    v, code = gate.invite_visitor(db, ravi, {"name": "Om", "purpose": "Supplier meeting"})
    assert v.name == "Om" and len(code) == 6


# ─────────────────────────────────────────────── EMP-31 helpdesk

def test_a_ticket_subject_is_short_and_staff_dont_mark_urgent(db, team):
    ravi, hr = team["ravi"], team["hr"]
    helpdesk.ensure_defaults(db)
    cat = db.query(HelpCategory).filter(HelpCategory.name == "IT").one()
    assert field(err(helpdesk.create, db, ravi, cat.id, "x" * 151, "The laptop won't start")) == "subject"
    assert field(err(helpdesk.create, db, ravi, cat.id, "Laptop", "The laptop won't start", "urgent")) == "priority"
    assert helpdesk.create(db, ravi, cat.id, "Laptop", "The laptop won't start", "high").priority == "high"
    assert helpdesk.create(db, hr, cat.id, "Server down", "The plant server is down", "urgent").priority == "urgent"
