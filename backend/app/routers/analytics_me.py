"""Personal analytics — the employee-facing counterpart to /analytics.

Security model: every endpoint here derives the subject from the JWT
(`current_user.id`) and NEVER accepts an employee_id from the caller. There is
no parameter to tamper with, so these routes cannot leak another employee's
data even if a future edit forgets an ownership check.

Admins may call these too; they simply get their own figures. Organisation-wide
numbers live in /analytics and stay require_admin.
"""

from calendar import monthrange
from datetime import date

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import extract, func
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.models.attendance import AttendanceLog
from app.models.employee import Employee
from app.models.leave import LeaveBalance, LeaveRequest
from app.models.goal import Goal
from app.models.notification import Notification
from app.models.task import Task
from app.services import attendance_status
from app.services.audit_service import ANALYTICS_ACCESSED, log_action

router = APIRouter(prefix="/analytics/me", tags=["My Analytics"])




def _month_logs(db: Session, employee_id: int, month: int, year: int):
    """Working-day attendance rows for one employee/month (no weekends/holidays)."""
    return (
        db.query(AttendanceLog)
        .filter(
            AttendanceLog.employee_id == employee_id,
            extract("month", AttendanceLog.date) == month,
            extract("year", AttendanceLog.date) == year,
            AttendanceLog.is_weekend == False,   # noqa: E712 — SQL comparison
            AttendanceLog.is_holiday == False,   # noqa: E712
        )
        .all()
    )


def _metrics(logs) -> dict:
    """Derive the personal KPI set from a list of attendance rows.

    Kept pure and separate so the summary, month view and trend series all
    compute the numbers the same way — three slightly different definitions of
    "productivity" across three endpoints would be worse than none.
    """
    working_days = len(logs)
    present = [l for l in logs if l.login_time is not None]
    days_present = len(present)
    late_days = sum(1 for l in present if l.is_late)
    half_days = sum(1 for l in present if l.is_half_day)

    active = sum(l.active_minutes or 0 for l in logs)
    idle = sum(l.idle_minutes or 0 for l in logs)
    worked = sum(max(l.active_minutes or 0, _span(l)) for l in logs)       # 42: punches count, not only the agent
    overtime = sum(l.overtime_minutes or 0 for l in logs)
    tracked = active + idle

    return {
        "working_days": working_days,
        "days_present": days_present,
        "days_absent": max(working_days - days_present, 0),
        "late_days": late_days,
        "half_days": half_days,
        # Percentage of working days actually attended.
        "attendance_percentage": round(days_present / working_days * 100, 1) if working_days else 0.0,
        # Of the days attended, how many were on time.
        "punctuality_score": round((days_present - late_days) / days_present * 100, 1) if days_present else 0.0,
        # Active vs total tracked time — the same formula the admin view uses.
        "productivity_score": round(active / tracked * 100, 1) if tracked else 0.0,
        "active_hours": round(worked / 60, 1),
        "idle_hours": round(idle / 60, 1),
        "overtime_hours": round(overtime / 60, 1),
    }


def _settled(db: Session, goals: list) -> list:
    """42: a key result of a closed objective isn't active any more: achieved or missed by its last value."""
    from types import SimpleNamespace
    from app.models.okr import Objective
    ids = {g.objective_id for g in goals if g.objective_id and g.status == "active"}
    closed = {i for (i,) in db.query(Objective.id).filter(Objective.id.in_(ids), Objective.status == "closed")} if ids else set()
    return [SimpleNamespace(status="achieved" if g.reaches(g.current_value) else "missed", weight=g.weight,
                            progress_percentage=g.progress_percentage, is_overdue=False, category=g.category)
            if g.objective_id in closed and g.status == "active" else g for g in goals]


def _span(log) -> int:
    """Minutes from check-in to check-out (0 without both)."""
    if not (log.login_time and log.logout_time) or log.logout_time <= log.login_time:
        return 0
    return int((log.logout_time - log.login_time).total_seconds() // 60)


def _metrics_for(db: Session, emp: Employee, month: int, year: int) -> dict:
    """42: days, late and the percentage from the Attendance page's rule; hours from the day rows."""
    from app.services import attendance_summary
    s = attendance_summary.month(db, emp, year, month)
    m = _metrics(_month_logs(db, emp.id, month, year))
    present = s["present_days"] + s["wfh_days"]
    m.update({
        "working_days": s["elapsed_days"], "days_present": present, "days_absent": s["absent_days"],
        "late_days": s["late_count"], "half_days": s["half_days"], "attendance_percentage": s["attendance_percentage"],
        "punctuality_score": round((s["present_days"] - s["late_count"]) / s["present_days"] * 100, 1)
        if s["present_days"] else 0.0,
        "overtime_hours": round(s["overtime_hours"], 1), "leave_days": s["leave_days"],
    })
    return m


def _today(db: Session, user: Employee) -> date:
    from app.services import location_service
    return location_service.now_in(location_service.timezone_for(db, user)).date()


def _leave_utilisation(db: Session, employee_id: int, year: int) -> dict:
    from app.services import leave_types
    cat = leave_types.catalog(db)
    balances = [
        b for b in db.query(LeaveBalance)
        .filter(LeaveBalance.employee_id == employee_id, LeaveBalance.year == year)
        .all()
        # a switched-off type counts only while it still has days or use
        if (cat.get(b.leave_type) is None or cat[b.leave_type].active or (b.used_days or 0) > 0
            or (b.lop_days or 0) > 0 or (b.total_days or 0) > 0)
    ]
    total = sum(b.total_days or 0 for b in balances)
    used = sum(b.used_days or 0 for b in balances)
    lop = sum(b.lop_days or 0 for b in balances)
    return {
        "total_days": total,
        "used_days": used,
        "remaining_days": max(total - used, 0),
        "lop_days": lop,
        "utilisation_percentage": round(used / total * 100, 1) if total else 0.0,
        "by_type": [
            {
                "leave_type": b.leave_type,
                "total": b.total_days or 0,
                "used": b.used_days or 0,
                "remaining": max((b.total_days or 0) - (b.used_days or 0), 0),
                "active": cat.get(b.leave_type) is None or cat[b.leave_type].active,
            }
            for b in balances
        ],
    }


# ---------------------------------------------------------------- endpoints

@router.get("/summary")
def my_summary(
    request: Request,
    db: Session = Depends(get_db),
    current_user: Employee = Depends(get_current_user),
):
    """Headline figures for the employee dashboard — current month."""
    today = _today(db, current_user)
    metrics = _metrics_for(db, current_user, today.month, today.year)

    pending_leaves = (
        db.query(func.count(LeaveRequest.id))
        .filter(
            LeaveRequest.employee_id == current_user.id,
            LeaveRequest.status.in_(("pending", "pending_hr")),       # waiting for HR after the manager too
        )
        .scalar()
    )

    manager = (
        db.query(Employee).filter(Employee.id == current_user.reporting_manager_id).first()
        if current_user.reporting_manager_id
        else None
    )

    # Task figures — scoped to this employee like everything else here.
    my_tasks = db.query(Task).filter(Task.employee_id == current_user.id).all()
    completed = sum(1 for t in my_tasks if t.status == "completed")
    tasks = {
        "total": len(my_tasks),
        "pending": sum(1 for t in my_tasks if t.status == "pending"),
        "in_progress": sum(1 for t in my_tasks if t.status == "in_progress"),
        "completed": completed,
        "overdue": sum(1 for t in my_tasks if t.is_overdue),
        "completion_rate": round(completed / len(my_tasks) * 100, 1) if my_tasks else 0.0,
    }

    unread_notifications = (
        db.query(func.count(Notification.id))
        .filter(Notification.employee_id == current_user.id, Notification.is_read == False)  # noqa: E712
        .scalar()
    )

    log_action(
        db, ANALYTICS_ACCESSED, current_user.id,
        {"scope": "self", "view": "summary"},
        request=request, resource_type="analytics", resource_id=current_user.id,
    )

    # Goal / KPI / training completion — the spec's "goal completion %",
    # "KPI achievement" and "training progress", all scoped to the caller.
    from app.routers.goals import score as goal_score
    my_goals = _settled(db, db.query(Goal).filter(Goal.employee_id == current_user.id).all())
    goals_summary = goal_score(my_goals)
    goals_summary["by_category"] = {
        cat: goal_score([g for g in my_goals if g.category == cat])
        for cat in {g.category for g in my_goals}
    }

    return {
        "tasks": tasks,
        "goals": goals_summary,
        "unread_notifications": unread_notifications or 0,
        "employee": {
            "id": current_user.id,
            "name": current_user.name,
            "email": current_user.email,
            "department": current_user.department,
            "designation": current_user.designation,
            "employment_type": current_user.employment_type,
            "join_date": current_user.join_date.isoformat() if current_user.join_date else None,
            "reporting_manager": manager.name if manager else None,
        },
        "period": {"month": today.month, "year": today.year},
        "attendance": metrics,
        "leave": _leave_utilisation(db, current_user.id, today.year),
        "pending_leave_requests": pending_leaves or 0,
    }


@router.get("/attendance")
def my_attendance(
    request: Request,
    month: int = Query(None, ge=1, le=12),
    year: int = Query(None, ge=2000, le=2100),
    db: Session = Depends(get_db),
    current_user: Employee = Depends(get_current_user),
):
    """Day-by-day attendance for one month, plus that month's totals."""
    today = _today(db, current_user)
    month = month or today.month
    year = year or today.year

    logs = _month_logs(db, current_user.id, month, year)
    days = sorted(logs, key=lambda l: l.date)
    # Same status rule as the Attendance page (holidays, leave, punch times).
    statuses = attendance_status.statuses_for_range(
        db, current_user, date(year, month, 1), date(year, month, monthrange(year, month)[1]))

    log_action(
        db, ANALYTICS_ACCESSED, current_user.id,
        {"scope": "self", "view": "attendance", "month": month, "year": year},
        request=request, resource_type="analytics", resource_id=current_user.id,
    )

    return {
        "month": month,
        "year": year,
        "totals": _metrics_for(db, current_user, month, year),
        "days": [
            {
                "date": l.date.isoformat(),
                "status": statuses[l.date][0].status,
                "check_in": l.login_time.isoformat() if l.login_time else None,
                "lunch": l.lunch_time.isoformat() if l.lunch_time else None,
                "check_out": l.logout_time.isoformat() if l.logout_time else None,
                "active_hours": round((l.active_minutes or 0) / 60, 2),
                "idle_hours": round((l.idle_minutes or 0) / 60, 2),
                "overtime_hours": round((l.overtime_minutes or 0) / 60, 2),
                "is_late": bool(l.is_late),
                "is_half_day": bool(l.is_half_day),
            }
            for l in days
        ],
    }


@router.get("/trend")
def my_trend(
    request: Request,
    months: int = Query(6, ge=1, le=24),
    db: Session = Depends(get_db),
    current_user: Employee = Depends(get_current_user),
):
    """Month-by-month performance series — the employee's own history only."""
    today = _today(db, current_user)
    series = []

    # Walk backwards from the current month.
    m, y = today.month, today.year
    for _ in range(months):
        metrics = _metrics_for(db, current_user, m, y)
        series.append({
            "month": m,
            "year": y,
            "label": f"{y}-{m:02d}",
            "attendance_percentage": metrics["attendance_percentage"],
            "punctuality_score": metrics["punctuality_score"],
            "productivity_score": metrics["productivity_score"],
            "active_hours": metrics["active_hours"],
            "days_present": metrics["days_present"],
        })
        m -= 1
        if m == 0:
            m, y = 12, y - 1

    series.reverse()   # oldest first, so charts read left-to-right

    log_action(
        db, ANALYTICS_ACCESSED, current_user.id,
        {"scope": "self", "view": "trend", "months": months},
        request=request, resource_type="analytics", resource_id=current_user.id,
    )

    return {"months": months, "series": series}


@router.get("/leave")
def my_leave(
    request: Request,
    year: int = Query(None, ge=2000, le=2100),
    db: Session = Depends(get_db),
    current_user: Employee = Depends(get_current_user),
):
    """Leave balance, utilisation and this employee's own request history."""
    year = year or _today(db, current_user).year

    requests = (
        db.query(LeaveRequest)
        .filter(
            LeaveRequest.employee_id == current_user.id,
            extract("year", LeaveRequest.start_date) == year,
        )
        .order_by(LeaveRequest.created_at.desc())
        .all()
    )

    log_action(
        db, ANALYTICS_ACCESSED, current_user.id,
        {"scope": "self", "view": "leave", "year": year},
        request=request, resource_type="analytics", resource_id=current_user.id,
    )

    return {
        "year": year,
        "balance": _leave_utilisation(db, current_user.id, year),
        "requests": [
            {
                "id": r.id,
                "leave_type": r.leave_type,
                "start_date": r.start_date.isoformat(),
                "end_date": r.end_date.isoformat(),
                "days_requested": r.days_requested,
                "status": r.status,
                "reason": r.reason,
                "is_lop": bool(r.is_lop),
                "created_at": r.created_at.isoformat() if r.created_at else None,
            }
            for r in requests
        ],
    }


@router.get("/activity")
def my_activity(
    request: Request,
    limit: int = Query(25, ge=1, le=100),
    db: Session = Depends(get_db),
    current_user: Employee = Depends(get_current_user),
):
    """This employee's own audit trail — logins, downloads, profile changes.

    Reads audit_logs filtered to performed_by == self. An employee can see
    their own history (spec: "My login history", "My document download
    history") but never anyone else's.
    """
    from app.models.audit_log import AuditLog   # local import avoids a cycle

    rows = (
        db.query(AuditLog)
        .filter(AuditLog.performed_by == current_user.id)
        .order_by(AuditLog.timestamp.desc())
        .limit(limit)
        .all()
    )

    return {
        "activity": [
            {
                "action": r.action,
                "status": r.status,
                "resource_type": r.resource_type,
                "ip_address": r.ip_address,
                "timestamp": r.timestamp.isoformat() if r.timestamp else None,
            }
            for r in rows
        ]
    }
