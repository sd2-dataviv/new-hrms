"""Phase 17 A: sign-in security (/security).

Everyone:  their two-step sign-in (set up, turn off unless required, new recovery
           codes), "Where you're signed in" (sign out one or all others), remembered
           devices, and their last 20 sign-ins.
HR:        one person's sign-in security (the employee page card): sign them out
           everywhere, reset their two-step sign-in, unlock; and the policy (MFA for
           HR and the grace period, the lock, the optional password expiry).
Roadmap 18: the second way of two-step sign-in (a code to the verified email and phone) next to
           the authenticator, the default way, "Verify my email / phone"; HR's official accounts
           settings (allowed email domains, codes to all channels or the first, HR must use the
           authenticator) and the people whose email / phone is not verified yet.
"""
from datetime import datetime
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from jwt import PyJWTError as JWTError
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.core.dependencies import ensure_may_manage_hr_access, get_current_user, require_admin
from app.core.rate_limit import limiter
from app.core.security import decode_token, verify_password
from app.models.employee import Employee
from app.models.refresh_token import RefreshToken
from app.models.security import TrustedDevice
from app.services import login_security, mfa, notification_service
from app.services.audit_service import log_action

router = APIRouter(prefix="/security", tags=["Sign-in security"])


class CodeBody(BaseModel):
    code: str


class ReauthBody(BaseModel):
    password: Optional[str] = None     # the current password, or
    code: Optional[str] = None         # a code from the authenticator app


class SignOutBody(BaseModel):
    include_current: bool = False      # also this browser (then sign in again)


class PolicyBody(BaseModel):
    mfa_required_for_hr: Optional[bool] = None
    mfa_required_for: Optional[Literal["none", "hr", "hr_managers", "everyone"]] = None   # §77
    mfa_grace_days: Optional[int] = None
    lockout_attempts: Optional[int] = None
    lockout_minutes: Optional[int] = None
    password_expiry_days: Optional[int] = None
    hr_must_use_app: Optional[bool] = None               # roadmap 18
    allowed_domains: Optional[list[str]] = None          # roadmap 18


class MethodBody(BaseModel):
    method: str                        # app / code


class ChannelBody(BaseModel):
    channel: str                       # email / phone


class ChannelCodeBody(ChannelBody):
    code: str


class AccountsBody(BaseModel):
    """Roadmap 18: HR's official accounts settings."""
    allowed_domains: Optional[list[str]] = None   # [] = any domain
    deliver_to: Optional[str] = None              # all / first
    hr_must_use_app: Optional[bool] = None


def _now() -> datetime:
    return datetime.utcnow()


def _iso(d: datetime | None) -> str | None:
    return d.isoformat() if d else None


def _current_sid(request: Request) -> int | None:
    """The session (refresh token id) the caller's access token belongs to."""
    auth = request.headers.get("authorization") or ""
    if not auth.lower().startswith("bearer "):
        return None
    try:
        sid = decode_token(auth[7:].strip()).get("sid")
    except JWTError:
        return None
    return int(sid) if isinstance(sid, int) or (isinstance(sid, str) and sid.isdigit()) else None


def _live_sessions(db: Session, employee_id: int) -> list[RefreshToken]:
    return (db.query(RefreshToken)
            .filter(RefreshToken.employee_id == employee_id, RefreshToken.revoked_at.is_(None),
                    RefreshToken.expires_at > _now())
            .order_by(RefreshToken.id.desc()).all())


def _live_devices(db: Session, employee_id: int) -> list[TrustedDevice]:
    return (db.query(TrustedDevice)
            .filter(TrustedDevice.employee_id == employee_id, TrustedDevice.revoked_at.is_(None),
                    TrustedDevice.expires_at > _now())
            .order_by(TrustedDevice.id.desc()).all())


def _session_out(t: RefreshToken, sid: int | None) -> dict:
    return {"id": t.id, "device": t.device or "Unknown device", "ip": t.ip_address, "country": t.country,
            "method": t.method, "started_at": _iso(t.started_at or t.created_at),
            "last_active_at": _iso(t.last_used_at or t.created_at), "expires_at": _iso(t.expires_at),
            "current": t.id == sid}


def _device_out(d: TrustedDevice) -> dict:
    return {"id": d.id, "label": d.label or "Unknown device", "ip": d.ip_address, "created_at": _iso(d.created_at),
            "last_used_at": _iso(d.last_used_at), "expires_at": _iso(d.expires_at)}


def _methods_out(db: Session, emp: Employee) -> dict:
    """Roadmap 18 A: the two ways and the default; whether the code way can be used (a verified address)."""
    from app.services import login_codes
    need = login_security.requirement(db, emp)
    dests = login_codes.mfa_destinations(db, emp)
    return {"app": mfa.has_app(db, emp), "code": mfa.has_code(db, emp), "default": mfa.default_method(db, emp),
            "code_ready": bool(dests), "code_to": [login_codes.mask_email(to) if k == "email" else login_codes.mask_phone(to)
                                                    for k, to in dests],
            "app_only": bool(need["required"] and need.get("app_only")),
            "met": login_security.requirement_met(db, emp, need)}


def _mfa_out(db: Session, emp: Employee) -> dict:
    st = mfa.state(db, emp, create=False)
    need = login_security.requirement(db, emp)
    enabled = mfa.is_enabled(db, emp)
    return {"enabled": enabled, "enabled_at": _iso(st.mfa_enabled_at or st.code_mfa_at) if enabled and st else None,
            "required": need["required"],
            "setup_due": need["due"].date().isoformat() if need["required"] and not enabled and need["due"] else None,
            "enforced": bool(need["required"] and not enabled and need["enforced"]),
            "recovery_codes_left": mfa.codes_left(db, emp) if enabled else 0}


def _reauth(db: Session, emp: Employee, body: ReauthBody, request: Request | None = None) -> None:
    """Turning MFA off or getting new codes asks for the password (or a code) again. 2026-12-08: a wrong
    one counts towards the sign-in lock, and a locked account is refused."""
    mfa._recheck_guard(db, emp, request)
    if body.password and verify_password(body.password, emp.hashed_password):
        return
    if body.code and mfa.check(db, emp, code=body.code, request=request, count=False):
        return
    mfa.recheck_failed(db, emp, request, "wrong_code" if body.code and not body.password else "wrong_password")
    field = "code" if body.code and not body.password else "password"
    raise login_security._err(field, "That is not right. Enter your current password." if field == "password"
                              else "That code is not right.")


def _person(db: Session, employee_id: int) -> Employee:
    emp = db.query(Employee).filter(Employee.id == employee_id).first()       # HR scope applies
    if emp is None:
        raise HTTPException(404, "Employee not found")
    return emp


# ─────────────────────────────────────────────────────────────── my own

@router.get("/me")
def my_security(db: Session = Depends(get_db), me: Employee = Depends(get_current_user)):
    from app.services import login_codes
    pol = login_security.policy(db)
    return {"mfa": _mfa_out(db, me),
            "methods": _methods_out(db, me),                      # roadmap 18 A
            "contacts": login_codes.contacts_view(db, me),       # roadmap 18 D
            "policy": {"lockout_attempts": pol["lockout_attempts"], "lockout_minutes": pol["lockout_minutes"],
                       "password_min_length": login_security.MIN_LENGTH,
                       "password_expiry_days": pol["password_expiry_days"]},
            "sessions": len(_live_sessions(db, me.id)), "devices": len(_live_devices(db, me.id))}


@router.post("/mfa/setup/start")
def my_mfa_setup_start(db: Session = Depends(get_db), me: Employee = Depends(get_current_user)):
    """A new secret as a QR code (and as text, to type in by hand)."""
    return mfa.start_setup(db, me)


@router.post("/mfa/setup/confirm")
def my_mfa_setup_confirm(body: CodeBody, request: Request, db: Session = Depends(get_db),
                         me: Employee = Depends(get_current_user)):
    """The first code turns it on; the 10 recovery codes are shown this once."""
    codes = mfa.confirm_setup(db, me, body.code)
    log_action(db, "mfa_enabled", me.id, {}, request=request, resource_type="employee", resource_id=me.id)
    return {"recovery_codes": codes, "mfa": _mfa_out(db, me)}


@router.post("/mfa/disable")
@limiter.limit(settings.LOGIN_RATE_LIMIT)
def my_mfa_disable(body: ReauthBody, request: Request, db: Session = Depends(get_db),
                   me: Employee = Depends(get_current_user)):
    if not mfa.is_enabled(db, me):
        raise HTTPException(409, "Two-step sign-in is not on.")
    if login_security.requirement(db, me)["required"]:
        raise HTTPException(409, "Two-step sign-in is required for your account, so it can't be turned off. "
                                 "To move it to a new phone, ask HR to reset it.")
    _reauth(db, me, body, request)
    mfa.turn_off(db, me)
    db.commit()
    log_action(db, "mfa_disabled", me.id, {}, request=request, resource_type="employee", resource_id=me.id)
    return {"mfa": _mfa_out(db, me)}


@router.post("/mfa/recovery-codes")
@limiter.limit(settings.LOGIN_RATE_LIMIT)
def my_new_recovery_codes(body: ReauthBody, request: Request, db: Session = Depends(get_db),
                          me: Employee = Depends(get_current_user)):
    """Ten new codes; the old ones stop working."""
    if not mfa.is_enabled(db, me):
        raise HTTPException(409, "Two-step sign-in is not on.")
    _reauth(db, me, body, request)
    codes = mfa.new_recovery_codes(db, me)
    db.commit()
    log_action(db, "mfa_recovery_codes_regenerated", me.id, {}, request=request,
               resource_type="employee", resource_id=me.id)
    return {"recovery_codes": codes, "mfa": _mfa_out(db, me)}


# ─────────────────────────────────────────────────────────────── roadmap 18: the code way, verify

def _keeps_requirement(db: Session, emp: Employee, removing: str) -> None:
    """HR (two-step required) can't remove the way that keeps them meeting the rule."""
    need = login_security.requirement(db, emp)
    if not need["required"]:
        return
    app_left = mfa.has_app(db, emp) and removing != "app"
    code_left = mfa.has_code(db, emp) and removing != "code" and not need.get("app_only")
    if not (app_left or code_left):
        raise HTTPException(409, "Two-step sign-in is required for your account, so your last way to do it can't be "
                                 "removed. Set up the other way first, or ask HR to reset it.")


@router.post("/mfa/code/enable")
def my_code_enable(request: Request, db: Session = Depends(get_db), me: Employee = Depends(get_current_user)):
    """Two-step by a code to my verified email and phone. Needs a verified address first. The
    recovery codes come back once when I had none."""
    from app.services import login_codes
    if mfa.has_code(db, me):
        raise HTTPException(409, "Codes by email and phone are already on.")
    if login_security.requirement(db, me).get("app_only") and login_security.requirement(db, me)["required"]:
        raise HTTPException(409, "HR accounts must use the authenticator app.")
    if not login_codes.mfa_destinations(db, me):
        raise HTTPException(409, "Verify your email or phone first: the codes go only to verified addresses.")
    codes = mfa.enable_code(db, me)
    log_action(db, "mfa_enabled", me.id, {"method": "code"}, request=request, resource_type="employee", resource_id=me.id)
    return {"recovery_codes": codes, "mfa": _mfa_out(db, me), "methods": _methods_out(db, me)}


@router.post("/mfa/{method}/disable")
@limiter.limit(settings.LOGIN_RATE_LIMIT)
def my_method_disable(method: str, body: ReauthBody, request: Request, db: Session = Depends(get_db),
                      me: Employee = Depends(get_current_user)):
    """Remove one way (app / code), with the password again. The last way off = two-step sign-in off."""
    if method not in mfa.METHODS:
        raise HTTPException(404, "Unknown way")
    if method not in mfa.methods(db, me):
        raise HTTPException(409, "That way is not set up.")
    _keeps_requirement(db, me, method)
    _reauth(db, me, body, request)
    mfa.turn_off_method(db, me, method)
    db.commit()
    log_action(db, "mfa_disabled", me.id, {"method": method}, request=request, resource_type="employee", resource_id=me.id)
    return {"mfa": _mfa_out(db, me), "methods": _methods_out(db, me)}


@router.post("/mfa/default")
def my_default_method(body: MethodBody, db: Session = Depends(get_db), me: Employee = Depends(get_current_user)):
    """Which way is asked first at sign-in ("Use another way" switches)."""
    mfa.set_default(db, me, body.method)
    return {"methods": _methods_out(db, me)}


@router.post("/verify/send")
def my_verify_send(body: ChannelBody, request: Request, db: Session = Depends(get_db),
                   me: Employee = Depends(get_current_user)):
    """"Verify my email / phone": a 6-digit code to it. {sent, resend_after, expires_in, to}."""
    from app.services import login_codes
    if body.channel not in ("email", "phone"):
        raise login_security._err("channel", "email or phone")
    return login_codes.send_person(db, me, "verify", request, kind=body.channel)


@router.post("/verify/confirm")
def my_verify_confirm(body: ChannelCodeBody, request: Request, db: Session = Depends(get_db),
                      me: Employee = Depends(get_current_user)):
    from app.services import login_codes
    if body.channel not in ("email", "phone"):
        raise login_security._err("channel", "email or phone")
    kind = login_codes.check_person(db, me, "verify", body.code, request, kind=body.channel)
    log_action(db, f"{kind}_verified", me.id, {}, request=request, resource_type="employee", resource_id=me.id)
    return {"contacts": login_codes.contacts_view(db, me), "methods": _methods_out(db, me)}


@router.get("/sessions")
def my_sessions(request: Request, db: Session = Depends(get_db), me: Employee = Depends(get_current_user)):
    sid = _current_sid(request)
    live = sorted(_live_sessions(db, me.id),
                  key=lambda t: (t.id != sid, -(t.last_used_at or t.created_at or _now()).timestamp()))
    return [_session_out(t, sid) for t in live]


@router.delete("/sessions/{session_id}")
def sign_out_session(session_id: int, request: Request, db: Session = Depends(get_db),
                     me: Employee = Depends(get_current_user)):
    t = db.get(RefreshToken, session_id)
    if t is None or t.employee_id != me.id or t.revoked_at is not None:
        raise HTTPException(404, "That session has already ended")
    t.revoked_at = _now()
    db.commit()
    log_action(db, "session_revoked", me.id, {"session": session_id, "device": t.device}, request=request,
               resource_type="session", resource_id=session_id)
    return {"ended": 1, "current": session_id == _current_sid(request)}


@router.post("/sessions/sign-out-all")
def sign_out_all(body: SignOutBody, request: Request, db: Session = Depends(get_db),
                 me: Employee = Depends(get_current_user)):
    """Every other session (and this one too with include_current)."""
    sid = _current_sid(request)
    n = 0
    for t in _live_sessions(db, me.id):
        if t.id == sid and not body.include_current:
            continue
        t.revoked_at = _now()
        n += 1
    db.commit()
    log_action(db, "sessions_revoked", me.id, {"ended": n, "include_current": body.include_current},
               request=request, resource_type="session")
    return {"ended": n}


@router.get("/devices")
def my_devices(db: Session = Depends(get_db), me: Employee = Depends(get_current_user)):
    """Devices remembered for 30 days (no code asked there)."""
    return [_device_out(d) for d in _live_devices(db, me.id)]


@router.delete("/devices/{device_id}")
def forget_device(device_id: int, request: Request, db: Session = Depends(get_db),
                  me: Employee = Depends(get_current_user)):
    d = db.get(TrustedDevice, device_id)
    if d is None or d.employee_id != me.id or d.revoked_at is not None:
        raise HTTPException(404, "That device is not remembered any more")
    d.revoked_at = _now()
    db.commit()
    log_action(db, "trusted_device_revoked", me.id, {"device": d.label}, request=request,
               resource_type="trusted_device", resource_id=device_id)
    return {"forgotten": 1}


@router.get("/sign-ins")
def my_sign_ins(db: Session = Depends(get_db), me: Employee = Depends(get_current_user)):
    return login_security.history(db, me.id)


# ─────────────────────────────────────────────────────────────── HR: one person

@router.get("/employees/{employee_id}")
def person_security(employee_id: int, db: Session = Depends(get_db), hr: Employee = Depends(require_admin)):
    emp = _person(db, employee_id)
    return {"employee_id": emp.id, "name": emp.name, "self": emp.id == hr.id, "mfa": _mfa_out(db, emp),
            "mfa_methods": mfa.methods(db, emp),                              # roadmap 18
            "email_verified": bool(emp.has_email and emp.email_verified_at),
            "phone_verified": bool(emp.phone and emp.phone_verified_at),
            "locked_minutes": login_security.locked_minutes(db, emp),
            "sessions": len(_live_sessions(db, emp.id)), "devices": len(_live_devices(db, emp.id)),
            "sign_ins": login_security.history(db, emp.id)}


def _not_self(emp: Employee, hr: Employee, what: str) -> None:
    if emp.id == hr.id:
        raise HTTPException(403, f"You can't {what} for yourself here. Use your own Sign-in security page, "
                                 "or ask another HR person.")


def _hr_target(db: Session, emp: Employee, hr: Employee, request: Request) -> None:
    """Stage 3: another HR account's two-step sign-in / sessions are full Group HR's (an HR assistant who
    resets a full HR Head's two-step sign-in and password would be that HR Head)."""
    if emp.role == "admin" and emp.id != hr.id:
        ensure_may_manage_hr_access(hr, db, request, reason="hr_account_security")


@router.post("/employees/{employee_id}/sign-out-everywhere")
def hr_sign_out_everywhere(employee_id: int, request: Request, db: Session = Depends(get_db),
                           hr: Employee = Depends(require_admin)):
    """Every session ends and every remembered device is forgotten (e.g. a lost phone)."""
    emp = _person(db, employee_id)
    _not_self(emp, hr, "sign out everywhere")
    _hr_target(db, emp, hr, request)
    from app.routers.auth import revoke_all_sessions
    sessions = revoke_all_sessions(db, emp.id)
    devices = mfa.forget_devices(db, emp.id)
    notification_service.notify(db, emp.id, "You were signed out everywhere",
                                "HR signed you out on every device. Sign in again to continue.",
                                category="security", link="/security", created_by=hr.id, commit=False)
    db.commit()
    log_action(db, "hr_sign_out_everywhere", hr.id, {"employee": emp.email, "sessions": sessions, "devices": devices},
               request=request, resource_type="employee", resource_id=emp.id)
    return {"sessions_ended": sessions, "devices_forgotten": devices}


@router.post("/employees/{employee_id}/reset-mfa")
def hr_reset_mfa(employee_id: int, request: Request, db: Session = Depends(get_db),
                 hr: Employee = Depends(require_admin)):
    """A lost or new phone: two-step sign-in is turned off (codes and devices go). If it is
    required for them, they set it up again at their next sign-in."""
    emp = _person(db, employee_id)
    _not_self(emp, hr, "reset two-step sign-in")
    _hr_target(db, emp, hr, request)
    was_on = mfa.is_enabled(db, emp)
    mfa.turn_off(db, emp)
    notification_service.notify(db, emp.id, "Two-step sign-in was reset",
                                "HR reset your two-step sign-in. Set it up again on Sign-in security.",
                                category="security", link="/security", created_by=hr.id, commit=False)
    db.commit()
    log_action(db, "hr_mfa_reset", hr.id, {"employee": emp.email, "was_on": was_on},
               request=request, resource_type="employee", resource_id=emp.id)
    return {"mfa": _mfa_out(db, emp)}


@router.post("/employees/{employee_id}/unlock")
def hr_unlock(employee_id: int, request: Request, db: Session = Depends(get_db),
              hr: Employee = Depends(require_admin)):
    emp = _person(db, employee_id)
    login_security.unlock(db, emp)
    db.commit()
    log_action(db, "hr_account_unlocked", hr.id, {"employee": emp.email}, request=request,
               resource_type="employee", resource_id=emp.id)
    return {"locked_minutes": None}


# ─────────────────────────────────────────────────────────────── HR: the policy

@router.get("/policy")
def get_policy(db: Session = Depends(get_db), hr: Employee = Depends(require_admin)):
    return {**login_security.policy(db), "password_min_length": login_security.MIN_LENGTH}


@router.put("/policy")
def put_policy(body: PolicyBody, request: Request, db: Session = Depends(get_db),
               hr: Employee = Depends(require_admin)):
    ensure_may_manage_hr_access(hr, db, request, reason="signin_policy")   # Stage 3: e.g. MFA for HR off
    before = login_security.policy(db)
    changes = body.model_dump(exclude_none=True)
    if "allowed_domains" in changes:
        _not_locking_self_out(db, hr, changes["allowed_domains"])
    after = login_security.save_policy(db, changes)
    changed = {k: [before[k], after[k]] for k in after if before.get(k) != after[k]}
    log_action(db, "signin_policy_changed", hr.id, changed, request=request, resource_type="settings")
    return {**after, "password_min_length": login_security.MIN_LENGTH}


# ─────────────────────────────────────────────────────────────── HR: codes (roadmap 17)

class CodesBody(BaseModel):
    enabled: Optional[bool] = None             # sign in with a code (employees and managers; never HR)
    reset_enabled: Optional[bool] = None       # "Forgot password?" by a code
    channels: Optional[list[str]] = None       # in order: whatsapp, sms, email
    location_ids: Optional[list[int]] = None   # only these sites (empty = all)
    entity_ids: Optional[list[int]] = None     # only these entities (empty = all)
    deliver_to: Optional[str] = None           # roadmap 18 B: all (every channel at once) / first


def _codes_view(db: Session) -> dict:
    from app.core.config import settings as app_settings
    from app.models.location import Location
    from app.models.org import LegalEntity
    from app.services import central_settings, login_codes, messaging
    return {**login_codes.settings_of(db),
            "portal_hr_only": app_settings.hr_only,
            "provider": messaging.settings_of(db)["provider"],
            "phone_channels": messaging.phone_channels(db),
            "email_ready": central_settings.email_ready(db),
            "rules": {"minutes": int(login_codes.TTL.total_seconds() // 60), "tries": login_codes.MAX_TRIES,
                      "gap_seconds": login_codes.GAP, "per_person_hour": login_codes.PER_PERSON_HOUR,
                      "per_address_hour": login_codes.PER_IP_HOUR},
            "sites": [{"id": loc.id, "name": loc.name} for loc in db.query(Location).order_by(Location.name)],
            "entities": [{"id": e.id, "name": e.name} for e in db.query(LegalEntity).order_by(LegalEntity.name)],
            "today": login_codes.today(db),
            "check": login_codes.data_check(db)}


@router.get("/codes")
def get_codes(db: Session = Depends(get_db), hr: Employee = Depends(require_admin)):
    """Sign in with a code / forgot password: the settings, today's codes and who can't use them."""
    return _codes_view(db)


@router.put("/codes")
def put_codes(body: CodesBody, request: Request, db: Session = Depends(get_db),
              hr: Employee = Depends(require_admin)):
    ensure_may_manage_hr_access(hr, db, request, reason="otp_settings")   # the same guard as the policy
    from app.services import login_codes
    before = login_codes.settings_of(db)
    after = login_codes.save_settings(db, body.model_dump(exclude_none=True))
    changed = {k: [before[k], after[k]] for k in after if before.get(k) != after[k]}
    log_action(db, "otp_settings_changed", hr.id, changed, request=request, resource_type="settings")
    return _codes_view(db)


# ─────────────────────────────────────────────────────────────── HR: official accounts (roadmap 18)

def _not_locking_self_out(db: Session, hr: Employee, domains) -> None:
    """An HR person can't save a domain list that their own sign-in email is not on."""
    clean = login_security.clean_domains(domains)
    if clean and hr.has_email and not login_security.email_allowed(db, hr.email, clean):
        raise login_security._err("allowed_domains", f"Your own email ({hr.email}) is not on this list: you could not "
                                                     "sign in with it any more. Add its domain, or change your email first.")


def _accounts_view(db: Session) -> dict:
    from app.models.sso import SsoProvider
    from app.services import login_codes
    pol, cfg = login_security.policy(db), login_codes.settings_of(db)
    sso = [{"name": p.name, "domains": list(p.allowed_domains or [])}
           for p in db.query(SsoProvider).filter(SsoProvider.is_active == True).order_by(SsoProvider.name)]  # noqa: E712
    return {"allowed_domains": pol.get("allowed_domains") or [], "deliver_to": cfg.get("deliver_to") or "all",
            "hr_must_use_app": bool(pol.get("hr_must_use_app")), "mfa_required_for_hr": bool(pol["mfa_required_for_hr"]),
            "sso": sso, "unverified": login_codes.unverified(db)}


@router.get("/accounts")
def get_accounts(db: Session = Depends(get_db), hr: Employee = Depends(require_admin)):
    """Official accounts: allowed email domains, codes to all channels or the first, HR must use the
    authenticator; the people whose email / phone is not verified yet (counts and the first 100)."""
    return _accounts_view(db)


@router.put("/accounts")
def put_accounts(body: AccountsBody, request: Request, db: Session = Depends(get_db),
                 hr: Employee = Depends(require_admin)):
    ensure_may_manage_hr_access(hr, db, request, reason="official_accounts")   # the same guard as the policy
    from app.services import login_codes
    changes = body.model_dump(exclude_none=True)
    before = _accounts_view(db)
    pol = {k: changes[k] for k in ("allowed_domains", "hr_must_use_app") if k in changes}
    if "allowed_domains" in pol:
        _not_locking_self_out(db, hr, pol["allowed_domains"])
    if "deliver_to" in changes:
        login_codes.save_settings(db, {"deliver_to": changes["deliver_to"]})
    if pol:
        login_security.save_policy(db, pol)
    after = _accounts_view(db)
    changed = {k: [before[k], after[k]] for k in ("allowed_domains", "deliver_to", "hr_must_use_app") if before[k] != after[k]}
    log_action(db, "official_accounts_changed", hr.id, changed, request=request, resource_type="settings")
    return after
