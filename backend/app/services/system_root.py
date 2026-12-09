"""Roadmap 20: the system root's sign-in and its token.

  login(db, email, password)       a right password -> a 2-step challenge: a 6-digit code to the
                                   root's email (or the authenticator app, when set up)
  verify(db, challenge, code)      -> a root access token (15 minutes; refreshed while in use,
                                   up to 8 hours from the sign-in)
  current(request, token)          the dependency for /api/system/*: a root token, an active root,
                                   from an allowed network (SYSTEM_ALLOW_IPS)
  ensure_first_root(db)            seed: the first root from SYSTEM_ROOT_EMAIL, invited by link

Root tokens are signed with a key derived from SECRET_KEY ("hrms-system:..."), never the key of
employee tokens, so neither kind can be used as the other. 5 wrong passwords or codes from one address
lock that address out for 15 minutes. The email code works 10 minutes, 5 tries, a new one after 60 s.
Signing out ends the root's sessions at once (sign_out).
Without email (a test stack) the code is printed in the backend log; never in production.
"""
from __future__ import annotations

import hashlib
import hmac
import ipaddress
import secrets
from datetime import datetime, timedelta

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
import jwt
from jwt import PyJWTError as JWTError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.core.security import verify_password
from app.models.system_user import SystemUser
from app.services import secretbox

TOKEN_MINUTES = 15
SESSION_HOURS = 8
CHALLENGE_MINUTES = 10
CODE_TTL = timedelta(minutes=10)
CODE_TRIES = 5
CODE_GAP = 60
LOCK_AFTER = 5
LOCK_FOR = timedelta(minutes=15)

bearer = HTTPBearer(auto_error=False)


def _now() -> datetime:
    return datetime.utcnow()


def _key(purpose: str) -> str:
    return hashlib.sha256(f"hrms-{purpose}:{settings.SECRET_KEY}".encode()).hexdigest()


def _code_hash(user: SystemUser, code: str) -> str:
    return hmac.new(_key("system-code").encode(), f"{user.id}:{code}".encode(), hashlib.sha256).hexdigest()


def mask_email(email: str) -> str:
    name, _, domain = email.partition("@")
    return f"{name[:2]}•••@{domain}"


def _err(code: int, text: str, headers: dict | None = None) -> HTTPException:
    return HTTPException(code, text, headers=headers)


# ─────────────────────────────────────────────────────────────── network allow-list

def allowed_networks() -> list:
    out = []
    for part in (getattr(settings, "SYSTEM_ALLOW_IPS", "") or "").replace(";", ",").split(","):
        part = part.strip()
        if part:
            try:
                out.append(ipaddress.ip_network(part, strict=False))
            except ValueError:
                print(f"[SYSTEM] SYSTEM_ALLOW_IPS: '{part}' is not an address or network; ignored")
    return out


def network_allowed(request: Request | None) -> bool:
    nets = allowed_networks()
    if not nets:
        return True
    from app.services.login_security import client_ip
    ip = client_ip(request) if request is not None else None
    try:
        addr = ipaddress.ip_address(ip) if ip else None
    except ValueError:
        addr = None
    return addr is not None and any(addr in n for n in nets)


def check_network(request: Request | None) -> None:
    if not network_allowed(request):
        raise _err(403, "The system console can't be opened from this network.")


# ─────────────────────────────────────────────────────────────── lock

def _fail_key(user: SystemUser | None, email: str) -> str:
    """The audit rows' resource_id a failure is counted under: the root, or the email typed (no root)."""
    return str(user.id) if user is not None else "email:" + hashlib.sha256(email.encode()).hexdigest()[:40]


def _locked(db: Session, user: SystemUser | None, email: str, request: Request | None) -> int | None:
    """2026-12-08 sweep: 5 wrong tries from one address lock THAT address out for 15 minutes, never the
    root elsewhere (counted from the audit log; a success from the address clears it). No root: the same."""
    from app.models.audit_log import AuditLog
    from app.services.login_security import client_ip
    ip = client_ip(request) if request is not None else None
    since = _now() - LOCK_FOR
    if user is not None and user.last_login_at and user.last_login_ip == ip and user.last_login_at > since:
        since = user.last_login_at
    q = db.query(AuditLog.timestamp).filter(AuditLog.action == "system_login_failed",
                                            AuditLog.resource_type == "system_user",
                                            AuditLog.resource_id == _fail_key(user, email), AuditLog.timestamp > since)
    q = q.filter(AuditLog.ip_address == ip) if ip else q.filter(AuditLog.ip_address.is_(None))
    times = sorted(t for (t,) in q.all())
    if len(times) < LOCK_AFTER:
        return None
    left = (times[-LOCK_AFTER] + LOCK_FOR - _now()).total_seconds()
    return max(1, int(left // 60) + 1) if left > 0 else None


def _signed_out_key(user_id: int) -> str:
    return f"system_signed_out:{user_id}"


def sign_out(db: Session, user: SystemUser) -> None:
    """2026-12-08 sweep: the root's sessions started before now end at once (current() checks the start)."""
    from app.models.app_setting import AppSetting
    row = db.get(AppSetting, _signed_out_key(user.id))
    if row is None:
        db.add(AppSetting(key=_signed_out_key(user.id), value=str(_now().timestamp())))
    else:
        row.value = str(_now().timestamp())
    db.commit()


def _signed_out(db: Session, user: SystemUser, start) -> bool:
    from app.models.app_setting import AppSetting
    row = db.get(AppSetting, _signed_out_key(user.id))
    try:
        return row is not None and start is not None and float(start) <= float(row.value or 0)
    except (TypeError, ValueError):
        return True


def _locked_error(minutes: int) -> HTTPException:
    return _err(423, f"Too many wrong tries. Try again in {minutes} minute{'s' if minutes != 1 else ''}.")


# ─────────────────────────────────────────────────────────────── the 2-step code by email

def has_app(user: SystemUser) -> bool:
    return bool(user.mfa_secret)


def send_code(db: Session, user: SystemUser, force: bool = False) -> int:
    """A new 6-digit code to the root's email. Seconds until another may be asked for."""
    from app.services.password_links import email_ready, _send
    if user.code_sent_at and not force and (_now() - user.code_sent_at).total_seconds() < CODE_GAP:
        wait = CODE_GAP - int((_now() - user.code_sent_at).total_seconds())
        raise _err(429, f"A code was just sent. You can ask for a new one in {wait} seconds.",
                   {"Retry-After": str(wait)})
    code = f"{secrets.randbelow(1_000_000):06d}"
    user.code_hash, user.code_expires_at, user.code_sent_at, user.code_tries = (
        _code_hash(user, code), _now() + CODE_TTL, _now(), 0)
    db.commit()
    if email_ready():
        _send(user.email, "Your system console sign-in code",
              f"<p style='font-size:16px'>{code} is your code to sign in to the system console. It works for "
              f"10 minutes. If this wasn't you, change your password now.</p>"
              f"<p style='font-size:28px;letter-spacing:6px'><b>{code}</b></p>")
    elif not settings.is_production:
        print(f"[SYSTEM] email is not set up: the sign-in code for {user.email} is {code}")
    else:
        print("[SYSTEM] email is not set up: a root's sign-in code could not be sent (set SMTP_*)")
    return CODE_GAP


def _check_code(db: Session, user: SystemUser, code: str) -> bool:
    code = "".join(ch for ch in str(code or "") if ch.isdigit())
    if not user.code_hash or not user.code_expires_at or user.code_expires_at <= _now():
        return False
    if user.code_tries >= CODE_TRIES:
        return False
    if len(code) == 6 and hmac.compare_digest(user.code_hash, _code_hash(user, code)):
        user.code_hash = user.code_expires_at = None
        user.code_tries = 0
        return True
    user.code_tries += 1
    if user.code_tries >= CODE_TRIES:
        user.code_hash = None
    return False


def _check_app(db: Session, user: SystemUser, code: str) -> bool:
    from app.services import mfa
    secret = secretbox.open_(user.mfa_secret)
    step = mfa.match_step(secret, code, last_step=user.mfa_last_step) if secret else None
    if step is None:
        return False
    user.mfa_last_step = step
    return True


# ─────────────────────────────────────────────────────────────── tokens

def challenge_token(user: SystemUser, method: str) -> str:
    return jwt.encode({"typ": "sys-mfa", "sys": user.id, "m": method,
                       "exp": _now() + timedelta(minutes=CHALLENGE_MINUTES)}, _key("system-mfa"), algorithm="HS256")


def _read_challenge(db: Session, token: str) -> tuple[SystemUser, str]:
    try:
        claims = jwt.decode(token or "", _key("system-mfa"), algorithms=["HS256"])
    except JWTError:
        raise _err(401, "The sign-in took too long. Please start again.")
    user = db.get(SystemUser, int(claims.get("sys") or 0)) if claims.get("typ") == "sys-mfa" else None
    if user is None or not user.is_active:
        raise _err(401, "The sign-in took too long. Please start again.")
    return user, claims.get("m") or "email"


def access_token(user: SystemUser, started: datetime | None = None) -> dict:
    started = started or _now()
    exp = min(_now() + timedelta(minutes=TOKEN_MINUTES), started + timedelta(hours=SESSION_HOURS))
    token = jwt.encode({"typ": "sys", "sys": user.id, "start": round(started.timestamp(), 6), "exp": exp},
                       _key("system"), algorithm="HS256")
    return {"access_token": token, "token_type": "bearer", "expires_in": int((exp - _now()).total_seconds()),
            "name": user.name, "email": user.email}


def _claims(token: str) -> dict:
    try:
        claims = jwt.decode(token, _key("system"), algorithms=["HS256"])
    except JWTError:
        raise _err(401, "Your session ended. Please sign in again.", {"WWW-Authenticate": "Bearer"})
    if claims.get("typ") != "sys" or not claims.get("sys"):
        raise _err(401, "Your session ended. Please sign in again.", {"WWW-Authenticate": "Bearer"})
    return claims


def current(request: Request, creds: HTTPAuthorizationCredentials | None = Depends(bearer),
            db: Session = Depends(get_db)) -> SystemUser:
    """/api/system/* : a root token from an allowed network, an active root."""
    check_network(request)
    if creds is None or not creds.credentials:
        raise _err(401, "Please sign in to the system console.", {"WWW-Authenticate": "Bearer"})
    claims = _claims(creds.credentials)
    user = db.get(SystemUser, int(claims["sys"]))
    if user is None or not user.is_active or user.password_pending_at is not None \
            or _signed_out(db, user, claims.get("start")):
        raise _err(401, "Your session ended. Please sign in again.", {"WWW-Authenticate": "Bearer"})
    request.state.system_session_start = claims.get("start")
    return user


def refresh(user: SystemUser, request: Request) -> dict:
    start = getattr(request.state, "system_session_start", None)
    started = datetime.utcfromtimestamp(start) if start else _now()
    if started + timedelta(hours=SESSION_HOURS) <= _now() + timedelta(minutes=1):
        raise _err(401, "Your session is over (8 hours). Please sign in again.")
    return access_token(user, started)


# ─────────────────────────────────────────────────────────────── sign-in

def login(db: Session, email: str, password: str, request: Request | None) -> dict:
    from app.services.audit_service import log_action
    check_network(request)
    email = (email or "").strip().lower()
    user = db.query(SystemUser).filter(SystemUser.email == email).first()
    wrong = _err(401, "Invalid email or password")
    minutes = _locked(db, user, email, request)
    if minutes:
        raise _locked_error(minutes)
    if user is None:
        from app.routers.auth import _DUMMY_HASH
        verify_password(password or "", _DUMMY_HASH)                # the same time either way
        log_action(db, "system_login_failed", None, {"email": email, "reason": "unknown"}, request=request,
                   status="failure", resource_type="system_user", resource_id=_fail_key(None, email))
        minutes = _locked(db, None, email, request)
        raise _locked_error(minutes) if minutes else wrong
    if not verify_password(password or "", user.hashed_password):
        log_action(db, "system_login_failed", None, {"email": email, "reason": "wrong_password"}, request=request,
                   status="failure", resource_type="system_user", resource_id=user.id, system_user_id=user.id)
        minutes = _locked(db, user, email, request)
        raise _locked_error(minutes) if minutes else wrong
    if not user.is_active:
        raise _err(403, "This account is turned off.")
    if user.password_pending_at is not None:
        raise _err(403, "Set your password first: use the link in the email we sent you.")
    method = "app" if has_app(user) else "email"
    out = {"challenge_token": challenge_token(user, method), "method": method, "methods": ["email"] +
           (["app"] if has_app(user) else []), "name": user.name}
    if method == "email":
        out["resend_after"] = send_code(db, user, force=True)
        out["code_to"] = mask_email(user.email)
    return out


def switch_method(db: Session, challenge: str, method: str) -> dict:
    user, _ = _read_challenge(db, challenge)
    if method not in ("email", "app") or (method == "app" and not has_app(user)):
        raise _err(422, "Choose email or the authenticator app.")
    out = {"challenge_token": challenge_token(user, method), "method": method}
    if method == "email":
        out["resend_after"] = send_code(db, user)
        out["code_to"] = mask_email(user.email)
    return out


def verify(db: Session, challenge: str, code: str, request: Request | None) -> dict:
    from app.services.audit_service import log_action
    from app.services.login_security import client_ip
    check_network(request)
    user, method = _read_challenge(db, challenge)
    minutes = _locked(db, user, user.email, request)
    if minutes:
        raise _locked_error(minutes)
    ok = _check_app(db, user, code) if method == "app" else _check_code(db, user, code)
    if not ok:
        db.commit()
        log_action(db, "system_login_failed", None, {"email": user.email, "reason": f"wrong_{method}_code"},
                   request=request, status="failure", resource_type="system_user", resource_id=user.id,
                   system_user_id=user.id)
        minutes = _locked(db, user, user.email, request)
        if minutes:
            raise _locked_error(minutes)
        raise HTTPException(422, [{"loc": ["body", "code"], "msg": "That code is not right.", "type": "value_error"}])
    user.failed_count, user.locked_until = 0, None
    user.last_login_at, user.last_login_ip = _now(), client_ip(request) if request else None
    db.commit()
    log_action(db, "system_login", None, {"method": method}, request=request, resource_type="system_user",
               resource_id=user.id, system_user_id=user.id)
    return access_token(user)


# ─────────────────────────────────────────────────────────────── authenticator app (optional)

def app_setup_start(db: Session, user: SystemUser) -> dict:
    from app.services import mfa
    secret = mfa.new_secret()
    uri = mfa.otpauth_uri(secret, user.email, issuer=f"{settings.COMPANY_NAME or 'HRMS'} system")
    token = jwt.encode({"typ": "sys-app", "sys": user.id, "s": secretbox.seal(secret),
                        "exp": _now() + timedelta(minutes=10)}, _key("system-app"), algorithm="HS256")
    return {"secret": secret, "otpauth_uri": uri, "qr": mfa.qr_data_uri(uri), "setup_token": token}


def app_setup_confirm(db: Session, user: SystemUser, setup_token: str, code: str) -> None:
    from app.services import mfa
    try:
        claims = jwt.decode(setup_token or "", _key("system-app"), algorithms=["HS256"])
    except JWTError:
        raise _err(410, "The set-up took too long. Start again.")
    if claims.get("typ") != "sys-app" or claims.get("sys") != user.id:
        raise _err(410, "The set-up took too long. Start again.")
    secret = secretbox.open_(claims["s"])
    step = mfa.match_step(secret, code)
    if step is None:
        raise HTTPException(422, [{"loc": ["body", "code"], "msg": "That code is not right.", "type": "value_error"}])
    user.mfa_secret, user.mfa_last_step = secretbox.seal(secret), step
    db.commit()


# ─────────────────────────────────────────────────────────────── the first root

def ensure_first_root(db: Session) -> SystemUser | None:
    """Seed: no root yet and SYSTEM_ROOT_EMAIL set -> the first root, invited by a link (emailed when
    email is set up; printed in the log otherwise, except in production)."""
    from app.core.security import hash_password
    from app.services import password_links
    email = (getattr(settings, "SYSTEM_ROOT_EMAIL", "") or "").strip().lower()
    if not email or db.query(SystemUser.id).first():
        return None
    user = SystemUser(name=(getattr(settings, "SYSTEM_ROOT_NAME", "") or "System Root").strip()[:120], email=email,
                      hashed_password=hash_password(secrets.token_urlsafe(32)), is_active=True,
                      password_pending_at=_now())
    db.add(user)
    db.commit()
    out = password_links.issue(db, user, "invite", base=(settings.PUBLIC_APP_URL or "").strip().rstrip("/") or None)
    print(f"  Created the system root: {email}. " + ("The set-password link was emailed." if out["emailed"] else ""))
    if not out["emailed"]:
        if out["url"] and not settings.is_production:
            print(f"  Email is not set up: open this link to set the root's password (valid 2 days): {out['url']}")
        elif not out["url"]:
            print("  Set PUBLIC_APP_URL so the set-password link can be made, then restart.")
        else:
            print("  Email is not set up: set SMTP_*, or run `python seed.py --root-link` in the backend "
                  "container to print a new set-password link.")
    return user
