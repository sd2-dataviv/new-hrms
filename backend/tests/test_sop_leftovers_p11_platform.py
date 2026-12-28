"""§77 (§66 phase 11): platform leftovers: two-step sign-in for more people, photo views audited, the face match
threshold (and a camera's own), the privacy request register.

    pytest tests/test_sop_leftovers_p11_platform.py -v
"""
import io
import os
import zipfile
from datetime import date, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from starlette.exceptions import HTTPException

import app.models.privacy  # noqa: F401  (the tables, before the db fixture's create_all)
from app.core.dependencies import get_current_user
from app.models.attendance import AttendanceLog, AttendancePunch
from app.models.audit_log import AuditLog
from app.models.device import Camera
from app.models.notification import Notification
from app.models.privacy import PrivacyRequest, RetentionMark
from app.routers import devices as device_routes
from app.routers.devices import CameraUpdate
from app.routers.face import FaceSettingsIn
from app.services import audit_service, face_events, filestore, inbox, liveness, login_codes, login_security
from app.services import privacy_requests as prs
from app.services import retention, vault
from test_file_links_48 import _api
from test_privacy import auth, people  # noqa: F401  (fixtures)
from test_punches import db, make_employee  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit
TODAY = date.today()
JPG = b"\xff\xd8\xff\xe0" + b"7" * 200


@pytest.fixture(autouse=True)
def fresh_caches():
    liveness._match_cache.update(at=0.0, value=None)
    audit_service._seen.clear()
    yield
    liveness._match_cache.update(at=0.0, value=None)
    audit_service._seen.clear()


@pytest.fixture
def client(db):
    from app.routers import privacy
    return TestClient(_api(db, privacy.router))          # with the app's error answers (codes)


def titles(db, emp) -> list[str]:
    return [n.title for n in db.query(Notification).filter(Notification.employee_id == emp.id)]


# ─────────────────────────────────────────────────────────────── P1 two-step sign-in levels

def test_two_step_can_cover_hr_managers_or_everyone(db):
    hr, boss, ravi = (make_employee(db, "Hera", role="admin"), make_employee(db, "Boss", role="manager"),
                      make_employee(db, "Ravi"))
    pol = login_security.policy(db)
    assert pol["mfa_required_for"] == ("hr" if pol["mfa_required_for_hr"] else "none")    # before §77: the old flag
    login_security.save_policy(db, {"mfa_required_for": "hr_managers"})
    assert [login_security.requirement(db, e)["required"] for e in (hr, boss, ravi)] == [True, True, False]
    assert login_security.policy(db)["mfa_required_for_hr"] is True
    login_security.save_policy(db, {"mfa_required_for": "everyone"})
    assert login_security.requirement(db, ravi)["required"] is True
    assert login_security.requirement(db, ravi)["app_only"] is False                    # the app rule is HR's
    login_security.save_policy(db, {"mfa_required_for": "none"})
    assert not any(login_security.requirement(db, e)["required"] for e in (hr, boss, ravi))
    assert login_security.policy(db)["mfa_required_for_hr"] is False
    with pytest.raises(HTTPException):
        login_security.save_policy(db, {"mfa_required_for": "robots"})
    login_security.save_policy(db, {"mfa_required_for_hr": True})                       # an older client's switch
    assert login_security.policy(db)["mfa_required_for"] == "hr"


def test_sign_in_by_code_stays_for_everyone_but_hr(db):
    login_security.save_policy(db, {"mfa_required_for": "everyone"})
    boss, hr = make_employee(db, "Boss", role="manager"), make_employee(db, "Hera", role="admin")
    assert login_codes.refusal(db, boss, "login") is None                 # the code already proves the phone
    assert login_codes.refusal(db, hr, "login")[0] == "hr_code_sign_in"


# ─────────────────────────────────────────────────────────────── P2 photo views audited

def test_a_photo_view_is_logged_once_per_viewer_and_photo_in_ten_minutes(db):
    hr, boss = make_employee(db, "Hera", role="admin"), make_employee(db, "Boss", role="manager")
    once = audit_service.log_view_once
    assert once(db, "punch_photo_viewed", hr.id, "punch:1", details={"punch_id": 1})
    assert not once(db, "punch_photo_viewed", hr.id, "punch:1", details={"punch_id": 1})
    assert once(db, "punch_photo_viewed", boss.id, "punch:1", details={"punch_id": 1})     # another viewer
    assert once(db, "punch_photo_viewed", hr.id, "punch:2", details={"punch_id": 2})       # another photo
    audit_service._seen[("punch_photo_viewed", hr.id, "punch:1")] -= 601                   # ten minutes on
    assert once(db, "punch_photo_viewed", hr.id, "punch:1", details={"punch_id": 1})
    assert db.query(AuditLog).filter(AuditLog.action == "punch_photo_viewed").count() == 4


def test_hr_viewing_a_punch_photo_is_logged_and_the_owner_is_not(db, tmp_path):
    hr, ravi = make_employee(db, "Hera", role="admin"), make_employee(db, "Ravi")
    log = AttendanceLog(employee_id=ravi.id, date=TODAY)
    db.add(log)
    db.flush()
    path = os.path.join(str(tmp_path), "punch.jpg")
    filestore.write(path, JPG, scan=False)
    p = AttendancePunch(employee_id=ravi.id, log_id=log.id, punched_at=datetime.utcnow(), kind="in", source="selfie",
                        photo_path=path)
    db.add(p)
    db.commit()
    who = {"u": ravi}
    api = _api(db, device_routes.photos_router)
    api.dependency_overrides[get_current_user] = lambda: who["u"]
    web = TestClient(api)
    assert web.get(f"/api/attendance/punches/{p.id}/photo").content == JPG
    assert db.query(AuditLog).filter(AuditLog.action == "punch_photo_viewed").count() == 0
    who["u"] = hr
    assert web.get(f"/api/attendance/punches/{p.id}/photo").status_code == 200
    assert web.get(f"/api/attendance/punches/{p.id}/photo").status_code == 200          # the same view again
    row = db.query(AuditLog).filter(AuditLog.action == "punch_photo_viewed").one()
    assert row.performed_by == hr.id and str(row.resource_id) == str(ravi.id)


# ─────────────────────────────────────────────────────────────── P3 face match threshold

def test_the_face_match_threshold_is_a_setting_and_a_camera_can_have_its_own(db):
    assert liveness.match_threshold(db) == liveness.DEFAULT_MATCH == 0.45
    assert liveness.save_match_threshold(db, 0.6) == 0.6
    out = face_events.process(db, None, {"email": "someone@example.com", "score": 0.55})
    assert out["recorded"] is False and "needs 0.60" in out["reason"]
    cam = Camera(name="Gate 1", model_camera_id="cam-1", direction="in", is_active=True, min_score=0.5)
    db.add(cam)
    db.commit()
    assert liveness.match_for(db, cam) == 0.5 and liveness.match_for(db, None) == 0.6
    out = face_events.process(db, None, {"email": "someone@example.com", "score": 0.55, "camera_id": "cam-1"})
    assert "Match too low" not in (out.get("reason") or "")
    assert liveness.save_match_threshold(db, None) == 0.6                                # None leaves it
    with pytest.raises(ValidationError):
        FaceSettingsIn(match_threshold=0.95)
    with pytest.raises(ValidationError):
        CameraUpdate(min_score=0.2)
    assert CameraUpdate(min_score=None).model_dump(exclude_unset=True) == {"min_score": None}   # clears it


# ─────────────────────────────────────────────────────────────── P4 privacy requests

def test_an_employee_files_a_request_and_hr_works_it_to_the_end(client, db, people):
    hr, alice, asst = people["hr"], people["alice"], people["asst"]
    body = {"kind": "correction", "details": "My father's name is spelt wrong"}
    r = client.post("/api/privacy/me/requests", json=body, headers=auth(alice))
    assert r.status_code == 201, r.text
    rid = r.json()["id"]
    assert r.json()["due_on"] == str(TODAY + timedelta(days=30)) and "history" not in r.json()
    again = client.post("/api/privacy/me/requests", json=body, headers=auth(alice))
    assert again.status_code == 409 and again.json()["code"] == "request_open"
    assert "Privacy request" in titles(db, hr)
    items = [i for i in inbox.items_for(db, hr) if i["kind"] == "privacy_request"]
    assert [i["id"] for i in items] == [rid] and items[0]["link"] == f"/privacy/admin?tab=requests&id={rid}"
    assert items[0]["title"] == "Privacy request: Alice" and items[0]["subtitle"].startswith("Correction · due")
    assert not [i for i in inbox.items_for(db, asst) if i["kind"] == "privacy_request"]    # no privacy area
    assert client.get(f"/api/privacy/requests/{rid}", headers=auth(hr)).json()["id"] == rid
    assert client.get("/api/privacy/requests/9999", headers=auth(hr)).status_code == 404
    assert client.get(f"/api/privacy/requests/{rid}", headers=auth(alice)).status_code == 403
    act = f"/api/privacy/requests/{rid}/act"
    assert client.post(act, json={"action": "start"}, headers=auth(asst)).status_code == 403   # no privacy area
    assert client.get("/api/privacy/requests", headers=auth(asst)).status_code == 200        # reads the register
    r = client.post(act, json={"action": "start"}, headers=auth(hr))
    assert r.json()["status"] == "in_progress" and r.json()["owner"] == hr.name
    later = str(TODAY + timedelta(days=60))
    assert client.post(act, json={"action": "extend", "extend_to": str(TODAY), "note": "Waiting on the bank"},
                       headers=auth(hr)).status_code == 422
    assert client.post(act, json={"action": "extend", "extend_to": later, "note": "no"},
                       headers=auth(hr)).status_code == 422
    r = client.post(act, json={"action": "extend", "extend_to": later, "note": "Waiting on the school records"},
                    headers=auth(hr))
    assert r.json()["due_on"] == later and r.json()["extension_reason"] == "Waiting on the school records"
    assert client.post(act, json={"action": "done", "note": "ok"}, headers=auth(hr)).status_code == 422
    r = client.post(act, json={"action": "done", "note": "Corrected the father's name in the profile"}, headers=auth(hr))
    assert r.json()["status"] == "done" and [h["action"] for h in r.json()["history"]] == \
        ["received", "start", "extend", "done"]
    assert "Your privacy request" in titles(db, alice)
    assert client.post(act, json={"action": "start"}, headers=auth(hr)).json()["code"] == "request_closed"
    assert client.post(act, json={"action": "note", "note": "Told her on the phone"}, headers=auth(hr)).status_code == 200
    mine = client.get("/api/privacy/me/requests", headers=auth(alice)).json()
    assert mine[0]["status"] == "done" and mine[0]["outcome"].startswith("Corrected") and "history" not in mine[0]
    assert not [i for i in inbox.items_for(db, hr) if i["kind"] == "privacy_request"]
    assert client.get("/api/privacy/me/requests", headers=auth(people["bob"])).json() == []


def test_a_deletion_request_removes_a_leavers_data_unless_held(client, db, people, monkeypatch):
    hr, bob = people["hr"], people["bob"]
    r = client.post("/api/privacy/requests", headers=auth(hr),
                    json={"kind": "deletion", "details": "Please delete my data", "employee_id": bob.id})
    assert r.status_code == 201, r.text
    url = f"/api/privacy/requests/{r.json()['id']}/anonymise"
    assert client.post(url, headers=auth(hr)).json()["code"] == "still_employed"
    bob.is_active = False
    db.commit()
    hold = client.post("/api/privacy/holds", json={"employee_id": bob.id, "reason": "Labour court case"},
                       headers=auth(hr))
    assert client.post(url, headers=auth(hr)).json()["code"] == "legal_hold"
    client.post(f"/api/privacy/holds/{hold.json()['id']}/release", headers=auth(hr))
    called = []
    monkeypatch.setattr(retention, "anonymise", lambda db, emp: called.append(emp.id) or {"profile": 1})
    done = client.post(url, headers=auth(hr))
    assert done.status_code == 200 and done.json()["status"] == "done" and called == [bob.id]
    assert db.query(RetentionMark).filter_by(employee_id=bob.id, kind="anonymised").count() == 1
    outside = client.post("/api/privacy/requests", headers=auth(hr),
                          json={"kind": "deletion", "details": "A former applicant asks", "requester_name": "Kiran",
                                "requester_contact": "kiran@example.com", "channel": "letter"}).json()
    assert outside["requester_name"] == "Kiran" and outside["employee_id"] is None
    r = client.post(f"/api/privacy/requests/{outside['id']}/anonymise", headers=auth(hr))
    assert r.json()["code"] == "no_person"
    future = (datetime.utcnow() + timedelta(days=3)).isoformat()
    bad = client.post("/api/privacy/requests", headers=auth(hr),
                      json={"kind": "other", "details": "Came by post", "requester_name": "X", "received_at": future})
    assert bad.status_code == 422


def test_an_access_request_gets_the_my_data_zip_for_hr_to_send(client, db, people, tmp_path, monkeypatch):
    monkeypatch.setattr(vault, "FILES_DIR", str(tmp_path))
    hr, alice = people["hr"], people["alice"]
    rid = client.post("/api/privacy/requests", headers=auth(hr),
                      json={"kind": "access", "details": "Send me my data", "employee_id": alice.id}).json()["id"]
    r = client.get(f"/api/privacy/requests/{rid}/export", headers=auth(hr))
    assert r.status_code == 200 and r.headers["content-type"] == "application/zip"
    assert zipfile.ZipFile(io.BytesIO(r.content)).namelist()
    assert db.query(AuditLog).filter(AuditLog.action == "privacy_request_exported").count() == 1
    other = client.post("/api/privacy/requests", headers=auth(hr),
                        json={"kind": "objection", "details": "No photos on the board", "employee_id": alice.id}).json()
    assert client.get(f"/api/privacy/requests/{other['id']}/export", headers=auth(hr)).json()["code"] == "not_access"


def test_reminders_before_the_due_day_and_when_overdue_each_once(db, people):
    hr, alice = people["hr"], people["alice"]
    r = db.get(PrivacyRequest, prs.file_mine(db, alice, "objection", "Stop using my photo on the board")["id"])
    assert prs.run_daily(db, today=r.due_on - timedelta(days=10)) == 0
    assert prs.run_daily(db, today=r.due_on - timedelta(days=5)) == 1
    assert prs.run_daily(db, today=r.due_on - timedelta(days=4)) == 0
    assert prs.run_daily(db, today=r.due_on + timedelta(days=1)) == 1
    assert {"Privacy request due soon", "Privacy request overdue"} <= set(titles(db, hr))
    for bad in (0, 91, True):
        with pytest.raises(HTTPException):
            prs.save_settings(db, bad)
    assert prs.save_settings(db, 15) == {"days": 15}
    quick = prs.file_mine(db, alice, "access", "Everything you hold about me")
    assert quick["due_on"] == str(TODAY + timedelta(days=15))
    r.status, r.closed_at = "done", datetime.utcnow() - timedelta(days=8 * 365)
    db.commit()
    assert prs.purge_closed(db) == 1
