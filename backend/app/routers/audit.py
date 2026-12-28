from datetime import date, datetime, time

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.permissions import AUDIT_READ
from app.core.dependencies import require_permission
from app.models.audit_log import AuditLog
from app.models.employee import Employee

router = APIRouter(prefix="/audit", tags=["Audit"])


def masked_details(db: Session, viewer: Employee, log: AuditLog, hidden: set | None = None):
    """37 A4: an employee edit's sensitive old / new values, hidden from HR who may not see them. §78 C: a restricted
    case's rows only for the HR named on it (`hidden`: case_access.hidden_refs, when the caller has it)."""
    from app.services import case_access
    if (log.resource_type, log.resource_id) in (case_access.hidden_refs(db, viewer) if hidden is None else hidden):
        return case_access.MASKED
    d = log.details
    if log.action != "employee_updated" or not isinstance(d, dict) or not isinstance(d.get("changes"), dict):
        return d
    from app.services import field_security
    sid = int(log.resource_id) if (log.resource_id or "").isdigit() else None
    changes = {k: (v if field_security.can_see(db, viewer, k, sid) else {"from": field_security.DOTS, "to": field_security.DOTS})
               for k, v in d["changes"].items()}
    return {**d, "changes": changes}


@router.get("/logs")
def get_audit_logs(
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0, le=10_000_000),
    action: str | None = Query(None, description="Exact action name, e.g. login_failed"),
    status: str | None = Query(None, pattern="^(success|failure)$"),
    employee_id: int | None = Query(None, description="Filter by the actor"),
    date_from: date | None = None,
    date_to: date | None = None,
    db: Session = Depends(get_db),
    current_user: Employee = Depends(require_permission(AUDIT_READ)),
):
    q = db.query(AuditLog)

    if action:
        q = q.filter(AuditLog.action == action)
    if status:
        q = q.filter(AuditLog.status == status)
    if employee_id is not None:
        q = q.filter(AuditLog.performed_by == employee_id)
    if date_from:
        q = q.filter(AuditLog.timestamp >= datetime.combine(date_from, time.min))
    if date_to:
        # inclusive of the whole end day
        q = q.filter(AuditLog.timestamp <= datetime.combine(date_to, time.max))

    total = q.count()
    logs = q.order_by(AuditLog.timestamp.desc()).offset(offset).limit(limit).all()
    from app.services import case_access
    hidden = case_access.hidden_refs(db, current_user)

    return {
        "total": total,
        "limit": limit,
        "offset": offset,
        "logs": [
            {
                "id":            log.id,
                "action":        log.action,
                "status":        log.status,
                "performed_by":  log.actor.name if log.actor else "System",
                "employee_id":   log.performed_by,
                "resource_type": log.resource_type,
                "resource_id":   log.resource_id,
                "ip_address":    log.ip_address,
                "user_agent":    log.user_agent,
                "details":       masked_details(db, current_user, log, hidden),
                "timestamp":     log.timestamp.isoformat() if log.timestamp else None,
            }
            for log in logs
        ],
    }


@router.get("/security-events")
def security_events(
    limit: int = Query(50, ge=1, le=200),
    db: Session = Depends(get_db),
    current_user: Employee = Depends(require_permission(AUDIT_READ)),
):
    """Failed logins and denied authorization attempts, newest first.

    Separated from the general log because this is the view you actually open
    when something looks wrong — filtering a mixed feed by hand wastes time
    during an incident.
    """
    rows = (
        db.query(AuditLog)
        .filter(AuditLog.status == "failure")
        .order_by(AuditLog.timestamp.desc())
        .limit(limit)
        .all()
    )
    from app.services import case_access
    hidden = case_access.hidden_refs(db, current_user)

    return {
        "events": [
            {
                "id":           r.id,
                "action":       r.action,
                "performed_by": r.actor.name if r.actor else "Unknown",
                "employee_id":  r.performed_by,
                "ip_address":   r.ip_address,
                "user_agent":   r.user_agent,
                "details":      masked_details(db, current_user, r, hidden),
                "timestamp":    r.timestamp.isoformat() if r.timestamp else None,
            }
            for r in rows
        ]
    }
