import base64
import json
from datetime import datetime

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy.orm import Session
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.config import settings
from app.core.database import get_db
from app.core.dependencies import current_permissions, get_current_user, portal_access_error
from app.core.security import (
    create_access_token,
    generate_refresh_token,
    hash_password,
    hash_refresh_token,
    refresh_token_expiry,
    verify_password,
)
from app.core.rate_limit import limiter
from app.models.employee import Employee
from app.models.refresh_token import RefreshToken
from app.services import department_service
from app.schemas.auth import (
    ChangePasswordRequest,
    CodeChooseRequest,
    CodeResetRequest,
    CodeSendRequest,
    CodeVerifyRequest,
    LoginRequest,
    MfaChallenge,
    MfaCodeSetupConfirm,
    MfaCodeSetupSend,
    MfaMethodRequest,
    MfaSetupConfirmRequest,
    MfaTokenRequest,
    MfaVerifyRequest,
    RefreshRequest,
    RegisterRequest,
    RegisterStartRequest,
    TokenResponse,
)
from app.services import login_codes, login_security, mfa, profile_photo
from app.services.audit_service import (
    LOGIN,
    LOGIN_FAILED,
    LOGOUT,
    PASSWORD_CHANGE_FAILED,
    PASSWORD_CHANGED,
    log_action,
    log_failure,
)

router = APIRouter(prefix="/auth", tags=["Auth"])
_DUMMY_HASH = hash_password("stage-3 timing equaliser, never a real password")


def _jwt_claims(token: str) -> dict:
    """Decode a JWT payload without verifying it — we only need display fields
    (full_name/email). The platform already validated the credentials for us."""
    try:
        part = token.split(".")[1]
        part += "=" * (-len(part) % 4)
        return json.loads(base64.urlsafe_b64decode(part))
    except Exception:
        return {}


def _platform_login(email: str, password: str) -> dict | None:
    """Delegate authentication to the main platform (auth_service via gateway).
    Returns the platform's JSON (access_token, user_info, ...) on success, else None.

    Stage 3: only when WorkflowHub sign-in is on (routers.platform_sso.enabled). On a standalone
    server the password typed for an unknown email used to be sent to PLATFORM_LOGIN_URL's default
    LAN address, and any answer there could create an account."""
    from app.routers import platform_sso
    if not platform_sso.enabled() or not (settings.PLATFORM_LOGIN_URL or "").strip():
        return None
    try:
        r = httpx.post(
            settings.PLATFORM_LOGIN_URL,
            json={"email": email, "password": password},
            timeout=8,
        )
    except httpx.HTTPError:
        return None
    if r.status_code in (200, 201, 202):
        try:
            return r.json()
        except ValueError:
            return None
    return None


def _new_session(db: Session, employee: Employee, request: Request | None,
                 method: str | None = None) -> tuple[str, RefreshToken]:
    """Create and persist a refresh token: (the RAW value, its row).

    The raw string is handed to the client and immediately forgotten here —
    only its hash lives in the database. Phase 17 A: the row also says where
    the session is (device, country) for "Where you're signed in".
    """
    raw = generate_refresh_token()
    w = login_security.where(request)
    now = datetime.utcnow()
    row = RefreshToken(
        employee_id=employee.id,
        token_hash=hash_refresh_token(raw),
        expires_at=refresh_token_expiry(),
        ip_address=w["ip"],
        user_agent=((request.headers.get("user-agent") or "")[:400] or None) if request else None,
        device=w["device"], country=w["country"], method=method,
        started_at=now, last_used_at=now,
    )
    db.add(row)
    db.commit()
    return raw, row


def _mint_refresh(db: Session, employee: Employee, request: Request | None, method: str | None = None) -> str:
    return _new_session(db, employee, request, method)[0]


def _access_token(employee: Employee, session_id: int | None) -> str:
    # sid: which session (refresh token) this access token belongs to, so the
    # sessions list can say "this device"
    claims = {"sub": str(employee.id), "role": employee.role}
    if session_id:
        claims["sid"] = session_id
    return create_access_token(claims)


def _issue(db: Session, employee: Employee, request: Request | None = None, *,
           method: str | None = None, extra: dict | None = None) -> TokenResponse:
    """The single place a session is minted (password, MFA, WorkflowHub SSO, OIDC).

    `method` (Phase 17 A) labels the sign-in in the history and the sessions list:
    password, mfa, recovery, device, sso. SSO callers may leave it out. `extra`
    adds the optional TokenResponse fields (device_token, recovery_codes, ...)."""
    refresh, row = _new_session(db, employee, request, method)
    token = _access_token(employee, row.id)
    # Roadmap 18 D: a password-type sign-in with an email not verified yet is asked to verify it (not blocked)
    from app.services.password_links import email_ready
    if method in _ASK_VERIFY and employee.email and employee.has_email and not employee.email_verified_at \
            and email_ready():                                    # no mail server: nothing to send the code
        extra = {"verify_email": True, **(extra or {})}
    log_action(
        db, LOGIN, employee.id,
        {"email": employee.email, "role": employee.role, **({"method": method} if method else {})},
        request=request, resource_type="session", resource_id=employee.id,
    )
    login_security.on_success(db, employee, request, method)
    return TokenResponse(
        access_token=token,
        refresh_token=refresh,
        token_type="bearer",
        expires_in=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        employee_id=employee.id,
        role=employee.role,
        name=employee.name,
        must_change_password=bool(employee.must_change_password),
        alumni=not employee.is_active,      # login lets an inactive account in only as alumni
        **(extra or {}),
    )


_ASK_VERIFY = ("password", "mfa", "mfa_code", "recovery", "device", "code")


def _locked(db: Session, employee: Employee | None, request: Request, login_id: str | None, method: str = "password",
            wait: bool = False):
    """Refuse a locked account on this address (423), or with `wait` a try too soon after the last wrong
    ones (429), before looking at the password or the code. No account: the same answers."""
    minutes, seconds = login_security.check_lock(db, employee, request, login_id)
    if minutes:
        log_failure(db, LOGIN_FAILED, employee.id if employee else None, request=request, resource_type="session",
                    details={"email": login_id, "reason": "locked"})
        login_security.log_event(db, employee, login_id, False, reason="locked", method=method, request=request)
        raise HTTPException(status_code=status.HTTP_423_LOCKED, detail=login_security.locked_text(minutes))
    if wait and seconds:
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail=login_security.wait_text(seconds),
                            headers={"Retry-After": str(seconds)})


def _after_password(db: Session, employee: Employee, request: Request, device_token: str | None):
    """The password was right. Phase 17 A: the second step, when there is one.

    - MFA on: a remembered device signs straight in; otherwise the code is asked (roadmap 18 A:
      by the person's default way, the authenticator or a code to the verified email and phone).
    - HR-type account without MFA, past its grace period: set it up now (either way, or the
      authenticator when HR must use it).
    - HR-type account still in its grace period: signed in, told the day it starts.
    """
    if login_security.password_expired(db, employee) and not employee.must_change_password:
        employee.must_change_password = True             # the existing "set a new password first" screen
        db.commit()
    need = login_security.requirement(db, employee, start=True)
    if mfa.is_enabled(db, employee):
        if login_security.requirement_met(db, employee, need) and mfa.device_ok(db, employee, device_token):
            return _issue(db, employee, request, method="device")
        return _challenge(db, employee, request)
    if need["required"] and need["enforced"]:
        return _setup_challenge(db, employee, need)
    extra = {"mfa_setup_due": need["due"].date().isoformat()} if need["required"] and need["due"] else None
    return _issue(db, employee, request, method="password", extra=extra)


def _send_mfa_code(db: Session, employee: Employee, request: Request | None, raise_errors: bool = False) -> dict:
    """The 2-step code to the verified email and phone: {code_to, resend_after} or {code_error}."""
    try:
        out = login_codes.send_person(db, employee, "mfa", request)
        return {"code_to": out["to"], "resend_after": out["resend_after"]}
    except StarletteHTTPException as err:
        if raise_errors:
            raise
        db.rollback()
        wait = (err.headers or {}).get("Retry-After")
        return {"code_error": err.detail if isinstance(err.detail, str) else "The code could not be sent now.",
                "resend_after": int(wait) if wait and str(wait).isdigit() and int(wait) <= 60 else None}


def _usable_methods(db: Session, employee: Employee) -> list[str]:
    """The ways set up that work now (the code needs a verified address), the default first."""
    return [m for m in mfa.methods(db, employee) if m != "code" or login_codes.mfa_destinations(db, employee)]


def _challenge(db: Session, employee: Employee, request: Request | None, method: str | None = None) -> MfaChallenge:
    methods = _usable_methods(db, employee)
    method = method if method in methods else (methods[0] if methods else None)
    out = {"mfa_token": mfa.mfa_token(employee, setup=False), "setup_required": False, "name": employee.name,
           "methods": methods, "method": method, "recovery": mfa.codes_left(db, employee) > 0}
    if method == "code":
        out.update(_send_mfa_code(db, employee, request))
    elif not methods:
        out["code_error"] = ("Your email or phone is not verified any more, so no code can be sent. "
                             "Use a recovery code, or ask HR to reset your two-step sign-in.")
    return MfaChallenge(**out)


def _setup_challenge(db: Session, employee: Employee, need: dict) -> MfaChallenge:
    """HR past the grace period: set up two-step sign-in now: the authenticator, or (unless HR must use
    the authenticator) codes to a verified email / phone."""
    methods = ["app"] if need.get("app_only") else ["app", "code"]
    contacts = None
    if "code" in methods:
        v = login_codes.contacts_view(db, employee)
        contacts = {k: v[k] for k in ("email", "email_verified", "phone", "phone_verified")}
    return MfaChallenge(mfa_token=mfa.mfa_token(employee, setup=True), setup_required=True, name=employee.name,
                        setup_methods=methods, contacts=contacts)


def _still_allowed(db: Session, employee: Employee) -> None:
    """Between the password and the code, the account may have been disabled."""
    from app.services import exits
    if not employee.is_active and not exits.is_alumni(db, employee):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Account is disabled")


@router.post("/login", response_model=TokenResponse | MfaChallenge)
@limiter.limit(settings.LOGIN_RATE_LIMIT)
def login(payload: LoginRequest, request: Request, db: Session = Depends(get_db)):
    # Phase 8 A: an employee code (no "@") signs in the same way as an email
    if "@" in payload.email:
        employee = db.query(Employee).filter(Employee.email == payload.email).first()
    else:
        employee = db.query(Employee).filter(Employee.employee_code == payload.email).first()

    def _deny(reason: str, code: int, detail: str, event: bool = True):
        # Every rejected login is recorded with the source IP, so repeated
        # attempts against one account are visible in /audit/security-events.
        log_failure(
            db, LOGIN_FAILED,
            employee.id if employee else None,
            request=request, resource_type="session",
            details={"email": payload.email, "reason": reason},
        )
        if event:                                         # Phase 17 A: the sign-in history
            login_security.log_event(db, employee, payload.email, False, reason=reason,
                                     method="password", request=request)
        raise HTTPException(status_code=code, detail=detail)

    # The desktop attendance agent signs in as the employee even in HR-only
    # mode; the token it gets reaches nothing but attendance logging (see
    # dependencies.AGENT_ONLY_PATHS), so this header grants no portal access.
    is_agent = request.headers.get("x-client") == "desktop-agent"

    def _wrong(reason: str):
        # 2026-12-08 sweep: one answer for every failed sign-in, an account or not (also the lock)
        locked = login_security.record_failure(db, employee, request, payload.email, reason)
        if locked:
            _deny("locked_now", status.HTTP_423_LOCKED, login_security.locked_text(locked), event=False)
        _deny(reason, status.HTTP_401_UNAUTHORIZED, login_security.BAD_LOGIN, event=False)

    _locked(db, employee, request, payload.email, wait=True)

    # Roadmap 18 C: sign-in by email only for accounts on the allowed email domains. Others get the
    # answer of a wrong password (the password is still checked: the same time, and HR is told only
    # when it was the person). The employee code is not an email sign-in: unaffected.
    if "@" in payload.email:
        domains = login_security.allowed_domains(db)
        if domains and not login_security.email_allowed(db, payload.email, domains):
            right = verify_password(payload.password, employee.hashed_password if employee else _DUMMY_HASH)
            if employee is not None and right:
                login_security.tell_hr_outside_domain(db, employee)
            _wrong("domain_not_allowed")

    def _portal_gate(emp: Employee):
        from app.services import exits
        alumni = not emp.is_active and exits.is_alumni(db, emp)        # Phase 13: payslips and letters only
        if emp.access_requested_at is not None and not emp.is_active and not alumni:
            _deny("access_pending", status.HTTP_403_FORBIDDEN, portal_access_error(emp))
        if not emp.is_active and not alumni:
            _deny("account_disabled", status.HTTP_403_FORBIDDEN, "Account is disabled")
        if settings.hr_only and emp.role != "admin" and not is_agent and portal_access_error(emp):   # 68: CCTV staff pass
            _deny("portal_hr_only", status.HTTP_403_FORBIDDEN, portal_access_error(emp))

    # 1) An existing HR account signs in with its own HR password, and only that.
    #    WorkflowHub is never consulted for it: a wrong password fails at once
    #    (no wait on the platform), and a platform password can never replace
    #    the HR one. Someone who only ever had a random password (face-enrolled
    #    or SSO-created) gets a real one from an HR Head: PUT /employees/{id}/password.
    if employee is not None:
        # Phase 17 A: 5 wrong tries lock the account (on that address, 2026-12-08) for 15 minutes; a
        # locked account is refused even with the right password (checked above).
        # Roadmap 20: invited, no password yet: the same answer as a wrong password (the words say what to do)
        pending = employee.password_pending_at is not None and employee.is_active
        right = verify_password(payload.password, _DUMMY_HASH if pending else employee.hashed_password)
        if pending or not right:
            _wrong("password_not_set" if pending else "wrong_password")
        from app.services import sso as sso_svc                    # Phase 17 B (after the password: no email probing)
        from app.services.company_profile import answer_for, signin_refuses as company_signin_refuses, way_works
        if sso_svc.sign_in_blocked(db, employee):
            _deny("scim_blocked", status.HTTP_403_FORBIDDEN, "Your account was turned off by your company's identity provider. Ask HR.")
        if sso_svc.password_login_blocked(db, employee):
            _deny("password_sign_in_off", status.HTTP_403_FORBIDDEN, "Sign in with your company account (single sign-on) on this page.")
        if company_signin_refuses(db, employee, "password"):         # 53: the company's sign-in ways; HR keeps passwords
            ways = answer_for(db, employee, "signin")
            use = " or ".join(w for k, w in (("otp", "a code sent to you"), ("sso", "your company account (Google or Microsoft)")) if k in ways and way_works(db, k))
            _deny("company_password_off", status.HTTP_403_FORBIDDEN, f"Your company does not use passwords. Sign in with {use}.")
        _portal_gate(employee)
        return _after_password(db, employee, request, payload.device_token)

    # 2) No HR account for this email: a WorkflowHub user signing in here for
    #    the first time. Their platform credentials create the account.
    # Stage 3: the same bcrypt work as a wrong password, so the answer time doesn't tell which
    # emails / employee codes have an account
    verify_password(payload.password, _DUMMY_HASH)
    if "@" not in payload.email:                       # an unknown employee code
        _wrong("invalid_credentials")
    platform = _platform_login(payload.email, payload.password)
    if platform is None:
        _wrong("invalid_credentials")

    if settings.hr_only:
        # A platform account alone is not HR access: nothing is created.
        _deny("portal_hr_only", status.HTTP_403_FORBIDDEN,
              "You don't have access to the HR portal yet. Use Request access, "
              "or ask an HR Head to add you.")

    claims = _jwt_claims(platform.get("access_token", ""))
    info = platform.get("user_info") or {}
    name = claims.get("full_name") or info.get("name") or info.get("full_name") or payload.email.split("@")[0]
    from app.services.location_service import joining_today
    employee = Employee(
        name=name,
        email=payload.email,
        hashed_password=hash_password(payload.password),
        join_date=joining_today(),                      # roadmap 22: never a blank joining day
        role="employee",
        is_active=True,
        profile_complete=False,
    )
    db.add(employee)
    db.commit()
    db.refresh(employee)

    return _issue(db, employee, request, method="password")


# ─────────────────────────────────────────────────────────────── Phase 17 A: the second step

@router.post("/mfa/verify", response_model=TokenResponse | MfaChallenge)
@limiter.limit(settings.LOGIN_RATE_LIMIT)
def mfa_verify(payload: MfaVerifyRequest, request: Request, db: Session = Depends(get_db)):
    """The code from the authenticator app, the code sent to the email / phone (method "code"), or a
    recovery code, after the password. Wrong codes count towards the lock like wrong passwords.
    Roadmap 18: an HR person who still has to set up the authenticator (HR must use it) gets the
    set-up challenge after the right code instead of tokens."""
    employee, setup = mfa.read_mfa_token(db, payload.mfa_token)
    if setup:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Set up two-step sign-in first.")
    _still_allowed(db, employee)
    login_id = employee.email or employee.employee_code
    _locked(db, employee, request, login_id, method="mfa", wait=True)
    if not mfa.is_enabled(db, employee):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Set up two-step sign-in first.")
    code, recovery = (payload.code or "").strip(), (payload.recovery_code or "").strip()
    method = payload.method or ("app" if mfa.has_app(db, employee) else "code")
    field = "recovery_code" if recovery and not code else "code"
    if not code and not recovery:
        raise login_security._err(field, "Enter the 6-digit code" if method == "code"
                                  else "Enter the 6-digit code from your authenticator app")
    if field == "code" and method == "code":
        if not mfa.has_code(db, employee):
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Codes by email and phone are not set up.")
        login_codes.check_person(db, employee, "mfa", code, request, count_failure=True)   # raises when wrong
        used = "mfa_code"
    else:
        if field == "code" and not mfa.has_app(db, employee):
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="The authenticator app is not set up.")
        used = mfa.check_any(db, employee, code=code or None, recovery_code=recovery or None)
    if used is None:
        locked = login_security.record_failure(db, employee, request, login_id, "wrong_code", method="mfa")
        log_failure(db, LOGIN_FAILED, employee.id, request=request, resource_type="session",
                    details={"email": login_id, "reason": "locked_now" if locked else "wrong_code"})
        if locked:
            raise HTTPException(status_code=status.HTTP_423_LOCKED, detail=login_security.locked_text(locked))
        raise login_security._err(field, "That code is not right. Try the newest code from the app."
                                  if field == "code" else "That recovery code is not right, or was used already.")
    need = login_security.requirement(db, employee)
    if need["required"] and not login_security.requirement_met(db, employee, need) and need["enforced"]:
        return _setup_challenge(db, employee, need)       # HR must use the authenticator: set it up now
    extra = {}
    if need["required"] and need["due"] and not login_security.requirement_met(db, employee, need):
        extra["mfa_setup_due"] = need["due"].date().isoformat()
    if payload.remember_device:
        w = login_security.where(request)
        extra["device_token"] = mfa.remember_device(db, employee, w["device"], w["ip"])
    if used == "recovery":
        extra["recovery_codes_left"] = mfa.codes_left(db, employee)
    return _issue(db, employee, request, method=used, extra=extra)


@router.post("/mfa/challenge/method")
@limiter.limit(settings.LOGIN_RATE_LIMIT)
def mfa_challenge_method(payload: MfaMethodRequest, request: Request, db: Session = Depends(get_db)):
    """Roadmap 18 A: "Use another way" during the second step, and "Send a new code" for the code way.
    {method, code_to, resend_after}; 429 (Retry-After) within 60 s of the last code."""
    employee, setup = mfa.read_mfa_token(db, payload.mfa_token)
    if setup:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Set up two-step sign-in first.")
    _still_allowed(db, employee)
    _locked(db, employee, request, employee.email or employee.employee_code, method="mfa")
    if payload.method not in mfa.methods(db, employee):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="That way is not set up for your account.")
    out = {"method": payload.method}
    if payload.method == "code":
        out.update(_send_mfa_code(db, employee, request, raise_errors=True))
    return out


@router.post("/mfa/setup/code/send")
@limiter.limit(settings.LOGIN_RATE_LIMIT)
def mfa_setup_code_send(payload: MfaCodeSetupSend, request: Request, db: Session = Depends(get_db)):
    """Roadmap 18 A: HR past the grace period choosing codes instead of the authenticator: a code to
    the email or phone on record, to prove it. {sent, resend_after, expires_in, to}."""
    employee, setup = mfa.read_mfa_token(db, payload.mfa_token)
    if not setup:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Two-step sign-in is already set up.")
    _still_allowed(db, employee)
    _locked(db, employee, request, employee.email or employee.employee_code, method="mfa")
    if login_security.requirement(db, employee).get("app_only"):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="HR accounts must use the authenticator app.")
    return login_codes.send_person(db, employee, "verify", request, kind=payload.channel)


@router.post("/mfa/setup/code/confirm", response_model=TokenResponse)
@limiter.limit(settings.LOGIN_RATE_LIMIT)
def mfa_setup_code_confirm(payload: MfaCodeSetupConfirm, request: Request, db: Session = Depends(get_db)):
    """The right code verifies that address, turns codes on as the two-step way, and signs in; the
    recovery codes come back once (when the person had none)."""
    employee, setup = mfa.read_mfa_token(db, payload.mfa_token)
    if not setup:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Two-step sign-in is already set up.")
    _still_allowed(db, employee)
    _locked(db, employee, request, employee.email or employee.employee_code, method="mfa")
    if login_security.requirement(db, employee).get("app_only"):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="HR accounts must use the authenticator app.")
    login_codes.check_person(db, employee, "verify", payload.code, request, kind=payload.channel, count_failure=True)
    codes = mfa.enable_code(db, employee)
    log_action(db, "mfa_enabled", employee.id, {"during": "sign_in", "method": "code", "verified": payload.channel},
               request=request, resource_type="employee", resource_id=employee.id)
    extra = {"recovery_codes": codes} if codes else {}
    if payload.remember_device:
        w = login_security.where(request)
        extra["device_token"] = mfa.remember_device(db, employee, w["device"], w["ip"])
    return _issue(db, employee, request, method="mfa_code", extra=extra)


@router.post("/mfa/setup/start")
@limiter.limit(settings.LOGIN_RATE_LIMIT)
def mfa_setup_start(payload: MfaTokenRequest, request: Request, db: Session = Depends(get_db)):
    """HR without an authenticator, past the grace period: the QR code, during sign-in."""
    employee, setup = mfa.read_mfa_token(db, payload.mfa_token)
    if not setup:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Two-step sign-in is already set up.")
    _still_allowed(db, employee)
    _locked(db, employee, request, employee.email, method="mfa")
    return mfa.start_setup(db, employee)


@router.post("/mfa/setup/confirm", response_model=TokenResponse)
@limiter.limit(settings.LOGIN_RATE_LIMIT)
def mfa_setup_confirm(payload: MfaSetupConfirmRequest, request: Request, db: Session = Depends(get_db)):
    """The first code turns two-step sign-in on and signs in; the recovery codes come back once."""
    employee, setup = mfa.read_mfa_token(db, payload.mfa_token)
    if not setup:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Two-step sign-in is already set up.")
    _still_allowed(db, employee)
    _locked(db, employee, request, employee.email, method="mfa")
    codes = mfa.confirm_setup(db, employee, payload.code)
    mfa.state(db, employee).mfa_default = "app"          # roadmap 18: set up at sign-in = the way asked first
    db.commit()
    log_action(db, "mfa_enabled", employee.id, {"during": "sign_in"}, request=request,
               resource_type="employee", resource_id=employee.id)
    extra = {"recovery_codes": codes}
    if payload.remember_device:
        w = login_security.where(request)
        extra["device_token"] = mfa.remember_device(db, employee, w["device"], w["ip"])
    return _issue(db, employee, request, method="mfa", extra=extra)


@router.post("/change-password", response_model=TokenResponse)
@limiter.limit(settings.LOGIN_RATE_LIMIT)
def change_password(
    payload: ChangePasswordRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: Employee = Depends(get_current_user),
):
    """Change your own password. Signs out every other session, and returns a
    fresh session for this one so the person stays signed in here."""
    if not verify_password(payload.current_password, current_user.hashed_password):
        log_failure(db, PASSWORD_CHANGE_FAILED, current_user.id, request=request,
                    resource_type="employee", resource_id=current_user.id,
                    details={"reason": "wrong_current_password"})
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Current password is incorrect")
    if payload.new_password == payload.current_password:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST,
                            detail="The new password must be different from the current one")

    current_user.hashed_password = hash_password(payload.new_password)
    current_user.must_change_password = False          # Phase 8 A: the temporary one is gone
    login_security.password_changed(db, current_user)  # Phase 17 A: the optional expiry restarts
    revoked = revoke_all_sessions(db, current_user.id)
    db.commit()
    log_action(db, PASSWORD_CHANGED, current_user.id, {"other_sessions_revoked": revoked},
               request=request, resource_type="employee", resource_id=current_user.id)

    raw, row = _new_session(db, current_user, request, "password")
    return TokenResponse(
        access_token=_access_token(current_user, row.id),
        refresh_token=raw,
        token_type="bearer",
        expires_in=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        employee_id=current_user.id,
        role=current_user.role,
        name=current_user.name,
    )


# ─────────────────────────────────────────────────────────────── roadmap 17: a code instead of a password

def _code_tokens(db: Session, out: dict, request: Request):
    """verify / choose answered: tokens for one person, or the next step as it is."""
    emp = out.get("employee")
    if emp is None:
        return out
    login_codes.before_code_sign_in(db, emp)
    return _issue(db, emp, request, method="code")


@router.post("/code/send")
@limiter.limit("10/minute")
def code_send(payload: CodeSendRequest, request: Request, db: Session = Depends(get_db)):
    """A one-time code to the phone (WhatsApp, then SMS) or the email. The same answer whether or
    not the login belongs to an account: {sent, resend_after, expires_in}."""
    return login_codes.send(db, payload.login, payload.purpose, request)


@router.post("/code/verify")
@limiter.limit(settings.LOGIN_RATE_LIMIT)
def code_verify(payload: CodeVerifyRequest, request: Request, db: Session = Depends(get_db)):
    """purpose login: tokens (as /login), or {choose, choice_token} for a shared phone.
    purpose reset: {reset_token}; an HR account first answers {mfa_required} and then needs
    mfa_code (or recovery_code) with the same code."""
    out = login_codes.verify(db, payload.login, payload.code, payload.purpose, request,
                             mfa_code=payload.mfa_code, recovery_code=payload.recovery_code)
    return _code_tokens(db, out, request)


@router.post("/code/choose")
@limiter.limit(settings.LOGIN_RATE_LIMIT)
def code_choose(payload: CodeChooseRequest, request: Request, db: Session = Depends(get_db)):
    """A shared phone: the person picked from the list (first name + employee code)."""
    return _code_tokens(db, login_codes.choose(db, payload.choice_token, payload.employee_id, request), request)


@router.post("/password/reset")
@limiter.limit(settings.LOGIN_RATE_LIMIT)
def password_reset_by_code(payload: CodeResetRequest, request: Request, db: Session = Depends(get_db)):
    """Forgot password: the new password with the reset token from /code/verify. Every session
    ends, the lock is cleared, it is audited and the person is told. Then they sign in."""
    login_codes.reset_password(db, payload.reset_token, payload.new_password, request)
    return {"reset": True}


def revoke_all_sessions(db: Session, employee_id: int) -> int:
    """Revoke every live refresh token of an employee (caller commits)."""
    live = db.query(RefreshToken).filter(
        RefreshToken.employee_id == employee_id,
        RefreshToken.revoked_at.is_(None),
    ).all()
    now = datetime.utcnow()
    for t in live:
        t.revoked_at = now
    return len(live)


def _official_email(db: Session, email: str) -> None:
    """Roadmap 18 C: registration only with an email on the allowed domains (any when none are set),
    never the internal no-email address."""
    from app.models.employee import NO_EMAIL_DOMAIN
    if login_security.domain_of(email) == NO_EMAIL_DOMAIN or not login_security.email_allowed(db, email):
        raise login_security._err("email", "Use your company email address")


@router.post("/register/start")
@limiter.limit(settings.REGISTER_RATE_LIMIT)
def register_start(payload: RegisterStartRequest, request: Request, db: Session = Depends(get_db)):
    """Roadmap 18 D, registration step 1: a 6-digit code to the email typed. The same answer whether
    or not an account has this email: {sent, resend_after, expires_in}."""
    if not settings.ALLOW_SIGNUP:
        raise HTTPException(status_code=403, detail="Self sign-up is turned off. Ask your HR Head for an account.")
    email = payload.email.lower()
    _official_email(db, email)
    return login_codes.send_register(db, email, request, lang=payload.lang)


@router.post("/register", status_code=status.HTTP_201_CREATED)
@limiter.limit(settings.REGISTER_RATE_LIMIT)
def register(payload: RegisterRequest, request: Request, response: Response,
             db: Session = Depends(get_db)):
    """Self-service from the login page. What it creates depends on PORTAL_MODE.

    hr_only   — an ACCESS REQUEST (202): an inactive HR account that nobody can
                use until an existing HR Head approves it. The details are kept
                so the approver can see who is asking.
    all_roles — an Employee account (201), signed straight in. Always role=
                employee, whatever is sent; salary, manager and promotion come
                from the HR Head later.
    Roadmap 18 D: only with the code sent to the email (/auth/register/start): nothing is made
    before the right code, and the email is then verified. Roadmap 18 C: a company email only.
    Rate limited like login, and audited either way.
    """
    if not settings.ALLOW_SIGNUP:
        raise HTTPException(status_code=403, detail="Self sign-up is turned off. Ask your HR Head for an account.")

    email = payload.email.lower()
    _official_email(db, email)
    if not (payload.code or "").strip():
        raise login_security._err("code", "Enter the 6-digit code we sent to your email")
    code_row = login_codes.check_register(db, email, payload.code)      # 422 on "code" when wrong
    existing = db.query(Employee).filter(Employee.email == email).first()
    if existing is not None:
        login_codes.register_done(db, code_row, None)
        if existing.access_requested_at is not None and not existing.is_active:
            raise HTTPException(status_code=400, detail="A request for this email is already waiting for HR Head approval.")
        raise HTTPException(status_code=400, detail="An account with this email already exists. Sign in instead.")

    pending = settings.hr_only
    from app.services.location_service import joining_today
    employee = Employee(
        name=payload.name,
        email=email,
        hashed_password=hash_password(payload.password),
        join_date=joining_today(),                      # roadmap 22
        role="admin" if pending else "employee",
        phone=payload.phone,
        designation=(payload.designation or "").strip() or None,
        is_active=not pending,
        access_requested_at=datetime.utcnow() if pending else None,
        profile_complete=False,
        email_verified_at=datetime.utcnow(),
    )
    db.add(employee)
    db.flush()
    department_service.assign_by_name(db, employee, payload.department, commit=False)
    db.commit()
    db.refresh(employee)
    login_codes.register_done(db, code_row, employee)
    log_action(db, "access_requested" if pending else "account_registered", employee.id,
               {"email": employee.email, "department": employee.department, "email_verified": True},
               request=request, resource_type="employee", resource_id=employee.id)

    if pending:
        response.status_code = status.HTTP_202_ACCEPTED
        return {
            "status": "pending",
            "message": "Request sent. An HR Head needs to approve it before you can sign in.",
            "email": employee.email,
        }
    return _issue(db, employee, request)


DEMO_EMAILS = ("admin@company.com", "carol@company.com", "alice@company.com", "bob@company.com")


def _demo_accounts(db: Session) -> list[dict]:
    """The demo logins as they are now (name, role, job), so the login page never shows stale details."""
    try:
        people = db.query(Employee).filter(Employee.email.in_(DEMO_EMAILS), Employee.is_active == True).all()  # noqa: E712
    except Exception:  # noqa: BLE001
        db.rollback()
        return []
    out = []
    for e in sorted(people, key=lambda p: DEMO_EMAILS.index(p.email)):
        team = db.query(Employee).filter(Employee.reporting_manager_id == e.id, Employee.is_active == True).count()  # noqa: E712
        job = ", ".join(x for x in (e.designation, e.department) if x)
        detail = f"{job} · {team} report to them" if team else job
        out.append({"email": e.email, "name": e.name, "role": e.role, "detail": detail})
    return out


@router.get("/portal-config")
def portal_config(db: Session = Depends(get_db)):
    """What the login page needs before anyone is signed in. Public."""
    try:                                   # roadmap 17: the "Code on my phone" tab, "Forgot password?"
        otp_login, password_reset = login_codes.login_enabled(db), login_codes.reset_enabled(db)
    except Exception:                      # an old database without the settings: both off
        db.rollback()
        otp_login = password_reset = False
    return {"portal_mode": "hr_only" if settings.hr_only else "all_roles",
            "allow_signup": settings.ALLOW_SIGNUP,
            # The login page lists the demo logins only when they exist.
            "demo_mode": settings.DEMO_MODE,
            "demo_accounts": _demo_accounts(db) if settings.DEMO_MODE else [],
            "otp_login": otp_login, "password_reset": password_reset,
            # roadmap 18: registration asks for a code sent to the email; the company email domains (a hint)
            "register_code": True, "email_domains": login_security.allowed_domains(db)}


@router.get("/signup-config")
def signup_config(db: Session = Depends(get_db)):
    """Kept for older frontends; see /portal-config."""
    return portal_config(db)


def _custom_as(db: Session, user: Employee) -> str | None:
    """28 K: how a custom-role HR person sees pages outside their areas: as a manager (people report to them)
    or an employee. None for everyone else."""
    if user.role != "admin" or not user.hr_access_role_id:
        return None
    team = db.query(Employee.id).execution_options(skip_scope=True).filter(
        Employee.reporting_manager_id == user.id, Employee.is_active == True).first()  # noqa: E712
    return "manager" if team else "employee"


@router.get("/me")
def me(
    current_user: Employee = Depends(get_current_user),
    permissions: list[str] = Depends(current_permissions),
    db: Session = Depends(get_db),
):
    """Identity + effective permissions for the caller.

    The frontend gates its UI on `permissions` rather than on the role string,
    so adding a role later needs no client change.
    """
    return {
        "id": current_user.id,
        "name": current_user.name,
        "email": current_user.email,
        "role": current_user.role,
        "department": current_user.department,
        "designation": current_user.designation,
        "profile_complete": current_user.profile_complete,
        "language": current_user.language,      # Phase 7 C: their screens' language
        "phone": current_user.phone,
        "whatsapp_opt_in": bool(current_user.whatsapp_opt_in),   # Phase 7 B
        "employee_code": current_user.employee_code,             # Phase 8 A
        "has_email": current_user.has_email,
        "must_change_password": bool(current_user.must_change_password),
        "permissions": [] if not current_user.is_active else permissions,
        "custom_as": _custom_as(db, current_user),                 # 28 K: a page outside the role's areas
        "alumni": not current_user.is_active,                     # Phase 13: a former employee's read-only login
        "employment_status": current_user.employment_status,
        "last_working_day": current_user.last_working_day.isoformat() if current_user.last_working_day else None,
        # Phase 17 A: two-step sign-in (details and settings: /security/me)
        "mfa_enabled": mfa.is_enabled(db, current_user),
        "mfa_required": login_security.requirement(db, current_user)["required"],
        # Roadmap 18: the two-step ways set up (default first) and the verified marks
        "mfa_methods": mfa.methods(db, current_user),
        "email_verified": bool(current_user.has_email and current_user.email_verified_at),
        "phone_verified": bool(current_user.phone and current_user.phone_verified_at),
        "photo": profile_photo.version(current_user),
    }


REFRESH_GRACE_SECONDS = 10


def _just_rotated(db: Session, presented: RefreshToken, request: Request) -> bool:
    """A token rotated seconds ago, from the same address, whose session is still live: another tab of
    the same browser refreshed first. Refused (409) without ending the person's sessions."""
    if presented.replaced_by is None or presented.revoked_at is None:
        return False
    if (datetime.utcnow() - presented.revoked_at).total_seconds() > REFRESH_GRACE_SECONDS:
        return False
    successor = db.get(RefreshToken, presented.replaced_by)
    if successor is None or successor.ip_address != login_security.client_ip(request):
        return False
    head, hops = successor, 0
    while head is not None and head.replaced_by is not None and hops < 10:
        head, hops = db.get(RefreshToken, head.replaced_by), hops + 1
    return head is not None and head.revoked_at is None


def second_step(db: Session, employee: Employee, request: Request | None) -> MfaChallenge | None:
    """2026-12-08 sweep: single sign-on keeps HR's two-step rule. When the policy asks HR for two-step
    sign-in: the code (or its set-up, once enforced) after the identity provider. None: tokens next."""
    need = login_security.requirement(db, employee, start=True)
    if not need["required"]:
        return None
    if mfa.is_enabled(db, employee):
        return _challenge(db, employee, request)
    if need["enforced"]:
        return _setup_challenge(db, employee, need)
    return None


@router.post("/refresh", response_model=TokenResponse)
@limiter.limit(settings.REFRESH_RATE_LIMIT)
def refresh(payload: RefreshRequest, request: Request, db: Session = Depends(get_db)):
    """Exchange a refresh token for a new access token, rotating the refresh token.

    The presented token is always consumed. Replaying an already-rotated token
    means someone is holding a copy they shouldn't — so that case revokes every
    live token for the account rather than just refusing the one request.
    """
    presented = db.query(RefreshToken).filter(
        RefreshToken.token_hash == hash_refresh_token(payload.refresh_token)
    ).first()

    if presented is None:
        log_failure(db, "refresh_failed", None, request=request,
                    details={"reason": "unknown_token"})
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid refresh token")

    # A token that was ended on purpose (sign-out, password change, HR reset)
    # has no successor. Presenting it is just a stale session, not theft: refuse
    # it, without revoking the person's other, legitimate sessions.
    if presented.revoked_at is not None and presented.replaced_by is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED,
                            detail="Session ended — please sign in again")

    # Reuse of a rotated token — treat as compromise, not as a mistake.
    if presented.revoked_at is not None:
        if _just_rotated(db, presented, request):           # two tabs at once: not theft
            raise HTTPException(status_code=status.HTTP_409_CONFLICT,
                                detail="This session was just refreshed in another tab")
        live = db.query(RefreshToken).filter(
            RefreshToken.employee_id == presented.employee_id,
            RefreshToken.revoked_at.is_(None),
        ).all()
        for t in live:
            t.revoked_at = datetime.utcnow()
        db.commit()
        log_failure(db, "refresh_reuse_detected", presented.employee_id, request=request,
                    resource_type="refresh_token", resource_id=presented.id,
                    details={"reason": "revoked_token_replayed",
                             "sessions_revoked": len(live)})
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED,
                            detail="Refresh token reuse detected — please sign in again")

    if presented.expires_at <= datetime.utcnow():
        log_failure(db, "refresh_failed", presented.employee_id, request=request,
                    details={"reason": "expired"})
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Refresh token expired")

    employee = db.query(Employee).filter(Employee.id == presented.employee_id).first()
    from app.services import exits
    if employee is None or (not employee.is_active and not exits.is_alumni(db, employee)):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Account is disabled")
    blocked = portal_access_error(employee)
    if blocked:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=blocked)
    from app.services import sso as sso_svc                        # Phase 17 B: turned off by SCIM
    if sso_svc.sign_in_blocked(db, employee):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN,
                            detail="Your account was turned off by your company's identity provider. Ask HR.")

    # Rotate: retire the presented token, mint its successor. The session's
    # device, country and start carry over; "last active" is now.
    new_raw = generate_refresh_token()
    now = datetime.utcnow()
    successor = RefreshToken(
        employee_id=employee.id,
        token_hash=hash_refresh_token(new_raw),
        expires_at=refresh_token_expiry(),
        ip_address=login_security.client_ip(request) or presented.ip_address,
        user_agent=presented.user_agent,
        device=presented.device, country=presented.country, method=presented.method,
        started_at=presented.started_at or presented.created_at, last_used_at=now,
    )
    db.add(successor)
    db.flush()                      # need successor.id for the chain link
    presented.revoked_at = datetime.utcnow()
    presented.replaced_by = successor.id
    db.commit()

    return TokenResponse(
        access_token=_access_token(employee, successor.id),
        refresh_token=new_raw,
        token_type="bearer",
        expires_in=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        employee_id=employee.id,
        role=employee.role,
        name=employee.name,
    )


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(
    payload: RefreshRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: Employee = Depends(get_current_user),
):
    """Revoke the presented refresh token.

    Scoped to the caller's own tokens so a leaked token value cannot be used to
    sign somebody else out.
    """
    token = db.query(RefreshToken).filter(
        RefreshToken.token_hash == hash_refresh_token(payload.refresh_token),
        RefreshToken.employee_id == current_user.id,
    ).first()

    if token and token.revoked_at is None:
        token.revoked_at = datetime.utcnow()
        db.commit()

    log_action(db, LOGOUT, current_user.id, {}, request=request, resource_type="session")
    return None
