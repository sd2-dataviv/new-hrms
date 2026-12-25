"""
Roadmap 26 E: off-cycle payroll: a payslip besides the regular one in a month (a festival bonus on the 20th,
arrears now, expense claims now, a correction). One kind per run; the payroll month is the pay date's.

  create_run / add_people / remove_person / delete_run       the run and its people (drafts)
  compute_run / compute_line                                 the pay: lump-sum TDS (with minus without), PF only
                                                             on arrears of PF wages, ESI as the month's, no PT /
                                                             LWF / deductions / loans
  finalise_run / reopen_run                                  the same lock as the monthly payslips
  view / listing / bank_rows / export                        the page and its files
An item an off-cycle payslip pays (an expense claim, a job change's arrears) is stamped with that record's id,
so the regular month never pays it again; removing the person releases it.
"""
from __future__ import annotations

import calendar
from datetime import date, datetime

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models.employee import Employee
from app.models.payroll import OFFCYCLE_KINDS, OFFCYCLE_LABELS, OffCycleRun, PayrollRecord

PF_RATE = 0.12
ESI_RATE = 0.0075
ESI_EMPLOYER = 0.0325
ESI_LIMIT = 21_000.0
MAX_AMOUNT = 10_000_000


def _err(loc: list, msg: str) -> HTTPException:
    return HTTPException(422, [{"loc": ["body", *loc], "msg": msg, "type": "value_error"}])


def _records(db: Session, run: OffCycleRun) -> list[PayrollRecord]:
    return (db.query(PayrollRecord).filter(PayrollRecord.offcycle_id == run.id)
            .order_by(PayrollRecord.id).all())


def _log(db, hr: Employee, action: str, run: OffCycleRun, extra: dict | None = None, request=None) -> None:
    from app.services.audit_service import log_action
    log_action(db, action, hr.id, {"offcycle_id": run.id, "label": run.label, "kind": run.kind, **(extra or {})},
               request=request, resource_type="payroll", resource_id=run.id)


# ─────────────────────────────────────────────────────────────── the run

def create_run(db: Session, hr: Employee, data: dict, request=None) -> OffCycleRun:
    kind = data.get("kind")
    if kind not in OFFCYCLE_KINDS:
        raise _err(["kind"], "Bonus / incentive, arrears now, expense claims now or a correction")
    label = str(data.get("label") or "").strip()[:120]
    if len(label) < 3:
        raise _err(["label"], "A name for the payslip, e.g. Diwali bonus 2026")
    pay_date = data.get("pay_date")
    if isinstance(pay_date, str):
        try:
            pay_date = date.fromisoformat(pay_date)
        except ValueError:
            pay_date = None
    if not isinstance(pay_date, date):
        raise _err(["pay_date"], "The day it is paid")
    t = date.today()
    if abs((pay_date - t).days) > 400:
        raise _err(["pay_date"], "Within a year of today")
    entity_id = data.get("entity_id") or None
    if entity_id:
        from app.models.org import LegalEntity
        if db.get(LegalEntity, int(entity_id)) is None:
            raise _err(["entity_id"], "That company was not found")
    run = OffCycleRun(kind=kind, label=label, year=pay_date.year, month=pay_date.month, pay_date=pay_date,
                      entity_id=int(entity_id) if entity_id else None, status="draft",
                      notes=(str(data.get("notes") or "").strip()[:500]) or None, created_by=hr.id)
    db.add(run)
    db.commit()
    _log(db, hr, "offcycle_created", run, request=request)
    return run


def _draft(run: OffCycleRun) -> None:
    if run.status != "draft":
        raise HTTPException(409, f"'{run.label}' is final: reopen it first")


def add_people(db: Session, hr: Employee, run: OffCycleRun, people: list[dict], request=None) -> dict:
    """people: [{employee_id, amount?, percent?, label?}]. A bonus: an amount, or a % of the monthly gross;
    a correction: an amount and what it is for; arrears / claims: worked out. Returns {added, errors}."""
    _draft(run)
    from app.services import org_scope, payroll_service
    have = {r.employee_id for r in _records(db, run)}
    added, errors = [], []
    for i, p in enumerate(people or []):
        try:
            emp = db.query(Employee).filter(Employee.id == int(p.get("employee_id") or 0)).first()
        except (TypeError, ValueError):
            emp = None
        if emp is None:
            errors.append({"index": i, "message": "Employee not found"})
            continue
        if emp.id == hr.id:
            errors.append({"index": i, "employee_id": emp.id, "message": "Another HR person pays you off-cycle"})
            continue
        if emp.id in have:
            errors.append({"index": i, "employee_id": emp.id, "message": f"{emp.name} is already in this run"})
            continue
        ent = org_scope.entity_of(db, emp)
        if run.entity_id and (ent is None or ent.id != run.entity_id):
            errors.append({"index": i, "employee_id": emp.id, "message": f"{emp.name} is in another company"})
            continue
        amount, label = 0.0, None
        if run.kind in ("bonus", "correction"):
            try:
                if p.get("percent") not in (None, "") and run.kind == "bonus":
                    pct = float(p["percent"])
                    if not 0 < pct <= 500:
                        raise ValueError
                    amount = round(payroll_service.full_month_of(db, emp, run.year, run.month) * pct / 100, 2)
                else:
                    amount = round(float(p.get("amount")), 2)
            except (TypeError, ValueError):
                errors.append({"index": i, "employee_id": emp.id, "message": "An amount (or a % for a bonus)"})
                continue
            if not 0 < amount <= MAX_AMOUNT:
                errors.append({"index": i, "employee_id": emp.id, "message": "An amount more than 0"})
                continue
            label = (str(p.get("label") or "").strip()[:80]) or None
            if run.kind == "correction" and not label:
                errors.append({"index": i, "employee_id": emp.id, "message": "What the correction is for"})
                continue
        rec = PayrollRecord(employee_id=emp.id, year=run.year, month=run.month, status="draft", run_kind="off_cycle",
                            offcycle_id=run.id, label=run.label, pay_date=run.pay_date,
                            currency=(ent.currency if ent else "INR") or "INR",
                            bonus=amount if run.kind == "bonus" else 0.0,
                            input_items=([{"kind": "correction", "label": label, "amount": amount}]
                                         if run.kind == "correction" else None),
                            net_salary=0.0)
        db.add(rec)
        db.flush()
        compute_line(db, run, rec)
        have.add(emp.id)
        added.append(rec.id)
    db.commit()
    if added:
        _log(db, hr, "offcycle_people_added", run, {"records": added}, request)
    return {"added": len(added), "errors": errors}


def remove_person(db: Session, hr: Employee, run: OffCycleRun, rec: PayrollRecord, request=None) -> None:
    _draft(run)
    from app.services import expenses, job_changes
    expenses.stamp_offcycle(db, rec, [])                   # the claims and arrears it held are free again
    job_changes.stamp_offcycle_arrears(db, rec, [])
    db.delete(rec)
    db.commit()
    _log(db, hr, "offcycle_person_removed", run, {"employee_id": rec.employee_id}, request)


def delete_run(db: Session, hr: Employee, run: OffCycleRun, request=None) -> None:
    _draft(run)
    for rec in _records(db, run):
        remove_person(db, hr, run, rec, request)
    _log(db, hr, "offcycle_deleted", run, request=request)
    db.delete(run)
    db.commit()


# ─────────────────────────────────────────────────────────────── the pay

def compute_line(db: Session, run: OffCycleRun, rec: PayrollRecord) -> list[str]:
    """One person's off-cycle pay, stored on rec (not committed). Returns the warnings."""
    from app.services import (expenses, income_tax, india_compliance, job_changes, org_scope, payroll_service,
                              tax_declarations)
    from app.services.gulf_payroll import money_dp
    emp = db.get(Employee, rec.employee_id)
    ent = org_scope.entity_of(db, emp)
    dp = money_dp(ent.currency if ent else "INR")
    indian = india_compliance.is_indian(ent)
    rules = india_compliance.rules_of(ent)
    contractor = emp.agency_id is not None
    warnings: list[str] = []
    bonus = float(rec.bonus or 0) if run.kind == "bonus" else 0.0
    inputs = [i for i in (rec.input_items or []) if run.kind == "correction"]
    arrears = arrears_basic = 0.0
    arrears_list, arrears_ids, reimb, reimb_list, claim_ids = [], [], 0.0, [], []
    if run.kind == "arrears":
        arrears, arrears_basic, arrears_list, arrears_ids = job_changes.offcycle_arrears(db, emp.id, rec.id)
        if not arrears:
            warnings.append("No arrears waiting to be paid.")
    if run.kind == "reimbursement":
        reimb, reimb_list, claim_ids = expenses.offcycle_items(db, emp.id, rec.id)
        if not reimb:
            warnings.append("No approved expense claims waiting to be paid.")
    gross = round(bonus + sum(float(i["amount"]) for i in inputs) + arrears, dp)
    employee_pf = employer_pf = esi = employer_esi = tds = 0.0
    regular = (db.query(PayrollRecord).filter(PayrollRecord.employee_id == emp.id, PayrollRecord.year == run.year,
                                              PayrollRecord.month == run.month, PayrollRecord.run_kind == "regular")
               .first())
    if indian and not contractor and gross > 0:
        ceiling = float(rules.get("pf_wage_ceiling") or 0)
        pf_wage = arrears_basic
        if ceiling and not rules.get("pf_on_full_basic"):     # within what the regular payslip left of the ceiling
            from app.services import india_compliance
            used = float(regular.employee_pf or 0) / PF_RATE if regular is not None else 0.0
            cap = india_compliance.capped_wage(rules, 10 ** 12, run.year, run.month)
            pf_wage = min(pf_wage, max(0.0, cap - used))
        employee_pf = employer_pf = round(pf_wage * PF_RATE, 2)
        full = payroll_service.full_month_of(db, emp, run.year, run.month)
        esi_on = (float(regular.esi or 0) > 0) if regular is not None else (0 < full <= float(rules.get("esi_wage_limit")
                                                                                              or ESI_LIMIT))
        if esi_on and run.kind == "bonus":
            warnings.append("No ESI: a bonus paid at intervals of over two months is not ESI wages (ESI Act s. 2(22)).")
        elif esi_on:
            esi = round(gross * ESI_RATE, 2)
            employer_esi = round(gross * ESI_EMPLOYER, 2)
        if (emp.pay_basis or "monthly") != "stipend" or rules.get("stipend_tds", True):
            tx = tax_declarations.tds_inputs(db, emp, run.year, run.month)
            tds, info = income_tax.lump_sum_tds(db, emp, run.year, run.month, gross, full, regime=tx["regime"],
                                                other_income=tx["other_income"], deductions=tx["deductions"],
                                                exclude_record_id=rec.id)
            if tds:
                warnings.append(f"TDS {tds:,.2f}: the year's tax with this payment minus without it ({info['regime']} "
                                "regime).")
    elif not indian:
        warnings.append("Outside India: no Indian PF / ESI / TDS.")
    net = round(gross - employee_pf - esi - tds + reimb, dp)
    rec.bonus, rec.input_items = bonus or 0.0, inputs or None
    rec.arrears, rec.arrears_items = arrears or None, arrears_list or None
    rec.reimbursement, rec.reimbursement_items = reimb or None, reimb_list or None
    rec.basic_salary = rec.hra = rec.overtime_pay = rec.deductions = rec.leave_deduction = 0.0
    rec.gross_salary, rec.net_salary = gross, net
    rec.employee_pf, rec.employer_pf, rec.esi, rec.tds = employee_pf, employer_pf, esi, tds
    rec.employer_esi = employer_esi or None
    rec.pf_wages = round(employee_pf / PF_RATE, dp) if employee_pf else None
    rec.esi_wages = gross if esi else None
    rec.professional_tax = rec.lwf_employee = rec.lwf_employer = rec.loan_recovery = 0.0
    rec.is_contractor, rec.agency_id = contractor, emp.agency_id
    rec.currency = (ent.currency if ent else "INR") or "INR"
    rec.pay_basis = emp.pay_basis or "monthly"
    expenses.stamp_offcycle(db, rec, claim_ids)
    job_changes.stamp_offcycle_arrears(db, rec, arrears_ids)
    return warnings


def compute_run(db: Session, hr: Employee, run: OffCycleRun, request=None) -> dict:
    _draft(run)
    out = {}
    for rec in _records(db, run):
        out[rec.id] = compute_line(db, run, rec)
    db.commit()
    _log(db, hr, "offcycle_computed", run, {"people": len(out)}, request)
    return view(db, run, out)


def finalise_run(db: Session, hr: Employee, run: OffCycleRun, request=None) -> dict:
    _draft(run)
    recs = _records(db, run)
    if not recs:
        raise HTTPException(409, "Add the people first")
    if any(r.employee_id == hr.id for r in recs):
        raise HTTPException(403, "Another HR person finalises a run with your own payslip")
    from app.services import payroll_run
    try:
        payroll_run.finalise(db, [r.id for r in recs], hr)
    except payroll_run.NegativeNet as e:
        raise HTTPException(409, str(e))
    run.status, run.finalized_at, run.finalized_by = "final", datetime.utcnow(), hr.id
    db.commit()
    _log(db, hr, "offcycle_finalised", run, {"people": len(recs),
                                             "net": round(sum(float(r.net_salary or 0) for r in recs), 2)}, request)
    from app.services.notification_service import notify
    for r in recs:
        notify(db, r.employee_id, title=f"Payslip: {run.label}",
               message=f"Paid on {run.pay_date:%d %b %Y}: net {r.currency or 'INR'} {float(r.net_salary or 0):,.2f}.",
               category="payroll", link="/payroll")
    return view(db, run)


def reopen_run(db: Session, hr: Employee, run: OffCycleRun, request=None) -> dict:
    if run.status != "final":
        raise HTTPException(409, "It is not final")
    from app.services import payouts, payroll_run
    for r in _records(db, run):
        payouts.reopen_guard(db, r)                      # 26 A: not while being paid
    for r in _records(db, run):
        payroll_run.reopen(db, r)
    run.status, run.finalized_at, run.finalized_by = "draft", None, None
    db.commit()
    _log(db, hr, "offcycle_reopened", run, request=request)
    return view(db, run)


# ─────────────────────────────────────────────────────────────── views and files

def view(db: Session, run: OffCycleRun, warnings: dict | None = None) -> dict:
    recs = _records(db, run)
    names = {e.id: e for e in db.query(Employee).filter(Employee.id.in_([r.employee_id for r in recs] or [-1]))}
    lines = []
    for r in recs:
        e = names.get(r.employee_id)
        if e is None:
            continue
        lines.append({"record_id": r.id, "employee_id": r.employee_id, "name": e.name, "code": e.employee_code,
                      "currency": r.currency, "status": r.status, "gross": r.gross_salary, "employee_pf": r.employee_pf,
                      "esi": r.esi, "tds": r.tds, "reimbursement": r.reimbursement, "net": r.net_salary,
                      "bonus": r.bonus, "items": r.input_items or [], "arrears_items": r.arrears_items or [],
                      "reimbursement_items": r.reimbursement_items or [],
                      "warnings": (warnings or {}).get(r.id, [])})
    return {"id": run.id, "kind": run.kind, "kind_label": OFFCYCLE_LABELS.get(run.kind, run.kind), "label": run.label,
            "year": run.year, "month": run.month, "pay_date": run.pay_date.isoformat(), "entity_id": run.entity_id,
            "status": run.status, "notes": run.notes, "lines": lines,
            "totals": {"people": len(lines), "gross": round(sum(float(x["gross"] or 0) for x in lines), 2),
                       "tds": round(sum(float(x["tds"] or 0) for x in lines), 2),
                       "net": round(sum(float(x["net"] or 0) for x in lines), 2)},
            "created_at": run.created_at.isoformat() if run.created_at else None,
            "finalized_at": run.finalized_at.isoformat() if run.finalized_at else None}


def listing(db: Session, year: int | None = None) -> list[dict]:
    q = db.query(OffCycleRun)
    if year:
        q = q.filter(OffCycleRun.year == year)
    out = []
    for run in q.order_by(OffCycleRun.pay_date.desc(), OffCycleRun.id.desc()).limit(200):
        v = view(db, run)
        v.pop("lines")
        out.append(v)
    return out


def bank_rows(db: Session, run: OffCycleRun) -> list[list]:
    """The run's bank file (final only): one line a person paid by bank."""
    from app.models.compliance import EmployeeStatutory
    recs = [r for r in _records(db, run) if r.status == "final" and (r.net_salary or 0) > 0]
    stats = {s.employee_id: s for s in db.query(EmployeeStatutory).filter(
        EmployeeStatutory.employee_id.in_([r.employee_id for r in recs] or [-1]))}
    from app.services import payroll_checks
    out = []
    for r in recs:
        e, s = r.employee, stats.get(r.employee_id)
        if e is None:
            continue
        waiting = payroll_checks.blocks_pay(db, e.id)                 # Phase 5: no bank details until Payroll approves
        bank = not waiting and s is not None and s.payment_mode != "cash" and s.bank_account and s.bank_ifsc
        out.append([e.name, s.bank_account if bank else "", s.bank_ifsc if bank else "", f"{float(r.net_salary):.2f}",
                    f"{run.label} ({calendar.month_abbr[run.month]} {run.year})", e.id,
                    payroll_checks.WAITING if waiting else "" if bank else "Cash / no bank account on file"])
    return out


def export(db: Session, run: OffCycleRun) -> bytes:
    from app.services import excel
    v = view(db, run)
    book = excel.Book()
    book.sheet("Off-cycle", ["Code", "Name", "Status", "Gross", "PF", "ESI", "TDS", "Claims paid", "Net"],
               [[x["code"] or "", x["name"], x["status"], x["gross"], x["employee_pf"], x["esi"], x["tds"],
                 x["reimbursement"] or 0, x["net"]] for x in v["lines"]],
               note=f"{run.label}: {v['kind_label']}, paid {run.pay_date:%d %b %Y} ({run.status})")
    return book.bytes()
