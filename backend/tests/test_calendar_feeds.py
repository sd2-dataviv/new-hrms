"""Roadmap 28 P, part 2: calendar feeds (ICS): my leave, holidays, shift changes and 1:1s; my team's leave; holidays;
no leave type or pay in a feed; a new link stops the old one; a leaver's link stops; the routes.

    pytest tests/test_calendar_feeds.py -v
"""
from datetime import date, datetime, time, timedelta

import pytest
from fastapi import HTTPException

import app.models.calendar_feed  # noqa: F401
from app.models.holiday import Holiday
from app.models.leave import LeaveRequest
from app.models.location import Location
from app.services import calendar_feeds as svc
from test_punches import db, make_employee  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit
TODAY = date.today()


def world(db):
    pune = Location(name="Pune", timezone="Asia/Kolkata")
    delhi = Location(name="Delhi", timezone="Asia/Kolkata")
    db.add_all([pune, delhi])
    db.commit()
    boss = make_employee(db, "Boss", role="manager")
    ravi = make_employee(db, "Ravi", manager=boss)
    ravi.location_id = boss.location_id = pune.id
    db.add_all([
        LeaveRequest(employee_id=ravi.id, leave_type="sick", start_date=TODAY + timedelta(days=3),
                     end_date=TODAY + timedelta(days=4), days_requested=2, status="approved", reason="Fever, clinic"),
        LeaveRequest(employee_id=ravi.id, leave_type="casual", start_date=TODAY + timedelta(days=9),
                     end_date=TODAY + timedelta(days=9), days_requested=0.5, half_day="first", status="approved"),
        LeaveRequest(employee_id=ravi.id, leave_type="casual", start_date=TODAY + timedelta(days=20),
                     end_date=TODAY + timedelta(days=20), days_requested=1, status="pending"),
        Holiday(date=TODAY + timedelta(days=15), name="Diwali", location_id=None),
        Holiday(date=TODAY + timedelta(days=16), name="Pune local day", location_id=pune.id),
        Holiday(date=TODAY + timedelta(days=17), name="Delhi only", location_id=delhi.id),
    ])
    db.commit()
    return boss, ravi


def events(text):
    return [b for b in text.split("BEGIN:VEVENT")[1:]]


def test_my_feed_has_leave_holidays_shifts_and_one_on_ones(db):
    from app.models.okr import OneOnOne
    from app.models.shift import Shift, ShiftAssignment
    boss, ravi = world(db)
    night = Shift(name="Night", start_time=time(22), end_time=time(6), lunch_start=time(2), lunch_end=time(2, 30),
                  checkout_from=time(5, 30))
    db.add(night)
    db.commit()
    db.add(ShiftAssignment(employee_id=ravi.id, shift_id=night.id, start_date=TODAY + timedelta(days=5)))
    db.add(OneOnOne(manager_id=boss.id, report_id=ravi.id, scheduled_at=datetime.combine(TODAY + timedelta(days=2), time(11))))
    db.commit()
    text = svc.ics(db, svc.make(db, ravi, "mine"))
    assert text.startswith("BEGIN:VCALENDAR\r\n") and text.endswith("END:VCALENDAR\r\n")
    assert "SUMMARY:On leave\r\n" in text and "SUMMARY:On leave (half day)" in text
    assert "sick" not in text.lower() and "fever" not in text.lower()                # no type or reason
    assert text.count("SUMMARY:On leave") == 2                                         # not the pending one
    assert "Holiday: Diwali" in text and "Holiday: Pune local day" in text and "Delhi only" not in text
    assert "Shift from today: Night (22:00-06:00)" in text and "1:1 with Boss" in text
    assert f"DTSTART;VALUE=DATE:{TODAY + timedelta(days=3):%Y%m%d}" in text
    assert f"DTEND;VALUE=DATE:{TODAY + timedelta(days=5):%Y%m%d}" in text              # the day after the last
    for line in text.split("\r\n"):
        assert len(line.encode()) <= 75


def test_team_and_holiday_feeds(db):
    boss, ravi = world(db)
    team = svc.ics(db, svc.make(db, boss, "team"))
    assert "SUMMARY:Ravi: On leave" in team and "Holiday" not in team
    with pytest.raises(HTTPException) as e:                                            # no team
        svc.make(db, ravi, "team")
    assert e.value.status_code == 409
    hol = svc.ics(db, svc.make(db, ravi, "holidays"))
    assert "Diwali" in hol and "On leave" not in hol


def test_a_new_link_stops_the_old_one_and_a_leaver(db):
    boss, ravi = world(db)
    old = svc.make(db, ravi, "mine")
    new = svc.make(db, ravi, "mine")
    with pytest.raises(HTTPException):
        svc.ics(db, old)
    assert "VCALENDAR" in svc.ics(db, new)
    assert [f["active"] for f in svc.mine(db, ravi) if f["kind"] == "mine"] == [True]
    ravi.is_active = False
    db.commit()
    with pytest.raises(HTTPException):
        svc.ics(db, new)
    with pytest.raises(HTTPException):
        svc.ics(db, "not-a-token")


def test_routes(db):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.core.database import get_db
    from app.core.dependencies import get_current_user
    from app.routers import calendar_feeds as routes
    boss, ravi = world(db)
    api = FastAPI()
    api.state.limiter = __import__("app.core.rate_limit", fromlist=["limiter"]).limiter
    api.include_router(routes.router, prefix="/api")
    api.include_router(routes.public, prefix="/api")
    api.dependency_overrides[get_db] = lambda: db
    api.dependency_overrides[get_current_user] = lambda: ravi
    c = TestClient(api)
    r = c.post("/api/calendar-feeds", json={"kind": "mine"}).json()
    assert r["url"].endswith(".ics") and r["webcal"].startswith("webcal://")
    path = "/api/public/calendar/" + r["url"].rsplit("/", 1)[1]
    got = c.get(path)
    assert got.status_code == 200 and got.headers["content-type"].startswith("text/calendar") and "On leave" in got.text
    assert c.delete("/api/calendar-feeds/mine").json()["stopped"] == 1
    assert c.get(path).status_code == 404
    kinds = {f["kind"]: f for f in c.get("/api/calendar-feeds").json()}
    assert kinds["team"]["available"] is False and kinds["mine"]["active"] is False
