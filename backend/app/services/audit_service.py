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


_seen: dict = {}                  # §77: (action, viewer, what) -> when it was last logged (this process)
_SEEN_MAX = 5000


def log_view_once(db: Session, action: str, viewer_id: int | None, what, minutes: int = 10, **kw) -> bool:
    """§77: a view of a photo logged at most once per viewer and item in `minutes` (Camera Log thumbnails and the
    1-second camera snapshot would otherwise write a row per request). True when a row was written."""
    import time
    now, key = time.monotonic(), (action, viewer_id, str(what))
    last = _seen.get(key)
    if last is not None and now - last < minutes * 60:
        return False
    if len(_seen) > _SEEN_MAX:
        for k in [k for k, t in _seen.items() if now - t >= minutes * 60]:
            _seen.pop(k, None)
    _seen[key] = now
    log_action(db, action, viewer_id, **kw)
    return True


def trim_audit(db: Session, before, keep_resource_ids: list[str]) -> int:
    """Audit rows older than `before` removed, except those about these people (legal hold). §66 phase 6: on
    PostgreSQL only through hrms_audit_trim() (the app's login can't delete audit rows; 7-year floor)."""
    from sqlalchemy import text

    from app.services import audit_chain
    audit_chain.record_trim(db, before, keep_resource_ids)      # §78 H: the anchor, in the same transaction
    if db.get_bind().dialect.name == "postgresql":
        n = db.execute(text("SELECT hrms_audit_trim(:b, CAST(:k AS text[]))"),
                       {"b": before, "k": list(keep_resource_ids)}).scalar()
        db.commit()
        return int(n or 0)
    from sqlalchemy import or_
    q = db.query(AuditLog).execution_options(skip_scope=True).filter(AuditLog.timestamp < before)
    if keep_resource_ids:                       # rows with no resource are not "about a held person" (NULL-safe)
        q = q.filter(or_(AuditLog.resource_type.is_(None), AuditLog.resource_type != "employee",
                         AuditLog.resource_id.is_(None), ~AuditLog.resource_id.in_(keep_resource_ids)))
    return q.delete(synchronize_session=False)
