from datetime import date

from fastapi import APIRouter, Depends, Query
from sqlalchemy import extract, func
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.permissions import ANALYTICS_ORG_READ
from app.core.dependencies import require_permission
from app.core.fast_json import fast_get
from app.models.attendance import AttendanceLog
from app.models.employee import Employee
from app.models.payroll import PayrollRecord
from app.models.payroll import PayrollRecord

router = APIRouter(prefix="/analytics", tags=["Analytics"])


def _month_range(year: int, month: int) -> tuple[date, date]:
    """The month's first and last day (filters by date range can use the date index)."""
    import calendar
    return date(year, month, 1), date(year, month, calendar.monthrange(year, month)[1])


@router.get("/dashboard")
def dashboard(
    db: Session = Depends(get_db),
    current_user: Employee = Depends(require_permission(ANALYTICS_ORG_READ)),
):
    today = date.today()
    month, year = today.month, today.year

    total_employees = db.query(func.count(Employee.id)).scalar()
    active_employees = db.query(func.count(Employee.id)).filter(Employee.is_active == True).scalar()

    # attendance this month — exclude weekends and holidays. Summed in SQL (not every row
    # loaded), over the month's date range (the date index, not extract() on every row).
    first, last = _month_range(year, month)
    total_active_min, total_tracked = (
        db.query(
            func.coalesce(func.sum(AttendanceLog.active_minutes), 0),
            func.coalesce(func.sum(AttendanceLog.active_minutes + AttendanceLog.idle_minutes), 0),
        )
        .filter(
            AttendanceLog.date >= first,
            AttendanceLog.date <= last,
            AttendanceLog.is_weekend == False,
            AttendanceLog.is_holiday == False,
        )
        .one()
    )
    avg_productivity = (total_active_min / total_tracked * 100) if total_tracked > 0 else 0.0

    # department distribution — active employees only, so the bars match the
    # "Active Employees" KPI and don't count people who have left/been deactivated.
    dept_rows = (
        db.query(Employee.department, func.count(Employee.id))
        .filter(Employee.is_active == True)  # noqa: E712
        .group_by(Employee.department)
        .all()
    )
    department_distribution = {dept or "Unassigned": count for dept, count in dept_rows}

    # top 3 performers by active minutes this month (people still here: QA3)
    top_rows = (
        db.query(
            AttendanceLog.employee_id,
            func.sum(AttendanceLog.active_minutes).label("total_active"),
        )
        .join(Employee, Employee.id == AttendanceLog.employee_id)
        .filter(
            Employee.is_active == True,  # noqa: E712
            AttendanceLog.date >= first,
            AttendanceLog.date <= last,
            AttendanceLog.is_weekend == False,
            AttendanceLog.is_holiday == False,
        )
        .group_by(AttendanceLog.employee_id)
        .order_by(func.sum(AttendanceLog.active_minutes).desc())
        .limit(3)
        .all()
    )
    top_performers = []
    for emp_id, total_active in top_rows:
        emp = db.query(Employee).filter(Employee.id == emp_id).first()
        if emp:
            top_performers.append({"employee": emp.name, "active_minutes": total_active})

    return {
        "total_employees": total_employees,
        "active_employees": active_employees,
        "current_month": f"{month}/{year}",
        "average_productivity_score": round(avg_productivity, 2),
        "department_distribution": department_distribution,
        "top_performers": top_performers,
    }


@fast_get(router, "/productivity")
def productivity(
    month: int = Query(None, ge=1, le=12),
    year: int = Query(None, ge=2000, le=2100),
    db: Session = Depends(get_db),
    current_user: Employee = Depends(require_permission(ANALYTICS_ORG_READ)),
):
    today = date.today()
    month = month or today.month
    year = year or today.year
    try:
        first, last = _month_range(year, month)
    except ValueError:                       # no such month: no rows, as before
        return {"month": month, "year": year, "data": []}

    rows = (
        db.query(
            AttendanceLog.employee_id,
            func.sum(AttendanceLog.active_minutes).label("active"),
            func.sum(AttendanceLog.idle_minutes).label("idle"),
            func.count(AttendanceLog.id).label("days"),
        )
        .filter(
            AttendanceLog.date >= first,
            AttendanceLog.date <= last,
            AttendanceLog.is_weekend == False,
            AttendanceLog.is_holiday == False,
        )
        .group_by(AttendanceLog.employee_id)
        .all()
    )

    # everyone's name and department in one query (not one per person); columns only, not whole rows
    people = {e.id: e for e in db.query(Employee.id, Employee.name, Employee.department)
              .filter(Employee.id.in_([r[0] for r in rows] or [-1]))}
    result = []
    for emp_id, active, idle, days in rows:
        emp = people.get(emp_id)
        if not emp:
            continue
        total = (active or 0) + (idle or 0)
        score = ((active or 0) / total * 100) if total > 0 else 0.0
        result.append(
            {
                "employee_id": emp_id,
                "name": emp.name,
                "department": emp.department,
                "active_minutes": active or 0,
                "idle_minutes": idle or 0,
                "days_present": days,
                "productivity_score": round(score, 2),
            }
        )

    result.sort(key=lambda x: x["productivity_score"], reverse=True)
    return {"month": month, "year": year, "data": result}


@router.get("/anomalies")
def anomalies(
    db: Session = Depends(get_db),
    current_user: Employee = Depends(require_permission(ANALYTICS_ORG_READ)),
):
    today = date.today()
    month, year = today.month, today.year

    all_employees = db.query(Employee).filter(Employee.is_active == True).all()

    # employees absent today
    logged_today_ids = {
        r[0]
        for r in db.query(AttendanceLog.employee_id)
        .filter(AttendanceLog.date == today)
        .all()
    }
    absent_today = [
        {"id": e.id, "name": e.name, "department": e.department}
        for e in all_employees
        if e.id not in logged_today_ids
    ]

    # low productivity this month (< 50%)
    rows = (
        db.query(
            AttendanceLog.employee_id,
            func.sum(AttendanceLog.active_minutes).label("active"),
            func.sum(AttendanceLog.idle_minutes).label("idle"),
        )
        .filter(
            extract("month", AttendanceLog.date) == month,
            extract("year", AttendanceLog.date) == year,
        )
        .group_by(AttendanceLog.employee_id)
        .all()
    )

    low_productivity = []
    for emp_id, active, idle in rows:
        total = (active or 0) + (idle or 0)
        if total == 0:
            continue
        score = (active or 0) / total * 100
        if score < 50:
            emp = db.query(Employee).filter(Employee.id == emp_id).first()
            if emp:
                low_productivity.append(
                    {
                        "id": emp_id,
                        "name": emp.name,
                        "department": emp.department,
                        "productivity_score": round(score, 2),
                    }
                )

    return {
        "absent_today": absent_today,
        "low_productivity_this_month": low_productivity,
    }


@router.get("/attrition")
def attrition_prediction(
    db: Session = Depends(get_db),
    current_user: Employee = Depends(require_permission(ANALYTICS_ORG_READ)),
):
    employees = db.query(Employee).filter(Employee.is_active == True).all()
    result = []

    for emp in employees:
        logs = (
            db.query(AttendanceLog)
            .filter(
                AttendanceLog.employee_id == emp.id,
                AttendanceLog.is_weekend == False,
                AttendanceLog.is_holiday == False,
            )
            .all()
        )
        payroll_records = (
            db.query(PayrollRecord)
            .filter(PayrollRecord.employee_id == emp.id, PayrollRecord.run_kind == "regular")
            .order_by(PayrollRecord.year.desc(), PayrollRecord.month.desc())
            .limit(3)
            .all()
        )

        total_active  = sum(l.active_minutes for l in logs)
        total_tracked = sum(l.active_minutes + l.idle_minutes for l in logs)
        productivity  = (total_active / total_tracked * 100) if total_tracked > 0 else 0

        days_present    = len(logs)
        attendance_rate = min((days_present / 22) * 100, 100)

        avg_utilization = 0.0
        if payroll_records:
            vals = [p.active_hours / p.expected_hours * 100 for p in payroll_records if p.expected_hours > 0]
            avg_utilization = sum(vals) / len(vals) if vals else 0.0

        # Rule-based risk scoring (0–100, higher = more at risk)
        risk = 0
        if days_present == 0:
            risk = 80
        else:
            if productivity    < 30:  risk += 40
            elif productivity  < 50:  risk += 25
            elif productivity  < 70:  risk += 10

            if attendance_rate < 50:  risk += 35
            elif attendance_rate < 75: risk += 20
            elif attendance_rate < 90: risk += 5

            if avg_utilization < 30:  risk += 25
            elif avg_utilization < 50: risk += 15
            elif avg_utilization < 70: risk += 5

        risk = min(risk, 100)
        risk_level = "High" if risk >= 60 else "Medium" if risk >= 30 else "Low"

        result.append({
            "employee_id":          emp.id,
            "name":                 emp.name,
            "department":           emp.department,
            "productivity_score":   round(productivity, 1),
            "attendance_rate":      round(attendance_rate, 1),
            "salary_utilization":   round(avg_utilization, 1),
            "attrition_risk_score": risk,
            "risk_level":           risk_level,
        })

    result.sort(key=lambda x: x["attrition_risk_score"], reverse=True)
    return {"predictions": result}
