"""Permission catalogue and role mapping.

Why this exists: `role != "admin"` scattered across routers answers "who are
you" when the question that matters is "may you do this". A named permission
makes each endpoint's requirement explicit and greppable, and adding a role
later (manager, HR-assistant, auditor) becomes a table edit rather than a hunt
through every router.

Permissions are `resource.action`. The mapping is code, not data, because these
are structural — a deployment cannot invent new endpoints, so it cannot need
new permissions. Per-employee grants ON TOP of a role would need a database
table; that is deliberately not built yet (see `permissions_for`).
"""

from typing import Final

# ── Catalogue ────────────────────────────────────────────────────────────────
# Organisation-wide reads: anything covering people other than yourself.
ANALYTICS_ORG_READ:   Final = "analytics.org.read"
EMPLOYEE_READ_ALL:    Final = "employee.read.all"
EMPLOYEE_WRITE:       Final = "employee.write"
EMPLOYEE_DELETE:      Final = "employee.delete"

# HR documents — generation is explicitly admin-only per the spec.
DOCUMENT_GENERATE:    Final = "document.generate"
DOCUMENT_MANAGE:      Final = "document.manage"

LEAVE_APPROVE:        Final = "leave.approve"
LEAVE_READ_ALL:       Final = "leave.read.all"

PAYROLL_COMPUTE:      Final = "payroll.compute"
PAYROLL_READ_ALL:     Final = "payroll.read.all"

TASK_ASSIGN:          Final = "task.assign"
TASK_READ_ALL:        Final = "task.read.all"

NOTIFICATION_SEND:    Final = "notification.send"

AUDIT_READ:           Final = "audit.read"
GATE_DESK:            Final = "gate.desk"          # roadmap 33: from Employee.gate_location_id, not a role
POLICY_WRITE:         Final = "policy.write"
DEPARTMENT_MANAGE:    Final = "department.manage"
SHIFT_MANAGE:         Final = "shift.manage"      # shifts, attendance policies and the roster
ALERT_RUN:            Final = "alert.run"
AI_QUERY:             Final = "ai.query"
AI_INSIGHTS:          Final = "ai.insights"        # 60: people's AI questions and answers (full HR, or a role's switch)
REVIEW_GENERATE:      Final = "review.generate"

# Self-service: every authenticated user holds these. Listed so the frontend
# can reason about capabilities uniformly instead of special-casing.
SELF_ANALYTICS_READ:  Final = "self.analytics.read"
SELF_TASK_UPDATE:     Final = "self.task.update"
SELF_LEAVE_REQUEST:   Final = "self.leave.request"

# Team scope — a manager's direct reports, never the whole organisation.
# These are deliberately distinct from the org-wide permissions above: holding
# TEAM_READ must never imply EMPLOYEE_READ_ALL, or a manager would see everyone.
TEAM_READ:            Final = "team.read"
TEAM_ANALYTICS_READ:  Final = "team.analytics.read"
TEAM_LEAVE_APPROVE:   Final = "team.leave.approve"
TEAM_TASK_ASSIGN:     Final = "team.task.assign"
TEAM_ATTENDANCE_READ: Final = "team.attendance.read"
# Corrections, timesheet sign-off and TimeGuard exceptions for your direct
# reports (a manager) or everyone (HR). Reopening a signed month is HR only.
TEAM_TIMESHEET_APPROVE: Final = "team.timesheet.approve"
TIMESHEET_REOPEN:     Final = "timesheet.reopen"


EMPLOYEE_PERMISSIONS: Final[frozenset[str]] = frozenset({
    SELF_ANALYTICS_READ,
    SELF_TASK_UPDATE,
    SELF_LEAVE_REQUEST,
})

# A manager is an employee plus visibility of their own reports. Note what is
# ABSENT: no payroll access. Compensation stays with HR/admin by default —
# widening that is a policy decision, not a technical one.
MANAGER_PERMISSIONS: Final[frozenset[str]] = EMPLOYEE_PERMISSIONS | frozenset({
    TEAM_READ,
    TEAM_ANALYTICS_READ,
    TEAM_LEAVE_APPROVE,
    TEAM_TASK_ASSIGN,
    TEAM_ATTENDANCE_READ,
    TEAM_TIMESHEET_APPROVE,
})

ADMIN_PERMISSIONS: Final[frozenset[str]] = EMPLOYEE_PERMISSIONS | MANAGER_PERMISSIONS | frozenset({
    ANALYTICS_ORG_READ,
    EMPLOYEE_READ_ALL, EMPLOYEE_WRITE, EMPLOYEE_DELETE,
    DOCUMENT_GENERATE, DOCUMENT_MANAGE,
    LEAVE_APPROVE, LEAVE_READ_ALL,
    PAYROLL_COMPUTE, PAYROLL_READ_ALL,
    TASK_ASSIGN, TASK_READ_ALL,
    NOTIFICATION_SEND,
    AUDIT_READ, POLICY_WRITE, ALERT_RUN, AI_QUERY, AI_INSIGHTS, REVIEW_GENERATE,
    DEPARTMENT_MANAGE,
    SHIFT_MANAGE,
    TIMESHEET_REOPEN,
})

ROLE_PERMISSIONS: Final[dict[str, frozenset[str]]] = {
    "admin": ADMIN_PERMISSIONS,
    "manager": MANAGER_PERMISSIONS,
    "employee": EMPLOYEE_PERMISSIONS,
}


def permissions_for(role: str) -> frozenset[str]:
    """Effective permissions for a role.

    Unknown roles get nothing rather than defaulting to employee access — a
    typo in the database should lock an account out, not silently grant it
    something.
    """
    return ROLE_PERMISSIONS.get(role, frozenset())


def has_permission(role: str, permission: str) -> bool:
    return permission in permissions_for(role)


# ── Phase 17 C: HR sub-roles ────────────────────────────────────────────────
# Every HR-type user keeps role "admin" (hundreds of checks rely on it); `employees.hr_role`
# narrows what they may do. null / "full" = full HR (unchanged behaviour).
HR_ROLES: Final = ("full", "assistant", "payroll", "auditor")
HR_ROLE_LABELS: Final = {"full": "Full HR", "assistant": "HR assistant", "payroll": "Payroll officer",
                         "auditor": "Auditor (read only)"}

# Areas, and the sub-roles kept out of each:
#   pay          payroll compute / records of others, statutory and bank files, tax admin, pay grades,
#                pay revisions, pay fields of job changes, statutory / bank details of others
#   performance  review cycles, forms of others, calibration, PIPs
#   helpdesk     handling other people's tickets, helpdesk set-up
#   relations    disciplinary cases (43 B): full HR only
#   privacy      consent notices, retention, legal holds, the breach log (full HR changes them)
#   hr_roles     giving someone an HR sub-role
HR_ROLE_DENIED_AREAS: Final[dict[str, frozenset[str]]] = {
    "full":      frozenset(),
    "assistant": frozenset({"pay", "privacy", "hr_roles", "relations"}),
    "payroll":   frozenset({"performance", "helpdesk", "privacy", "hr_roles", "relations"}),
    # the auditor is refused every change centrally (get_current_user); reads are open, but not cases (43 B)
    "auditor":   frozenset({"hr_roles", "relations"}),
}

# What the auditor (read only) and the other sub-roles do not hold, for the UI
_WRITE_PERMISSIONS: Final = frozenset({
    EMPLOYEE_WRITE, EMPLOYEE_DELETE, DOCUMENT_GENERATE, DOCUMENT_MANAGE, LEAVE_APPROVE, PAYROLL_COMPUTE,
    TASK_ASSIGN, NOTIFICATION_SEND, POLICY_WRITE, DEPARTMENT_MANAGE, SHIFT_MANAGE, ALERT_RUN, REVIEW_GENERATE,
    TIMESHEET_REOPEN, TEAM_LEAVE_APPROVE, TEAM_TASK_ASSIGN, TEAM_TIMESHEET_APPROVE,
})
_SUBROLE_MINUS: Final[dict[str, frozenset[str]]] = {
    "full":      frozenset(),
    "assistant": frozenset({PAYROLL_COMPUTE, PAYROLL_READ_ALL, AI_INSIGHTS}),
    "payroll":   frozenset({REVIEW_GENERATE, AI_INSIGHTS}),
    "auditor":   _WRITE_PERMISSIONS | {AI_INSIGHTS},
}


def hr_role_of(user) -> str | None:
    """None for a non-HR user; else "full" / "assistant" / "payroll" / "auditor" / "custom" (28 K).
    An unknown value is read as "auditor" (reads only): a typo must not widen access."""
    if getattr(user, "role", None) != "admin":
        return None
    if getattr(user, "hr_access_role_id", None):
        return "custom"
    r = (getattr(user, "hr_role", None) or "full").strip().lower()
    return r if r in HR_ROLES else "auditor"


# ── Roadmap 28 K: custom HR roles ───────────────────────────────────────────
def custom_role_of(user):
    """The custom HR role (HRAccessRole) of an HR user, else None."""
    if hr_role_of(user) != "custom":
        return None
    return getattr(user, "hr_access_role", None)


def area_level(user, area: str) -> str:
    """none / view / change of a custom-role user in an area (28 K)."""
    r = custom_role_of(user)
    return ((r.areas or {}).get(area) or "none") if r is not None else "none"


def has_switch(user, switch: str) -> bool:
    r = custom_role_of(user)
    return bool(r is not None and (r.switches or {}).get(switch))


# the 17 C areas, for a custom role: which 28 K area opens each
_LEGACY_AREA = {"pay": "payroll", "performance": "performance", "helpdesk": "helpdesk", "privacy": "privacy",
                "relations": "relations"}


def hr_area_allowed(user, area: str) -> bool:
    """May this HR user work in this area (pay, performance, helpdesk, privacy, hr_roles)? False for non-HR.
    A custom role (28 K) never gives HR access (hr_roles); the others follow its areas."""
    r = hr_role_of(user)
    if r == "custom":
        return area in _LEGACY_AREA and area_level(user, _LEGACY_AREA[area]) != "none"
    return r is not None and area not in HR_ROLE_DENIED_AREAS.get(r, frozenset())


# 28 K: which area and level each HR permission needs in a custom role (unlisted ones: team / self, kept)
PERMISSION_AREA: Final[dict[str, tuple[str, str]]] = {
    ANALYTICS_ORG_READ: ("reports", "view"), AI_QUERY: ("reports", "view"), ALERT_RUN: ("reports", "change"),
    AI_INSIGHTS: ("reports", "view"),               # 60: and the role's ai_insights switch
    EMPLOYEE_READ_ALL: ("employees", "view"), EMPLOYEE_WRITE: ("employees", "change"),
    EMPLOYEE_DELETE: ("employees", "change"),
    DOCUMENT_GENERATE: ("documents", "change"), DOCUMENT_MANAGE: ("documents", "change"),
    LEAVE_READ_ALL: ("leave", "view"), LEAVE_APPROVE: ("leave", "change"),
    PAYROLL_READ_ALL: ("payroll", "view"), PAYROLL_COMPUTE: ("payroll", "change"),
    TASK_READ_ALL: ("performance", "view"), TASK_ASSIGN: ("performance", "change"),
    REVIEW_GENERATE: ("performance", "change"),
    NOTIFICATION_SEND: ("organisation", "change"), DEPARTMENT_MANAGE: ("organisation", "change"),
    AUDIT_READ: ("security", "view"),
    POLICY_WRITE: ("attendance", "change"), SHIFT_MANAGE: ("attendance", "change"),
    TIMESHEET_REOPEN: ("attendance", "change"),
    GATE_DESK: ("gate_assets", "view"),
}


def _custom_permissions(user, base: frozenset[str]) -> frozenset[str]:
    from app.core.access_areas import AREAS, level_ok
    role = custom_role_of(user)
    areas = (role.areas or {}) if role is not None else {}
    keep = {p for p in base if p not in PERMISSION_AREA or level_ok(areas.get(PERMISSION_AREA[p][0]),
                                                                      PERMISSION_AREA[p][1])}
    if not ((role.switches or {}) if role is not None else {}).get("ai_insights"):
        keep.discard(AI_INSIGHTS)
    marks = {"hr.custom"}
    for k in AREAS:
        lv = areas.get(k)
        if lv in ("view", "change"):
            marks.add(f"area.{k}.view")
        if lv == "change":
            marks.add(f"area.{k}.change")
    marks |= {f"switch.{k}" for k, v in ((role.switches or {}) if role is not None else {}).items() if v}
    return frozenset(keep | marks)


def permissions_for_user(user) -> frozenset[str]:
    """The role's permissions, narrowed by the HR sub-role, plus a marker "hr.<sub-role>" for HR users.
    28 K: a custom role keeps what its areas allow, with markers "area.<key>.view|change" and "switch.<key>"."""
    base = permissions_for(getattr(user, "role", ""))
    if getattr(user, "gate_location_id", None) or getattr(user, "role", None) == "admin":
        base = base | {GATE_DESK}                        # roadmap 33: keeps the gate
    r = hr_role_of(user)
    if r is None:
        return base
    if r == "custom":
        return _custom_permissions(user, base)
    return (base - _SUBROLE_MINUS.get(r, frozenset())) | {f"hr.{r}"}
