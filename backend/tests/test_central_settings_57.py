"""Roadmap 57 (E): Central Settings. The system root sets the servers once (System Console -> Settings);
HR sees their state and keeps its own choices. No key or password is ever sent back.

    pytest tests/test_central_settings_57.py -v
"""
import json
import pathlib
import re
import smtplib
from datetime import datetime

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core.config import settings
from app.core.database import get_db
from app.core.dependencies import get_current_user, require_admin
from app.models.app_setting import AppSetting
from app.models.audit_log import AuditLog
from app.models.device import FaceServer
from app.models.system_user import SystemUser
from app.routers import ai_settings, devices, messaging as messaging_router, system_settings, wa_selfservice
from app.services import alert_service, central_settings, face_model, malware_scan, messaging, monitoring, system_root
from app.services import system_overview
from test_malware_scan_49 import FakeClamd
from test_punches import db, make_employee  # noqa: F401

pytestmark = pytest.mark.unit

SECRETS = ("mail-pass-0001", "twilio-token-0002", "ai-key-0003", "model-key-0004", "env-pass-0005", "meta-app-secret-0006")


class FakeSMTP:
    """Records sign-ins and mails; refuses the password "wrong"."""
    logins: list = []
    sent: list = []

    def __init__(self, host, port, timeout=None):
        self.host, self.port = host, port

    def starttls(self):
        pass

    def login(self, user, password):
        if password == "wrong":
            raise smtplib.SMTPAuthenticationError(535, b"no")
        FakeSMTP.logins.append((self.host, user, password))

    def sendmail(self, frm, to, msg):
        FakeSMTP.sent.append((self.host, frm, to, msg))

    def quit(self):
        pass

    close = quit


@pytest.fixture
def smtp(monkeypatch):
    FakeSMTP.logins, FakeSMTP.sent = [], []
    monkeypatch.setattr(smtplib, "SMTP", FakeSMTP)
    monkeypatch.setattr(smtplib, "SMTP_SSL", FakeSMTP)
    monkeypatch.setattr(settings, "SMTP_HOST", "smtp.env.example")
    monkeypatch.setattr(settings, "SMTP_PORT", 587)
    monkeypatch.setattr(settings, "SMTP_USER", "env@env.example")
    monkeypatch.setattr(settings, "SMTP_PASSWORD", "env-pass-0005")
    return FakeSMTP


@pytest.fixture
def env(db, monkeypatch):  # noqa: F811
    monkeypatch.setattr(face_model, "health", lambda db, server=None: {"status": "ok"})
    monkeypatch.setattr(central_settings, "_open_session", lambda: db)    # helpers without a session: this one
    monkeypatch.setattr(db, "close", lambda: None)
    hr = make_employee(db, "Hr", role="admin")
    root = SystemUser(name="Root", email="root@example.test", hashed_password="x", is_active=True,
                      created_at=datetime.utcnow())
    db.add(root)
    db.commit()
    api = FastAPI()
    for r in (ai_settings.router, devices.router, messaging_router.router, system_settings.router, wa_selfservice.router):
        api.include_router(r, prefix="/api")
    api.dependency_overrides[get_db] = lambda: db
    for dep in (get_current_user, require_admin, devices._group_hr, messaging_router._group_hr):
        api.dependency_overrides[dep] = lambda: hr
    api.dependency_overrides[system_root.current] = lambda: root
    from app.core import dependencies
    monkeypatch.setattr(dependencies, "ensure_may_manage_hr_access", lambda *a, **k: None)
    seen = []
    c = TestClient(api)
    real = c.request

    def request(*a, **k):
        r = real(*a, **k)
        seen.append(r.text)
        return r
    c.request = request
    return {"c": c, "hr": hr, "root": root, "seen": seen}


def no_secrets(env, db):  # noqa: F811
    audit = json.dumps([a.details for a in db.query(AuditLog).all()], default=str)
    for s in SECRETS:
        assert all(s not in t for t in env["seen"]), s
        assert s not in audit, s


def test_hr_is_refused_the_servers_but_keeps_its_own_choices(env, db):  # noqa: F811
    c = env["c"]
    for method, path, body in (("put", "/api/ai/settings", {"url": "http://ai.example:11434"}),
                               ("put", "/api/ai/settings", {"model": "qwen3.5:9b"}),
                               ("put", "/api/messaging/settings", {"provider": "twilio"}),
                               ("put", "/api/messaging/settings", {"twilio_token": "twilio-token-0002"}),
                               ("post", "/api/devices/servers", {"name": "Plant 2", "url": "https://p2.example"}),
                               ("put", "/api/devices/servers/1", {"url": "https://p3.example"}),
                               ("post", "/api/devices/servers/1/secret", None),
                               ("delete", "/api/devices/servers/1", None)):
        r = c.request(method, path, json=body)
        assert r.status_code == 403 and r.json()["detail"] == central_settings.ROOT_ONLY, (path, body)
    assert db.query(FaceServer).count() == 0 and not db.get(AppSetting, messaging.TWILIO_TOKEN)
    r = c.put("/api/ai/settings", json={"everyone": False, "voice": False})
    assert r.status_code == 200 and r.json()["features"]["everyone"] is False and r.json()["managed"] is True
    assert "url" not in r.json() and "api_key_hint" not in r.json()
    r = c.put("/api/messaging/settings", json={"channel": "sms", "events": {"payslip_ready": False}})
    assert r.status_code == 200 and r.json()["channel"] == "sms" and r.json()["events"]["payslip_ready"] is False
    assert "twilio" not in r.json() and "india" not in r.json() and r.json()["managed"] is True


def test_root_sets_the_ai_server_and_hr_sees_only_the_state(env, db, monkeypatch):  # noqa: F811
    from app.services import ai_model
    monkeypatch.setattr(ai_model, "list_models", lambda *a, **k: (_ for _ in ()).throw(ai_model.AIUnavailable("off")))
    c = env["c"]
    r = c.put("/api/system/settings/ai", json={"url": "http://ai.example:11434", "api_key": "ai-key-0003"})
    assert r.status_code == 200, r.text
    assert r.json()["url"] == "http://ai.example:11434" and r.json()["api_key_hint"] == "…0003"
    assert ai_model.get_config(db)["api_key"] == "ai-key-0003"
    hr_view = c.get("/api/ai/settings").json()
    assert hr_view["managed"] and "url" not in hr_view and "env_url" not in hr_view and hr_view["api_key_set"]
    row = db.query(AuditLog).filter(AuditLog.action == "ai_settings_updated").one()
    assert row.system_user_id == env["root"].id and row.performed_by is None
    no_secrets(env, db)


def test_root_manages_face_models_and_hr_sets_the_live_view(env, db):  # noqa: F811
    c = env["c"]
    r = c.post("/api/system/settings/face-servers", json={"name": "Central", "url": "https://model.example",
                                                         "api_key": "model-key-0004"})
    assert r.status_code == 201, r.text
    sid, secret = r.json()["id"], r.json()["webhook_secret"]
    assert r.json()["is_default"] and r.json()["api_key_hint"] == "…0004" and secret
    assert c.post(f"/api/system/settings/face-servers/{sid}/check").json()["online"] is True
    hr_list = c.get("/api/devices/servers").json()
    assert hr_list[0]["name"] == "Central" and "url" not in hr_list[0] and "api_key_hint" not in hr_list[0]
    db.get(FaceServer, sid).last_error = "Can't reach the face model at https://model.example (ConnectError)."
    db.commit()                                                                   # an older error, too
    assert "model.example" not in json.dumps(c.get("/api/devices/servers").json())
    r = c.put(f"/api/devices/servers/{sid}", json={"camera_url": ""})              # HR's: the live view
    assert r.status_code == 200 and r.json()["managed"]
    assert c.put(f"/api/devices/servers/{sid}", json={"location_ids": [1]}).status_code == 403
    new = c.post(f"/api/system/settings/face-servers/{sid}/secret").json()["webhook_secret"]
    assert new and new != secret
    other = c.post("/api/system/settings/face-servers", json={"name": "Plant 2", "url": "https://p2.example"}).json()
    assert c.delete(f"/api/system/settings/face-servers/{other['id']}").status_code == 204
    actions = {a.action for a in db.query(AuditLog).filter(AuditLog.system_user_id == env["root"].id)}
    assert {"face_server_added", "face_server_secret_changed", "face_server_deleted"} <= actions
    no_secrets(env, db)


def test_root_sets_messaging_and_tests_a_typed_number(env, db):  # noqa: F811
    c = env["c"]
    r = c.put("/api/system/settings/messaging", json={"provider": "twilio", "twilio_token": "twilio-token-0002",
                                                      "twilio": {"account_sid": "AC123", "from_sms": "+15550001"}})
    assert r.status_code == 200, r.text
    assert r.json()["has_twilio_token"] and r.json()["twilio"]["account_sid"] == "AC123"
    hr_view = c.get("/api/messaging/settings").json()
    assert hr_view["provider"] == "twilio" and hr_view["has_twilio_token"] and "twilio" not in hr_view
    c.put("/api/system/settings/messaging", json={"provider": "test"})
    assert c.post("/api/system/settings/messaging/test", json={"phone": "98765 43210"}).status_code == 422
    r = c.post("/api/system/settings/messaging/test", json={"phone": "+919876543210"})
    assert r.status_code == 200 and r.json()["ok"] and r.json()["status"] == "test", r.text
    log = db.query(messaging.MessageLog).one()
    assert log.employee_id is None and "System Admin" in log.body
    no_secrets(env, db)


def test_root_sets_the_whatsapp_link_and_hr_sees_the_state(env, db):  # noqa: F811
    c = env["c"]
    v = c.get("/api/system/settings/whatsapp-link").json()
    assert v["meta_webhook"].endswith("/api/messaging/whatsapp/webhook") and v["verify_token"] and not v["has_app_secret"]
    r = c.put("/api/system/settings/whatsapp-link", json={"app_secret": "meta-app-secret-0006", "new_verify_token": True})
    assert r.status_code == 200 and r.json()["has_app_secret"] and r.json()["verify_token"] != v["verify_token"]
    hr = c.get("/api/messaging/self-service").json()
    assert hr["managed"] and hr["has_app_secret"] and "verify_token" not in hr and "meta_webhook" not in hr
    for body in ({"app_secret": "x"}, {"new_verify_token": True}):
        r = c.put("/api/messaging/self-service", json=body)
        assert r.status_code == 403 and "System Console" in r.text
    assert c.put("/api/messaging/self-service", json={"enabled": True}).json()["enabled"] is True    # HR's own choice
    sections = [(a.details or {}).get("section") for a in db.query(AuditLog).filter(AuditLog.system_user_id == env["root"].id)]
    assert "whatsapp_link" in sections
    no_secrets(env, db)


def test_email_is_checked_before_it_is_saved_and_every_sender_uses_it(env, db, smtp):  # noqa: F811
    c = env["c"]
    view = c.get("/api/system/settings/email").json()
    assert view["source"] == "env" and view["ready"] and view["host"] == "smtp.env.example"
    r = c.put("/api/system/settings/email", json={"host": "mail.company.example", "user": "hr@company.example",
                                                  "password": "wrong", "from_name": "Acme HR"})
    assert r.status_code == 400 and "Nothing was saved" in r.json()["detail"]
    assert central_settings.smtp()["source"] == "env"
    r = c.put("/api/system/settings/email", json={"host": "mail.company.example", "user": "hr@company.example"})
    assert r.status_code == 422                       # the .env password never goes to another server
    r = c.put("/api/system/settings/email", json={"host": "mail.company.example", "port": 465, "security": "ssl",
                                                  "user": "hr@company.example", "password": "mail-pass-0001",
                                                  "from_name": "Acme HR"})
    assert r.status_code == 200 and r.json()["source"] == "app" and r.json()["password_set"], r.text
    assert "mail-pass-0001" not in db.get(AppSetting, central_settings.KEYS["smtp"]).value     # sealed
    assert alert_service._send_email("someone@company.example", "Hi", "<p>Hi</p>")
    assert smtp.sent[-1][0] == "mail.company.example" and smtp.logins[-1][2] == "mail-pass-0001"
    assert "Acme HR <hr@company.example>" in smtp.sent[-1][3]
    r = c.put("/api/system/settings/email", json={"host": "mail.company.example", "port": 465, "security": "ssl",
                                                  "user": "hr@company.example", "from_name": "Acme People"})
    assert r.status_code == 200 and central_settings.smtp()["password"] == "mail-pass-0001"     # kept
    r = c.post("/api/system/settings/email/test", json={"to": "it@company.example"})
    assert r.json() == {"ok": True, "error": None} and smtp.sent[-1][2] == ["it@company.example"]
    assert c.delete("/api/system/settings/email").json()["source"] == "env"
    assert central_settings.smtp()["password"] == "env-pass-0005"
    sections = [a.details.get("section") for a in db.query(AuditLog).filter(AuditLog.action.like("central_settings%"))]
    assert sections.count("email") == 4
    no_secrets(env, db)


def test_the_env_password_goes_only_to_the_env_server(env, db, smtp):  # noqa: F811
    central_settings._store(db, "smtp", {"host": "smtp.env.example", "port": 587, "user": "env@env.example",
                                         "from_name": "X", "security": "starttls", "password_enc": None})
    assert central_settings.smtp()["password"] == "env-pass-0005"
    central_settings._store(db, "smtp", {"host": "other.example", "port": 587, "user": "env@env.example",
                                         "from_name": "X", "security": "starttls", "password_enc": None})
    assert central_settings.smtp()["password"] == "" and not central_settings.email_ready()


def test_it_alerts_go_to_the_saved_address(env, db, smtp, monkeypatch):  # noqa: F811
    c = env["c"]
    monkeypatch.setattr(settings, "IT_ALERT_EMAIL", "it-env@company.example")
    assert c.get("/api/system/settings/alerts").json()["source"] == "env"
    r = c.put("/api/system/settings/alerts", json={"it_email": "IT@Company.example"})
    assert r.json()["it_email"] == "it@company.example" and r.json()["source"] == "app"
    monitoring._email("[HRMS] Disk", "<p>low</p>")
    assert smtp.sent[-1][2] == "it@company.example"
    assert c.put("/api/system/settings/alerts", json={"it_email": None}).json()["it_email"] == ""     # app only
    assert monitoring._email("[HRMS] Disk", "<p>low</p>") is False
    assert c.put("/api/system/settings/alerts", json={"use_env": True}).json()["it_email"] == "it-env@company.example"


def test_the_scanner_is_saved_only_when_it_answers(env, db, monkeypatch):  # noqa: F811
    c = env["c"]
    monkeypatch.setattr(settings, "CLAMAV_HOST", "")
    assert c.get("/api/system/settings/scanner").json()["status"]["state"] == "off"
    r = c.put("/api/system/settings/scanner", json={"host": "127.0.0.1", "port": 1})
    assert r.status_code == 400 and not central_settings.saved(db).get("scanner")
    assert c.put("/api/system/settings/scanner", json={"host": "169.254.169.254"}).status_code == 422
    f = FakeClamd()
    try:
        r = c.put("/api/system/settings/scanner", json={"host": "127.0.0.1", "port": f.port})
        assert r.status_code == 200 and r.json()["status"]["state"] == "up" and r.json()["source"] == "app"
        assert malware_scan.enabled() and malware_scan.scan(b"hello")[0] == malware_scan.CLEAN and f.seen == 1
    finally:
        f.close()
    assert c.put("/api/system/settings/scanner", json={"host": ""}).json()["status"]["state"] == "off"
    assert not malware_scan.enabled()
    assert c.put("/api/system/settings/scanner", json={"use_env": True}).json()["source"] == "env"


def test_backup_is_status_only_and_the_overview_points_to_settings(env, db):  # noqa: F811
    c = env["c"]
    assert c.get("/api/system/settings/backup").json()["status"] == "not_set_up"
    issues = system_overview.install_issues({"db": "ok", "alerts": {"email": False}, "backup": {"status": "failed"},
                                             "malware_scan": {"enabled": True, "state": "down"},
                                             "face_model": {"configured": True, "reachable": False}})
    assert {i["code"]: i["tab"] for i in issues} == {"face_down": "settings", "backup_failed": "settings",
                                                     "scan_down": "settings", "alerts_off": "settings"}


def test_only_the_root_reaches_the_settings(db):  # noqa: F811
    from app.core.errors import AppError
    api = FastAPI()
    api.include_router(system_settings.router, prefix="/api")
    api.dependency_overrides[get_db] = lambda: db

    def no_root():
        raise AppError(401, "Please sign in to the system console.", "no_root")
    api.dependency_overrides[system_root.current] = no_root
    c = TestClient(api)
    for path in ("ai", "face-servers", "messaging", "email", "alerts", "scanner", "backup"):
        assert c.get(f"/api/system/settings/{path}").status_code == 401, path


def test_every_sender_reads_the_one_helper():
    app = pathlib.Path(__file__).resolve().parents[1] / "app"
    allowed = {"core/config.py", "services/central_settings.py"}
    for p in app.rglob("*.py"):
        rel = p.relative_to(app).as_posix()
        if rel in allowed:
            continue
        text = p.read_text(encoding="utf-8")
        assert not re.search(r"SMTP_(USER|PASSWORD|HOST|PORT|FROM_NAME)\b|IT_ALERT_EMAIL\b|CLAMAV_(HOST|PORT)\b",
                             re.sub(r"#.*", "", re.sub(r'""".*?"""', "", text, flags=re.S))), rel
        assert "smtplib" not in text, rel
