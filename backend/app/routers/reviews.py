from datetime import date

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import extract, func
from sqlalchemy.orm import Session


from app.core.database import get_db
from app.core.dependencies import ensure_hr_area, get_current_user, hr_may
from app.services import ai_model
from app.services.llm_service import complete
from app.models.attendance import AttendanceLog
from app.models.employee import Employee
from app.models.payroll import PayrollRecord

router = APIRouter(prefix="/reviews", tags=["Reviews"])

PERIOD_MONTHS = {
    "Q1":     [1, 2, 3],
    "Q2":     [4, 5, 6],
    "Q3":     [7, 8, 9],
    "Q4":     [10, 11, 12],
    "Annual": list(range(1, 13)),
}

TONE_INSTRUCTIONS = {
    "positive":      "Focus on achievements and strengths. Be encouraging and highlight the best aspects.",
    "constructive":  "Balance achievements with areas of improvement. Be honest but respectful.",
    "neutral":       "Be objective and data-driven. State facts without strong positive or negative bias.",
}


class ReviewRequest(BaseModel):
    employee_id:   int
    review_period: str   # Q1 / Q2 / Q3 / Q4 / Annual
    year:          int
    tone:          str = "constructive"   # positive / constructive / neutral


@router.post("/generate")
def generate_review(
    payload: ReviewRequest,
    db: Session = Depends(get_db),
    current_user: Employee = Depends(get_current_user),
):
    if current_user.role != "admin" and current_user.id != payload.employee_id:
        raise HTTPException(status_code=403, detail="Access denied")
    # Stage 3: a payroll officer writes nobody else's review; pay goes in only for whoever may see it
    ensure_hr_area(current_user, "performance", db, subject_id=payload.employee_id)
    with_pay = current_user.id == payload.employee_id or hr_may(current_user, "pay")

    if payload.review_period not in PERIOD_MONTHS:
        raise HTTPException(status_code=400, detail=f"Invalid period. Choose from: {list(PERIOD_MONTHS)}")
    if payload.tone not in TONE_INSTRUCTIONS:
        raise HTTPException(status_code=400, detail=f"Invalid tone. Choose from: {list(TONE_INSTRUCTIONS)}")

    employee = db.query(Employee).filter(Employee.id == payload.employee_id).first()
    if not employee:
        raise HTTPException(status_code=404, detail="Employee not found")

    months = PERIOD_MONTHS[payload.review_period]

    # --- Attendance data ---
    att_rows = (
        db.query(AttendanceLog)
        .filter(
            AttendanceLog.employee_id == payload.employee_id,
            extract("year", AttendanceLog.date) == payload.year,
            extract("month", AttendanceLog.date).in_(months),
            AttendanceLog.is_weekend == False,
        )
        .all()
    )

    total_days     = len(att_rows)
    late_days      = sum(1 for r in att_rows if r.is_late)
    half_days      = sum(1 for r in att_rows if r.is_half_day)
    total_active_h = round(sum(r.active_minutes for r in att_rows) / 60, 1)
    overtime_days  = sum(1 for r in att_rows if (r.overtime_minutes or 0) > 0)
    total_overtime_h = round(sum((r.overtime_minutes or 0) for r in att_rows) / 60, 1)

    # --- Payroll data ---
    payroll_rows = (
        db.query(PayrollRecord)
        .filter(
            PayrollRecord.employee_id == payload.employee_id,
            PayrollRecord.year == payload.year,
            PayrollRecord.month.in_(months),
            PayrollRecord.status == "final",          # Stage 3: never a draft HR hasn't released
            PayrollRecord.run_kind == "regular",
        )
        .all()
    ) if with_pay else []

    total_gross   = round(sum(r.gross_salary  for r in payroll_rows), 2)
    total_net     = round(sum(r.net_salary    for r in payroll_rows), 2)
    total_bonus   = round(sum(r.bonus         for r in payroll_rows), 2)
    avg_util_pct  = (
        round(sum(r.active_hours / r.expected_hours * 100 for r in payroll_rows if r.expected_hours) / len(payroll_rows), 1)
        if payroll_rows else 0
    )

    # --- Build prompt ---
    data_summary = f"""
Employee: {employee.name}
Designation: {employee.designation}
Department: {employee.department}
Review Period: {payload.review_period} {payload.year}
Employment Type: {getattr(employee, 'employment_type', 'full_time')}

ATTENDANCE SUMMARY ({payload.review_period} {payload.year}):
- Total working days recorded: {total_days}
- Late arrivals: {late_days} days
- Half days: {half_days} days
- Total active hours: {total_active_h}h
- Overtime: {total_overtime_h}h across {overtime_days} days

""".strip()
    if with_pay:
        data_summary += f"""

PAYROLL SUMMARY ({payload.review_period} {payload.year}):
- Total gross earnings: ₹{total_gross:,.2f}
- Total net take-home: ₹{total_net:,.2f}
- Total bonuses received: ₹{total_bonus:,.2f}
- Average utilization: {avg_util_pct}%"""

    system_prompt = (
        "You are an experienced HR manager writing professional employee performance reviews. "
        "Write reviews that are structured, specific to the data provided, and professionally worded. "
        "Do NOT make up projects, skills, or achievements not supported by the data. "
        "FORMATTING RULES: Use plain text only. No markdown symbols (no **, no *, no ##, no ###). "
        "Use numbered sections like '1. Overview', '2. Attendance & Punctuality', etc. "
        "Separate sections with a blank line. "
        f"Tone instruction: {TONE_INSTRUCTIONS[payload.tone]}"
    )

    user_prompt = f"""
Write a {payload.review_period} {payload.year} performance review for the following employee.
Base the review ONLY on the data provided below. Do not fabricate details.

{data_summary}

Structure the review with these sections:
1. Overview
2. Attendance & Punctuality
3. Productivity & Engagement
4. Compensation Highlights
5. Summary & Recommendations

Keep it professional, concise, and between 250-400 words.
""".strip()

    try:
        response = complete(
            db,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user",   "content": user_prompt},
            ],
            temperature=0.7,
            max_tokens=2000,
        )
        review_text = (response.choices[0].message.content or "").strip()
    except ai_model.AIUnavailable as e:
        raise HTTPException(status_code=503, detail=str(e))
    except Exception as e:  # noqa: BLE001 - the AI's failure, in words
        raise HTTPException(status_code=502, detail=ai_model.describe_error(e))
    if not review_text:
        raise HTTPException(status_code=502, detail="The AI model returned an empty review. Please try again.")

    return {
        "employee_id":     employee.id,
        "employee_name":   employee.name,
        "designation":     employee.designation,
        "department":      employee.department,
        "review_period":   payload.review_period,
        "year":            payload.year,
        "tone":            payload.tone,
        "review_text":     review_text,
        "data_summary":    data_summary,
        "attendance_days": total_days,
        "late_days":       late_days,
        "avg_utilization": avg_util_pct,
        "total_bonus":     total_bonus,
    }
