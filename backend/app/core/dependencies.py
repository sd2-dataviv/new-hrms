import re

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordBearer
from jwt import PyJWTError as JWTError
from sqlalchemy import event
from sqlalchemy.orm import Session, object_session
from sqlalchemy.orm.attributes import set_committed_value

from app.core.config import settings
from app.core.database import get_db
from app.core.security import decode_token
from app.core.permissions import (MANAGER_PERMISSIONS, has_permission, hr_area_allowed, hr_role_of,
                                  permissions_for_user)
from app.models.employee import Employee
from app.services.audit_service import AUTHZ_DENIED, log_action, log_failure

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/auth/login")
_TEAM_OR_SELF = MANAGER_PERMISSIONS                    # 28 K: a manager's and everyone's own permissions

# In HR-only mode a non-HR token may reach these paths and nothing else: the
# desktop attendance agent signs in as the employee and uploads their hours.
AGENT_ONLY_PATHS = frozenset({"/api/attendance/log"})

HR_ONLY_DETAIL = "This portal is for the HR team. Ask an HR Head if you need access."
# 68: in HR-only mode, CCTV staff (a CCTV role at a site, the module on) reach these and nothing else
CCTV_ONLY_PATHS = ("/api/cctv/", "/api/auth/", "/api/security/me", "/api/security/mfa/", "/api/security/sessions",
                   "/api/notifications/me", "/api/push/", "/api/plan")
# Phase 8 A: with a temporary password, only these work until it is changed
PASSWORD_CHANGE_PATHS = frozenset({"/api/auth/me", "/api/auth/change-password", "/api/auth/logout",
                                   "/api/auth/refresh"})
PASSWORD_CHANGE_DETAIL = "Change your password first"
# Phase 13: a former employee (alumni, for a while after the last day) reaches only these
ALUMNI_PATHS = ("/api/auth/me", "/api/auth/logout", "/api/auth/refresh", "/api/auth/change-password", "/api/payroll/",
                "/api/documents/list/", "/api/documents/download/", "/api/documents/html/", "/api/exits/me",
                "/api/notifications/me", "/api/tax/me/certificates")   # 26 C: Form 130 / Form 16
ALUMNI_DETAIL = "As a former employee you can see your payslips, letters and full & final statement only."
# Phase 17 C: an auditor reads everything and changes nothing, except their own sign-in, sessions,
# profile settings, privacy choices and notification read marks
AUDITOR_WRITE_PATHS = ("/api/auth/", "/api/security/", "/api/profile/me", "/api/privacy/me",
                       "/api/notifications/me/", "/api/disclosures/mine/",    # §80: their own disclosures
                       # 17 D: a report preview / run is a read (POST for its definition); that router audits exports
                       "/api/report-builder/preview", "/api/report-builder/run")
# ... but not HR's own actions under those prefixes (another person's sessions / MFA, the sign-in policy)
AUDITOR_BLOCKED_PATHS = ("/api/security/employees/", "/api/security/policy")
AUDITOR_DETAIL = "Your HR access is read only (auditor): you can look, not change."
SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})
# a GET that hands over a file (an export / download): logged when an auditor makes it
_EXPORT_RE = re.compile(r"(\.(xlsx|xls|csv|pdf|txt|zip|sif|json)$)|-sif$|/(export|download|file|files|proof|preboarding)(/|$)")


def portal_access_error(employee: Employee) -> str | None:
    """Why this account may not use the web portal, or None if it may."""
    if employee.access_requested_at is not None and not employee.is_active:
        return "Your access request is waiting for approval by an HR Head."
    if settings.hr_only and employee.role != "admin":
        db = object_session(employee)
        if db is None or not is_cctv_staff(db, employee):
            return HR_ONLY_DETAIL
    return None


def cctv_levels(db: Session, employee: Employee) -> dict[int, str]:
    """68: {site id: operator / supervisor} where this person has a CCTV role, with the module on for them."""
    from app.models.cctv import CctvStaff
    rows = (db.query(CctvStaff.location_id, CctvStaff.level).execution_options(skip_scope=True)
            .filter(CctvStaff.employee_id == employee.id).all())
    if not rows:
        return {}
    from app.services import company_kind
    return {} if "cctv" in company_kind.off_for(db, employee) else dict(rows)


def is_cctv_staff(db: Session, employee: Employee) -> bool:
    return bool(cctv_levels(db, employee))


def another_hr(db: Session, actor: Employee) -> bool:
    """Someone else in HR (not a read-only auditor) who can decide this person's own requests."""
    return (db.query(Employee.id)
            .filter(Employee.role == "admin", Employee.is_active == True, Employee.id != actor.id,  # noqa: E712
                    (Employee.hr_role.is_(None)) | (Employee.hr_role != "auditor"))
            .first()) is not None


def ensure_hr_not_deciding_own(db: Session, actor: Employee, subject_id: int, what: str) -> None:
    """Go-live Stage 3 (the user's decision): HR's own requests (leave, overtime, corrections, timesheets) are
    decided by another HR person. A company with a single HR Head may decide their own, and it is recorded
    in the audit log. An auditor (read-only) does not count as "another HR person"."""
    if actor.role != "admin" or subject_id != actor.id:
        return
    if another_hr(db, actor):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN,
                            detail=f"Another HR person decides your own {what}")
    from app.services.audit_service import log_action
    log_action(db, "own_request_decided_sole_hr", actor.id, {"what": what},
               resource_type="employee", resource_id=actor.id)


def session_ended(db: Session, sid, employee_id: int) -> bool:
    """The access token's session was signed out. A rotated session is followed to its newest token
    (2026-12-08: "sign out everywhere" also ends the access tokens of its earlier rotations)."""
    if not sid:
        return False
    from app.models.refresh_token import RefreshToken
    try:
        rt = db.get(RefreshToken, int(sid))
    except (TypeError, ValueError):
        return False
    hops = 0
    while rt is not None and rt.replaced_by is not None and hops < 20:
        if rt.employee_id != employee_id:
            return True
        rt, hops = db.get(RefreshToken, rt.replaced_by), hops + 1
    if rt is None:
        return hops > 0
    return rt.employee_id != employee_id or (rt.revoked_at is not None and rt.replaced_by is None) or hops >= 20


def session_still_valid(db: Session, payload: dict, employee: Employee) -> bool:
    """The checks get_current_user makes beyond the token's signature, for callers that can't use it
    (the camera WebSocket): the session wasn't signed out, and SCIM hasn't blocked the person."""
    if session_ended(db, payload.get("sid"), employee.id):
        return False
    try:
        from app.services import sso as sso_svc
    except ImportError:
        return True
    return not sso_svc.sign_in_blocked(db, employee)


def get_current_user(
    request: Request,
    token: str = Depends(oauth2_scheme),
    db: Session = Depends(get_db),
) -> Employee:
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        payload = decode_token(token)
        employee_id = payload.get("sub")
        if employee_id is None:
            raise credentials_exception
    except JWTError:
        raise credentials_exception

    employee = db.query(Employee).filter(Employee.id == int(employee_id)).first()
    if employee is None:
        raise credentials_exception
    _unnarrow(db, employee)
    # Phase 17 A: a signed-out session (not one rotated by a refresh) ends at once, not at the token's expiry.
    # Tokens without a session id (older tokens, tests) carry on.
    if session_ended(db, payload.get("sid"), employee.id):
        raise credentials_exception
    # Phase 17 B: deactivated by the identity provider (SCIM): blocked at once
    try:
        from app.services import sso as sso_svc
    except ImportError:
        sso_svc = None
    if sso_svc is not None and sso_svc.sign_in_blocked(db, employee):
        raise credentials_exception
    if not employee.is_active:                         # Phase 13: alumni, read-only and only their own papers
        from app.services import exits
        if not exits.is_alumni(db, employee):
            raise credentials_exception
        if not request.url.path.startswith(ALUMNI_PATHS):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=ALUMNI_DETAIL)
    # HR-only portal: enforced here, on every request, not just at sign-in —
    # so a session minted before the switch, or an agent token, can't browse.
    if settings.hr_only and employee.role != "admin" and request.url.path not in AGENT_ONLY_PATHS \
            and not (request.url.path.startswith(CCTV_ONLY_PATHS) and not request.url.path.startswith("/api/cctv/setup")
                     and is_cctv_staff(db, employee)):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=HR_ONLY_DETAIL)
    # Phase 8 A: a temporary password (bulk import) must be changed before anything else
    if employee.must_change_password and request.url.path not in PASSWORD_CHANGE_PATHS:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=PASSWORD_CHANGE_DETAIL)
    # Phase 17 C: an auditor reads only, and every file they take away is logged
    if hr_role_of(employee) == "auditor":
        auditor_guard(request, employee, db)
    elif employee.role == "admin" and request.method.upper() == "GET" and _EXPORT_RE.search(request.url.path):
        # 35 B7: every file HR takes away is logged, whatever the page
        log_action(db, "hr_export", employee.id, {"path": request.url.path, "query": str(request.query_params)[:300]},
                   request=request, resource_type="export")
    # 56 C1: a module switched off for the person's company refuses its API too (face punches never)
    from app.services import company_kind
    module = company_kind.module_of(request.url.path)
    if module is not None and module in company_kind.off_for(db, employee):
        from app.core.errors import AppError
        raise AppError(403, company_kind.company_off_text(module), "module_off_company")
    # 28 K: a custom HR role without this area acts as an employee (or manager) here: only their own data
    if employee.role == "admin" and employee.hr_access_role_id:
        narrow_for_role(request, employee, db)
    # Phase 6 A: an HR Head limited to some entities sees only their people,
    # on every query of this request (services/org_scope.py).
    from app.services import org_scope
    org_scope.apply(db, employee)
    db.info["actor_id"] = employee.id                  # §74: who wrote a change (the employment history)
    return employee


# ─────────────────────────────────────────────────────────────── 28 K: custom HR roles on shared routes
_NARROWED = "custom_role_narrowed"          # db.info: {employee id: the role used in this request}


def narrow_for_role(request: Request, user: Employee, db: Session) -> None:
    """A route of an area the person's custom role doesn't reach (at the level the method needs, or without
    the switch) runs for them as for an employee, or a manager if people report to them: their own data,
    their team's. The role is set for this request only (never written); HR-only routes then refuse with the
    role's reason (require_admin / require_permission)."""
    from app.core import access_areas as aa
    from app.core.permissions import area_level, custom_role_of, has_switch
    role = custom_role_of(user)
    if role is None:
        return
    area, level, switch = aa.need(request.method, request.url.path)
    if area is None or (aa.level_ok(area_level(user, area), level) and (switch is None or has_switch(user, switch))):
        return
    try:
        custom_role_guard(request, user, db, log=False)
    except HTTPException as e:
        request.state.custom_role_detail = e.detail
    has_team = db.query(Employee.id).execution_options(skip_scope=True).filter(
        Employee.reporting_manager_id == user.id, Employee.is_active == True).first() is not None  # noqa: E712
    as_role = "manager" if has_team else "employee"
    db.info.setdefault(_NARROWED, {})[user.id] = as_role
    set_committed_value(user, "role", as_role)


def _unnarrow(db: Session, employee: Employee) -> None:
    """A session used again (tests): the person's real role back before this request's own check."""
    if db.info.get(_NARROWED, {}).pop(employee.id, None) is not None:
        db.expire(employee, ["role"])


@event.listens_for(Employee, "refresh")
def _keep_narrowed(target, context, attrs):
    """After a commit reloads the person, the narrowed role stays for the rest of the request."""
    sess = object_session(target)
    as_role = sess.info.get(_NARROWED, {}).get(target.id) if sess is not None else None
    if as_role is not None and (attrs is None or "role" in attrs):
        set_committed_value(target, "role", as_role)


def _refuse_narrowed(request: Request, user: Employee, db: Session) -> None:
    detail = getattr(request.state, "custom_role_detail", None)
    if detail and db.info.get(_NARROWED, {}).get(user.id):
        log_failure(db, AUTHZ_DENIED, user.id, request=request,
                    details={"reason": "custom_role", "path": request.url.path, "method": request.method})
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=detail)


def auditor_guard(request: Request, user: Employee, db: Session) -> None:
    """Refuse any change by an auditor (except their own sign-in / profile / privacy endpoints)
    and log every export or download they make."""
    path = request.url.path
    if request.method.upper() not in SAFE_METHODS:
        if path.startswith(AUDITOR_WRITE_PATHS) and not path.startswith(AUDITOR_BLOCKED_PATHS):
            return
        log_failure(db, AUTHZ_DENIED, user.id, request=request,
                    details={"reason": "auditor_read_only", "path": path, "method": request.method})
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=AUDITOR_DETAIL)
    if _EXPORT_RE.search(path):
        log_action(db, "auditor_export", user.id, {"path": path, "query": str(request.query_params)[:300]},
                   request=request, resource_type="export")


# ─────────────────────────────────────────────────────────────── Phase 17 C: HR sub-roles

def hr_role(user: Employee) -> str | None:
    """None for a non-HR user; else "full", "assistant", "payroll" or "auditor"."""
    return hr_role_of(user)


def hr_may(user: Employee, area: str) -> bool:
    """An HR user allowed in this area (pay / performance / helpdesk / privacy / hr_roles)."""
    return hr_area_allowed(user, area)


AREA_LABELS = {"pay": "pay, bank and tax", "performance": "performance reviews and PIPs",
               "helpdesk": "the helpdesk", "privacy": "privacy settings", "hr_roles": "HR access"}


def ensure_hr_area(user: Employee, area: str, db: Session | None = None, request: Request | None = None,
                   subject_id: int | None = None) -> None:
    """Refuse (403, logged) an HR user whose sub-role keeps them out of this area. Non-HR users and
    the person acting on themselves (subject_id == their id) pass: their own access rules apply."""
    if user.role != "admin" or (subject_id is not None and subject_id == user.id) or hr_area_allowed(user, area):
        return
    if db is not None:
        log_failure(db, AUTHZ_DENIED, user.id, request=request,
                    details={"reason": "hr_role", "area": area, "hr_role": hr_role_of(user),
                             "path": request.url.path if request else None})
    raise HTTPException(status_code=status.HTTP_403_FORBIDDEN,
                        detail=f"Your HR access ({hr_role_of(user)}) does not include {AREA_LABELS.get(area, area)}")


def require_hr_area(area: str):
    """Dependency factory: HR (role admin) whose sub-role may work in `area`.

        current_user: Employee = Depends(require_pay_hr)
    """
    def _check(request: Request, current_user: Employee = Depends(require_admin),
               db: Session = Depends(get_db)) -> Employee:
        ensure_hr_area(current_user, area, db, request)
        return current_user
    return _check



def require_admin(
    request: Request,
    current_user: Employee = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Employee:
    if current_user.role != "admin":
        _refuse_narrowed(request, current_user, db)          # 28 K: the custom role's reason
        # Record the attempt before refusing — a non-admin reaching for an admin
        # route is exactly the signal a security review wants to see.
        log_failure(
            db,
            AUTHZ_DENIED,
            current_user.id,
            request=request,
            details={
                "reason": "admin_required",
                "path": request.url.path,
                "method": request.method,
                "role": current_user.role,
            },
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin access required",
        )
    if current_user.hr_access_role_id:
        custom_role_guard(request, current_user, db)
    return current_user


GROUP_HR_ONLY = "Only Group HR can change company-wide settings"


def require_group_hr(db: Session = Depends(get_db), current_user: Employee = Depends(require_admin)) -> Employee:
    """An HR Head with no entity limits (Group HR)."""
    from app.services import org_scope
    if not org_scope.is_group_hr(db, current_user):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=GROUP_HR_ONLY)
    return current_user


_LEVEL_WORD = {"view": "see", "change": "change"}


def custom_role_guard(request: Request, user: Employee, db: Session, log: bool = True) -> None:
    """Roadmap 28 K: an HR route for a custom-role user needs its area at View (reads) or Change (changes),
    and the approve / download switch where money leaves or a file is taken away. No area: refused."""
    from app.core import access_areas as aa
    from app.core.permissions import area_level, custom_role_of, has_switch
    role = custom_role_of(user)
    if role is None:
        return
    path = request.url.path
    area, level, switch = aa.need(request.method, path)
    ok = area is not None and aa.level_ok(area_level(user, area), level) and (switch is None or has_switch(user, switch))
    if ok:
        return
    if log:
        log_failure(db, AUTHZ_DENIED, user.id, request=request,
                    details={"reason": "custom_role", "role": role.name, "area": area, "level": level,
                             "switch": switch, "path": path, "method": request.method})
    if area is None:
        what = "this page"
    elif switch == "approve":
        what = "approving and paying out"
    elif switch == "download" and aa.level_ok(area_level(user, area), level):
        what = "downloading files"
    else:
        what = f"{_LEVEL_WORD[level]} {aa.AREAS[area][0]}"
    raise HTTPException(status_code=status.HTTP_403_FORBIDDEN,
                        detail=f"Your HR role ({role.name}) does not let you {what}")


def require_permission(permission: str):
    """Dependency factory: gate an endpoint on a named permission.

        current_user: Employee = Depends(require_permission(DOCUMENT_GENERATE))

    Preferred over `require_admin` for new code — it states what the endpoint
    needs rather than who the caller must be, so introducing a third role later
    does not require editing every router.
    """

    def _check(
        request: Request,
        current_user: Employee = Depends(get_current_user),
        db: Session = Depends(get_db),
    ) -> Employee:
        if not has_permission(current_user.role, permission):
            _refuse_narrowed(request, current_user, db)
            log_failure(
                db,
                AUTHZ_DENIED,
                current_user.id,
                request=request,
                details={
                    "reason": "missing_permission",
                    "required": permission,
                    "path": request.url.path,
                    "method": request.method,
                    "role": current_user.role,
                },
            )
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Requires permission: {permission}",
            )
        if current_user.hr_access_role_id and permission not in _TEAM_OR_SELF:
            custom_role_guard(request, current_user, db)
        return current_user

    return _check


def current_permissions(current_user: Employee = Depends(get_current_user),
                        db: Session = Depends(get_db)) -> list[str]:
    # Phase 17 C: narrowed by the HR sub-role, with a marker "hr.full" / "hr.assistant" / ...
    perms = set(permissions_for_user(current_user))
    from app.services import succession                     # §74: the Succession menu (leadership, managers of a role)
    if succession.can_open(db, current_user)["open"]:
        perms.add("succession.open")
    from app.services import disclosures                    # §80 D7: the Disclosures (HR) menu
    if disclosures.access(current_user):
        perms.add("disclosures.manage")
    levels = cctv_levels(db, current_user)                  # 68: CCTV staff at a site
    if levels:
        perms.add("cctv.desk")
        if "supervisor" in levels.values():
            perms.add("cctv.supervise")
    from app.services import supplies_access                 # §76: storekeepers, buyers, HR
    perms |= supplies_access.perms(db, current_user)
    return sorted(perms)


def is_manager_of(manager: Employee, employee_id: int, db: Session, stand_in: bool = True) -> bool:
    """True if employee_id reports DIRECTLY to this manager.

    Deliberately one level, not a recursive tree walk. A skip-level manager
    seeing their reports' reports is a policy decision nobody has made here,
    and silently implementing it would widen access without anyone asking.
    `stand_in=False`: the person's own team only (a delegation covers approvals, not reviews or PIPs).
    """
    if manager.role not in ("manager", "admin"):
        return False
    report = db.query(Employee).filter(Employee.id == employee_id).first()
    if report is None:
        return False
    if report.id == manager.id:                      # never your own manager (Stage 3: checked first, so a
        return False                                 # record pointing at itself grants nothing)
    if report.reporting_manager_id == manager.id:
        return True
    if not stand_in:
        return False
    # Phase 10 C: standing in for an away manager (an active delegation to this person)
    from app.services.workflow import delegators_for
    return report.reporting_manager_id is not None and report.reporting_manager_id in delegators_for(db, manager)


def team_member_ids(manager: Employee, db: Session, stand_in: bool = True) -> list[int]:
    """Ids of a manager's direct reports (Phase 10 C: and of the managers they stand in for today).
    `stand_in=False`: their own reports only."""
    if manager.role not in ("manager", "admin"):     # Stage 3: same rule as is_manager_of
        return []
    from app.services.workflow import delegators_for
    managers = [manager.id, *(delegators_for(db, manager) if stand_in else [])]
    rows = db.query(Employee.id).filter(Employee.reporting_manager_id.in_(managers), Employee.id != manager.id).all()
    return [r[0] for r in rows]


def ensure_self_or_admin(
    employee_id: int,
    current_user: Employee,
    db: Session,
    request: Request | None = None,
    resource_type: str | None = None,
    allow_manager: bool = False,
) -> None:
    """Ownership gate for any endpoint that takes an employee_id in the path.

    Admins pass. Everyone else may only reference their own id — an employee
    editing the URL to another id is denied AND logged, so parameter tampering
    is visible rather than silent.

    `allow_manager` additionally admits a manager acting on a DIRECT REPORT. It
    defaults to False so adding the manager role cannot silently widen access
    anywhere: each endpoint has to opt in. Notably payroll does not — salary
    stays with HR unless someone decides otherwise.
    """
    if current_user.id == employee_id:
        return
    if current_user.role == "admin":
        # Phase 6 A: an HR Head limited to some entities: others don't exist for them
        from app.services import org_scope
        scope = org_scope.current(db)
        if scope is not None and employee_id not in scope.employee_ids:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Employee not found")
        return

    if allow_manager and is_manager_of(current_user, employee_id, db):
        return

    log_failure(
        db,
        AUTHZ_DENIED,
        current_user.id,
        request=request,
        resource_type=resource_type,
        resource_id=employee_id,
        details={
            "reason": "ownership_violation",
            "attempted_employee_id": employee_id,
            "path": request.url.path if request else None,
        },
    )
    raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied")


GRANT_HR_DETAIL = ("Only a full HR Head with access to every entity (Group HR) can give or take away HR access, "
                   "or change another HR account's password, two-step sign-in or sign-in email.")


def ensure_may_manage_hr_access(user: Employee, db: Session, request: Request | None = None,
                                reason: str = "hr_access") -> None:
    """Stage 3: making someone HR (role admin), taking HR away, or taking over another HR account
    (its password, two-step sign-in, sign-in email, SSO / SCIM / API set-up that can sign in as anyone)
    is for full HR (the "hr_roles" area) not limited to some entities. Otherwise an HR assistant or
    payroll officer, or an HR Head limited to one entity, could make themselves full Group HR."""
    from app.services import org_scope
    if user.role == "admin" and hr_area_allowed(user, "hr_roles") and org_scope.is_group_hr(db, user):
        return
    log_failure(db, AUTHZ_DENIED, user.id, request=request,
                details={"reason": reason, "hr_role": hr_role_of(user),
                         "path": request.url.path if request else None})
    raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=GRANT_HR_DETAIL)


def require_hr_access_admin(request: Request, current_user: Employee = Depends(require_admin),
                            db: Session = Depends(get_db)) -> Employee:
    """Dependency form of ensure_may_manage_hr_access."""
    ensure_may_manage_hr_access(current_user, db, request)
    return current_user


# Phase 17 C: HR endpoints of an area (defined after require_admin, which they build on)
require_pay_hr = require_hr_area("pay")                  # payroll, statutory / bank files, tax admin, pay grades
require_review_hr = require_hr_area("performance")       # review cycles, calibration, PIPs
require_helpdesk_hr = require_hr_area("helpdesk")        # helpdesk set-up
require_privacy_hr = require_hr_area("privacy")          # consent notices, retention, legal holds, breaches
require_full_hr = require_hr_area("hr_roles")            # giving HR sub-roles: full HR only
