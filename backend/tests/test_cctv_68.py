"""Roadmap §68: CCTV alerts for cash-handling and vault areas: the signed event API (idempotent, rules, dedupe,
rate limit), CCTV staff per site, the queue, evidence custody, jobs, retention, HR setup, the opt-in module and
CCTV staff signing in on an HR-only install.

    pytest tests/test_cctv_68.py -v
"""
import base64
import hashlib
import io
import json
import os
import time
import uuid
import zipfile
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from PIL import Image
from starlette.requests import Request

from app.core.config import settings
from app.core.dependencies import get_current_user
from app.core.security import create_access_token
from app.models.audit_log import AuditLog
from app.models.cctv import (CctvAction, CctvAlert, CctvCamera, CctvCameraOutage, CctvEvent, CctvEvidence,
                             CctvEvidenceAccess, CctvSource, CctvStaff)
from app.models.location import Location
from app.models.notification import Notification
from app.models.org import LegalEntity
from app.routers import cctv as routes
from app.services import cctv_alerts as svc
from app.services import company_kind, filestore, webhooks
from test_file_links_48 import _api
from test_punches import db, make_employee  # noqa: F401  (fixture)

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def setup_env(monkeypatch, tmp_path):
    monkeypatch.setattr(svc, "EVIDENCE_DIR", str(tmp_path / "cctv"))
    monkeypatch.setattr(settings, "PORTAL_MODE", "all_roles")
    company_kind.forget()
    yield
    company_kind.forget()


def jpeg(color="red", size=(320, 240)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", size, color).save(buf, "JPEG", quality=80)
    return buf.getvalue()


def staff(db, name, site, level):  # noqa: F811
    e = make_employee(db, name)
    e.location_id = site.id
    db.add(CctvStaff(employee_id=e.id, location_id=site.id, level=level))
    db.commit()
    return e


def world(db, **zone_kw):  # noqa: F811
    ent = LegalEntity(name="Acme Lotteries", country="IN", currency="INR", timezone="Asia/Kolkata",
                      payroll_pack="india", registration={}, rules={"modules_on": ["cctv"]}, is_default=True)
    db.add(ent)
    db.flush()
    a = Location(name="Kingston", timezone="Asia/Kolkata", is_active=True, entity_id=ent.id)
    b = Location(name="Montego", timezone="Asia/Kolkata", is_active=True, entity_id=ent.id)
    db.add_all([a, b])
    db.commit()
    hr = make_employee(db, "Hr", role="admin")
    made = svc.save_source(db, hr, None, {"entity_id": ent.id, "name": "Detector"})
    zone = svc.save_zone(db, hr, None, {"location_id": a.id, "code": "VAULT1", "name": "Vault 1", "kind": "vault",
                                       "purpose": "Watch cash handling in the vault", **zone_kw})
    cam = svc.save_camera(db, hr, None, {"source_id": made["id"], "source_ref": "cam-01", "zone_id": zone["id"],
                                         "name": "Vault cam"})
    rule = svc.save_rule(db, hr, None, {"zone_id": zone["id"], "event_type": "cash_unattended",
                                        "label": "Cash left unattended", "min_confidence": 0.6, "severity": "high",
                                        "when": "always", "dedupe_minutes": 10})
    w = SimpleNamespace(ent=ent, a=a, b=b, hr=hr, src_id=made["id"], secret=made["secret"], zone_id=zone["id"],
                        cam_id=cam["id"], rule_id=rule["id"])
    w.op_a = staff(db, "Opal", a, "operator")
    w.sup_a = staff(db, "Supri", a, "supervisor")
    w.op_b = staff(db, "Obed", b, "operator")
    w.who = {"u": w.op_a}
    api = _api(db, routes.router)
    api.dependency_overrides[get_current_user] = lambda: w.who["u"]
    w.c = TestClient(api)
    return w


def event(**kw):
    now = datetime.now(timezone.utc).replace(microsecond=0)
    body = {"v": 1, "event_id": f"e-{uuid.uuid4().hex}", "camera": "cam-01", "type": "cash_unattended",
            "confidence": 0.9, "occurred_at": now.isoformat(), "model": {"name": "cashnet", "version": "1.0"},
            "snapshots": [base64.b64encode(jpeg()).decode()], "clip_url": "https://vms.example/clip/1"}
    body.update(kw)
    return body


def send(w, body, path="/api/cctv/events", secret=None, ts=None, source=None):
    raw = json.dumps(body).encode()
    t = str(int(time.time()) if ts is None else ts)
    return w.c.post(path, content=raw, headers={
        "Content-Type": "application/json", "X-Cctv-Source": str(source or w.src_id), "X-Timestamp": t,
        "X-Signature": webhooks.sign(secret or w.secret, f"{t}.".encode() + raw)})


def told(db, emp, start="CCTV alert"):  # noqa: F811
    return db.query(Notification).filter(Notification.employee_id == emp.id, Notification.title.like(f"{start}%")).count()


# ─────────────────────────────────────────────── the signed event API

def test_a_signed_event_makes_an_alert_keeps_the_picture_and_tells_the_site(db):  # noqa: F811
    w = world(db)
    r = send(w, event())
    assert r.status_code == 202, r.text
    out = r.json()
    assert out["outcome"] == "alerted" and out["alert_id"] and out["reason"] is None
    a = db.get(CctvAlert, out["alert_id"])
    assert (a.status, a.severity, a.label, a.location_id, a.clip_url) == ("new", "high", "Cash left unattended",
                                                                          w.a.id, "https://vms.example/clip/1")
    ev = db.query(CctvEvidence).one()
    full = os.path.join(svc.EVIDENCE_DIR, ev.path)
    assert ev.sha256 == hashlib.sha256(jpeg()).hexdigest() and ev.path == f"{a.id}/{ev.sha256}.jpg"
    assert open(full, "rb").read()[:8] == b"HRMSENC1"                              # encrypted at rest
    assert told(db, w.op_a) == 1 and told(db, w.sup_a) == 1 and told(db, w.op_b) == 0
    assert db.get(CctvSource, w.src_id).last_seen_at is not None


def test_signature_time_and_one_answer_per_event(db):  # noqa: F811
    w = world(db)
    body = event()
    r = send(w, body, secret="wrong")
    assert r.status_code == 401 and r.json()["code"] == "bad_signature"
    assert db.get(CctvSource, w.src_id).refused_count == 1
    assert send(w, body, ts=int(time.time()) - 600).json()["code"] == "stale_signature"
    first = send(w, body).json()
    again = send(w, body)
    assert again.status_code == 202 and again.json() == first                       # a retry: the same answer
    assert db.query(CctvEvent).count() == 1 and db.query(CctvEvidence).count() == 1
    merged = send(w, event(snapshots=[base64.b64encode(jpeg("blue")).decode()])).json()
    assert merged["outcome"] == "merged" and merged["alert_id"] == first["alert_id"]
    a = db.get(CctvAlert, first["alert_id"])
    assert a.repeat_count == 2 and db.query(CctvEvidence).count() == 2
    assert told(db, w.op_a) == 1                                                    # a merge tells nobody again


def test_events_that_raise_no_alert_are_kept_with_the_reason(db, monkeypatch):  # noqa: F811
    w = world(db, hours={"start": "09:00", "end": "18:00", "days": [0, 1, 2, 3, 4, 5, 6]})
    low = send(w, event(confidence=0.3)).json()
    assert (low["outcome"], low["reason"], low["alert_id"]) == ("not_alerted", "low_confidence", None)
    assert send(w, event(type="drawer_open")).json()["reason"] == "no_rule"
    src = db.get(CctvSource, w.src_id)
    src.approved_versions = ["2.0"]
    db.commit()
    assert send(w, event()).json()["reason"] == "model_not_approved"
    src.approved_versions = []
    db.commit()
    svc.save_rule(db, w.hr, w.rule_id, {"when": "in_hours"})
    night = (datetime.now(ZoneInfo("Asia/Kolkata")) - timedelta(days=1)).replace(hour=2, minute=0, second=0,
                                                                              microsecond=0)
    assert send(w, event(occurred_at=night.isoformat())).json()["reason"] == "outside_hours"
    assert db.query(CctvEvidence).count() == 0 and db.query(CctvAlert).count() == 0  # no pictures without an alert
    assert db.query(CctvEvent).filter(CctvEvent.outcome == "not_alerted").count() == 4


def test_bad_events_are_refused(db):  # noqa: F811
    w = world(db)
    r = send(w, event(camera="cam-99"))
    assert r.status_code == 422 and r.json()["code"] == "unknown_camera"
    assert "cam-99" in db.get(CctvSource, w.src_id).last_error
    assert send(w, event(snapshots=[base64.b64encode(b"not a picture").decode()])).status_code == 422
    big = jpeg(size=(4000, 3000))
    if len(big) <= svc.MAX_PICTURE:                                                 # make it surely too big
        big = big + b"\0" * (svc.MAX_PICTURE + 1 - len(big))
    assert send(w, event(snapshots=[base64.b64encode(big).decode()])).status_code == 413
    assert send(w, event(occurred_at="yesterday")).status_code == 422
    w.ent.rules = {}                                                                # the opt-in module is off
    db.commit()
    company_kind.forget()
    r = send(w, event())
    assert r.status_code == 409 and r.json()["code"] == "module_off"


def test_a_noisy_camera_is_rate_limited_and_supervisors_told_once(db, monkeypatch):  # noqa: F811
    w = world(db)
    monkeypatch.setattr(svc, "RATE_PER_MINUTE", 2)
    outs = [send(w, event()).json()["outcome"] for _ in range(4)]
    assert outs == ["alerted", "merged", "not_alerted", "not_alerted"]
    assert db.query(CctvEvent).filter(CctvEvent.reason == "rate_limited").count() == 2
    assert told(db, w.sup_a, "Camera sends too many events") == 1


# ─────────────────────────────────────────────── who sees what

def test_staff_see_only_their_sites_and_hr_only_sets_up(db):  # noqa: F811
    w = world(db)
    aid = send(w, event()).json()["alert_id"]
    assert w.c.get("/api/cctv/alerts").json()["total"] == 1
    w.who["u"] = w.op_b
    assert w.c.get("/api/cctv/alerts").json()["total"] == 0
    assert w.c.get(f"/api/cctv/alerts/{aid}").status_code == 404
    w.who["u"] = make_employee(db, "Plain")
    assert w.c.get("/api/cctv/alerts").status_code == 403
    w.who["u"] = w.hr                                                               # HR: setup, not alerts
    assert w.c.get("/api/cctv/alerts").status_code == 403
    setup = w.c.get("/api/cctv/setup").json()
    assert [z["code"] for z in setup["zones"]] == ["VAULT1"] and "secret" not in json.dumps(setup["sources"])
    r = w.c.post("/api/cctv/setup/staff", json={"employee_id": w.hr.id, "location_id": w.a.id, "level": "supervisor"})
    assert r.status_code == 403                                                     # never to oneself
    w.who["u"] = w.op_a
    assert w.c.get("/api/cctv/setup").status_code == 403


def test_the_queue_actions_and_their_rules(db):  # noqa: F811
    w = world(db)
    aid = send(w, event()).json()["alert_id"]
    c = w.c
    assert c.post(f"/api/cctv/alerts/{aid}/acknowledge").json()["status"] == "acknowledged"
    assert c.post(f"/api/cctv/alerts/{aid}/assign", json={"assignee_id": w.op_b.id}).status_code == 422
    r = c.post(f"/api/cctv/alerts/{aid}/assign", json={"assignee_id": w.sup_a.id})
    assert r.json()["assignee"] == "Supri" and told(db, w.sup_a, "CCTV alert for you") == 1
    assert c.post(f"/api/cctv/alerts/{aid}/resolve", json={}).status_code == 422     # a note is needed
    assert c.post(f"/api/cctv/alerts/{aid}/reopen", json={"note": "Look again"}).status_code == 403
    assert c.post(f"/api/cctv/alerts/{aid}/hold", json={"note": "Police asked"}).status_code == 403
    out = c.post(f"/api/cctv/alerts/{aid}/false-positive", json={"note": "A staff member counting, all fine"}).json()
    assert out["status"] == "false_positive" and out["closed_by"] == "Opal"
    assert c.post(f"/api/cctv/alerts/{aid}/resolve", json={"note": "again"}).status_code == 409
    w.who["u"] = w.sup_a
    assert c.post(f"/api/cctv/alerts/{aid}/reopen", json={"note": "Check the other angle"}).json()["status"] == "acknowledged"
    assert c.post(f"/api/cctv/alerts/{aid}/hold", json={"note": "Police asked for it"}).json()["legal_hold"] is True
    assert c.post(f"/api/cctv/alerts/{aid}/hold", json={"note": "twice"}).status_code == 409
    acts = [x.action for x in db.query(CctvAction).filter_by(alert_id=aid).order_by(CctvAction.id)]
    assert acts == ["acknowledge", "assign", "false-positive", "reopen", "hold"]
    assert db.query(AuditLog).filter(AuditLog.action == "cctv_alert_hold").count() == 1


def test_an_escalated_alert_is_acknowledged_by_a_supervisor(db):  # noqa: F811
    w = world(db)
    aid = send(w, event()).json()["alert_id"]
    assert w.c.post(f"/api/cctv/alerts/{aid}/escalate", json={"note": "Looks real"}).json()["status"] == "escalated"
    assert told(db, w.sup_a, "CCTV alert escalated") == 1
    assert w.c.post(f"/api/cctv/alerts/{aid}/acknowledge").status_code == 403
    w.who["u"] = w.sup_a
    assert w.c.post(f"/api/cctv/alerts/{aid}/acknowledge").json()["status"] == "acknowledged"


# ─────────────────────────────────────────────── evidence

def test_a_picture_is_watermarked_logged_and_checked_against_its_hash(db):  # noqa: F811
    w = world(db)
    aid = send(w, event()).json()["alert_id"]
    ev = db.query(CctvEvidence).one()
    r = w.c.get(f"/api/cctv/evidence/{ev.id}.jpg")
    assert r.status_code == 200 and r.headers["content-type"] == "image/jpeg" and r.headers["cache-control"] == "no-store"
    assert r.content != jpeg() and Image.open(io.BytesIO(r.content)).format == "JPEG"   # watermarked
    assert db.query(CctvEvidenceAccess).filter_by(evidence_id=ev.id, actor_id=w.op_a.id, action="view").count() == 1
    w.who["u"] = w.op_b
    assert w.c.get(f"/api/cctv/evidence/{ev.id}.jpg").status_code == 404
    w.who["u"] = w.op_a
    full = os.path.join(svc.EVIDENCE_DIR, ev.path)
    open(full + filestore.HELD, "w").write("waiting")
    assert w.c.get(f"/api/cctv/evidence/{ev.id}.jpg").json()["code"] == "evidence_held"
    os.remove(full + filestore.HELD)
    filestore.write(full, jpeg("green"))                                            # changed behind our back
    r = w.c.get(f"/api/cctv/evidence/{ev.id}.jpg")
    assert r.status_code == 409 and r.json()["code"] == "evidence_changed"
    assert db.query(AuditLog).filter(AuditLog.action == "cctv_evidence_changed").count() == 1
    assert w.c.get(f"/api/cctv/alerts/{aid}").json()["pictures"][0]["removed"] is False


def test_a_supervisor_exports_with_a_reason_and_a_hash_manifest(db):  # noqa: F811
    w = world(db)
    aid = send(w, event()).json()["alert_id"]
    assert w.c.post(f"/api/cctv/alerts/{aid}/export", json={"reason": "For the police"}).status_code == 403
    w.who["u"] = w.sup_a
    r = w.c.post(f"/api/cctv/alerts/{aid}/export", json={"reason": "For the police"})
    assert r.status_code == 200 and r.headers["content-type"] == "application/zip"
    z = zipfile.ZipFile(io.BytesIO(r.content))
    man = json.loads(z.read("manifest.json"))
    ev = db.query(CctvEvidence).one()
    f = man["files"][0]
    assert man["reason"] == "For the police" and f["original_sha256"] == ev.sha256
    assert hashlib.sha256(z.read(f["file"])).hexdigest() == f["file_sha256"]
    assert json.loads(z.read("alert.json"))["id"] == aid
    assert db.query(CctvEvidenceAccess).filter_by(action="export").count() == 1
    assert db.query(AuditLog).filter(AuditLog.action == "cctv_evidence_exported").count() == 1


# ─────────────────────────────────────────────── jobs and retention

def test_escalation_once_and_a_silent_camera_goes_offline(db):  # noqa: F811
    w = world(db)
    aid = send(w, event()).json()["alert_id"]
    a = db.get(CctvAlert, aid)
    a.received_at = datetime.utcnow() - timedelta(minutes=svc.ESCALATE_MINUTES + 1)
    cam = db.get(CctvCamera, w.cam_id)
    cam.last_seen_at = datetime.utcnow() - timedelta(minutes=svc.OFFLINE_MINUTES + 1)
    db.commit()
    assert svc.run_minutely(db) == {"escalated": 1, "offline": 1}
    assert svc.run_minutely(db) == {"escalated": 0, "offline": 0}
    assert told(db, w.sup_a, "CCTV alert waiting") == 1 and told(db, w.sup_a, "Camera offline") == 1
    assert cam.offline_since and db.query(CctvCameraOutage).filter_by(ended_at=None).count() == 1
    db.query(CctvCameraOutage).one().started_at = datetime.utcnow() - timedelta(minutes=30)
    db.commit()
    svc.heartbeat(db, db.get(CctvSource, w.src_id), [{"camera": "cam-01", "state": "online"},
                                                    {"camera": "cam-77", "state": "online"}])
    assert cam.offline_since is None and db.query(CctvCameraOutage).filter_by(ended_at=None).count() == 0
    assert "cam-77" in db.get(CctvSource, w.src_id).last_error
    w.who["u"] = w.sup_a
    d = w.c.get("/api/cctv/dashboard").json()
    assert d["total"] == 1 and d["open_now"] == 1 and d["cameras"][0]["uptime"] < 100


def test_retention_removes_old_pictures_but_keeps_held_and_open_alerts(db):  # noqa: F811
    w = world(db)
    ids = [send(w, event(camera="cam-01", type="cash_unattended", event_id=f"r-{i}",
                         snapshots=[base64.b64encode(jpeg(c)).decode()])).json()["alert_id"]
           for i, c in enumerate(("red", "blue", "green"))]
    assert len(set(ids)) == 1                                                       # merged into one alert
    a = db.get(CctvAlert, ids[0])
    old = datetime.utcnow() - timedelta(days=40)
    for ev in db.query(CctvEvidence):
        ev.created_at = old
    db.commit()
    assert svc.purge_evidence(db) == 0                                              # the alert is open
    a.status = "resolved"
    a.legal_hold = True
    db.commit()
    assert svc.purge_evidence(db) == 0                                              # on legal hold
    a.legal_hold = False
    db.commit()
    assert svc.purge_evidence(db) == 3
    ev = db.query(CctvEvidence).first()
    assert ev.purged_at and ev.sha256 and not os.path.exists(os.path.join(svc.EVIDENCE_DIR, ev.path))
    orphan = os.path.join(svc.EVIDENCE_DIR, "999", "x.jpg")
    os.makedirs(os.path.dirname(orphan), exist_ok=True)
    open(orphan, "wb").write(b"x")
    os.utime(orphan, (time.time() - 2 * 86400, time.time() - 2 * 86400))
    svc.purge_evidence(db)
    assert not os.path.exists(orphan)
    w.who["u"] = w.op_a
    assert w.c.get(f"/api/cctv/evidence/{ev.id}.jpg").status_code == 410


# ─────────────────────────────────────────────── setup checks

def test_setup_checks_company_hours_and_use(db):  # noqa: F811
    w = world(db)
    other = LegalEntity(name="Other Co", country="IN", currency="INR", timezone="Asia/Kolkata", payroll_pack="india",
                        registration={}, rules={})
    db.add(other)
    db.flush()
    far = Location(name="Far", timezone="Asia/Kolkata", is_active=True, entity_id=other.id)
    db.add(far)
    db.commit()
    zone2 = svc.save_zone(db, w.hr, None, {"location_id": far.id, "code": "C1", "name": "Counter", "purpose": "Counter cash"})
    with pytest.raises(HTTPException) as e:
        svc.save_camera(db, w.hr, None, {"source_id": w.src_id, "source_ref": "cam-02", "zone_id": zone2["id"], "name": "X"})
    assert e.value.detail[0]["loc"][-1] == "zone_id"
    with pytest.raises(HTTPException) as e:
        svc.save_rule(db, w.hr, None, {"zone_id": zone2["id"], "event_type": "vault_open", "label": "Vault open",
                                       "when": "out_of_hours"})
    assert e.value.detail[0]["loc"][-1] == "when"
    send(w, event())
    with pytest.raises(HTTPException) as e:
        svc.delete_zone(db, w.hr, w.zone_id)
    assert e.value.status_code == 409
    rotated = svc.rotate_source(db, w.hr, w.src_id)
    assert rotated["secret"] != w.secret
    assert send(w, event()).status_code == 401                                      # the old secret stops
    assert send(w, event(), secret=rotated["secret"]).status_code == 202
    assert db.query(AuditLog).filter(AuditLog.action == "cctv_source_secret_rotated").count() == 1


# ─────────────────────────────────────────────── the opt-in module and HR-only sign-in

def test_cctv_is_opt_in_and_sign_in_security_is_untouched(db):  # noqa: F811
    assert "cctv" in company_kind.off_of(LegalEntity(rules={})) and "cctv" in company_kind.off_of(LegalEntity(rules={"kind": "all"}))
    assert "cctv" not in company_kind.off_of(LegalEntity(rules={"modules_on": ["cctv"]}))
    assert "cctv" not in company_kind.off_of(LegalEntity(rules={"modules_off": ["cctv", "ai"], "modules_on": ["cctv"]}))
    assert company_kind.off_of(LegalEntity(rules={"modules_off": ["ai"], "modules_on": []})) == ["ai", "cctv", "supplies"]
    assert company_kind.module_of("/api/cctv/alerts") == "cctv"
    assert company_kind.module_of("/api/cctv/events") is None and company_kind.module_of("/api/cctv/heartbeat") is None
    assert company_kind.module_of("/api/security/me") is None


def _req(path):
    return Request({"type": "http", "method": "GET", "path": path, "headers": [], "query_string": b""})


def test_hr_only_lets_cctv_staff_in_but_only_to_cctv(db, monkeypatch):  # noqa: F811
    from app.core.dependencies import HR_ONLY_DETAIL, portal_access_error
    w = world(db)
    monkeypatch.setattr(settings, "PORTAL_MODE", "hr_only")
    plain = make_employee(db, "Plain")
    plain.location_id = w.a.id
    db.commit()
    assert portal_access_error(w.op_a) is None and portal_access_error(plain) == HR_ONLY_DETAIL
    token = create_access_token({"sub": str(w.op_a.id)})
    assert get_current_user(_req("/api/cctv/alerts"), token, db).id == w.op_a.id
    assert get_current_user(_req("/api/auth/me"), token, db).id == w.op_a.id
    for path in ("/api/employees", "/api/leaves", "/api/cctv/setup"):
        with pytest.raises(HTTPException) as e:
            get_current_user(_req(path), token, db)
        assert e.value.status_code == 403, path
    db.query(CctvStaff).filter_by(employee_id=w.op_a.id).delete()                  # role removed: out at once
    db.commit()
    with pytest.raises(HTTPException):
        get_current_user(_req("/api/cctv/alerts"), token, db)
    monkeypatch.setattr(settings, "PORTAL_MODE", "all_roles")
    assert get_current_user(_req("/api/leaves"), token, db).id == w.op_a.id          # all_roles: as before


def test_permissions_mark_cctv_staff_for_the_menu(db):  # noqa: F811
    from app.core.dependencies import current_permissions
    w = world(db)
    assert "cctv.desk" in current_permissions(w.op_a, db) and "cctv.supervise" not in current_permissions(w.op_a, db)
    assert "cctv.supervise" in current_permissions(w.sup_a, db)
    assert "cctv.desk" not in current_permissions(w.hr, db)
    w.ent.rules = {}
    db.commit()
    company_kind.forget()
    assert "cctv.desk" not in current_permissions(w.op_a, db)                       # module off: no menu


def test_an_error_never_leaves_a_half_written_event(db, monkeypatch):  # noqa: F811
    w = world(db)

    def boom(*a, **k):
        raise RuntimeError("disk full")
    monkeypatch.setattr(filestore, "write", boom)
    assert send(w, event(event_id="fail-1")).status_code == 500                     # the app answers 500
    assert db.query(CctvEvent).count() == 0 and db.query(CctvAlert).count() == 0
