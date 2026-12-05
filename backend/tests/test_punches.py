"""Phase 2: geofences, multiple in/out punches and breaks.

In-process unit tests on a throwaway in-memory SQLite DB with the clock pinned
through location_service.utc_now(), like test_shifts.py. The face model is
replaced by a stub, so /face/checkin runs end to end without one.

    pytest tests/test_punches.py -v
"""

import os

os.environ.setdefault("DATABASE_URL", "sqlite://")
os.environ.setdefault("SECRET_KEY", "unit-test")

import asyncio
import io
from datetime import date, datetime, time, timezone
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest
from fastapi import HTTPException, UploadFile
from pydantic import ValidationError
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import app.models  # noqa: F401
from app.core.database import Base
from app.models.attendance import AttendanceLog, AttendancePunch
from app.models.employee import Employee
from app.models.location import Location
from app.models.notification import Notification
from app.models.shift import Shift
from app.routers import attendance as attendance_router
from app.routers import face as face_router
from app.routers import locations as locations_router
from app.schemas.attendance import AttendanceDayEdit
from app.services import face_model, geofence, location_service
from app.services.attendance_punch import (
    day_state,
    punch_context,
    record_punch,
    record_sighting,
    worked_from_punches,
)
from app.services.shift_service import DEFAULT_POLICY

pytestmark = pytest.mark.unit

KOLKATA = "Asia/Kolkata"
WEDNESDAY = date(2026, 10, 14)
# HITEC City, Hyderabad, and points around it
SITE = (17.4474, 78.3762)
NEAR = (17.4480, 78.3765)       # ~75 m away
FAR = (17.4600, 78.3762)        # ~1.4 km north


def at(hh, mm=0, day=WEDNESDAY):
    return datetime(day.year, day.month, day.day, hh, mm)


@pytest.fixture
def db():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    session.add(Location(name="Head Office", timezone=KOLKATA, is_default=True, is_active=True))
    session.add(Shift(name="General", start_time=time(10), end_time=time(19), grace_minutes=30,
                      lunch_start=time(12), lunch_end=time(15), checkout_from=time(17),
                      half_day_minutes=240, overtime_after_minutes=540, overtime_multiplier=1.5,
                      holiday_ot_multiplier=1.5, weekly_offs=[6], is_default=True, is_active=True))
    session.commit()
    yield session
    session.close()
    engine.dispose()


@pytest.fixture
def clock(monkeypatch):
    def set_now(local_dt: datetime, tz: str = KOLKATA):
        instant = local_dt.replace(tzinfo=ZoneInfo(tz)).astimezone(timezone.utc)
        monkeypatch.setattr(location_service, "utc_now", lambda: instant)
    return set_now


def make_employee(db, name, role="employee", manager=None):
    emp = Employee(name=name, email=f"{name.lower()}@example.test", hashed_password="x", role=role,
                   reporting_manager_id=manager.id if manager else None)
    db.add(emp)
    db.commit()
    return emp


@pytest.fixture
def admin(db):
    return make_employee(db, "Admin", role="admin")


@pytest.fixture
def alice(db):
    return make_employee(db, "Alice")


def office(db) -> Location:
    return db.query(Location).filter_by(name="Head Office").one()


def fence(db, mode="strict", applies="both", radius=200, polygon=None):
    loc = office(db)
    loc.latitude, loc.longitude = SITE
    loc.radius_m, loc.geofence_mode, loc.geofence_applies_to, loc.polygon = radius, mode, applies, polygon
    db.commit()
    return loc


def punch(db, clock, emp, kind, hh, mm=0, gps=None, **kw):
    clock(at(hh, mm))
    ctx = punch_context(db, emp)
    geo = geofence.check(ctx.location, kind, *(gps or (None, None)), kw.pop("accuracy", None))
    return record_punch(db, ctx, kind, geo=geo,
                        gps={"lat": gps[0], "lng": gps[1]} if gps else None, **kw)


def P(kind, hh, mm=0):
    return SimpleNamespace(kind=kind, punched_at=at(hh, mm), id=None)


# ── Geofence maths ───────────────────────────────────────────────────────────

def test_haversine_matches_known_distances():
    assert geofence.haversine_m(0, 0, 1, 0) == pytest.approx(111_195, rel=1e-3)   # 1° of latitude
    assert geofence.haversine_m(*SITE, *SITE) == 0
    assert 60 < geofence.haversine_m(*SITE, *NEAR) < 90
    assert geofence.haversine_m(*SITE, *FAR) == pytest.approx(1401, abs=2)   # 0.0126° of latitude


def test_point_in_polygon():
    square = [[17.44, 78.37], [17.44, 78.38], [17.45, 78.38], [17.45, 78.37]]
    assert geofence.in_polygon(17.445, 78.375, square)
    assert not geofence.in_polygon(17.455, 78.375, square)
    assert not geofence.in_polygon(17.445, 78.385, square)


def test_check_modes_and_kinds(db):
    loc = fence(db, mode="off")
    off = geofence.check(loc, "in", *FAR, 10)
    assert not off.enforced and not off.refused and not off.flagged and off.distance_m > 1000

    fence(db, mode="strict")
    inside = geofence.check(loc, "in", *NEAR, 10)
    assert inside.inside and not inside.refused
    outside = geofence.check(loc, "in", *FAR, 10)
    assert outside.refused and "1.4 km from Head Office" in outside.problem
    # Breaks and sightings are never judged
    assert not geofence.check(loc, "break_start", *FAR, 10).refused
    assert not geofence.check(loc, "sighting", *FAR, 10).refused

    fence(db, mode="lenient")
    lenient = geofence.check(loc, "out", *FAR, 10)
    assert lenient.flagged and not lenient.refused


def test_applies_to_only_checks_that_punch(db):
    loc = fence(db, mode="strict", applies="in")
    assert geofence.check(loc, "in", *FAR, 10).refused
    assert not geofence.check(loc, "out", *FAR, 10).refused


def test_poor_accuracy_or_no_gps_is_not_a_location(db):
    loc = fence(db, mode="strict")
    vague = geofence.check(loc, "in", *SITE, geofence.MAX_ACCURACY_M + 1)
    assert vague.refused and "not precise enough" in vague.problem
    none = geofence.check(loc, "in", None, None, None)
    assert none.refused and "location is needed" in none.problem


def test_polygon_overrides_the_circle(db):
    # An area north of the centre: FAR is inside it although 1.4 km from the centre.
    area = [[17.455, 78.370], [17.455, 78.382], [17.465, 78.382], [17.465, 78.370]]
    loc = fence(db, mode="strict", radius=50, polygon=area)
    assert geofence.check(loc, "in", *FAR, 10).inside
    assert geofence.check(loc, "in", *SITE, 10).refused   # the centre itself is outside the area


# ── Worked time and state from punches ───────────────────────────────────────

def test_state_follows_explicit_punches_only():
    assert day_state([]) == "out"
    assert day_state([P("in", 9)]) == "in"
    assert day_state([P("in", 9), P("break_start", 13)]) == "break"
    assert day_state([P("in", 9), P("break_start", 13), P("break_end", 13, 30)]) == "in"
    assert day_state([P("in", 9), P("out", 18)]) == "out"
    assert day_state([P("sighting", 9)]) == "out"


def test_worked_is_pairs_minus_breaks():
    day = [P("in", 9), P("break_start", 13), P("break_end", 13, 45), P("out", 18)]
    assert worked_from_punches(day) == 9 * 60 - 45
    split = [P("in", 9), P("out", 12), P("in", 14), P("out", 18, 30)]
    assert worked_from_punches(split) == 3 * 60 + 4 * 60 + 30
    # Still in: the open stretch doesn't count yet
    assert worked_from_punches([P("in", 9)]) is None
    assert worked_from_punches([P("in", 9), P("out", 12), P("in", 14)]) == 180
    # Punched out while on a break: the break ends there
    assert worked_from_punches([P("in", 9), P("break_start", 17), P("out", 18)]) == 8 * 60


def test_auto_break_only_without_a_punched_break():
    policy = DEFAULT_POLICY.__class__(**{**DEFAULT_POLICY.__dict__, "auto_break_minutes": 30})
    assert worked_from_punches([P("in", 9), P("out", 18)], policy) == 9 * 60 - 30
    with_break = [P("in", 9), P("break_start", 13), P("break_end", 13, 10), P("out", 18)]
    assert worked_from_punches(with_break, policy) == 9 * 60 - 10
    assert worked_from_punches([P("in", 9), P("out", 11)], policy) == 120   # under a half day: no deduction


# ── Recording punches ────────────────────────────────────────────────────────

def test_a_full_day_of_punches(db, clock, alice):
    r = punch(db, clock, alice, "in", 10, 10)
    assert r["state"] == "in" and r["allowed"] == ["break_start", "out"] and r["status"] == "present"
    r = punch(db, clock, alice, "break_start", 13, 0)
    assert r["state"] == "break" and r["lunch_time"].endswith("13:00:00")
    punch(db, clock, alice, "break_end", 13, 40)
    r = punch(db, clock, alice, "out", 19, 5)
    assert r["state"] == "out" and r["allowed"] == ["in"]
    assert r["worked_minutes"] == (19 * 60 + 5 - 10 * 60 - 10) - 40
    log = db.query(AttendanceLog).filter_by(employee_id=alice.id).one()
    assert [p.kind for p in log.punches] == ["in", "break_start", "break_end", "out"]
    assert log.login_time == at(10, 10) and log.logout_time == at(19, 5)


def test_wrong_order_is_refused(db, clock, alice):
    clock(at(10))
    with pytest.raises(ValueError):
        record_punch(db, punch_context(db, alice), "out")
    punch(db, clock, alice, "in", 10)
    with pytest.raises(ValueError):
        record_punch(db, punch_context(db, alice), "in")


def test_second_stint_keeps_first_in_and_moves_last_out(db, clock, alice):
    punch(db, clock, alice, "in", 10)
    punch(db, clock, alice, "out", 11)
    r = punch(db, clock, alice, "in", 18)
    assert r["login_time"].endswith("10:00:00") and r["state"] == "in"
    r = punch(db, clock, alice, "out", 19)
    assert r["logout_time"].endswith("19:00:00")
    # 2 hours worked from the pairs: a half day although 10:00-19:00 spans 9 hours
    assert r["worked_minutes"] == 120 and r["status"] == "half_day"


def test_late_is_the_first_in(db, clock, alice):
    assert punch(db, clock, alice, "in", 10, 45)["status"] == "late"


def test_strict_fence_refusal_is_the_callers_job_but_lenient_flags_and_alerts(db, clock, admin, alice):
    fence(db, mode="lenient")
    r = punch(db, clock, alice, "in", 10, gps=FAR, accuracy=12)
    assert r["record"]["flagged"] and r["record"]["inside_geofence"] is False
    assert r["record"]["distance_m"] > 1000
    notes = db.query(Notification).filter_by(employee_id=admin.id, category="attendance").all()
    assert len(notes) == 1 and "flagged" in notes[0].title and "1.4 km" in notes[0].message


def test_flag_goes_to_the_manager_when_there_is_one(db, clock, admin):
    boss = make_employee(db, "Boss", role="manager")
    carl = make_employee(db, "Carl", manager=boss)
    fence(db, mode="lenient")
    punch(db, clock, carl, "in", 10, gps=FAR, accuracy=12)
    assert db.query(Notification).filter_by(employee_id=boss.id).count() == 1
    assert db.query(Notification).filter_by(employee_id=admin.id).count() == 0


def test_inside_punch_is_not_flagged(db, clock, admin, alice):
    fence(db, mode="lenient")
    r = punch(db, clock, alice, "in", 10, gps=NEAR, accuracy=12)
    assert not r["record"]["flagged"] and r["record"]["inside_geofence"] is True
    assert db.query(Notification).count() == 0


def test_sighting_is_kept_as_a_punch_row_but_does_not_change_state(db, clock, alice):
    clock(at(10, 5))
    r = record_sighting(db, alice)
    assert r["punch"] == "check_in" and r["state"] == "out"
    row = db.query(AttendancePunch).one()
    assert row.kind == "sighting" and row.source == "camera"
    # The /punch page can still punch in; the earlier sighting stays the check-in
    r = punch(db, clock, alice, "in", 10, 20)
    assert r["login_time"].endswith("10:05:00") and r["state"] == "in"


def test_hr_edit_drops_the_punch_pair_time(db, clock, admin, alice):
    punch(db, clock, alice, "in", 10)
    punch(db, clock, alice, "out", 11)
    clock(at(20))
    attendance_router.edit_attendance_day(
        AttendanceDayEdit(employee_id=alice.id, date=WEDNESDAY, login_time="10:00", lunch_time=None, logout_time="19:00"),
        request=None, db=db, current_user=admin)
    log = db.query(AttendanceLog).filter_by(employee_id=alice.id).one()
    assert log.worked_minutes is None and not log.is_half_day
    assert len(log.punches) == 2   # the evidence stays


def test_day_rows_carry_the_punches(db, clock, admin, alice):
    fence(db, mode="lenient")
    punch(db, clock, alice, "in", 10, gps=FAR, accuracy=5)
    row = next(r for r in attendance_router._day_rows(db, [alice], WEDNESDAY) if r["employee_id"] == alice.id)
    assert row["flagged"] and row["state"] == "in"
    assert row["punches"][0]["kind"] == "in" and row["punches"][0]["lat"] == FAR[0]


def test_punch_state_endpoint(db, clock, alice):
    fence(db, mode="strict", radius=150)
    punch(db, clock, alice, "in", 10, gps=NEAR, accuracy=5)
    clock(at(11))
    state = attendance_router.get_punch_state(db=db, current_user=alice)
    assert state["state"] == "in" and state["allowed"] == ["break_start", "out"]
    assert state["site"]["radius_m"] == 150 and state["site"]["geofence_mode"] == "strict"
    assert state["shift"]["name"] == "General" and state["check_in"] == "10:00"
    assert len(state["punches"]) == 1


# ── /face/checkin end to end (stub model) ────────────────────────────────────

@pytest.fixture
def model(monkeypatch):
    calls = []

    def recognize(db, photo):
        calls.append(photo)
        return {"faces": [{"label": "x", "score": 0.9, "recognised": True,
                           "employee": {"email": model.email, "name": "x"}}]}
    monkeypatch.setattr(face_model, "recognize", recognize)
    model.calls = calls
    return model


def checkin(db, user, **form):
    upload = UploadFile(file=io.BytesIO(b"jpeg-bytes"), filename="me.jpg")
    defaults = dict(kind=None, lat=None, lng=None, accuracy=None, device_id=None, client_uuid=None,
                    captured_at=None, sent_at=None)
    return asyncio.run(face_router.checkin(request=None, image=upload, db=db, current_user=user,
                                           **{**defaults, **form}))


def test_checkin_strict_outside_is_refused_before_the_face_check(db, clock, alice, model):
    model.email = alice.email
    fence(db, mode="strict")
    clock(at(10))
    with pytest.raises(HTTPException) as err:
        checkin(db, alice, kind="in", lat=FAR[0], lng=FAR[1], accuracy=10)
    assert err.value.status_code == 403 and "from Head Office" in err.value.detail
    assert model.calls == [] and db.query(AttendancePunch).count() == 0


def test_checkin_inside_records_the_punch(db, clock, alice, model):
    model.email = alice.email
    fence(db, mode="strict")
    clock(at(10))
    r = checkin(db, alice, kind="in", lat=NEAR[0], lng=NEAR[1], accuracy=10)
    assert r["punch"] == "in" and r["record"]["inside_geofence"] and r["score"] == 0.9
    assert r["record"]["face_score"] == 0.9 and r["record"]["source"] == "selfie"


def test_checkin_wrong_order_is_409(db, clock, alice, model):
    model.email = alice.email
    clock(at(10))
    with pytest.raises(HTTPException) as err:
        checkin(db, alice, kind="break_start")
    assert err.value.status_code == 409 and "not punched in" in err.value.detail


def test_checkin_same_client_uuid_is_recorded_once(db, clock, alice, model):
    model.email = alice.email
    clock(at(10))
    first = checkin(db, alice, kind="in", client_uuid="abcd-1234-efgh")
    again = checkin(db, alice, kind="in", client_uuid="abcd-1234-efgh")
    assert not first["duplicate"] and again["duplicate"]
    assert db.query(AttendancePunch).count() == 1


def test_checkin_without_kind_is_a_sighting_but_still_fenced(db, clock, alice, model):
    model.email = alice.email
    fence(db, mode="strict")
    clock(at(10))
    # First photo of the day would be the check-in: judged like a punch in
    with pytest.raises(HTTPException) as err:
        checkin(db, alice, lat=FAR[0], lng=FAR[1], accuracy=10)
    assert err.value.status_code == 403
    r = checkin(db, alice, lat=NEAR[0], lng=NEAR[1], accuracy=10)
    assert r["punch"] == "check_in" and db.query(AttendancePunch).one().kind == "sighting"


def test_checkin_needs_both_coordinates(db, clock, alice, model):
    model.email = alice.email
    with pytest.raises(HTTPException) as err:
        checkin(db, alice, kind="in", lat=17.0)
    assert err.value.status_code == 422


# ── Location geofence settings ───────────────────────────────────────────────

def test_location_geofence_validation(db, admin):
    loc = office(db)
    with pytest.raises(HTTPException) as err:
        locations_router.update_location(loc.id, locations_router.LocationUpdate(geofence_mode="strict"),
                                         request=None, db=db, current_user=admin)
    assert err.value.status_code == 400 and "position on the map" in err.value.detail
    db.rollback()

    out = locations_router.update_location(
        loc.id, locations_router.LocationUpdate(latitude=SITE[0], longitude=SITE[1], radius_m=120,
                                                geofence_mode="lenient", geofence_applies_to="in"),
        request=None, db=db, current_user=admin)
    assert out["geofence_mode"] == "lenient" and out["radius_m"] == 120 and out["latitude"] == SITE[0]

    with pytest.raises(ValidationError):
        locations_router.LocationUpdate(radius_m=5)
    with pytest.raises(ValidationError):
        locations_router.LocationUpdate(polygon=[[1, 2], [3, 4]])
    with pytest.raises(ValidationError):
        locations_router.LocationUpdate(geofence_mode="sometimes")
    # An empty polygon clears it
    assert locations_router.LocationUpdate(polygon=[]).polygon is None
