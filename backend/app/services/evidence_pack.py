"""
Roadmap 34 K: the "Evidence pack" for a SOC 2 / ISO 27001 auditor. One ZIP, Group HR only, audit-logged.

  build(db, user, start, end)  -> (spooled file, size, names)

What goes in: people and roles, two-step sign-in, HR / system-root accounts with their last sign-in, the access
reviews, the audit log and security events of the period, sign-ins, backups and restore checks (what the backup
container recorded), the encryption status, the password / session policy, retention settings and runs, API keys,
SSO providers and the breach log. Never a secret: no password hashes, two-step secrets, keys, tokens or sealed
values; audit details go through scrub() as well.
"""
import csv
import hashlib
import io
import json
import re
import tempfile
import zipfile
from datetime import date, datetime, time, timedelta

from sqlalchemy.orm import Session

from app.core.config import settings
from app.services.hr_access_roles import label_of as _hr_access_label   # 28 K: a custom role's name
from app.models.audit_log import AuditLog
from app.models.employee import Employee
from app.services import access_review as ar
from app.services.excel import csv_safe

MAX_DAYS = 400
MAX_ROWS = 200_000
_SECRET_KEY_NAME = re.compile(r"(?i)(password|passwd|secret|token|api_?key|_key$|^key_|private|hash|otp|recovery|"
                              r"credential|cookie|authorization|bearer|signature|pin$)")
_SECRET_VALUE = re.compile(r"^(\$2[aby]\$|gAAAAA|enc1:|-----BEGIN|eyJ[A-Za-z0-9_-]{10,}\.)")
SECRET_ATTRS = ("hashed_password", "mfa_secret", "mfa_pending_secret", "code_hash", "key_hash", "token_hash",
                "client_secret_enc", "secret_enc", "key_sealed")

README = """Evidence pack from the HRMS, for a SOC 2 / ISO 27001 auditor
Period: {start} to {end} (UTC days). Made {made} UTC by {who}.

people_and_roles.csv       every account: role, HR access, entity scope, active, two-step, last sign-in
two_step.csv               who has two-step sign-in (and which way: app / code); who must have it
admin_accounts.csv         HR accounts and the system root(s): access, two-step, last sign-in, lock state
access_reviews.csv         the access reviews: who confirmed or removed whose access, and when
access_review_<id>.json    each signed review's result, with its SHA-256 (check it with the HRMS)
audit_log.csv              the audit log of the period (details with secrets masked; a restricted case's details
                           only for the HR named on it); prev_hash and row_hash: each row chained to the one before
security_events.csv        failed / denied actions of the period
sign_ins.csv               sign-in attempts of the period (ok or not, way, device, unusual)
backups.json               the backup container's last run, last good backup and last restore check (roadmap 31)
encryption.json            what is encrypted and whether the keys are set (never the keys)
password_session_policy.json  password rules, two-step, lockout, session lengths, sign-in limits, SSO / SCIM
retention.json             retention settings, legal holds in force; retention_runs.csv the daily runs
api_keys.csv               API keys (name, prefix, scopes, used, revoked; never the key)
sso_providers.csv          single sign-on set-up (never the client secret)
incidents.csv              the incident log: personal-data breaches and security incidents (counts, dates; no names)
controls_daily.csv         the daily record of every security check, with each day's chain hash (tamper evident)
audit_digests.csv          one SHA-256 per day over that day's audit-log rows, chained day to day
controls_now.json          today's checks, whether both chains are unchanged, and the audit row chain's check
register_*.csv             vendors, risks, corrective actions, audits and reviews
manifest.json              SHA-256 of every file here

What this pack does not cover (the company's own records): background checks, physical security, the server,
network and backup disks outside the app (some are confirmed by hand in the controls). See docs/compliance/GAP_LIST.md.
"""


def scrub(value):
    """A copy with secret-looking keys and values masked."""
    if isinstance(value, dict):
        return {k: ("***" if _SECRET_KEY_NAME.search(str(k)) else scrub(v)) for k, v in value.items()}
    if isinstance(value, list):
        return [scrub(v) for v in value]
    if isinstance(value, str) and _SECRET_VALUE.match(value):
        return "***"
    return value


def _iso(d) -> str:
    return d.isoformat(sep=" ", timespec="seconds") if isinstance(d, datetime) else (d.isoformat() if d else "")


def _csv(headers: list[str], rows) -> bytes:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(headers)
    for r in rows:
        w.writerow([csv_safe(v) for v in r])
    return ("﻿" + buf.getvalue()).encode("utf-8")


def _json(data) -> bytes:
    return json.dumps(data, indent=2, default=str, ensure_ascii=False).encode("utf-8")


def _q(db: Session, model):
    return db.query(model).execution_options(skip_scope=True)


# ─────────────────────────────────────────────────────────────── the parts

def people_and_roles(db: Session) -> bytes:
    people = _q(db, Employee).order_by(Employee.name).all()
    signed = ar.last_sign_ins(db)
    ways = ar.two_step_map(db)
    scopes = ar.hr_scope_labels(db)
    names = {e.id: e.name for e in people}
    rows = [[e.id, e.employee_code or "", e.name, e.email, e.role, (_hr_access_label(e) or "") if
             e.role == "admin" else "", (scopes.get(e.id, "Group HR") if e.role == "admin" else ""),
             "yes" if e.is_active else "no", e.department or "", names.get(e.reporting_manager_id, ""),
             "/".join(ways.get(e.id, [])) or "off", _iso(signed.get(e.id)),
             "yes" if e.must_change_password else "no"] for e in people]
    return _csv(["id", "employee_code", "name", "email", "role", "hr_access", "hr_scope", "active", "department",
                 "manager", "two_step", "last_sign_in_utc", "must_change_password"], rows)


def two_step(db: Session) -> bytes:
    from app.services import login_security
    ways = ar.two_step_map(db)
    rows = []
    for e in _q(db, Employee).filter(Employee.is_active == True).order_by(Employee.name):  # noqa: E712
        need = login_security.requirement(db, e) if e.role == "admin" else {"required": False, "due": None}
        rows.append([e.id, e.name, e.email, e.role, "/".join(ways.get(e.id, [])) or "off",
                     "yes" if need["required"] else "no", _iso(need.get("due")),
                     "yes" if (not need["required"] or e.id in ways) else "NO"])
    return _csv(["id", "name", "email", "role", "two_step", "required_by_policy", "grace_until_utc", "meets_policy"], rows)


def admin_accounts(db: Session) -> bytes:
    from app.models.security import AccountSecurity
    from app.models.system_user import SystemUser
    signed = ar.last_sign_ins(db)
    ways = ar.two_step_map(db)
    scopes = ar.hr_scope_labels(db)
    sec = {r.employee_id: r for r in _q(db, AccountSecurity)}
    rows = []
    for e in _q(db, Employee).filter(Employee.role == "admin").order_by(Employee.name):
        s = sec.get(e.id)
        rows.append(["HR", e.id, e.name, e.email, _hr_access_label(e) or "", scopes.get(e.id, "Group HR"),
                     "yes" if e.is_active else "no", "/".join(ways.get(e.id, [])) or "off", _iso(signed.get(e.id)),
                     _iso(s.locked_until) if s else "", _iso(s.password_changed_at) if s else ""])
    for u in _q(db, SystemUser).order_by(SystemUser.name):
        rows.append(["System root", u.id, u.name, u.email, "every company", "all", "yes" if u.is_active else "no",
                     "app" if u.mfa_secret else "email code", _iso(u.last_login_at), _iso(u.locked_until), ""])
    return _csv(["kind", "id", "name", "email", "access", "scope", "active", "two_step", "last_sign_in_utc",
                 "locked_until_utc", "password_changed_utc"], rows)


def access_reviews(db: Session) -> tuple[bytes, dict[str, bytes]]:
    from app.models.access_review import AccessReview, AccessReviewItem
    reviews = _q(db, AccessReview).order_by(AccessReview.id).all()
    items = _q(db, AccessReviewItem).order_by(AccessReviewItem.review_id, AccessReviewItem.id).all()
    names = ar._names(db, [r.started_by for r in reviews] + [r.closed_by for r in reviews]
                      + [i.decided_by for i in items] + [i.reviewer_id for i in items])
    nm = lambda i: names[i].name if i in names else ""  # noqa: E731
    by_id = {r.id: r for r in reviews}
    rows = [[i.review_id, by_id[i.review_id].name, by_id[i.review_id].status, i.name, i.email or "", i.role,
             i.hr_role or "", "HR" if i.reviewer_kind == "hr" else nm(i.reviewer_id), i.decision or "not decided",
             i.change or "", i.note or "", nm(i.decided_by), _iso(i.decided_at), _iso(i.applied_at),
             nm(by_id[i.review_id].closed_by) if by_id[i.review_id].status == "closed" else "",
             _iso(by_id[i.review_id].closed_at) if by_id[i.review_id].status == "closed" else "",
             by_id[i.review_id].result_sha256 or ""] for i in items]
    signed = {f"access_review_{r.id}.json": _json({"sha256": r.result_sha256, "intact": ar.verify(r)["intact"],
                                                   "result": r.result})
              for r in reviews if r.status == "closed" and r.result}
    return _csv(["review_id", "review", "review_status", "name", "email", "role", "hr_role", "confirmed_by",
                 "decision", "change", "note", "decided_by", "decided_at_utc", "applied_at_utc", "signed_by",
                 "signed_at_utc", "result_sha256"], rows), signed


def _audit_rows(db: Session, start: datetime, end: datetime, failures_only: bool, hidden=frozenset()):
    """`hidden`: (resource type, id) of restricted cases the pack's maker is not named on: details masked (§78 C)."""
    from app.services.case_access import MASKED
    q = _q(db, AuditLog).filter(AuditLog.timestamp >= start, AuditLog.timestamp < end)
    if failures_only:
        q = q.filter(AuditLog.status == "failure")
    names = {e.id: e.name for e in _q(db, Employee).with_entities(Employee.id, Employee.name)}
    for a in q.order_by(AuditLog.timestamp, AuditLog.id).limit(MAX_ROWS).yield_per(2000):
        details = MASKED if (a.resource_type, a.resource_id) in hidden else scrub(a.details or {})
        yield [a.id, _iso(a.timestamp), a.action, a.status, names.get(a.performed_by, "" if a.performed_by is None
                                                                       else a.performed_by),
               a.system_user_id or "", a.resource_type or "", a.resource_id or "", a.ip_address or "",
               json.dumps(details, default=str, ensure_ascii=False), a.prev_hash or "", a.row_hash or ""]


AUDIT_HEADERS = ["id", "at_utc", "action", "status", "by", "system_root_id", "resource_type", "resource_id", "ip",
                 "details", "prev_hash", "row_hash"]


def sign_ins(db: Session, start: datetime, end: datetime) -> bytes:
    from app.models.security import LoginEvent
    names = {e.id: e.name for e in _q(db, Employee).with_entities(Employee.id, Employee.name)}
    q = (_q(db, LoginEvent).filter(LoginEvent.at >= start, LoginEvent.at < end)
         .order_by(LoginEvent.at).limit(MAX_ROWS))
    return _csv(["at_utc", "person", "login_id", "ok", "reason", "way", "ip", "device", "country", "unusual"],
                ([_iso(r.at), names.get(r.employee_id, ""), r.login_id or "", "yes" if r.ok else "no", r.reason or "",
                  r.method or "", r.ip_address or "", r.device or "", r.country or "", "yes" if r.unusual else ""]
                 for r in q))


def backups(db: Session) -> bytes:
    from app.services import monitoring
    b = monitoring.backup_state(db)
    alerts = [[_iso(a.timestamp), a.action, json.dumps(scrub(a.details or {}), default=str)]
              for a in _q(db, AuditLog).filter(AuditLog.action.ilike("%backup%")).order_by(AuditLog.timestamp.desc())
              .limit(200)]
    return _json({"note": "Recorded by the backup container (roadmap 31) in the HRMS database. Backups made by other "
                          "tools outside the app are not seen here.",
                  "status": b, "stale_after_hours": int(monitoring.BACKUP_STALE_AFTER.total_seconds() // 3600),
                  "restore_check_due_days": monitoring.RESTORE_CHECK_DUE.days, "backup_audit_rows": alerts})


def encryption(db: Session) -> bytes:
    from app.core.config import MIN_SECRET_KEY_LENGTH, WEAK_SECRET_KEYS
    from app.services import monitoring
    key = settings.SECRET_KEY or ""
    files_key = (getattr(settings, "FILES_KEY", "") or "").strip()
    old = [k for k in (getattr(settings, "FILES_KEY_OLD", "") or "").split(",") if k.strip()]
    b = monitoring.backup_state(db)
    return _json({
        "stored_files": {"cipher": "AES-256-GCM (services/filestore.py)", "files_key_set": bool(files_key),
                         "key_source": "FILES_KEY" if files_key else "derived from SECRET_KEY (set FILES_KEY)",
                         "old_keys_still_read": len(old)},
        "sensitive_columns": {"cipher": "AES-256-SIV / AES-256-GCM (core/fieldcrypt.py)",
                              "what": "bank account numbers, IBANs, ID numbers, pre-boarding answers"},
        "small_secrets": {"cipher": "Fernet, key from SECRET_KEY (services/secretbox.py)",
                          "what": "camera addresses, face-server and webhook secrets, SSO client secrets, "
                                  "two-step secrets, messaging tokens, the company seal's key"},
        "passwords": "bcrypt hashes; refresh tokens, API keys and recovery codes stored as SHA-256",
        "secret_key_strong": len(key) >= MIN_SECRET_KEY_LENGTH and key.strip().lower() not in WEAK_SECRET_KEYS,
        "backups": {"encrypted": "unencrypted" not in (b.get("warnings") or []) and b.get("status") != "not_set_up",
                    "status": b.get("status"), "cipher": "gpg AES-256 with BACKUP_KEY (deploy/backup)"},
        "in_transit": "HTTPS at nginx (TLS_MODE files) or at the company's proxy (TLS_MODE proxy); HSTS. "
                      "Set on the server, not visible to the app.",
        "database_disk": "the company's server / disk encryption: not visible to the app",
    })


def policy(db: Session) -> bytes:
    from app.models.sso import SsoProvider
    from app.services import login_security
    pol = login_security.policy(db)
    return _json({
        "password": {"min_length": login_security.MIN_LENGTH, "max_length": 128,
                     "common_passwords_refused": True, "expiry_days": pol["password_expiry_days"] or "never",
                     "hashing": "bcrypt"},
        "two_step": {"required_for_hr": pol["mfa_required_for_hr"], "grace_days": pol["mfa_grace_days"],
                     "hr_must_use_app": pol["hr_must_use_app"], "ways": ["authenticator app (TOTP)", "code by email/phone"],
                     "remember_device_days": 30, "recovery_codes": 10,
                     "required_for": pol["mfa_required_for"]},                    # §77: hr / hr_managers / everyone
        "lockout": {"attempts": pol["lockout_attempts"], "minutes": pol["lockout_minutes"]},
        "sessions": {"access_token_minutes": settings.ACCESS_TOKEN_EXPIRE_MINUTES,
                     "refresh_token_days": settings.REFRESH_TOKEN_EXPIRE_DAYS,
                     "sign_out_ends_session_at_once": True, "hr_can_sign_out_everywhere": True},
        "rate_limits": {"enabled": settings.RATE_LIMIT_ENABLED, "login": settings.LOGIN_RATE_LIMIT,
                        "refresh": settings.REFRESH_RATE_LIMIT, "register": settings.REGISTER_RATE_LIMIT,
                        "shared_store": bool(settings.RATE_LIMIT_STORAGE_URI)},
        "sign_in_email_domains": pol.get("allowed_domains") or "any",
        "portal_mode": "HR only" if settings.hr_only else "all roles",
        "self_sign_up": settings.ALLOW_SIGNUP,
        "sso_providers_active": _q(db, SsoProvider).filter(SsoProvider.is_active == True).count(),  # noqa: E712
        "unusual_sign_in_alert": "a device or country not seen in 90 days",
    })


def retention(db: Session, start: datetime, end: datetime) -> tuple[bytes, bytes]:
    from app.models.privacy import LegalHold
    from app.services import retention as ret
    cfg = ret.settings_of(db)
    holds = _q(db, LegalHold).filter(LegalHold.active == True).count()  # noqa: E712
    runs = (_q(db, AuditLog).filter(AuditLog.action == "retention_run", AuditLog.timestamp >= start,
                                    AuditLog.timestamp < end).order_by(AuditLog.timestamp))
    return (_json({"settings": cfg, "labels": ret.LABELS, "legal_holds_in_force": holds,
                   "runs_in_period": runs.count()}),
            _csv(["at_utc", "status", "counts"],
                 ([_iso(a.timestamp), a.status, json.dumps(scrub(a.details or {}), default=str)] for a in runs)))


def api_keys(db: Session) -> bytes:
    from app.models.integrations import ApiKey
    names = {e.id: e.name for e in _q(db, Employee).with_entities(Employee.id, Employee.name)}
    return _csv(["name", "prefix", "scopes", "created_by", "created_utc", "last_used_utc", "revoked_utc"],
                ([k.name, k.prefix, " ".join(k.scopes or []), names.get(k.created_by, ""), _iso(k.created_at),
                  _iso(k.last_used_at), _iso(k.revoked_at)] for k in _q(db, ApiKey).order_by(ApiKey.id)))


def sso_providers(db: Session) -> bytes:
    from app.models.sso import SsoProvider
    return _csv(["name", "kind", "issuer", "allowed_domains", "password_off", "active", "last_test_utc", "last_test_ok"],
                ([p.name, p.kind, p.issuer, " ".join(p.allowed_domains or []), "yes" if p.password_off else "no",
                  "yes" if p.is_active else "no", _iso(p.last_test_at),
                  "" if p.last_test_ok is None else ("yes" if p.last_test_ok else "no")]
                 for p in _q(db, SsoProvider).order_by(SsoProvider.id)))


def incidents(db: Session) -> bytes:
    from app.models.privacy import DataBreach
    return _csv(["id", "found_utc", "title", "kind", "severity", "data_affected", "people", "board_told_utc",
                 "people_told_utc", "status"],
                ([b.id, _iso(b.found_at), b.title, b.kind or "privacy", b.severity, " ".join(b.data_affected or []), b.people_count,
                  _iso(b.reported_to_board_at), _iso(b.people_told_at), b.status]
                 for b in _q(db, DataBreach).order_by(DataBreach.found_at)))


def security_controls(db: Session, start: date, end: date) -> dict[str, bytes]:
    """35 B: the daily controls record, the audit-log day digests, today's checks and both tamper checks."""
    from app.models.security_controls import AuditDigest
    from app.services import audit_chain, controls, sec_registers
    out = {"controls_daily.csv": _csv(["day", "check", "status", "value", "day_hash"], controls.export_rows(db, start, end)),
           "audit_digests.csv": _csv(["day", "rows", "last_id", "prev", "digest"],
                                     ([d.day.isoformat(), d.rows, d.last_id, d.prev, d.digest] for d in
                                      _q(db, AuditDigest).filter(AuditDigest.day >= start, AuditDigest.day <= end)
                                      .order_by(AuditDigest.day))),
           "controls_now.json": _json({"checks": controls.run_checks(db), "audit_chain": controls.quick_verify_audit(db),
                                       "snapshot_chain": controls.verify_snapshots(db),
                                       "audit_row_chain": audit_chain.check(db)})}
    for kind in ("vendors", "risks", "actions", "reviews"):
        M = sec_registers.MODELS[kind]
        rows = [sec_registers.view(db, kind, r, {}) for r in _q(db, M).order_by(M.id)]
        cols = list(rows[0]) if rows else ["id"]
        out[f"register_{kind}.csv"] = _csv(cols, ([r.get(c) for c in cols] for r in rows))
    return out


# ─────────────────────────────────────────────────────────────── the ZIP

def period(start: date | None, end: date | None) -> tuple[date, date]:
    from fastapi import HTTPException
    end = end or date.today()
    start = start or end - timedelta(days=90)
    if start > end:
        raise HTTPException(422, "The start is after the end")
    if (end - start).days > MAX_DAYS:
        raise HTTPException(422, f"At most {MAX_DAYS} days in one pack")
    return start, end


def build(db: Session, user: Employee, start: date, end: date):
    """The ZIP in a spooled temporary file, its size and the file names."""
    t0, t1 = datetime.combine(start, time.min), datetime.combine(end + timedelta(days=1), time.min)
    from app.services import case_access
    hidden = case_access.hidden_refs(db, user)
    reviews_csv, signed = access_reviews(db)
    ret_json, ret_runs = retention(db, t0, t1)
    parts: dict[str, bytes] = {
        "README.txt": README.format(start=start, end=end, made=f"{datetime.utcnow():%Y-%m-%d %H:%M}",
                                    who=f"{user.name} <{user.email}>").encode("utf-8"),
        "people_and_roles.csv": people_and_roles(db),
        "two_step.csv": two_step(db),
        "admin_accounts.csv": admin_accounts(db),
        "access_reviews.csv": reviews_csv, **signed,
        "audit_log.csv": _csv(AUDIT_HEADERS, _audit_rows(db, t0, t1, False, hidden)),
        "security_events.csv": _csv(AUDIT_HEADERS, _audit_rows(db, t0, t1, True, hidden)),
        "sign_ins.csv": sign_ins(db, t0, t1),
        "backups.json": backups(db),
        "encryption.json": encryption(db),
        "password_session_policy.json": policy(db),
        "retention.json": ret_json,
        "retention_runs.csv": ret_runs,
        "api_keys.csv": api_keys(db),
        "sso_providers.csv": sso_providers(db),
        "incidents.csv": incidents(db),
    }
    try:
        parts.update(security_controls(db, start, end))
    except Exception:  # noqa: BLE001
        parts["security_controls_error.txt"] = b"The security controls record could not be added."
    parts["manifest.json"] = _json({"period": [start.isoformat(), end.isoformat()], "made_by": user.email,
                                    "made_at_utc": datetime.utcnow().isoformat(timespec="seconds"),
                                    "files": {n: hashlib.sha256(b).hexdigest() for n, b in parts.items()}})
    out = tempfile.SpooledTemporaryFile(max_size=16 * 1024 * 1024)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for name, body in parts.items():
            z.writestr(f"evidence/{name}", body)
    size = out.tell()
    out.seek(0)
    return out, size, list(parts)
