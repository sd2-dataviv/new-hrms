"""CCTV as the main attendance (2026-11-23): the first time a camera sees someone in a day is their
check-in, WHICHEVER camera it is (entry or exit); later sightings at an exit camera move the check-out
to the latest one; an entry camera never moves the check-in later. Same for a person who also uses
the Punch page.

    pytest tests/test_camera_first_sighting.py -v
"""
from datetime import timezone
from zoneinfo import ZoneInfo

import pytest

from app.models.attendance import AttendanceLog
from app.models.device import Camera
from app.models.location import Location
from app.services.attendance_punch import PunchExtra, record_sighting
from test_punches import KOLKATA, at, clock, db, make_employee, punch  # noqa: F401

pytestmark = pytest.mark.unit


@pytest.fixture
def abhishek(db):  # noqa: F811
    return make_employee(db, "Abhishek")


@pytest.fixture
def cams(db):  # noqa: F811
    """Like the client's site: Check In = 192.168.0.18 (entry), Check Out = 192.168.0.12 (exit), at Head Office."""
    site = db.query(Location).first()
    made = {d: Camera(name=n, location_id=site.id, direction=d, model_camera_id=m, is_active=True)
            for d, n, m in (("entry", "Check In", "platform-81dac11a"), ("exit", "Check Out", "platform-0c69fef5"))}
    db.add_all(made.values())
    db.commit()
    return made


def seen(db, clock, who, hh, mm, camera, cams):  # noqa: F811
    """What the webhook does for a detection: the camera's direction and id (repeats are dropped by id)."""
    clock(at(hh, mm))
    cam = cams[camera]
    return record_sighting(db, who, direction={"entry": "in", "exit": "out"}[camera], extra=PunchExtra(camera_id=cam.id))


def day(db, who):  # noqa: F811
    log = db.query(AttendanceLog).filter_by(employee_id=who.id).one()
    hm = lambda t: t.strftime("%H:%M") if t else None
    return hm(log.login_time), hm(log.logout_time)


def test_first_seen_at_the_exit_camera_is_the_check_in(db, clock, abhishek, cams):  # noqa: F811
    r = seen(db, clock, abhishek, 9, 40, "exit", cams)
    assert r["punch"] == "check_in"
    assert day(db, abhishek) == ("09:40", None)


def test_first_seen_at_the_entry_camera_is_the_check_in(db, clock, abhishek, cams):  # noqa: F811
    assert seen(db, clock, abhishek, 9, 55, "entry", cams)["punch"] == "check_in"
    assert day(db, abhishek) == ("09:55", None)


def test_a_full_day_on_two_cameras(db, clock, abhishek, cams):  # noqa: F811
    seen(db, clock, abhishek, 9, 40, "exit", cams)                  # walks in past the exit camera first
    assert seen(db, clock, abhishek, 10, 0, "entry", cams)["punch"] == "present"     # the check-in stays 09:40
    assert seen(db, clock, abhishek, 13, 0, "exit", cams)["punch"] == "check_out"    # out for lunch
    seen(db, clock, abhishek, 14, 0, "entry", cams)
    seen(db, clock, abhishek, 18, 45, "exit", cams)                 # leaves: the check-out moves to the latest
    assert day(db, abhishek) == ("09:40", "18:45")


def test_the_same_camera_twice_in_a_row_is_one_punch(db, clock, abhishek, cams):  # noqa: F811
    seen(db, clock, abhishek, 9, 40, "exit", cams)
    r = seen(db, clock, abhishek, 9, 41, "exit", cams)              # within PUNCH_DEDUPE_MINUTES (2)
    assert r["duplicate"] is True
    assert day(db, abhishek) == ("09:40", None)


def test_an_earlier_sighting_reported_late_becomes_the_check_in(db, clock, abhishek, cams):  # noqa: F811
    seen(db, clock, abhishek, 10, 5, "entry", cams)
    clock(at(10, 30))
    earlier = at(9, 50).replace(tzinfo=ZoneInfo(KOLKATA)).astimezone(timezone.utc)
    record_sighting(db, abhishek, seen_at=earlier, direction="out", extra=PunchExtra(camera_id=cams["exit"].id))
    assert day(db, abhishek)[0] == "09:50"


def test_a_punch_page_check_in_is_kept_and_the_camera_checks_out(db, clock, abhishek, cams):  # noqa: F811
    punch(db, clock, abhishek, "in", 9, 30)                   # selfie on the Punch page
    assert seen(db, clock, abhishek, 9, 45, "exit", cams)["punch"] == "check_out"    # seen after: a check-out
    seen(db, clock, abhishek, 18, 30, "exit", cams)
    assert day(db, abhishek) == ("09:30", "18:30")
