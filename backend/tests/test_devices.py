"""Phase 7 A: attendance devices, CCTV first.

Entry / exit / both / watch cameras, another site's camera, the 2-minute
de-duplication, unknown faces waiting for HR (and linking them), face pictures
and their retention, camera / machine health with outages and HR alerts, the
camera-down TimeGuard rule, ZKTeco / eSSL ADMS pushes and CSV imports.

    pytest tests/test_devices.py -v
"""
import base64
import os
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

from app.core.database import get_db
from app.models.attendance import AttendanceLog, AttendancePunch
from app.models.device import BiometricDevice, Camera, DeviceOutage, FaceAlias, UnmatchedFace
from app.models.location import Location
from app.models.notification import Notification
from app.routers import attendance_webhook as wh
from app.routers import devices as devices_router
from app.services import device_service, location_service, timeguard
from test_punches import db, make_employee  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit
KOLKATA = ZoneInfo("Asia/Kolkata")
DAY = date(2026, 11, 9)                 # a Monday
JPEG = base64.b64encode(b"\xff\xd8\xff\xe0" + b"0" * 200).decode()


@pytest.fixture
def clock(monkeypatch):
    state = {"now": datetime.combine(DAY, time(9, 0), KOLKATA)}
    monkeypatch.setattr(location_service, "utc_now", lambda: state["now"].astimezone(timezone.utc))

    def set_now(hh, mm=0, day=DAY):
        state["now"] = datetime.combine(day, time(hh, mm), KOLKATA)
    return set_now


@pytest.fixture(autouse=True)
def secret(monkeypatch, tmp_path):
    monkeypatch.setattr(wh, "WEBHOOK_SECRET", "s3cret")
    monkeypatch.setattr(device_service, "photo_dir", lambda: str(tmp_path))


def site(db, name="Head Office"):
    return db.query(Location).filter_by(name=name).one()


def camera(db, name, direction, loc=None, mid=None):
    c = Camera(name=name, location_id=(loc or site(db)).id, direction=direction, model_camera_id=mid or name,
               is_active=True)
    db.add(c)
    db.commit()
    return c


def worker(db, name="Ravi"):
    e = make_employee(db, name)
    e.email = f"{name.lower()}@company.com"
    db.commit()
    return e


def seen(db, email, cam=None, photo=None):
    return wh.user_detected(wh.DetectedUser(email=email, camera_id=cam, photo=photo), db=db, x_webhook_secret="s3cret")


# ── cameras and directions ──────────────────────────────────────────────────

def test_entry_and_exit_cameras(db, clock):
    ravi = worker(db)
    camera(db, "Gate in", "entry")
    camera(db, "Gate out", "exit")
    clock(9, 5)
    r = seen(db, ravi.email, "Gate in")
    assert r["punch"] == "check_in" and r["camera"] == "Gate in"
    clock(13, 0)                                             # through the entry gate again at lunch: no change
    r = seen(db, ravi.email, "Gate in")
    assert r["punch"] == "present"
    clock(14, 0)
    assert seen(db, ravi.email, "Gate out")["punch"] == "check_out"
    clock(18, 30)
    r = seen(db, ravi.email, "Gate out")
    log = db.query(AttendanceLog).filter_by(employee_id=ravi.id).one()
    assert (log.login_time.time(), log.logout_time.time()) == (time(9, 5), time(18, 30))
    p = db.query(AttendancePunch).filter_by(employee_id=ravi.id).order_by(AttendancePunch.id).all()
    assert {x.camera_id for x in p} == {c.id for c in db.query(Camera)}


def test_both_way_and_watch_only_cameras(db, clock):
    ravi = worker(db)
    camera(db, "Lobby", "both")
    camera(db, "Store room", "watch")
    clock(9, 0)
    assert seen(db, ravi.email, "Store room")["recorded"] is False          # watch only
    assert db.query(AttendanceLog).count() == 0
    assert seen(db, ravi.email, "Lobby")["punch"] == "check_in"
    clock(19, 0)
    assert seen(db, ravi.email, "Lobby")["punch"] == "check_out"            # by the shift's windows


def test_the_same_camera_within_two_minutes_is_one_punch(db, clock):
    ravi = worker(db)
    camera(db, "Gate in", "entry")
    clock(9, 0)
    seen(db, ravi.email, "Gate in", JPEG)
    clock(9, 1)
    r = seen(db, ravi.email, "Gate in", JPEG)
    assert r["duplicate"] is True
    assert db.query(AttendancePunch).count() == 1
    assert len(os.listdir(device_service.photo_dir())) >= 1


def test_another_sites_camera_is_flagged_unless_multi_site(db, clock):
    other = Location(name="Plant 2", timezone="Asia/Kolkata", is_active=True)
    db.add(other)
    db.commit()
    ravi, asha = worker(db), worker(db, "Asha")
    asha.multi_site = True
    db.commit()
    camera(db, "Plant 2 gate", "entry", loc=other)
    clock(9, 0)
    seen(db, ravi.email, "Plant 2 gate")
    seen(db, asha.email, "Plant 2 gate")
    p = {x.employee_id: x for x in db.query(AttendancePunch)}
    assert p[ravi.id].flagged and "other_site" in p[ravi.id].flag_codes
    assert not p[asha.id].flagged and p[ravi.id].location_id == other.id


def test_an_older_face_model_without_a_camera_still_works(db, clock):
    ravi = worker(db)
    clock(9, 0)
    assert seen(db, ravi.email)["punch"] == "check_in"


# ── unknown faces ───────────────────────────────────────────────────────────

def test_an_unknown_face_waits_for_hr_and_can_be_linked(db, clock):
    hr = make_employee(db, "HR", role="admin")
    ravi = worker(db)
    camera(db, "Gate in", "entry")
    clock(9, 3)
    r = seen(db, "r.kumar@contractor-co.com", "Gate in", JPEG)
    assert r["recorded"] is False and "Not matched" in r["reason"]
    assert db.query(AttendanceLog).count() == 0 and db.query(UnmatchedFace).count() == 1
    u = db.query(UnmatchedFace).one()
    out = devices_router.link_unmatched(u.id, devices_router.LinkIn(employee_id=ravi.id), request=None, db=db,
                                        current_user=hr)
    assert out["recorded"] == 1
    log = db.query(AttendanceLog).filter_by(employee_id=ravi.id).one()
    assert log.login_time.time() == time(9, 3)
    assert db.query(FaceAlias).one().employee_id == ravi.id
    clock(18, 0)                                              # from now on that e-mail is Ravi
    assert seen(db, "r.kumar@contractor-co.com", "Gate in")["employee_id"] == ravi.id


# ── pictures and retention ──────────────────────────────────────────────────

def test_face_pictures_are_kept_and_deleted_after_the_retention(db, clock):
    ravi = worker(db)
    camera(db, "Gate in", "entry")
    clock(9, 0)
    seen(db, ravi.email, "Gate in", JPEG)
    p = db.query(AttendancePunch).one()
    assert p.photo_path and os.path.exists(p.photo_path)
    assert device_service.save_photo("bm90IGEganBlZw==", "x") is None            # not a JPEG: not kept
    p.created_at = datetime(2026, 1, 1)
    db.commit()
    assert device_service.purge_photos(db, today=DAY) == 1
    db.refresh(p)
    assert p.photo_path is None


# ── health and outages ──────────────────────────────────────────────────────

def test_a_silent_camera_opens_an_outage_tells_hr_and_closes(db):
    hr = make_employee(db, "HR", role="admin")
    cam = camera(db, "Gate in", "entry", mid="c1")
    t0 = datetime(2026, 11, 9, 3, 0)                         # UTC
    listed = {"cameras": [{"id": "c1", "state": "running", "last_frame_at": t0.isoformat() + "+00:00"}]}
    device_service.check_health(db, now=t0 + timedelta(minutes=2), fetch=lambda s: listed)
    assert cam.offline_since is None
    device_service.check_health(db, now=t0 + timedelta(minutes=12), fetch=lambda s: listed)
    db.refresh(cam)
    assert cam.offline_since == t0 and db.query(DeviceOutage).one().ended_at is None
    assert any("Camera offline: Gate in" in n.title for n in db.query(Notification).filter_by(employee_id=hr.id))
    back = {"cameras": [{"id": "c1", "state": "running", "last_frame_at": (t0 + timedelta(minutes=40)).isoformat()}]}
    device_service.check_health(db, now=t0 + timedelta(minutes=41), fetch=lambda s: back)
    db.refresh(cam)
    assert cam.offline_since is None and db.query(DeviceOutage).one().ended_at == t0 + timedelta(minutes=41)
    assert any("back online" in n.title for n in db.query(Notification).filter_by(employee_id=hr.id))


def test_a_dead_server_makes_its_cameras_offline(db):
    cam = camera(db, "Gate in", "entry", mid="c1")
    cam.last_frame_at = datetime(2026, 11, 9, 3, 0)
    db.commit()

    def down(_):
        raise RuntimeError("connection refused")
    device_service.check_health(db, now=datetime(2026, 11, 9, 3, 30), fetch=down)
    db.refresh(cam)
    assert cam.state == "server_down" and cam.offline_since is not None


def test_timeguard_ties_a_missing_check_in_to_the_camera_outage(db, clock):
    ravi, asha = worker(db), worker(db, "Asha")
    cam = camera(db, "Gate in", "entry")
    clock(9, 50)                                              # the General shift starts at 10:00
    seen(db, asha.email, "Gate in")                           # Asha got through before it died
    db.add(DeviceOutage(camera_id=cam.id, location_id=cam.location_id,
                        started_at=datetime(2026, 11, 9, 4, 25), ended_at=datetime(2026, 11, 9, 5, 10)))  # 09:55-10:40 IST
    db.commit()
    out = timeguard.find_exceptions(db, None, DAY, DAY, DAY + timedelta(days=1))
    down = [e for e in out if e["rule"] == "camera_down"]
    assert [e["employee_id"] for e in down] == [ravi.id]
    assert "Gate in was offline 09:55–10:40" in down[0]["detail"]


# ── biometric machines ──────────────────────────────────────────────────────

def test_parse_attlog_and_csv():
    rows = device_service.parse_attlog("101\t2026-11-09 09:02:11\t0\t1\t0\t0\n\nbad line\n102\t2026-11-09 18:30:00\t1\t15")
    assert [(r["pin"], r["at"].hour, r["status"]) for r in rows] == [("101", 9, "0"), ("102", 18, "1")]
    rows, problems = device_service.parse_csv("Employee Code,LogDate,Direction\n101,09-11-2026 09:02,in\n,x,\n"
                                              "102,2026-11-09 18:30:00,out\n")
    assert [(r["pin"], r["direction"]) for r in rows] == [("101", "in"), ("102", "out")] and len(problems) == 1
    assert all(r["by_code"] for r in rows)                                   # an employee code, not a machine id
    assert device_service.parse_csv("User ID,DateTime\n7,2026-11-09 09:00\n")[0][0]["by_code"] is False
    assert device_service.parse_csv("a,b\n1,2\n")[0] == []


@pytest.fixture
def client(db):
    from app.main import app
    app.dependency_overrides[get_db] = lambda: db
    yield TestClient(app)
    app.dependency_overrides.pop(get_db, None)


def test_a_zkteco_machine_pushes_punches(db, client, clock):
    ravi = worker(db)
    ravi.device_user_id = "101"
    db.commit()
    clock(19, 0)
    hello = client.get("/iclock/cdata?SN=ZK123&options=all")
    assert hello.status_code == 200 and "GET OPTION FROM: ZK123" in hello.text and "ATTLOGStamp=9999" in hello.text
    m = db.query(BiometricDevice).filter_by(serial="ZK123").one()
    assert m.is_active is False                               # new: waits for HR
    body = "101\t2026-11-09 09:02:00\t0\t1\t0\t0\n101\t2026-11-09 18:31:00\t1\t1\t0\t0\n"
    assert client.post("/iclock/cdata?SN=ZK123&table=ATTLOG&Stamp=5", content=body).text == "OK: 2"
    assert db.query(AttendanceLog).count() == 0               # not counted while waiting
    m.is_active, m.location_id = True, site(db).id
    db.commit()
    assert "ATTLOGStamp=0" in client.get("/iclock/cdata?SN=ZK123&options=all").text    # resend everything
    assert client.post("/iclock/cdata?SN=ZK123&table=ATTLOG&Stamp=6", content=body).text == "OK: 2"
    log = db.query(AttendanceLog).filter_by(employee_id=ravi.id).one()
    assert (log.login_time.time(), log.logout_time.time()) == (time(9, 2), time(18, 31))
    assert {p.source for p in db.query(AttendancePunch)} == {"biometric"}
    assert client.get("/iclock/getrequest?SN=ZK123").text == "OK"
    db.refresh(m)
    assert m.attlog_stamp == "6" and m.last_seen_at is not None


def test_an_entry_machine_ignores_the_status_key(db, clock):
    ravi = worker(db)
    ravi.device_user_id = "7"
    m = BiometricDevice(serial="T1", name="Turnstile in", is_active=True, location_id=site(db).id, direction="entry")
    db.add(m)
    db.commit()
    clock(19, 0)
    device_service.machine_punch(db, m, "7", datetime(2026, 11, 9, 9, 0), "out")      # pressed "out" by mistake
    device_service.machine_punch(db, m, "7", datetime(2026, 11, 9, 12, 0), "out")
    log = db.query(AttendanceLog).filter_by(employee_id=ravi.id).one()
    assert log.login_time.time() == time(9, 0) and log.logout_time is None
    assert device_service.machine_punch(db, m, "999", datetime(2026, 11, 9, 9, 0), None)["recorded"] is False
    ravi.employee_code = "N4002"                                            # no machine id: matched by the code
    db.commit()
    assert device_service.machine_punch(db, None, "N4002", datetime(2026, 11, 9, 13, 0), None, True)["recorded"]
    assert device_service.machine_punch(db, m, "N4002", datetime(2026, 11, 9, 14, 0), None)["recorded"] is False


def test_an_exit_right_after_the_entry_is_not_a_repeat(db, clock):
    ravi = worker(db)
    camera(db, "Gate in", "entry")
    camera(db, "Gate out", "exit")
    clock(9, 0)
    seen(db, ravi.email, "Gate in")
    clock(9, 1)                                               # forgot something, walked straight out
    r = seen(db, ravi.email, "Gate out")
    assert r["duplicate"] is False and r["punch"] == "check_out"
