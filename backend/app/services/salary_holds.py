"""
Roadmap 26 F: skip a person's payroll for some months, or hold their pay.

  skip   not computed for those months (Run payroll lists them as skipped); comes back on its own after
  hold   computed and final as usual (PF / ESI / TDS and the returns are right), but left out of the bank,
         cash and WPS files until HR releases it; then paid by the "released salaries" file (once)

  skip_for / hold_for / payment_status_for     what payroll reads
  create / release / remove / listing          the page
  released_rows / remind                       the released file, the 60-day reminder
"""
from __future__ import annotations

import calendar
from datetime import date, datetime, timedelta

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models.employee import Employee
from app.models.pay_inputs import HOLD_KINDS, SalaryHold
from app.models.payroll import PayrollRecord

REMIND_AFTER_DAYS = 60


class SkippedMonth(ValueError):
    """compute_payroll for a month HR skipped."""

    def __init__(self, hold: SalaryHold):
        self.hold = hold
        super().__init__(f"Skipped by HR for {span(hold)}: {hold.reason}")


class SettledMonth(SkippedMonth):
    """The month's salary is in a full & final settlement: no regular payslip (it would be paid twice)."""

    def __init__(self, settlement):
        self.hold, self.settlement = None, settlement
        ValueError.__init__(self, f"Paid in the full & final #{settlement.id} ({settlement.status}): "
                                  f"last day {settlement.last_working_day:%d %b %Y}")


def settlement_for(db: Session, employee_id: int, year: int, month: int):
    """A draft or approved full & final whose last month (with its salary line) is this one."""
    from app.models.compliance import FinalSettlement
    for s in (db.query(FinalSettlement).filter(FinalSettlement.employee_id == employee_id,
                                               FinalSettlement.status.in_(("draft", "approved")))
              .order_by(FinalSettlement.id.desc())):
        lwd = s.last_working_day
        if (lwd.year, lwd.month) == (year, month) and any(i.get("code") == "salary" for i in (s.items or [])):
            return s
    return None


def _err(loc: list, msg: str) -> HTTPException:
    return HTTPException(422, [{"loc": ["body", *loc], "msg": msg, "type": "value_error"}])


def _key(y, m) -> int:
    return int(y) * 12 + int(m)


def label(y: int, m: int) -> str:
    return f"{calendar.month_abbr[m]} {y}"


def span(h: SalaryHold) -> str:
    start = label(h.from_year, h.from_month)
    if h.to_year is None:
        return f"from {start}"
    end = label(h.to_year, h.to_month)
    return start if end == start else f"{start} – {end}"


def covers(h: SalaryHold, y: int, m: int) -> bool:
    k = _key(y, m)
    return _key(h.from_year, h.from_month) <= k and (h.to_year is None or k <= _key(h.to_year, h.to_month))


def _open(db: Session, employee_id: int, kind: str | None = None) -> list[SalaryHold]:
    q = db.query(SalaryHold).filter(SalaryHold.employee_id == employee_id, SalaryHold.released_at.is_(None))
    if kind:
        q = q.filter(SalaryHold.kind == kind)
    return q.all()


def skip_for(db: Session, employee_id: int, year: int, month: int) -> SalaryHold | None:
    return next((h for h in _open(db, employee_id, "skip") if covers(h, year, month)), None)


def hold_for(db: Session, employee_id: int, year: int, month: int) -> SalaryHold | None:
    return next((h for h in _open(db, employee_id, "hold") if covers(h, year, month)), None)


def payment_status_for(db: Session, employee_id: int, year: int, month: int, current: str | None) -> str | None:
    """held while a hold covers the month (or Payroll's new-hire check is open, Phase 5); a month already released
    stays released (paid by that file)."""
    from app.services import payroll_checks
    if hold_for(db, employee_id, year, month) is not None or payroll_checks.blocks_pay(db, employee_id):
        return "held"
    return "released" if current == "released" else None


# ─────────────────────────────────────────────────────────────── the page

def view(h: SalaryHold, names: dict | None = None, held_total: float | None = None) -> dict:
    names = names or {}
    return {"id": h.id, "employee_id": h.employee_id, "name": h.employee.name if h.employee else None,
            "code": h.employee.employee_code if h.employee else None, "kind": h.kind, "span": span(h),
            "from": f"{h.from_year}-{h.from_month:02d}",
            "to": f"{h.to_year}-{h.to_month:02d}" if h.to_year is not None else None,
            "reason": h.reason, "source": h.source, "by": names.get(h.created_by),
            "created_at": h.created_at.isoformat() if h.created_at else None,
            "released_at": h.released_at.isoformat() if h.released_at else None,
            "released_by": names.get(h.released_by), "release_note": h.release_note,
            "held_total": held_total}


def _held_records(db: Session, h: SalaryHold) -> list[PayrollRecord]:
    rows = db.query(PayrollRecord).filter(PayrollRecord.employee_id == h.employee_id, PayrollRecord.run_kind == "regular").all()
    return [r for r in rows if covers(h, r.year, r.month)]


def listing(db: Session, active: bool = True) -> list[dict]:
    q = db.query(SalaryHold)
    if active:
        q = q.filter(SalaryHold.released_at.is_(None))
    rows = q.order_by(SalaryHold.created_at.desc()).all()
    ids = {i for h in rows for i in (h.created_by, h.released_by) if i}
    names = {e.id: e.name for e in db.query(Employee).filter(Employee.id.in_(ids or [-1]))}
    t = date.today()
    out = []
    for h in rows:
        if h.employee is None:                                 # outside this HR's companies
            continue
        if active and h.kind == "skip" and h.to_year is not None and _key(h.to_year, h.to_month) < _key(t.year, t.month):
            continue                                           # a skip that is over
        total = (round(sum(float(r.net_salary or 0) for r in _held_records(db, h) if r.payment_status == "held"), 2)
                 if h.kind == "hold" else None)
        out.append(view(h, names, total))
    return out


def _month(value: str | None, field: str, required: bool) -> tuple[int, int] | None:
    if not value:
        if required:
            raise _err([field], "A month")
        return None
    try:
        y, m = (int(x) for x in str(value).split("-")[:2])
        if not (1 <= m <= 12 and 2000 <= y <= 2100):
            raise ValueError
    except (TypeError, ValueError):
        raise _err([field], "A month (YYYY-MM)") from None
    return y, m


def create(db: Session, hr: Employee, emp: Employee, kind: str, from_month: str, to_month: str | None,
           reason: str | None, source: str = "screen", request=None, commit: bool = True) -> SalaryHold:
    if kind not in HOLD_KINDS:
        raise _err(["kind"], "Skip or hold")
    if emp.id == hr.id:
        raise HTTPException(403, "Another HR person holds or skips your own salary")
    start = _month(from_month, "from_month", True)
    end = _month(to_month, "to_month", kind == "skip")
    if end is not None and _key(*end) < _key(*start):
        raise _err(["to_month"], "On or after the first month")
    reason = (reason or "").strip()[:300]
    if len(reason) < 3:
        raise _err(["reason"], "Why (for HR and the audit; the worker doesn't see it)")
    finals = [r for r in db.query(PayrollRecord).filter(PayrollRecord.employee_id == emp.id,
                                                        PayrollRecord.status == "final", PayrollRecord.run_kind == "regular")
              if _key(r.year, r.month) >= _key(*start) and (end is None or _key(r.year, r.month) <= _key(*end))]
    if finals:
        f = min(finals, key=lambda r: _key(r.year, r.month))
        raise HTTPException(409, f"{emp.name}'s payroll for {label(f.year, f.month)} is already final: "
                                 "start after it, or reopen it first")
    new = SalaryHold(employee_id=emp.id, kind=kind, from_year=start[0], from_month=start[1],
                     to_year=end[0] if end else None, to_month=end[1] if end else None, reason=reason,
                     source=source, created_by=hr.id)
    for h in _open(db, emp.id):
        a1, a2 = _key(h.from_year, h.from_month), (_key(h.to_year, h.to_month) if h.to_year is not None else 10 ** 9)
        b1, b2 = _key(*start), (_key(*end) if end else 10 ** 9)
        if a1 <= b2 and b1 <= a2:
            raise HTTPException(409, f"{emp.name} already has a {h.kind} for {span(h)}: release or remove it first")
    db.add(new)
    db.flush()
    if kind == "hold":
        for r in _held_records(db, new):
            r.payment_status = "held"
    if commit:
        db.commit()
        _log(db, hr, "salary_hold_created", new, request)
    return new


def release(db: Session, hr: Employee, h: SalaryHold, note: str | None, request=None) -> dict:
    if h.released_at is not None:
        raise HTTPException(409, "Already released")
    if h.kind != "hold":
        raise HTTPException(409, "A skip ends on its own: remove it to end it early")
    if h.employee_id == hr.id:
        raise HTTPException(403, "Another HR person releases your own salary")
    now = datetime.utcnow()
    if h.to_year is None:                                   # open-ended: it covered up to this month
        t = date.today()
        h.to_year, h.to_month = t.year, t.month
    h.released_at, h.released_by, h.release_note = now, hr.id, (note or "").strip()[:300] or None
    total = 0.0
    from app.services import payroll_checks
    waiting = payroll_checks.blocks_pay(db, h.employee_id)       # Phase 5: Payroll's check releases these itself
    for r in _held_records(db, h):
        if r.payment_status == "held" and not waiting:
            r.payment_status, r.released_at = "released", now
            total += float(r.net_salary or 0) if r.status == "final" else 0.0
    db.commit()
    _log(db, hr, "salary_hold_released", h, request, {"released_total": round(total, 2)})
    return view(h)


def remove(db: Session, hr: Employee, h: SalaryHold, request=None) -> None:
    """Only before any of its months has a payroll record (otherwise release it)."""
    if h.employee_id == hr.id:
        raise HTTPException(403, "Another HR person changes your own salary hold")
    if h.kind == "hold" and _held_records(db, h):
        raise HTTPException(409, "Payroll was already computed for a month of it: release it instead")
    _log(db, hr, "salary_hold_removed", h, request)
    db.delete(h)
    db.commit()


def _log(db, hr: Employee, action: str, h: SalaryHold, request=None, extra: dict | None = None) -> None:
    from app.services.audit_service import log_action
    log_action(db, action, hr.id, {"employee_id": h.employee_id, "kind": h.kind, "span": span(h), "reason": h.reason,
                                   **(extra or {})}, request=request, resource_type="employee",
               resource_id=h.employee_id)


# ─────────────────────────────────────────────────────────────── files and reminders

def released_rows(db: Session, start: date, end: date) -> list[list]:
    """The bank file of salaries released between start and end (final records paid by bank)."""
    from app.models.compliance import EmployeeStatutory
    recs = (db.query(PayrollRecord).filter(PayrollRecord.payment_status == "released", PayrollRecord.status == "final", PayrollRecord.run_kind == "regular",
                                           PayrollRecord.released_at >= datetime.combine(start, datetime.min.time()),
                                           PayrollRecord.released_at < datetime.combine(end + timedelta(days=1),
                                                                                         datetime.min.time()))
            .order_by(PayrollRecord.released_at).all())
    stats = {s.employee_id: s for s in db.query(EmployeeStatutory).filter(
        EmployeeStatutory.employee_id.in_([r.employee_id for r in recs] or [-1]))}
    out = []
    for r in recs:
        e, s = r.employee, stats.get(r.employee_id)
        if e is None or (r.net_salary or 0) <= 0:
            continue
        bank = s is not None and s.payment_mode != "cash" and s.bank_account and s.bank_ifsc
        out.append([e.name, s.bank_account if bank else "", s.bank_ifsc if bank else "", f"{float(r.net_salary):.2f}",
                    f"Salary {calendar.month_abbr[r.month]} {r.year} (released)", e.id,
                    "" if bank else "Cash / no bank account on file"])
    return out


def remind(db: Session, now: datetime | None = None) -> int:
    """Pay HR is told once about a hold open longer than REMIND_AFTER_DAYS."""
    from app.services.notification_service import notify
    now = now or datetime.utcnow()
    due = (db.query(SalaryHold).filter(SalaryHold.kind == "hold", SalaryHold.released_at.is_(None),
                                       SalaryHold.reminded_at.is_(None),
                                       SalaryHold.created_at <= now - timedelta(days=REMIND_AFTER_DAYS)).all())
    if not due:
        return 0
    from app.services.org_scope import hr_covering
    for h in due:
        name = h.employee.name if h.employee else f"#{h.employee_id}"
        for uid in hr_covering(db, h.employee, "pay"):
            if uid == h.employee_id:
                continue
            notify(db, uid, title="Salary on hold for 60 days",
                   message=f"{name}'s pay has been on hold {span(h)}: {h.reason}. Release it or keep holding.",
                   category="payroll", link="/payroll?tab=holds")
        h.reminded_at = now
    db.commit()
    return len(due)
