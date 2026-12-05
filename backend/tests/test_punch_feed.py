"""Live punch alerts and the daily camera log (2026-11-24).

    pytest tests/test_punch_feed.py -v
"""
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.models.attendance import AttendancePunch
from app.models.device import Camera
from app.models.location import Location
from app.routers import attendance as attendance_router
from app.services import punch_feed
from app.services.attendance_punch import PunchExtra, record_sighting
from test_punches import WEDNESDAY, at, clock, db, make_employee, punch  # noqa: F401

pytestmark = pytest.mark.unit


@pytest.fixture
def people(db):  # noqa: F811
    hr = make_employee(db, "HR", role="admin")
    boss = make_employee(db, "Boss", role="manager")
    sahil = make_employee(db, "Sahil", manager=boss)
    ansh = make_employee(db, "Ansh")
    return {"hr": hr, "boss": boss, "sahil": sahil, "ansh": ansh}


@pytest.fixture
def cams(db):  # noqa: F811
    site = db.query(Location).first()
    made = {d: Camera(name=n, location_id=site.id, direction=d, model_camera_id=m, is_active=True)
            for d, n, m in (("entry", "Check In", "m18"), ("exit", "Check Out", "m12"))}
    db.add_all(made.values())
    db.commit()
    return made


def seen(db, clock, who, hh, mm, camera, cams):  # noqa: F811
    clock(at(hh, mm))
    cam = cams[camera]
    return record_sighting(db, who, direction={"entry": "in", "exit": "out"}[camera],
                           device_id=cam.name, extra=PunchExtra(camera_id=cam.id))


def test_each_punch_keeps_what_it_did(db, clock, people, cams):  # noqa: F811
    s = people["sahil"]
    seen(db, clock, s, 9, 40, "exit", cams)
    seen(db, clock, s, 9, 50, "entry", cams)
    seen(db, clock, s, 18, 45, "exit", cams)
    punch(db, clock, people["ansh"], "in", 10)                    # the Punch page
    got = [(p.employee_id, p.outcome) for p in db.query(AttendancePunch).order_by(AttendancePunch.id)]
    assert got == [(s.id, "check_in"), (s.id, "present"), (s.id, "check_out"), (people["ansh"].id, "check_in")]


def test_live_starts_from_now_then_brings_check_ins_and_outs(db, clock, people, cams):  # noqa: F811
    seen(db, clock, people["sahil"], 9, 0, "entry", cams)                          # before the tab opened
    first = punch_feed.live(db, people["hr"], None)
    assert first["punches"] == [] and first["last_id"] > 0
    seen(db, clock, people["ansh"], 9, 40, "exit", cams)                            # first seen: check-in
    seen(db, clock, people["sahil"], 9, 45, "entry", cams)                          # again: "present", no alert
    seen(db, clock, people["sahil"], 18, 45, "exit", cams)
    nxt = punch_feed.live(db, people["hr"], first["last_id"])
    assert [(p["name"], p["outcome"], p["device"]["name"], p["time"]) for p in nxt["punches"]] == [
        ("Ansh", "check_in", "Check Out", "09:40"), ("Sahil", "check_out", "Check Out", "18:45")]
    assert punch_feed.live(db, people["hr"], nxt["last_id"])["punches"] == []      # nothing twice


def test_who_sees_whose_alerts(db, clock, people, cams):  # noqa: F811
    start = {k: punch_feed.live(db, people[k], None)["last_id"] for k in ("hr", "boss", "ansh")}
    seen(db, clock, people["sahil"], 9, 40, "entry", cams)
    seen(db, clock, people["ansh"], 9, 41, "entry", cams)
    names = lambda who: [p["name"] for p in punch_feed.live(db, people[who], start[who])["punches"]]
    assert names("hr") == ["Sahil", "Ansh"]
    assert names("boss") == ["Sahil"]                  # their team only
    assert names("ansh") == ["Ansh"]                   # themselves only
    mine = punch_feed.live(db, people["ansh"], start["ansh"])["punches"][0]
    assert mine["mine"] is True


def test_the_day_log_counts_each_camera(db, clock, people, cams):  # noqa: F811
    s = people["sahil"]
    for hh, mm, cam in ((9, 40, "exit"), (9, 50, "entry"), (13, 0, "exit"), (14, 0, "entry"), (18, 45, "exit")):
        seen(db, clock, s, hh, mm, cam, cams)
    log = punch_feed.camera_log(db, people["hr"], WEDNESDAY)
    assert (log["people"], log["sightings"]) == (1, 5)
    row = log["rows"][0]
    assert (row["name"], row["total"], row["first"], row["last"]) == ("Sahil", 5, "09:40:00", "18:45:00")
    per = {d["name"]: (d["count"], d["first"], d["last"]) for d in row["devices"]}
    assert per == {"Check Out": (3, "09:40:00", "18:45:00"), "Check In": (2, "09:50:00", "14:00:00")}
    assert row["check_in"] == {"time": "09:40:00", "device": {"kind": "camera", "id": cams["exit"].id, "name": "Check Out"}}
    assert row["check_out"]["time"] == "18:45:00" and row["check_out"]["device"]["name"] == "Check Out"
    assert [x["outcome"] for x in row["sightings"]] == ["check_in", "present", "check_out", "present", "check_out"]
    only_in = punch_feed.camera_log(db, people["hr"], WEDNESDAY, device=f"camera:{cams['entry'].id}")
    assert only_in["rows"][0]["total"] == 2
    assert {d["name"] for d in log["devices"]} == {"Check In", "Check Out"}


def test_the_day_log_and_selfies(db, clock, people, cams):  # noqa: F811
    punch(db, clock, people["ansh"], "in", 9, 30)
    seen(db, clock, people["ansh"], 18, 0, "exit", cams)
    row = punch_feed.camera_log(db, people["hr"], WEDNESDAY)["rows"][0]
    assert {d["name"]: d["count"] for d in row["devices"]} == {"Punch page": 1, "Check Out": 1}
    assert row["check_in"]["device"]["name"] == "Punch page" and row["check_out"]["device"]["name"] == "Check Out"
    assert punch_feed.camera_log(db, people["boss"], WEDNESDAY)["rows"] == []       # not the manager's team


def test_the_routes(db, clock, people, cams):  # noqa: F811
    api = FastAPI()
    api.include_router(attendance_router.router, prefix="/api")
    api.dependency_overrides[get_db] = lambda: db
    api.dependency_overrides[get_current_user] = lambda: people["hr"]
    c = TestClient(api)
    start = c.get("/api/attendance/live").json()["last_id"]
    seen(db, clock, people["sahil"], 9, 40, "entry", cams)
    got = c.get("/api/attendance/live", params={"after": start}).json()["punches"]
    assert got[0]["name"] == "Sahil" and got[0]["label"] == "checked in"
    log = c.get("/api/attendance/camera-log", params={"date": WEDNESDAY.isoformat()}).json()
    assert log["rows"][0]["devices"][0]["name"] == "Check In"
