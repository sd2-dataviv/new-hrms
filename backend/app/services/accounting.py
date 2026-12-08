"""
Phase 8 B: the month's payroll as an accounting journal (final payroll only).

  ledgers(db) / save_ledgers(db, ...)   the ledger names HR maps (app_settings "accounting")
  journal(db, entity, year, month)      debit / credit lines, salary and overtime by
                                        department (cost centre); always balanced
  tally_xml(j)                          a Tally journal voucher to import
  gl_csv(j)                             a general-ledger CSV (SAP, Zoho, any)

Debits: salaries and wages, overtime, the employer's PF / social insurance / LWF.
Credits: net salaries payable, PF, ESI, TDS, professional tax, LWF and social
insurance payable, loan recoveries, other deductions (fines, canteen, ...).
"""
import calendar
import csv
import io
import json
from datetime import date
from xml.sax.saxutils import escape

from sqlalchemy.orm import Session

from app.models.app_setting import AppSetting
from app.models.org import LegalEntity
from app.services import statutory_files
from app.services.excel import csv_safe

KEY = "accounting"
DEFAULT_LEDGERS = {
    "salaries": "Salaries & Wages",
    "overtime": "Overtime Wages",
    "employer_contributions": "Employer Contributions (PF / Social Insurance)",
    "reimbursements": "Staff Expense Reimbursements",
    "salary_payable": "Salaries Payable",
    "pf_payable": "PF Payable",
    "esi_payable": "ESI Payable",
    "tds_payable": "TDS Payable (Salaries)",
    "pt_payable": "Professional Tax Payable",
    "lwf_payable": "LWF Payable",
    "social_payable": "Social Insurance Payable",
    "loans": "Staff Loans & Advances",
    "other_deductions": "Other Salary Deductions",
    "contractor_charges": "Contract Labour & Professional Fees",
    "input_gst": "Input GST",
    "tds_payable_ns": "TDS Payable (Contractors / Fees)",
    "payee_creditors": "Contractors & Freelancers Payable",
    "advance_bank": "Bank (salary advances paid)",
    "insurance": "Staff Welfare: Group Insurance",
    "claims_bank": "Bank (claims and travel advances paid)",
    "insurance_payable": "Group Insurance Premium Payable",
    "rounding": "Rounding Off",
}
LABELS = {
    "salaries": "Debit: basic, allowances, bonus and piece-rate pay (by department)",
    "overtime": "Debit: overtime pay (by department)",
    "employer_contributions": "Debit: the employer's PF, social insurance and LWF",
    "reimbursements": "Debit: approved expense claims paid with the salary (by department)",
    "salary_payable": "Credit: net pay due to the staff",
    "pf_payable": "Credit: PF, employee and employer",
    "esi_payable": "Credit: ESI deducted",
    "tds_payable": "Credit: income tax deducted",
    "pt_payable": "Credit: professional tax deducted",
    "lwf_payable": "Credit: labour welfare fund, employee and employer",
    "social_payable": "Credit: GOSI / GPSSA / GRSIA / PIFSS / SPF / SIO, employee and employer",
    "loans": "Credit: loan and advance instalments recovered",
    "other_deductions": "Credit: fines, canteen and other deductions",
    "contractor_charges": "Debit: approved contractor / freelancer bills before GST (by department)",
    "input_gst": "Debit: GST on those bills",
    "tds_payable_ns": "Credit: TDS deducted on those bills",
    "payee_creditors": "Credit: the bills' net due to the contractors and freelancers",
    "advance_bank": "Credit: salary advances paid out this month (their recovery credits staff loans)",
    "insurance": "Debit: the employer's group insurance premium for the month (by department)",
    "claims_bank": "Credit: expense claims and travel advances paid at once this month (not with the salary)",
    "insurance_payable": "Credit: the month's premium due to the insurer (the employer's and the staff's share)",
    "rounding": "Either side: a difference of a few paise from rounding",
}


DEFAULT_OPTIONS = {"tally_cost_centres": False, "cost_category": "Primary Cost Category"}


def _saved(db: Session) -> dict:
    row = db.get(AppSetting, KEY)
    try:
        return json.loads(row.value) if row and row.value else {}
    except ValueError:
        return {}


def ledgers(db: Session) -> dict:
    saved = _saved(db)
    return {**DEFAULT_LEDGERS, **{k: v for k, v in (saved.get("ledgers") or {}).items() if k in DEFAULT_LEDGERS and v}}


def options(db: Session) -> dict:
    """Phase 8 D: Tally cost-centre allocation (off by default) and its cost category."""
    saved = _saved(db)
    return {**DEFAULT_OPTIONS, **{k: saved[k] for k in DEFAULT_OPTIONS if k in saved}}


def save_ledgers(db: Session, changes: dict, opts: dict | None = None) -> dict:
    cur = {**ledgers(db), **{k: str(v).strip()[:100] for k, v in changes.items() if k in DEFAULT_LEDGERS and str(v).strip()}}
    o = options(db)
    for k, v in (opts or {}).items():
        if k == "tally_cost_centres":
            o[k] = bool(v)
        elif k == "cost_category" and str(v).strip():
            o[k] = str(v).strip()[:100]
    row = db.get(AppSetting, KEY)
    value = json.dumps({"ledgers": cur, **o})
    if row is None:
        db.add(AppSetting(key=KEY, value=value))
    else:
        row.value = value
    db.commit()
    return cur


def _f(x) -> float:
    return float(x or 0)


def _bills(db: Session, entity: LegalEntity, year: int, month: int) -> list:
    """28 H: approved / paid contractor and freelancer bills dated in the month (no company: the default one's)."""
    from app.models.payee import PayeeBill
    from app.services import org_scope
    first, last = date(year, month, 1), date(year, month, calendar.monthrange(year, month)[1])
    default = org_scope.default_entity(db)
    rows = db.query(PayeeBill).filter(PayeeBill.status.in_(("approved", "paid")), PayeeBill.bill_date >= first,
                                      PayeeBill.bill_date <= last).all()
    return [b for b in rows if b.entity_id == entity.id or (b.entity_id is None and default is not None
                                                             and default.id == entity.id)]


def _advances(db: Session, entity: LegalEntity, year: int, month: int) -> list:
    """28 I: salary advances paid in the month (by the date paid)."""
    from datetime import datetime

    from app.models.advance import SalaryAdvance
    first = datetime(year, month, 1)
    last = datetime(year + (month == 12), month % 12 + 1, 1)
    return [a for a in db.query(SalaryAdvance).filter(SalaryAdvance.status == "paid", SalaryAdvance.paid_at >= first,
                                                      SalaryAdvance.paid_at < last)
            if a.entity_id == entity.id]


def _claims_now(db: Session, entity: LegalEntity, year: int, month: int) -> list:
    """28 N: claims paid at once and travel advances paid through a batch in the month, of this company."""
    from datetime import datetime

    from app.models.expense import ExpenseClaim, TravelRequest
    from app.services import org_scope
    first = datetime(year, month, 1)
    last = datetime(year + (month == 12), month % 12 + 1, 1)
    out = [(c, "claim") for c in db.query(ExpenseClaim).filter(ExpenseClaim.status == "paid",
                                                               ExpenseClaim.paid_via.in_(("now", "outside")),
                                                               ExpenseClaim.paid_at >= first, ExpenseClaim.paid_at < last)]
    out += [(t, "trip") for t in db.query(TravelRequest).filter(TravelRequest.advance_payment_ref.isnot(None),
                                                               TravelRequest.advance_paid_at >= first,
                                                               TravelRequest.advance_paid_at < last)]
    keep = []
    for x, kind in out:
        e = x.employee
        ent = org_scope.entity_of(db, e) if e is not None else None
        if ent is not None and ent.id == entity.id:
            keep.append((x, kind))
    return keep


def journal(db: Session, entity: LegalEntity, year: int, month: int) -> dict:
    from app.services.gulf_payroll import money_dp
    dp = money_dp(entity.currency)
    rows = statutory_files.month_rows(db, year, month, india_only=False, entity_id=entity.id)
    drafts = len(statutory_files.month_rows(db, year, month, india_only=False, entity_id=entity.id,
                                            final_only=False)) - len(rows)
    names = ledgers(db)
    debit: dict[tuple[str, str], float] = {}
    credit: dict[str, float] = {}

    def dr(key, amount, cc=""):
        if amount:
            debit[(key, cc)] = debit.get((key, cc), 0.0) + amount

    def cr(key, amount):
        if amount:
            credit[key] = credit.get(key, 0.0) + amount

    for r, rec in ((r, rec) for r in rows for rec in getattr(r, "records", [r.record])):   # 26 E: with off-cycle
        cc = r.employee.department or "Unassigned"
        ot = _f(rec.overtime_pay)
        dr("salaries", _f(rec.gross_salary) - ot, cc)
        dr("overtime", ot, cc)
        dr("employer_contributions", _f(rec.employer_pf) + _f(rec.social_employer) + _f(rec.lwf_employer)
           + _f(getattr(rec, "employer_esi", None)))                          # 26 D: employer ESI 3.25 %
        dr("reimbursements", _f(getattr(rec, "reimbursement", None)), cc)     # Phase 14 A: in net pay
        cr("salary_payable", _f(rec.net_salary))
        cr("pf_payable", _f(rec.employee_pf) + _f(rec.employer_pf))
        cr("esi_payable", _f(rec.esi) + _f(getattr(rec, "employer_esi", None)))
        cr("tds_payable", _f(rec.tds))
        cr("pt_payable", _f(rec.professional_tax))
        cr("lwf_payable", _f(rec.lwf_employee) + _f(rec.lwf_employer))
        cr("social_payable", _f(rec.social_employee) + _f(rec.social_employer))
        cr("loans", _f(rec.loan_recovery))
        ins_own = sum(_f(i.get("amount")) for i in (rec.deduction_items or []) if i.get("kind") == "benefit")   # 28 M
        cr("other_deductions", _f(rec.deductions) + _f(rec.leave_deduction) - ins_own)
        cr("insurance_payable", ins_own)
    from app.services import benefits                                      # 28 M: the employer's premium
    for r in rows:
        cost = benefits.employer_cost(db, r.employee.id, year, month)
        dr("insurance", cost, r.employee.department or "Unassigned")
        cr("insurance_payable", cost)
    bills = _bills(db, entity, year, month)                              # 28 H
    for b in bills:
        dr("contractor_charges", _f(b.amount), b.department or "Unassigned")
        dr("input_gst", _f(b.gst))
        cr("tds_payable_ns", _f(b.tds))
        cr("payee_creditors", _f(b.net))
    for c, kind in _claims_now(db, entity, year, month):                 # 28 N: paid at once, not with the salary
        if kind == "claim":
            dr("reimbursements", _f(c.payable), (c.employee.department if c.employee else None) or "Unassigned")
            cr("claims_bank", _f(c.payable))
        else:
            dr("loans", _f(c.advance_paid))
            cr("claims_bank", _f(c.advance_paid))
    advances = _advances(db, entity, year, month)                        # 28 I
    for a in advances:
        dr("loans", _f(a.approved_amount if a.approved_amount is not None else a.amount))
        cr("advance_bank", _f(a.approved_amount if a.approved_amount is not None else a.amount))
    lines = [{"ledger_key": k, "ledger": names[k], "cost_centre": cc, "debit": round(v, dp), "credit": 0.0}
             for (k, cc), v in sorted(debit.items(), key=lambda x: (list(DEFAULT_LEDGERS).index(x[0][0]), x[0][1]))
             if round(v, dp)]
    lines += [{"ledger_key": k, "ledger": names[k], "cost_centre": "", "debit": 0.0, "credit": round(v, dp)}
              for k, v in sorted(credit.items(), key=lambda x: list(DEFAULT_LEDGERS).index(x[0])) if round(v, dp)]
    td, tc = round(sum(l["debit"] for l in lines), dp), round(sum(l["credit"] for l in lines), dp)
    diff = round(td - tc, dp)
    if diff and abs(diff) <= 10 ** -dp * (len(rows) + len(lines)):   # rounding only; more is a real mismatch
        lines.append({"ledger_key": "rounding", "ledger": names["rounding"], "cost_centre": "",
                      "debit": -diff if diff < 0 else 0.0, "credit": diff if diff > 0 else 0.0})
        td, tc = round(sum(l["debit"] for l in lines), dp), round(sum(l["credit"] for l in lines), dp)
    last = date(year, month, calendar.monthrange(year, month)[1])
    return {"entity_id": entity.id, "entity": entity.name, "currency": entity.currency, "date": last.isoformat(),
            "year": year, "month": month, "records": len(rows), "drafts": drafts, "bills": len(bills), "advances": len(advances), "claims_now": len(_claims_now(db, entity, year, month)),
            "lines": lines,
            "total_debit": td, "total_credit": tc, "balanced": abs(td - tc) < 10 ** -dp / 2, "dp": dp}


def _voucher_no(j: dict) -> str:
    return f"PAY-{j['year']}-{j['month']:02d}-{j['entity_id']}"


def tally_xml(j: dict, cost_centres: bool = False, category: str = "Primary Cost Category") -> str:
    """One Journal voucher. Tally's sign: debits negative (ISDEEMEDPOSITIVE Yes), credits positive.
    Lines of the same ledger are added together. With `cost_centres` (Phase 8 D), a ledger
    split by department gets a cost-centre allocation per department (the cost centres and
    the category must exist in Tally); otherwise the cost centres are in the GL CSV only."""
    dp = j["dp"]
    by_ledger: dict[str, float] = {}
    centres: dict[str, dict[str, float]] = {}
    for l in j["lines"]:
        by_ledger[l["ledger"]] = by_ledger.get(l["ledger"], 0.0) + l["debit"] - l["credit"]
        if l["cost_centre"]:
            c = centres.setdefault(l["ledger"], {})
            c[l["cost_centre"]] = c.get(l["cost_centre"], 0.0) + l["debit"] - l["credit"]

    def amt(net):                                  # Tally's sign
        return f"{-round(net, dp) if net > 0 else round(-net, dp):.{dp}f}"

    entries = []
    for ledger, net in by_ledger.items():
        if not round(net, dp):
            continue
        is_dr = net > 0
        alloc = ""
        if cost_centres and centres.get(ledger):
            alloc = ("       <CATEGORYALLOCATIONS.LIST>\n"
                     f"        <CATEGORY>{escape(category)}</CATEGORY>\n"
                     f"        <ISDEEMEDPOSITIVE>{'Yes' if is_dr else 'No'}</ISDEEMEDPOSITIVE>\n"
                     + "".join("        <COSTCENTREALLOCATIONS.LIST>\n"
                               f"         <NAME>{escape(cc)}</NAME>\n"
                               f"         <AMOUNT>{amt(v)}</AMOUNT>\n"
                               "        </COSTCENTREALLOCATIONS.LIST>\n"
                               for cc, v in sorted(centres[ledger].items()) if round(v, dp))
                     + "       </CATEGORYALLOCATIONS.LIST>\n")
        entries.append(
            "      <ALLLEDGERENTRIES.LIST>\n"
            f"       <LEDGERNAME>{escape(ledger)}</LEDGERNAME>\n"
            f"       <ISDEEMEDPOSITIVE>{'Yes' if is_dr else 'No'}</ISDEEMEDPOSITIVE>\n"
            f"       <AMOUNT>{amt(net)}</AMOUNT>\n"
            + alloc +
            "      </ALLLEDGERENTRIES.LIST>")
    narration = f"Payroll {calendar.month_name[j['month']]} {j['year']}, {j['entity']} ({j['records']} employees)"
    return ("<ENVELOPE>\n <HEADER>\n  <TALLYREQUEST>Import Data</TALLYREQUEST>\n </HEADER>\n <BODY>\n  <IMPORTDATA>\n"
            "   <REQUESTDESC>\n    <REPORTNAME>Vouchers</REPORTNAME>\n   </REQUESTDESC>\n   <REQUESTDATA>\n"
            "    <TALLYMESSAGE xmlns:UDF=\"TallyUDF\">\n"
            f"     <VOUCHER VCHTYPE=\"Journal\" ACTION=\"Create\">\n"
            f"      <DATE>{j['date'].replace('-', '')}</DATE>\n"
            "      <VOUCHERTYPENAME>Journal</VOUCHERTYPENAME>\n"
            f"      <VOUCHERNUMBER>{_voucher_no(j)}</VOUCHERNUMBER>\n"
            f"      <NARRATION>{escape(narration)}</NARRATION>\n"
            + "\n".join(entries) +
            "\n     </VOUCHER>\n    </TALLYMESSAGE>\n   </REQUESTDATA>\n  </IMPORTDATA>\n </BODY>\n</ENVELOPE>\n")


def gl_csv(j: dict) -> str:
    dp = j["dp"]
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["Date", "Journal no", "Account", "Ledger key", "Cost centre", "Debit", "Credit", "Currency", "Narration"])
    narration = f"Payroll {calendar.month_name[j['month']]} {j['year']}, {j['entity']}"
    for l in j["lines"]:
        w.writerow([csv_safe(v) for v in (j["date"], _voucher_no(j), l["ledger"], l["ledger_key"], l["cost_centre"],
                    f"{l['debit']:.{dp}f}" if l["debit"] else "", f"{l['credit']:.{dp}f}" if l["credit"] else "",
                    j["currency"], narration)])
    w.writerow(["", "", "TOTAL", "", "", f"{j['total_debit']:.{dp}f}", f"{j['total_credit']:.{dp}f}", j["currency"], ""])
    return buf.getvalue()
