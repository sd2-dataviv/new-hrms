"""HR access requests: the HR Head's side of "Request access" on the login page.

A request is an inactive HR account with `access_requested_at` set. Approving
activates it (the person can then sign in as HR Head); rejecting clears the
request and leaves the account inactive, so the same email cannot keep
re-requesting unnoticed. Both are HR-Head-only and audited.
"""

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import require_admin, require_hr_access_admin
from app.models.employee import Employee
from app.services.audit_service import log_action

router = APIRouter(prefix="/access-requests", tags=["Access requests"])


def _pending(db: Session, request_id: int) -> Employee:
    emp = db.query(Employee).filter(Employee.id == request_id).first()
    if emp is None or emp.access_requested_at is None or emp.is_active:
        raise HTTPException(status_code=404, detail="No pending access request with that id")
    return emp


def _serialise(emp: Employee) -> dict:
    return {
        "id": emp.id,
        "name": emp.name,
        "email": emp.email,
        "phone": emp.phone,
        "department": emp.department,
        "designation": emp.designation,
        "requested_at": emp.access_requested_at.isoformat() if emp.access_requested_at else None,
    }


@router.get("")
def list_requests(db: Session = Depends(get_db), current_user: Employee = Depends(require_admin)):
    rows = (
        db.query(Employee)
        .filter(Employee.access_requested_at.isnot(None), Employee.is_active == False)  # noqa: E712
        .order_by(Employee.access_requested_at)
        .all()
    )
    return {"total": len(rows), "requests": [_serialise(e) for e in rows]}


@router.post("/{request_id}/approve")
def approve(request_id: int, request: Request, db: Session = Depends(get_db),
            current_user: Employee = Depends(require_hr_access_admin)):   # Stage 3: it makes a full HR Head
    emp = _pending(db, request_id)
    emp.role = "admin"
    emp.is_active = True
    emp.access_requested_at = None
    db.commit()
    log_action(db, "access_approved", current_user.id, {"email": emp.email},
               request=request, resource_type="employee", resource_id=emp.id)
    return {"status": "approved", **_serialise(emp)}


@router.post("/{request_id}/reject")
def reject(request_id: int, request: Request, db: Session = Depends(get_db),
           current_user: Employee = Depends(require_admin)):
    emp = _pending(db, request_id)
    emp.access_requested_at = None      # stays inactive: no sign-in
    db.commit()
    log_action(db, "access_rejected", current_user.id, {"email": emp.email},
               request=request, resource_type="employee", resource_id=emp.id)
    return {"status": "rejected", "id": emp.id, "email": emp.email}
