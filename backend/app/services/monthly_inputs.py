"""
Roadmap 26 G: a month's one-time pay inputs: bonus, incentive, other earnings, the deductions
(compliance.PayDeduction) and a paid-days correction, entered on screen or from one Excel for the month.
They are stored, so every compute and every Run payroll pays them.

  payroll_inputs(db, emp, y, m)           what payroll_service.calculate reads
  view / month_view                       one person's / the month's inputs
  add_input / update_input / delete_input / set_days / save_compute_form      on screen
  template / check / apply / register     the sheet: download (prefilled), preview, apply, the register
  next_open_month / payable_month / recompute_drafts   Phase 7: where a later input is paid, and recomputing drafts
Incentives come only from approved incentive runs (Phase 7): kind incentive is refused here; old entries stay.
"""
from __future__ import annotations

import calendar
import math
from dataclasses import dataclass, field
from datetime import date, datetime

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models.compliance import DEDUCTION_LABELS, PayDeduction
from app.models.employee import Employee
from app.models.pay_inputs import INPUT_KINDS, INPUT_LABELS, PayDayAdjustment, PayInput
from app.models.payroll import PayrollRecord

MAX_AMOUNT = 10_000_000
COMPUTE_FORM = "Entered at compute"
INCENTIVE_FROM_RUNS = "Incentives come from an approved incentive run (Payroll → Incentives)"
NO_DAYS_BASES = ("hourly", "piece", "unpaid")


def _err(loc: list, msg: str) -> HTTPException:
    return HTTPException(422, [{"loc": ["body", *loc], "msg": msg, "type": "value_error"}])


def month_label(y: int, m: int) -> str:
    return f"{calendar.month_abbr[m]} {y}"


def check_month(year: int, month: int) -> None:
    if not (1 <= int(month) <= 12) or not (2000 <= int(year) <= 2100):
        raise _err(["month"], "A month")


def final_record(db: Session, employee_id: int, year: int, month: int) -> PayrollRecord | None:
    return (db.query(PayrollRecord).filter(PayrollRecord.employee_id == employee_id, PayrollRecord.year == year,
                                           PayrollRecord.month == month, PayrollRecord.status == "final", PayrollRecord.run_kind == "regular").first())


def next_open_month(db: Session, employee_id: int, start: date) -> tuple[int, int]:
    """The first month from start whose regular payslip is not final."""
    y, m = start.year, start.month
    for _ in range(24):
        if final_record(db, employee_id, y, m) is None:
            return y, m
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return y, m


def payable_month(db: Session, emp: Employee, start: date) -> tuple[int, int] | None:
    """Phase 7: the first month from start that payroll still pays this person (not final, not skipped, within
    their employment, not paid by the F&F); None when there is none (paid outside payroll)."""
    from app.services import salary_holds
    from app.services.attendance_status import employment_window
    last = employment_window(emp)[1]
    y, m = start.year, start.month
    for _ in range(24):
        first = date(y, m, 1)
        if (last is not None and first > last) or (last is None and not emp.is_active):
            return None
        if salary_holds.settlement_for(db, emp.id, y, m) is not None:
            return None
        if final_record(db, emp.id, y, m) is None and salary_holds.skip_for(db, emp.id, y, m) is None:
            return y, m
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return None


def refuse_final(db: Session, emp: Employee, year: int, month: int) -> None:
    if final_record(db, emp.id, year, month) is not None:
        raise HTTPException(409, f"{emp.name}'s payroll for {month_label(year, month)} is final: reopen it first")


def days_refused(emp) -> str | None:
    basis = getattr(emp, "pay_basis", None) or "monthly"
    if basis in NO_DAYS_BASES:
        return {"hourly": "Hourly pay: correct the hours (Attendance / Timesheets), not the paid days",
                "piece": "Piece-rate pay: correct the production, not the paid days",
                "unpaid": "Unpaid: there are no paid days"}[basis]
    return None


def _amount(v, loc: list, allow_zero: bool = False) -> float:
    try:
        x = round(float(v), 2)
    except (TypeError, ValueError):
        raise _err(loc, "A number") from None
    if not math.isfinite(x) or x < 0 or (x == 0 and not allow_zero) or x > MAX_AMOUNT:
        raise _err(loc, "More than 0" if not allow_zero else "0 or more")
    return x


def _days(v, loc: list) -> float:
    try:
        x = float(v)
    except (TypeError, ValueError):
        raise _err(loc, "Days, e.g. 1, -0.5") from None
    if not math.isfinite(x):
        raise _err(loc, "Days, e.g. 1, -0.5")
    if abs(x * 2 - round(x * 2)) > 1e-9:
        raise _err(loc, "Whole or half days (e.g. 1, 0.5, -1.5)")
    if abs(x) > 31:
        raise _err(loc, "At most 31 days either way")
    return round(x, 1)


# ─────────────────────────────────────────────────────────────── what payroll reads

def payroll_inputs(db: Session, employee_id: int, year: int, month: int) -> tuple[float, list[dict], tuple | None]:
    """(bonus inputs total, the other earnings [{id, kind, label, amount}], (days, reason) or None)."""
    rows = (db.query(PayInput).filter(PayInput.employee_id == employee_id, PayInput.year == year,
                                      PayInput.month == month).order_by(PayInput.id).all())
    bonus = round(sum(float(r.amount) for r in rows if r.kind == "bonus"), 2)
    items = [{"id": r.id, "kind": r.kind, "label": r.label or INPUT_LABELS.get(r.kind, r.kind),
              "amount": round(float(r.amount), 2), "source": r.source} for r in rows if r.kind != "bonus"]
    adj = (db.query(PayDayAdjustment).filter(PayDayAdjustment.employee_id == employee_id,
                                             PayDayAdjustment.year == year, PayDayAdjustment.month == month).first())
    return bonus, items, ((float(adj.days), adj.reason) if adj is not None and adj.days else None)


# ─────────────────────────────────────────────────────────────── views

def _input_view(r: PayInput) -> dict:
    return {"id": r.id, "kind": r.kind, "label": r.label or INPUT_LABELS.get(r.kind, r.kind), "amount": r.amount,
            "note": r.note, "source": r.source, "created_at": r.created_at.isoformat() if r.created_at else None}


def _ded_view(d: PayDeduction) -> dict:
    return {"id": d.id, "kind": d.kind, "label": DEDUCTION_LABELS.get(d.kind, d.kind), "amount": d.amount,
            "note": d.note, "source": getattr(d, "source", None) or "screen"}


def _rows(db: Session, model, employee_ids, year: int, month: int):
    q = db.query(model).filter(model.year == year, model.month == month)
    if employee_ids is not None:
        q = q.filter(model.employee_id.in_(list(employee_ids) or [-1]))
    return q.order_by(model.id).all()


def view(db: Session, emp: Employee, year: int, month: int) -> dict:
    check_month(year, month)
    adj = _rows(db, PayDayAdjustment, [emp.id], year, month)
    rec = (db.query(PayrollRecord).filter(PayrollRecord.employee_id == emp.id, PayrollRecord.year == year,
                                          PayrollRecord.month == month, PayrollRecord.run_kind == "regular").first())
    return {"employee_id": emp.id, "name": emp.name, "code": emp.employee_code, "year": year, "month": month,
            "earnings": [_input_view(r) for r in _rows(db, PayInput, [emp.id], year, month)],
            "deductions": [_ded_view(d) for d in _rows(db, PayDeduction, [emp.id], year, month)],
            "days": ({"days": adj[0].days, "reason": adj[0].reason, "source": adj[0].source} if adj else None),
            "days_refused": days_refused(emp), "status": rec.status if rec is not None else None}


def month_view(db: Session, year: int, month: int, entity_id: int | None = None,
               location_id: int | None = None) -> dict:
    """Everyone with an input this month (in the company / site), and the totals."""
    check_month(year, month)
    from app.services import payroll_run
    people = {e.id: e for e in payroll_run.employees_for(db, year, month, entity_id, location_id)}
    ids = list(people)
    ins, deds, adjs = (_rows(db, PayInput, ids, year, month), _rows(db, PayDeduction, ids, year, month),
                       _rows(db, PayDayAdjustment, ids, year, month))
    finals = {r.employee_id for r in db.query(PayrollRecord.employee_id).filter(
        PayrollRecord.year == year, PayrollRecord.month == month, PayrollRecord.status == "final", PayrollRecord.run_kind == "regular",
        PayrollRecord.employee_id.in_(ids or [-1]))}
    by: dict[int, dict] = {}

    def slot(eid):
        e = people[eid]
        return by.setdefault(eid, {"employee_id": eid, "name": e.name, "code": e.employee_code, "earnings": [],
                                   "deductions": [], "days": None, "final": eid in finals})
    for r in ins:
        slot(r.employee_id)["earnings"].append(_input_view(r))
    for d in deds:
        slot(d.employee_id)["deductions"].append(_ded_view(d))
    for a in adjs:
        slot(a.employee_id)["days"] = {"days": a.days, "reason": a.reason, "source": a.source}
    rows = sorted(by.values(), key=lambda x: (x["name"] or "").lower())
    return {"year": year, "month": month, "people": len(people), "rows": rows,
            "totals": {"earnings": round(sum(float(r.amount) for r in ins), 2),
                       "deductions": round(sum(float(d.amount) for d in deds), 2),
                       "days": round(sum(float(a.days) for a in adjs), 1), "with_inputs": len(rows)}}


# ─────────────────────────────────────────────────────────────── on screen

def _log(db, action: str, hr: Employee, details: dict, request=None, emp_id: int | None = None) -> None:
    from app.services.audit_service import log_action
    log_action(db, action, hr.id, details, request=request, resource_type="employee", resource_id=emp_id)


def _in_employment(emp: Employee, year: int, month: int) -> None:
    """A month they worked in: not before the joining month, not after the last working day's month."""
    from app.services.india_compliance import to_date
    joined, last = to_date(emp.join_date), emp.last_working_day
    if joined and (year, month) < (joined.year, joined.month):
        raise _err(["month"], f"Before they joined ({joined:%d %b %Y})")
    if last and (year, month) > (last.year, last.month):
        raise _err(["month"], f"After their last working day ({last:%d %b %Y})")


def add_input(db: Session, hr: Employee, emp: Employee, year: int, month: int, kind: str, amount, label=None,
              note=None, request=None) -> dict:
    check_month(year, month)
    refuse_final(db, emp, year, month)
    if kind not in INPUT_KINDS:
        raise _err(["kind"], "Bonus, incentive or other earning")
    if kind == "incentive":
        raise _err(["kind"], INCENTIVE_FROM_RUNS)
    amt = _amount(amount, ["amount"])
    label = (str(label or "").strip()[:80]) or None
    if kind == "other" and not label:
        raise _err(["label"], "What is it for (shown on the payslip)?")
    _in_employment(emp, year, month)
    same = (db.query(PayInput.id).filter(PayInput.employee_id == emp.id, PayInput.year == year, PayInput.month == month,
                                         PayInput.kind == kind, PayInput.amount == amt,
                                         (PayInput.label.is_(None) if label is None else PayInput.label == label)).first())
    if same:                                                 # a double click, or entered twice
        raise _err(["amount"], f"The same {INPUT_LABELS.get(kind, kind).lower()} of {amt:,.2f} is already entered "
                               "for this month: change that one instead")
    r = PayInput(employee_id=emp.id, year=year, month=month, kind=kind, label=label, amount=amt,
                 note=(str(note or "").strip()[:300]) or None, source="screen", created_by=hr.id)
    db.add(r)
    db.commit()
    _log(db, "pay_input_added", hr, {**_input_view(r), "employee_id": emp.id, "year": year, "month": month},
         request, emp.id)
    return _input_view(r)


def refuse_run_input(r: PayInput) -> None:
    if r.source == "incentive":
        raise HTTPException(409, "This incentive comes from an approved incentive run: a correction run changes it")


def update_input(db: Session, hr: Employee, r: PayInput, data: dict, request=None) -> dict:
    emp = db.get(Employee, r.employee_id)
    refuse_run_input(r)
    refuse_final(db, emp, r.year, r.month)
    before = _input_view(r)
    if "amount" in data and data["amount"] is not None:
        r.amount = _amount(data["amount"], ["amount"])
    if "label" in data:
        r.label = (str(data["label"] or "").strip()[:80]) or None
        if r.kind == "other" and not r.label:
            raise _err(["label"], "What is it for (shown on the payslip)?")
    if "note" in data:
        r.note = (str(data["note"] or "").strip()[:300]) or None
    db.commit()
    _log(db, "pay_input_changed", hr, {"before": before, "after": _input_view(r)}, request, r.employee_id)
    return _input_view(r)


def delete_input(db: Session, hr: Employee, r: PayInput, request=None) -> None:
    emp = db.get(Employee, r.employee_id)
    refuse_run_input(r)
    refuse_final(db, emp, r.year, r.month)
    v = _input_view(r)
    db.delete(r)
    db.commit()
    _log(db, "pay_input_removed", hr, v, request, emp.id)


def set_days(db: Session, hr: Employee, emp: Employee, year: int, month: int, days, reason, source: str = "screen",
             request=None, commit: bool = True) -> dict | None:
    """The month's paid-days correction (0 / blank removes it)."""
    check_month(year, month)
    refuse_final(db, emp, year, month)
    row = (db.query(PayDayAdjustment).filter(PayDayAdjustment.employee_id == emp.id, PayDayAdjustment.year == year,
                                             PayDayAdjustment.month == month).first())
    d = 0.0 if days in (None, "") else _days(days, ["days"])
    if not d:
        if row is not None:
            db.delete(row)
    else:
        why = days_refused(emp)
        if why:
            raise _err(["days"], why)
        reason = str(reason or "").strip()[:200]
        if len(reason) < 3:
            raise _err(["reason"], "Why (shown on the payslip), e.g. Camera missed 14 Oct")
        if row is None:
            row = PayDayAdjustment(employee_id=emp.id, year=year, month=month, days=d, reason=reason)
            db.add(row)
        row.days, row.reason, row.source, row.created_by, row.created_at = d, reason, source, hr.id, datetime.utcnow()
    if commit:
        db.commit()
        _log(db, "pay_days_adjusted", hr, {"employee_id": emp.id, "year": year, "month": month, "days": d,
                                           "reason": reason if d else None}, request, emp.id)
    return {"days": d, "reason": reason, "source": source} if d else None


def save_compute_form(db: Session, hr: Employee, emp: Employee, year: int, month: int, bonus, deductions) -> None:
    """Decision 2: the compute form's Bonus / Other deductions are kept as the month's inputs (replacing the
    form's earlier ones), so a later Run payroll pays them too. 0 leaves what is there."""
    if not (bonus or deductions):
        return
    refuse_final(db, emp, year, month)
    if bonus:
        r = (db.query(PayInput).filter(PayInput.employee_id == emp.id, PayInput.year == year, PayInput.month == month,
                                       PayInput.kind == "bonus", PayInput.note == COMPUTE_FORM).first())
        amt = _amount(bonus, ["bonus"])
        if r is None:
            r = PayInput(employee_id=emp.id, year=year, month=month, kind="bonus", note=COMPUTE_FORM, source="screen",
                         amount=amt)
            db.add(r)
        r.amount, r.created_by = amt, hr.id
    if deductions:
        d = (db.query(PayDeduction).filter(PayDeduction.employee_id == emp.id, PayDeduction.year == year,
                                           PayDeduction.month == month, PayDeduction.kind == "other",
                                           PayDeduction.note == COMPUTE_FORM).first())
        amt = _amount(deductions, ["deductions"])
        if d is None:
            d = PayDeduction(employee_id=emp.id, year=year, month=month, kind="other", note=COMPUTE_FORM,
                             source="screen", amount=amt)
            db.add(d)
        d.amount, d.created_by = amt, hr.id
    db.commit()
    _log(db, "pay_inputs_from_compute", hr, {"employee_id": emp.id, "year": year, "month": month, "bonus": bonus,
                                              "deductions": deductions}, None, emp.id)


# ─────────────────────────────────────────────────────────────── the sheet

def _c(key, label, required=False, help=""):
    return {"key": key, "label": label, "required": required, "help": help}


COLUMNS = [
    _c("employee_code", "Employee code", True, "As on the employee's page"),
    _c("name", "Name", help="For reading only"),
    _c("bonus", "Bonus", help="A one-time bonus this month"),
    _c("other_earning", "Other earning", help="Anything else paid once"),
    _c("other_label", "Other earning: what for", help="Shown on the payslip, e.g. Night allowance Oct"),
    _c("fine", "Fine"), _c("damage", "Damage or loss"), _c("uniform", "Uniform"), _c("canteen", "Canteen"),
    _c("shortage", "Cash shortage"),                                          # §80
    _c("other_deduction", "Other deduction"), _c("deduction_note", "Deduction note", help="Optional"),
    _c("days", "Paid days + / -", help="e.g. 1 or -0.5 (half days); blank = none"),
    _c("days_reason", "Paid days: reason", help="Shown on the payslip, e.g. Camera missed 14 Oct"),
    _c("hold", "Hold this month", help="yes: computed, but kept out of the bank file until released (26 F)"),
    _c("hold_reason", "Hold: reason", help="For HR; the worker doesn't see it"),
]
EARN_COLS = {"bonus": "bonus", "other_earning": "other"}
OLD_COLUMNS = [_c("incentive", "Incentive")]         # an older sheet's column: refused when filled (Phase 7)
DED_COLS = {"fine": "fine", "damage": "damage", "uniform": "uniform", "canteen": "canteen", "shortage": "shortage",
            "other_deduction": "other"}
INFO_HEADERS = ["Entered on screen (kept)", "Status"]


def template(db: Session, year: int, month: int, entity_id: int | None = None, location_id: int | None = None) -> bytes:
    """One row per person paid that month, with what the sheet set before (screen inputs are listed, not
    repeated: they are kept whatever the sheet says)."""
    from app.services import excel, payroll_run
    check_month(year, month)
    people = payroll_run.employees_for(db, year, month, entity_id, location_id)
    ids = [e.id for e in people]
    ins = _rows(db, PayInput, ids, year, month)
    deds = _rows(db, PayDeduction, ids, year, month)
    adjs = {a.employee_id: a for a in _rows(db, PayDayAdjustment, ids, year, month)}
    held = {h.employee_id: h.reason for h in _sheet_holds(db, ids, year, month)}
    finals = {r.employee_id for r in db.query(PayrollRecord.employee_id).filter(
        PayrollRecord.year == year, PayrollRecord.month == month, PayrollRecord.status == "final", PayrollRecord.run_kind == "regular",
        PayrollRecord.employee_id.in_(ids or [-1]))}
    rows = []
    for e in people:
        mine = [r for r in ins if r.employee_id == e.id]
        my_d = [d for d in deds if d.employee_id == e.id]
        sheet_in = {r.kind: r for r in mine if r.source == "sheet"}
        sheet_d = {d.kind: d for d in my_d if (getattr(d, "source", None) or "screen") == "sheet"}
        screen = ([f"{r.label or INPUT_LABELS[r.kind]} {r.amount:g}" for r in mine
                   if r.source != "sheet" or r.kind == "incentive"]
                  + [f"{DEDUCTION_LABELS.get(d.kind, d.kind)} -{d.amount:g}" for d in my_d
                     if (getattr(d, "source", None) or "screen") != "sheet"])
        a = adjs.get(e.id)
        note = next((d.note for d in sheet_d.values() if d.note), "")
        rows.append([e.employee_code or "", e.name,
                     *(sheet_in[k].amount if k in sheet_in else "" for k in ("bonus", "other")),
                     (sheet_in["other"].label or "") if "other" in sheet_in else "",
                     *(sheet_d[k].amount if k in sheet_d else "" for k in ("fine", "damage", "uniform", "canteen", "shortage", "other")),
                     note, a.days if a is not None else "", a.reason if a is not None else "",
                     "yes" if e.id in held else "", held.get(e.id, ""),
                     "; ".join(screen), "Final: reopen it first" if e.id in finals else
                     ("No employee code: give one on their page" if not e.employee_code else "")])
    book = excel.Book()
    book.sheet(f"Inputs {calendar.month_abbr[month]} {year}", [c["label"] for c in COLUMNS] + INFO_HEADERS, rows,
               note=f"One-time pay for {calendar.month_name[month]} {year}. Fill the amounts, leave blanks for none. "
                    "Uploading again replaces what this sheet set before; inputs entered on screen are kept.")
    return book.bytes()


@dataclass
class InputsPlan:
    year: int
    month: int
    rows: int = 0
    errors: list = field(default_factory=list)
    warnings: list = field(default_factory=list)
    items: list = field(default_factory=list)          # [(row, employee, parsed)]
    error_rows: set = field(default_factory=set)

    def err(self, row, column, message):
        self.errors.append({"row": row, "column": column, "message": message})
        self.error_rows.add(row)

    def view(self, file_name: str = "") -> dict:
        label = {c["key"]: c["label"] for c in COLUMNS + OLD_COLUMNS}
        return {"file_name": file_name, "year": self.year, "month": self.month, "rows": self.rows,
                "ok_rows": len(self.items), "error_rows": len(self.error_rows),
                "errors": [{**e, "column": label.get(e["column"], e["column"])} for e in self.errors[:1000]],
                "warnings": [{**w, "column": label.get(w["column"], w["column"])} for w in self.warnings[:1000]],
                "preview": [{"row": r, "employee_id": e.id, "name": e.name, "code": e.employee_code, **p["_summary"]}
                            for r, e, p in self.items[:500]],
                "totals": {"earnings": round(sum(sum(p["earn"].values()) for _, _, p in self.items), 2),
                           "deductions": round(sum(sum(p["ded"].values()) for _, _, p in self.items), 2)}}


def read(file_name: str, data: bytes) -> list[tuple[int, dict]]:
    from app.services import bulk_import
    try:
        return bulk_import.read_rows("monthly_inputs", file_name, data, columns=COLUMNS, extra=OLD_COLUMNS)
    except bulk_import.ImportError_ as e:
        raise HTTPException(400, str(e)) from None


def _cell_amount(v) -> float | None:
    if v is None or str(v).strip() == "":
        return None
    x = float(str(v).replace(",", "").strip())
    if x < 0 or x > MAX_AMOUNT:
        raise ValueError("0 or more")
    return round(x, 2) or None


def _sheet_values(db: Session, emp_id: int, year: int, month: int) -> tuple[dict, dict, tuple | None]:
    earn = {r.kind: float(r.amount) for r in _rows(db, PayInput, [emp_id], year, month)
            if r.source == "sheet" and r.kind != "incentive"}                      # an older sheet's incentive stays
    ded = {d.kind: float(d.amount) for d in _rows(db, PayDeduction, [emp_id], year, month)
           if (getattr(d, "source", None) or "screen") == "sheet"}
    a = _rows(db, PayDayAdjustment, [emp_id], year, month)
    return earn, ded, ((float(a[0].days), a[0].reason) if a else None)


def check(db: Session, year: int, month: int, rows: list[tuple[int, dict]], entity_id: int | None = None,
          location_id: int | None = None) -> InputsPlan:
    """Every cell checked; nothing saved. People are found by code within the HR's companies."""
    from app.services import payroll_run
    check_month(year, month)
    plan = InputsPlan(year=year, month=month, rows=len(rows))
    month_people = {e.id for e in payroll_run.employees_for(db, year, month, entity_id, location_id)}
    by_code = {(e.employee_code or "").strip().lower(): e for e in db.query(Employee).filter(Employee.employee_code.isnot(None))}
    finals = {r.employee_id for r in db.query(PayrollRecord.employee_id).filter(
        PayrollRecord.year == year, PayrollRecord.month == month, PayrollRecord.status == "final", PayrollRecord.run_kind == "regular")}
    seen: dict[int, int] = {}
    for n, r in rows:
        code = str(r.get("employee_code") or "").strip()
        if code.endswith(".0") and code[:-2].isdigit():
            code = code[:-2]                                   # Excel turned 1023 into 1023.0
        e = by_code.get(code.lower())
        if not code:
            if any(str(r.get(k) or "").strip() for k in (*EARN_COLS, *DED_COLS, "days")):
                plan.err(n, "employee_code", "The employee code")
            continue                                           # a person without a code, nothing filled: skipped
        if e is None:
            plan.err(n, "employee_code", f"No one with code '{code}' (in your companies)")
            continue
        if e.id not in month_people:
            plan.err(n, "employee_code", f"{e.name} is not paid in {month_label(year, month)} "
                                         "(not in this company / site, left, or unpaid)")
            continue
        if e.id in seen:
            plan.err(n, "employee_code", f"{e.name} is also on row {seen[e.id]}: one row a person")
            continue
        seen[e.id] = n
        if e.id in finals:
            plan.err(n, "employee_code", f"{e.name}'s payroll for {month_label(year, month)} is final: reopen it first")
            continue
        bad = False
        if str(r.get("incentive") or "").strip():
            plan.err(n, "incentive", INCENTIVE_FROM_RUNS)
            bad = True
        earn, ded = {}, {}
        for col, kind in (*EARN_COLS.items(), *DED_COLS.items()):
            try:
                v = _cell_amount(r.get(col))
            except ValueError:
                plan.err(n, col, "An amount (0 or more)")
                bad = True
                continue
            if v:
                (earn if col in EARN_COLS else ded)[kind] = v
        label = str(r.get("other_label") or "").strip()[:80]
        if earn.get("other") and not label:
            plan.err(n, "other_label", "What the other earning is for (shown on the payslip)")
            bad = True
        days, reason = None, str(r.get("days_reason") or "").strip()[:200]
        raw_days = r.get("days")
        if raw_days is not None and str(raw_days).strip() != "":
            try:
                days = _days(raw_days, ["days"]) or None
            except HTTPException as x:
                plan.err(n, "days", x.detail[0]["msg"])
                bad = True
            if days:
                why = days_refused(e)
                if why:
                    plan.err(n, "days", why)
                    bad = True
                elif len(reason) < 3:
                    plan.err(n, "days_reason", "Why the paid days change (shown on the payslip)")
                    bad = True
        hold_cell = str(r.get("hold") or "").strip().lower()
        hold = hold_cell in ("yes", "y", "1", "true", "hold")
        hold_reason = str(r.get("hold_reason") or "").strip()[:300]
        if hold_cell and not hold and hold_cell not in ("no", "n", "0", "false"):
            plan.err(n, "hold", "yes, or blank")
            bad = True
        elif hold and len(hold_reason) < 3:
            plan.err(n, "hold_reason", "Why the pay is held (for HR)")
            bad = True
        elif hold:
            from app.services import salary_holds
            other = next((h for h in salary_holds._open(db, e.id) if salary_holds.covers(h, year, month)
                          and not _is_sheet_hold(h, year, month)), None)
            if other is not None:
                plan.err(n, "hold", f"{e.name} already has a {other.kind} for {salary_holds.span(other)}")
                bad = True
        if bad:
            continue
        gross = float(e.monthly_salary or 0) * (1.4 if (e.pay_basis or "monthly") == "monthly" else 1.0)
        if gross and sum(earn.values()) > gross:
            plan.warnings.append({"row": n, "column": "bonus",
                                  "message": f"{e.name}: the one-time earnings are more than a month's pay; check the amounts"})
        old_e, old_d, old_a = _sheet_values(db, e.id, year, month)
        new_a = (days, reason) if days else None

        def diff(old, new, labels):
            out = {"added": [], "changed": [], "cleared": []}
            for k in sorted(set(old) | set(new)):
                lab = labels.get(k, k)
                if k not in old:
                    out["added"].append(f"{lab} {new[k]:g}")
                elif k not in new:
                    out["cleared"].append(lab)
                elif abs(old[k] - new[k]) > 0.004:
                    out["changed"].append(f"{lab} {old[k]:g} → {new[k]:g}")
            return out
        de, dd = diff(old_e, earn, INPUT_LABELS), diff(old_d, ded, DEDUCTION_LABELS)
        summary = {"added": de["added"] + [f"-{x}" for x in dd["added"]], "changed": de["changed"] + dd["changed"],
                   "cleared": de["cleared"] + dd["cleared"]}
        if (old_a or None) != new_a:
            if new_a and not old_a:
                summary["added"].append(f"Paid days {days:+g}")
            elif old_a and not new_a:
                summary["cleared"].append("Paid days")
            else:
                summary["changed"].append(f"Paid days {old_a[0]:+g} → {days:+g}")
        was_held = bool(_sheet_holds(db, [e.id], year, month))
        if hold and not was_held:
            summary["added"].append("Hold")
        elif was_held and not hold:
            summary["cleared"].append("Hold")
        plan.items.append((n, e, {"hold": hold, "hold_reason": hold_reason, "earn": earn, "ded": ded, "label": label or None,
                                  "note": str(r.get("deduction_note") or "").strip()[:300] or None,
                                  "days": days, "reason": reason, "_summary": summary}))
    return plan


def apply(db: Session, hr: Employee, plan: InputsPlan, request=None) -> list[int]:
    """Each row replaces the sheet's own inputs for that person-month (blank = cleared); screen inputs stay.
    Returns the people changed."""
    y, m = plan.year, plan.month
    changed = []
    for _, e, p in plan.items:
        (db.query(PayInput).filter(PayInput.employee_id == e.id, PayInput.year == y, PayInput.month == m,
                                   PayInput.source == "sheet", PayInput.kind != "incentive")   # old incentives stay
         .delete(synchronize_session=False))
        (db.query(PayDeduction).filter(PayDeduction.employee_id == e.id, PayDeduction.year == y,
                                       PayDeduction.month == m, PayDeduction.source == "sheet")
         .delete(synchronize_session=False))
        for kind, amt in p["earn"].items():
            db.add(PayInput(employee_id=e.id, year=y, month=m, kind=kind, amount=amt, source="sheet",
                            label=p["label"] if kind == "other" else None, created_by=hr.id))
        for kind, amt in p["ded"].items():
            db.add(PayDeduction(employee_id=e.id, year=y, month=m, kind=kind, amount=amt, source="sheet",
                                note=p["note"], created_by=hr.id))
        adj = (db.query(PayDayAdjustment).filter(PayDayAdjustment.employee_id == e.id, PayDayAdjustment.year == y,
                                                 PayDayAdjustment.month == m).first())
        if p["days"]:
            set_days(db, hr, e, y, m, p["days"], p["reason"], source="sheet", commit=False)
        elif adj is not None:
            db.delete(adj)                                  # blank in the sheet: cleared
        _apply_hold(db, hr, e, y, m, p["hold"], p["hold_reason"])
        s = p["_summary"]
        if s["added"] or s["changed"] or s["cleared"]:
            changed.append(e.id)
    db.commit()
    _log(db, "pay_inputs_imported", hr, {"year": y, "month": m, "rows": len(plan.items), "changed": len(changed),
                                          "totals": plan.view()["totals"]}, request, None)
    return changed


def _is_sheet_hold(h, year: int, month: int) -> bool:
    return (h.source == "sheet" and h.kind == "hold" and (h.from_year, h.from_month) == (year, month)
            and (h.to_year, h.to_month) == (year, month))


def _sheet_holds(db: Session, ids, year: int, month: int) -> list:
    from app.models.pay_inputs import SalaryHold
    rows = (db.query(SalaryHold).filter(SalaryHold.employee_id.in_(list(ids) or [-1]), SalaryHold.source == "sheet",
                                        SalaryHold.released_at.is_(None)).all())
    return [h for h in rows if _is_sheet_hold(h, year, month)]


def _apply_hold(db: Session, hr: Employee, e: Employee, year: int, month: int, hold: bool, reason: str) -> None:
    """26 F: the sheet's one-month hold for this person: made, kept (reason updated) or removed."""
    from app.services import salary_holds
    mine = _sheet_holds(db, [e.id], year, month)
    if hold and not mine:
        salary_holds.create(db, hr, e, "hold", f"{year}-{month:02d}", f"{year}-{month:02d}", reason, source="sheet",
                            commit=False)
    elif hold:
        mine[0].reason = reason
    else:
        for h in mine:
            for r in salary_holds._held_records(db, h):
                if r.payment_status == "held":
                    r.payment_status = None
            db.delete(h)


def drafts_to_recompute(db: Session, employee_ids: list[int], year: int, month: int) -> list[int]:
    return [r.employee_id for r in db.query(PayrollRecord.employee_id).filter(
        PayrollRecord.year == year, PayrollRecord.month == month, PayrollRecord.status == "draft", PayrollRecord.run_kind == "regular",
        PayrollRecord.employee_id.in_(employee_ids or [-1]))]


def recompute_drafts(db: Session, hr: Employee, year: int, month: int, employee_ids: list[int],
                     entity_id: int | None = None, location_id: int | None = None) -> tuple[int | None, int]:
    """Drafts already computed for these people are computed again in the background: (run id, how many)."""
    from app.models.payroll import PayrollRun
    from app.services import payroll_run
    drafts = drafts_to_recompute(db, employee_ids, year, month)
    if not drafts:
        return None, 0
    run = PayrollRun(year=year, month=month, entity_id=entity_id, location_id=location_id, trigger="inputs",
                     status="running", results=[], only_ids=drafts, created_by=hr.id)
    db.add(run)
    db.commit()
    payroll_run.start_in_background(run.id, hr.id)
    return run.id, len(drafts)


def register(db: Session, year: int, month: int) -> bytes:
    """Every input of the month, with who entered it, when and from where."""
    from app.services import excel
    check_month(year, month)
    names = {e.id: e for e in db.query(Employee)}
    rows = []
    for r in _rows(db, PayInput, None, year, month):
        e = names.get(r.employee_id)
        if e is None:
            continue
        rows.append([e.employee_code or "", e.name, "Earning", r.label or INPUT_LABELS.get(r.kind, r.kind), r.amount,
                     r.note or "", r.source, (names[r.created_by].name if r.created_by in names else ""),
                     r.created_at.strftime("%d %b %Y %H:%M") if r.created_at else ""])
    for d in _rows(db, PayDeduction, None, year, month):
        e = names.get(d.employee_id)
        if e is None:
            continue
        rows.append([e.employee_code or "", e.name, "Deduction", DEDUCTION_LABELS.get(d.kind, d.kind), -float(d.amount),
                     d.note or "", getattr(d, "source", None) or "screen",
                     (names[d.created_by].name if d.created_by in names else ""),
                     d.created_at.strftime("%d %b %Y %H:%M") if d.created_at else ""])
    for a in _rows(db, PayDayAdjustment, None, year, month):
        e = names.get(a.employee_id)
        if e is None:
            continue
        rows.append([e.employee_code or "", e.name, "Paid days", f"{a.days:+g} day(s)", "", a.reason, a.source,
                     (names[a.created_by].name if a.created_by in names else ""),
                     a.created_at.strftime("%d %b %Y %H:%M") if a.created_at else ""])
    rows.sort(key=lambda x: (str(x[1]).lower(), x[2]))
    book = excel.Book()
    book.sheet("Monthly inputs", ["Code", "Name", "Type", "What", "Amount", "Note / reason", "From", "By", "When"], rows,
               note=f"Monthly inputs register, {calendar.month_name[month]} {year}")
    return book.bytes()
