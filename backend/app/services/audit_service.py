from fastapi import Request
from sqlalchemy.orm import Session

from app.models.audit_log import STATUS_FAILURE, STATUS_SUCCESS, AuditLog

# Actions worth recording. Not an enum on the column (audit rows must never be
# rejected for an unknown action) but a single place to keep the names honest.
LOGIN                = "login"
LOGIN_FAILED         = "login_failed"
LOGOUT               = "logout"
DOCUMENT_GENERATED   = "document_generated"
DOCUMENT_DOWNLOADED  = "document_downloaded"
DOCUMENT_PUBLISHED   = "document_published"
DOCUMENT_REVOKED     = "document_revoked"
PROFILE_UPDATED      = "profile_updated"
EMPLOYEE_DELETED     = "employee_deleted"
ATTENDANCE_UPDATED   = "attendance_updated"
LEAVE_REQUESTED      = "leave_requested"
LEAVE_APPROVED       = "leave_approved"
LEAVE_REJECTED       = "leave_rejected"
ANALYTICS_ACCESSED   = "analytics_accessed"
DASHBOARD_ACCESSED   = "dashboard_accessed"
AUTHZ_DENIED         = "authorization_denied"
PASSWORD_CHANGED     = "password_changed"
PASSWORD_CHANGE_FAILED = "password_change_failed"
PASSWORD_RESET       = "password_reset"


def _client_ip(request: Request | None) -> str | None:
    """Real client IP, accounting for the nginx/Docker hop in front of us."""
    if request is None:
        return None
    # Stage 3: the address our proxy added, not the first X-Forwarded-For entry (the caller
    # writes that one, so the audit trail recorded whatever IP an attacker chose).
    from app.core.rate_limit import client_ip
    return client_ip(request)


def log_action(
    db: Session,
    action: str,
    performed_by: int | None = None,
    details: dict | None = None,
    *,
    request: Request | None = None,
    status: str = STATUS_SUCCESS,
    resource_type: str | None = None,
    resource_id: str | int | None = None,
    system_user_id: int | None = None,
):
    """Write one audit row. `system_user_id`: done by a system root (roadmap 20).

    Deliberately never raises: an audit failure must not take down the request
    it was recording. A lost log line is bad; a 500 on a working endpoint that
    happens to be audited is worse.
    """
    try:
        entry = AuditLog(
            performed_by=performed_by,
            action=action,
            details=details or {},
            ip_address=_client_ip(request),
            user_agent=(request.headers.get("user-agent") if request else None),
            status=status,
            resource_type=resource_type,
            resource_id=str(resource_id) if resource_id is not None else None,
            system_user_id=system_user_id,
        )
        db.add(entry)
        db.commit()
    except Exception:
        db.rollback()


def log_failure(db: Session, action: str, performed_by: int | None = None, **kw):
    """Shorthand for the denied/failed path."""
    log_action(db, action, performed_by, status=STATUS_FAILURE, **kw)
