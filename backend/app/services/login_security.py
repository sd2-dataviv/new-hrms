"""Phase 17 A: the rules around signing in.

- Policy (HR changes it on Sign-in security; stored in app_settings "signin_security"):
  MFA required for HR-type accounts (role admin, every HR sub-role) after a grace
  period, lock after N wrong tries for M minutes, an optional password expiry.
- Password rules for NEW passwords: at least 10 characters and not a commonly
  leaked one. Existing passwords keep working at sign-in.
- Lockout: 5 wrong passwords or codes in a row (within the lock window) lock the
  account for 15 minutes; the person and HR are told.
- Sign-in history (login_events) and the unusual sign-in alert: a device (browser +
  system) or a country not seen in the person's sign-ins of the last 90 days.
"""
import json
import math
import re
from datetime import datetime, timedelta

from fastapi import HTTPException, Request
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.app_setting import AppSetting
from app.models.employee import Employee
from app.models.security import AccountSecurity, LoginEvent

POLICY_KEY = "signin_security"
MIN_LENGTH = 10
HISTORY_DAYS = 90
HISTORY_SHOWN = 20


def _now() -> datetime:
    return datetime.utcnow()


def _err(field: str, msg: str) -> HTTPException:
    return HTTPException(422, [{"loc": ["body", field], "msg": msg, "type": "value_error"}])


def not_own_password(user, fields: dict[str, str | None]) -> None:
    """A key / token / gateway password typed on a settings page must not be the signed-in person's own
    sign-in password. Browsers fill the saved sign-in password into password-type fields (2026-11-21:
    the face model's API key became an HR Head's password, so the model refused every call). 422 names
    the field; nothing is saved. `fields`: {label: value}; empty values are skipped."""
    from app.core.security import verify_password
    hashed = getattr(user, "hashed_password", None)
    if not hashed:
        return
    for label, value in fields.items():
        if not value or len(value) > 256:
            continue
        try:
            same = verify_password(value.strip(), hashed)
        except Exception:                   # noqa: BLE001  not a password hash (an SSO-only account): can't match
            same = False
        if same:
            raise HTTPException(422, f"That is your own sign-in password, not the {label}. Your browser may have "
                                     f"filled it in: clear the field, then type or paste the {label} itself.")


# ─────────────────────────────────────────────────────────────── policy

MFA_LEVELS = ("none", "hr", "hr_managers", "everyone")      # §77: who needs two-step sign-in after a password


def _defaults() -> dict:
    return {"mfa_required_for_hr": bool(settings.MFA_REQUIRED_FOR_HR),
            "mfa_required_for": "hr" if settings.MFA_REQUIRED_FOR_HR else "none",
            "mfa_grace_days": int(settings.MFA_GRACE_DAYS),
            "lockout_attempts": 5, "lockout_minutes": 15,
            "password_expiry_days": 0,          # 0 = passwords never expire
            # roadmap 18: HR must use the authenticator app (else either method meets the rule);
            # sign-in by email and registration only for these email domains (empty = any)
            "hr_must_use_app": False, "allowed_domains": []}


LIMITS = {"mfa_grace_days": (0, 90), "lockout_attempts": (3, 20), "lockout_minutes": (1, 1440),
          "password_expiry_days": (0, 730)}


def policy(db: Session) -> dict:
    out = _defaults()
    row = db.get(AppSetting, POLICY_KEY)
    try:
        saved = json.loads(row.value) if row and row.value else {}
    except ValueError:
        saved = {}
    for k, v in (saved or {}).items():
        if k in out:
            out[k] = v
    if "mfa_required_for" not in (saved or {}) or out["mfa_required_for"] not in MFA_LEVELS:   # saved before §77
        out["mfa_required_for"] = "hr" if out["mfa_required_for_hr"] else "none"
    return out


def mfa_covers(pol: dict, emp: Employee) -> bool:
    """§77: whether the two-step rule covers this person's role (HR only, HR and managers, or everyone)."""
    level = pol.get("mfa_required_for") or ("hr" if pol.get("mfa_required_for_hr") else "none")
    return {"hr": emp.role == "admin", "hr_managers": emp.role in ("admin", "manager"),
            "everyone": True}.get(level, False)


def save_policy(db: Session, changes: dict) -> dict:
    cur = policy(db)
    for k, v in changes.items():
        if k not in cur or v is None:
            continue
        if k == "mfa_required_for":                          # §77: the old flag follows
            if v not in MFA_LEVELS:
                raise _err(k, "none, hr, hr_managers or everyone")
            cur[k], cur["mfa_required_for_hr"] = v, v != "none"
            continue
        if k == "mfa_required_for_hr" and "mfa_required_for" not in changes:   # an older client's on / off
            cur[k] = bool(v)
            cur["mfa_required_for"] = ("hr" if cur["mfa_required_for"] == "none" else cur["mfa_required_for"]) \
                if v else "none"
            continue
        if k in ("mfa_required_for_hr", "hr_must_use_app"):
            cur[k] = bool(v)
            continue
        if k == "allowed_domains":
            cur[k] = clean_domains(v)
            continue
        lo, hi = LIMITS[k]
        try:
            n = int(v)
        except (TypeError, ValueError):
            raise _err(k, "Give a whole number")
        if not lo <= n <= hi:
            raise _err(k, f"Between {lo} and {hi}")
        if k == "password_expiry_days" and 0 < n < 30:
            raise _err(k, "0 (never), or at least 30 days")
        cur[k] = n
    row = db.get(AppSetting, POLICY_KEY)
    if row is None:
        db.add(AppSetting(key=POLICY_KEY, value=json.dumps(cur)))
    else:
        row.value = json.dumps(cur)
    db.commit()
    return cur


# ─────────────────────────────────────────────────────────────── official email domains (roadmap 18 C)

_DOMAIN = re.compile(r"^(?=.{3,120}$)[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)+$")
MAX_DOMAINS = 20


def clean_domains(value) -> list[str]:
    """['dataviv.in', 'dataviv.ae']: lower case, no '@', no repeats. A comma / space separated text is fine."""
    if isinstance(value, str):
        value = re.split(r"[\s,;]+", value)
    out = []
    for d in value or []:
        d = str(d or "").strip().lower().lstrip("@").rstrip(".")
        if not d:
            continue
        if not _DOMAIN.match(d):
            raise _err("allowed_domains", f"Not a domain: {d}. Give it like dataviv.in")
        if d not in out:
            out.append(d)
    if len(out) > MAX_DOMAINS:
        raise _err("allowed_domains", f"At most {MAX_DOMAINS} domains")
    return out


def domain_of(email: str | None) -> str:
    return (email or "").strip().lower().rsplit("@", 1)[-1] if "@" in (email or "") else ""


def allowed_domains(db: Session) -> list[str]:
    try:
        return list(policy(db).get("allowed_domains") or [])
    except Exception:          # noqa: BLE001  an old database without the setting
        db.rollback()
        return []


def email_allowed(db: Session, email: str | None, domains: list[str] | None = None) -> bool:
    """An email on an allowed domain (or no domains set: any). The internal no-email address of a
    worker made by HR is always fine: they sign in with their employee code."""
    from app.models.employee import NO_EMAIL_DOMAIN
    domains = allowed_domains(db) if domains is None else domains
    if not domains:
        return True
    dom = domain_of(email)
    return dom == NO_EMAIL_DOMAIN or dom in domains


def tell_hr_outside_domain(db: Session, emp: Employee, what: str = "sign in") -> None:
    """HR hears (in the app, at most once a day per person) that someone with an email outside the
    allowed domains tried to sign in. Never raises."""
    try:
        from app.models.notification import Notification
        from app.services import notification_service
        title = f"Sign-in refused: {emp.name}"
        since = _now() - timedelta(days=1)
        if db.query(Notification.id).filter(Notification.title == title, Notification.created_at >= since).first():
            return
        for hr in _hr_ids(db, not_id=emp.id):
            notification_service.notify(
                db, hr, title,
                f"{emp.name} tried to {what} with {emp.email}, which is not on the allowed email domains. "
                "Change their email to a company one, or add the domain on Sign-in security.",
                category="security", link=f"/employees/{emp.id}", commit=False)
        db.commit()
    except Exception:          # noqa: BLE001
        db.rollback()


# ─────────────────────────────────────────────────────────────── passwords

# The most common leaked passwords that are 10 characters or longer (shorter ones
# fail the length rule anyway). Compared case-insensitively.
COMMON_PASSWORDS = frozenset("""
1234567890 0123456789 12345678910 123456789a a123456789 1234567890a 123456789q 1q2w3e4r5t
1q2w3e4r5t6y 1qaz2wsx3edc qwertyuiop qwerty1234 qwerty12345 qwerty123456 1234qwer!@ qwer1234!@
asdfghjkl1 zxcvbnm123 1234554321 1111111111 0000000000 9876543210 1122334455 1212121212
password12 password123 password1234 password@123 password@1234 passw0rd123 p@ssw0rd123 p@ssword123
password!1 iloveyou123 iloveyou12 princess123 sunshine123 football123 baseball123 superman123
batman1234 welcome123 welcome1234 letmein123 monkey1234 dragon1234 master1234 shadow1234
admin12345 admin@1234 administrator admin123456 adminadmin root123456 changeme123 changeme12
abc1234567 abcd123456 abcdefghij abcdef1234 aaaaaaaaaa qazwsxedcr india12345 india@1234
bharat1234 hindustan1 mumbai1234 delhi12345 dubai12345 dubai@1234 pakistan123 bismillah1
bismillah123 allahakbar 786786786 7867867860 krishna123 jaishriram jaishreeram omnamahshivay
ganesh1234 sairam1234 company123 company@123 employee123! hrms123456 hrmanager1 test123456
testtest12 trustno1234 starwars123 computer12 internet12 samsung123 nokia12345 whatever12
""".split())


def password_problem(password: str) -> str | None:
    """Why a new password is not allowed, or None."""
    pw = password or ""
    if len(pw) < MIN_LENGTH:
        return f"Password must be at least {MIN_LENGTH} characters"
    if len(pw) > 128:
        return "Password must be at most 128 characters"
    low = pw.lower()
    if low in COMMON_PASSWORDS or len(set(low)) <= 2:
        return "That password is too common. Choose one that is harder to guess."
    return None


def check_password(password: str) -> str:
    """For schema validators: raise ValueError with the reason."""
    problem = password_problem(password)
    if problem:
        raise ValueError(problem)
    return password


def password_changed(db: Session, emp: Employee) -> None:
    from app.services import mfa
    mfa.state(db, emp).password_changed_at = _now()


def password_expired(db: Session, emp: Employee) -> bool:
    """With an expiry on: the password is older than it allows. The clock starts at
    the first sign-in after the expiry was turned on (nobody is forced at once)."""
    days = int(policy(db).get("password_expiry_days") or 0)
    if days <= 0:
        return False
    from app.services import mfa
    st = mfa.state(db, emp)
    if st.password_changed_at is None:
        st.password_changed_at = _now()
        db.commit()
        return False
    return st.password_changed_at + timedelta(days=days) <= _now()


# ─────────────────────────────────────────────────────────────── MFA requirement

def _demo_exempt(emp: Employee) -> bool:
    """The public DEMO_MODE logins (their passwords are printed on the login page)
    are never forced into MFA: one visitor's phone would lock everyone else out."""
    if not settings.DEMO_MODE:
        return False
    from app.demo_data import DEMO_ACCOUNTS
    return (emp.email or "").lower() in {a["email"] for a in DEMO_ACCOUNTS}


def requirement(db: Session, emp: Employee, start: bool = False) -> dict:
    """{required, enforced, due, app_only}. The people the policy covers (§77: HR, HR and managers, or everyone)
    need MFA; it is enforced (set up during sign-in) once the grace period
    that started on their first sign-in under the rule is over. `start` records
    that start (at sign-in). Roadmap 18 A: either method meets the rule, unless the policy
    says HR must use the authenticator app (`app_only`)."""
    from app.services import mfa
    pol = policy(db)
    required = mfa_covers(pol, emp) and emp.is_active and not _demo_exempt(emp)     # §77: by role
    if not required:
        return {"required": False, "enforced": False, "due": None, "app_only": False}
    app_only = bool(pol.get("hr_must_use_app")) and emp.role == "admin"
    if mfa.has_app(db, emp) or (not app_only and mfa.has_code(db, emp)):
        return {"required": True, "enforced": True, "due": None, "app_only": app_only}
    st = mfa.state(db, emp, create=start)
    since = st.mfa_required_since if st else None
    if since is None and start:
        st.mfa_required_since = since = _now()
        db.commit()
    due = (since or _now()) + timedelta(days=int(pol["mfa_grace_days"]))
    return {"required": True, "enforced": _now() >= due, "due": due, "app_only": app_only}


def requirement_met(db: Session, emp: Employee, need: dict | None = None) -> bool:
    from app.services import mfa
    need = need or requirement(db, emp)
    if not need["required"]:
        return True
    return mfa.has_app(db, emp) or (not need.get("app_only") and mfa.has_code(db, emp))


# ─────────────────────────────────────────────────────────────── where from

def client_ip(request: Request | None) -> str | None:
    if request is None:
        return None
    # Stage 3: the address our proxy added (core/rate_limit.client_ip), not the first X-Forwarded-For
    # entry, which the caller writes: sign-in history and the "new sign-in" alert showed any IP an attacker chose
    from app.core.rate_limit import client_ip as proxied_ip
    ip = proxied_ip(request)
    return ip[:45] if ip else None


def country_of(request: Request | None) -> str | None:
    """The visitor's country when a proxy in front says it (Cloudflare's CF-IPCountry)."""
    if request is None:
        return None
    c = (request.headers.get("cf-ipcountry") or request.headers.get("x-country-code") or "").strip().upper()
    return c if re.fullmatch(r"[A-Z]{2}", c) and c not in ("XX", "T1") else None


def device_of(user_agent: str | None, client: str | None = None) -> str | None:
    """'Chrome on Android': the browser family and the system, nothing finer."""
    if client == "desktop-agent":
        return "Attendance agent"
    ua = user_agent or ""
    if not ua:
        return None
    if "Edg" in ua:
        browser = "Edge"
    elif "OPR/" in ua or "Opera" in ua:
        browser = "Opera"
    elif "SamsungBrowser" in ua:
        browser = "Samsung Internet"
    elif "Firefox/" in ua or "FxiOS" in ua:
        browser = "Firefox"
    elif "CriOS" in ua or "Chrome/" in ua or "Chromium" in ua:
        browser = "Chrome"
    elif "Safari/" in ua:
        browser = "Safari"
    elif "HeadlessChrome" in ua:
        browser = "Chrome"
    else:
        browser = (re.split(r"[/\s]", ua.strip(), maxsplit=1)[0] or "App")[:30]
    if "Windows" in ua:
        system = "Windows"
    elif "Android" in ua:
        system = "Android"
    elif "iPhone" in ua or "iPad" in ua or "iPod" in ua:
        system = "iOS"
    elif "CrOS" in ua:
        system = "ChromeOS"
    elif "Mac OS X" in ua or "Macintosh" in ua:
        system = "macOS"
    elif "Linux" in ua:
        system = "Linux"
    else:
        system = ""
    return f"{browser} on {system}"[:80] if system else browser[:80]


def where(request: Request | None) -> dict:
    return {"ip": client_ip(request),
            "device": device_of(request.headers.get("user-agent") if request else None,
                                request.headers.get("x-client") if request else None),
            "country": country_of(request)}


# ─────────────────────────────────────────────────────────────── history

def log_event(db: Session, emp: Employee | None, login_id: str | None, ok: bool, *, reason: str | None = None,
              method: str | None = None, request: Request | None = None, unusual: bool = False) -> LoginEvent:
    w = where(request)
    ev = LoginEvent(employee_id=emp.id if emp else None, login_id=(login_id or (emp.email if emp else None) or "")[:100] or None,
                    ok=ok, reason=reason, method=method, ip_address=w["ip"], device=w["device"],
                    country=w["country"], unusual=unusual, at=_now())
    db.add(ev)
    db.commit()
    return ev


def history(db: Session, employee_id: int, limit: int = HISTORY_SHOWN) -> list[dict]:
    rows = (db.query(LoginEvent).filter(LoginEvent.employee_id == employee_id)
            .order_by(LoginEvent.at.desc(), LoginEvent.id.desc()).limit(limit).all())
    return [{"id": r.id, "at": r.at.isoformat() if r.at else None, "ok": bool(r.ok), "reason": r.reason,
             "method": r.method, "ip": r.ip_address, "device": r.device, "country": r.country,
             "unusual": bool(r.unusual)} for r in rows]


def is_unusual(db: Session, emp: Employee, device: str | None, country: str | None) -> bool:
    """A device or country not among the person's successful sign-ins of the last 90
    days. The very first sign-in (no history) is not unusual."""
    since = _now() - timedelta(days=HISTORY_DAYS)
    seen = db.query(LoginEvent.device, LoginEvent.country).filter(
        LoginEvent.employee_id == emp.id, LoginEvent.ok == True, LoginEvent.at >= since).all()  # noqa: E712
    if not seen:
        return False
    devices = {d for d, _ in seen if d}
    countries = {c for _, c in seen if c}
    if device and devices and device not in devices:
        return True
    return bool(country and countries and country not in countries)


def _hr_ids(db: Session, not_id: int | None = None) -> list[int]:
    q = db.query(Employee.id).filter(Employee.role == "admin", Employee.is_active == True)  # noqa: E712
    return [i for (i,) in q.all() if i != not_id]


def _tell(db: Session, emp: Employee, title: str, text: str) -> None:
    """In the app, and on WhatsApp / SMS when the person opted in. Never raises."""
    from app.services import messaging, notification_service
    notification_service.notify(db, emp.id, title, text, category="security", link="/security", commit=True)
    try:
        messaging.notify_employee(db, emp, "hr_message", message=text)
    except Exception:
        db.rollback()


def on_success(db: Session, emp: Employee, request: Request | None, method: str | None) -> None:
    """A finished sign-in: the failed-try counter resets, the sign-in is recorded and,
    when it is from a new device or country, the person is told. Never raises."""
    try:
        st = db.get(AccountSecurity, emp.id)
        if st and (st.failed_count or st.locked_until):
            st.failed_count, st.locked_until = 0, None
            db.commit()
        w = where(request)
        unusual = is_unusual(db, emp, w["device"], w["country"])
        log_event(db, emp, emp.email or emp.employee_code, True, method=method or "sign_in",
                  request=request, unusual=unusual)
        if unusual:
            bits = [w["device"] or "a new device"]
            if w["country"]:
                bits.append(f"in {w['country']}")
            when = _now().strftime("%d %b %Y %H:%M UTC")
            _tell(db, emp, "New sign-in to your account",
                  f"Your account was signed in from {' '.join(bits)} on {when}. If this was not you, "
                  "change your password and ask HR to sign you out everywhere.")
    except Exception:
        db.rollback()


# ─────────────────────────────────────────────────────────────── lockout
# 2026-12-08 sweep: counted per account (or the login id typed, for no account) AND address, from
# login_events, so failures from one address never lock the person out elsewhere; a growing wait
# between tries; a wider net over every address (new addresses only) for a spread-out attack.
# AccountSecurity.locked_until: the latest lock on any address (HR's card); last_failed_at: the
# time failures count from (HR unlock, a new password).

BAD_LOGIN = "Invalid email or password. If you have not set a password yet, use Forgot Password."
FAIL_REASONS = ("wrong_password", "wrong_code", "invalid_credentials", "domain_not_allowed", "password_not_set",
                "locked_now")
WIDE_FACTOR = 4
DELAY_FROM = 3
DELAY_MAX = 60


def _who(q, emp: Employee | None, login_id: str | None):
    if emp is not None:
        return q.filter(LoginEvent.employee_id == emp.id)
    from sqlalchemy import func
    return q.filter(LoginEvent.employee_id.is_(None),
                    func.lower(LoginEvent.login_id) == (login_id or "")[:100].lower())


def _lock_state(db: Session, emp: Employee | None, login_id: str | None, ip: str | None) -> dict:
    """{locked: minutes or None, wait: seconds, count: failures from this address}."""
    from sqlalchemy import func
    pol = policy(db)
    now = _now()
    window = timedelta(minutes=int(pol["lockout_minutes"]))
    since = now - window
    st = db.get(AccountSecurity, emp.id) if emp is not None else None
    if st is not None and st.last_failed_at and st.last_failed_at > since:
        since = st.last_failed_at
    rows = (_who(db.query(LoginEvent.at, LoginEvent.reason, LoginEvent.ip_address), emp, login_id)
            .filter(LoginEvent.ok == False, LoginEvent.reason.in_(FAIL_REASONS), LoginEvent.at > since)  # noqa: E712
            .order_by(LoginEvent.at).all())
    ok_here = None
    if emp is not None:
        q = db.query(func.max(LoginEvent.at)).filter(LoginEvent.employee_id == emp.id, LoginEvent.ok == True)  # noqa: E712
        ok_here = (q.filter(LoginEvent.ip_address == ip) if ip else q.filter(LoginEvent.ip_address.is_(None))).scalar()
    here = [(at, r) for at, r, a in rows if a == ip and (ok_here is None or at > ok_here)]
    out = {"locked": None, "wait": 0, "count": len(here)}
    locks = [at for at, r in here if r == "locked_now"]
    if locks:
        out["locked"] = max(1, math.ceil((locks[-1] + window - now).total_seconds() / 60))
        return out
    wide = int(pol["lockout_attempts"]) * WIDE_FACTOR
    if len(rows) >= wide:
        known = emp is not None and ip is not None and db.query(LoginEvent.id).filter(
            LoginEvent.employee_id == emp.id, LoginEvent.ok == True, LoginEvent.ip_address == ip,  # noqa: E712
            LoginEvent.at >= now - timedelta(days=HISTORY_DAYS)).first() is not None
        if not known:
            out["locked"] = max(1, math.ceil((rows[-wide][0] + window - now).total_seconds() / 60))
            return out
    if len(here) >= DELAY_FROM:
        need = min(2 ** (len(here) - DELAY_FROM + 1), DELAY_MAX)
        out["wait"] = max(0, math.ceil(need - (now - here[-1][0]).total_seconds()))
    return out


def check_lock(db: Session, emp: Employee | None, request: Request | None,
               login_id: str | None = None) -> tuple[int | None, int]:
    """(lock minutes or None, seconds to wait before the next try) for this account and address."""
    s = _lock_state(db, emp, login_id, client_ip(request))
    return s["locked"], s["wait"]


def locked_minutes(db: Session, emp: Employee, request: Request | None = None,
                   login_id: str | None = None) -> int | None:
    """With a request: locked for its address. Without one (HR's view): locked on any address."""
    if request is not None:
        return check_lock(db, emp, request, login_id)[0]
    st = db.get(AccountSecurity, emp.id)
    if st and st.locked_until and st.locked_until > _now():
        return max(1, math.ceil((st.locked_until - _now()).total_seconds() / 60))
    return None


def locked_text(minutes: int) -> str:
    return (f"Too many wrong tries. This account is locked for {minutes} more minute{'s' if minutes != 1 else ''}. "
            "Try again later, or ask HR to unlock it.")


def wait_text(seconds: int) -> str:
    return f"Too many wrong tries. Wait {seconds} second{'s' if seconds != 1 else ''}, then try again."


def record_failure(db: Session, emp: Employee | None, request: Request | None, login_id: str | None,
                   reason: str, method: str = "password") -> int | None:
    """One wrong password or code (emp None: a login id with no account, counted the same way).
    Returns the lock minutes when this try locked the account on this address."""
    from app.services import mfa
    pol = policy(db)
    now = _now()
    n = _lock_state(db, emp, login_id, client_ip(request))["count"] + 1
    locked = int(pol["lockout_minutes"]) if n >= int(pol["lockout_attempts"]) else None
    log_event(db, emp, login_id, False, reason="locked_now" if locked else reason, method=method, request=request)
    if locked and emp is not None:
        st = mfa.state(db, emp)
        until = now + timedelta(minutes=locked)
        st.locked_until = max(st.locked_until, until) if st.locked_until and st.locked_until > now else until
        db.commit()
        w = where(request)
        _tell(db, emp, "Your account was locked",
              f"There were {pol['lockout_attempts']} wrong tries to sign in to your account, so it is locked for "
              f"{locked} minutes. If this was not you, change your password after you sign in.")
        from app.services import notification_service
        for hr in _hr_ids(db, not_id=emp.id):
            notification_service.notify(
                db, hr, f"Account locked: {emp.name}",
                f"{pol['lockout_attempts']} wrong sign-in tries ({w['device'] or 'unknown device'}, IP {w['ip'] or '?'}). "
                f"Locked for {locked} minutes.", category="security", link=f"/employees/{emp.id}", commit=False)
        db.commit()
    return locked


def unlock(db: Session, emp: Employee) -> None:
    """Every address unlocked: failures before now no longer count. The caller commits."""
    from app.services import mfa
    st = mfa.state(db, emp)
    st.failed_count, st.locked_until, st.last_failed_at = 0, None, _now()
