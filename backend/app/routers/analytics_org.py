"""Organisation-wide analytics — admin only.

Complements /analytics (which already covers productivity, anomalies and
attrition) with the headcount, attendance, leave and HR views the spec asks
for, and gives all of them a shared filter set.

Every endpoint here requires ANALYTICS_ORG_READ. Managers hold TEAM_ANALYTICS_READ
instead and are refused — team-scoped views live in /team.
"""

from calendar import monthrange
from collections import Counter, defaultdict
from datetime import date, timedelta

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import extract, func
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import hr_may, require_permission
from app.core.permissions import ANALYTICS_ORG_READ
from app.models.attendance import AttendanceLog
from app.models.employee import Employee
from app.models.leave import LeaveBalance, LeaveRequest
from app.services import leave_types
from app.services.audit_service import ANALYTICS_ACCESSED, log_action

router = APIRouter(prefix="/analytics/org", tags=["Org Analytics"])


class Filters:
    """Shared filter set.

    Declared once as a dependency so every endpoint accepts the same names —
    the spec asks for filtering across all analytics, and per-endpoint
    parameter lists would drift apart immediately.
    """

    def __init__(
        self,
        department: str | None = Query(None),
        designation: str | None = Query(None),
        employment_type: str | None = Query(None),
        manager_id: int | None = Query(None, description="Employees reporting to this manager"),
        active_only: bool = Query(True, description="Exclude deactivated employees"),
    ):
        self.department = department
        self.designation = designation
        self.employment_type = employment_type
        self.manager_id = manager_id
        self.active_only = active_only

    def apply(self, q):
        if self.department:
            q = q.filter(Employee.department == self.department)
        if self.designation:
            q = q.filter(Employee.designation == self.designation)
        if self.employment_type:
            q = q.filter(Employee.employment_type == self.employment_type)
        if self.manager_id is not None:
            q = q.filter(Employee.reporting_manager_id == self.manager_id)
        if self.active_only:
            q = q.filter(Employee.is_active == True)  # noqa: E712
        return q

    def as_dict(self) -> dict:
        return {
            "department": self.department,
            "designation": self.designation,
            "employment_type": self.employment_type,
            "manager_id": self.manager_id,
            "active_only": self.active_only,
        }


def _scoped_employees(db: Session, filters: Filters) -> list[Employee]:
    return filters.apply(db.query(Employee)).all()


@router.get("/headcount")
def headcount(
    request: Request,
    db: Session = Depends(get_db),
    filters: Filters = Depends(),
    current_user: Employee = Depends(require_permission(ANALYTICS_ORG_READ)),
):
    """Organisation overview: totals, joiners, growth, distributions."""
    today = date.today()

    # active_only would hide the inactive count this endpoint exists to report.
    base = db.query(Employee)
    base = Filters(filters.department, filters.designation, filters.employment_type,
                   filters.manager_id, active_only=False).apply(base)
    everyone = base.all()

    active = [e for e in everyone if e.is_active]
    inactive = [e for e in everyone if not e.is_active]

    month_start = today.replace(day=1)
    prev_month_end = month_start - timedelta(days=1)
    prev_month_start = prev_month_end.replace(day=1)

    new_this_month = [e for e in everyone if e.join_date and e.join_date.date() >= month_start]
    new_prev_month = [
        e for e in everyone
        if e.join_date and prev_month_start <= e.join_date.date() <= prev_month_end
    ]

    # Headcount 30 days ago, used as the growth baseline.
    baseline_cutoff = today - timedelta(days=30)
    baseline = [e for e in active if not e.join_date or e.join_date.date() <= baseline_cutoff]
    growth_pct = (
        round((len(active) - len(baseline)) / len(baseline) * 100, 1)
        if baseline else 0.0
    )

    def _tenure_band(e: Employee) -> str:
        if not e.join_date:
            return "unknown"
        months = (today - e.join_date.date()).days / 30.44
        if months < 6:   return "0-6 months"
        if months < 12:  return "6-12 months"
        if months < 36:  return "1-3 years"
        if months < 60:  return "3-5 years"
        return "5+ years"

    salaries = sorted(e.monthly_salary or 0 for e in active)

    def _band(v: float) -> str:
        if v < 5000:   return "< 5k"
        if v < 7500:   return "5k-7.5k"
        if v < 10000:  return "7.5k-10k"
        if v < 15000:  return "10k-15k"
        return "15k+"

    log_action(db, ANALYTICS_ACCESSED, current_user.id,
               {"scope": "org", "view": "headcount", **filters.as_dict()},
               request=request, resource_type="org_analytics")

    # Stage 3: with a designation / manager filter the median is one person's salary: pay access only
    pay = hr_may(current_user, "pay")
    return {
        "filters": filters.as_dict(),
        "total_employees": len(everyone),
        "active_employees": len(active),
        "inactive_employees": len(inactive),
        "new_joiners_this_month": len(new_this_month),
        "new_joiners_last_month": len(new_prev_month),
        "growth_percentage_30d": growth_pct,
        "department_distribution": dict(Counter(e.department or "Unassigned" for e in active)),
        "designation_distribution": dict(Counter(e.designation or "Unassigned" for e in active)),
        "employment_type_distribution": dict(Counter(e.employment_type or "unknown" for e in active)),
        "role_distribution": dict(Counter(e.role for e in active)),
        "tenure_distribution": dict(Counter(_tenure_band(e) for e in active)),
        "salary_distribution": dict(Counter(_band(e.monthly_salary or 0) for e in active)) if pay else None,
        "salary_median": (salaries[len(salaries) // 2] if salaries else 0) if pay else None,
    }


@router.get("/attendance")
def attendance_analytics(
    request: Request,
    month: int = Query(None, ge=1, le=12),
    year: int = Query(None, ge=2000, le=2100),
    db: Session = Depends(get_db),
    filters: Filters = Depends(),
    current_user: Employee = Depends(require_permission(ANALYTICS_ORG_READ)),
):
    """Present/absent today, late check-ins, daily trend, department breakdown."""
    today = date.today()
    month = month or today.month
    year = year or today.year

    employees = filters.apply(db.query(Employee.id, Employee.department)).all()     # two columns, not whole rows
    ids = [e.id for e in employees]
    by_id = {e.id: e for e in employees}
    if not ids:
        return {"filters": filters.as_dict(), "month": month, "year": year,
                "today": {}, "trend": [], "by_department": {}}

    # counted in SQL: the audit commit below expired loaded rows, re-read one by one (3,000 queries)
    n_present, n_late = db.query(func.count(), func.count().filter(AttendanceLog.is_late == True)).filter(  # noqa: E712
        AttendanceLog.employee_id.in_(ids), AttendanceLog.date == today, AttendanceLog.login_time.isnot(None)).one()

    # Load test 34 L: counted in SQL (a month of 5,000 people was 117k rows loaded as objects)
    first, last = date(year, month, 1), date(year, month, monthrange(year, month)[1])
    in_month = (AttendanceLog.employee_id.in_(ids), AttendanceLog.date >= first, AttendanceLog.date <= last,
                AttendanceLog.is_weekend == False, AttendanceLog.is_holiday == False)  # noqa: E712
    present_n = func.count(AttendanceLog.login_time)
    trend = [
        {
            "date": d.isoformat(),
            "present": present,
            "late": late,
            "headcount": len(ids),
            "attendance_percentage": round(present / len(ids) * 100, 1),
        }
        for d, present, late in db.query(AttendanceLog.date, present_n,
                                         func.count().filter(AttendanceLog.is_late == True))  # noqa: E712
        .filter(*in_month).group_by(AttendanceLog.date).order_by(AttendanceLog.date)
    ]

    # Department breakdown: per person in SQL, then added up by department.
    dept_sum: dict[str, list] = defaultdict(lambda: [0, 0, 0, 0, 0])
    for emp_id, n, present, late, active, idle in (
            db.query(AttendanceLog.employee_id, func.count(), present_n,
                     func.count().filter(AttendanceLog.login_time.isnot(None), AttendanceLog.is_late == True),  # noqa: E712
                     func.coalesce(func.sum(AttendanceLog.active_minutes), 0),
                     func.coalesce(func.sum(AttendanceLog.idle_minutes), 0))
            .filter(*in_month).group_by(AttendanceLog.employee_id)):
        emp = by_id.get(emp_id)
        acc = dept_sum[(emp.department if emp else None) or "Unassigned"]
        for k, v in enumerate((n, present, late, active, idle)):
            acc[k] += int(v or 0)

    by_department = {}
    for dept, (n, present, late, active_min, idle_min) in dept_sum.items():
        tracked = active_min + idle_min
        by_department[dept] = {
            "working_days_logged": n,
            "days_present": present,
            "late_days": late,
            "attendance_percentage": round(present / n * 100, 1) if n else 0.0,
            "productivity_score": round(active_min / tracked * 100, 1) if tracked else 0.0,
        }

    log_action(db, ANALYTICS_ACCESSED, current_user.id,
               {"scope": "org", "view": "attendance", **filters.as_dict()},
               request=request, resource_type="org_analytics")

    return {
        "filters": filters.as_dict(),
        "month": month,
        "year": year,
        "today": {
            "headcount": len(ids),
            "present": n_present,
            "absent": len(ids) - n_present,
            "late_check_ins": n_late,
            "attendance_percentage": round(n_present / len(ids) * 100, 1) if ids else 0.0,
        },
        "trend": trend,
        "by_department": by_department,
    }


@router.get("/leave")
def leave_analytics(
    request: Request,
    year: int = Query(None, ge=2000, le=2100),
    db: Session = Depends(get_db),
    filters: Filters = Depends(),
    current_user: Employee = Depends(require_permission(ANALYTICS_ORG_READ)),
):
    """Request outcomes, utilisation, and department-wise leave statistics."""
    year = year or date.today().year

    employees = _scoped_employees(db, filters)
    ids = [e.id for e in employees]
    by_id = {e.id: e for e in employees}
    if not ids:
        return {"filters": filters.as_dict(), "year": year, "requests": {}, "utilisation": {}, "by_department": {}}

    requests = (
        db.query(LeaveRequest)
        .filter(
            LeaveRequest.employee_id.in_(ids),
            extract("year", LeaveRequest.start_date) == year,
        )
        .all()
    )
    balances = (
        db.query(LeaveBalance)
        .filter(LeaveBalance.employee_id.in_(ids), LeaveBalance.year == year)
        .all()
    )

    total_days = sum(b.total_days or 0 for b in balances)
    used_days = sum(b.used_days or 0 for b in balances)

    dept_stats: dict[str, dict] = defaultdict(lambda: {"requests": 0, "days_taken": 0, "pending": 0})
    for r in requests:
        emp = by_id.get(r.employee_id)
        dept = (emp.department if emp else None) or "Unassigned"
        dept_stats[dept]["requests"] += 1
        if r.status == "approved":
            dept_stats[dept]["days_taken"] += r.days_requested or 0
        elif r.status == "pending":
            dept_stats[dept]["pending"] += 1

    by_type: dict[str, dict] = defaultdict(lambda: {"total": 0, "used": 0})
    for b in balances:
        by_type[b.leave_type]["total"] += b.total_days or 0
        by_type[b.leave_type]["used"] += b.used_days or 0

    log_action(db, ANALYTICS_ACCESSED, current_user.id,
               {"scope": "org", "view": "leave", **filters.as_dict()},
               request=request, resource_type="org_analytics")

    return {
        "filters": filters.as_dict(),
        "year": year,
        "requests": {
            "total": len(requests),
            "pending": sum(1 for r in requests if r.status == "pending"),
            "approved": sum(1 for r in requests if r.status == "approved"),
            "rejected": sum(1 for r in requests if r.status == "rejected"),
            "days_approved": sum(r.days_requested or 0 for r in requests if r.status == "approved"),
            "lop_days": sum(r.lop_days or 0 for r in requests if r.status == "approved"),
        },
        "utilisation": {
            "total_entitlement_days": total_days,
            "used_days": used_days,
            "remaining_days": max(total_days - used_days, 0),
            "utilisation_percentage": round(used_days / total_days * 100, 1) if total_days else 0.0,
            "by_type": dict(by_type),
            "labels": {k: leave_types.label(db, k) for k in by_type},     # 43 A
        },
        "by_department": dict(dept_stats),
    }


@router.get("/filters")
def available_filters(
    db: Session = Depends(get_db),
    current_user: Employee = Depends(require_permission(ANALYTICS_ORG_READ)),
):
    """Distinct values for the filter controls, so the UI never guesses them."""
    def _distinct(col):
        return sorted({v for (v,) in db.query(col).distinct().all() if v})

    managers = (
        db.query(Employee.id, Employee.name)
        .filter(Employee.role.in_(("manager", "admin")), Employee.is_active == True)  # noqa: E712
        .order_by(Employee.name)
        .all()
    )
    return {
        "departments": _distinct(Employee.department),
        "designations": _distinct(Employee.designation),
        "employment_types": _distinct(Employee.employment_type),
        "managers": [{"id": i, "name": n} for i, n in managers],
    }
