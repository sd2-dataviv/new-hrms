"""
India factory compliance (Phase 6 B): the rules payroll, TimeGuard and the
Compliance page share. Every figure comes from data (entity rules, the
statutory_rates and minimum_wages tables), never from code, so the client's
compliance advisor can confirm and change them.

  rules_of / is_factory        an entity's rules over ENTITY_RULE_DEFAULTS
  professional_tax / lwf       by the employee's state (their site's state)
  minimum_wage_check           the state minimum for their skill grade
  approved_ot_hours            overtime approved before it was worked
  factory_breaches             daily / weekly / spread-over / quarterly limits
  plan_deductions              fines, other deductions and loan instalments within the legal limits
  gratuity / leave_encashment  for full & final
"""
import calendar
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

from sqlalchemy.orm import Session

from app.models.attendance import AttendanceLog
from app.models.compliance import DEDUCTION_LABELS, EmployeeLoan, LoanRecovery, PayDeduction, StatutoryRate
from app.models.employee import Employee
from app.models.org import ENTITY_RULE_DEFAULTS, LegalEntity, MinimumWage, OvertimeApproval


# ─────────────────────────────────────────────────────────────── rules

def rules_of(entity: LegalEntity | None) -> dict:
    """The entity's rules over its country pack's defaults (India, UAE, Saudi Arabia; Phase 6 C)."""
    from app.models.org import RULES_BY_PACK
    pack = entity.payroll_pack if entity is not None else "india"
    return {**RULES_BY_PACK.get(pack, {}), **((entity.rules or {}) if entity is not None else {})}


CEILING_CHANGE, OLD_CEILING, NEW_CEILING = date(2026, 9, 17), 15000.0, 25000.0


def capped_wage(rules: dict, wage: float, year: int, month: int, key: str = "pf_wage_ceiling") -> float:
    """The wage up to the month's EPF (or EPS / EDLI) ceiling: 15,000 before 17 Sep 2026, 25,000 from it,
    September 2026 by days (16 / 30 at 15,000, 14 / 30 at 25,000). A company's own ceiling applies flat."""
    wage = float(wage or 0)
    if key == "pf_wage_ceiling" and rules.get("pf_on_full_basic"):
        return wage
    ceiling = float(rules.get(key) or 0)
    if not ceiling:
        return wage
    if ceiling != NEW_CEILING:
        return min(wage, ceiling)
    start = date(year, month, 1)
    days = calendar.monthrange(year, month)[1]
    end = date(year, month, days)
    if end < CEILING_CHANGE:
        return min(wage, OLD_CEILING)
    if start >= CEILING_CHANGE:
        return min(wage, NEW_CEILING)
    before = (CEILING_CHANGE - start).days
    return round(min(wage, OLD_CEILING) * before / days + min(wage, NEW_CEILING) * (days - before) / days, 2)


def is_indian(entity: LegalEntity | None) -> bool:
    return entity is None or entity.payroll_pack == "india"


def is_factory(entity: LegalEntity | None) -> bool:
    return entity is not None and is_indian(entity) and bool(rules_of(entity).get("factory"))


def factory_for(db: Session, employee: Employee, entity: LegalEntity | None = None) -> bool:
    """The Factories Act applies to this person: the entity has factory rules on and they work at a factory site."""
    from app.services import location_service, org_scope
    ent = entity if entity is not None else org_scope.entity_of(db, employee)
    if not is_factory(ent):
        return False
    loc = location_service.location_for(db, employee)
    return bool(loc is not None and loc.is_factory)


def state_of(db: Session, employee: Employee) -> str | None:
    from app.services import location_service
    loc = location_service.location_for(db, employee)
    return (loc.state or None) if loc is not None else None


# ─────────────────────────────────────────────────────────────── PT and LWF

def rate_for(db: Session, kind: str, state: str | None, on: date) -> StatutoryRate | None:
    if not state:
        return None
    state = state_name(state)[0]                      # 39 SAL-12: "MH" finds Maharashtra
    return (db.query(StatutoryRate)
            .filter(StatutoryRate.kind == kind, StatutoryRate.state.ilike(state), StatutoryRate.effective_from <= on)
            .order_by(StatutoryRate.effective_from.desc()).first())


PT_YEARLY_CAP = 2500.0                     # Article 276(2): at most Rs 2,500 a year
HALF_YEAR_END = (9, 3)                    # half-yearly PT: Apr-Sep (deducted in September), Oct-Mar (March)
PT_EXEMPT_LABELS = {"disability": "disability", "senior_citizen": "senior citizen", "armed_forces": "armed forces",
                    "parent_of_disabled": "parent of a disabled child", "other": "exempt"}
MONTHS = ["", "Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def _upto(s: dict, key: str = "upto") -> float:
    return float("inf") if s.get(key) is None else float(s[key])


def _slab_amount(slabs: list, income: float, month: int) -> float:
    for slab in sorted(slabs or [], key=_upto):
        if slab.get("upto") is None or income <= float(slab["upto"]):
            amount = slab.get("amount")
            for key, m in (("february", 2), ("march", 3)):       # a different amount in that month
                if month == m and slab.get(key) is not None:
                    amount = slab[key]
            return float(amount or 0)
    return 0.0


def _age_on(dob, on: date) -> int | None:
    dob = to_date(dob)
    if not dob:
        return None
    return on.year - dob.year - ((on.month, on.day) < (dob.month, dob.day))


def pt_exemption(db: Session, employee: Employee | None, data: dict, on: date) -> str | None:
    """28 J: why this person pays no PT: an exemption HR recorded (in its dates), or an age the state exempts."""
    if employee is None or getattr(employee, "id", None) is None:
        return None
    from app.models.compliance import PtExemption
    for x in (db.query(PtExemption).filter(PtExemption.employee_id == employee.id, PtExemption.valid_from <= on)
              .order_by(PtExemption.valid_from.desc())):
        if x.valid_to is None or x.valid_to >= on:
            return PT_EXEMPT_LABELS.get(x.reason, x.reason)
    for rule in data.get("exemptions") or []:
        if str(rule).startswith("senior_citizen"):
            try:
                age = int(str(rule).split(":")[1])
            except (IndexError, ValueError):
                age = 65
            a = _age_on(getattr(employee, "date_of_birth", None), on)
            if a is not None and a >= age:
                return f"senior citizen ({age}+)"
    return None


def _half_year_gross(db: Session, employee: Employee | None, gross: float, month: int, on: date,
                     spread: bool) -> float:
    """The half-year's gross: the earlier months' regular payslips, and this month's gross for this month and
    those still to come (a half-year deducted before its end); with no person (the CTC calculator) or
    spread, this month x 6."""
    if employee is None or spread or getattr(employee, "id", None) is None:
        return gross * 6
    from app.models.payroll import PayrollRecord
    fy = on.year if on.month >= 4 else on.year - 1
    if 4 <= month <= 9:
        months = [(fy, m) for m in range(4, 10)]
    else:
        months = [(fy, m) for m in range(10, 13)] + [(fy + 1, m) for m in range(1, 4)]
    before = [ym for ym in months if ym < (on.year, on.month)]
    total = gross * (len(months) - len(before))
    if before:
        for r in (db.query(PayrollRecord).filter(PayrollRecord.employee_id == employee.id,
                                                 PayrollRecord.run_kind == "regular",
                                                 (PayrollRecord.year * 100 + PayrollRecord.month)
                                                 .in_([y * 100 + m for y, m in before]))):
            total += float(r.gross_salary or 0)
    return total


def pt_detail(db: Session, state: str | None, gross: float, month: int, on: date,
              employee: Employee | None = None, spread: bool = False) -> tuple[float, str | None]:
    """(PT this month, why exempt or None). The rule's shapes (StatutoryRate kind "pt"):
      {"none": true}                                          the state levies no PT
      {"slabs": [...], "women_slabs": [...]?}                 monthly, on the month's gross (a February amount)
      {"period": "half_yearly", "months": [9, 3], "slabs"}    on the half-year's gross, in its last month
                                                              (spread: a sixth each month)
      {"period": "yearly", "months": [m], "slabs"}            on the year's gross (12 x the month), once
      "exemptions": ["senior_citizen:65", ...]                a person's PtExemption always applies"""
    r = rate_for(db, "pt", state, on)
    if r is None:
        return 0.0, None
    data = r.data or {}
    if data.get("none"):
        return 0.0, None
    why = pt_exemption(db, employee, data, on)
    if why:
        return 0.0, why
    slabs = data.get("slabs") or []
    if data.get("women_slabs") and (getattr(employee, "gender", None) or "") == "female":
        slabs = data["women_slabs"]
    period = data.get("period") or "monthly"
    if period == "half_yearly":
        ends = data.get("months") or list(HALF_YEAR_END)
        amount = _slab_amount(slabs, _half_year_gross(db, employee, gross, month, on, spread), month)
        if spread:
            return round(amount / 6, 2), None
        return (amount, None) if month in ends else (0.0, None)
    if period == "yearly":
        if data.get("each_month"):                        # the year's tax, a twelfth each month
            return round(_slab_amount(slabs, gross * 12, month) / 12, 2), None
        when = (data.get("months") or [3])[0]
        return (_slab_amount(slabs, gross * 12, month), None) if month == when else (0.0, None)
    return _slab_amount(slabs, gross, month), None


def professional_tax(db: Session, state: str | None, gross: float, month: int, on: date,
                     employee: Employee | None = None, spread: bool = False) -> float:
    return pt_detail(db, state, gross, month, on, employee, spread)[0]


def pt_year_check(data: dict) -> list[str]:
    """Warnings: a slab table whose year at the top slab passes Rs 2,500."""
    out = []
    period = (data or {}).get("period") or "monthly"
    for key in ("slabs", "women_slabs"):
        slabs = (data or {}).get(key) or []
        if not slabs:
            continue
        top = sorted(slabs, key=_upto)[-1]
        amt = float(top.get("amount") or 0)
        if period == "monthly":
            year = amt * 10 + sum(float(top[k]) if top.get(k) is not None else amt for k in ("february", "march"))
        elif period == "half_yearly":
            year = amt * 2
        else:
            year = amt
        if year > PT_YEARLY_CAP + 0.004:
            out.append(f"{'Women: ' if key == 'women_slabs' else ''}the top slab comes to Rs {year:,.0f} a year, "
                       f"over the Rs {PT_YEARLY_CAP:,.0f} limit")
    return out


def lwf(db: Session, state: str | None, month: int, on: date, wages: float | None = None) -> tuple[float, float]:
    """(employee, employer) this month. Shapes (kind "lwf"):
      {"none": true}
      {"employee": 25, "employer": 75, "months": [6, 12]}                              fixed, in those months
      {"tiers": [{"wages_upto": 3000, "employee": 6, "employer": 18}, ...], "months"}  by the month's wages
      {"percent": 0.2, "employee_max": 34, "employer_multiple": 2, "months": [...]}    a share of wages, capped
      "covered_wages_upto": 15000                                                      above it, not covered
    With no wages (the CTC estimate), a tier or a share uses its top amount."""
    r = rate_for(db, "lwf", state, on)
    data = (r.data or {}) if r is not None else {}
    if r is None or data.get("none") or month not in (data.get("months") or []):
        return 0.0, 0.0
    cover = data.get("covered_wages_upto")
    if cover is not None and wages is not None and wages > float(cover):
        return 0.0, 0.0
    if data.get("tiers"):
        tiers = sorted(data["tiers"], key=lambda t: _upto(t, "wages_upto"))
        t = tiers[-1] if wages is None else next(
            (x for x in tiers if x.get("wages_upto") is None or wages <= float(x["wages_upto"])), tiers[-1])
        return float(t.get("employee") or 0), float(t.get("employer") or 0)
    if data.get("percent") is not None:
        cap = data.get("employee_max")
        emp = float(cap or 0) if wages is None else wages * float(data["percent"]) / 100
        if cap is not None:
            emp = min(emp, float(cap))
        emp = round(emp, 2)
        er = data.get("employer")
        er = float(er) if er is not None else round(emp * float(data.get("employer_multiple") or 1), 2)
        return emp, er
    return float(data.get("employee") or 0), float(data.get("employer") or 0)


def describe(kind: str, data: dict) -> str:
    """A rate in words, for the Rates page."""
    data = data or {}
    if data.get("none"):
        return "No professional tax" if kind == "pt" else "No labour welfare fund"
    if kind == "pt":
        period = data.get("period") or "monthly"
        base = {"monthly": "a month", "half_yearly": "a half-year", "yearly": "a year"}.get(period, "a month")
        parts, lower = [], 0.0
        for s in sorted(data.get("slabs") or [], key=_upto):
            amt = float(s.get("amount") or 0)
            rng = f"over Rs {lower:,.0f}" if s.get("upto") is None else f"up to Rs {float(s['upto']):,.0f}"
            if amt:
                parts.append(f"Rs {amt:,.0f} {rng}" + "".join(
                    f" ({k[:3].title()} Rs {float(s[k]):,.0f})" for k in ("february", "march") if s.get(k) is not None))
            if s.get("upto") is not None:
                lower = float(s["upto"])
        text = (f"Income {base}: " + "; ".join(parts)) if parts else "No PT at any income"
        if period == "yearly" and data.get("each_month"):
            text += "; a twelfth each month"
        elif period != "monthly":
            text += "; deducted in " + ", ".join(MONTHS[m] for m in (data.get("months") or list(HALF_YEAR_END)))
        if data.get("women_slabs"):
            text += "; women have their own slabs"
        if data.get("exemptions"):
            text += "; exempt: " + ", ".join(str(x).replace("_", " ").replace(":", " ") for x in data["exemptions"])
        return text
    months = ", ".join(MONTHS[m] for m in data.get("months") or [])
    if data.get("tiers"):
        body = "employee / employer " + "; ".join(
            f"Rs {float(x.get('employee') or 0):g} / {float(x.get('employer') or 0):g}"
            + (f" up to Rs {float(x['wages_upto']):,.0f}" if x.get("wages_upto") is not None else " above")
            for x in sorted(data["tiers"], key=lambda t: _upto(t, "wages_upto")))
    elif data.get("percent") is not None:
        body = (f"employee {float(data['percent']):g} % of wages"
                + (f" (at most Rs {float(data['employee_max']):g})" if data.get("employee_max") is not None else "")
                + (f", employer Rs {float(data['employer']):g}" if data.get("employer") is not None
                   else f", employer {float(data.get('employer_multiple') or 1):g} x the employee's"))
    else:
        body = f"employee Rs {float(data.get('employee') or 0):g}, employer Rs {float(data.get('employer') or 0):g}"
    cover = f"; wages up to Rs {float(data['covered_wages_upto']):,.0f}" if data.get("covered_wages_upto") else ""
    return f"{body}, in {months or 'no month'}{cover}"


# ─────────────────────────────────────────────────────────────── minimum wage

@dataclass
class MinWage:
    amount: float          # on the same basis as the pay (monthly salary / day rate)
    basis: str             # "a month" / "a day"
    state: str
    grade: str
    below: bool


def minimum_wage_check(db: Session, employee: Employee, on: date, days_in_month: int = 26) -> MinWage | None:
    """The state's minimum for the employee's grade on `on`, compared with what
    they are paid: the monthly salary, the day rate, or the hourly rate x 8."""
    state, grade = state_of(db, employee), employee.skill_grade
    if not state or not grade:
        return None
    from sqlalchemy import or_
    full = state_name(state)[0] or state
    mw = (db.query(MinimumWage)
          .filter(or_(MinimumWage.state.ilike(state), MinimumWage.state.ilike(full)), MinimumWage.skill_grade == grade,
                  MinimumWage.effective_from <= on)
          .order_by(MinimumWage.effective_from.desc()).first())
    if mw is None:
        return None
    basis = employee.pay_basis or "monthly"
    rate = float(employee.pay_rate or 0)
    if basis == "monthly":
        amount = mw.monthly if mw.monthly else (mw.daily or 0) * 26
        from app.services import salary_structure        # 26 D: on a structure, the wages (Basic + DA)
        paid = salary_structure.wages_monthly(db, employee, on)
        return MinWage(round(amount, 2), "a month", state, grade, paid < amount - 0.005)
    amount = mw.daily if mw.daily else (mw.monthly or 0) / 26
    paid = rate if basis == "daily" else rate * 8
    return MinWage(round(amount, 2), "a day", state, grade, paid < amount - 0.005)


# ─────────────────────────────────────────────────────────────── overtime

def approved_ot_hours(db: Session, employee_id: int, start: date, end: date) -> dict[date, float]:
    rows = (db.query(OvertimeApproval)
            .filter(OvertimeApproval.employee_id == employee_id, OvertimeApproval.status == "approved",
                    OvertimeApproval.date >= start, OvertimeApproval.date <= end).all())
    out: dict[date, float] = defaultdict(float)
    for r in rows:
        out[r.date] += float(r.hours or 0)
    return dict(out)


def approved_ot_hours_many(db: Session, employee_ids: list[int], start: date,
                           end: date) -> dict[int, dict[date, float]]:
    """approved_ot_hours for many people in one query: {employee_id: {day: hours}} (everyone listed)."""
    out: dict[int, dict[date, float]] = {i: defaultdict(float) for i in employee_ids}
    if employee_ids:
        for emp_id, day, hours in (db.query(OvertimeApproval.employee_id, OvertimeApproval.date, OvertimeApproval.hours)
                                   .filter(OvertimeApproval.employee_id.in_(employee_ids),
                                           OvertimeApproval.status == "approved",
                                           OvertimeApproval.date >= start, OvertimeApproval.date <= end)):
            out[emp_id][day] += float(hours or 0)
    return {k: dict(v) for k, v in out.items()}


def quarter_start(d: date) -> date:
    return date(d.year, 3 * ((d.month - 1) // 3) + 1, 1)


def _worked_minutes(row: AttendanceLog) -> int:
    from app.services.payroll_service import worked_minutes_of
    return worked_minutes_of(row)


def day_breaches(row: AttendanceLog, rules: dict) -> list[dict]:
    """The daily limits for one attendance day: hours worked and spread-over."""
    out = []
    hours = _worked_minutes(row) / 60
    if hours > float(rules["max_daily_hours"]) + 1e-9:
        out.append({"date": row.date, "rule": "daily_hours", "value": round(hours, 2),
                    "limit": float(rules["max_daily_hours"]),
                    "text": f"worked {hours:.1f} h (limit {float(rules['max_daily_hours']):g} h a day)"})
    if row.login_time and row.logout_time:
        spread = (row.logout_time - row.login_time).total_seconds() / 3600
        if spread > float(rules["spread_over_hours"]) + 1e-9:
            out.append({"date": row.date, "rule": "spread_over", "value": round(spread, 2),
                        "limit": float(rules["spread_over_hours"]),
                        "text": f"spread over {spread:.1f} h, {row.login_time:%H:%M}–{row.logout_time:%H:%M} "
                                f"(limit {float(rules['spread_over_hours']):g} h)"})
    return out


def factory_breaches(db: Session, employee_id: int, start: date, end: date, rules: dict) -> list[dict]:
    """Every limit broken on start..end: each day (hours, spread-over), each
    week Monday-Sunday that ends in the range (hours), and the quarter so far
    (overtime hours) at the range's end."""
    week0 = start - timedelta(days=start.weekday())
    q0 = min(quarter_start(end), week0)
    rows = (db.query(AttendanceLog)
            .filter(AttendanceLog.employee_id == employee_id, AttendanceLog.date >= q0, AttendanceLog.date <= end)
            .all())
    out = []
    for r in rows:
        if start <= r.date <= end:
            out.extend(day_breaches(r, rules))
    weekly = defaultdict(int)
    for r in rows:
        weekly[r.date - timedelta(days=r.date.weekday())] += _worked_minutes(r)
    for monday, minutes in sorted(weekly.items()):
        sunday = monday + timedelta(days=6)
        if not (start <= sunday <= end + timedelta(days=6)) or monday > end:
            continue
        hours = minutes / 60
        if hours > float(rules["max_weekly_hours"]) + 1e-9:
            out.append({"date": monday, "rule": "weekly_hours", "value": round(hours, 2),
                        "limit": float(rules["max_weekly_hours"]),
                        "text": f"week of {monday:%d %b}: {hours:.1f} h (limit {float(rules['max_weekly_hours']):g} h)"})
    qs = quarter_start(end)
    ot = sum((r.overtime_minutes or 0) for r in rows if qs <= r.date <= end) / 60
    if ot > float(rules["quarter_ot_cap_hours"]) + 1e-9:
        out.append({"date": end, "rule": "quarter_ot", "value": round(ot, 2),
                    "limit": float(rules["quarter_ot_cap_hours"]),
                    "text": f"overtime this quarter (from {qs:%d %b}): {ot:.1f} h "
                            f"(limit {float(rules['quarter_ot_cap_hours']):g} h)"})
    out.sort(key=lambda b: (b["date"], b["rule"]))
    return out


# ─────────────────────────────────────────────────────────────── deductions and loans

def loans_due(db: Session, employee_id: int, year: int, month: int) -> list[tuple[EmployeeLoan, float]]:
    """Active loans whose instalment falls in this month, with what is left to
    recover (this month's own payroll recovery not counted, so computing again
    gives the same answer)."""
    out = []
    for loan in (db.query(EmployeeLoan).filter(EmployeeLoan.employee_id == employee_id,
                                               EmployeeLoan.status.in_(("active", "closed")))
                 .order_by(EmployeeLoan.id)):
        if (loan.start_year, loan.start_month) > (year, month):
            continue
        done = sum(r.amount for r in loan.recoveries
                   if not (r.year == year and r.month == month and r.source == "payroll"))
        left = round(loan.amount - done, 2)
        if left > 0.004:
            out.append((loan, round(min(loan.instalment, left), 2)))
    return out


def loan_balance(loan: EmployeeLoan) -> float:
    return round(loan.amount - sum(r.amount for r in loan.recoveries), 2)


@dataclass
class DeductionPlan:
    items: list = field(default_factory=list)       # [{"kind", "label", "amount"}] applied
    loans: list = field(default_factory=list)       # [(loan_id, amount)] applied
    total_items: float = 0.0
    total_loans: float = 0.0
    warnings: list = field(default_factory=list)


def plan_deductions(db: Session, employee_id: int, year: int, month: int, gross: float, statutory: float,
                    manual: float, rules: dict | None, currency: str = "INR", extra: list | None = None) -> DeductionPlan:
    """Fines, the month's other deductions, HR's amount at compute and loan
    instalments. With rules (India), within the Payment of Wages Act limits:
    fines at most fine_limit_percent of the wages, everything (statutory
    included) at most deduction_limit_percent. What doesn't fit is not taken:
    a loan instalment waits for next month, the rest is reported."""
    plan = DeductionPlan()
    entries = [{"kind": d.kind, "label": DEDUCTION_LABELS.get(d.kind, d.kind) + (f": {d.note}" if d.note else ""),
                "amount": round(float(d.amount), 2)}
               for d in (db.query(PayDeduction).filter(PayDeduction.employee_id == employee_id,
                                                       PayDeduction.year == year, PayDeduction.month == month)
                         .order_by(PayDeduction.kind != "fine", PayDeduction.id))]
    entries.extend(extra or [])        # Phase 7 D: the month's canteen meals
    if manual:
        entries.append({"kind": "manual", "label": "Deduction entered at compute", "amount": round(float(manual), 2)})
    room = float("inf")
    fine_room = float("inf")
    if rules is not None:
        room = max(0.0, gross * float(rules["deduction_limit_percent"]) / 100 - statutory)
        fine_room = gross * float(rules["fine_limit_percent"]) / 100

    def fmt(x):
        return f"{currency} {x:,.2f}"

    for e in entries:
        amount = e["amount"]
        if e["kind"] == "fine" and amount > fine_room + 0.004:
            plan.warnings.append(f"Fines are limited to {float(rules['fine_limit_percent']):g}% of wages "
                                 f"({fmt(fine_room + (e['amount'] - amount))} a month): {fmt(amount - fine_room)} "
                                 "of the fines was not deducted.")
            amount = max(0.0, fine_room)
        if amount > room + 0.004:
            plan.warnings.append(f"{e['label']}: {fmt(amount - room)} not deducted, total deductions may not pass "
                                 f"{float(rules['deduction_limit_percent']):g}% of wages.")
            amount = max(0.0, room)
        amount = round(amount, 2)
        if e["kind"] == "fine":
            fine_room -= amount
        room -= amount
        if amount > 0:
            plan.items.append({**e, "amount": amount})
            plan.total_items += amount
    for loan, due in loans_due(db, employee_id, year, month):
        take = round(min(due, max(0.0, room)), 2)
        if take < due - 0.004:
            plan.warnings.append(f"{loan.kind.title()} #{loan.id}: {fmt(due - take)} of this month's instalment "
                                 f"waits for next month (deductions limit {float(rules['deduction_limit_percent']):g}% "
                                 "of wages).")
        room -= take
        if take > 0:
            plan.loans.append((loan.id, take))
            plan.total_loans += take
    plan.total_items = round(plan.total_items, 2)
    plan.total_loans = round(plan.total_loans, 2)
    return plan


def save_loan_recoveries(db: Session, employee_id: int, year: int, month: int, recoveries: list) -> None:
    """Replace this month's payroll recoveries with `recoveries` [(loan_id, amount)],
    and close loans that are fully recovered (reopen ones that no longer are)."""
    (db.query(LoanRecovery).filter(LoanRecovery.employee_id == employee_id, LoanRecovery.year == year,
                                   LoanRecovery.month == month, LoanRecovery.source == "payroll")
     .delete(synchronize_session=False))
    for loan_id, amount in recoveries:
        db.add(LoanRecovery(loan_id=loan_id, employee_id=employee_id, year=year, month=month, amount=amount))
    db.flush()
    for loan in db.query(EmployeeLoan).filter(EmployeeLoan.employee_id == employee_id,
                                              EmployeeLoan.status.in_(("active", "closed"))):
        db.refresh(loan)
        loan.status = "closed" if loan_balance(loan) <= 0.004 else "active"


# ─────────────────────────────────────────────────────────────── exit

def service_years(join: date | None, last_day: date) -> tuple[int, int, int]:
    """(completed years, extra months, extra days) from joining to the last day."""
    if join is None or last_day < join:
        return 0, 0, 0
    end = last_day + timedelta(days=1)          # service includes the last day: 1 Apr .. 31 Mar is a year
    y = end.year - join.year
    m = end.month - join.month
    d = end.day - join.day
    if d < 0:
        m -= 1
        prev = end.replace(day=1) - timedelta(days=1)
        d += calendar.monthrange(prev.year, prev.month)[1]
    if m < 0:
        y -= 1
        m += 12
    return y, m, d


def gratuity(monthly_basic: float, join: date | None, last_day: date, reason: str, rules: dict) -> tuple[float, str]:
    """15 days' wages (monthly / 26 x 15) for each completed year; a part year of
    more than 6 months counts as a year. Needs 5 years, except on death or
    disablement. Capped at gratuity_cap."""
    y, m, d = service_years(join, last_day)
    if join is None:
        return 0.0, "No date of joining recorded (Employees page)"
    service = f"{y} y {m} m"
    if y < 5 and reason != "death":
        return 0.0, f"Service {service}: gratuity needs 5 years"
    years = y + (1 if (m > 6 or (m == 6 and d > 0)) else 0)
    amount = round(min(float(rules["gratuity_cap"]), monthly_basic * 15 / 26 * years), 2)
    return amount, f"15/26 × {monthly_basic:,.2f} × {years} year(s) (service {service})"


def retrenchment(monthly_basic: float, join: date | None, last_day: date) -> tuple[float, str]:
    """69: retrenchment compensation (Industrial Disputes Act s. 25F(b)): 15 days' pay (monthly / 26 x 15) for
    each completed year; a part year of more than 6 months counts as a year. No minimum service, no cap."""
    if join is None:
        return 0.0, "No date of joining recorded (Employees page)"
    y, m, d = service_years(join, last_day)
    years = y + (1 if (m > 6 or (m == 6 and d > 0)) else 0)
    return round(monthly_basic * 15 / 26 * years, 2), f"15/26 × {monthly_basic:,.2f} × {years} year(s) (service {y} y {m} m)"


def full_days(x: float) -> float:
    """Half a day or more is one full day, less is dropped (Karnataka Shops Act, s. 15)."""
    return float(int(x + 0.5 + 1e-9))


def days_worked(db: Session, employee: Employee, start: date, end: date) -> tuple[float, list[str]]:
    """48 A4: (days worked in start..end, notes for HR). A half day counts half; weekly offs, holidays and leave
    don't count unless they came in. Days without a record that payroll paid are counted, and HR is told."""
    from app.services import attendance_status as A
    if end < start:
        return 0.0, []
    worked, no_punch, before = 0.0, 0, 0
    for st, log in A.statuses_for_range(db, employee, start, end).values():
        came = log is not None and log.login_time is not None
        if st.status == "half_day" or (st.half_leave and (came or st.status == A.WFH)):
            worked += 0.5
        elif st.status in (*A.PUNCH_STATUSES, A.WFH) or came:
            worked += 1
        elif st.status == A.NO_PUNCH or (st.status == A.NEEDS_CHECK and st.paid):
            worked, no_punch = worked + 1, no_punch + 1
        elif st.status == A.BEFORE_GO_LIVE:
            worked, before = worked + 1, before + 1
    notes = []
    if no_punch:
        notes.append(f"{no_punch} paid day(s) without a punch are counted as worked. Mark any they did not work as "
                     "Unpaid Leave, then work this out again.")
    if before:
        notes.append(f"{before} working day(s) before HR Manager was in use are counted as worked: check them against "
                     "the old records.")
    return worked, notes


def counts_days_worked(db: Session, employee: Employee, rules: dict) -> bool:
    """Earned leave by days worked: the company's rule, else Karnataka sites."""
    from app.services import location_service
    if rules.get("leaver_leave") == "days_worked":
        return True
    loc = location_service.location_for(db, employee)
    return str(getattr(loc, "state", None) or "").strip().lower() == "karnataka"


def leave_due(db: Session, employee: Employee, last_day: date, rules: dict) -> dict:
    """The encashable leave of someone leaving on last_day: carried days + what was earned up to that day, less what
    was taken. {amount, days, over_days, over_amount, detail, warnings}; more taken than earned is over_days, never a
    negative encashment. 38 A: every encashable yearly type (earned by default)."""
    from app.models.leave import LeaveBalance
    from app.services import internship, leave_types
    from app.services.leave_policy import carry_caps, entitled_days, unused_days
    from app.services.probation import policy_for
    year, join = last_day.year, to_date(employee.join_date)
    begin, year_end = date(year, 1, 1), date(year, 12, 31)
    if join is not None and join > begin:
        begin = join
    granted = to_date(employee.confirmed_on)          # Phase 12: earned leave counted from the month confirmed
    if not (granted and granted.year == year and (join is None or granted > join)
            and policy_for(db, employee).leave_after_confirmation):
        granted = None
    cat = leave_types.catalog(db)
    eid = leave_types.entity_id_of(db, employee) if any(t.entity_id for t in cat.values()) else None
    kinds = [t.code for t in cat.values() if t.yearly and t.encashable and t.entity_id in (None, eid)]
    caps = carry_caps(db)
    days, over, parts, warnings = 0.0, 0.0, [], []
    for kind in kinds:
        name = cat[kind].name()
        rows = {b.year: b for b in db.query(LeaveBalance).filter(
            LeaveBalance.employee_id == employee.id, LeaveBalance.leave_type == kind,
            LeaveBalance.year.in_((year - 1, year)))}
        b, before = rows.get(year), rows.get(year - 1)
        # No row yet: nothing taken this year, so the year's entitlement (as the Leaves page would create it)
        total = float(b.total_days or 0) if b else entitled_days(db, employee.id, kind, year)
        carried = float(b.carried_days or 0) if b else 0.0
        used = float(b.used_days or 0) if b else 0.0
        # The company's leave: the year's days, by calendar days up to the last day
        start = max(begin, granted.replace(day=1)) if granted and kind == "earned" else begin
        year_days = max(0.0, total - carried)
        served, cover = max(0, (last_day - start).days + 1), (year_end - start).days + 1
        earned = min(year_days, full_days(year_days * served / cover)) if cover > 0 else 0.0
        how = f"{earned:g} earned: {served} of {cover} days of {year_days:g} a year"
        if kind == "earned" and counts_days_worked(db, employee, rules) \
                and internship.leave_days(db, employee.id, kind, year) is None:
            per = float(rules.get("leave_per_days_worked") or 20)
            worked, notes = days_worked(db, employee, begin, last_day)
            by_work = full_days(worked / per)
            if not (rules.get("leaver_leave") == "policy" and earned >= by_work):
                earned, how = by_work, f"{by_work:g} earned: {worked:g} days worked / {per:g}"
                warnings.extend(notes)
        left = round(carried + earned - used, 2)
        days += max(0.0, left)
        parts.append(("" if len(kinds) == 1 else f"{name}: ") + how + (f" + {carried:g} carried" if carried else "")
                     + (f" - {used:g} taken" if used else ""))
        if left < 0:
            over = round(over - left, 2)
            warnings.append(f"{name}: {-left:g} day(s) more taken than earned by {last_day:%d %b %Y}. Nothing is "
                            "recovered by itself: choose what to do with them before approving.")
        if caps.get(kind, 0) > 0 and not carried and unused_days(db, employee, kind, year - 1, before):
            warnings.append(f"{name}: the year end of {year - 1} has not been run, so days carried into "
                            f"{year} are not in this F&F. Run it on Leaves, then save again.")
    what = "earned-leave" if kinds == ["earned"] else "leave"
    if (employee.pay_basis or "monthly") == "daily":
        per_day = float(employee.pay_rate or 0)
    else:
        from app.services import salary_structure        # 26 D: on a structure, the wages (Basic + DA)
        per_day = salary_structure.wages_monthly(db, employee) / float(rules.get("encashment_divisor") or 26)
    return {"amount": round(days * per_day, 2), "days": days, "over_days": over, "over_amount": round(over * per_day, 2),
            "warnings": warnings,
            "detail": f"{days:g} {what} day(s) × {per_day:,.2f}" + (f" ({'; '.join(parts)})" if parts else "")}


def to_date(v) -> date | None:
    if v is None:
        return None
    return v.date() if isinstance(v, datetime) else v


# 39 SAL-12: short state codes (ISO 3166-2:IN and the common older ones) -> the names the rate tables use
STATE_CODES = {
    "AN": "Andaman and Nicobar Islands", "AP": "Andhra Pradesh", "AR": "Arunachal Pradesh", "AS": "Assam",
    "BR": "Bihar", "CH": "Chandigarh", "CG": "Chhattisgarh", "CT": "Chhattisgarh",
    "DH": "Dadra and Nagar Haveli and Daman and Diu", "DN": "Dadra and Nagar Haveli and Daman and Diu",
    "DD": "Dadra and Nagar Haveli and Daman and Diu", "DL": "Delhi", "GA": "Goa", "GJ": "Gujarat", "HR": "Haryana",
    "HP": "Himachal Pradesh", "JK": "Jammu and Kashmir", "JH": "Jharkhand", "KA": "Karnataka", "KL": "Kerala",
    "LA": "Ladakh", "LD": "Lakshadweep", "MP": "Madhya Pradesh", "MH": "Maharashtra", "MN": "Manipur",
    "ML": "Meghalaya", "MZ": "Mizoram", "NL": "Nagaland", "OD": "Odisha", "OR": "Odisha", "PY": "Puducherry",
    "PB": "Punjab", "RJ": "Rajasthan", "SK": "Sikkim", "TN": "Tamil Nadu", "TG": "Telangana", "TS": "Telangana",
    "TR": "Tripura", "UP": "Uttar Pradesh", "UK": "Uttarakhand", "UT": "Uttarakhand", "WB": "West Bengal",
}
STATE_NAMES = {v.lower(): v for v in STATE_CODES.values()}


def state_name(v: str | None) -> tuple[str | None, bool]:
    """(the state's full name, known?) for a name or a 2-letter code; unknown text comes back as typed."""
    s = " ".join(str(v or "").split())
    if not s:
        return None, True
    if s.upper() in STATE_CODES:
        return STATE_CODES[s.upper()], True
    return STATE_NAMES.get(s.lower(), s), s.lower() in STATE_NAMES
