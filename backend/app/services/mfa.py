"""Phase 17 A: two-step sign-in with an authenticator app (TOTP, RFC 6238).
Roadmap 18 A: or with a code sent to the verified email and phone (login_codes, purpose "mfa");
a person may set up both and choose the one asked first. Recovery codes work with either.

Standard library only for the codes (hmac / hashlib / base64 / struct): a 30-second
step, 6 digits, SHA-1 (what every authenticator app uses), one step either side
accepted for a phone clock that is a little off, and a step once used is never
accepted again (a code read over someone's shoulder can't be replayed).

The secret is stored sealed with secretbox. Ten single-use recovery codes are given
at set-up (shown once, stored as an HMAC). Signed tokens:
  mfa token     5 minutes, between a right password and the code (or the set-up)
  device token  30 days, "remember this device"; names a trusted_devices row so it
                can be revoked from the sessions page
Both are signed with a key derived from SECRET_KEY and carry no "sub" claim, so
neither can ever be used as an access token.
"""
import base64
import hashlib
import hmac
import secrets
import struct
import time
from datetime import datetime, timedelta
from urllib.parse import quote

from fastapi import HTTPException
import jwt
from jwt import PyJWTError as JWTError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.employee import Employee
from app.models.security import AccountSecurity, RecoveryCode, TrustedDevice
from app.services import secretbox

STEP = 30
DIGITS = 6
WINDOW = 1
RECOVERY_CODES = 10
MFA_TOKEN_MINUTES = 5
DEVICE_DAYS = 30
ISSUER = "HR Manager"
_ALPHABET = "abcdefghjkmnpqrstuvwxyz23456789"     # no 0/o, 1/l/i: read off paper without mistakes


def _now() -> datetime:
    return datetime.utcnow()


def _epoch() -> float:
    return time.time()


# ─────────────────────────────────────────────────────────────── RFC 4226 / 6238

def hotp(key: bytes, counter: int, digits: int = DIGITS, digest=hashlib.sha1) -> str:
    mac = hmac.new(key, struct.pack(">Q", counter), digest).digest()
    offset = mac[-1] & 0x0F
    value = struct.unpack(">I", mac[offset:offset + 4])[0] & 0x7FFFFFFF
    return str(value % (10 ** digits)).zfill(digits)


def b32_key(secret: str) -> bytes:
    s = secret.strip().replace(" ", "").upper()
    return base64.b32decode(s + "=" * (-len(s) % 8))


def totp(secret: str, at: float | None = None, digits: int = DIGITS, step: int = STEP) -> str:
    """The code for a base32 secret at a unix time (now by default)."""
    t = _epoch() if at is None else at
    return hotp(b32_key(secret), int(t // step), digits)


def match_step(secret: str, code: str, at: float | None = None, last_step: int | None = None) -> int | None:
    """The time step the code belongs to (now ±1), or None. A step at or before
    `last_step` (already used) never matches."""
    code = "".join(ch for ch in str(code or "") if ch.isdigit())
    if len(code) != DIGITS:
        return None
    key = b32_key(secret)
    now_step = int((_epoch() if at is None else at) // STEP)
    for s in range(now_step - WINDOW, now_step + WINDOW + 1):
        if last_step is not None and s <= last_step:
            continue
        if hmac.compare_digest(hotp(key, s), code):
            return s
    return None


def new_secret() -> str:
    return base64.b32encode(secrets.token_bytes(20)).decode().rstrip("=")


def otpauth_uri(secret: str, account: str, issuer: str | None = None) -> str:
    issuer = issuer or settings.COMPANY_NAME or ISSUER
    label = quote(f"{issuer}:{account}", safe="@:")
    return (f"otpauth://totp/{label}?secret={secret}&issuer={quote(issuer)}"
            f"&algorithm=SHA1&digits={DIGITS}&period={STEP}")


def qr_data_uri(uri: str) -> str:
    """The otpauth:// address as an SVG QR code (a data: URI the page shows as an image)."""
    import segno
    return segno.make(uri, error="m").svg_data_uri(scale=5, border=2, dark="#0f172a", light="#ffffff")


# ─────────────────────────────────────────────────────────────── recovery codes

def _norm_code(code: str) -> str:
    return "".join(ch for ch in str(code or "").lower() if ch.isalnum())


def hash_code(code: str) -> str:
    return hmac.new(("hrms-recovery:" + settings.SECRET_KEY).encode(), _norm_code(code).encode(),
                    hashlib.sha256).hexdigest()


def _one_code() -> str:
    raw = "".join(secrets.choice(_ALPHABET) for _ in range(10))
    return f"{raw[:5]}-{raw[5:]}"


def new_recovery_codes(db: Session, emp: Employee) -> list[str]:
    """Ten fresh codes; any earlier ones stop working. The caller commits."""
    db.query(RecoveryCode).filter(RecoveryCode.employee_id == emp.id).delete(synchronize_session=False)
    codes = [_one_code() for _ in range(RECOVERY_CODES)]
    for c in codes:
        db.add(RecoveryCode(employee_id=emp.id, code_hash=hash_code(c)))
    return codes


def codes_left(db: Session, emp: Employee) -> int:
    return db.query(RecoveryCode).filter(RecoveryCode.employee_id == emp.id, RecoveryCode.used_at.is_(None)).count()


def use_recovery_code(db: Session, emp: Employee, code: str) -> bool:
    """Spends one recovery code (single use). The caller commits."""
    if len(_norm_code(code)) != 10:
        return False
    row = db.query(RecoveryCode).filter(RecoveryCode.employee_id == emp.id, RecoveryCode.used_at.is_(None),
                                        RecoveryCode.code_hash == hash_code(code)).first()
    if row is None:
        return False
    row.used_at = _now()
    return True


# ─────────────────────────────────────────────────────────────── the person's state

def state(db: Session, emp: Employee, create: bool = True) -> AccountSecurity | None:
    row = db.get(AccountSecurity, emp.id)
    if row is None and create:
        row = AccountSecurity(employee_id=emp.id, failed_count=0)
        db.add(row)
        db.flush()
    return row


def has_app(db: Session, emp: Employee) -> bool:
    """The authenticator app is set up (Phase 17 A's two-step sign-in)."""
    row = db.get(AccountSecurity, emp.id)
    return bool(row and row.mfa_secret and row.mfa_enabled_at)


def has_code(db: Session, emp: Employee) -> bool:
    """Roadmap 18 A: two-step by a code to the verified email and phone is set up."""
    row = db.get(AccountSecurity, emp.id)
    return bool(row and row.code_mfa_at)


def is_enabled(db: Session, emp: Employee) -> bool:
    """Two-step sign-in is on, by either method (roadmap 18 A)."""
    return has_app(db, emp) or has_code(db, emp)


METHODS = ("app", "code")


def methods(db: Session, emp: Employee) -> list[str]:
    """The methods set up, the default first."""
    have = [m for m, ok in (("app", has_app(db, emp)), ("code", has_code(db, emp))) if ok]
    first = default_method(db, emp, have)
    return sorted(have, key=lambda m: m != first)


def default_method(db: Session, emp: Employee, have: list[str] | None = None) -> str | None:
    have = have if have is not None else [m for m, ok in (("app", has_app(db, emp)), ("code", has_code(db, emp))) if ok]
    if not have:
        return None
    row = db.get(AccountSecurity, emp.id)
    chosen = row.mfa_default if row else None
    return chosen if chosen in have else have[0]


def set_default(db: Session, emp: Employee, method: str) -> None:
    if method not in METHODS:
        raise HTTPException(422, [{"loc": ["body", "method"], "msg": "app or code", "type": "value_error"}])
    if method not in methods(db, emp):
        raise HTTPException(409, "Set that way up first.")
    state(db, emp).mfa_default = method
    db.commit()


def enable_code(db: Session, emp: Employee) -> list[str] | None:
    """The code method on. Recovery codes come with it when the person has none left (shown once);
    an authenticator's existing codes keep working. Commits."""
    st = state(db, emp)
    first = not is_enabled(db, emp)
    st.code_mfa_at = st.code_mfa_at or _now()
    if first or not st.mfa_default:
        st.mfa_default = "code" if first else st.mfa_default
    codes = new_recovery_codes(db, emp) if codes_left(db, emp) == 0 else None
    db.commit()
    return codes


def turn_off_method(db: Session, emp: Employee, method: str) -> None:
    """One method off; the last one off = two-step sign-in off (codes and devices go). The caller commits."""
    st = state(db, emp)
    if method == "app":
        st.mfa_secret = st.mfa_enabled_at = st.mfa_pending_secret = st.mfa_pending_at = st.mfa_last_step = None
    else:
        st.code_mfa_at = None
    if not is_enabled(db, emp):
        turn_off(db, emp)
    elif st.mfa_default == method:
        st.mfa_default = None


def start_setup(db: Session, emp: Employee) -> dict:
    """A new secret, kept as pending until the first right code. The QR code and the
    secret (to type in by hand) go to the person; nothing else ever shows it."""
    if has_app(db, emp):
        raise HTTPException(409, "Two-step sign-in is already on. Turn it off first to move it to a new phone.")
    st = state(db, emp)
    secret = new_secret()
    st.mfa_pending_secret, st.mfa_pending_at = secretbox.seal(secret), _now()
    db.commit()
    from app.services import org_scope
    uri = otpauth_uri(secret, emp.email or emp.employee_code or f"employee-{emp.id}",
                      issuer=org_scope.letterhead(org_scope.entity_of(db, emp))["name"])
    return {"secret": secret, "otpauth_uri": uri, "qr": qr_data_uri(uri), "digits": DIGITS, "period": STEP}


def confirm_setup(db: Session, emp: Employee, code: str) -> list[str]:
    """The first code from the app turns MFA on; the recovery codes come back once."""
    st = state(db, emp)
    secret = secretbox.open_(st.mfa_pending_secret)
    if not secret or not st.mfa_pending_at or st.mfa_pending_at < _now() - timedelta(hours=1):
        raise HTTPException(409, "Start the set-up again: scan a new QR code.")
    step = match_step(secret, code)
    if step is None:
        raise HTTPException(422, [{"loc": ["body", "code"], "msg": "That code is not right. Check the phone's time and try the newest code.",
                                   "type": "value_error"}])
    st.mfa_secret, st.mfa_enabled_at, st.mfa_last_step = secretbox.seal(secret), _now(), step
    st.mfa_pending_secret = st.mfa_pending_at = None
    if not st.mfa_default or not st.code_mfa_at:
        st.mfa_default = "app"
    codes = new_recovery_codes(db, emp)
    db.commit()
    return codes


def check(db: Session, emp: Employee, code: str | None = None, recovery_code: str | None = None,
          request=None, count: bool = True) -> str | None:
    """'mfa' or 'recovery' when the code is right (and spent), else None. Commits.
    `count` (2026-12-08: a re-check, e.g. approving a payout): refused while locked (423) or too soon
    after wrong ones (429), and a wrong code counts towards the sign-in lock. Sign-in passes False
    (it counts on its own)."""
    st = state(db, emp, create=False)
    if not st or not st.mfa_secret:
        return None
    if count:
        _recheck_guard(db, emp, request)
    if code:
        secret = secretbox.open_(st.mfa_secret)
        step = match_step(secret, code, last_step=st.mfa_last_step) if secret else None
        if step is not None:
            st.mfa_last_step = step
            db.commit()
            return "mfa"
    if recovery_code and use_recovery_code(db, emp, recovery_code):
        db.commit()
        return "recovery"
    if count:
        recheck_failed(db, emp, request)
    return None


def _recheck_guard(db: Session, emp: Employee, request=None) -> None:
    from app.services import login_security
    minutes, wait = login_security.check_lock(db, emp, request, emp.email or emp.employee_code)
    if minutes:
        raise HTTPException(423, login_security.locked_text(minutes))
    if wait:
        raise HTTPException(429, login_security.wait_text(wait), headers={"Retry-After": str(wait)})


def recheck_failed(db: Session, emp: Employee, request=None, reason: str = "wrong_code") -> None:
    """A wrong code or password on a re-check: counted like a wrong sign-in (423 when it locks)."""
    from app.services import login_security
    locked = login_security.record_failure(db, emp, request, emp.email or emp.employee_code, reason, method="recheck")
    if locked:
        raise HTTPException(423, login_security.locked_text(locked))


def turn_off(db: Session, emp: Employee) -> None:
    """MFA off: the secret, the codes and the remembered devices go. The caller commits."""
    st = state(db, emp)
    st.mfa_secret = st.mfa_enabled_at = st.mfa_pending_secret = st.mfa_pending_at = st.mfa_last_step = None
    st.code_mfa_at = st.mfa_default = None
    db.query(RecoveryCode).filter(RecoveryCode.employee_id == emp.id).delete(synchronize_session=False)
    forget_devices(db, emp.id)


# ─────────────────────────────────────────────────────────────── signed tokens

def _key(purpose: str) -> str:
    return hashlib.sha256(f"hrms-{purpose}:{settings.SECRET_KEY}".encode()).hexdigest()


def mfa_token(emp: Employee, setup: bool) -> str:
    claims = {"typ": "mfa", "mfa_emp": emp.id, "setup": bool(setup),
              "exp": _now() + timedelta(minutes=MFA_TOKEN_MINUTES)}
    return jwt.encode(claims, _key("mfa"), algorithm="HS256")


def check_any(db: Session, emp: Employee, code: str | None = None, recovery_code: str | None = None) -> str | None:
    """check() when the authenticator is set up; a recovery code alone otherwise (roadmap 18: the
    recovery codes work with either method). Commits."""
    if has_app(db, emp):
        return check(db, emp, code=code, recovery_code=recovery_code, count=False)
    if recovery_code and use_recovery_code(db, emp, recovery_code):
        db.commit()
        return "recovery"
    return None


def read_mfa_token(db: Session, token: str) -> tuple[Employee, bool]:
    try:
        claims = jwt.decode(token or "", _key("mfa"), algorithms=["HS256"])
    except JWTError:
        claims = {}
    emp = db.get(Employee, int(claims["mfa_emp"])) if claims.get("typ") == "mfa" and claims.get("mfa_emp") else None
    if emp is None:
        raise HTTPException(401, "The sign-in step ran out. Enter your password again.")
    return emp, bool(claims.get("setup"))


def remember_device(db: Session, emp: Employee, label: str | None, ip: str | None) -> str:
    """A trusted device row and the signed token naming it (the browser keeps it). Commits."""
    row = TrustedDevice(employee_id=emp.id, label=(label or "")[:80] or None, ip_address=ip,
                        expires_at=_now() + timedelta(days=DEVICE_DAYS))
    db.add(row)
    db.commit()
    claims = {"typ": "device", "dev_emp": emp.id, "did": row.id, "exp": row.expires_at}
    return jwt.encode(claims, _key("device"), algorithm="HS256")


def device_ok(db: Session, emp: Employee, token: str | None) -> bool:
    """A remembered device of this person, not revoked or expired. Marks it used."""
    if not token:
        return False
    try:
        claims = jwt.decode(token, _key("device"), algorithms=["HS256"])
    except JWTError:
        return False
    if claims.get("typ") != "device" or claims.get("dev_emp") != emp.id:
        return False
    row = db.get(TrustedDevice, int(claims.get("did") or 0))
    if row is None or row.employee_id != emp.id or row.revoked_at is not None or row.expires_at <= _now():
        return False
    row.last_used_at = _now()
    db.commit()
    return True


def forget_devices(db: Session, employee_id: int) -> int:
    """Revoke every remembered device of a person. The caller commits."""
    rows = db.query(TrustedDevice).filter(TrustedDevice.employee_id == employee_id,
                                          TrustedDevice.revoked_at.is_(None)).all()
    for r in rows:
        r.revoked_at = _now()
    return len(rows)
