"""Go-live Stage 4: health checks, the scheduler's heartbeat, server-error and disk alerts (throttled, no personal
data, never raising), and the HR details. No real e-mail: the sender is replaced.

    pytest tests/test_monitoring.py -v
"""
from datetime import datetime, timedelta

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from app.models.app_setting import AppSetting
from app.models.notification import Notification
from app.services import monitoring
from test_punches import db, make_employee  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit


@pytest.fixture
def mon(db, monkeypatch):
    """monitoring on the test database; alerts run inline; e-mails collected, never sent."""
    factory = sessionmaker(bind=db.get_bind())
    monkeypatch.setattr(monitoring, "_open", lambda: factory())
    monkeypatch.setattr(monitoring, "_spawn", lambda fn: fn())
    clock = {"now": datetime(2026, 11, 17, 9, 0, 0)}
    monkeypatch.setattr(monitoring, "_now", lambda: clock["now"])
    mails = []
    monkeypatch.setattr(monitoring, "_email", lambda subject, html: mails.append((subject, html)) or True)
    monkeypatch.setattr(monitoring, "_face_cache", {"url": None, "at": 0.0, "ok": None})
    from app.services import face_model                       # never the .env's real face model
    monkeypatch.setattr(face_model, "get_config", lambda d: {"url": ""})
    monitoring._starts.clear()

    class M:
        pass
    m = M()
    m.clock, m.mails = clock, mails
    m.tick = lambda **kw: clock.update(now=clock["now"] + timedelta(**kw))
    return m


def hr_team(db):
    hr = make_employee(db, "Hr", role="admin")
    helper = make_employee(db, "Helper", role="admin")
    helper.hr_role = "assistant"
    worker = make_employee(db, "Worker")
    db.commit()
    return hr, helper, worker


def alerts_for(db, emp):
    db.expire_all()
    return db.query(Notification).filter(Notification.employee_id == emp.id, Notification.category == "system").all()


def test_a_job_heartbeat_is_recorded(db, mon):
    monitoring.job_started("device_health")
    mon.tick(seconds=3)
    monitoring.job_finished("device_health", True)
    db.expire_all()
    [job] = monitoring.jobs(db)
    assert job["name"] == "device_health" and job["last_ok"] is True and job["running"] is False and job["runs"] == 1
    assert job["last_finish"] == "2026-11-17T09:00:03Z" and job["duration_s"] is not None
    assert db.query(Notification).count() == 0 and mon.mails == []          # no alert when it went well


def test_a_failed_job_alerts_full_hr_and_it_once_an_hour(db, mon):
    hr, helper, worker = hr_team(db)
    monitoring.job_finished("payroll_auto", False, "boom for ravi@example.com password=hunter2 phone 9876543210")
    [n] = alerts_for(db, hr)
    assert "payroll_auto" in n.title and n.link == "/integrations?tab=health"
    assert "ravi@example.com" not in n.message and "hunter2" not in n.message and "9876543210" not in n.message
    assert alerts_for(db, helper) == [] and alerts_for(db, worker) == []     # full HR only
    assert len(mon.mails) == 1 and "payroll_auto" in mon.mails[0][0]
    mon.tick(minutes=20)
    monitoring.job_finished("payroll_auto", False, "boom again")
    mon.tick(minutes=20)
    monitoring.job_finished("payroll_auto", False, "boom again")
    assert len(alerts_for(db, hr)) == 1 and len(mon.mails) == 1               # throttled: one an hour
    mon.tick(minutes=21)
    monitoring.job_finished("payroll_auto", False, "still broken")
    msgs = [x.message for x in alerts_for(db, hr)]
    assert len(msgs) == 2 and "3 failures since the last alert" in msgs[-1] and "still broken" in msgs[-1]
    monitoring.job_finished("other_job", False, "x")                          # each job has its own hour
    assert len(alerts_for(db, hr)) == 3
    db.expire_all()
    job = next(j for j in monitoring.jobs(db) if j["name"] == "payroll_auto")
    assert job["failures"] == 4 and job["consecutive_failures"] == 4 and job["last_ok"] is False
    monitoring.job_finished("payroll_auto", True)
    db.expire_all()
    job = next(j for j in monitoring.jobs(db) if j["name"] == "payroll_auto")
    assert job["consecutive_failures"] == 0 and job["last_success"]


def test_monitoring_never_raises(monkeypatch):
    def broken():
        raise RuntimeError("database down")
    monkeypatch.setattr(monitoring, "_open", broken)
    monkeypatch.setattr(monitoring, "_spawn", lambda fn: fn())
    assert monitoring.job_started("x") is None
    assert monitoring.job_finished("x", False, "err") is None
    assert monitoring.server_error("/api/x", "abc123", ValueError("y")) is None
    monkeypatch.setattr(monitoring, "disk", lambda: {"status": "low", "free_pct": 5.0, "free_gb": 1.0, "volumes": []})
    assert monitoring.check_disk()["status"] == "low"


def test_server_errors_alert_once_per_15_minutes_with_a_count(db, mon):
    hr, _, _ = hr_team(db)
    monitoring.server_error("/api/employees/42", "req-0001", ValueError("secret value of ravi@example.com"))
    [first] = alerts_for(db, hr)
    assert "/api/employees/42" in first.message and "req-0001" in first.message and "ValueError" in first.message
    assert "secret value" not in first.message and "ravi@example.com" not in first.message   # the type only
    for i in range(3):
        mon.tick(minutes=4)
        monitoring.server_error("/api/payroll/run", f"req-000{i + 2}", KeyError("k"))
    assert len(alerts_for(db, hr)) == 1 and len(mon.mails) == 1
    mon.tick(minutes=4)                                                       # 16 min after the first alert
    monitoring.server_error("/api/payroll/run", "req-0009", KeyError("k"))
    second = alerts_for(db, hr)[-1]
    assert "4 requests failed" in second.message and "req-0009" in second.message
    errs = monitoring.server_errors(db)
    assert errs["total"] == 5 and errs["recent"][0]["request_id"] == "req-0009" and errs["recent"][0]["error"] == "KeyError"


def test_the_unhandled_error_handler_reports_to_monitoring(monkeypatch):
    from app.core import errors
    seen = []
    monkeypatch.setattr(monitoring, "server_error", lambda path, rid, exc: seen.append((path, rid, type(exc).__name__)))
    app = FastAPI()
    errors.install(app)
    app.add_middleware(errors.RequestIdMiddleware)

    @app.get("/api/boom")
    def boom():
        raise RuntimeError("internals")
    r = TestClient(app, raise_server_exceptions=False).get("/api/boom", headers={"X-Request-ID": "trace-xyz-1"})
    assert r.status_code == 500 and seen == [("/api/boom", "trace-xyz-1", "RuntimeError")]


def test_the_disk_warning_is_sent_once_a_day(db, mon, monkeypatch):
    hr, _, _ = hr_team(db)
    state = {"pct": 40.0}
    monkeypatch.setattr(monitoring, "disk", lambda: {"status": "low" if state["pct"] < 10 else "ok",
                                                     "free_pct": state["pct"], "free_gb": 2.0, "volumes": []})
    assert monitoring.check_disk()["status"] == "ok" and alerts_for(db, hr) == []
    state["pct"] = 6.5
    monitoring.check_disk()
    monitoring.check_disk()
    [n] = alerts_for(db, hr)
    assert "6.5 %" in n.message and len(mon.mails) == 1


def test_the_real_disk_reading_has_a_percentage():
    d = monitoring.disk()
    assert d["status"] in ("ok", "low") and 0 <= d["free_pct"] <= 100 and d["volumes"]


def test_scheduler_state():
    now = datetime(2026, 11, 17, 12, 0, 0)
    fresh = [{"name": "a", "last_finish": "2026-11-17T11:30:00Z", "last_ok": True},
             {"name": "b", "last_finish": "2026-11-17T08:00:00Z", "last_ok": False}]
    s = monitoring.scheduler_state(fresh, now)
    assert s["status"] == "ok" and s["last_heartbeat"] == "2026-11-17T11:30:00Z" and s["failing"] == ["b"]
    stale = [{"name": "a", "last_finish": "2026-11-17T09:30:00Z"}]
    assert monitoring.scheduler_state(stale, now)["status"] == "degraded"


def _app(db, who):
    from app.core.database import get_db
    from app.core.dependencies import get_current_user
    from app.core.rate_limit import limiter
    from app.routers import health as router
    api = FastAPI()
    api.state.limiter = limiter
    api.include_router(router.router, prefix="/api")
    api.dependency_overrides[get_db] = lambda: db
    api.dependency_overrides[get_current_user] = lambda: who["user"]
    return TestClient(api)


def test_health_endpoint(db, mon, monkeypatch):
    hr, _, worker = hr_team(db)
    monkeypatch.setattr(monitoring, "disk", lambda: {"status": "ok", "free_pct": 55.0, "free_gb": 100.0,
                                                     "volumes": [{"label": "Documents", "free_pct": 55.0}]})
    who = {"user": worker}
    client = _app(db, who)
    monitoring.job_finished("device_health", True)
    r = client.get("/api/health")
    body = r.json()
    assert r.status_code == 200 and body["status"] == "ok" and body["db"] == "ok"
    assert body["scheduler"]["status"] == "ok" and body["disk"]["free_pct"] == 55.0
    assert body["face_model"] == {"configured": False, "reachable": None}
    assert r.headers["cache-control"] == "no-store"
    assert "jobs" not in body                                                  # the details are HR's

    mon.tick(hours=3)                                                          # nothing ran for 3 h
    assert client.get("/api/health").json()["status"] == "degraded"

    assert client.get("/api/health/details").status_code == 403              # not for employees
    who["user"] = hr
    monitoring.job_finished("payroll_auto", False, "oops")
    d = client.get("/api/health/details").json()
    assert [j["name"] for j in d["jobs"]] == ["device_health", "payroll_auto"]
    assert d["jobs"][1]["last_ok"] is False and d["jobs"][1]["last_error"] == "oops"
    assert d["counts"]["active_employees"] == 3 and d["counts"]["jobs_failing"] == 1
    assert d["disk"]["volumes"][0]["label"] == "Documents" and "server_errors" in d

    def down():
        raise RuntimeError("connection refused")
    monkeypatch.setattr(monitoring, "_open", down)
    r = client.get("/api/health")
    assert r.status_code == 503 and r.json()["status"] == "down" and r.json()["db"] == "error"


def test_face_model_reachability_is_cached(db, mon, monkeypatch):
    db.add(AppSetting(key="face_model_url", value="http://face.local:9000"))
    db.commit()
    from app.services import face_model
    monkeypatch.setattr(face_model, "get_config", lambda d: {"url": "http://face.local:9000"})
    monkeypatch.setattr(monitoring, "disk", lambda: {"status": "ok", "free_pct": 50.0, "volumes": []})
    monitoring.job_finished("device_health", True)
    calls = []

    class Resp:
        status_code = 503
    import httpx
    monkeypatch.setattr(httpx, "get", lambda url, timeout: calls.append(url) or Resp())
    h = monitoring.health()
    assert h["face_model"] == {"configured": True, "reachable": False} and h["status"] == "degraded"
    monitoring.health()
    assert calls == ["http://face.local:9000/api/v1/health", "http://face.local:9000/health"]   # cached for 60 s
    assert "face.local" not in str(h)                                         # the address is not public


def test_face_model_reachable_on_the_api_health(db, mon, monkeypatch):
    from app.services import face_model
    monkeypatch.setattr(face_model, "get_config", lambda d: {"url": "http://face.local:9000/"})
    monkeypatch.setattr(monitoring, "disk", lambda: {"status": "ok", "free_pct": 50.0, "volumes": []})
    monitoring.job_finished("device_health", True)
    calls = []

    class Resp:
        def __init__(self, code):
            self.status_code = code
    import httpx
    monkeypatch.setattr(httpx, "get", lambda url, timeout: calls.append(url) or Resp(200 if "/api/v1/" in url else 404))
    assert monitoring.health()["face_model"] == {"configured": True, "reachable": True}
    assert calls == ["http://face.local:9000/api/v1/health"]                  # a model with only the API health is up


# ─────────────────────────────────────────────── roadmap 31: backups

def _backup(db, key, **data):
    import json
    row = db.get(AppSetting, f"monitor.backup.{key}")
    if row is None:
        db.add(AppSetting(key=f"monitor.backup.{key}", value=json.dumps(data)))
    else:
        row.value = json.dumps(data)
    db.commit()


def test_backup_state_from_the_container(db, mon):
    assert monitoring.backup_state(db)["status"] == "not_set_up"
    assert monitoring.check_backup() == {"status": "not_set_up", "warnings": [], "last_run": None,
                                         "last_success": None, "restore_check": None}
    _backup(db, "run", at="2026-11-17T01:30:05Z", ok=True, set="hrms-20261117-070000", step="done", encrypted=True)
    _backup(db, "last_ok", at="2026-11-17T01:30:05Z", set="hrms-20261117-070000", db_bytes=1000, docs_bytes=20,
            documents=3, encrypted=True, keep_days=30)
    _backup(db, "restore_check", at="2026-11-17T01:31:00Z", ok=True, set="hrms-20261117-070000", tables=200)
    b = monitoring.backup_state(db)
    assert b["status"] == "ok" and b["warnings"] == [] and b["last_success"]["documents"] == 3
    mon.tick(hours=26)                                              # nothing since: stale
    assert monitoring.backup_state(db)["status"] == "stale"
    mon.tick(days=40)
    assert "restore_check_due" in monitoring.backup_state(db)["warnings"]
    _backup(db, "run", at="2026-11-18T01:30:05Z", ok=False, set="hrms-20261118-070000", step="database", exit=1)
    assert monitoring.backup_state(db)["status"] == "failed"


def test_backup_alerts_once_a_day_and_unencrypted_weekly(db, mon):
    hr, helper, worker = hr_team(db)
    _backup(db, "run", at="2026-11-17T01:30:00Z", ok=False, set="hrms-20261117-070000", step="database")
    _backup(db, "last_ok", at="2026-11-16T01:30:00Z", set="hrms-20261116-070000", encrypted=False)
    monitoring.check_backup()
    titles = sorted(n.title for n in alerts_for(db, hr))
    assert titles == ["Backup failed", "Backups are not encrypted"] and alerts_for(db, worker) == []
    assert "'database'" in [n for n in alerts_for(db, hr) if n.title == "Backup failed"][0].message
    assert len(mon.mails) == 2
    mon.tick(hours=3)
    monitoring.check_backup()
    assert len(alerts_for(db, hr)) == 2                             # once a day / once a week
    mon.tick(days=1)
    monitoring.check_backup()
    assert [n.title for n in alerts_for(db, hr)].count("Backup failed") == 2
    assert [n.title for n in alerts_for(db, hr)].count("Backups are not encrypted") == 1


def test_restore_check_failure_alerts_and_health_shows_backup(db, mon, monkeypatch):
    hr, *_ = hr_team(db)
    monkeypatch.setattr(monitoring, "disk", lambda: {"status": "ok", "free_pct": 50.0, "volumes": []})
    monitoring.job_finished("device_health", True)
    assert monitoring.health()["backup"] == {"status": "not_set_up"} and monitoring.health()["status"] == "ok"
    _backup(db, "run", at="2026-11-17T08:00:00Z", ok=True, set="hrms-20261117-133000", encrypted=True)
    _backup(db, "last_ok", at="2026-11-17T08:00:00Z", set="hrms-20261117-133000", encrypted=True)
    _backup(db, "restore_check", at="2026-11-17T08:01:00Z", ok=False, set="hrms-20261117-133000",
            error="employees: 9 restored, 10 backed up")
    h = monitoring.health()
    assert h["backup"] == {"status": "ok"} and h["status"] == "ok" and "hrms-2026" not in str(h)
    monitoring.check_backup()
    [n] = alerts_for(db, hr)
    assert n.title == "Backup restore check failed" and "employees" in n.message
    mon.tick(hours=27)
    assert monitoring.health()["status"] == "degraded"
    d = monitoring.details(db)
    assert d["backup"]["status"] == "stale" and "restore_check_failed" in d["backup"]["warnings"]
