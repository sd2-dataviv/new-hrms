"""Roadmap 35 A: ready-made pay checks the report builder can't express as one definition (two months side by
side, attendance against the payslip, the bank against net pay, PF / ESI wages, headcount against payslips,
F&F still open) and the payroll statement (people x components x months). HR with the pay area only; each
person's amounts are masked where field security hides their pay."""
from __future__ import annotations

import calendar
import re
from dataclasses import dataclass, field
from datetime import date
from typing import Callable

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models.employee import Employee
from app.models.payroll import PayrollRecord
from app.services import report_builder as rb
from app.services.report_engine import MASK

PAY = "monthly_salary"            # field security's pay rule
MONTH = re.compile(r"^(\d{4})-(\d{2})$")
MAX_MONTHS = 12
MAX_COMPONENTS = 12


@dataclass
class Builtin:
    key: str
    name: str
    description: str
    category: str
    params: list
    fn: Callable = field(repr=False)


# ─────────────────────────────────────────────────────────────── shared helpers

def _month(v, today: date, name: str = "month") -> tuple[int, int]:
    if v in (None, ""):
        y, m = (today.year, today.month - 1) if today.month > 1 else (today.year - 1, 12)
        return y, m
    mt = MONTH.match(str(v))
    if not mt or not 1 <= int(mt.group(2)) <= 12:
        raise rb._err(["params", name], "Pick a month as YYYY-MM.")
    return int(mt.group(1)), int(mt.group(2))


def _prev(y: int, m: int) -> tuple[int, int]:
    return (y, m - 1) if m > 1 else (y - 1, 12)


def _label(y: int, m: int) -> str:
    return f"{calendar.month_abbr[m]} {y}"


def _scoped(q, aud: rb.Audience, col):
    return q if aud.scope_ids is None else q.filter(col.in_(sorted(aud.scope_ids) or [-1]))


def _sites(db: Session) -> dict:
    from app.models.location import Location
    return {loc.id: loc.name for loc in db.query(Location)}


def _person(e: Employee | None, sites: dict) -> list:
    if e is None:
        return [None, None, None, None]
    return [e.employee_code, e.name, e.department, sites.get(e.location_id)]


PERSON_COLS = [("employee_code", "Employee code", "text", 0), ("employee_name", "Name", "text", 0),
               ("department", "Department", "text", 0), ("site", "Site", "text", 0)]


def _cols(spec) -> list:
    return [rb.Column(k, lab, t, d) for k, lab, t, d in spec]


def _num(v) -> float:
    return float(v or 0)


def _finish(key: str, columns: list, rows: list[tuple[int | None, list]], money: set, *, db, viewer,
            preview: bool, totals: bool = True, total_label: str = "Total") -> rb.Result:
    """Mask hidden pay, add a totals row (one currency only, nothing masked in that column), cut a preview."""
    seer = rb._Seer(db, viewer)
    idx = [i for i, c in enumerate(columns) if c.key in money]
    masked: set = set()
    out = []
    for sid, row in rows:
        if idx and not seer(PAY, sid):
            for i in idx:
                if row[i] is not None:
                    row[i] = MASK
                    masked.add(columns[i].key)
        out.append(row)
    for c in columns:
        c.masked = c.key in masked
    cur = next((i for i, c in enumerate(columns) if c.key == "currency"), None)
    one_currency = cur is None or len({r[cur] for r in out if r[cur]}) <= 1
    total_row = None
    if totals and out and one_currency:
        total_row = [None] * len(columns)
        first_text = next((i for i, c in enumerate(columns) if c.type == "text"), 0)
        total_row[first_text] = total_label
        for i, c in enumerate(columns):
            if c.type != "number" or c.key.endswith("_pct") or c.key in ("paid_days", "lop_days", "expected_lop",
                                                                            "days_since"):
                continue
            if c.key in masked:
                total_row[i] = MASK
                continue
            vals = [r[i] for r in out if isinstance(r[i], (int, float)) and not isinstance(r[i], bool)]
            if vals:
                total_row[i] = round(sum(vals), c.decimals)
    total = len(out)
    capped = total > rb.ROW_CAP
    out = out[:rb.PREVIEW_ROWS] if preview else out[:rb.ROW_CAP]
    res = rb.Result(f"builtin:{key}", columns, out, total, rb.ROW_CAP, capped, sorted(masked), False)
    res.totals = total_row
    return res


def _records(db: Session, aud: rb.Audience, y: int, m: int, regular_only: bool = True,
             finals_only: bool = False) -> list[PayrollRecord]:
    q = db.query(PayrollRecord).filter(PayrollRecord.year == y, PayrollRecord.month == m)
    if regular_only:
        q = q.filter(PayrollRecord.run_kind == "regular")
    if finals_only:
        q = q.filter(PayrollRecord.status == "final")
    return _scoped(q, aud, PayrollRecord.employee_id).all()


def _people(db: Session, ids) -> dict[int, Employee]:
    ids = sorted({i for i in ids if i is not None})
    return {e.id: e for e in db.query(Employee).filter(Employee.id.in_(ids or [-1]))}


def _deductions(r: PayrollRecord) -> float:
    return (_num(r.employee_pf) + _num(r.esi) + _num(r.tds) + _num(r.professional_tax) + _num(r.lwf_employee)
            + _num(r.deductions) + _num(r.social_employee))


# ─────────────────────────────────────────────────────────────── 1. salary variance

def salary_variance(db, viewer, aud, params, today, preview):
    y, m = _month(params.get("month"), today)
    py, pm = _prev(y, m)
    try:
        min_pct = float(params.get("min_pct") or 0)
    except (TypeError, ValueError):
        raise rb._err(["params", "min_pct"], "Give the smallest change to show as a number (per cent).")
    cur = {r.employee_id: r for r in _records(db, aud, y, m)}
    old = {r.employee_id: r for r in _records(db, aud, py, pm)}
    people, sites = _people(db, set(cur) | set(old)), _sites(db)
    columns = _cols(PERSON_COLS + [("currency", "Currency", "text", 0),
                                   ("prev_net", f"Net {_label(py, pm)}", "number", 2),
                                   ("net", f"Net {_label(y, m)}", "number", 2), ("change", "Change", "number", 2),
                                   ("change_pct", "Change %", "number", 1), ("reasons", "Why", "text", 0)])
    rows = []
    for eid in set(cur) | set(old):
        a, b = old.get(eid), cur.get(eid)
        before, now = (_num(a.net_salary) if a else 0.0), (_num(b.net_salary) if b else 0.0)
        change = round(now - before, 2)
        if abs(change) < 0.5:
            continue
        pct = round(change * 100 / before, 1) if before else None
        if pct is not None and abs(pct) < min_pct:
            continue
        rows.append((eid, _person(people.get(eid), sites) + [
            (b or a).currency or "INR", round(before, 2) if a else None, round(now, 2) if b else None, change, pct,
            "; ".join(_why(a, b))]))
    rows.sort(key=lambda r: -abs(r[1][7]))
    return _finish("salary_variance", columns, rows, {"prev_net", "net", "change"}, db=db, viewer=viewer,
                   preview=preview)


def _why(a: PayrollRecord | None, b: PayrollRecord | None) -> list[str]:
    if a is None:
        return ["New on payroll this month"]
    if b is None:
        return ["No payslip this month"]
    out = []
    if (a.currency or "INR") != (b.currency or "INR"):
        out.append("Currency changed")
    if a.paid_days is not None and b.paid_days is not None and abs(a.paid_days - b.paid_days) >= 0.5:
        out.append(f"Paid days {round(a.paid_days, 2):g} → {round(b.paid_days, 2):g}")
    if abs(_num(a.lop_days) - _num(b.lop_days)) >= 0.5:
        out.append(f"Unpaid days {round(_num(a.lop_days), 2):g} → {round(_num(b.lop_days), 2):g}")

    def full_basic(r):
        if r.paid_days and r.days_in_month and (r.pay_basis or "monthly") == "monthly":
            return _num(r.basic_salary) * r.days_in_month / r.paid_days
        return None
    fa, fb = full_basic(a), full_basic(b)
    if fa is not None and fb is not None and abs(fa - fb) > max(1.0, fa * 0.005):
        out.append("Salary changed" + (" (up)" if fb > fa else " (down)"))
    for col, name in (("overtime_pay", "Overtime pay"), ("bonus", "Bonus"), ("arrears", "Arrears"),
                      ("production_pay", "Production pay"), ("reimbursement", "Reimbursements"),
                      ("allowances_total", "Allowances"), ("loan_recovery", "Loan recovery")):
        x, z = _num(getattr(a, col)), _num(getattr(b, col))
        if abs(x - z) >= 1:
            out.append(f"{name} {'up' if z > x else 'down'}")
    if abs(_deductions(a) - _deductions(b)) >= 1:
        out.append(f"Deductions {'up' if _deductions(b) > _deductions(a) else 'down'}")
    if (a.payment_status == "held") != (b.payment_status == "held"):
        out.append("Pay held" if b.payment_status == "held" else "Hold released")
    return out or ["Other changes"]


# ─────────────────────────────────────────────────────────────── 2. attendance against paid days

def attendance_vs_paid(db, viewer, aud, params, today, preview):
    from app.services import attendance_status as ats, office_mode
    y, m = _month(params.get("month"), today)
    first, last = date(y, m, 1), date(y, m, calendar.monthrange(y, m)[1])
    recs = {r.employee_id: r for r in _records(db, aud, y, m)}
    people, sites = _people(db, recs), _sites(db)
    statuses = ats.statuses_for_range_many(db, list(people.values()), first, last) if people else {}
    columns = _cols(PERSON_COLS + [
        ("present", "Days present", "number", 1), ("leave_paid", "Paid leave", "number", 1),
        ("leave_unpaid", "Unpaid leave", "number", 1), ("absent", "Absent", "number", 1),
        ("offs", "Weekly offs and holidays", "number", 0), ("expected_lop", "Unpaid days (attendance now)", "number", 2),
        ("lop_days", "Unpaid days (payslip)", "number", 2), ("paid_days", "Paid days (payslip)", "number", 2),
        ("difference", "Difference", "number", 2), ("check", "Check", "text", 0)])
    only_diff = bool(params.get("only_differences"))
    rows = []
    for eid, r in recs.items():
        c = {"present": 0.0, "leave_paid": 0.0, "leave_unpaid": 0.0, "absent": 0.0, "offs": 0}
        unpaid = 0.0
        fixed = people.get(eid) is not None and office_mode.for_employee(db, people[eid])[0] == "fixed"
        for d, (st, log) in (statuses.get(eid) or {}).items():
            s = st.status
            if s in ("absent", "not_checked_in", "upcoming") and log is not None and log.active_minutes:
                s = "present"
            if s in ats.NOT_EMPLOYED or s == ats.BEFORE_GO_LIVE or d > today or s in ("upcoming", "not_checked_in"):
                continue
            if st.half_leave:                     # payroll_service.day_value: the leave half, the other half
                share = ats.pay_share(st)         # 38 B: a half-pay type pays a share of it
                worked = s in ("present", "late")
                c["leave_paid"] += 0.5 * share
                c["leave_unpaid"] += 0.5 * (1 - share)
                c["present" if worked else "absent"] += 0.5
                unpaid += 0.5 * (1 - share) + (0.0 if worked else 0.5)
                continue
            if (s in ("present", "late", ats.WFH, ats.NO_PUNCH) or (fixed and s == "half_day")
                    or (s == ats.NEEDS_CHECK and st.paid)):          # 47 A: paid by the company's rule
                c["present"] += 1                 # 45 E: a fixed-salary missed punch is paid
            elif s == "half_day":
                c["present"] += 0.5
                unpaid += 0.5
            elif s in ("weekend", "holiday"):
                c["offs"] += 1
            elif s == ats.UNPAID_LEAVE:
                c["leave_unpaid"] += 1
                unpaid += 1
            elif ats.is_leave_status(s):          # every type, by its pay share
                share = ats.pay_share(st)
                c["leave_paid"] += share
                c["leave_unpaid"] += 1 - share
                unpaid += 1 - share
            else:
                c["absent"] += 1
                unpaid += 1
        expected = round(max(0.0, unpaid - _num(r.paid_days_adjustment)), 2)
        diff = round(_num(r.lop_days) - expected, 2)
        if only_diff and abs(diff) < 0.5:
            continue
        note = ("OK" if abs(diff) < 0.5 else
                "Attendance changed after payroll, or a paid-days correction: compute again or check")
        rows.append((eid, _person(people.get(eid), sites) + [
            c["present"], c["leave_paid"], c["leave_unpaid"], c["absent"], c["offs"], expected,
            round(_num(r.lop_days), 2), round(_num(r.paid_days), 2) if r.paid_days is not None else None, diff, note]))
    rows.sort(key=lambda r: (-abs(r[1][12]), r[1][1] or ""))
    return _finish("attendance_vs_paid", columns, rows, set(), db=db, viewer=viewer, preview=preview,
                   totals=False)


# ─────────────────────────────────────────────────────────────── 3. bank payments against net pay

def bank_vs_net(db, viewer, aud, params, today, preview):
    from app.models.payout import PayoutBatch, PayoutLine
    y, m = _month(params.get("month"), today)
    recs = _records(db, aud, y, m, regular_only=False, finals_only=True)
    by_rec = {r.id: r for r in recs}
    lines: dict[int, list] = {}
    if by_rec:
        q = (db.query(PayoutLine, PayoutBatch.status).join(PayoutBatch, PayoutBatch.id == PayoutLine.batch_id)
             .filter(PayoutLine.record_id.in_(list(by_rec))))
        for line, batch_status in q:
            if batch_status == "cancelled" or line.status in ("cancelled", "moved"):
                continue
            lines.setdefault(line.record_id, []).append(line)
    people, sites = _people(db, [r.employee_id for r in recs]), _sites(db)
    columns = _cols(PERSON_COLS + [("currency", "Currency", "text", 0), ("payslip", "Payslip", "text", 0),
                                   ("net", "Net pay", "number", 2), ("in_batches", "In payment batches", "number", 2),
                                   ("paid", "Paid (bank confirmed)", "number", 2),
                                   ("difference", "Net less paid", "number", 2), ("state", "State", "text", 0)])
    only_diff = bool(params.get("only_differences"))
    rows = []
    for r in recs:
        ls = lines.get(r.id, [])
        in_b = round(sum(_num(x.amount) for x in ls if x.status not in ("failed", "reversed")), 2)
        paid = round(sum(_num(x.amount) for x in ls if x.status in ("paid", "outside")), 2)
        if not ls and r.paid_at:                     # marked paid outside a batch (26 A)
            paid = in_b = round(_num(r.net_salary), 2)
        net = round(_num(r.net_salary), 2)
        diff = round(net - paid, 2)
        if r.payment_status == "held":
            state = "Held"
        elif any(x.status in ("failed", "reversed") for x in ls) and diff > 0.5:
            state = "Failed: pay again"
        elif abs(diff) < 0.5:
            state = "Paid"
        elif paid > net + 0.5:
            state = "Paid more than net"
        elif in_b and abs(in_b - net) < 0.5:
            state = "In a batch, not confirmed"
        elif in_b:
            state = "Partly in batches"
        else:
            state = "Not in a batch"
        if only_diff and state == "Paid":
            continue
        kind = "Regular" if r.run_kind == "regular" else (r.label or "Off-cycle")
        rows.append((r.employee_id, _person(people.get(r.employee_id), sites) + [
            r.currency or "INR", kind, net, in_b, paid, diff, state]))
    rows.sort(key=lambda x: (x[1][10] == "Paid", x[1][1] or ""))
    return _finish("bank_vs_net", columns, rows, {"net", "in_batches", "paid", "difference"}, db=db, viewer=viewer,
                   preview=preview)


# ─────────────────────────────────────────────────────────────── 4. PF and ESI wages

def pf_esi_wages(db, viewer, aud, params, today, preview):
    from app.services import india_compliance, org_scope
    from app.services.payroll_service import ESI_RATE, ESI_WAGE_LIMIT, PF_RATE
    y, m = _month(params.get("month"), today)
    recs = [r for r in _records(db, aud, y, m) if (r.currency or "INR") == "INR" and not r.is_contractor]
    people, sites = _people(db, [r.employee_id for r in recs]), _sites(db)
    rules_cache: dict = {}
    columns = _cols(PERSON_COLS + [
        ("gross", "Gross pay", "number", 2), ("pf_wages", "PF wages", "number", 2),
        ("pf_capped", "PF wages (to the ceiling)", "number", 2), ("employee_pf", "Employee PF", "number", 2),
        ("employer_pf", "Employer PF", "number", 2), ("pf_expected", "PF expected (12%)", "number", 2),
        ("esi_wages", "ESI wages", "number", 2), ("esi", "Employee ESI", "number", 2),
        ("employer_esi", "Employer ESI", "number", 2), ("esi_expected", "ESI expected (0.75%)", "number", 2),
        ("check", "Check", "text", 0)])
    only_diff = bool(params.get("only_differences"))
    rows = []
    for r in recs:
        e = people.get(r.employee_id)
        ent = org_scope.entity_of(db, e) if e is not None else None
        key = ent.id if ent is not None else None
        if key not in rules_cache:
            rules_cache[key] = india_compliance.rules_of(ent)
        rules = rules_cache[key]
        pfw = _num(r.pf_wages) if r.pf_wages is not None else _num(r.basic_salary) + 0.0
        capped = (india_compliance.capped_wage(rules, pfw, y, m) if rules.get("pf_wage_ceiling") else pfw)
        pf_exp = round(capped * PF_RATE, 2)
        esw = _num(r.esi_wages) if r.esi_wages is not None else _num(r.gross_salary)
        limit = float(rules.get("esi_wage_limit") or ESI_WAGE_LIMIT)
        esi_exp = round(esw * ESI_RATE, 2) if esw <= limit else 0.0
        notes = []
        pf = _num(r.employee_pf)
        if pf and abs(pf - pf_exp) > 1 and abs(pf - round(pfw * PF_RATE, 2)) > 1:
            notes.append("PF isn't 12% of PF wages")
        elif not pf and pfw > 0 and (r.pay_basis or "monthly") != "stipend":
            notes.append("No PF")
        esi = _num(r.esi)
        if esi and esw > limit:
            notes.append(f"ESI on wages over {limit:,.0f} (fine inside a contribution period)")
        elif not esi and 0 < esw <= limit and (r.pay_basis or "monthly") != "stipend":
            notes.append("No ESI under the limit")
        elif esi and abs(esi - esi_exp) > 1:
            notes.append("ESI isn't 0.75% of ESI wages")
        if only_diff and not notes:
            continue
        rows.append((r.employee_id, _person(e, sites) + [
            round(_num(r.gross_salary), 2), round(pfw, 2), round(capped, 2), round(pf, 2), round(_num(r.employer_pf), 2),
            pf_exp, round(esw, 2), round(esi, 2), round(_num(r.employer_esi), 2), esi_exp, "; ".join(notes) or "OK"]))
    rows.sort(key=lambda x: (x[1][-1] == "OK", x[1][1] or ""))
    money = {c.key for c in columns if c.type == "number"}
    return _finish("pf_esi_wages", columns, rows, money, db=db, viewer=viewer, preview=preview)


# ─────────────────────────────────────────────────────────────── 5. headcount against payslips

def headcount_vs_payslips(db, viewer, aud, params, today, preview):
    from app.services import attendance_status as ats
    y, m = _month(params.get("month"), today)
    first, last = date(y, m, 1), date(y, m, calendar.monthrange(y, m)[1])
    slips = {r.employee_id: r for r in _records(db, aud, y, m)}
    q = _scoped(db.query(Employee), aud, Employee.id)
    employed = {}
    for e in q:
        joined, left = ats.employment_window(e)
        if (joined is None or joined <= last) and (left is None or left >= first) and (
                e.is_active or (left is not None and left >= first)):
            employed[e.id] = e
    people = {**employed, **_people(db, set(slips) - set(employed))}
    sites = _sites(db)
    columns = _cols(PERSON_COLS + [("join_date", "Joined", "date", 0), ("last_working_day", "Last working day", "date", 0),
                                   ("payslip", "Payslip", "text", 0), ("issue", "Issue", "text", 0)])
    rows = []
    for eid in sorted(set(employed) | set(slips), key=lambda i: (people[i].name or "") if i in people else ""):
        e = people.get(eid)
        joined, left = ats.employment_window(e) if e is not None else (None, None)
        r = slips.get(eid)
        if eid in employed and r is None:
            issue = "Employed, no payslip"
        elif eid not in employed and r is not None:
            issue = "Payslip, not employed this month"
        elif r is not None and r.status != "final":
            issue = "Payslip still a draft"
        else:
            continue
        rows.append((eid, _person(e, sites) + [joined, left, (r.status if r else None), issue]))
    res = _finish("headcount_vs_payslips", columns, rows, set(), db=db, viewer=viewer, preview=preview, totals=False)
    res.summary = {"employed": len(employed), "payslips": len(slips),
                   "final": sum(1 for r in slips.values() if r.status == "final")}
    return res


# ─────────────────────────────────────────────────────────────── 6. F&F still open

def pending_fnf(db, viewer, aud, params, today, preview):
    from app.models.compliance import FinalSettlement
    from app.models.exit import ExitCase
    from app.services import case_access
    q = _scoped(db.query(ExitCase).filter(ExitCase.status.in_(("approved", "completed")),
                                          ExitCase.id.notin_(case_access.hidden_ids(db, "exit", viewer))),     # §78 C
                aud, ExitCase.employee_id)
    cases = q.all()
    settlements = {s.id: s for s in db.query(FinalSettlement).filter(
        FinalSettlement.id.in_([c.settlement_id for c in cases if c.settlement_id] or [-1]))}
    people, sites = _people(db, [c.employee_id for c in cases]), _sites(db)
    columns = _cols(PERSON_COLS + [("last_day", "Last working day", "date", 0), ("days_since", "Days since", "number", 0),
                                   ("exit_status", "Exit", "text", 0), ("settlement", "F&F", "text", 0),
                                   ("amount", "F&F amount", "number", 2), ("currency", "Currency", "text", 0)])
    rows = []
    for c in cases:
        s = settlements.get(c.settlement_id) if c.settlement_id else None
        if s is not None and s.status == "approved":
            continue
        last = c.last_day or c.requested_last_day
        if last is not None and last > today and s is None:
            continue                              # still working: not due yet
        rows.append((c.employee_id, _person(people.get(c.employee_id), sites) + [
            last, (today - last).days if last else None, c.status,
            "Not started" if s is None else "Draft, not approved", round(_num(s.total), 2) if s else None,
            (s.currency if s and s.currency else "INR")]))
    rows.sort(key=lambda x: -(x[1][5] or 0))
    return _finish("pending_fnf", columns, rows, {"amount"}, db=db, viewer=viewer, preview=preview)


# ─────────────────────────────────────────────────────────────── 7. the payroll statement

COMPONENTS = {
    "basic": ("Basic", "basic_salary"), "hra": ("HRA", "hra"), "allowances": ("Allowances", "allowances_total"),
    "overtime_pay": ("Overtime pay", "overtime_pay"), "bonus": ("Bonus", "bonus"), "arrears": ("Arrears", "arrears"),
    "production_pay": ("Production pay", "production_pay"), "reimbursement": ("Reimbursements", "reimbursement"),
    "gross": ("Gross pay", "gross_salary"), "employee_pf": ("Employee PF", "employee_pf"),
    "employer_pf": ("Employer PF", "employer_pf"), "esi": ("Employee ESI", "esi"),
    "employer_esi": ("Employer ESI", "employer_esi"), "tds": ("TDS", "tds"),
    "professional_tax": ("Professional tax", "professional_tax"), "lwf": ("LWF", "lwf_employee"),
    "loan_recovery": ("Loan recovery", "loan_recovery"), "deductions": ("Other deductions", "deductions"),
    "net": ("Net pay", "net_salary"), "paid_days": ("Paid days", "paid_days"), "lop_days": ("Unpaid days", "lop_days"),
}
ITEM_LISTS = (("e", "earning_items", "code"), ("a", "allowance_items", "kind"), ("d", "deduction_items", "kind"))
DEFAULT_COMPONENTS = ["gross", "net"]


def _months(params, today) -> list[tuple[int, int]]:
    fy, fm = _month(params.get("from"), today, "from")
    ty, tm = _month(params.get("to") or params.get("from"), today, "to")
    if (ty, tm) < (fy, fm):
        raise rb._err(["params", "to"], "The last month is before the first.")
    out = []
    y, m = fy, fm
    while (y, m) <= (ty, tm):
        out.append((y, m))
        y, m = (y, m + 1) if m < 12 else (y + 1, 1)
        if len(out) > MAX_MONTHS:
            raise rb._err(["params", "to"], f"At most {MAX_MONTHS} months in one statement.")
    return out


def _value(r: PayrollRecord, comp: str) -> float:
    if comp in COMPONENTS:
        return _num(getattr(r, COMPONENTS[comp][1]))
    prefix, _, code = comp.partition(":")
    for p, attr, k in ITEM_LISTS:
        if p == prefix:
            return sum(_num(i.get("amount")) for i in (getattr(r, attr) or []) if str(i.get(k)) == code)
    return 0.0


def statement_components(db, viewer, aud, params, today) -> list[dict]:
    """The fixed components and the salary-structure / allowance / deduction lines found in those months."""
    out = [{"key": k, "label": v[0]} for k, v in COMPONENTS.items()]
    seen: dict = {}
    for y, m in _months(params, today):
        for r in _records(db, aud, y, m, regular_only=False):
            for p, attr, k in ITEM_LISTS:
                for i in getattr(r, attr) or []:
                    if i.get(k):
                        seen.setdefault(f"{p}:{i[k]}", i.get("label") or str(i[k]))
    return out + [{"key": k, "label": v} for k, v in sorted(seen.items(), key=lambda x: x[1])]


def payroll_statement(db, viewer, aud, params, today, preview):
    months = _months(params, today)
    comps = params.get("components") or DEFAULT_COMPONENTS
    if not isinstance(comps, list) or not all(isinstance(c, str) for c in comps):
        raise rb._err(["params", "components"], "Pick the pay lines to show.")
    comps = list(dict.fromkeys(comps))
    if len(comps) > MAX_COMPONENTS:
        raise rb._err(["params", "components"], f"At most {MAX_COMPONENTS} pay lines.")
    known = {c["key"]: c["label"] for c in statement_components(db, viewer, aud, params, today)}
    bad = [c for c in comps if c not in known and not re.match(r"^[ead]:[\w\- ]{1,40}$", c)]
    if bad:
        raise rb._err(["params", "components"], f"Unknown pay line: {', '.join(bad)}.")
    long_rows = params.get("layout") == "long"
    drafts = bool(params.get("include_drafts"))
    data: dict[int, dict] = {}
    currency: dict[int, str] = {}
    for y, m in months:
        for r in _records(db, aud, y, m, regular_only=False, finals_only=not drafts):
            per = data.setdefault(r.employee_id, {}).setdefault((y, m), {c: 0.0 for c in comps})
            for c in comps:
                per[c] += _value(r, c)
            currency[r.employee_id] = r.currency or "INR"
    people, sites = _people(db, data), _sites(db)
    label = lambda c: known.get(c, c.partition(":")[2])  # noqa: E731
    spec = PERSON_COLS + [("currency", "Currency", "text", 0)]
    days = {"paid_days", "lop_days"}
    if long_rows:
        spec += [("month", "Month", "text", 0)] + [(c, label(c), "number", 2) for c in comps]
    else:
        spec += [(f"m{y}{m:02d}__{c}", f"{_label(y, m)} · {label(c)}", "number", 2) for y, m in months for c in comps]
        if len(months) > 1:
            spec += [(f"total__{c}", f"Total · {label(c)}", "number", 2) for c in comps]
    columns = _cols(spec)
    money = {c.key for c in columns if c.type == "number" and c.key.rpartition("__")[2] not in days
             and c.key not in days}
    rows = []
    order = sorted(data, key=lambda i: ((people[i].name or "") if i in people else "", i))
    for eid in order:
        head = _person(people.get(eid), sites) + [currency.get(eid)]
        if long_rows:
            for y, m in months:
                per = data[eid].get((y, m))
                if per is not None:
                    rows.append((eid, head + [_label(y, m)] + [round(per[c], 2) for c in comps]))
            continue
        vals = []
        for y, m in months:
            per = data[eid].get((y, m))
            vals += [round(per[c], 2) if per is not None else None for c in comps]
        if len(months) > 1:
            vals += [round(sum(data[eid].get(ym, {}).get(c, 0.0) for ym in months), 2) for c in comps]
        rows.append((eid, head + vals))
    res = _finish("payroll_statement", columns, rows, money, db=db, viewer=viewer, preview=preview)
    return res


# ─────────────────────────────────────────────────────────────── the list and running one

_MONTH_PARAM = {"key": "month", "type": "month", "label": "Month", "default": "last_month"}
_DIFF_PARAM = {"key": "only_differences", "type": "bool", "label": "Only the rows to check", "default": False}

BUILTINS = {b.key: b for b in [
    Builtin("salary_variance", "Salary change from last month",
            "Net pay this month against the month before, person by person, with why it changed (paid days, "
            "salary, overtime, bonus, arrears, deductions, a hold).", "Payroll checks",
            [_MONTH_PARAM, {"key": "min_pct", "type": "number", "label": "Smallest change to show (%)", "default": 0}],
            salary_variance),
    Builtin("attendance_vs_paid", "Attendance against paid days",
            "Each payslip's unpaid days against what attendance says now: days present, leave, absence, offs.",
            "Payroll checks", [_MONTH_PARAM, _DIFF_PARAM], attendance_vs_paid),
    Builtin("bank_vs_net", "Bank payments against net pay",
            "Each final payslip's net pay against what the payment batches carried and the bank confirmed: held, "
            "failed, not in a batch, paid.", "Payroll checks", [_MONTH_PARAM, _DIFF_PARAM], bank_vs_net),
    Builtin("pf_esi_wages", "PF and ESI wages check",
            "PF and ESI wages, contributions and what the rules expect (12% to the ceiling, 0.75% under the ESI "
            "limit), India payslips.", "Statutory", [_MONTH_PARAM, _DIFF_PARAM], pf_esi_wages),
    Builtin("headcount_vs_payslips", "Headcount against payslips",
            "People employed in the month without a payslip, payslips for people not employed, and drafts.",
            "Payroll checks", [_MONTH_PARAM], headcount_vs_payslips),
    Builtin("pending_fnf", "Full and final settlements pending",
            "Exits past their last working day whose F&F isn't started or approved yet.", "Exit", [], pending_fnf),
    Builtin("payroll_statement", "Payroll statement (people × pay lines × months)",
            "Any pay lines (salary structure lines too) for each person, month by month, with totals. Up to 12 "
            "months.", "Payroll",
            [{"key": "from", "type": "month", "label": "From", "default": "last_month"},
             {"key": "to", "type": "month", "label": "To", "default": "last_month"},
             {"key": "components", "type": "components", "label": "Pay lines", "default": DEFAULT_COMPONENTS},
             {"key": "layout", "type": "choice", "label": "Layout", "options": ["wide", "long"], "default": "wide"},
             {"key": "include_drafts", "type": "bool", "label": "Include drafts", "default": False}],
            payroll_statement),
]}


def allowed(viewer) -> str | None:
    if not rb.can_run_any(viewer):
        return "Only HR runs the payroll checks."
    if not rb._area_allowed(viewer, "pay"):
        return "Your HR access doesn't include pay."
    return None


def run(db: Session, viewer: Employee, key: str, params: dict | None, *, preview: bool = False,
        today: date | None = None) -> rb.Result:
    b = BUILTINS.get(key)
    if b is None:
        raise HTTPException(404, "No such report.")
    why = allowed(viewer)
    if why:
        raise HTTPException(403, why)
    from app.services import location_service
    today = today or location_service.now_in(location_service.FALLBACK_TIMEZONE).date()
    aud = rb.audience(db, viewer)
    params = params if isinstance(params, dict) else {}
    return b.fn(db, viewer, aud, params, today, preview)


def components(db: Session, viewer: Employee, params: dict, today: date | None = None) -> list[dict]:
    why = allowed(viewer)
    if why:
        raise HTTPException(403, why)
    from app.services import location_service
    today = today or location_service.now_in(location_service.FALLBACK_TIMEZONE).date()
    return statement_components(db, viewer, rb.audience(db, viewer), params, today)


def describe(key: str, params: dict) -> str:
    b = BUILTINS[key]
    bits = [f"{p['label']}: {params.get(p['key'])}" for p in b.params
            if params.get(p["key"]) not in (None, "", False, [])]
    return b.name + (" · " + "; ".join(bits) if bits else "")


def library_entries(viewer) -> list[dict]:
    why = allowed(viewer)
    return [{"key": f"builtin:{b.key}", "kind": "builtin", "name": b.name, "description": b.description,
             "category": b.category, "params": b.params, "allowed": why is None, "why": why, "sensitive": True}
            for b in BUILTINS.values()]
