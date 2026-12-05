"""Attendance timing rules: punch windows, late / half-day / overtime, and
per-location timezones (stored and judged as the office's local time, shown
in 24-hour format).

In-process unit tests on a throwaway in-memory SQLite DB: no live backend and
no real database are touched. The clock is pinned by patching
location_service.utc_now(), so the real timezone conversion is exercised.

    pytest tests/test_attendance_timing.py -v
"""

import os

# app.core.config needs these to import; this module never uses the app's own
# engine (it builds its own SQLite one below), so the values are inert.
os.environ.setdefault("DATABASE_URL", "sqlite://")
os.environ.setdefault("SECRET_KEY", "unit-test")

from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo

import pytest
from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import app.models  # noqa: F401  (registers every mapper the relationships need)
from app.core.database import Base
from app.models.attendance import AttendanceLog
from app.models.employee import Employee
from app.models.location import Location
from app.routers import attendance as attendance_router
from app.routers import employees as employees_router
from app.routers import locations as locations_router
from app.schemas.attendance import AttendanceLogCreate
from app.schemas.employee import EmployeeUpdate
from app.services import location_service
from app.services.attendance_punch import attendance_flags, record_sighting

pytestmark = pytest.mark.unit

WEDNESDAY = date(2026, 10, 14)
SATURDAY = date(2026, 10, 17)
SUNDAY = date(2026, 10, 18)
KOLKATA, DUBAI, NEW_YORK = "Asia/Kolkata", "Asia/Dubai", "America/New_York"


def at(hh: int, mm: int = 0, ss: int = 0, day: date = WEDNESDAY) -> datetime:
    """Local wall-clock time on `day` (naive, as punches are stored)."""
    return datetime(day.year, day.month, day.day, hh, mm, ss)


@pytest.fixture
def db():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    yield session
    session.close()
    engine.dispose()


@pytest.fixture
def head_office(db):
    """The migration's seed: default location in Asia/Kolkata."""
    loc = Location(name="Head Office", timezone=KOLKATA, is_default=True, is_active=True)
    db.add(loc)
    db.commit()
    return loc


@pytest.fixture
def dubai(db):
    loc = Location(name="Dubai Office", timezone=DUBAI, is_default=False, is_active=True)
    db.add(loc)
    db.commit()
    return loc


def make_employee(db, name, location=None, role="employee"):
    emp = Employee(name=name, email=f"{name.lower()}@example.test", hashed_password="x", role=role,
                   location_id=location.id if location else None)
    db.add(emp)
    db.commit()
    return emp


@pytest.fixture
def admin(db, head_office):
    return make_employee(db, "Admin", role="admin")


@pytest.fixture
def clock(monkeypatch):
    """clock(local_dt, tz) pins 'now' to the instant `local_dt` is in `tz`."""
    def set_now(local_dt: datetime, tz: str = KOLKATA):
        instant = local_dt.replace(tzinfo=ZoneInfo(tz)).astimezone(timezone.utc)
        monkeypatch.setattr(location_service, "utc_now", lambda: instant)
    return set_now


def log_for(db, emp, day=WEDNESDAY) -> AttendanceLog:
    return db.query(AttendanceLog).filter_by(employee_id=emp.id, date=day).one()


# ── Face punches: which column a sighting fills ──────────────────────────────

def test_first_sighting_is_check_in_then_lunch_then_checkout(db, admin, clock):
    clock(at(9, 10))
    assert record_sighting(db, admin)["punch"] == "check_in"
    clock(at(11, 0))
    assert record_sighting(db, admin)["punch"] == "present"
    clock(at(12, 30))
    assert record_sighting(db, admin)["punch"] == "lunch"
    clock(at(13, 45))
    r = record_sighting(db, admin)
    assert r["punch"] == "lunch" and r["already_recorded"] is True   # first in window wins
    clock(at(15, 30))
    assert record_sighting(db, admin)["punch"] == "present"
    clock(at(17, 5))
    assert record_sighting(db, admin)["punch"] == "check_out"
    clock(at(18, 40))
    record_sighting(db, admin)                                        # latest check-out wins

    log = log_for(db, admin)
    assert log.login_time == at(9, 10)
    assert log.lunch_time == at(12, 30)
    assert log.logout_time == at(18, 40)


def test_first_sighting_after_checkout_start_is_still_check_in(db, admin, clock):
    clock(at(18, 0))
    assert record_sighting(db, admin)["punch"] == "check_in"
    clock(at(18, 30))
    assert record_sighting(db, admin)["punch"] == "check_out"


def seen(local_dt: datetime, tz: str = KOLKATA) -> datetime:
    """`local_dt` in `tz` as the aware time the model sends as seen_at."""
    return local_dt.replace(tzinfo=ZoneInfo(tz))


def test_late_report_of_an_earlier_sighting_moves_check_in_earlier(db, admin, clock):
    clock(at(9, 40))
    record_sighting(db, admin)                                  # seen live at 09:40
    r = record_sighting(db, admin, seen(at(9, 5)))              # identified later: on camera at 09:05
    assert r["punch"] == "check_in"
    log = log_for(db, admin)
    assert log.login_time == at(9, 5) and log.is_late is False


def test_late_reports_keep_first_lunch_and_latest_check_out(db, admin, clock):
    clock(at(18, 45))
    for hh, mm in [(9, 0), (12, 50), (18, 30), (12, 20)]:
        record_sighting(db, admin, seen(at(hh, mm)))
    r = record_sighting(db, admin, seen(at(17, 30)))            # before the check-out: no change
    assert r["punch"] == "check_out" and r["already_recorded"] is True
    log = log_for(db, admin)
    assert (log.login_time, log.lunch_time, log.logout_time) == (at(9, 0), at(12, 20), at(18, 30))


def test_late_report_is_filed_under_the_day_it_was_seen(db, admin, clock):
    clock(datetime(2026, 10, 15, 0, 20))                        # just after midnight
    r = record_sighting(db, admin, seen(at(23, 50)))            # on camera the evening before
    assert r["date"] == "2026-10-14" and log_for(db, admin).login_time == at(23, 50)


def test_webhook_seen_at_must_be_recent_and_carry_an_offset(clock):
    from fastapi import HTTPException
    from app.routers.attendance_webhook import _seen_at

    clock(at(10, 0))
    assert _seen_at(None) is None
    assert _seen_at("2026-10-14T09:05:00+05:30") == seen(at(9, 5))
    assert _seen_at("2026-10-14T10:03:00+05:30") == seen(at(10, 0))   # clock drift: capped at now
    for bad in ["2026-10-14T09:05:00", "yesterday", "2026-10-14T10:30:00+05:30", "2026-10-12T09:00:00+05:30"]:
        with pytest.raises(HTTPException) as err:
            _seen_at(bad)
        assert err.value.status_code == 422, bad


def test_punch_is_filed_under_the_local_day(db, admin, clock):
    clock(datetime(2026, 10, 15, 0, 30))      # 00:30 IST = 19:00 UTC the day before
    r = record_sighting(db, admin)
    assert (r["date"], r["timezone"]) == ("2026-10-15", KOLKATA)


# ── Per-location timezone ────────────────────────────────────────────────────

def test_each_employee_is_judged_in_their_own_office_time(db, head_office, dubai, clock):
    india = make_employee(db, "Priya")                  # no location -> default (Kolkata)
    gulf = make_employee(db, "Omar", location=dubai)
    clock(at(9, 20), DUBAI)                             # same instant: 09:20 Dubai = 10:50 IST

    r_gulf = record_sighting(db, gulf)
    r_india = record_sighting(db, india)

    assert (r_gulf["timezone"], r_gulf["login_time"], r_gulf["status"]) == (DUBAI, "2026-10-14T09:20:00", "present")
    assert (r_india["timezone"], r_india["login_time"], r_india["status"]) == (KOLKATA, "2026-10-14T10:50:00", "late")


def test_lunch_and_checkout_windows_use_local_time(db, head_office, dubai, clock):
    gulf = make_employee(db, "Omar", location=dubai)
    clock(at(9, 0), DUBAI)
    record_sighting(db, gulf)
    clock(at(12, 15), DUBAI)                            # 13:45 IST, but lunch is by Dubai time
    assert record_sighting(db, gulf)["punch"] == "lunch"
    clock(at(16, 45), DUBAI)                            # 18:15 IST: not yet check-out in Dubai
    assert record_sighting(db, gulf)["punch"] == "present"
    clock(at(17, 0), DUBAI)
    assert record_sighting(db, gulf)["punch"] == "check_out"


def test_calendar_day_follows_the_location(db, head_office, clock):
    ny = Location(name="New York", timezone=NEW_YORK, is_active=True)
    db.add(ny)
    db.commit()
    us = make_employee(db, "Sam", location=ny)
    india = make_employee(db, "Priya")
    clock(datetime(2026, 10, 14, 20, 0), "UTC")         # 16:00 Oct 14 in NY, 01:30 Oct 15 in India
    assert record_sighting(db, us)["date"] == "2026-10-14"
    assert record_sighting(db, india)["date"] == "2026-10-15"


def test_inactive_location_falls_back_to_default(db, head_office, dubai):
    gulf = make_employee(db, "Omar", location=dubai)
    dubai.is_active = False
    db.commit()
    assert location_service.timezone_for(db, gulf) == KOLKATA


def test_no_locations_at_all_falls_back_to_kolkata(db):
    emp = make_employee(db, "Solo")
    assert location_service.timezone_for(db, emp) == location_service.FALLBACK_TIMEZONE == KOLKATA


# ── Late ─────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("login, late", [
    (at(10, 30, 0), False),
    (at(10, 30, 1), True),
    (at(10, 0), False),
    (at(9, 30), False),
    (at(11, 15), True),
])
def test_late_threshold_is_1030_local(login, late):
    assert attendance_flags(WEDNESDAY, login, None, 0, False)[0] is late


def test_saturday_is_a_working_day_for_late():
    assert attendance_flags(SATURDAY, at(11, 0, day=SATURDAY), None, 0, False)[0] is True


def test_never_late_on_weekend_or_holiday():
    assert attendance_flags(SUNDAY, at(11, 0, day=SUNDAY), None, 0, False)[0] is False
    assert attendance_flags(WEDNESDAY, at(11, 0), None, 0, True)[0] is False


# ── Half day / overtime ──────────────────────────────────────────────────────

def test_no_checkout_yet_is_not_judged_half_day():
    _, half, ot, _ = attendance_flags(WEDNESDAY, at(9, 0), None, 0, False)
    assert (half, ot) == (False, 0)


def test_face_span_under_four_hours_is_half_day(db, admin, clock):
    clock(at(14, 0))
    record_sighting(db, admin)                # check-in
    clock(at(17, 30))
    r = record_sighting(db, admin)            # check-out after 3h30
    assert r["status"] == "half_day"          # half_day outranks late in AttendanceLog.status
    log = log_for(db, admin)
    assert (log.is_late, log.is_half_day) == (True, True)
    assert log.active_minutes in (0, None)    # the agent's field is not touched


def test_face_span_over_nine_hours_is_overtime(db, admin, clock):
    clock(at(9, 0))
    record_sighting(db, admin)
    clock(at(19, 0))                          # 10h span -> 60 min beyond 9h
    record_sighting(db, admin)
    log = log_for(db, admin)
    assert (log.is_half_day, log.overtime_minutes, log.status) == (False, 60, "present")


def test_desktop_agent_active_minutes_outrank_the_span():
    # 9:00 -> 19:00 is 10h, but the agent says only 200 active minutes.
    _, half, ot, _ = attendance_flags(WEDNESDAY, at(9, 0), at(19, 0), 200, False)
    assert (half, ot) == (True, 0)


def test_no_overtime_on_weekend():
    _, half, ot, _ = attendance_flags(SUNDAY, at(8, 0, day=SUNDAY), at(20, 0, day=SUNDAY), 0, False)
    assert (half, ot) == (False, 0)


def test_saturday_earns_overtime_like_any_working_day():
    _, half, ot, weekend = attendance_flags(SATURDAY, at(8, 0, day=SATURDAY), at(20, 0, day=SATURDAY), 0, False)
    assert (half, ot, weekend) == (False, 180, False)


# ── Manual / desktop-agent /attendance/log ───────────────────────────────────

def test_manual_0900_entry_is_not_late(db, admin):
    # The form posts the typed local time; it used to be shifted +5:30 to 14:30.
    log = attendance_router.log_attendance(
        AttendanceLogCreate(employee_id=admin.id, date=WEDNESDAY, login_time=at(9, 0)),
        db=db, current_user=admin,
    )
    assert log.is_late is False
    assert log.is_half_day is False           # no check-out / active minutes yet


def test_manual_full_day_via_form(db, admin):
    log = attendance_router.log_attendance(
        AttendanceLogCreate(employee_id=admin.id, date=WEDNESDAY,
                            login_time=at(10, 45), lunch_time=at(13, 0), logout_time=at(18, 0)),
        db=db, current_user=admin,
    )
    assert (log.is_late, log.is_half_day, log.status) == (True, False, "late")


def test_partial_update_keeps_stored_checkin_late_flag(db, admin):
    attendance_router.log_attendance(
        AttendanceLogCreate(employee_id=admin.id, date=WEDNESDAY, login_time=at(10, 45)),
        db=db, current_user=admin,
    )
    log = attendance_router.log_attendance(          # later save with check-out only
        AttendanceLogCreate(employee_id=admin.id, date=WEDNESDAY, logout_time=at(18, 30)),
        db=db, current_user=admin,
    )
    assert log.login_time == at(10, 45)
    assert log.is_late is True


# ── Daily punches table ──────────────────────────────────────────────────────

def test_daily_punches_are_24_hour_with_location(db, admin, dubai):
    gulf = make_employee(db, "Omar", location=dubai)
    db.add_all([
        AttendanceLog(employee_id=admin.id, date=WEDNESDAY, login_time=at(9, 5), logout_time=at(18, 40)),
        AttendanceLog(employee_id=gulf.id, date=WEDNESDAY, login_time=at(8, 55), lunch_time=at(13, 0)),
    ])
    db.commit()
    out = attendance_router.get_daily_punches(day=WEDNESDAY, db=db, current_user=admin)
    rows = {p["name"]: p for p in out["punches"]}
    assert (rows["Admin"]["check_in"], rows["Admin"]["check_out"]) == ("09:05", "18:40")
    assert (rows["Admin"]["location"], rows["Admin"]["timezone"]) == ("Head Office", KOLKATA)
    assert (rows["Omar"]["check_in"], rows["Omar"]["lunch"]) == ("08:55", "13:00")
    assert (rows["Omar"]["location"], rows["Omar"]["timezone"]) == ("Dubai Office", DUBAI)


def test_daily_punches_defaults_to_the_viewers_local_day(db, admin, clock):
    db.add(AttendanceLog(employee_id=admin.id, date=date(2026, 10, 15), login_time=datetime(2026, 10, 15, 0, 20)))
    db.commit()
    clock(datetime(2026, 10, 15, 1, 0))       # 01:00 IST; the UTC date is still the 14th
    out = attendance_router.get_daily_punches(day=None, db=db, current_user=admin)
    assert out["date"] == "2026-10-15"
    assert out["count"] == 1


# ── Locations admin ──────────────────────────────────────────────────────────

def test_location_rejects_unknown_timezone():
    with pytest.raises(ValidationError):
        locations_router.LocationIn(name="Mars Base", timezone="Mars/Olympus")


def test_only_one_default_location(db, admin, dubai):
    locations_router.update_location(dubai.id, locations_router.LocationUpdate(is_default=True),
                                     request=None, db=db, current_user=admin)
    defaults = db.query(Location).filter(Location.is_default == True).all()  # noqa: E712
    assert [d.name for d in defaults] == ["Dubai Office"]


def test_cannot_deactivate_default_or_occupied_location(db, admin, head_office, dubai):
    make_employee(db, "Omar", location=dubai)
    for loc in (head_office, dubai):
        with pytest.raises(HTTPException) as exc:
            locations_router.update_location(loc.id, locations_router.LocationUpdate(is_active=False),
                                             request=None, db=db, current_user=admin)
        assert exc.value.status_code == 400


def test_employee_cannot_be_put_in_an_inactive_location(db, admin, dubai):
    emp = make_employee(db, "Priya")
    dubai.is_active = False
    db.commit()
    with pytest.raises(HTTPException) as exc:
        employees_router.update_employee(emp.id, EmployeeUpdate(location_id=dubai.id), db=db, current_user=admin)
    assert exc.value.status_code == 400


def test_non_admin_cannot_change_own_location(db, head_office, dubai):
    emp = make_employee(db, "Priya")
    with pytest.raises(HTTPException) as exc:                 # stage 7: refused, not dropped in silence
        employees_router.update_employee(emp.id, EmployeeUpdate(location_id=dubai.id), db=db, current_user=emp)
    assert exc.value.status_code == 403
    db.refresh(emp)
    assert emp.location_id is None
