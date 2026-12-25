"""
Go-live Stage 4: is the system healthy, and who is told when it is not.

  job_started(name) / job_finished(name, ok, error)   the scheduler's heartbeat, one row per job
  server_error(path, request_id, exc)                 an unhandled 500 (core/errors.py)
  check_disk()                                        the documents disk; warns under 10 % free
  backup_state(db) / check_backup()                   roadmap 31: the backup container's results (monitor.backup.*)
  health()                                            GET /api/health (public, cheap)
  details(db)                                         GET /api/health/details (HR)

State lives in app_settings (keys "monitor.*") so every backend process sees it: the
scheduler runs in one process, the health check may be answered by another.

Alerts go in-app to every full HR user and, when IT_ALERT_EMAIL is set, by e-mail to the
client's IT (the same SMTP helper as the other alerts). Throttled:
  a failed job      one alert per job per hour (with how many failures since the last one)
  server errors     one alert per 15 minutes (with the count)
  the disk          one alert per day
  backups           one alert per day while failed / missing / restore check failed; unencrypted once a week
Alerts carry no request bodies, tokens or personal data: a path, a reference, an error type.
Nothing here ever raises: monitoring must not break what it watches.
"""
from __future__ import annotations

import json
import logging
import os
import re
import shutil
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta

log = logging.getLogger("hrms.monitoring")

KEY_JOB = "monitor.job."
KEY_ERRORS = "monitor.server_errors"
KEY_DISK = "monitor.disk"
KEY_BACKUP_RUN, KEY_BACKUP_OK = "monitor.backup.run", "monitor.backup.last_ok"
KEY_BACKUP_CHECK, KEY_BACKUP_ALERTS = "monitor.backup.restore_check", "monitor.backup.alerts"
BACKUP_STALE_AFTER = timedelta(hours=26)
RESTORE_CHECK_DUE = timedelta(days=40)
UNENCRYPTED_ALERT_EVERY = timedelta(days=7)
JOB_ALERT_EVERY = timedelta(hours=1)
ERROR_ALERT_EVERY = timedelta(minutes=15)
STALE_AFTER = timedelta(hours=2)           # no job finished for this long: the scheduler is stuck
DISK_LOW_PCT = 10.0
DB_TIMEOUT_SECONDS = 3.0
FACE_TIMEOUT_SECONDS = 2.0
FACE_CACHE_SECONDS = 60
RECENT_ERRORS = 20
ALERT_LINK = "/integrations?tab=health"

_BACKEND_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
VOLUMES = (("Documents", os.path.join(_BACKEND_ROOT, "stored_documents")),
           ("Employee files", os.path.join(_BACKEND_ROOT, "employee_documents")))

_PROCESS_STARTED = time.monotonic()
_starts: dict[str, float] = {}             # this process's job start times (for the duration)
_lock = threading.Lock()
_face_cache: dict = {"url": None, "at": 0.0, "ok": None}
HEALTH_PATHS = ("/api/v1/health", "/health")
_pool = ThreadPoolExecutor(max_workers=4, thread_name_prefix="health")


# ─────────────────────────────────────────────────────────────── plumbing (tests replace these)

def _open():
    from app.core.database import SessionLocal
    return SessionLocal()


def _spawn(fn) -> None:
    """Run an alert off the request thread (SMTP can be slow)."""
    threading.Thread(target=fn, daemon=True, name="monitoring-alert").start()


def _now() -> datetime:
    return datetime.utcnow()


def _iso(d: datetime | None) -> str | None:
    return d.isoformat(timespec="seconds") + "Z" if d else None


def _parse(s) -> datetime | None:
    try:
        return datetime.fromisoformat(str(s).rstrip("Z")) if s else None
    except ValueError:
        return None


_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(\.[\w-]+)+")
_SECRET = re.compile(r"(?i)\b(password|passwd|pwd|token|secret|api[_-]?key|authorization|bearer)\b\s*[=:]?\s*\S+")
_NUMBER = re.compile(r"\d{6,}")


def clean(text, limit: int = 300) -> str:
    """An error text safe to show and send: no e-mail addresses, secrets or long numbers (phones, accounts)."""
    s = " ".join(str(text or "").split())
    s = _EMAIL.sub("[email]", s)
    s = _SECRET.sub(lambda m: f"{m.group(1)}=[hidden]", s)
    s = _NUMBER.sub("[number]", s)
    return s[:limit]


def _load(db, key: str, lock: bool = False):
    from app.models.app_setting import AppSetting
    q = db.query(AppSetting).filter(AppSetting.key == key)
    if lock:
        q = q.with_for_update()
    row = q.first()
    try:
        data = json.loads(row.value) if row is not None and row.value else {}
    except ValueError:
        data = {}
    return row, (data if isinstance(data, dict) else {})


def _save(db, row, key: str, data: dict) -> None:
    from app.models.app_setting import AppSetting
    if row is None:
        db.add(AppSetting(key=key, value=json.dumps(data)))
    else:
        row.value = json.dumps(data)


def _job_key(name: str) -> str:
    return KEY_JOB + str(name)[:80]


# ─────────────────────────────────────────────────────────────── alerts

def _full_hr_ids(db) -> list[int]:
    from app.models.employee import Employee
    rows = db.query(Employee.id, Employee.hr_role).filter(Employee.role == "admin", Employee.is_active == True).all()  # noqa: E712
    return [i for i, r in rows if (r or "full").strip().lower() == "full"]


def _email(subject: str, html: str) -> bool:
    from app.services import central_settings
    to = central_settings.it_alert_email()
    if not to:
        return False
    from app.services.alert_service import _send_email
    return _send_email(to, subject, html)


def alert(db, title: str, message: str) -> dict:
    """In-app to every full HR user, and an e-mail to IT_ALERT_EMAIL when set. Never raises."""
    sent = {"in_app": 0, "email": False}
    try:
        from app.services.notification_service import notify
        for pid in _full_hr_ids(db):
            notify(db, pid, title=title, message=message, category="system", link=ALERT_LINK, commit=False)
            sent["in_app"] += 1
        db.commit()
    except Exception as e:  # noqa: BLE001
        db.rollback()
        log.warning("Monitoring: in-app alert failed: %s", type(e).__name__)
    try:
        sent["email"] = bool(_email(f"[HRMS] {title}", f"<p><b>{title}</b></p><p>{message}</p>"
                                                       "<p>See HRMS: Integrations, System health.</p>"))
    except Exception as e:  # noqa: BLE001
        log.warning("Monitoring: alert e-mail failed: %s", type(e).__name__)
    return sent


# ─────────────────────────────────────────────────────────────── the scheduler's heartbeat

def job_started(name: str) -> None:
    """The scheduler calls this as a job begins. Never raises."""
    try:
        with _lock:
            _starts[name] = time.monotonic()
        db = _open()
        try:
            row, data = _load(db, _job_key(name), lock=True)
            data.update(name=name, last_start=_iso(_now()), running=True)
            _save(db, row, _job_key(name), data)
            db.commit()
        finally:
            db.close()
    except Exception as e:  # noqa: BLE001
        log.warning("Monitoring: job_started(%s) not recorded: %s", name, type(e).__name__)


def job_finished(name: str, ok: bool, error: str | None = None) -> None:
    """The scheduler calls this when a job ends (ok=False with the error when it failed). On a failure,
    one alert per job per hour. Never raises."""
    try:
        now = _now()
        with _lock:
            began = _starts.pop(name, None)
        db = _open()
        try:
            row, data = _load(db, _job_key(name), lock=True)
            if began is not None:
                duration = time.monotonic() - began
            else:
                start = _parse(data.get("last_start"))
                duration = (now - start).total_seconds() if start else None
            data.update(name=name, last_finish=_iso(now), last_ok=bool(ok), running=False,
                        duration_s=round(duration, 2) if duration is not None else None,
                        runs=int(data.get("runs") or 0) + 1)
            send = None
            if ok:
                data.update(last_success=_iso(now), consecutive_failures=0)
            else:
                data.update(failures=int(data.get("failures") or 0) + 1,
                            consecutive_failures=int(data.get("consecutive_failures") or 0) + 1,
                            failures_since_alert=int(data.get("failures_since_alert") or 0) + 1,
                            last_error=clean(error) or "Failed", last_error_at=_iso(now))
                last_alert = _parse(data.get("last_alert_at"))
                if last_alert is None or now - last_alert >= JOB_ALERT_EVERY:
                    send = (int(data["failures_since_alert"]), data["last_error"])
                    data.update(last_alert_at=_iso(now), failures_since_alert=0)
            _save(db, row, _job_key(name), data)
            db.commit()
            if send:
                n, err = send
                alert(db, f"Scheduled job failed: {name}",
                      (f"{n} failures since the last alert. " if n > 1 else "") + f"Last error: {err}")
        finally:
            db.close()
    except Exception as e:  # noqa: BLE001
        log.warning("Monitoring: job_finished(%s) not recorded: %s", name, type(e).__name__)


def jobs(db) -> list[dict]:
    from app.models.app_setting import AppSetting
    out = []
    for row in db.query(AppSetting).filter(AppSetting.key.like(KEY_JOB + "%")).all():
        try:
            data = json.loads(row.value or "{}")
        except ValueError:
            continue
        if isinstance(data, dict):
            data.setdefault("name", row.key[len(KEY_JOB):])
            out.append(data)
    return sorted(out, key=lambda j: j["name"])


def scheduler_state(job_rows: list[dict], now: datetime | None = None) -> dict:
    """ok / degraded (no job finished for 2 h while jobs are expected) / unknown (no job has run yet)."""
    now = now or _now()
    finishes = [d for d in (_parse(j.get("last_finish")) for j in job_rows) if d]
    last = max(finishes) if finishes else None
    failing = sorted(j["name"] for j in job_rows if j.get("last_ok") is False)
    expected = bool(job_rows) or (time.monotonic() - _PROCESS_STARTED) > STALE_AFTER.total_seconds()
    if last is not None:
        status = "degraded" if now - last > STALE_AFTER else "ok"
    else:
        status = "degraded" if expected else "unknown"
    return {"status": status, "last_heartbeat": _iso(last), "jobs": len(job_rows), "failing": failing}


# ─────────────────────────────────────────────────────────────── server errors

def server_error(path: str, request_id: str, exc: BaseException | None = None) -> None:
    """An unhandled 500: recorded, and at most one alert per 15 minutes (with the count). Off the
    request thread; never raises. Only the path, the reference and the error type are kept."""
    try:
        entry = {"at": _iso(_now()), "path": clean(path, 200), "request_id": clean(request_id, 64),
                 "error": type(exc).__name__ if exc is not None else "Error"}
        _spawn(lambda: _record_server_error(entry))
    except Exception:  # noqa: BLE001
        pass


def _record_server_error(entry: dict) -> None:
    try:
        now = _now()
        db = _open()
        try:
            row, data = _load(db, KEY_ERRORS, lock=True)
            data["total"] = int(data.get("total") or 0) + 1
            data["pending"] = int(data.get("pending") or 0) + 1
            data["recent"] = ([entry] + list(data.get("recent") or []))[:RECENT_ERRORS]
            last_alert = _parse(data.get("last_alert_at"))
            send = None
            if last_alert is None or now - last_alert >= ERROR_ALERT_EVERY:
                send = int(data["pending"])
                data.update(last_alert_at=_iso(now), pending=0)
            _save(db, row, KEY_ERRORS, data)
            db.commit()
            if send:
                alert(db, f"Server errors: {send}" if send > 1 else "Server error",
                      (f"{send} requests failed with a server error since the last alert. " if send > 1 else
                       "A request failed with a server error. ")
                      + f"Latest: {entry['error']} on {entry['path']} (reference {entry['request_id']}).")
        finally:
            db.close()
    except Exception as e:  # noqa: BLE001
        log.warning("Monitoring: server error not recorded: %s", type(e).__name__)


def server_errors(db) -> dict:
    _, data = _load(db, KEY_ERRORS)
    recent = list(data.get("recent") or [])
    day_ago = _now() - timedelta(hours=24)
    return {"total": int(data.get("total") or 0), "recent": recent,
            "last_24h": sum(1 for e in recent if (_parse(e.get("at")) or datetime.min) >= day_ago),
            "last_alert_at": data.get("last_alert_at")}


# ─────────────────────────────────────────────────────────────── disk

def disk() -> dict:
    """Free space of the documents volume(s); the lowest one decides."""
    vols = []
    for label, path in VOLUMES:
        target = path if os.path.isdir(path) else _BACKEND_ROOT
        try:
            u = shutil.disk_usage(target)
        except OSError:
            continue
        vols.append({"label": label, "free_pct": round(100.0 * u.free / u.total, 1) if u.total else 0.0,
                     "free_gb": round(u.free / 1024 ** 3, 1), "total_gb": round(u.total / 1024 ** 3, 1)})
    if not vols:
        return {"status": "unknown", "free_pct": None, "volumes": []}
    low = min(vols, key=lambda v: v["free_pct"])
    return {"status": "low" if low["free_pct"] < DISK_LOW_PCT else "ok", "free_pct": low["free_pct"],
            "free_gb": low["free_gb"], "volumes": vols}


def check_disk() -> dict:
    """For a daily job (and the health check): alert once a day while the disk is under 10 % free.
    Returns the disk state. Never raises."""
    try:
        d = disk()
    except Exception:  # noqa: BLE001
        return {"status": "unknown", "free_pct": None, "volumes": []}
    if d.get("status") != "low":
        return d
    try:
        today = _now().date().isoformat()
        db = _open()
        try:
            row, data = _load(db, KEY_DISK, lock=True)
            if data.get("last_alert_date") == today:
                return d
            data.update(last_alert_date=today, free_pct=d["free_pct"])
            _save(db, row, KEY_DISK, data)
            db.commit()
            alert(db, "Disk almost full",
                  f"Only {d['free_pct']} % ({d.get('free_gb')} GB) is free on the documents disk. "
                  "Free space or add storage soon: uploads, payslips and backups need it.")
        finally:
            db.close()
        return d
    except Exception as e:  # noqa: BLE001
        log.warning("Monitoring: disk alert failed: %s", type(e).__name__)
        return d


# ─────────────────────────────────────────────────────────────── backups (roadmap 31)

def backup_state(db, now: datetime | None = None) -> dict:
    """What the backup container recorded. status: not_set_up / ok / failed / stale; warnings: unencrypted,
    restore_check_failed, restore_check_due."""
    now = now or _now()
    _, run = _load(db, KEY_BACKUP_RUN)
    _, ok = _load(db, KEY_BACKUP_OK)
    _, check = _load(db, KEY_BACKUP_CHECK)
    if not run and not ok:
        return {"status": "not_set_up", "warnings": [], "last_run": None, "last_success": None, "restore_check": None}
    last_ok_at = _parse(ok.get("at"))
    if run and run.get("ok") is False:
        status = "failed"
    elif last_ok_at is None or now - last_ok_at > BACKUP_STALE_AFTER:
        status = "stale"
    else:
        status = "ok"
    warnings = []
    if ok and ok.get("encrypted") is False:
        warnings.append("unencrypted")
    check_at = _parse(check.get("at"))
    if check and check.get("ok") is False:
        warnings.append("restore_check_failed")
    elif last_ok_at and (check_at is None or now - check_at > RESTORE_CHECK_DUE):
        warnings.append("restore_check_due")
    keep = lambda d, *ks: {k: d.get(k) for k in ks} if d else None  # noqa: E731
    return {"status": status, "warnings": warnings,
            "last_run": keep(run, "at", "ok", "set", "step", "seconds", "encrypted", "copied"),
            "last_success": keep(ok, "at", "set", "db_bytes", "docs_bytes", "documents", "encrypted", "keep_days",
                                 "copied"),
            "restore_check": keep(check, "at", "ok", "set", "seconds", "tables", "rows", "documents", "error")}


KEY_BASE, KEY_DRILL = "monitor.backup.base", "monitor.backup.pitr_drill"
WAL_STALE_AFTER = timedelta(minutes=30)
BASE_STALE_AFTER = timedelta(days=8)
DRILL_DUE_AFTER = timedelta(days=35)


def pitr_state(db, now: datetime | None = None) -> dict:
    """§66 phase 6: point-in-time recovery. The WAL archive from PostgreSQL itself (pg_stat_archiver: nothing is
    written for it), the weekly base backup and the last restore drill from the backup container's records."""
    from sqlalchemy import text
    now = now or _now()
    _, base = _load(db, KEY_BASE)
    _, drill = _load(db, KEY_DRILL)
    out = {"status": "na", "archive": None, "base": base or None, "drill": drill or None, "warnings": []}
    if db.get_bind().dialect.name != "postgresql":
        return out
    try:
        mode = db.execute(text("SELECT current_setting('archive_mode')")).scalar()
        row = db.execute(text("SELECT last_archived_wal, last_archived_time, last_failed_wal, last_failed_time, "
                              "archived_count, failed_count, pg_walfile_name(pg_current_wal_lsn()) "
                              "FROM pg_stat_archiver")).first()
    except Exception:  # noqa: BLE001
        db.rollback()
        return {**out, "status": "unknown"}
    last_wal, last_at, failed_wal, failed_at, archived, failed, current = row
    last_at = last_at.replace(tzinfo=None) - (last_at.utcoffset() or timedelta()) if last_at else None
    failed_at = failed_at.replace(tzinfo=None) - (failed_at.utcoffset() or timedelta()) if failed_at else None
    def segno(name):                          # 16 MB segments: 256 to a log file
        return int(name[8:16], 16) * 256 + int(name[16:24], 16)
    behind = bool(last_wal and current and len(last_wal) == len(current) == 24
                  and segno(current) - segno(last_wal) > 1)
    out["archive"] = {"mode": mode, "last_archived_wal": last_wal, "last_archived_at": _iso(last_at),
                      "last_failed_at": _iso(failed_at), "archived": archived, "failed": failed}
    if mode not in ("on", "always"):
        return {**out, "status": "off"}
    failing = bool(failed_at and (last_at is None or failed_at > last_at))
    stale = last_at is None or (now - last_at > WAL_STALE_AFTER and behind)
    out["status"] = "failing" if failing or stale else "ok"
    base_at = _parse((base or {}).get("at"))
    if not base or (base or {}).get("ok") is False or base_at is None or now - base_at > BASE_STALE_AFTER:
        out["warnings"].append("base_backup_old")
    drill_at = _parse((drill or {}).get("at"))
    if drill and drill.get("ok") is False:
        out["warnings"].append("drill_failed")
    elif drill_at is None or now - drill_at > DRILL_DUE_AFTER:
        out["warnings"].append("drill_due")
    return out


def _backup_problem(b: dict) -> tuple[str, str] | None:
    run, last = b.get("last_run") or {}, b.get("last_success") or {}
    when = (last.get("at") or "never").replace("T", " ").rstrip("Z")
    if b["status"] == "failed":
        return ("Backup failed", f"Last night's backup stopped at '{clean(run.get('step'), 40)}'. "
                                 f"The last good backup is from {when} UTC. See the backup container's log.")
    if b["status"] == "stale":
        return ("No recent backup", f"No backup has finished since {when} UTC. Is the backup container running?")
    if "restore_check_failed" in b["warnings"]:
        rc = b.get("restore_check") or {}
        return ("Backup restore check failed", f"The test restore of {clean(rc.get('set'), 40)} failed: "
                                               f"{clean(rc.get('error'), 120)}.")
    return None


def check_backup(now: datetime | None = None) -> dict | None:
    """Hourly: alert once a day while backups fail / are missing / don't restore; once a week while unencrypted.
    Never raises."""
    try:
        now = now or _now()
        db = _open()
        try:
            b = backup_state(db, now)
            if b["status"] == "not_set_up":
                return b
            row, data = _load(db, KEY_BACKUP_ALERTS, lock=True)
            today = now.date().isoformat()
            send = []
            problem = _backup_problem(b)
            if problem and data.get("problem_date") != today:
                data["problem_date"] = today
                send.append(problem)
            last_plain = _parse(data.get("unencrypted_at"))
            if "unencrypted" in b["warnings"] and (last_plain is None or now - last_plain >= UNENCRYPTED_ALERT_EVERY):
                data["unencrypted_at"] = _iso(now)
                send.append(("Backups are not encrypted",
                             "Set BACKUP_KEY in the server's .env (and keep a copy in the password safe), then "
                             "restart the backup container. Until then the database backups are readable by anyone "
                             "who gets the backup disk."))
            if send:
                _save(db, row, KEY_BACKUP_ALERTS, data)
                db.commit()
                for title, message in send:
                    alert(db, title, message)
            else:
                db.rollback()
            return b
        finally:
            db.close()
    except Exception as e:  # noqa: BLE001
        log.warning("Monitoring: backup check failed: %s", type(e).__name__)
        return None


# ─────────────────────────────────────────────────────────────── health

def _db_probe() -> dict:
    """In a worker thread (bounded by DB_TIMEOUT_SECONDS): SELECT 1, the migration version, the job rows
    and the face model's address."""
    from sqlalchemy import text
    db = _open()
    try:
        db.execute(text("SELECT 1"))
        out = {"db": "ok", "version": None, "jobs": [], "face_url": None, "backup": None}
        try:
            out["version"] = ",".join(sorted(r[0] for r in db.execute(text("SELECT version_num FROM alembic_version")))) or None
        except Exception:  # noqa: BLE001  (no alembic table, e.g. a test database)
            db.rollback()
        try:
            out["jobs"] = jobs(db)
        except Exception:  # noqa: BLE001
            db.rollback()
        try:
            out["backup"] = backup_state(db)
        except Exception:  # noqa: BLE001
            db.rollback()
        try:
            from app.services import face_model
            out["face_url"] = (face_model.get_config(db).get("url") or "").strip() or None
        except Exception:  # noqa: BLE001
            db.rollback()
        return out
    finally:
        db.close()


def _face_reachable(url: str) -> bool:
    now = time.monotonic()
    with _lock:
        if _face_cache["url"] == url and now - _face_cache["at"] < FACE_CACHE_SECONDS:
            return bool(_face_cache["ok"])
    try:
        import httpx
        ok = False
        for path in HEALTH_PATHS:                       # the API's health, then the legacy one
            if httpx.get(f"{url.rstrip('/')}{path}", timeout=FACE_TIMEOUT_SECONDS).status_code == 200:
                ok = True
                break
    except Exception:  # noqa: BLE001
        ok = False
    with _lock:
        _face_cache.update(url=url, at=time.monotonic(), ok=ok)
    return ok


def _key_state() -> dict:
    from app.services import key_check
    return key_check.state()


def health() -> dict:
    """The public health answer: no personal data, no addresses. status: ok / degraded / down (no database)."""
    try:
        probe = _pool.submit(_db_probe).result(timeout=DB_TIMEOUT_SECONDS)
    except Exception:  # noqa: BLE001  (unreachable, refused or too slow)
        probe = {"db": "error", "version": None, "jobs": [], "face_url": None, "backup": None}
    sched = scheduler_state(probe["jobs"]) if probe["db"] == "ok" else {"status": "unknown", "last_heartbeat": None}
    d = disk()
    if d.get("status") == "low" and probe["db"] == "ok":
        check_disk()                                      # the daily warning (once a day)
    face = {"configured": bool(probe["face_url"]), "reachable": None}
    if probe["face_url"]:
        face["reachable"] = _face_reachable(probe["face_url"])
    if probe["db"] != "ok":
        status = "down"
    elif sched["status"] == "degraded" or d.get("status") == "low" or face["reachable"] is False or \
            (probe.get("backup") or {}).get("status") in ("failed", "stale") or \
            _key_state()["status"] not in ("ok", "unknown"):
        status = "degraded"
    else:
        status = "ok"
    return {"status": status, "db": probe["db"], "version": probe["version"],
            "scheduler": {"status": sched["status"], "last_heartbeat": sched["last_heartbeat"]},
            "disk": {"status": d.get("status"), "free_pct": d.get("free_pct")},
            "face_model": face, "backup": {"status": (probe.get("backup") or {}).get("status", "unknown")},
            "time": _iso(_now())}


def _audit_protection(db) -> dict:
    from app.db_roles import audit_protection
    return audit_protection(db)


def _webhook_state(db) -> dict:
    from app.services import webhooks
    return {"dead_letters": webhooks.dead_count(db)}


def _scan_state() -> dict:
    from app.services import malware_scan
    return malware_scan.status()


def details(db) -> dict:
    """For HR: the public answer plus every job's heartbeat, recent server errors, the disk and counts."""
    from app.services import central_settings
    from app.models.employee import Employee
    from app.models.location import Location
    base = health()
    job_rows = jobs(db)
    errs = server_errors(db)
    return {**base,
            "scheduler": {**scheduler_state(job_rows), "status": base["scheduler"]["status"]},
            "jobs": [{"name": j["name"], "last_start": j.get("last_start"), "last_finish": j.get("last_finish"),
                      "last_ok": j.get("last_ok"), "running": bool(j.get("running")), "duration_s": j.get("duration_s"),
                      "runs": j.get("runs", 0), "failures": j.get("failures", 0),
                      "consecutive_failures": j.get("consecutive_failures", 0),
                      "last_error": j.get("last_error"), "last_error_at": j.get("last_error_at"),
                      "last_success": j.get("last_success")} for j in job_rows],
            "server_errors": errs,
            "disk": disk(),
            "backup": backup_state(db),
            "pitr": pitr_state(db),
            "audit_log": _audit_protection(db),
            "webhooks": _webhook_state(db),
            "encryption": _key_state(),
            "malware_scan": _scan_state(),
            "alerts": {"email": bool(central_settings.it_alert_email(db))},
            "counts": {"active_employees": db.query(Employee.id).filter(Employee.is_active == True).count(),  # noqa: E712
                       "active_sites": db.query(Location.id).filter(Location.is_active == True).count(),  # noqa: E712
                       "server_errors_24h": errs["last_24h"],
                       "jobs_failing": sum(1 for j in job_rows if j.get("last_ok") is False)}}
