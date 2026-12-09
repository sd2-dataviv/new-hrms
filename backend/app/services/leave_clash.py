"""42: a full-day leave (waiting or approved) on a day, for overtime and gate passes."""
from datetime import date

from sqlalchemy.orm import Session

from app.models.leave import LeaveRequest

OPEN = ("pending", "pending_hr", "approved")
NOT_A_DAY_OFF = ("short", "wfh")          # hours off, or working from home


def full_day_leave(db: Session, employee_id: int, day: date) -> LeaveRequest | None:
    from app.services import leave_types
    cat = leave_types.catalog(db)
    rows = (db.query(LeaveRequest)
            .filter(LeaveRequest.employee_id == employee_id, LeaveRequest.status.in_(OPEN),
                    LeaveRequest.start_date <= day, LeaveRequest.end_date >= day, LeaveRequest.half_day.is_(None))
            .all())
    for r in rows:
        lt = cat.get(r.leave_type)
        if (lt.kind if lt else r.leave_type) not in NOT_A_DAY_OFF:
            return r
    return None


def leave_text(r: LeaveRequest) -> str:
    return "approved leave" if r.status == "approved" else "leave waiting for approval"
