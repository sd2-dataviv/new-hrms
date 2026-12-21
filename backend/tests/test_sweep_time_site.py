"""2026-12-08 QA sweep, time and site: the fixes for H1-H6, M1-M21, the lows, and the coordinator's
follow-ups (day edits vs final payroll, half-day leave on Timesheets, the face camera address and live
view, overtime money on the factory dashboard).

    pytest -m unit tests/test_sweep_time_site.py
"""
import os

os.environ.setdefault("DATABASE_URL", "sqlite://")
os.environ.setdefault("SECRET_KEY", "unit-test")

from datetime import date, datetime, time, timedelta, timezone
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest
from fastapi import Depends, FastAPI, HTTPException
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import app.models  # noqa: F401
from app.core.database import Base, get_db
from app.core.errors import AppError
from app.models.agency import Agency
from app.models.attendance import AttendanceLog, AttendancePunch
from app.models.audit_log import AuditLog
from app.models.device import BiometricDevice
from app.models.employee import Employee
from app.models.field import FieldStaff, FieldZone
from app.models.holiday import Holiday
from app.models.leave import LeaveRequest
from app.models.location import Location
from app.models.notification import Notification
from app.models.org import HRScope, LegalEntity
from app.models.payroll import PayrollRecord
from app.models.shift import Shift, ShiftAssignment
from app.models.shopfloor import CanteenMeal, EmployeeSkill, PieceRate, PPEIssue, SafetyIncident, Skill
from app.models.timesheet import AttendanceCorrection, TimesheetSignoff
from app.routers import corrections as corr
from app.routers import devices as devices_router
from app.routers import face as face_router
from app.routers import holidays as holidays_router
from app.routers import overtime as ot
from app.routers import shifts as shifts_router
from app.routers import shopfloor as sf
from app.routers import timeguard as tg
from app.routers import timesheets as ts
from app.services import (device_service, face_events, face_model, factory_dashboard, field as field_svc,
                          field_live, location_service, org_scope, timesheet_service)
from app.services.day_edit import DayEditError, apply_day_times

pytestmark = pytest.mark.unit

IST = "Asia/Kolkata"
NOW_LOCAL = datetime(2026, 11, 18, 10, 0)        # a Wednesday; October has ended
OCT_DAY = date(2026, 10, 20)           # a Tuesday inside the 31-day correction window


# ─────────────────────────────────────────────────────────────── the company

@pytest.fixture
def org(monkeypatch):
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine)()
    india = LegalEntity(name="ABC India", country="IN", currency="INR", timezone=IST, weekend_days=[6],
                        payroll_pack="india", registration={}, is_default=True)
    uae = LegalEntity(name="ABC FZE", country="AE", currency="AED", timezone="Asia/Dubai", weekend_days=[5, 6],
                      payroll_pack="uae", registration={})
    db.add_all([india, uae])
    db.flush()
    pune = Location(name="Pune plant", timezone=IST, is_default=True, is_active=True, entity_id=india.id)
    dubai = Location(name="Jebel Ali", timezone="Asia/Dubai", is_active=True, entity_id=uae.id)
    db.add_all([pune, dubai])
    db.flush()

    def mk(name, role="employee", site=pune, **kw):
        e = Employee(name=name, email=f"{name.lower()}@x.test", hashed_password="x", role=role,
                     location_id=site.id, join_date=datetime(2025, 1, 1), is_active=True, **kw)
        db.add(e)
        db.flush()
        return e
    group = mk("Group", "admin")
    hr2 = mk("Helen", "admin")
    uae_hr = mk("Layla", "admin", dubai)
    boss = mk("Boss", "manager")
    raj = mk("Raj", reporting_manager_id=boss.id)
    sam = mk("Sam", reporting_manager_id=boss.id)
    omar = mk("Omar", site=dubai)
    db.add(HRScope(employee_id=uae_hr.id, entity_id=uae.id))
    db.commit()

    def clock(local=NOW_LOCAL, tz=IST):
        instant = local.replace(tzinfo=ZoneInfo(tz)).astimezone(timezone.utc)
        monkeypatch.setattr(location_service, "utc_now", lambda: instant)
    clock()
    ns = dict(db=db, india=india, uae=uae, pune=pune, dubai=dubai, group=group, hr2=hr2, uae_hr=uae_hr,
              boss=boss, raj=raj, sam=sam, omar=omar, clock=clock, engine=engine)
    yield SimpleNamespace(**ns)
    db.info.pop(org_scope.SCOPE_KEY, None)
    db.close()
    engine.dispose()


def scoped(o, user):
    """Act as `user` (their entity limits applied, as get_current_user does)."""
    org_scope.apply(o.db, user)
    return user


def shift(db, name="General", entity_id=None, default=True, **kw) -> Shift:
    s = Shift(name=name, start_time=time(9), end_time=time(18), grace_minutes=15, lunch_start=time(13),
              lunch_end=time(14), checkout_from=time(17), half_day_minutes=240, overtime_after_minutes=540,
              overtime_multiplier=1.5, holiday_ot_multiplier=2, weekly_offs=[6], is_default=default,
              is_active=True, entity_id=entity_id, **kw)
    db.add(s)
    db.commit()
    return s


def shift_in(**kw):
    base = dict(name="Night", start_time="22:00", end_time="06:00", lunch_start="01:00", lunch_end="01:30",
                checkout_from="05:00")
    return shifts_router.ShiftIn(**{**base, **kw})


def sign_off(db, emp, year=2026, month=10):
    db.add(TimesheetSignoff(employee_id=emp.id, year=year, month=month))
    db.commit()


def boom(exc):
    raise exc


def status_of(fn, *a, **kw):
    with pytest.raises(HTTPException) as err:
        fn(*a, **kw)
    return err.value.status_code, err.value.detail


def field_msg(detail, field):
    return next(d["msg"] for d in detail if d["loc"][-1] == field)


# ─────────────────────────────────────────────────────────────── H1 ADMS push

@pytest.fixture
def adms_client(org):
    from app.routers import adms
    adms._new_by_ip.clear()
    api = FastAPI()
    api.include_router(adms.router)
    api.dependency_overrides[get_db] = lambda: org.db
    yield TestClient(api), adms
    adms._new_by_ip.clear()


def test_h1_unknown_serials_are_capped_and_never_punch(org, adms_client, monkeypatch):
    client, adms = adms_client
    org.raj.device_user_id = "101"
    org.db.commit()
    assert "ATTLOGStamp=9999" in client.get("/iclock/cdata?SN=NEW1").text
    # a waiting machine's punches are counted, never recorded
    body = "101\t2026-11-18 09:02:00\t0\t1\n"
    assert client.post("/iclock/cdata?SN=NEW1&table=ATTLOG", content=body).text == "OK: 1"
    assert org.db.query(AttendancePunch).count() == 0
    # one address announces at most NEW_PER_IP_PER_HOUR new serials
    for i in range(2, adms.NEW_PER_IP_PER_HOUR + 1):
        assert client.get(f"/iclock/ping?SN=NEW{i}").status_code == 200
    refused = client.get("/iclock/ping?SN=ONE-TOO-MANY")
    assert refused.status_code == 403
    assert org.db.query(BiometricDevice).filter_by(serial="ONE-TOO-MANY").first() is None
    # and at most MAX_WAITING wait at once, whatever the address
    adms._new_by_ip.clear()
    monkeypatch.setattr(adms, "MAX_WAITING", org.db.query(BiometricDevice).count())
    assert client.get("/iclock/getrequest?SN=FULL").status_code == 403
    # a known machine is never refused by the caps; a huge upload is
    assert client.get("/iclock/ping?SN=NEW1").text == "OK"
    monkeypatch.setattr(adms, "MAX_BODY_BYTES", 10)
    assert client.post("/iclock/cdata?SN=NEW1&table=ATTLOG", content=body).status_code == 413


def test_h1_malformed_serials_are_refused_and_old_waiting_ones_do_not_fill_the_cap(org, adms_client, monkeypatch):
    from datetime import datetime, timedelta
    client, adms = adms_client
    assert client.get("/iclock/cdata", params={"SN": "any?" + chr(13) + chr(10) + "Set-cookie: x=1"}).status_code == 403
    assert org.db.query(BiometricDevice).count() == 0
    # a scan's junk from days ago no longer blocks a real new machine
    for i in range(3):
        org.db.add(BiometricDevice(serial=f"OLD{i}", name="x", is_active=False,
                                   last_seen_at=datetime.utcnow() - timedelta(days=2)))
    org.db.commit()
    monkeypatch.setattr(adms, "MAX_WAITING", 3)
    assert client.get("/iclock/cdata?SN=ZK-REAL.1").status_code == 200
    assert client.get("/iclock/cdata?SN=ZK-REAL.2").status_code == 200
    assert client.get("/iclock/cdata?SN=ZK-REAL.3").status_code == 200
    assert client.get("/iclock/cdata?SN=ZK-REAL.4").status_code == 403

# ─────────────────────────────────────────────────────────────── H2 / H3 / M12 / M13 face

def test_h2_face_settings_are_group_hr_only(org):
    from app.core.dependencies import require_group_hr
    from app.routers import devices as devices_router
    assert require_group_hr(db=org.db, current_user=org.group) is org.group
    code, _ = status_of(require_group_hr, db=org.db, current_user=org.uae_hr)
    assert code == 403
    routes = {(r.path, tuple(sorted(r.methods))): r for r in face_router.router.routes if hasattr(r, "methods")}
    assert require_group_hr in [d.call for d in routes[("/face/settings", ("PUT",))].dependant.dependencies]
    assert not [p for p, _ in routes if p.startswith("/face/cameras")]        # cameras: Devices only
    routes = {(r.path, tuple(sorted(r.methods))): r for r in devices_router.router.routes if hasattr(r, "methods")}
    for path, methods in [("/devices/servers", ("POST",)), ("/devices/servers/{server_id}", ("PUT",)),
                          ("/devices/servers/{server_id}", ("DELETE",)), ("/devices/servers/{server_id}/secret", ("POST",))]:
        assert devices_router._group_hr in [d.call for d in routes[(path, methods)].dependant.dependencies], path


def _add_model(org, **fields):
    from app.routers import devices as devices_router
    return devices_router.add_server(devices_router.ServerIn(**fields), request=None, db=org.db, current_user=org.group)


def _change_model(org, server_id, **fields):
    from app.routers import devices as devices_router
    return devices_router.update_server(server_id, devices_router.ServerUpdate(**fields), request=None, db=org.db,
                                        current_user=org.group)


def test_h2_no_metadata_address_and_the_key_stays_with_its_address(org, monkeypatch):
    from app.routers import devices as devices_router
    db = org.db
    monkeypatch.setattr(face_model, "health", lambda db, server=None: {"ok": True})
    m = _add_model(org, name="Central", url="https://model.example", api_key="the-model-key-123")
    assert m["is_default"] is True and face_model.get_config(db)["api_key"] == "the-model-key-123"   # the first one
    for bad in ("http://169.254.169.254", "http://metadata.google.internal", "http://user:pw@10.0.0.5:9000"):
        code, detail = status_of(devices_router.update_server, m["id"], devices_router.ServerUpdate(url=bad),
                                 request=None, db=db, current_user=org.group)
        assert code == 422 and ("not allowed" in field_msg(detail, "url") or "password" in field_msg(detail, "url"))
    assert face_model.get_config(db)["api_key"] == "the-model-key-123"
    # the same address: the key is kept; a new address without a key: the old key is not sent there
    _change_model(org, m["id"], url="https://model.example/")
    assert face_model.get_config(db)["api_key"] == "the-model-key-123"
    out = _change_model(org, m["id"], url="http://10.0.0.5:9000")             # a plant's LAN model is fine
    assert out["has_api_key"] is False and face_model.get_config(db) == {"url": "http://10.0.0.5:9000", "api_key": "", "camera_url": ""}
    # one model per address, one name per model
    code, detail = status_of(devices_router.add_server, devices_router.ServerIn(name="Again", url="HTTP://10.0.0.5:9000/"),
                             request=None, db=db, current_user=org.group)
    assert code == 422 and "already added as Central" in field_msg(detail, "url")
    code, detail = status_of(devices_router.add_server, devices_router.ServerIn(name="central", url="https://b.example"),
                             request=None, db=db, current_user=org.group)
    assert code == 422 and "already exists" in field_msg(detail, "name")


def test_h2_one_default_model_and_moving_it(org, monkeypatch):
    from app.models.device import Camera
    from app.routers import devices as devices_router
    db = org.db
    monkeypatch.setattr(face_model, "health", lambda db, server=None: {"ok": True})
    monkeypatch.setattr(face_model, "add_camera", lambda db, name, url, server=None: {"id": f"m-{server.id}", "state": "running"})
    a = _add_model(org, name="Central", url="https://a.example", api_key="key-a-123456")
    b = _add_model(org, name="Plant 2", url="https://b.example")
    assert (a["is_default"], b["is_default"]) == (True, False)
    # a camera with no model named goes to the default one
    site = org.db.query(__import__("app.models.location", fromlist=["Location"]).Location).first()
    cam = devices_router.add_camera(devices_router.CameraIn(name="Gate", location_id=site.id, url="rtsp://10.0.0.9/ch1"),
                                    request=None, db=db, current_user=org.group)
    assert cam["server_id"] == a["id"]
    _change_model(org, b["id"], is_default=True)
    assert face_model.default_server(db).id == b["id"] and [s["is_default"] for s in devices_router.list_servers(db=db)] == [True, False]
    code, _ = status_of(devices_router.update_server, b["id"], devices_router.ServerUpdate(is_active=False),
                        request=None, db=db, current_user=org.group)
    assert code == 422                                              # the default stays on
    code, _ = status_of(devices_router.delete_server, a["id"], request=None, db=db, current_user=org.group)
    assert code == 409                                              # its camera first
    db.query(Camera).delete(); db.commit()
    code, _ = status_of(devices_router.delete_server, b["id"], request=None, db=db, current_user=org.group)
    assert code == 409                                              # another model is there: move the default first
    devices_router.delete_server(a["id"], request=None, db=db, current_user=org.group)
    devices_router.delete_server(b["id"], request=None, db=db, current_user=org.group)
    assert face_model.default_server(db) is None and face_model.get_config(db)["url"] == ""
    with pytest.raises(face_model.FaceModelError) as err:
        face_model.people(db)
    assert err.value.status_code == 400 and "No face model is set" in err.value.detail


def test_m12_the_camera_password_is_hidden_and_kept(org, monkeypatch):
    from app.routers import devices as devices_router
    db = org.db
    monkeypatch.setattr(face_model, "health", lambda db, server=None: {"ok": True})
    m = _add_model(org, name="Central", url="https://model.example", camera_url="rtsp://admin:S3cret@10.0.0.9:554/ch1")
    view = devices_router.list_servers(db=db)[0]
    assert view["camera_url"] == "rtsp://admin:***@10.0.0.9:554/ch1" and "S3cret" not in str(view)
    # the masked value sent back keeps the saved password
    _change_model(org, m["id"], camera_url=view["camera_url"])
    assert face_model.get_config(db)["camera_url"] == "rtsp://admin:S3cret@10.0.0.9:554/ch1"
    code, detail = status_of(devices_router.update_server, m["id"],
                             devices_router.ServerUpdate(camera_url="rtsp://admin:***@10.0.0.10:554/ch1"),
                             request=None, db=db, current_user=org.group)
    assert code == 422 and "password again" in field_msg(detail, "camera_url")


def test_h2_import_adds_only_the_picked_cameras_of_a_shared_model(org, monkeypatch):
    from app.models.device import Camera
    from app.models.location import Location
    from app.routers import devices as devices_router
    db = org.db
    monkeypatch.setattr(face_model, "health", lambda db, server=None: {"ok": True})
    code, detail = status_of(devices_router.available_cameras, None, db=db, _=org.group)
    assert code == 400 and "No face model is set" in detail
    _add_model(org, name="Central", url="https://model.example")
    listed = {"cameras": [{"id": "g1", "name": "Gate", "state": "running"},
                          {"id": "o9", "name": "Other company's gate", "state": "running"},
                          {"id": "c2", "name": "Canteen", "state": "error"}]}
    monkeypatch.setattr(face_model, "cameras", lambda db, server=None: listed)
    assert [c["id"] for c in devices_router.available_cameras(None, db=db, _=org.group)] == ["g1", "o9", "c2"]
    site = db.query(Location).first()
    out = devices_router.import_cameras(devices_router.ImportIn(location_id=site.id, model_camera_ids=["g1", "c2"]),
                                       request=None, db=db, current_user=org.group)
    assert out["imported"] == 2 and sorted(c.model_camera_id for c in db.query(Camera)) == ["c2", "g1"]
    assert [c["id"] for c in devices_router.available_cameras(None, db=db, _=org.group)] == ["o9"]
    out = devices_router.import_cameras(devices_router.ImportIn(location_id=site.id, model_camera_ids=["g1"]),
                                       request=None, db=db, current_user=org.group)
    assert out["imported"] == 0                                     # never twice


def test_h2_adding_a_camera_the_model_already_runs_uses_that_one(org, monkeypatch):
    from app.models.device import Camera
    from app.models.location import Location
    from app.routers import devices as devices_router
    db = org.db
    monkeypatch.setattr(face_model, "health", lambda db, server=None: {"ok": True})
    _add_model(org, name="Central", url="https://model.example")

    def already(db, name, url, server=None):
        raise face_model.FaceModelError(409, "This camera is already added.")
    monkeypatch.setattr(face_model, "add_camera", already)
    monkeypatch.setattr(face_model, "cameras", lambda db, server=None: {"cameras": [
        {"id": "platform-1", "name": "Platform camera 1", "state": "running",
         "url": "rtsp://admin:***@10.0.0.9:554/Streaming/Channels/101"}]})
    site = db.query(Location).first()

    def add(name, url):
        return devices_router.add_camera(devices_router.CameraIn(name=name, location_id=site.id, url=url),
                                         request=None, db=db, current_user=org.group)
    cam = add("Main Gate", "rtsp://admin:p@ss@2026@10.0.0.9/Streaming/Channels/101/")     # written another way
    assert (cam["name"], db.query(Camera).one().model_camera_id) == ("Main Gate", "platform-1")
    code, detail = status_of(add, "Gate Again", "rtsp://admin:x@10.0.0.9:554/Streaming/Channels/101")
    assert code == 422 and "already added here as Main Gate" in field_msg(detail, "url")
    code, detail = status_of(add, "Other", "rtsp://admin:x@10.0.0.77:554/Streaming/Channels/101")
    assert (code, detail) == (409, "This camera is already added.")            # not on the list: the model's words


def test_h2_a_camera_card_names_its_last_face_and_older_punches_name_the_camera(org, monkeypatch):
    from app.models.device import Camera
    from app.routers import devices as devices_router
    from app.services import attendance_punch, location_service
    db = org.db
    site = db.query(Location).first()
    cam = Camera(name="Gate", location_id=site.id, direction="both", model_camera_id="m1", is_active=True,
                 url_enc=None)
    db.add(cam)
    db.flush()
    now = location_service.now_in(location_service.timezone_for(db, org.group)).replace(tzinfo=None, microsecond=0)
    log = AttendanceLog(employee_id=org.sam.id, date=now.date(), login_time=now)
    db.add(log)
    db.flush()
    for minutes, cid, device in ((-30, cam.id, "Gate"), (-5, cam.id, "Gate"), (-2, None, "Platform camera 2")):
        db.add(AttendancePunch(employee_id=org.sam.id, log_id=log.id, kind="sighting", source="camera",
                               punched_at=now + timedelta(minutes=minutes), camera_id=cid, device_id=device))
    db.commit()
    view = next(c for c in devices_router.list_cameras(db=db, current_user=org.group) if c["id"] == cam.id)
    assert view["last_seen"] == {"name": org.sam.name, "time": (now - timedelta(minutes=5)).strftime("%H:%M")}
    older = db.query(AttendancePunch).filter(AttendancePunch.camera_id.is_(None)).one()
    assert attendance_punch.punch_view(older)["device"] == "Platform camera 2"     # before its camera was added here


def _camera_punch(db, emp, device, camera_id=None):
    now = datetime(2026, 12, 18, 10, 0)
    log = AttendanceLog(employee_id=emp.id, date=now.date(), login_time=now)
    db.add(log)
    db.flush()
    p = AttendancePunch(employee_id=emp.id, log_id=log.id, kind="sighting", source="camera", punched_at=now,
                        camera_id=camera_id, device_id=device)
    db.add(p)
    db.commit()
    return p


def test_h2_punches_from_before_a_camera_was_added_move_to_it(org, monkeypatch):
    from app.models.device import Camera
    from app.routers import devices as devices_router
    db = org.db
    monkeypatch.setattr(face_model, "health", lambda db, server=None: {"ok": True})
    monkeypatch.setattr(device_service, "_LINKED", set())
    m = _add_model(org, name="Central", url="https://model.example")
    first = _camera_punch(db, org.sam, "Platform camera 1")
    other = _camera_punch(db, org.sam, "Platform camera 9")

    def already(db, name, url, server=None):
        raise face_model.FaceModelError(409, "This camera is already added.")
    monkeypatch.setattr(face_model, "add_camera", already)
    monkeypatch.setattr(face_model, "cameras", lambda db, server=None: {"cameras": [
        {"id": "platform-1", "name": "Platform camera 1", "state": "running", "url": "rtsp://admin:***@10.0.0.9/ch1"}]})
    site = db.query(Location).first()
    cam = devices_router.add_camera(devices_router.CameraIn(name="Main Gate", location_id=site.id,
                                                            url="rtsp://admin:x@10.0.0.9/ch1"),
                                    request=None, db=db, current_user=org.group)
    db.refresh(first)
    db.refresh(other)
    assert (first.camera_id, first.device_id) == (cam["id"], "Main Gate")
    assert (other.camera_id, other.device_id) == (None, "Platform camera 9")
    # a camera already here: the minute check moves the punches sent under the model's name
    canteen = Camera(name="Canteen", server_id=m["id"], location_id=site.id, direction="both",
                     model_camera_id="c9", is_active=True)
    db.add(canteen)
    db.commit()
    device_service.check_health(db, fetch=lambda srv: {"cameras": [
        {"id": "platform-1", "name": "Platform camera 1", "state": "running"},
        {"id": "c9", "name": "Platform camera 9", "state": "running"}]})
    db.refresh(other)
    assert (other.camera_id, other.device_id) == (canteen.id, "Canteen")
    # with two models the same name could be another model's camera: left as it is
    _add_model(org, name="Second", url="https://model2.example")
    later = _camera_punch(db, org.sam, "Platform camera 1")
    assert device_service.link_earlier_punches(db, canteen, "Platform camera 1") == 0
    db.refresh(later)
    assert later.camera_id is None


def test_h2_the_live_view_camera_is_picked_from_the_cameras(org, monkeypatch):
    from app.models.device import Camera
    from app.routers import devices as devices_router
    from app.services import secretbox
    db = org.db
    monkeypatch.setattr(face_model, "health", lambda db, server=None: {"ok": True})
    monkeypatch.setattr(face_model, "remove_camera", lambda *a, **k: None)
    m = _add_model(org, name="Central", url="https://model.example", camera_url="rtsp://admin:old@10.0.0.5/ch1")
    other = _add_model(org, name="Second", url="https://model2.example")
    site = db.query(Location).first()

    def camera(name, server_id, url):
        c = Camera(name=name, server_id=server_id, location_id=site.id, direction="both", is_active=True,
                   model_camera_id=name.lower(), url_enc=secretbox.seal(url) if url else None)
        db.add(c)
        db.commit()
        return c
    gate = camera("Gate", m["id"], "rtsp://admin:S3cret@10.0.0.12/ch1")
    imported = camera("Canteen", m["id"], None)
    theirs = camera("Their Gate", other["id"], "rtsp://admin:x@10.0.0.99/ch1")
    view = _change_model(org, m["id"], live_camera_id=gate.id)
    assert (view["live_camera_id"], view["camera_url"]) == (gate.id, "")            # the typed one is gone
    assert face_model.get_config(db)["camera_url"] == "rtsp://admin:S3cret@10.0.0.12/ch1"
    for cam, words in ((imported, "no address saved here"), (theirs, "Pick one of this model's cameras")):
        code, detail = status_of(devices_router.update_server, m["id"], devices_router.ServerUpdate(live_camera_id=cam.id),
                                 request=None, db=db, current_user=org.group)
        assert code == 422 and words in field_msg(detail, "live_camera_id")
    devices_router.delete_camera(gate.id, request=None, db=db, current_user=org.group)
    assert devices_router.list_servers(db=db)[0]["live_camera_id"] is None
    assert face_model.get_config(db)["camera_url"] == ""                              # the model's own camera


def test_h2_unknown_faces_and_photo_days_are_set_on_the_page(org, monkeypatch):
    from app.core.config import settings
    from app.services import face_options
    db = org.db
    monkeypatch.setattr(settings, "MODEL_LINK_UNMATCHED", "domain")
    monkeypatch.setattr(settings, "FACE_PHOTO_RETENTION_DAYS", 90)
    assert face_options.view(db) == {"unknown_faces": "domain", "photo_days": 90}        # .env: the default
    got = face_router.put_settings(face_router.FaceSettingsIn(unknown_faces="off", photo_days=30), request=None,
                                   db=db, current_user=org.group)
    assert (got["unknown_faces"], got["photo_days"]) == ("off", 30) and face_options.unknown_faces(db) == "off"
    code, _ = status_of(face_router.put_settings, face_router.FaceSettingsIn(unknown_faces="everyone"),
                        request=None, db=db, current_user=org.group)
    assert code == 422
    with pytest.raises(ValueError):
        face_router.FaceSettingsIn(photo_days=-1)


def test_h3_face_status_shows_a_scoped_hr_only_their_people(org, monkeypatch):
    monkeypatch.setattr(face_model, "health", lambda db, server=None: {"ok": True})
    people = [{"label": "raj", "employee": {"email": "raj@x.test"}}, {"label": "omar", "employee": {"email": "omar@x.test"}},
              {"label": "x", "employee": {"email": "stranger@y.test"}}]
    monkeypatch.setattr(face_model, "people", lambda db, server=None: {"people": [dict(p) for p in people]})
    # a central model holds other companies' faces too: only this company's people are listed
    assert [p["label"] for p in face_router.status(db=org.db, _=org.group)["people"]] == ["raj", "omar"]
    scoped(org, org.uae_hr)
    assert [p["label"] for p in face_router.status(db=org.db, _=org.uae_hr)["people"]] == ["omar"]


def test_h3_m13_live_camera_needs_group_hr_and_a_first_message_token(org, monkeypatch):
    from app.core.security import create_access_token
    session = sessionmaker(bind=org.engine)
    monkeypatch.setattr(face_router, "SessionLocal", session)
    monkeypatch.setattr(face_model, "stream_url", lambda db: boom(face_model.FaceModelError(400, "no model here")))
    api = FastAPI()
    api.include_router(face_router.router, prefix="/api")
    client = TestClient(api)

    def first_answer(user, in_url=False):
        token = create_access_token({"sub": str(user.id)})
        url = f"/api/face/stream?token={token}" if in_url else "/api/face/stream"
        with client.websocket_connect(url) as ws:
            ws.send_json({} if in_url else {"token": token})
            return ws.receive_json()
    assert first_answer(org.uae_hr) == {"error": "Only Group HR can watch the camera."}
    assert first_answer(org.group) == {"error": "no model here"}            # past every check
    assert first_answer(org.group, in_url=True) == {"error": "Sign in again."}   # a URL token is not read
    monkeypatch.setattr("app.core.dependencies.custom_role_guard",
                        lambda request, user, db, log=True: boom(HTTPException(403, "no area")))
    assert first_answer(org.group) == {"error": "Your HR role does not let you watch the camera."}


# ─────────────────────────────────────────────────────────────── H4 TimeGuard keys

def test_h4_a_review_must_name_the_exceptions_own_employee(org):
    db = org.db
    log = AttendanceLog(employee_id=org.sam.id, date=date(2026, 11, 17), login_time=datetime(2026, 11, 17, 9))
    db.add(log)
    db.flush()
    p = AttendancePunch(employee_id=org.sam.id, log_id=log.id, kind="in", punched_at=datetime(2026, 11, 17, 9),
                        source="selfie")
    db.add(p)
    db.commit()
    review = lambda key, emp: tg.review_exception(tg.ReviewIn(key=key, employee_id=emp.id, status="ok"),  # noqa: E731
                                                  request=None, db=db, current_user=org.boss)
    # the manager hides Sam's flag by naming Raj (also their report): refused
    for key in (f"face:{p.id}", f"spoof:{p.id}", f"ot:{log.id}", f"factory:max_hours:{log.id}"):
        code, detail = status_of(review, key, org.raj)
        assert code == 400 and "someone else" in detail
    assert review(f"spoof:{p.id}", org.sam)["status"] == "ok"            # spoof / clock / site / ind keys work now
    assert status_of(review, "ot:99999", org.raj) == (400, "Unknown exception")      # no pre-claiming ids
    assert status_of(review, f"lateness:{org.sam.id}:2026-11", org.raj)[0] == 400


# ─────────────────────────────────────────────────────────────── H5 writes within scope

def test_h5_scoped_hr_changes_only_their_entitys_shifts(org):
    db = org.db
    company = shift(db)
    india_only = shift(db, "India day", entity_id=org.india.id, default=False)
    scoped(org, org.uae_hr)
    code, _ = status_of(shifts_router.create_shift, shift_in(entity_id=org.india.id), request=None, db=db,
                        current_user=org.uae_hr)
    assert code == 403
    made = shifts_router.create_shift(shift_in(name="Gulf night"), request=None, db=db, current_user=org.uae_hr)
    assert made["entity_id"] == org.uae.id                                # theirs when not given
    upd = shifts_router.ShiftUpdate(start_time="06:00")
    assert status_of(shifts_router.update_shift, company.id, upd, request=None, db=db, current_user=org.uae_hr)[0] == 403
    assert status_of(shifts_router.update_shift, india_only.id, upd, request=None, db=db,
                     current_user=org.uae_hr)[0] == 404                   # not even visible
    assert status_of(shifts_router.delete_shift, company.id, request=None, db=db, current_user=org.uae_hr)[0] == 403


def test_h5_scoped_hr_and_holidays(org):
    db = org.db
    allx = Holiday(date=date(2026, 12, 25), name="Christmas")
    pune = Holiday(date=date(2026, 12, 26), name="Pune day", location_id=org.pune.id)
    db.add_all([allx, pune])
    db.commit()
    scoped(org, org.uae_hr)
    hol = lambda **kw: holidays_router.HolidayIn(**{"date": date(2026, 12, 2), "name": "National Day", **kw})  # noqa: E731
    assert status_of(holidays_router.create_holiday, hol(), request=None, db=db, current_user=org.uae_hr)[0] == 403
    assert holidays_router.create_holiday(hol(location_id=org.dubai.id), request=None, db=db,
                                          current_user=org.uae_hr)["location"] == "Jebel Ali"
    for h in (allx, pune):
        assert status_of(holidays_router.delete_holiday, h.id, request=None, db=db, current_user=org.uae_hr)[0] == 403


def test_h5_scoped_hr_and_work_areas(org):
    db = org.db
    india_zone = FieldZone(name="Pune west", latitude=18.5, longitude=73.8, radius_m=2000, entity_id=org.india.id)
    db.add(india_zone)
    db.commit()
    scoped(org, org.uae_hr)
    code, _ = status_of(field_live.save_zone, db, org.uae_hr, {"name": "Pune east"}, india_zone)
    assert code == 403
    code, _ = status_of(field_live.save_zone, db, org.uae_hr,
                        {"name": "X", "latitude": 25.0, "longitude": 55.1, "radius_m": 500, "entity_id": org.india.id})
    assert code == 403
    z = field_live.save_zone(db, org.uae_hr, {"name": "Jebel Ali", "latitude": 25.0, "longitude": 55.1, "radius_m": 500})
    assert z.entity_id == org.uae.id
    assert [x["name"] for x in field_live.zones(db)] == ["Jebel Ali"]
    code, _ = status_of(field_live.set_zone, db, [org.omar.id], india_zone.id)
    assert code == 422


# ─────────────────────────────────────────────────────────────── H6 date and month bounds

def test_h6_far_dates_are_field_errors_not_500s(org):
    db = org.db
    shift(db)
    far = date(9999, 12, 31)
    code, detail = status_of(shifts_router.employee_shift, org.raj.id, request=None, day=far, db=db,
                             current_user=org.raj)
    assert code == 422 and field_msg(detail, "date") == timesheet_service.DAY_RANGE_TEXT
    assert status_of(shifts_router.roster, start=date(2100, 12, 30), days=7, search=None, db=db,
                     current_user=org.group)[0] == 422
    assert status_of(devices_router.list_outages, far, db=db, current_user=org.raj)[0] == 422
    from app.routers import field as field_router
    for call in (lambda: field_router.day(request=None, employee_id=None, day=date(1, 1, 1), db=db, user=org.raj),
                 lambda: field_router.get_mileage(day=far, db=db, user=org.raj),
                 lambda: field_router.list_alerts(day=far, employee_id=None, kind=None, unseen=False, db=db, user=org.raj),
                 lambda: field_router.visits(request=None, start=far, end=None, employee_id=None, db=db, user=org.raj)):
        assert status_of(call)[0] == 422
    with pytest.raises(ValidationError):
        shifts_router.AssignIn(employee_ids=[1], shift_id=1, start_date=date(1999, 12, 31))


def test_h6_year_and_month_are_checked_before_any_work(org):
    from app.core.dependencies import get_current_user, require_admin
    api = FastAPI()
    api.include_router(sf.router, prefix="/api")
    api.dependency_overrides[get_db] = lambda: org.db
    api.dependency_overrides[get_current_user] = lambda: org.group
    api.dependency_overrides[require_admin] = lambda: org.group
    client = TestClient(api)
    for url in ("/api/shopfloor/production/mine?year=2026&month=13", "/api/shopfloor/production/mine?year=0&month=1",
                "/api/shopfloor/canteen/month?year=10000&month=1", "/api/shopfloor/canteen/month?year=2026&month=0"):
        assert client.get(url).status_code == 422, url
    assert client.get("/api/shopfloor/canteen/month?year=2026&month=11").status_code == 200
    # the default day is the viewer's local day (this path used to fail on a shadowed import)
    assert devices_router.list_outages(None, db=org.db, current_user=org.raj) == []


# ─────────────────────────────────────────────────────────────── M1 / M20 machine punches

def test_m1_m20_machine_punches_skip_closed_months_old_logs_and_other_entities(org):
    db = org.db
    shift(db)
    org.raj.device_user_id = "101"
    db.commit()
    sign_off(db, org.raj)
    out = device_service.machine_punch(db, None, "101", datetime(2026, 10, 14, 9, 5), None)
    assert out["recorded"] is False and "signed off" in out["reason"]
    m = BiometricDevice(serial="ZK1", name="Gate", is_active=True, location_id=org.pune.id)
    db.add(m)
    db.commit()
    old = device_service.machine_punch(db, m, "101", datetime(2026, 9, 1, 9, 0), None)
    assert old["recorded"] is False and "Older than" in old["reason"]
    assert device_service.machine_punch(db, m, "101", datetime(2026, 11, 18, 9, 0), None)["recorded"] is True
    # a scoped HR's import: a row error, not a 403 halfway through the file
    scoped(org, org.uae_hr)
    out = device_service.machine_punch(db, None, "101", datetime(2026, 11, 17, 9, 0), None)
    assert out["recorded"] is False and org_scope.OUTSIDE in out["reason"]


# ─────────────────────────────────────────────────────────────── M2 + L10 hand edits

def test_m2_l10_hand_edits_follow_the_log_attendance_rules(org):
    db = org.db
    shift(db)
    raj = org.raj
    db.add(LeaveRequest(employee_id=raj.id, leave_type="casual", start_date=OCT_DAY, end_date=OCT_DAY,
                        days_requested=1, status="approved", reason="x"))
    db.commit()
    code, detail = status_of(apply_day_times, db, raj, OCT_DAY, "09:00", None, "18:00")
    assert code == 409 and "approved casual leave" in detail.lower()
    code, detail = status_of(corr.request_correction,
                             corr.CorrectionIn(date=OCT_DAY, login_time="09:00", logout_time="18:00",
                                               reason="Forgot to punch"), request=None, db=db, current_user=raj)
    assert code == 409
    with pytest.raises(DayEditError, match="hasn't happened yet"):
        apply_day_times(db, raj, NOW_LOCAL.date(), "09:00", None, "23:30")
    with pytest.raises(DayEditError, match="joined on"):
        apply_day_times(db, raj, date(2024, 12, 31), "09:00", None, "18:00")
    db.add(PayrollRecord(employee_id=raj.id, year=2026, month=9, status="final"))
    db.commit()
    code, detail = status_of(apply_day_times, db, raj, date(2026, 9, 15), "09:00", None, "18:00")
    assert code == 409 and "payroll is final" in detail
    log, _ = apply_day_times(db, raj, date(2026, 11, 17), "09:00", None, "18:00")   # an open, ordinary day
    assert log.login_time == datetime(2026, 11, 17, 9)


# ─────────────────────────────────────────────────────────────── M3 roster changes

def test_m3_roster_changes_skip_closed_months_and_people_who_left(org):
    db = org.db
    shift(db)
    night = shift(db, "Night", default=False)
    sign_off(db, org.raj)

    def assign(ids, start, end=None):
        return shifts_router.assign_shift(shifts_router.AssignIn(employee_ids=ids, shift_id=night.id, start_date=start,
                                                                 end_date=end), request=None, db=db, current_user=org.group)
    code, detail = status_of(assign, [org.raj.id], date(2026, 10, 1))
    assert code == 409 and "October 2026 is signed off for Raj" in detail
    assert assign([org.raj.id], date(2026, 11, 1))["assigned"] == 1
    org.sam.is_active = False
    db.commit()
    code, detail = status_of(assign, [org.sam.id], date(2026, 11, 20))
    assert code == 422 and "Sam" in field_msg(detail, "employee_ids")
    a = ShiftAssignment(employee_id=org.raj.id, shift_id=night.id, start_date=date(2026, 10, 5), end_date=date(2026, 10, 9))
    db.add(a)
    db.commit()
    assert status_of(shifts_router.remove_assignment, a.id, request=None, db=db, current_user=org.group)[0] == 409


# ─────────────────────────────────────────────────────────────── M4 overtime

def test_m4_overtime_minimum_window_joining_and_one_sole_hr_rule(org):
    db = org.db
    shift(db)
    with pytest.raises(ValidationError):
        ot.OvertimeIn(date=NOW_LOCAL.date(), hours=0.004)
    assert ot.OvertimeIn(date=NOW_LOCAL.date(), hours=0.254).hours == 0.25

    def ask(who, **kw):
        return ot.ask_overtime(ot.OvertimeIn(**{"date": NOW_LOCAL.date(), "hours": 2, "reason": "Rush order", **kw}), request=None, db=db,
                               current_user=who)
    code, detail = status_of(ask, org.boss, employee_id=org.raj.id, date=date(2026, 9, 1))
    assert code == 422 and "62 days" in field_msg(detail, "date")
    org.raj.join_date = datetime(2026, 11, 10)
    db.commit()
    code, detail = status_of(ask, org.boss, employee_id=org.raj.id, date=date(2026, 11, 5))
    assert code == 422 and "joined on" in field_msg(detail, "date")
    org.sam.is_active = False
    db.commit()
    code, detail = status_of(ask, org.boss, employee_id=org.sam.id, date=date(2026, 11, 16))
    assert code == 422 and "has left" in field_msg(detail, "employee_id")
    # HR's own overtime: another HR decides; the sole HR may (as with corrections)
    mine = ask(org.group)
    decide = lambda: ot._decide(mine["id"], True, ot.DecisionIn(), None, db, org.group)  # noqa: E731
    assert status_of(decide)[0] == 403
    org.hr2.is_active = org.uae_hr.is_active = False
    db.commit()
    assert decide()["status"] == "approved"


# ─────────────────────────────────────────────────────────────── M5 sign-off and reopen

def test_m5_sign_off_asks_about_waiting_corrections_and_reopen_needs_a_reason(org):
    db = org.db
    shift(db)
    db.add(AttendanceCorrection(employee_id=org.raj.id, date=OCT_DAY, reason="Forgot", status="pending", login_time=time(9)))
    db.commit()

    def sign(confirm=False):
        return ts.sign_off(ts.SignIn(year=2026, month=10, employee_ids=[org.raj.id], confirm_pending=confirm),
                           request=None, db=db, current_user=org.boss)
    with pytest.raises(AppError) as err:
        sign()
    assert err.value.status_code == 409 and err.value.code == "pending_corrections"
    assert sign(True)["signed"] == 1
    for bad in ({"reason": "  ok  "}, {}):
        with pytest.raises(ValidationError):
            ts.ReopenIn(year=2026, month=10, employee_ids=[org.raj.id], **bad)
    assert ts.ReopenIn(year=2026, month=10, employee_ids=[org.raj.id], reason=" Late correction ").reason == "Late correction"


# ─────────────────────────────────────────────────────────────── M6 / M7 / M8 production

def test_m6_m7_production_rules_and_one_batch_save(org):
    db = org.db
    cut, old = PieceRate(code="CUT", name="Cutting", rate=2.0), PieceRate(code="OLD", name="Old op", rate=1.0, is_active=False)
    db.add_all([cut, old])
    db.commit()

    def save(who, entries, day=NOW_LOCAL.date()):
        return sf.save_production(sf.ProductionIn(date=day, entries=entries), request=None, db=db, current_user=who)

    def e(emp, rate=cut, q=10, r=0):
        return {"employee_id": emp.id, "piece_rate_id": rate.id, "quantity": q, "rejected": r}
    code, detail = status_of(save, org.boss, [e(org.raj)], date(2026, 11, 19))
    assert code == 422 and field_msg(detail, "date")
    assert status_of(save, org.group, [e(org.group)])[0] == 403          # HR doesn't enter their own pieces
    assert status_of(save, org.boss, [e(org.omar)])[0] == 403            # not the manager's report
    code, detail = status_of(save, org.boss, [e(org.raj, old)])
    assert code == 422 and "inactive" in field_msg(detail, "entries")
    assert save(org.boss, [e(org.raj), e(org.sam, q=5)]) == {"saved": 2, "removed": 0}
    assert save(org.boss, [e(org.raj, q=12), e(org.sam, q=0)]) == {"saved": 1, "removed": 1}
    org.sam.is_active = False
    db.commit()
    code, detail = status_of(save, org.boss, [e(org.sam)])
    assert code == 422 and "has left" in field_msg(detail, "entries")
    with pytest.raises(ValidationError):
        sf.ProductionIn(date=date(1999, 1, 1), entries=[e(org.raj)])


def test_m8_piece_rates_have_a_ceiling(org):
    with pytest.raises(ValidationError):
        sf.RateIn(code="BIG", name="Big", rate=1e9)
    with pytest.raises(ValidationError):
        sf.RateUpdate(incentive_rate=1e9)
    assert sf.RateIn(code="CUT", name="Cutting", rate=sf.MAX_RATE).rate == sf.MAX_RATE


# ─────────────────────────────────────────────────────────────── M9 / M10 / L8 safety

def test_m9_managers_see_their_own_peoples_safety_and_ppe(org):
    db = org.db
    db.add_all([SafetyIncident(occurred_at=datetime(2026, 11, 10, 10), kind="first_aid", description="Cut finger at press",
                               people=[org.omar.id], reported_by=org.group.id, location_id=org.dubai.id),
                SafetyIncident(occurred_at=datetime(2026, 11, 11, 10), kind="near_miss", description="Forklift near miss",
                               people=[org.raj.id], reported_by=org.group.id, location_id=org.pune.id),
                PPEIssue(employee_id=org.omar.id, item="Helmet", issued_on=date(2026, 11, 1)),
                PPEIssue(employee_id=org.raj.id, item="Gloves", issued_on=date(2026, 11, 1))])
    db.commit()
    assert [i["description"] for i in sf.list_incidents(status=None, db=db, current_user=org.boss)] == ["Forklift near miss"]
    assert len(sf.list_incidents(status=None, db=db, current_user=org.group)) == 2
    assert status_of(sf.list_ppe, employee_id=org.omar.id, db=db, current_user=org.boss)[0] == 403
    assert [p["item"] for p in sf.list_ppe(employee_id=None, db=db, current_user=org.boss)] == ["Gloves"]


def test_m10_approvers_and_safety_alerts_go_to_the_right_hr(org):
    db = org.db
    org.raj.reporting_manager_id = None
    db.commit()

    def names(people):
        return sorted(p.name for p in people)
    for approvers in (corr._approvers, ot._approvers):
        assert names(approvers(db, org.raj)) == ["Group", "Helen"]               # not the UAE entity's HR
        assert names(approvers(db, org.omar)) == ["Group", "Helen", "Layla"]
        assert names(approvers(db, org.hr2)) == ["Group"]                        # never the requester
        assert names(approvers(db, org.sam)) == ["Boss"]
    sf.report_incident(sf.IncidentIn(occurred_at=datetime(2026, 11, 18, 9), kind="near_miss", description="Oil on the floor",
                                     actions="Cleaned", days_lost=3), request=None, db=db, current_user=org.raj)
    assert {n.employee_id for n in db.query(Notification)} == {org.group.id, org.hr2.id}
    i = db.query(SafetyIncident).one()
    assert (i.actions, i.days_lost) == (None, 0)                                 # L8: HR records those


def test_l8_incident_and_ppe_dates_and_people(org):
    db = org.db
    with pytest.raises(ValidationError):
        sf.IncidentIn(occurred_at=datetime(1950, 1, 1, 9), kind="near_miss", description="Long ago")
    code, detail = status_of(sf.report_incident,
                             sf.IncidentIn(occurred_at=datetime(2026, 11, 18, 9), kind="near_miss",
                                           description="Who was this", people=[99999]),
                             request=None, db=db, current_user=org.group)
    assert code == 422 and "99999" in field_msg(detail, "people")
    code, detail = status_of(sf.issue_ppe, sf.PPEIn(employee_id=org.raj.id, item="Helmet", issued_on=date(2026, 12, 1)),
                             request=None, db=db, current_user=org.group)
    assert code == 422 and field_msg(detail, "issued_on")
    with pytest.raises(ValidationError):
        sf.PPEIn(employee_id=org.raj.id, item="Helmet", issued_on=date(2101, 1, 1))


# ─────────────────────────────────────────────────────────────── M11 canteen

def test_m11_canteen_closed_days_and_the_sites_currency(org):
    db = org.db
    db.add_all([CanteenMeal(employee_id=org.raj.id, date=date(2026, 10, 14), meal="lunch", price=40),
                CanteenMeal(employee_id=org.omar.id, date=date(2026, 11, 10), meal="lunch", price=8)])
    db.commit()
    sign_off(db, org.raj)
    clear = sf.CanteenIn(date=date(2026, 10, 14), meal="lunch", price=40, employee_ids=[])   # Clear All, Save
    assert status_of(sf.save_canteen, clear, request=None, db=db, current_user=org.group)[0] == 409
    assert db.query(CanteenMeal).count() == 2
    rows = sf.canteen_month(year=2026, month=11, db=db, _=org.group)["rows"]
    assert [(r["name"], r["currency"]) for r in rows] == [("Omar", "AED")]


# ─────────────────────────────────────────────────────────────── M12 / M21 / L6 field

def test_m12_mileage_needs_enabled_field_staff_and_the_gps_trail(org):
    db = org.db

    def claim(km, day=NOW_LOCAL.date()):
        return field_svc.claim_mileage(db, org.raj, day, km, None)
    assert status_of(claim, 5)[0] == 403                                  # not field staff
    db.add(FieldStaff(employee_id=org.raj.id, enabled=False))
    db.commit()
    assert status_of(claim, 5)[0] == 403                                  # turned off by HR
    db.query(FieldStaff).update({"enabled": True})
    db.commit()
    code, detail = status_of(claim, 4999)
    assert code == 422 and "up to 2.0 km" in field_msg(detail, "km")      # 0 km on the trail: 10% + 2 km at most
    assert status_of(claim, 0)[0] == 422
    code, detail = status_of(claim, 1, date(2026, 11, 19))
    assert code == 422 and field_msg(detail, "day")


def test_m21_a_place_radius_of_0_is_refused_not_replaced(org):
    code, detail = status_of(field_svc.save_place, org.db, org.group,
                             {"name": "Depot", "latitude": 18.5, "longitude": 73.8, "radius_m": 0})
    assert code == 422 and field_msg(detail, "radius_m") == "Radius 20 to 5,000 m"


def test_l6_the_visits_report_uses_the_local_day(org):
    from app.routers import field as field_router
    org.clock(datetime(2026, 11, 18, 0, 30))                              # still 17 Nov in UTC
    start, end = field_router._period(org.db, org.raj, None, None)
    assert end == date(2026, 11, 18) and start == date(2026, 10, 19)


# ─────────────────────────────────────────────────────────────── M13 / M14 / M17 / M18 / L4 shifts

def test_m13_weekly_off_window_and_a_working_day_each_week(org):
    db = org.db
    shift(db)

    def off(who, day, emp=org.raj, is_off=True):
        return shifts_router.set_weekly_off(shifts_router.WeeklyOffIn(employee_id=emp.id, date=day, is_off=is_off),
                                            request=None, db=db, current_user=who)
    code, detail = status_of(off, org.boss, date(2026, 11, 17))           # yesterday: HR changes past days
    assert code == 422 and "HR changes past days" in field_msg(detail, "date")
    assert status_of(off, org.group, date(2026, 10, 1))[0] == 422         # beyond HR's 31 days
    assert off(org.group, date(2026, 11, 17))["is_off"] is True
    for d in range(23, 28):                                               # Mon 23 - Fri 27 Nov
        off(org.boss, date(2026, 11, d))
    code, detail = status_of(off, org.boss, date(2026, 11, 28))           # Saturday: the week's last working day
    assert code == 422 and "no working day" in field_msg(detail, "date")
    assert off(org.boss, date(2026, 11, 28), is_off=False)["is_off"] is False


def test_m14_overtime_after_must_be_sensible(org):
    for kw in ({"overtime_after_minutes": 0}, {"half_day_minutes": 240, "overtime_after_minutes": 60}):
        code, detail = status_of(shifts_router.create_shift, shift_in(**kw), request=None, db=org.db, current_user=org.group)
        assert code == 422 and "half-day" in field_msg(detail, "overtime_after_minutes")


def test_m17_an_agency_default_shift_stays_and_headcounts_follow_the_rules(org):
    db = org.db
    shift(db)
    shift(db, "Gulf", entity_id=org.uae.id)                                # the UAE entity's default
    contract = shift(db, "Contract", default=False)
    agency = Agency(name="Staffco", default_shift_id=contract.id)
    db.add(agency)
    db.flush()
    org.sam.agency_id = agency.id
    db.commit()
    code, detail = status_of(shifts_router.delete_shift, contract.id, request=None, db=db, current_user=org.group)
    assert code == 409 and "Staffco" in detail
    counts = {s["name"]: s["employee_count"] for s in shifts_router.list_shifts(db=db, current_user=org.group)}
    assert counts == {"General": 4, "Gulf": 2, "Contract": 1}


def test_m18_the_roster_can_be_searched(org):
    shift(org.db)
    out = shifts_router.roster(start=date(2026, 11, 16), days=7, search=" ra ", db=org.db, current_user=org.group)
    assert [r["name"] for r in out["rows"]] == ["Raj"]


def test_l4_a_taken_shift_name_is_a_field_error(org):
    shift(org.db)
    code, detail = status_of(shifts_router.create_shift, shift_in(name="general"), request=None, db=org.db,
                             current_user=org.group)
    assert code == 422 and field_msg(detail, "name") == "A shift with this name already exists"


# ─────────────────────────────────────────────────────────────── M15 / L9 names

@pytest.mark.parametrize("bad", ["   ", '=HYPERLINK("http://x","y")', "<b>x</b>"])
def test_m15_l9_blank_and_formula_names_are_refused(bad):
    from app.routers import kiosks
    makers = [lambda n: shift_in(name=n),
              lambda n: shifts_router.ShiftUpdate(name=n),
              lambda n: holidays_router.HolidayIn(date=date(2026, 12, 25), name=n),
              lambda n: kiosks.KioskIn(name=n, location_id=1),
              lambda n: devices_router.CameraIn(name=n, location_id=1, url="rtsp://cam/1"),
              lambda n: devices_router.MachineUpdate(name=n),
              lambda n: sf.RateIn(code="C1", name=n, rate=1),
              lambda n: sf.LineIn(name=n),
              lambda n: sf.SkillIn(name=n),
              lambda n: sf.PPEIn(employee_id=1, item=n, issued_on=date(2026, 11, 1))]
    for make in makers:
        with pytest.raises(ValidationError):
            make(bad)


def test_m15_names_are_stripped(org):
    assert shift_in(name="  Night  ").name == "Night"
    assert holidays_router.HolidayIn(date=date(2026, 12, 25), name=" Christmas ").name == "Christmas"


# ─────────────────────────────────────────────────────────────── M16 holidays

def test_m16_holiday_clash_range_and_closed_months(org):
    db = org.db

    def add(**kw):
        return holidays_router.create_holiday(holidays_router.HolidayIn(**{"date": date(2026, 11, 8), "name": "Diwali", **kw}),
                                              request=None, db=db, current_user=org.group)
    add()
    code, detail = status_of(add, location_id=org.pune.id)
    assert code == 422 and "already a holiday (Diwali, all offices)" in field_msg(detail, "date")
    for far in (date(1, 1, 1), date(2150, 1, 1), date(9999, 12, 31)):
        with pytest.raises(ValidationError):
            holidays_router.HolidayIn(date=far, name="Far")
    past = Holiday(date=date(2026, 10, 2), name="Gandhi Jayanti", location_id=org.pune.id)
    db.add(past)
    db.commit()
    sign_off(db, org.raj)
    assert status_of(holidays_router.delete_holiday, past.id, request=None, db=db, current_user=org.group)[0] == 409
    assert status_of(add, date=date(2026, 10, 3), location_id=org.pune.id)[0] == 409
    assert db.query(Holiday).count() == 2


# ─────────────────────────────────────────────────────────────── M19 face webhook

def test_m19_face_webhook_minimum_score_own_companies_and_closed_months(org):
    db = org.db
    shift(db)
    low = face_events.process(db, None, {"email": "raj@x.test", "score": 0.05})
    assert low["recorded"] is False and "too low" in low["reason"]
    plant = SimpleNamespace(id=999, location_ids=[org.dubai.id])            # a Dubai plant's model
    out = face_events.process(db, plant, {"email": "raj@x.test", "score": 0.9})
    assert out["recorded"] is False and "companies" in out["reason"]
    sign_off(db, org.raj)
    seen = datetime(2026, 10, 14, 9, 0, tzinfo=ZoneInfo(IST))
    out = face_events.process(db, None, {"email": "raj@x.test", "score": 0.9}, seen_at=seen)
    assert out["recorded"] is False and "signed off" in out["reason"]
    assert face_events.process(db, None, {"email": "raj@x.test", "score": 0.9}).get("punch")


# ─────────────────────────────────────────────────────────────── L7 audit

def test_l7_skill_removal_and_feed_stop_are_audited(org):
    from app.routers import calendar_feeds
    db = org.db
    s = Skill(name="Welding")
    db.add(s)
    db.flush()
    db.add(EmployeeSkill(employee_id=org.raj.id, skill_id=s.id, level=2))
    db.commit()
    assert sf.set_skill(sf.SkillCellIn(employee_id=org.raj.id, skill_id=s.id, level=0), request=None, db=db,
                        current_user=org.boss) == {"removed": True}
    calendar_feeds.stop_feed("mine", request=None, db=db, current_user=org.raj)
    assert {"skill_removed", "calendar_feed_stopped"} <= {a for (a,) in db.query(AuditLog.action)}


# ─────────────────────────────────────────────────────────────── L21 half-day leave

def test_l21_a_half_day_leave_counts_half_on_timesheets(org):
    db = org.db
    shift(db)
    db.add_all([LeaveRequest(employee_id=org.raj.id, leave_type="casual", start_date=date(2026, 10, 20),
                             end_date=date(2026, 10, 20), days_requested=0.5, half_day="first", status="approved", reason="x"),
                LeaveRequest(employee_id=org.raj.id, leave_type="casual", start_date=date(2026, 10, 21),
                             end_date=date(2026, 10, 21), days_requested=1, status="approved", reason="x")])
    db.commit()
    row = next(r for r in ts.month_timesheets(2026, 10, db=db, current_user=org.group)["rows"] if r["employee_id"] == org.raj.id)
    assert row["leave"] == 1.5


# ─────────────────────────────────────────────────────────────── security sweep M17: overtime money

def test_overtime_money_on_the_factory_dashboard_needs_the_pay_area(org):
    db = org.db
    shift(db)
    org.raj.monthly_salary = 36500
    db.add(AttendanceLog(employee_id=org.raj.id, date=date(2026, 11, 17), login_time=datetime(2026, 11, 17, 9),
                         logout_time=datetime(2026, 11, 17, 20), overtime_minutes=120))
    db.commit()
    day = date(2026, 11, 18)
    full = factory_dashboard.dashboard(db, org.group, day)
    assert full["ot_cost_hidden"] is False and full["ot_cost_month"][0]["amount"] > 0
    org.hr2.hr_role = "assistant"                                          # HR without the pay area
    db.commit()
    for who in (org.hr2, org.boss):
        d = factory_dashboard.dashboard(db, who, day)
        assert d["ot_cost_hidden"] is True and d["ot_cost_month"] == []
        assert d["totals"]["ot_hours_month"] == 2.0                        # the hours stay


# ─────────────────────────────────────────────────────────────── API fuzz follow-ups

def test_fuzz_a_non_ascii_webhook_secret_is_just_wrong(org):
    assert device_service.server_for_secret(org.db, "sécret", "secret") == (False, None)
    assert device_service.server_for_secret(org.db, "secret", "secret") == (True, None)


def test_fuzz_booleans_are_not_ids():
    with pytest.raises(ValidationError):
        devices_router.LinkIn(employee_id=True)
    for model in (ts.ReopenIn, ts.SignIn):
        with pytest.raises(ValidationError):
            model(year=2026, month=10, employee_ids=[True], reason="Late correction")
    assert devices_router.LinkIn(employee_id=7).employee_id == 7


def test_fuzz_the_timesheet_page_is_bounded(org):
    from app.core.dependencies import get_current_user
    api = FastAPI()
    api.include_router(ts.router, prefix="/api")
    api.dependency_overrides[get_db] = lambda: org.db
    api.dependency_overrides[get_current_user] = lambda: org.group
    client = TestClient(api)
    assert client.get("/api/timesheets?year=2026&month=10&page=999999999").status_code == 422
    assert client.get("/api/timesheets?year=2026&month=10&page=1").status_code == 200
