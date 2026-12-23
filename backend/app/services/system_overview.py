"""Roadmap 55 (D): the root's Overview: the install's health and each company's state, with what needs attention.

  view(db)    GET /api/system/overview (root only)

Counts and states only: no names, emails or other personal data.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.models.attendance import AttendancePunch
from app.models.device import Camera
from app.models.employee import Employee
from app.models.org import HRScope, LegalEntity
from app.services import (camera_status, company_firstrun, company_kind, company_limits, location_service,
                          monitoring, password_links)

LEVELS = {"high": 0, "medium": 1, "low": 2}
INVITE_DAYS = 3                       # an Admin invite older than this needs a nudge


def _issue(code: str, level: str, text: str, who: str = "root", tab: str | None = None, e=None) -> dict:
    return {"code": code, "level": level, "text": text, "who": who, "tab": tab,
            "company_id": e.id if e is not None else None, "company": e.name if e is not None else None}


def _sorted(issues: list[dict]) -> list[dict]:
    return sorted(issues, key=lambda i: (LEVELS[i["level"]], i["company"] or ""))       # stable: the order they were found


def _iso(dt: datetime | None) -> str | None:
    return dt.isoformat() + "Z" if dt else None


def install_issues(h: dict) -> list[dict]:
    """What the health answer says is wrong with the install itself."""
    out = []
    if h.get("db") != "ok":
        out.append(_issue("db_down", "high", "The database is not reachable."))
    if (h.get("scheduler") or {}).get("status") == "degraded":
        out.append(_issue("scheduler_down", "high", "Scheduled jobs stopped running (reminders, payroll checks, backups check)."))
    disk = h.get("disk") or {}
    if disk.get("status") == "low":
        out.append(_issue("disk_low", "high", f"The documents disk is almost full ({disk.get('free_pct')}% free)."))
    face = h.get("face_model") or {}
    if face.get("configured") and face.get("reachable") is False:
        out.append(_issue("face_down", "high", "The face model is not answering, so CCTV attendance is not coming in.", tab="settings"))
    backup = (h.get("backup") or {}).get("status")
    if backup == "failed":
        out.append(_issue("backup_failed", "high", "The last backup failed.", tab="settings"))
    elif backup == "stale":
        out.append(_issue("backup_stale", "high", "No backup in the last day.", tab="settings"))
    elif backup == "not_set_up":
        out.append(_issue("backup_none", "medium", "No backup has reported here yet.", tab="settings"))
    if (h.get("encryption") or {}).get("status") not in (None, "ok", "unknown"):
        out.append(_issue("key_wrong", "high", "The file encryption key does not match the stored files."))
    scan = h.get("malware_scan") or {}
    if scan.get("enabled") and scan.get("state") == "down":
        out.append(_issue("scan_down", "medium", "The virus scan of uploads is down: new files are held until it is back.",
                              tab="settings"))
    errs = (h.get("counts") or {}).get("server_errors_24h") or 0
    if errs:
        out.append(_issue("server_errors", "medium", f"{errs} server error{'s' if errs != 1 else ''} in the last 24 hours."))
    failing = (h.get("counts") or {}).get("jobs_failing") or 0
    if failing:
        out.append(_issue("jobs_failing", "medium", f"{failing} scheduled job{'s' if failing != 1 else ''} failed on the last run."))
    if not (h.get("alerts") or {}).get("email"):
        out.append(_issue("alerts_off", "low", "Alerts go to HR in the app only: add an IT alert email to tell IT too.",
                              tab="settings"))
    return out


def _admins(db: Session, e, group: list[Employee]) -> dict:
    scoped = (db.query(Employee).join(HRScope, HRScope.employee_id == Employee.id)
              .filter(HRScope.entity_id == e.id, Employee.is_active == True).distinct().all())  # noqa: E712
    from app.services import mfa
    now, out = datetime.utcnow(), {"total": 0, "invite_pending": 0, "link_expired": 0, "no_two_step": 0}
    for emp in {x.id: x for x in scoped + group}.values():
        out["total"] += 1
        st = password_links.status_of(db, emp)["status"]
        if st == "link_expired":
            out["link_expired"] += 1
        elif st == "invited" and emp.password_pending_at and now - emp.password_pending_at > timedelta(days=INVITE_DAYS):
            out["invite_pending"] += 1
        elif st == "active" and not mfa.is_enabled(db, emp):
            out["no_two_step"] += 1
    return out


def _cameras(db: Session, e, site_ids: list[int]) -> dict:
    where = Camera.location_id.in_(site_ids or [-1])
    if e.is_default:
        where = or_(where, Camera.location_id.is_(None))
    q = db.query(Camera).filter(Camera.is_active == True, where)                               # noqa: E712
    total = working = trouble = 0
    for c in q.all():
        total += 1
        tone = camera_status.describe(c.state, c.last_error_code, c.last_error)["tone"]
        working += tone == camera_status.OK
        trouble += tone == camera_status.BAD or (tone == camera_status.WARN and c.offline_since is not None)
    return {"total": total, "working": working, "trouble": trouble}


def company(db: Session, e, group_admins: list[Employee]) -> dict:
    sites = company_firstrun.sites_of(db, e)
    people = company_firstrun.people_of(db, e, sites)
    sub = people.with_entities(Employee.id).subquery()
    theirs = AttendancePunch.employee_id.in_(select(sub.c.id))
    tz = e.timezone or location_service.FALLBACK_TIMEZONE     # punches are stored in the site's wall-clock time
    since = location_service.now_in(tz) - timedelta(hours=24)
    punches = db.query(func.count(AttendancePunch.id)).filter(theirs, AttendancePunch.punched_at >= since).scalar() or 0
    last = db.query(func.max(AttendancePunch.punched_at)).filter(theirs).scalar()
    last = last.replace(tzinfo=ZoneInfo(tz)).astimezone(timezone.utc).replace(tzinfo=None) if last else None
    staff = people.filter(Employee.role != "admin").count()
    lst = company_firstrun.view(db, e)
    cams = _cameras(db, e, [s.id for s in sites])
    adm = _admins(db, e, group_admins)
    setup = bool((e.rules or {}).get("setup_done"))
    prof = (e.rules or {}).get("profile")
    limits = company_limits.usage(db, e)

    issues = []
    if e.is_active:
        if not setup:
            issues.append(_issue("setup_unfinished", "medium", "The company setup is not finished.", "root", "companies", e))
        if not adm["total"]:
            issues.append(_issue("no_admin", "high", "No Admin (HR Head) for this company.", "root", "admins", e))
        if adm["link_expired"]:
            issues.append(_issue("link_expired", "medium", "An Admin's set-password link expired: send a new one.", "root", "admins", e))
        if adm["invite_pending"]:
            issues.append(_issue("invite_pending", "low", f"An Admin has not set a password for over {INVITE_DAYS} days.", "root", "admins", e))
        if adm["no_two_step"]:
            n = adm["no_two_step"]
            issues.append(_issue("no_two_step", "low", f"{n} Admin{'s' if n != 1 else ''} without two-step sign-in.", "hr", None, e))
        if not staff:
            issues.append(_issue("no_people", "medium", "No employees added yet.", "hr", None, e))
        elif not punches:
            issues.append(_issue("no_punches", "low", "No punches in the last 24 hours (a weekend or a holiday?).", "hr", None, e))
        if cams["trouble"]:
            n = cams["trouble"]
            issues.append(_issue("cameras_trouble", "medium", f"{n} camera{'s' if n != 1 else ''} not working.", "hr", None, e))
        if lst["total"] and lst["done"] < lst["total"]:
            issues.append(_issue("checklist_open", "low", f"HR's setup list: {lst['done']} of {lst['total']} done.", "hr", None, e))
        for k, u in limits.items():
            if u["state"] in ("full", "over"):
                issues.append(_issue("limit_full", "medium", f"{company_limits.LABELS[k]}: {u['used']} of "
                                     f"{u['limit']}, the limit is reached; new ones are refused.", "root", "companies", e))
            elif u["state"] == "near":
                issues.append(_issue("limit_near", "low", f"{company_limits.LABELS[k]}: {u['used']} of "
                                     f"{u['limit']}, near the limit.", "root", "companies", e))
    issues = _sorted(issues)
    if not e.is_active:
        status = "off"
    elif not setup:
        status = "not_set_up"
    elif any(i["level"] in ("high", "medium") for i in issues):
        status = "attention"
    else:
        status = "good"
    from app.routers.org import COUNTRIES
    return {"id": e.id, "name": e.name, "country": e.country,
            "country_name": COUNTRIES.get(e.country, {}).get("name", e.country),
            "is_active": e.is_active, "is_default": e.is_default, "kind": company_kind.kind_of(e),
            "preset": prof.get("preset") if isinstance(prof, dict) else None, "status": status,
            "setup_done": setup, "checklist": {"done": lst["done"], "total": lst["total"], "hidden": lst["hidden"]},
            "people": staff, "sites": len(sites), "punches_24h": punches, "last_punch_at": _iso(last),
            "cameras": cams, "admins": adm, "limits": limits, "issues": issues}


def view(db: Session) -> dict:
    h = monitoring.details(db)
    scoped = {i for (i,) in db.query(HRScope.employee_id).distinct()}
    group = [x for x in db.query(Employee).filter(Employee.role == "admin", Employee.is_active == True).all()  # noqa: E712
             if x.id not in scoped]
    rows = db.query(LegalEntity).order_by(LegalEntity.is_default.desc(), LegalEntity.name).all()
    companies = [company(db, e, group) for e in rows]
    issues = _sorted(install_issues(h) + [i for c in companies for i in c["issues"]])
    counts = {"companies": len(companies), **{k: sum(1 for c in companies if c["status"] == k)
                                               for k in ("good", "attention", "not_set_up", "off")},
              **{f"issues_{lv}": sum(1 for i in issues if i["level"] == lv) for lv in LEVELS}}
    status = "down" if h.get("status") == "down" else (
        "attention" if any(i["level"] in ("high", "medium") for i in issues) else "good")
    return {"time": _iso(datetime.utcnow()), "status": status, "health": h, "counts": counts,
            "companies": companies, "issues": issues}
