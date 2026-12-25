"""
Roadmap 28 I: salary advance on request, out of the pay earned so far this month.

  settings_of / save_settings   per company: on / off, share %, monthly cap, minimum, requests a month,
                                open from / to day, interns allowed (off at first)
  available(db, emp)            what the worker may take now, with the working, or why not
  ask / cancel / approve / reject
  paid(db, adv, when, ref)      from a payment line: the advance becomes an EmployeeLoan (kind advance)
                                recovered in this month's payroll;  unpaid(...) on a reversal
  listing / outstanding
"""
from __future__ import annotations

import calendar
import json
import math
from datetime import date, datetime

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models.advance import SalaryAdvance
from app.models.app_setting import AppSetting
from app.models.compliance import EmployeeLoan
from app.models.employee import Employee
from app.models.payroll import PayrollRecord

KEY = "salary_advances"
LIVE = ("requested", "approved", "paid")
# the cap and the minimum in each currency (decision 1: ₹10,000 / ₹500 and the like)
CAPS = {"INR": (10_000.0, 500.0), "AED": (500.0, 50.0), "SAR": (500.0, 50.0), "QAR": (500.0, 50.0),
        "OMR": (50.0, 5.0), "KWD": (40.0, 5.0), "BHD": (50.0, 5.0)}
STEP = {"INR": 100.0}


def _err(loc: list, msg: str) -> HTTPException:
    return HTTPException(422, [{"loc": ["body", *loc], "msg": msg, "type": "value_error"}])


def defaults(currency: str = "INR") -> dict:
    cap, minimum = CAPS.get(currency, (500.0, 50.0))
    return {"enabled": False, "share": 50.0, "cap": cap, "minimum": minimum, "per_month": 2, "open_from": 5,
            "open_to": 25, "interns": False}


def _all(db: Session) -> dict:
    row = db.get(AppSetting, KEY)
    try:
        return json.loads(row.value) if row and row.value else {}
    except ValueError:
        return {}


def _entity(db: Session, emp: Employee):
    from app.services import org_scope
    return org_scope.entity_of(db, emp)


def settings_of(db: Session, entity) -> dict:
    cur = getattr(entity, "currency", None) or "INR"
    return {**defaults(cur), **(_all(db).get(str(entity.id if entity else 0)) or {}), "currency": cur}


def save_settings(db: Session, hr: Employee, entity, data: dict, request=None) -> dict:
    s = {k: v for k, v in settings_of(db, entity).items() if k != "currency"}
    for k in ("enabled", "interns"):
        if k in data and data[k] is not None:
            s[k] = bool(data[k])
    for k, lo, hi in (("share", 0, 100), ("cap", 0, 10_000_000), ("minimum", 0, 10_000_000)):
        if k in data and data[k] is not None:
            v = float(data[k])
            if not lo <= v <= hi:
                raise _err([k], f"{lo} to {hi}")
            s[k] = round(v, 2)
    for k, lo, hi in (("per_month", 1, 10), ("open_from", 1, 28), ("open_to", 1, 31)):
        if k in data and data[k] is not None:
            v = int(data[k])
            if not lo <= v <= hi:
                raise _err([k], f"{lo} to {hi}")
            s[k] = v
    if s["open_from"] > s["open_to"]:
        raise _err(["open_to"], "On or after the opening day")
    if s["minimum"] > s["cap"]:
        raise _err(["minimum"], "Not more than the monthly cap")
    allx = _all(db)
    allx[str(entity.id if entity else 0)] = s
    row = db.get(AppSetting, KEY)
    if row is None:
        db.add(AppSetting(key=KEY, value=json.dumps(allx)))
    else:
        row.value = json.dumps(allx)
    db.commit()
    from app.services.audit_service import log_action
    log_action(db, "salary_advance_settings", hr.id, {"entity_id": entity.id if entity else None, **s},
               request=request, resource_type="payroll")
    return settings_of(db, entity)


def today_for(db: Session, emp: Employee) -> date:
    from app.services import location_service
    loc = location_service.location_for(db, emp)
    return location_service.now_in(loc.timezone if loc else location_service.FALLBACK_TIMEZONE).date()


def _floor(x: float, currency: str) -> float:
    step = STEP.get(currency, 1.0)
    return max(0.0, math.floor(round(x, 2) / step) * step)


def _taken(db: Session, emp_id: int, y: int, m: int, exclude: int | None = None) -> list[SalaryAdvance]:
    return [a for a in db.query(SalaryAdvance).filter(SalaryAdvance.employee_id == emp_id, SalaryAdvance.year == y,
                                                      SalaryAdvance.month == m, SalaryAdvance.status.in_(LIVE))
            if a.id != exclude]


def _amount(a: SalaryAdvance) -> float:
    return float(a.approved_amount if a.approved_amount is not None else a.amount)


def why_not(db: Session, emp: Employee, on: date, s: dict) -> str | None:
    from app.services import probation, salary_holds
    if not s["enabled"]:
        return "Salary advances are not turned on for your company"
    if not emp.is_active:
        return "Your employment is not active"
    if getattr(emp, "agency_id", None):
        return "Contractors' staff are paid by their agency"
    if getattr(emp, "employment_type", None) == "intern" and not s["interns"]:
        return "Interns can't ask for an advance"
    if getattr(emp, "last_working_day", None):
        return "Your last working day is set"
    if probation.blocks_loans(db, emp):
        return "Advances start after your confirmation"
    if salary_holds.skip_for(db, emp.id, on.year, on.month) or salary_holds.hold_for(db, emp.id, on.year, on.month):
        return "Your salary this month is on hold"
    from app.services import payroll_checks
    if payroll_checks.blocks_pay(db, emp.id):                          # Phase 5
        return "Payroll is still checking your new-hire details"
    final = (db.query(PayrollRecord.id).filter(PayrollRecord.employee_id == emp.id, PayrollRecord.year == on.year,
                                               PayrollRecord.month == on.month, PayrollRecord.status == "final",
                                               PayrollRecord.run_kind == "regular").first())
    if final:
        return "This month's payslip is already final"
    if not s["open_from"] <= on.day <= s["open_to"]:
        return f"Advances can be asked from the {s['open_from']}th to the {s['open_to']}th of the month"
    return None


def earned(db: Session, emp: Employee, on: date) -> dict:
    """This month's net pay so far (the payroll calculation, not saved), before this month's own advances."""
    from app.services import payroll_service
    fields, _ = payroll_service.calculate(db, emp, on.month, on.year)
    adv_loans = {a.loan_id for a in _taken(db, emp.id, on.year, on.month) if a.loan_id}
    own = round(sum(amt for lid, amt in (fields.get("_loan_recoveries") or []) if lid in adv_loans), 2)
    paid_back = round(float(fields.get("reimbursement") or 0), 2)   # 42: expense claims aren't earned pay
    net = round(float(fields.get("net_salary") or 0) + own - paid_back, 2)
    return {"net": max(0.0, net), "gross": round(float(fields.get("gross_salary") or 0), 2),
            "paid_days": fields.get("paid_days"), "days_in_month": fields.get("days_in_month"),
            "deductions": round(float(fields.get("gross_salary") or 0) - net, 2),
            "currency": fields.get("currency") or "INR"}


def available(db: Session, emp: Employee, exclude: int | None = None, on: date | None = None) -> dict:
    """`on`: the day the limit is worked out for (today; an advance's own month when it is approved later)."""
    ent = _entity(db, emp)
    s = settings_of(db, ent)
    on = on or today_for(db, emp)
    out = {"year": on.year, "month": on.month, "currency": s["currency"], "settings": s, "available": 0.0,
           "can_ask": False, "why_not": None}
    why = why_not(db, emp, on, s)
    taken = _taken(db, emp.id, on.year, on.month, exclude)
    if why is None and len(taken) >= int(s["per_month"]):
        why = f"You have asked {len(taken)} times this month (the limit)"
    if why:
        return {**out, "why_not": why}
    try:
        e = earned(db, emp, on)
    except ValueError:                                    # no attendance this month yet
        return {**out, "why_not": "No pay earned yet this month (no attendance)"}
    if e["gross"] <= 0 and float(e.get("paid_days") or 0) > 0:     # days worked, no pay: no salary set
        return {**out, "earned": e, "why_not": "Your salary isn't set up yet: ask HR"}
    used = round(sum(_amount(a) for a in taken), 2)
    room = min(e["net"] * float(s["share"]) / 100, float(s["cap"])) - used
    can = _floor(room, s["currency"])
    working = {**e, "share": s["share"], "cap": s["cap"], "taken": used, "limit": can, "on": on.isoformat()}
    if can < float(s["minimum"]):
        return {**out, "earned": e, "working": working,
                "why_not": "Not enough pay earned yet this month" if not used else "You have taken what you can this month"}
    return {**out, "earned": e, "working": working, "available": can, "can_ask": True}


# ─────────────────────────────────────────────────────────────── asking and deciding

def _tell(db: Session, emp: Employee, event: str, title: str, message: str, **params) -> None:
    try:
        from app.services import messaging
        from app.services.notification_service import notify
        notify(db, emp.id, title=title, message=message, category="payroll", link="/payroll", event=event, params=params)
        messaging.notify_employee(db, emp, event, name=(emp.name or "").split(" ")[0], **params)
    except Exception as e:  # noqa: BLE001  (a message never undoes the decision)
        import logging
        logging.getLogger(__name__).warning("advance message failed: %s", e)


def _hook(db: Session, event: str, a: SalaryAdvance, **extra) -> None:
    """28 P: the advance's webhook."""
    from app.services import webhooks
    e = a.employee
    webhooks.emit(db, event, {"advance_id": a.id, "employee_id": a.employee_id,
                              "employee_code": e.employee_code if e else None, "amount": a.amount,
                              "approved_amount": a.approved_amount, "currency": a.currency, "status": a.status,
                              "year": a.year, "month": a.month, **extra})


def _money(a: SalaryAdvance, amount: float | None = None) -> str:
    return f"{a.currency} {float(amount if amount is not None else _amount(a)):,.2f}"


def ask(db: Session, emp: Employee, amount, reason: str | None, request=None) -> SalaryAdvance:
    try:
        amount = round(float(amount), 2)
    except (TypeError, ValueError):
        raise _err(["amount"], "An amount") from None
    av = available(db, emp)
    if not av["can_ask"]:
        raise HTTPException(409, av["why_not"])
    s = av["settings"]
    if amount < float(s["minimum"]):
        raise _err(["amount"], f"At least {av['currency']} {float(s['minimum']):,.0f}")
    if amount > av["available"] + 0.004:
        raise _err(["amount"], f"Up to {av['currency']} {av['available']:,.0f} now")
    ent = _entity(db, emp)
    a = SalaryAdvance(employee_id=emp.id, entity_id=ent.id if ent else None, year=av["year"], month=av["month"],
                      amount=amount, currency=av["currency"], working=av["working"], status="requested",
                      reason=(reason or "").strip()[:300] or None)
    db.add(a)
    db.commit()
    from app.services.audit_service import log_action
    log_action(db, "salary_advance_asked", emp.id, {"advance_id": a.id, "amount": amount}, request=request,
               resource_type="payroll")
    _tell_hr(db, emp, a)
    _hook(db, "advance.requested", a)
    return a


def _tell_hr(db: Session, emp: Employee, a: SalaryAdvance) -> None:
    from app.services.notification_service import notify
    try:
        from app.services.org_scope import hr_covering
        for hid in hr_covering(db, emp, "pay"):              # only pay HR of the person's company
            notify(db, hid, title="Salary advance asked", message=f"{emp.name} asked for {_money(a)}.",
                   category="payroll", link="/payroll?tab=advances")
        if emp.reporting_manager_id:                         # decision 3: the manager is told
            notify(db, emp.reporting_manager_id, title="Salary advance asked",
                   message=f"{emp.name} asked for a salary advance of {_money(a)}.", category="payroll")
    except Exception:  # noqa: BLE001
        pass


def cancel(db: Session, emp: Employee, a: SalaryAdvance) -> SalaryAdvance:
    if a.employee_id != emp.id:
        raise HTTPException(404, "Advance not found")
    if a.status != "requested":
        raise HTTPException(409, f"This advance is {a.status}")
    a.status = "cancelled"
    db.commit()
    return a


def approve(db: Session, hr: Employee, a: SalaryAdvance, amount=None, request=None) -> SalaryAdvance:
    if a.status != "requested":
        raise HTTPException(409, f"This advance is {a.status}")
    if a.employee_id == hr.id:
        raise HTTPException(403, "Another pay HR person decides your own advance")
    emp = a.employee
    give = round(float(amount), 2) if amount not in (None, "") else float(a.amount)
    if give <= 0 or give > float(a.amount) + 0.004:
        raise _err(["amount"], "More than 0 and not more than was asked")
    on = today_for(db, emp)
    if (on.year, on.month) != (a.year, a.month):              # asked last month: that day's limit
        asked = (a.working or {}).get("on")
        on = date.fromisoformat(asked) if asked else (a.created_at.date() if a.created_at else on)
    av = available(db, emp, exclude=a.id, on=on)              # the limit checked again
    if not av["can_ask"]:
        when = f" for {calendar.month_name[a.month]} {a.year}" if (on.year, on.month) == (a.year, a.month) else ""
        raise HTTPException(409, f"Can't be approved{when}: {av['why_not']}"
                                 + (" (reject it; they can ask again this month)" if "final" in av["why_not"] else ""))
    if give > av["available"] + 0.004:
        raise HTTPException(409, f"Up to {a.currency} {av['available']:,.0f} can be given now "
                                 "(approve a smaller amount)")
    a.status, a.approved_amount, a.decided_by, a.decided_at = "approved", give, hr.id, datetime.utcnow()
    a.working = {**(a.working or {}), "at_approval": av["working"]}
    db.commit()
    from app.services.audit_service import log_action
    log_action(db, "salary_advance_approved", hr.id, {"advance_id": a.id, "amount": give}, request=request,
               resource_type="payroll")
    _tell(db, emp, "advance_approved", "Salary advance approved",
          f"Your salary advance of {_money(a)} is approved. It will be paid soon.", amount=_money(a))
    _hook(db, "advance.decided", a, decision="approved")
    return a


def reject(db: Session, hr: Employee, a: SalaryAdvance, reason: str | None, request=None) -> SalaryAdvance:
    reason = (reason or "").strip()
    if len(reason) < 3:
        raise _err(["reason"], "Why it is not approved")
    if a.status not in ("requested", "approved"):
        raise HTTPException(409, f"This advance is {a.status}")
    from app.models.payout import PayoutLine
    if db.query(PayoutLine.id).filter(PayoutLine.advance_id == a.id,
                                      PayoutLine.status.in_(("ready", "processing", "paid", "outside"))).first():
        raise HTTPException(409, "This advance is in a payment batch: cancel that line first")
    if a.employee_id == hr.id:
        raise HTTPException(403, "Another pay HR person decides your own advance")
    a.status, a.reject_reason, a.decided_by, a.decided_at = "rejected", reason[:300], hr.id, datetime.utcnow()
    db.commit()
    from app.services.audit_service import log_action
    log_action(db, "salary_advance_rejected", hr.id, {"advance_id": a.id, "reason": reason[:300]}, request=request,
               resource_type="payroll")
    _tell(db, a.employee, "advance_rejected", "Salary advance not approved",
          f"Your salary advance of {_money(a, a.amount)} was not approved: {reason}.", amount=_money(a, a.amount),
          reason=reason)
    _hook(db, "advance.decided", a, decision="rejected", reason=reason)
    return a


# ─────────────────────────────────────────────────────────────── paid / reversed (from 26 A's lines)

def paid(db: Session, a: SalaryAdvance, when: datetime, ref: str | None) -> None:
    """Paid: an EmployeeLoan (kind advance), recovered in full in this month's payroll (decision 5)."""
    if a.status == "paid" and a.loan_id:
        a.payment_ref = (ref or a.payment_ref or "")[:40] or None
        return
    amount = _amount(a)
    loan = EmployeeLoan(employee_id=a.employee_id, kind="advance", amount=amount, instalment=amount,
                        start_year=a.year, start_month=a.month, status="active", created_by=a.decided_by,
                        reason=f"Salary advance #{a.id} (paid {when:%d %b %Y})")
    db.add(loan)
    db.flush()
    a.status, a.loan_id, a.paid_at, a.payment_ref = "paid", loan.id, when, (ref or "")[:40] or None
    _tell(db, a.employee, "advance_paid", "Salary advance paid",
          f"Your salary advance of {_money(a)} was paid on {when:%d %b %Y}. It is recovered from this month's salary.",
          amount=_money(a), date=f"{when:%d %b %Y}")
    _hook(db, "advance.paid", a, payment_ref=a.payment_ref)


def paid_outside(db: Session, hr: Employee, a: SalaryAdvance, note: str | None, request=None) -> SalaryAdvance:
    """An approved advance paid in cash (or another way): recorded with a note, its loan made."""
    from app.models.payout import PayoutLine
    note = (note or "").strip()
    if len(note) < 3:
        raise _err(["note"], "How it was paid (e.g. Cash on 12 Nov)")
    if a.status != "approved":
        raise HTTPException(409, f"This advance is {a.status}")
    if db.query(PayoutLine.id).filter(PayoutLine.advance_id == a.id,
                                      PayoutLine.status.in_(("ready", "processing", "paid", "outside"))).first():
        raise HTTPException(409, "This advance is in a payment batch")
    a.note = note[:300]
    paid(db, a, datetime.utcnow(), "outside")
    db.commit()
    from app.services.audit_service import log_action
    log_action(db, "salary_advance_paid_outside", hr.id, {"advance_id": a.id, "note": note[:300]}, request=request,
               resource_type="payroll")
    return a


def unpaid(db: Session, a: SalaryAdvance) -> None:
    """A reversal: not recovered yet, the loan is cancelled and the advance is approved again; already
    recovered, the loan stays and HR is told to put it right."""
    loan = db.get(EmployeeLoan, a.loan_id) if a.loan_id else None
    if loan is not None and loan.recoveries:
        a.note = "The payment was reversed after the payroll recovered it: refund it in the next payroll"
        return
    if loan is not None:
        loan.status = "cancelled"
    a.status, a.loan_id, a.paid_at, a.payment_ref = "approved", None, None, None


# ─────────────────────────────────────────────────────────────── views

def view(a: SalaryAdvance, names: dict | None = None) -> dict:
    e = a.employee
    names = names or {}
    return {"id": a.id, "employee_id": a.employee_id, "name": e.name if e else None,
            "code": e.employee_code if e else None, "department": e.department if e else None,
            "entity_id": a.entity_id, "year": a.year, "month": a.month, "amount": a.amount,
            "approved_amount": a.approved_amount, "currency": a.currency, "working": a.working or {},
            "reason": a.reason, "status": a.status, "decided_by": names.get(a.decided_by),
            "decided_at": a.decided_at.isoformat() if a.decided_at else None, "reject_reason": a.reject_reason,
            "loan_id": a.loan_id, "paid_at": a.paid_at.isoformat() if a.paid_at else None,
            "payment_ref": a.payment_ref, "note": a.note, "created_at": a.created_at.isoformat()}


def mine(db: Session, emp: Employee) -> dict:
    rows = (db.query(SalaryAdvance).filter(SalaryAdvance.employee_id == emp.id)
            .order_by(SalaryAdvance.created_at.desc()).limit(50).all())
    return {**available(db, emp), "requests": [view(a) for a in rows]}


def listing(db: Session, status: str | None = None, year: int | None = None, month: int | None = None) -> list[dict]:
    q = db.query(SalaryAdvance)
    if status:
        q = q.filter(SalaryAdvance.status == status)
    if year and month:
        q = q.filter(SalaryAdvance.year == year, SalaryAdvance.month == month)
    rows = [a for a in q.order_by(SalaryAdvance.created_at.desc()).limit(1000).all() if a.employee is not None]
    ids = {a.decided_by for a in rows if a.decided_by}
    names = {e.id: e.name for e in db.query(Employee).filter(Employee.id.in_(ids or [-1]))}
    return [view(a, names) for a in rows]


def outstanding(db: Session) -> list[dict]:
    """Paid advances not yet fully recovered."""
    from app.services.india_compliance import loan_balance
    out = []
    for a in db.query(SalaryAdvance).filter(SalaryAdvance.status == "paid", SalaryAdvance.loan_id.isnot(None)):
        loan = db.get(EmployeeLoan, a.loan_id)
        if a.employee is None or loan is None:
            continue
        bal = loan_balance(loan)
        if bal > 0.004 and loan.status != "cancelled":
            out.append({**view(a), "balance": bal})
    return out


def not_computed(db: Session, year: int, month: int) -> list[dict]:
    """Run payroll's warning: advances paid this month for people with no payslip computed yet."""
    paid_ids = {a.employee_id: a for a in db.query(SalaryAdvance).filter(
        SalaryAdvance.year == year, SalaryAdvance.month == month, SalaryAdvance.status == "paid")}
    have = {r for (r,) in db.query(PayrollRecord.employee_id).filter(
        PayrollRecord.year == year, PayrollRecord.month == month,
        PayrollRecord.employee_id.in_(list(paid_ids) or [-1]))}
    return [{"employee_id": i, "name": a.employee.name if a.employee else None, "amount": _amount(a)}
            for i, a in paid_ids.items() if i not in have and a.employee is not None]
