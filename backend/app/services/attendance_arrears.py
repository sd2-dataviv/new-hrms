"""
59 B: attendance arrears. A correction approved for a month whose regular payroll is final changes that
month's attendance; the pay it makes or takes away is paid in the next month that is not final, as an
"Attendance arrears, <month>" earning (minus when it takes pay away), so the paid month is not reopened.

  settle(db, emp, day, actor)   after the change: works the month out again and puts the difference in
  drop_open(db, emp_id, y, m)   the month itself was reopened and computed again: its open arrears go
"""
from __future__ import annotations

from datetime import date

from sqlalchemy.orm import Session

from app.models.employee import Employee
from app.models.pay_inputs import PayInput

SOURCE = "attendance"
LOOK_AHEAD_MONTHS = 24


def label_for(year: int, month: int) -> str:
    from app.services.monthly_inputs import month_label
    return f"Attendance arrears, {month_label(year, month)}"


def _attendance_pay(gross, bonus, arrears, inputs) -> float:
    """The part of the gross that attendance makes: less bonus, pay-change arrears and one-time inputs."""
    return float(gross or 0) - float(bonus or 0) - float(arrears or 0) - sum(float(i.get("amount") or 0)
                                                                           for i in (inputs or []))


def _next_open(db: Session, emp_id: int, year: int, month: int) -> tuple[int, int]:
    from app.services.monthly_inputs import final_record
    y, m = year, month
    for _ in range(LOOK_AHEAD_MONTHS):
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
        if final_record(db, emp_id, y, m) is None:
            break
    return y, m


def settle(db: Session, emp: Employee, day: date, actor: Employee | None) -> dict | None:
    """{"year", "month", "amount", "owed"} put in the next open month, or None (the month is not final,
    nothing changed, or the month can't be worked out again)."""
    from app.services import payroll_service
    from app.services.audit_service import log_action
    from app.services.gulf_payroll import money_dp
    from app.services.monthly_inputs import final_record
    from app.services import org_scope
    rec = final_record(db, emp.id, day.year, day.month)
    if rec is None:
        return None
    try:
        fields, _ = payroll_service.calculate(db, emp, day.month, day.year)
    except ValueError:
        return None
    ent = org_scope.entity_of(db, emp)
    dp = money_dp(ent.currency if ent else "INR")
    owed = round(_attendance_pay(fields.get("gross_salary"), fields.get("bonus"), fields.get("arrears"),
                                 fields.get("input_items"))
                 - _attendance_pay(rec.gross_salary, rec.bonus, rec.arrears, rec.input_items), dp)
    label = label_for(day.year, day.month)
    rows = (db.query(PayInput).filter(PayInput.employee_id == emp.id, PayInput.source == SOURCE,
                                      PayInput.label == label).order_by(PayInput.id).all())
    paid = [r for r in rows if final_record(db, emp.id, r.year, r.month) is not None]
    open_rows = [r for r in rows if r not in paid]
    amount = round(owed - sum(float(r.amount) for r in paid), dp)
    y, m = (open_rows[0].year, open_rows[0].month) if open_rows else _next_open(db, emp.id, day.year, day.month)
    note = f"{day:%d %b} corrected"
    if open_rows:
        row = open_rows[0]
        for extra in open_rows[1:]:
            db.delete(extra)
        if abs(amount) < 10 ** -dp:
            db.delete(row)
        else:
            row.amount = amount
            if note not in (row.note or ""):
                row.note = f"{row.note}; {note}"[:300] if row.note else note
    elif abs(amount) >= 10 ** -dp:
        db.add(PayInput(employee_id=emp.id, year=y, month=m, kind="other", label=label, amount=amount, note=note,
                        source=SOURCE, created_by=actor.id if actor else None))
    else:
        return None
    db.commit()
    log_action(db, "attendance_arrears", actor.id if actor else None,
               {"employee_id": emp.id, "for": f"{day.year}-{day.month:02d}", "day": day.isoformat(),
                "paid_in": f"{y}-{m:02d}", "amount": amount, "owed": owed},
               resource_type="payroll", resource_id=rec.id)
    return {"year": y, "month": m, "amount": amount, "owed": owed}


def drop_open(db: Session, emp_id: int, year: int, month: int) -> int:
    """The month was computed again (reopened): it now pays its own attendance, so its arrears not yet paid go."""
    from app.services.monthly_inputs import final_record
    rows = (db.query(PayInput).filter(PayInput.employee_id == emp_id, PayInput.source == SOURCE,
                                      PayInput.label == label_for(year, month)).all())
    gone = [r for r in rows if final_record(db, emp_id, r.year, r.month) is None]
    for r in gone:
        db.delete(r)
    return len(gone)
