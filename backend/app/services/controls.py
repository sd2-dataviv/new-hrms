"""Roadmap 35 B: security controls for ISO 27001 / SOC 2 (Dataviv's certification, and each company's own).

  run_checks(db)        about 40 live checks: pass / fail / warn / manual (a person confirms) / na
  nightly(db)           the day's audit-log digest, the controls snapshot, the 13-month trim, both chains verified,
                        §78 H: the audit row hash chain since the last check (services/audit_chain.py)
  verify_audit(db)      the audit-log digest chain: an old row changed or deleted breaks it
  cached_audit(db)      its last result (Verify / nightly), for the page
  verify_snapshots(db)  the snapshot chain
  attest(...)           "confirmed by hand" for what the app cannot see (an off-site copy, SSO MFA...)

The software does not certify anything: it keeps the controls running and the evidence an auditor asks for.
"""
import hashlib
import json
from datetime import date, datetime, time, timedelta

from fastapi import HTTPException
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.permissions import hr_role_of
from app.models.audit_log import AuditLog
from app.models.employee import Employee
from app.models.security_controls import (REVIEW_LABELS, AuditDigest, ControlAttestation, ControlSnapshot, SecAction,
                                          SecReview, SecRisk, SecVendor)

GENESIS = "0" * 64
KEEP_DAYS = 400                  # 13 months of daily snapshots
BACKFILL_DAYS = 400
DORMANT_DAYS = 90
LEAVER_GRACE_DAYS = 1
SIGN_OFF_TARGET = 95
TRAINING_TARGET = 95
MAX_SYSTEM_ROOTS = 3
STATUSES = ("pass", "fail", "warn", "manual", "na")
AREAS = {"access": "Access", "signin": "Sign-in", "logging": "Logging and monitoring", "data": "Data protection",
         "config": "Configuration", "people": "People", "registers": "Registers", "product": "Product security"}


def _now() -> datetime:
    return datetime.utcnow()


def _iso(d) -> str | None:
    if d is None:
        return None
    return d.isoformat() + ("Z" if isinstance(d, datetime) else "")


def _q(db: Session, model):
    return db.query(model).execution_options(skip_scope=True)


# ─────────────────────────────────────────────────────────────── who

def can_view(db: Session, user: Employee) -> bool:
    from app.services import access_review as ar
    return user.role == "admin" and (ar.is_full_group_hr(db, user) or hr_role_of(user) == "auditor")


def can_edit(db: Session, user: Employee) -> bool:
    from app.services import access_review as ar
    return user.role == "admin" and ar.is_full_group_hr(db, user)


def ensure_view(db: Session, user: Employee) -> None:
    if not can_view(db, user):
        raise HTTPException(403, "Group HR or the auditor only")


def ensure_edit(db: Session, user: Employee) -> None:
    if not can_edit(db, user):
        raise HTTPException(403, "Group HR only")


# ─────────────────────────────────────────────────────────────── chains

def _h(prev: str, payload) -> str:
    body = json.dumps(payload, sort_keys=True, default=str, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256((prev + "|" + body).encode()).hexdigest()


def _bounds(day: date) -> tuple[datetime, datetime]:
    start = datetime.combine(day, time.min)
    return start, start + timedelta(days=1)


def _day_digest(db: Session, day: date, prev: str) -> tuple[str, int, int | None]:
    start, end = _bounds(day)
    h = hashlib.sha256(prev.encode())
    n, last = 0, None
    q = (_q(db, AuditLog).filter(AuditLog.timestamp >= start, AuditLog.timestamp < end)
         .order_by(AuditLog.id).yield_per(2000))
    for a in q:
        row = [a.id, _iso(a.timestamp), a.action, a.status, a.performed_by, a.system_user_id, a.resource_type,
               a.resource_id, a.ip_address, a.user_agent, a.details]
        h.update(json.dumps(row, sort_keys=True, default=str, separators=(",", ":"), ensure_ascii=False).encode())
        h.update(b"\n")
        n, last = n + 1, a.id
    return h.hexdigest(), n, last


def digest_days(db: Session, today: date | None = None) -> int:
    """Digest every finished UTC day not digested yet (the first run goes back up to 400 days)."""
    today = today or _now().date()
    last = _q(db, AuditDigest).order_by(AuditDigest.day.desc()).first()
    if last is not None:
        day, prev = last.day + timedelta(days=1), last.digest
    else:
        first = _q(db, AuditLog).with_entities(func.min(AuditLog.timestamp)).scalar()
        day = max(first.date() if first else today, today - timedelta(days=BACKFILL_DAYS))
        prev = GENESIS
    made = 0
    while day < today:
        digest, n, last_id = _day_digest(db, day, prev)
        db.add(AuditDigest(day=day, rows=n, last_id=last_id, prev=prev, digest=digest))
        prev, day, made = digest, day + timedelta(days=1), made + 1
    db.commit()
    if made:
        forget_audit_check(db)           # new sealed days: the next view checks again
    return made


def _audit_cut(db: Session) -> date | None:
    """Days before this were trimmed by retention (roadmap 34): not checked again."""
    from app.services import retention as ret
    cfg = ret.settings_of(db)
    if not cfg.get("enabled"):
        return None
    today = _now().date()
    try:
        return today.replace(year=today.year - int(cfg["audit_log_years"])) + timedelta(days=1)
    except ValueError:
        return today.replace(month=2, day=28, year=today.year - int(cfg["audit_log_years"])) + timedelta(days=1)


def verify_audit(db: Session) -> dict:
    """The full check (rehashes every sealed day); the result is kept for the page (cached_audit)."""
    result = _verify_audit(db)
    _remember_audit(db, result)
    return result


def _verify_audit(db: Session) -> dict:
    rows = _q(db, AuditDigest).order_by(AuditDigest.day).all()
    cut = _audit_cut(db)
    prev, checked = None, 0
    for d in rows:
        if prev is not None and d.prev != prev:
            return {"intact": False, "days": len(rows), "checked": checked, "broken_day": d.day.isoformat(),
                    "reason": "the chain does not link to the day before"}
        prev = d.digest
        if cut is not None and d.day < cut:
            continue
        digest, n, _ = _day_digest(db, d.day, d.prev)
        checked += 1
        if digest != d.digest:
            return {"intact": False, "days": len(rows), "checked": checked, "broken_day": d.day.isoformat(),
                    "reason": f"the audit log of that day changed ({n} rows now, {d.rows} when sealed)"}
    return {"intact": True, "days": len(rows), "checked": checked, "broken_day": None,
            "first": rows[0].day.isoformat() if rows else None, "last": rows[-1].day.isoformat() if rows else None}


# 37 B9: the page reads the last full audit check (Verify / nightly) instead of rehashing every row
AUDIT_CHECK_KEY = "controls_audit_check"
AUDIT_CHECK_MAX_HOURS = 26


def _remember_audit(db: Session, result: dict) -> None:
    from app.models.app_setting import AppSetting
    value = json.dumps({**result, "checked_at": _iso(_now())})
    try:
        row = db.get(AppSetting, AUDIT_CHECK_KEY)
        if row is None:
            db.add(AppSetting(key=AUDIT_CHECK_KEY, value=value))
        else:
            row.value = value
        db.commit()
    except Exception:  # noqa: BLE001 - keeping the result must never break the check
        db.rollback()


def forget_audit_check(db: Session) -> None:
    from app.models.app_setting import AppSetting
    row = db.get(AppSetting, AUDIT_CHECK_KEY)
    if row is not None:
        db.delete(row)
        db.commit()


def _recent_audit_check(db: Session) -> dict | None:
    from app.models.app_setting import AppSetting
    row = db.get(AppSetting, AUDIT_CHECK_KEY)
    try:
        saved = json.loads(row.value) if row and row.value else None
        at = datetime.fromisoformat(saved["checked_at"].rstrip("Z")) if saved else None
    except (ValueError, KeyError, TypeError):
        saved, at = None, None
    return saved if saved and at and _now() - at < timedelta(hours=AUDIT_CHECK_MAX_HOURS) else None


def cached_audit(db: Session) -> dict:
    """The last full audit check if it is recent (nightly runs daily); otherwise a full check now."""
    return _recent_audit_check(db) or verify_audit(db)


def quick_verify_audit(db: Session) -> dict:
    """2026-12-08 fuzz: Verify and the evidence pack check every chain link but rehash only the days sealed
    after the last full check (nightly, under 26 h old); with no such check, or a broken one, a full check."""
    saved = _recent_audit_check(db)
    if not (saved and saved.get("intact") and saved.get("last")):
        return verify_audit(db)
    try:
        upto = date.fromisoformat(saved["last"])
    except ValueError:
        return verify_audit(db)
    rows = _q(db, AuditDigest).order_by(AuditDigest.day).all()
    cut = _audit_cut(db)
    prev, checked = None, 0
    for d in rows:
        if prev is not None and d.prev != prev:
            return {"intact": False, "days": len(rows), "checked": checked, "broken_day": d.day.isoformat(),
                    "reason": "the chain does not link to the day before"}
        prev = d.digest
        if d.day <= upto or (cut is not None and d.day < cut):
            continue
        digest, n, _ = _day_digest(db, d.day, d.prev)
        checked += 1
        if digest != d.digest:
            return {"intact": False, "days": len(rows), "checked": checked, "broken_day": d.day.isoformat(),
                    "reason": f"the audit log of that day changed ({n} rows now, {d.rows} when sealed)"}
    return {"intact": True, "days": len(rows), "checked": checked, "broken_day": None,
            "first": rows[0].day.isoformat() if rows else None, "last": rows[-1].day.isoformat() if rows else None,
            "full_check_at": saved.get("checked_at")}


def verify_snapshots(db: Session) -> dict:
    rows = _q(db, ControlSnapshot).order_by(ControlSnapshot.day).all()
    prev = None
    for s in rows:
        if prev is not None and s.prev_hash != prev:
            return {"intact": False, "days": len(rows), "broken_day": s.day.isoformat(),
                    "reason": "the chain does not link to the day before"}
        c = _counts(s.results or [])
        if (_h(s.prev_hash, {"day": s.day.isoformat(), "results": s.results}) != s.hash
                or (c["pass"], c["fail"], c["warn"], c["manual"]) != (s.passed, s.failed, s.warned, s.manual)):
            return {"intact": False, "days": len(rows), "broken_day": s.day.isoformat(),
                    "reason": "the snapshot of that day changed"}
        prev = s.hash
    return {"intact": True, "days": len(rows), "broken_day": None,
            "first": rows[0].day.isoformat() if rows else None, "last": rows[-1].day.isoformat() if rows else None}


# ─────────────────────────────────────────────────────────────── attestations

ATTEST = {
    # key: (what the person confirms, valid days)
    "offsite_backup": ("An encrypted backup copy is kept off this server (another site, cloud or offline disk)", 92),
    "sso_mfa": ("The identity provider requires MFA for everyone who signs in to HR by SSO", 366),
    "https_firewall": ("HTTPS with a real certificate; the firewall lets in only 80 / 443; ICLOCK_ALLOW is set to "
                       "the factory networks", 92),
    "people_checks": ("Everyone with HR / IT access has a signed NDA and a background check on file", 92),
    "server_patching": ("The server's operating system and Docker are patched; antivirus / EDR runs", 92),
}


def attestation(db: Session, key: str) -> ControlAttestation | None:
    return (_q(db, ControlAttestation).filter(ControlAttestation.key == key)
            .order_by(ControlAttestation.confirmed_at.desc()).first())


def attest(db: Session, user: Employee, key: str, note: str) -> ControlAttestation:
    ensure_edit(db, user)
    if key not in ATTEST:
        raise HTTPException(404, "Not a check to confirm by hand")
    note = (note or "").strip()
    if len(note) < 5:
        raise HTTPException(422, "Say how it was checked (at least a few words)")
    a = ControlAttestation(key=key, note=note[:500], confirmed_by=user.id,
                           valid_until=_now().date() + timedelta(days=ATTEST[key][1]))
    db.add(a)
    db.commit()
    return a


# ─────────────────────────────────────────────────────────────── the checks

def _r(status: str, value: str, evidence: str = "", **kw) -> dict:
    return {"status": status, "value": value, "evidence": evidence, **kw}


def _names(people, n: int = 5) -> str:
    names = [p.name for p in people][:n]
    more = len(people) - len(names)
    return ", ".join(names) + (f" and {more} more" if more > 0 else "")


def _admins(db: Session) -> list[Employee]:
    return _q(db, Employee).filter(Employee.role == "admin", Employee.is_active == True).all()  # noqa: E712


def c_two_step_hr(db, ctx):
    ways = ctx["ways"]
    off = [e for e in ctx["admins"] if e.id not in ways]
    if not ctx["admins"]:
        return _r("na", "No HR accounts")
    return _r("fail" if off else "pass", f"{len(ctx['admins']) - len(off)} of {len(ctx['admins'])} HR accounts",
              f"Without two-step: {_names(off)}" if off else "Every HR account signs in with two-step")


def c_two_step_root(db, ctx):
    from app.models.system_user import SystemUser
    roots = _q(db, SystemUser).filter(SystemUser.is_active == True).all()  # noqa: E712
    if not roots:
        return _r("na", "No system root accounts")
    email = [u for u in roots if not u.mfa_secret]
    return _r("warn" if email else "pass", f"{len(roots) - len(email)} of {len(roots)} use an authenticator app",
              f"Email code only: {_names(email)}" if email else "Every system root uses an authenticator app")


def c_dormant_admin(db, ctx):
    cut = _now() - timedelta(days=DORMANT_DAYS)
    signed = ctx["signed"]
    # never signed in: counted from the joining date (unknown: not counted)
    idle = [e for e in ctx["admins"] if (signed.get(e.id) or e.join_date or _now()) < cut]
    return _r("warn" if idle else "pass", f"{len(idle)} HR accounts unused for {DORMANT_DAYS} days",
              f"Turn off or review: {_names(idle)}" if idle else "Every HR account was used in the last 90 days")


def c_leavers_off(db, ctx):
    cut = _now().date() - timedelta(days=LEAVER_GRACE_DAYS)
    left = (_q(db, Employee).filter(Employee.is_active == True, Employee.last_working_day.isnot(None),  # noqa: E712
                                    Employee.last_working_day < cut).all())
    return _r("fail" if left else "pass", f"{len(left)} people past their last day can still sign in",
              f"Deactivate: {_names(left)}" if left else "Sign-in is off for everyone past their last working day")


def c_access_review(db, ctx):
    from app.models.access_review import AccessReview
    last = (_q(db, AccessReview).filter(AccessReview.status == "closed")
            .order_by(AccessReview.closed_at.desc()).first())
    open_ = _q(db, AccessReview).filter(AccessReview.status == "open").first()
    if last and last.closed_at and last.closed_at >= _now() - timedelta(days=92):
        return _r("pass", f"Signed {last.closed_at:%d %b %Y}", last.name)
    if open_ is not None:
        return _r("warn", "A review is open, not signed yet", open_.name)
    return _r("fail", f"Last signed {last.closed_at:%d %b %Y}" if last and last.closed_at else "Never done",
              "Start a quarterly access review")


def c_system_roots(db, ctx):
    from app.models.system_user import SystemUser
    n = _q(db, SystemUser).filter(SystemUser.is_active == True).count()  # noqa: E712
    return _r("warn" if n > MAX_SYSTEM_ROOTS else "pass", f"{n} active system root accounts",
              f"Keep {MAX_SYSTEM_ROOTS} or fewer")


def c_api_keys(db, ctx):
    from app.models.integrations import ApiKey
    keys = _q(db, ApiKey).filter(ApiKey.revoked_at.is_(None)).all()
    if not keys:
        return _r("na", "No API keys")
    old = [k for k in keys if k.created_at and k.created_at < _now() - timedelta(days=365)]
    idle = [k for k in keys if (k.last_used_at or k.created_at) and (k.last_used_at or k.created_at) < _now() - timedelta(days=90)]
    bad = {k.id: k for k in old + idle}.values()
    return _r("warn" if bad else "pass", f"{len(keys)} keys; {len(old)} older than a year, {len(idle)} unused 90 days",
              f"Replace or revoke: {_names(list(bad))}" if bad else "Every key is under a year old and in use")


def c_sso_mfa(db, ctx):
    from app.models.sso import SsoProvider
    if not _q(db, SsoProvider).filter(SsoProvider.is_active == True).count():  # noqa: E712
        return _r("na", "No SSO provider")
    return _attested(db, "sso_mfa")


def c_password_policy(db, ctx):
    from app.services import login_security
    pol = ctx["policy"]
    ok = login_security.MIN_LENGTH >= 8 and 0 < int(pol.get("lockout_attempts") or 0) <= 10
    return _r("pass" if ok else "fail", f"At least {login_security.MIN_LENGTH} characters, common ones refused; "
              f"locked after {pol.get('lockout_attempts')} tries for {pol.get('lockout_minutes')} min", "bcrypt hashes")


def c_mfa_required(db, ctx):
    pol = ctx["policy"]
    if not pol.get("mfa_required_for_hr"):
        return _r("fail", "Two-step is not required for HR", "Security settings: require two-step for HR")
    g = int(pol.get("mfa_grace_days") or 0)
    who = {"hr_managers": "HR and managers", "everyone": "everyone"}.get(pol.get("mfa_required_for"), "HR")   # §77
    return _r("pass" if g <= 14 else "warn", f"Required for {who}, {g} days to set up")


def c_sessions(db, ctx):
    a, r = settings.ACCESS_TOKEN_EXPIRE_MINUTES, settings.REFRESH_TOKEN_EXPIRE_DAYS
    return _r("pass" if a <= 30 and r <= 30 else "warn", f"Access {a} min, refresh {r} days",
              "Sign-out ends the session at once; HR can sign someone out everywhere")


def c_rate_limits(db, ctx):
    return _r("pass" if settings.RATE_LIMIT_ENABLED else "fail",
              f"Sign-in limit {settings.LOGIN_RATE_LIMIT}" if settings.RATE_LIMIT_ENABLED else "Rate limits are off")


def c_audit_chain(db, ctx):
    v = ctx["audit_chain"]
    if not v["days"]:
        return _r("warn", "Not sealed yet", "The first daily seal is made tonight")
    if not v["intact"]:
        return _r("fail", f"Broken on {v['broken_day']}", v["reason"])
    return _r("pass", f"{v['days']} days sealed, {v['checked']} checked", f"{v['first']} to {v['last']}")


def c_audit_append_only(db, ctx):                       # §66 phase 6
    from app.db_roles import audit_protection
    a = audit_protection(db)
    if a["status"] == "na":
        return _r("na", "Not PostgreSQL", a["message"])
    return _r("pass" if a["protected"] else "fail", a["message"],
              f"Database trigger: {'on' if a['trigger'] else 'missing'}")


def c_ids_sealed(db, ctx):
    from app.services import key_check
    left = key_check.plain_counts(db)
    if not left:
        return _r("pass", "No plain ID numbers or account numbers", "PAN, UAN, ESIC, PF, labour card, bank accounts")
    return _r("fail", f"{sum(left.values())} values not encrypted", ", ".join(sorted(left)))


def c_pitr(db, ctx):
    p = ctx["pitr"]
    if p["status"] == "na":
        return _r("na", "Not PostgreSQL")
    if p["status"] in ("off", "unknown"):
        return _r("fail", "WAL archiving is off", "RUNBOOK: Point-in-time recovery")
    last = (p.get("archive") or {}).get("last_archived_at") or "—"
    if p["status"] == "failing":
        return _r("fail", f"WAL archiving is failing (last {last})", "Check WAL_DIR and the db container's log")
    old = "base_backup_old" in p["warnings"]
    return _r("warn" if old else "pass", f"Last WAL archived {last}",
              "The weekly base backup is missing or older than 8 days" if old else "")


def c_pitr_drill(db, ctx):
    p = ctx["pitr"]
    if p["status"] == "na":
        return _r("na", "Not PostgreSQL")
    d = p.get("drill") or {}
    if "drill_failed" in p["warnings"]:
        return _r("fail", "The last restore drill failed", d.get("error") or "")
    if not d:
        return _r("fail", "No restore drill recorded", "deploy/backup/pitr-drill.sh")
    return _r("warn" if "drill_due" in p["warnings"] else "pass",
              f"Last drill {d.get('at')}: {d.get('minutes')} min to {d.get('target')}")


def c_snapshot_chain(db, ctx):
    v = ctx["snap_chain"]
    if not v["days"]:
        return _r("warn", "No daily record yet", "The first snapshot is taken tonight")
    if not v["intact"]:
        return _r("fail", f"Broken on {v['broken_day']}", v["reason"])
    return _r("pass", f"{v['days']} days recorded", f"{v['first']} to {v['last']}")


def c_scheduler(db, ctx):
    from app.services import monitoring
    s = monitoring.scheduler_state(monitoring.jobs(db))
    if s["status"] == "unknown":
        return _r("warn", "No job has finished yet")
    st = "pass" if s["status"] == "ok" and not s["failing"] else ("warn" if s["status"] == "ok" else "fail")
    return _r(st, f"Last job {s['last_heartbeat'] or '—'}",
              f"Failing: {', '.join(s['failing'])}" if s["failing"] else f"{s['jobs']} jobs running")


def c_alert_people(db, ctx):
    with_mail = [e for e in ctx["full_hr"] if e.email]
    return _r("pass" if with_mail else "fail", f"{len(with_mail)} Group HR people get the system alerts",
              "Backups, failed jobs, errors, disk and lockouts")


def c_files_key(db, ctx):
    ok = bool((getattr(settings, "FILES_KEY", "") or "").strip())
    return _r("pass" if ok else "warn", "FILES_KEY set" if ok else "Files key derived from SECRET_KEY",
              "Stored files: AES-256-GCM")


def c_secret_key(db, ctx):
    from app.core.config import MIN_SECRET_KEY_LENGTH, WEAK_SECRET_KEYS
    key = settings.SECRET_KEY or ""
    ok = len(key) >= MIN_SECRET_KEY_LENGTH and key.strip().lower() not in WEAK_SECRET_KEYS
    return _r("pass" if ok else "fail", "Strong" if ok else "Weak or a default value", "SECRET_KEY")


def c_backup_fresh(db, ctx):
    b = ctx["backup"]
    if b["status"] == "not_set_up":
        return _r("fail", "No backup recorded", "Set up the backup container")
    last = (b.get("last_success") or {}).get("at")
    return _r("pass" if b["status"] == "ok" else "fail", f"Last good backup {last or '—'}", f"Status: {b['status']}")


def c_backup_encrypted(db, ctx):
    b = ctx["backup"]
    if b["status"] == "not_set_up":
        return _r("fail", "No backup recorded")
    bad = "unencrypted" in (b.get("warnings") or [])
    return _r("fail" if bad else "pass", "Unencrypted backups" if bad else "Encrypted (gpg AES-256)")


def c_restore_check(db, ctx):
    b = ctx["backup"]
    if b["status"] == "not_set_up":
        return _r("fail", "No backup recorded")
    w = b.get("warnings") or []
    rc = (b.get("restore_check") or {}).get("at")
    if "restore_check_failed" in w:
        return _r("fail", "The last restore check failed", rc or "")
    return _r("warn" if "restore_check_due" in w else "pass", f"Last restore check {rc or '—'}")


def c_offsite_backup(db, ctx):
    return _attested(db, "offsite_backup")


def c_retention(db, ctx):
    from app.services import retention as ret
    if not ret.settings_of(db).get("enabled"):
        return _r("warn", "Retention is off", "Personal data is kept for ever")
    last = (_q(db, AuditLog).filter(AuditLog.action == "retention_run").order_by(AuditLog.timestamp.desc()).first())
    if last is None:
        return _r("warn", "No run yet")
    ok = last.timestamp >= _now() - timedelta(days=2) and last.status != "failure"
    return _r("pass" if ok else "warn", f"Last run {last.timestamp:%d %b %Y %H:%M} UTC", last.status)


def c_production(db, ctx):
    prod = settings.is_production
    return _r("pass" if prod else "warn", "APP_ENV=production" if prod else "A test stack (APP_ENV=dev)",
              "Production refuses demo data, open sign-up, weak passwords and open CORS")


def c_demo_signup(db, ctx):
    bad = [x for x, on in (("demo data", settings.DEMO_MODE), ("open sign-up", settings.ALLOW_SIGNUP)) if on]
    return _r("warn" if bad else "pass", "On: " + ", ".join(bad) if bad else "Demo data and open sign-up are off")


def c_public_https(db, ctx):
    url = (settings.PUBLIC_APP_URL or "").strip()
    if not url:
        return _r("warn", "PUBLIC_APP_URL is not set", "Set it to the https address people use")
    return _r("pass" if url.startswith("https://") else "fail", url)


def c_system_ips(db, ctx):
    ok = bool((settings.SYSTEM_ALLOW_IPS or "").strip())
    return _r("pass" if ok else "warn", "Set" if ok else "Not set: /system is open to any address",
              "SYSTEM_ALLOW_IPS limits the system root pages")


def c_https_firewall(db, ctx):
    return _attested(db, "https_firewall")


def c_patching(db, ctx):
    return _attested(db, "server_patching")


def c_policy_signoff(db, ctx):
    from app.models.hr_policy import HRPolicy
    from app.services import vault
    pols = (_q(db, HRPolicy).filter(HRPolicy.category == "security", HRPolicy.is_active == True,  # noqa: E712
                                    HRPolicy.require_ack == True, HRPolicy.published_at.isnot(None)).all())  # noqa: E712
    if not pols:
        return _r("fail", "No security policy published for sign-off", "HR Policies: category Information security")
    worst = min(((vault.status(db, p)["percent"], p.policy_name) for p in pols), key=lambda x: x[0])
    return _r("pass" if worst[0] >= SIGN_OFF_TARGET else "warn", f"{len(pols)} policies; lowest {worst[0]}% signed",
              worst[1])


def c_training(db, ctx):
    from app.models.learning import Course, CourseAssignment
    courses = [c.id for c in _q(db, Course).filter(Course.category == "security", Course.is_active == True)]  # noqa: E712
    if not courses:
        return _r("fail", "No security awareness course", "Learning: add the security course")
    people = ctx["admins"]
    if not people:
        return _r("na", "No HR accounts")
    year = _now() - timedelta(days=366)
    done = {a.employee_id for a in _q(db, CourseAssignment).filter(
        CourseAssignment.course_id.in_(courses), CourseAssignment.status == "passed",
        CourseAssignment.completed_at >= year)}
    n = len([e for e in people if e.id in done])
    pct = round(100 * n / len(people))
    return _r("pass" if pct >= TRAINING_TARGET else "warn", f"{pct}% of HR accounts trained in 12 months",
              f"{n} of {len(people)}")


def c_people_checks(db, ctx):
    return _attested(db, "people_checks")


def c_incidents(db, ctx):
    from app.models.privacy import DataBreach
    old = (_q(db, DataBreach).filter(DataBreach.status == "open", DataBreach.found_at < _now() - timedelta(days=30))
           .count())
    n = _q(db, DataBreach).filter(DataBreach.status == "open").count()
    return _r("warn" if old else "pass", f"{n} open incidents, {old} older than 30 days")


def c_vendors(db, ctx):
    today = _now().date()
    rows = _q(db, SecVendor).filter(SecVendor.is_active == True).all()  # noqa: E712
    if not rows:
        return _r("fail", "No vendors listed", "Registers: list the hosting, e-mail, WhatsApp and other suppliers")
    late = [v for v in rows if v.review_due and v.review_due < today]
    no_dpa = [v for v in rows if v.data_shared and not v.dpa_signed_on]
    st = "fail" if late else ("warn" if no_dpa else "pass")
    return _r(st, f"{len(rows)} vendors; {len(late)} reviews late, {len(no_dpa)} without a DPA",
              _names(late + no_dpa) if late or no_dpa else "Every vendor reviewed on time")


def c_risks(db, ctx):
    today = _now().date()
    rows = _q(db, SecRisk).filter(SecRisk.status == "open").all()
    if not rows:
        return _r("fail", "The risk register is empty", "Registers: import the risk register")
    high = [r for r in rows if (r.residual_likelihood or r.likelihood) * (r.residual_impact or r.impact) >= 15
            and r.accepted_at is None]
    late = [r for r in rows if r.review_due and r.review_due < today]
    st = "fail" if high else ("warn" if late else "pass")
    return _r(st, f"{len(rows)} risks; {len(high)} high not accepted, {len(late)} reviews late",
              ", ".join(r.title for r in (high + late)[:5]))


def c_actions(db, ctx):
    today = _now().date()
    late = _q(db, SecAction).filter(SecAction.status == "open", SecAction.due_on < today).count()
    n = _q(db, SecAction).filter(SecAction.status == "open").count()
    return _r("warn" if late else "pass", f"{n} open corrective actions, {late} overdue")


def _review(db, kind: str, days: int = 366, fail: bool = True):
    r = (_q(db, SecReview).filter(SecReview.kind == kind).order_by(SecReview.held_on.desc()).first())
    label = REVIEW_LABELS[kind]
    if r is None or r.held_on < _now().date() - timedelta(days=days):
        return _r("fail" if fail else "warn", f"{label}: not in the last {days // 30} months",
                  f"Last: {r.held_on:%d %b %Y}" if r else "Never recorded")
    return _r("pass" if not r.findings_open else "warn", f"{label} on {r.held_on:%d %b %Y}",
              f"{r.findings_open} findings open" if r.findings_open else (r.scope or ""))


def c_internal_audit(db, ctx):
    return _review(db, "internal_audit")


def c_management_review(db, ctx):
    return _review(db, "management_review")


def c_pen_test(db, ctx):
    return _review(db, "pen_test")


def c_tabletop(db, ctx):
    return _review(db, "tabletop", fail=False)


def c_scan(db, ctx):
    return _review(db, "scan", days=92)


def _attested(db, key: str):
    a = attestation(db, key)
    what = ATTEST[key][0]
    if a is None:
        return _r("manual", "Not confirmed yet", what, attest=key)
    if a.valid_until < _now().date():
        return _r("manual", f"Confirmed {a.confirmed_at:%d %b %Y}, due again", what, attest=key)
    return _r("pass", f"Confirmed {a.confirmed_at:%d %b %Y}", a.note, attest=key)


# key, area, title, check, ISO 27001:2022 Annex A, SOC 2, link
CHECKS = [
    ("two_step_hr", "access", "Two-step sign-in on every HR account", c_two_step_hr, "A.5.17 A.8.5", "CC6.1", "/security"),
    ("two_step_root", "access", "System root accounts use an authenticator app", c_two_step_root, "A.8.2 A.8.5", "CC6.1", "/system"),
    ("dormant_admin", "access", "No unused HR accounts", c_dormant_admin, "A.5.18", "CC6.2", "/access-review"),
    ("leavers_off", "access", "Leavers' sign-in off within a day", c_leavers_off, "A.5.18 A.6.5", "CC6.2", "/employees"),
    ("access_review", "access", "Access review signed this quarter", c_access_review, "A.5.18", "CC6.2 CC6.3", "/access-review"),
    ("system_roots", "access", "Few system root accounts", c_system_roots, "A.8.2", "CC6.3", "/system"),
    ("api_keys", "access", "API keys rotated and in use", c_api_keys, "A.5.17 A.8.2", "CC6.1", "/integrations"),
    ("sso_mfa", "access", "SSO requires MFA", c_sso_mfa, "A.8.5", "CC6.1", "/integrations"),
    ("password_policy", "signin", "Password rules and lockout", c_password_policy, "A.5.17 A.8.5", "CC6.1", "/security"),
    ("mfa_required", "signin", "Two-step required for HR", c_mfa_required, "A.8.5", "CC6.1", "/security"),
    ("sessions", "signin", "Short sessions", c_sessions, "A.8.5", "CC6.1", None),
    ("rate_limits", "signin", "Sign-in rate limits", c_rate_limits, "A.8.5", "CC6.6", None),
    ("audit_chain", "logging", "Audit log sealed every day (tamper evident)", c_audit_chain, "A.8.15", "CC7.2", None),
    ("audit_append_only", "logging", "The app's database login can't change audit rows", c_audit_append_only,
     "A.8.15", "CC7.2", None),
    ("snapshot_chain", "logging", "Daily controls record intact", c_snapshot_chain, "A.5.33 A.8.15", "CC4.1", None),
    ("scheduler", "logging", "Background jobs running", c_scheduler, "A.8.16", "CC7.1 A1.1", "/integrations?tab=health"),
    ("alert_people", "logging", "System alerts reach Group HR", c_alert_people, "A.8.16", "CC7.2", None),
    ("files_key", "data", "Stored files encrypted with their own key", c_files_key, "A.8.24", "CC6.7", None),
    ("secret_key", "data", "Strong application secret", c_secret_key, "A.8.24", "CC6.1", None),
    ("backup_fresh", "data", "A backup in the last 26 hours", c_backup_fresh, "A.8.13", "A1.2", "/integrations?tab=health"),
    ("backup_encrypted", "data", "Backups encrypted", c_backup_encrypted, "A.8.13 A.8.24", "A1.2 CC6.7", None),
    ("restore_check", "data", "Restore checked in the last 40 days", c_restore_check, "A.8.13", "A1.3", None),
    ("offsite_backup", "data", "A backup copy off the server", c_offsite_backup, "A.8.13", "A1.2", None),
    ("pitr", "data", "Point-in-time recovery (WAL archived)", c_pitr, "A.8.13", "A1.2", "/integrations?tab=health"),
    ("pitr_drill", "data", "Restore drill in the last 35 days", c_pitr_drill, "A.8.13 A.5.30", "A1.3", None),
    ("ids_sealed", "data", "ID and account numbers encrypted in the database", c_ids_sealed, "A.8.24 A.8.11",
     "CC6.7 C1.1", None),
    ("retention", "data", "Retention runs every day", c_retention, "A.5.33 A.8.10", "C1.2 P4.3", "/privacy/admin"),
    ("production", "config", "Production mode", c_production, "A.8.9", "CC8.1", None),
    ("demo_signup", "config", "No demo data or open sign-up", c_demo_signup, "A.8.9", "CC6.1", None),
    ("public_https", "config", "People use an https address", c_public_https, "A.8.20 A.8.24", "CC6.7", None),
    ("system_ips", "config", "/system limited to known addresses", c_system_ips, "A.8.20", "CC6.6", None),
    ("https_firewall", "config", "HTTPS certificate and firewall", c_https_firewall, "A.8.20 A.8.21", "CC6.6", None),
    ("server_patching", "config", "Server patched; antivirus / EDR", c_patching, "A.8.7 A.8.8", "CC7.1", None),
    ("policy_signoff", "people", "Security policies signed (95%)", c_policy_signoff, "A.5.1 A.6.2", "CC1.1 CC2.2", "/hr-policies"),
    ("training", "people", "Security training in 12 months (95%)", c_training, "A.6.3", "CC1.4 CC2.2", "/learning/admin"),
    ("people_checks", "people", "NDAs and background checks", c_people_checks, "A.6.1 A.6.6", "CC1.4", None),
    ("incidents", "registers", "Incidents closed in time", c_incidents, "A.5.24 A.5.26", "CC7.4", "/privacy/admin"),
    ("vendors", "registers", "Vendors reviewed, DPAs signed", c_vendors, "A.5.19 A.5.20 A.5.22", "CC9.2", "/security/registers?tab=vendors"),
    ("risks", "registers", "Risks treated and reviewed", c_risks, "6.1.2 6.1.3", "CC3.1 CC3.2", "/security/registers?tab=risks"),
    ("actions", "registers", "Corrective actions on time", c_actions, "10.2", "CC4.2", "/security/registers?tab=actions"),
    ("internal_audit", "registers", "Internal audit in 12 months", c_internal_audit, "9.2", "CC4.1", "/security/registers?tab=reviews"),
    ("management_review", "registers", "Management review in 12 months", c_management_review, "9.3", "CC1.2", "/security/registers?tab=reviews"),
    ("tabletop", "registers", "Incident exercise in 12 months", c_tabletop, "A.5.24 A.5.30", "CC7.5", "/security/registers?tab=reviews"),
    ("pen_test", "product", "Penetration test in 12 months", c_pen_test, "A.8.8 A.8.29", "CC7.1", "/security/registers?tab=reviews"),
    ("scan", "product", "Security scan in the last 3 months", c_scan, "A.8.8 A.8.28", "CC7.1 CC8.1", "/security/registers?tab=reviews"),
]
KEYS = [c[0] for c in CHECKS]


def chains(db: Session) -> dict:
    """The audit chain from the last full check, the snapshot chain (small) checked now."""
    return {"audit_chain": cached_audit(db), "snap_chain": verify_snapshots(db)}


def _context(db: Session, chain: dict | None = None) -> dict:
    from app.services import access_review as ar
    from app.services import login_security, monitoring
    admins = _admins(db)
    return {"admins": admins, "ways": ar.two_step_map(db), "signed": ar.last_sign_ins(db),
            "policy": login_security.policy(db), "backup": monitoring.backup_state(db),
            "pitr": monitoring.pitr_state(db),
            "full_hr": [e for e in admins if ar.is_full_group_hr(db, e)], **(chain or chains(db))}


def run_checks(db: Session, chain: dict | None = None) -> list[dict]:
    ctx = _context(db, chain)
    out = []
    for key, area, title, fn, iso, soc2, link in CHECKS:
        try:
            r = fn(db, ctx)
        except Exception as e:  # noqa: BLE001
            r = _r("warn", "Could not check", type(e).__name__)
        out.append({"key": key, "area": area, "area_label": AREAS[area], "title": title, "iso": iso, "soc2": soc2,
                    "link": link, **r})
    return out


def _counts(results: list[dict]) -> dict:
    c = {s: 0 for s in STATUSES}
    for r in results:
        c[r["status"]] += 1
    return c


# ─────────────────────────────────────────────────────────────── the daily record

def snapshot(db: Session, day: date | None = None, results: list[dict] | None = None) -> ControlSnapshot:
    day = day or _now().date()
    have = _q(db, ControlSnapshot).filter(ControlSnapshot.day == day).first()
    if have is not None:
        return have
    results = results if results is not None else run_checks(db)
    slim = [{"key": r["key"], "status": r["status"], "value": r["value"]} for r in results]
    last = _q(db, ControlSnapshot).order_by(ControlSnapshot.day.desc()).first()
    prev = last.hash if last is not None else GENESIS
    c = _counts(results)
    s = ControlSnapshot(day=day, results=slim, passed=c["pass"], failed=c["fail"], warned=c["warn"], manual=c["manual"],
                        prev_hash=prev, hash=_h(prev, {"day": day.isoformat(), "results": slim}))
    db.add(s)
    db.commit()
    return s


def trim(db: Session, today: date | None = None) -> int:
    """Keep 13 months; the oldest kept row's prev_hash is the anchor of the chain."""
    cut = (today or _now().date()) - timedelta(days=KEEP_DAYS)
    n = _q(db, ControlSnapshot).filter(ControlSnapshot.day < cut).delete(synchronize_session=False)
    db.commit()
    return n


def done_today(db: Session) -> bool:
    return _q(db, ControlSnapshot).filter(ControlSnapshot.day == _now().date()).first() is not None


def _mail_seals(db: Session, sealed: int, chain: dict | None = None) -> None:
    """§66 phase 6: the new day seals to IT_ALERT_EMAIL, so a copy lives outside the database. §78 H: with the
    row chain's head."""
    from app.services import monitoring
    rows = _q(db, AuditDigest).order_by(AuditDigest.day.desc()).limit(min(sealed, 7)).all()
    if not rows:
        return
    lines = "".join(f"<li>{d.day.isoformat()}: {d.rows} rows, seal <code>{d.digest}</code></li>" for d in reversed(rows))
    h = (chain or {}).get("head")
    head = (f"<p>Audit row chain head: row {h['id']} ({h['at']}), hash <code>{h['hash']}</code>. Check since the last "
            f"one: {'intact' if chain.get('ok') else 'NOT intact, see Security Controls'}.</p>") if h else ""
    monitoring._email(f"[HRMS] Audit log seal for {rows[0].day.isoformat()}",
                      f"<p>The audit log's daily seals (keep this e-mail: it proves the rows were not changed "
                      f"later).</p><ul>{lines}</ul>{head}")


def _chain_check(db: Session) -> dict | None:
    """§78 H: the row hash chain since the last check; an alert when it is not intact."""
    from app.services import audit_chain, monitoring
    try:
        chain = audit_chain.check(db)
    except Exception:  # noqa: BLE001  (a failed check must not stop the nightly record)
        db.rollback()
        return None
    if not chain["ok"] and chain["bad"]:
        b = chain["bad"]
        monitoring.alert(db, "Audit hash chain broken" if b["reason"] != "unchained" else "Audit row not chained",
                         f"Audit row {b['id']} ({b['action']}, {b['at']}): {b['text']}. See Security Controls.")
    return chain


def nightly(db: Session) -> dict:
    sealed = digest_days(db)
    chain = _chain_check(db)
    if sealed:
        try:
            _mail_seals(db, sealed, chain)
        except Exception:  # noqa: BLE001  (e-mail must not stop the nightly record)
            pass
    snap = snapshot(db)
    trimmed = trim(db)
    a, s = verify_audit(db), verify_snapshots(db)
    if not (a["intact"] and s["intact"]):
        from app.services import monitoring
        what = "the audit log" if not a["intact"] else "the daily controls record"
        day = a["broken_day"] or s["broken_day"]
        monitoring.alert(db, "Security record changed", f"The tamper check of {what} failed on {day}: "
                         "someone changed or deleted old rows. Check the database access log.")
    try:
        from app.services import vault
        vault.resign_due(db)
    except Exception:  # noqa: BLE001
        pass
    return {"sealed_days": sealed, "snapshot": snap.day.isoformat(), "trimmed": trimmed, "audit_intact": a["intact"],
            "snapshots_intact": s["intact"], "chain_intact": chain["ok"] if chain else None}


# ─────────────────────────────────────────────────────────────── the page

def view(db: Session, user: Employee) -> dict:
    ensure_view(db, user)
    chain = chains(db)
    results = run_checks(db, chain)
    hist = (_q(db, ControlSnapshot).order_by(ControlSnapshot.day.desc()).limit(90).all())
    for r in results:
        if r.get("attest"):
            a = attestation(db, r["attest"])
            r["attested"] = {"at": _iso(a.confirmed_at), "until": _iso(a.valid_until), "note": a.note} if a else None
    return {"checks": results, "counts": _counts(results), "areas": AREAS, "can_edit": can_edit(db, user),
            "audit_chain": chain["audit_chain"], "snapshot_chain": chain["snap_chain"],
            "history": [{"day": s.day.isoformat(), "pass": s.passed, "fail": s.failed, "warn": s.warned,
                         "manual": s.manual} for s in reversed(hist)],
            "attest": {k: v[0] for k, v in ATTEST.items()}}


def export_rows(db: Session, start: date, end: date) -> list[list]:
    """The daily record for the evidence pack / an auditor: one row per day per check."""
    rows = []
    for s in (_q(db, ControlSnapshot).filter(ControlSnapshot.day >= start, ControlSnapshot.day <= end)
              .order_by(ControlSnapshot.day)):
        for r in s.results:
            rows.append([s.day.isoformat(), r["key"], r["status"], r["value"], s.hash])
    return rows
