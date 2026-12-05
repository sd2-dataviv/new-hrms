"""Platform SSO — exchange a WorkflowHub platform token for an HR session.

ONE endpoint, POST /api/auth/platform-session. It is the password-less twin of
`/api/auth/login`: instead of an email and password it takes the platform token
the user already holds, verifies that token against the SAME auth service the
platform itself uses, and then hands back exactly what `/login` hands back — the
same `_issue()` call, so the same access token, the same refresh token, the same
TokenResponse shape.

That reuse is the whole design. Nothing downstream changes: `get_current_user`,
every permission check, every route and the frontend's own AuthContext all keep
working against a session they cannot tell apart from a password login. The
local login form stays exactly where it is and keeps working.

WHY A SEPARATE ENDPOINT rather than a branch inside /login: /login is rate
limited per the LOGIN_RATE_LIMIT policy and audits failures as credential
attacks. An SSO handshake fires automatically on every page load and is neither
of those things — folding it in would either exhaust the rate limit on a normal
user or dilute the meaning of the failure log.

TRUST: the token is verified server-side on every call, against
WFH_AUTH_SERVICE_URL (injected into this container by WorkflowHub). The browser
sends the token but never asserts who it belongs to — the identity comes only
from the auth service's answer. A forged or expired token gets a 401 here and
the user simply lands on the normal login form.
"""

import logging
import os

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.core.dependencies import portal_access_error
from app.core.security import hash_password
from app.models.employee import Employee
from app.schemas.auth import TokenResponse

# _issue is the single place a session is minted. Importing it rather than
# re-implementing it is what guarantees an SSO session and a password session
# are genuinely identical.
from app.routers.auth import _issue

logger = logging.getLogger("hr.sso")
# uvicorn configures the root logger at WARNING, so an INFO line here never
# reached the container log — which made "no [SSO] lines" look like "the
# request never arrived" when the request had in fact arrived and been
# refused. The whole point of these lines is debugging a handshake, so they
# have to be visible.
logger.setLevel(logging.INFO)
if not logger.handlers:
    _h = logging.StreamHandler()
    _h.setFormatter(logging.Formatter("%(levelname)s:%(name)s:%(message)s"))
    logger.addHandler(_h)
    logger.propagate = False

router = APIRouter(prefix="/auth", tags=["Platform SSO"])

# Injected by WorkflowHub at container start (see _sso_env in
# application_run_service.py). Falling back to the same default the rest of the
# app uses keeps this working if the app is ever run outside WorkflowHub.
#
# Stage 3 security: OFF unless WorkflowHub injected WFH_AUTH_SERVICE_URL. It used to default to a LAN
# address (http://192.168.0.84:5001/api) and to be on: on a standalone server whatever answered at that
# address with {"email": ...} got a session as that person, HR Head included, with no password and no
# two-step sign-in. Standalone deployments must not be reachable through it at all.
AUTH_SERVICE_URL = os.getenv("WFH_AUTH_SERVICE_URL", "").strip()
AUTH_MODE = (os.getenv("WFH_AUTH_MODE") or "platform").strip().lower() if AUTH_SERVICE_URL else "none"


def enabled() -> bool:
    """WorkflowHub sign-in is on: an auth service address was given and the mode is not "none"."""
    return bool(AUTH_SERVICE_URL) and AUTH_MODE != "none"
# Role given to somebody who has a platform account but no HR record yet.
# Deliberately the lowest privilege: platform admin is NOT mapped to HR admin,
# because being an admin of the platform says nothing about being an admin of
# this company's HR data.
DEFAULT_ROLE = os.getenv("WFH_DEFAULT_ROLE", "employee")


class PlatformSessionRequest(BaseModel):
    token: str


def _verify_platform_token(token: str) -> dict | None:
    """Ask the auth service who this token belongs to. None if it will not say.

    Fails CLOSED on every error path — a bad token, a rejected token, a timeout
    or an unreachable auth service all return None, and the caller turns that
    into a 401 that drops the user onto the normal login form. An outage must
    never mint a session.
    """
    try:
        r = httpx.get(
            f"{AUTH_SERVICE_URL}/tokens/details",
            headers={"X-Auth-Token": token},
            timeout=8,
        )
    except httpx.HTTPError as exc:
        logger.warning("[SSO] auth service unreachable: %s", type(exc).__name__)
        return None
    if r.status_code != 200:
        # Body included deliberately: "401" alone does not distinguish an
        # expired token from one minted by a different auth service, and those
        # need opposite fixes. It is an error message, not a credential.
        logger.warning("[SSO] token rejected by auth service (%s): %s",
                       r.status_code, (r.text or "")[:200])
        return None
    try:
        return r.json() or None
    except ValueError:
        return None


@router.post("/platform-session", response_model=TokenResponse)
def platform_session(payload: PlatformSessionRequest, request: Request,
                     db: Session = Depends(get_db)):
    """Turn a verified platform identity into this app's own session."""
    if not enabled():
        raise HTTPException(status_code=404, detail="Platform SSO is not enabled")

    info = _verify_platform_token(payload.token)
    if not info:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED,
                            detail="Invalid or expired platform session")

    email = (info.get("email") or "").strip().lower()
    if not email:
        # Email is the only join key between a platform account and an Employee
        # row, so without one there is no way to say who this is.
        raise HTTPException(status_code=status.HTTP_409_CONFLICT,
                            detail="Platform account has no email address")

    name = info.get("full_name") or info.get("name") or email.split("@")[0]

    employee = db.query(Employee).filter(Employee.email == email).first()
    if employee is None and settings.hr_only:
        # HR-only portal: a platform identity alone is not HR access, and
        # auto-provisioning would only create a record that cannot sign in.
        logger.info("[SSO] no HR access for platform user (hr_only)")
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN,
                            detail="You don't have access to the HR portal yet.")
    if employee is None:
        # Auto-provision, mirroring what /login already does for a platform user
        # signing in for the first time. The random password is unusable and
        # unknown to anyone: this account can only ever be reached through SSO
        # (or a password reset), never guessed into.
        from app.services.location_service import joining_today
        employee = Employee(
            name=name,
            email=email,
            hashed_password=hash_password(os.urandom(24).hex()),
            join_date=joining_today(),   # roadmap 22
            role=DEFAULT_ROLE,
            is_active=True,
            profile_complete=False,
        )
        db.add(employee)
        db.commit()
        db.refresh(employee)
        logger.info("[SSO] provisioned employee id=%s role=%s", employee.id, employee.role)
    elif portal_access_error(employee):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=portal_access_error(employee))
    elif not employee.is_active:
        # A disabled HR account outranks a valid platform session: being able to
        # sign in to the platform is not permission to enter this app.
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN,
                            detail="Account is disabled")
    from app.services import sso as sso_svc                        # Phase 17 B: turned off by SCIM
    if sso_svc.sign_in_blocked(db, employee):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN,
                            detail="Your account was turned off by your company's identity provider. Ask HR.")

    logger.info("[SSO] session issued for employee id=%s", employee.id)
    return _issue(db, employee, request)


@router.get("/platform-config")
def platform_config():
    """What the frontend needs before it has a session. No auth by necessity."""
    return {"sso_enabled": enabled(), "auth_mode": AUTH_MODE if enabled() else "none"}
