"""Manager-scoped views.

Every query here is bounded by `reporting_manager_id == current_user.id`. A
manager sees their direct reports and nothing else — not peers, not other
teams, not the organisation. Admins hold the same permissions and see the team
of whoever they ask about.

Deliberately NOT here: payroll and salary. Compensation stays with HR.
"""

from calendar import monthrange
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import extract
from sqlalchemy.orm import Session, joinedload

from app.core.database import get_db
from app.core.dependencies import (
    get_current_user,
    is_manager_of,
    require_permission,
    team_member_ids,
)
from app.core.permissions import TEAM_ANALYTICS_READ, TEAM_READ
from app.models.attendance import AttendanceLog
from app.models.employee import Employee
from app.models.goal import Goal
from app.models.leave import LeaveRequest
from app.models.task import Task
from app.services import leave_policy
from app.services.audit_service import ANALYTICS_ACCESSED, log_action

router = APIRouter(prefix="/team", tags=["Team"])


def _scope(current_user: Employee, db: Session) -> list[int]:
    """The employee ids this caller may see through the team lens."""
    return team_member_ids(current_user, db)


@router.get("/members")
def my_team(
    db: Session = Depends(get_db),
    current_user: Employee = Depends(require_permission(TEAM_READ)),
):
    """Direct reports. Salary is omitted — a manager does not need it here."""
    reports = (
        db.query(Employee)
        .filter(Employee.reporting_manager_id == current_user.id)
        .order_by(Employee.name)
        .all()
    )
    return {
        "manager": {"id": current_user.id, "name": current_user.name},
        "team_size": len(reports),
        "members": [
            {
                "id": e.id,
                "name": e.name,
                "email": e.email,
                "department": e.department,
                "designation": e.designation,
                "employment_type": e.employment_type,
                "is_active": e.is_active,
                "join_date": e.join_date.isoformat() if e.join_date else None,
            }
            for e in reports
        ],
    }


@router.get("/summary")
def team_summary(
    request: Request,
    db: Session = Depends(get_db),
    current_user: Employee = Depends(require_permission(TEAM_READ)),
):
    """Headline numbers for the manager dashboard.

    Aggregates only — the detail lives behind /team/members, /team/attendance
    and so on. Keeps the dashboard to one request instead of four.
    """
    ids = _scope(current_user, db)
    # Headline numbers count the team as it is now: people who have left are not "team size"
    # (they stay in _scope for access, e.g. their last leave request or final timesheet).
    if ids:
        ids = [i for (i,) in db.query(Employee.id).filter(Employee.id.in_(ids), Employee.is_active == True)]  # noqa: E712
    from app.services import location_service
    today = location_service.now_in(location_service.timezone_for(db, current_user)).date()   # the manager's today

    if not ids:
        return {"team_size": 0, "pending_leave_requests": 0, "attendance": {}, "tasks": {}, "goals": {}}

    logs = (
        db.query(AttendanceLog)
        .filter(
            AttendanceLog.employee_id.in_(ids),
            extract("month", AttendanceLog.date) == today.month,
            extract("year", AttendanceLog.date) == today.year,
            AttendanceLog.is_weekend == False,   # noqa: E712
            AttendanceLog.is_holiday == False,   # noqa: E712
        )
        .all()
    )
    present = [l for l in logs if l.login_time]
    active = sum(l.active_minutes or 0 for l in logs)
    tracked = active + sum(l.idle_minutes or 0 for l in logs)

    present_today = (
        db.query(AttendanceLog)
        .filter(
            AttendanceLog.employee_id.in_(ids),
            AttendanceLog.date == today,
            AttendanceLog.login_time.isnot(None),
        )
        .count()
    )

    tasks = db.query(Task).filter(Task.employee_id.in_(ids)).all()
    completed_tasks = sum(1 for t in tasks if t.status == "completed")

    goals = db.query(Goal).filter(Goal.employee_id.in_(ids)).all()
    live_goals = [g for g in goals if g.status != "cancelled"]
    total_weight = sum(g.weight for g in live_goals) or 1.0

    pending_leaves = (
        db.query(LeaveRequest)
        .filter(LeaveRequest.employee_id.in_(ids), LeaveRequest.status == "pending",
                leave_policy.not_lapsed(db, current_user))
        .count()
    )

    log_action(
        db, ANALYTICS_ACCESSED, current_user.id,
        {"scope": "team", "view": "summary", "team_size": len(ids)},
        request=request, resource_type="team_analytics",
    )

    return {
        "team_size": len(ids),
        "pending_leave_requests": pending_leaves,
        "attendance": {
            "present_today": present_today,
            "absent_today": len(ids) - present_today,
            "attendance_percentage": round(len(present) / len(logs) * 100, 1) if logs else 0.0,
            "productivity_score": round(active / tracked * 100, 1) if tracked else 0.0,
            "late_days_this_month": sum(1 for l in present if l.is_late),
        },
        "tasks": {
            "total": len(tasks),
            "pending": sum(1 for t in tasks if t.status == "pending"),
            "in_progress": sum(1 for t in tasks if t.status == "in_progress"),
            "completed": completed_tasks,
            "overdue": sum(1 for t in tasks if t.is_overdue),
            "completion_rate": round(completed_tasks / len(tasks) * 100, 1) if tasks else 0.0,
        },
        "goals": {
            "total": len(live_goals),
            "achieved": sum(1 for g in live_goals if g.status == "achieved"),
            "overdue": sum(1 for g in live_goals if g.is_overdue),
            "weighted_score": round(
                sum(g.progress_percentage * g.weight for g in live_goals) / total_weight, 1
            ) if live_goals else 0.0,
        },
    }


@router.get("/attendance")
def team_attendance(
    request: Request,
    month: int = Query(None, ge=1, le=12),
    year: int = Query(None, ge=2000, le=2100),
    db: Session = Depends(get_db),
    current_user: Employee = Depends(require_permission(TEAM_ANALYTICS_READ)),
):
    """Per-report attendance and productivity for one month."""
    today = date.today()
    month = month or today.month
    year = year or today.year

    ids = _scope(current_user, db)
    if not ids:
        return {"month": month, "year": year, "members": []}

    logs = (
        db.query(AttendanceLog)
        .filter(
            AttendanceLog.employee_id.in_(ids),
            extract("month", AttendanceLog.date) == month,
            extract("year", AttendanceLog.date) == year,
            AttendanceLog.is_weekend == False,   # noqa: E712
            AttendanceLog.is_holiday == False,   # noqa: E712
        )
        .all()
    )
    by_employee: dict[int, list] = {i: [] for i in ids}
    for log in logs:
        by_employee[log.employee_id].append(log)

    members = []
    for emp in db.query(Employee).filter(Employee.id.in_(ids)).order_by(Employee.name).all():
        rows = by_employee.get(emp.id, [])
        present = [r for r in rows if r.login_time]
        active = sum(r.active_minutes or 0 for r in rows)
        idle = sum(r.idle_minutes or 0 for r in rows)
        tracked = active + idle
        members.append({
            "employee_id": emp.id,
            "name": emp.name,
            "designation": emp.designation,
            "working_days": len(rows),
            "days_present": len(present),
            "late_days": sum(1 for r in present if r.is_late),
            "attendance_percentage": round(len(present) / len(rows) * 100, 1) if rows else 0.0,
            "productivity_score": round(active / tracked * 100, 1) if tracked else 0.0,
            "active_hours": round(active / 60, 1),
        })

    log_action(
        db, ANALYTICS_ACCESSED, current_user.id,
        {"scope": "team", "view": "attendance", "team_size": len(ids)},
        request=request, resource_type="team_analytics",
    )
    return {"month": month, "year": year, "members": members}


@router.get("/tasks")
def team_tasks(
    db: Session = Depends(get_db),
    current_user: Employee = Depends(require_permission(TEAM_ANALYTICS_READ)),
):
    """Task load across the team."""
    ids = _scope(current_user, db)
    if not ids:
        return {"stats": {}, "tasks": []}

    tasks = (
        db.query(Task)
        .options(joinedload(Task.assignee))
        .filter(Task.employee_id.in_(ids))
        .order_by(Task.created_at.desc())
        .all()
    )
    completed = sum(1 for t in tasks if t.status == "completed")
    return {
        "stats": {
            "total": len(tasks),
            "pending": sum(1 for t in tasks if t.status == "pending"),
            "in_progress": sum(1 for t in tasks if t.status == "in_progress"),
            "completed": completed,
            "overdue": sum(1 for t in tasks if t.is_overdue),
            "completion_rate": round(completed / len(tasks) * 100, 1) if tasks else 0.0,
        },
        "tasks": [
            {
                "id": t.id,
                "title": t.title,
                "status": t.status,
                "priority": t.priority,
                "due_date": t.due_date.isoformat() if t.due_date else None,
                "is_overdue": t.is_overdue,
                "employee_id": t.employee_id,
                "assignee": t.assignee.name if t.assignee else None,
            }
            for t in tasks
        ],
    }


@router.get("/leaves/pending")
def team_pending_leaves(
    page: int | None = Query(None, ge=1, le=100000),
    size: int = Query(50, ge=1, le=200),
    db: Session = Depends(get_db),
    current_user: Employee = Depends(require_permission(TEAM_ANALYTICS_READ)),
):
    """Leave requests from direct reports awaiting a decision (page: `size` at a time, with the total)."""
    page, size = (page if isinstance(page, int) else None), (size if isinstance(size, int) else 50)
    ids = _scope(current_user, db)
    if not ids:
        return {"pending": [], "total": 0, "page": page or 1, "size": size}

    q = (
        db.query(LeaveRequest)
        .options(joinedload(LeaveRequest.employee))
        .filter(LeaveRequest.employee_id.in_(ids), LeaveRequest.status == "pending",
                leave_policy.not_lapsed(db, current_user))
        .order_by(LeaveRequest.created_at.asc(), LeaveRequest.id.asc())
    )
    total = q.order_by(None).count()
    requests = q.offset((page - 1) * size).limit(size).all() if page else q.all()
    from app.services import leave_types
    cat = leave_types.catalog(db)                  # 38 A: names; a hidden type is "Leave" to non-approvers
    return {
        "pending": [
            {
                "id": r.id,
                "employee_id": r.employee_id,
                "employee_name": r.employee.name if r.employee else None,
                "leave_type": r.leave_type,
                "leave_type_name": leave_types.label_for(db, r.leave_type, current_user, r.employee_id, cat=cat),
                "start_date": r.start_date.isoformat(),
                "end_date": r.end_date.isoformat(),
                "days_requested": r.days_requested,
                "reason": r.reason,
                "event_date": r.event_date.isoformat() if r.event_date else None,      # 38 C
                "eligibility": r.eligibility,
                "created_at": r.created_at.isoformat() if r.created_at else None,
            }
            for r in requests
        ],
        "total": total, "page": page or 1, "size": size,
    }


@router.get("/member/{employee_id}")
def team_member_detail(
    employee_id: int,
    request: Request,
    db: Session = Depends(get_db),
    current_user: Employee = Depends(require_permission(TEAM_READ)),
):
    """One report's summary. Refuses anyone who is not a direct report."""
    if current_user.role != "admin" and not is_manager_of(current_user, employee_id, db):
        # 403 rather than 404: the manager legitimately knows this person
        # exists, they simply do not report to them.
        raise HTTPException(status_code=403, detail="This employee is not one of your direct reports")

    emp = db.query(Employee).filter(Employee.id == employee_id).first()
    if not emp:
        raise HTTPException(status_code=404, detail="Employee not found")

    today = date.today()
    logs = (
        db.query(AttendanceLog)
        .filter(
            AttendanceLog.employee_id == employee_id,
            extract("month", AttendanceLog.date) == today.month,
            extract("year", AttendanceLog.date) == today.year,
            AttendanceLog.is_weekend == False,   # noqa: E712
            AttendanceLog.is_holiday == False,   # noqa: E712
        )
        .all()
    )
    present = [r for r in logs if r.login_time]
    active = sum(r.active_minutes or 0 for r in logs)
    tracked = active + sum(r.idle_minutes or 0 for r in logs)
    tasks = db.query(Task).filter(Task.employee_id == employee_id).all()
    completed = sum(1 for t in tasks if t.status == "completed")

    log_action(
        db, ANALYTICS_ACCESSED, current_user.id,
        {"scope": "team_member", "employee_id": employee_id},
        request=request, resource_type="team_analytics", resource_id=employee_id,
    )

    return {
        "employee": {
            "id": emp.id, "name": emp.name, "email": emp.email,
            "department": emp.department, "designation": emp.designation,
            # No salary. A manager does not need compensation to manage.
        },
        "attendance": {
            "working_days": len(logs),
            "days_present": len(present),
            "late_days": sum(1 for r in present if r.is_late),
            "attendance_percentage": round(len(present) / len(logs) * 100, 1) if logs else 0.0,
            "productivity_score": round(active / tracked * 100, 1) if tracked else 0.0,
            "active_hours": round(active / 60, 1),
        },
        "tasks": {
            "total": len(tasks),
            "completed": completed,
            "overdue": sum(1 for t in tasks if t.is_overdue),
            "completion_rate": round(completed / len(tasks) * 100, 1) if tasks else 0.0,
        },
    }
