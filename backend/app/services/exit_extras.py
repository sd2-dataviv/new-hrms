"""
§77 (§66 phase 11): offboarding pieces §69 left out.

  save_resignation_letter / resignation_letter_path   the person's signed letter (or HR's scan), kept encrypted
  make_letter(kind)    termination   termination / not confirmed, to the person (after a confidential exit is released)
                       labour_notice redundancy: the notice for the labour office, kept as HR's draft (never published)
                       retirement    retirement benefits statement from the F&F, UAN / PF and the cover end
                       leaving_tax   India: the tax year to the last day plus the F&F lines (Form 16 follows)
                       p45           §79 Jamaica: the year's pay and deductions to the last day, from final payslips
                       nis_contributions  §79 Jamaica: a retiree's NIS contributions by year, for the NIS pension
"""
import html as html_lib
import logging
import os
import re
from datetime import date, datetime

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.models.employee import Employee
from app.models.exit import ExitCase
from app.services import exits, org_scope
from app.services.audit_service import log_action

log = logging.getLogger(__name__)

LETTER_KINDS = {                     # kind: (document type, exit kinds, pay data)
    "termination":   ("termination_letter", ("termination", "not_confirmed"), False),
    "labour_notice": ("labour_office_notice", ("redundancy",), False),
    "retirement":    ("retirement_statement", ("retirement",), True),
    "leaving_tax":   ("leaving_tax_statement", None, True),
    "p45":           ("p45", None, True),                                          # §79
    "nis_contributions": ("nis_contribution_letter", ("retirement",), True),       # §79
}
# every letter an exit puts among the person's documents: {its key in exit.letters: document type}
EXIT_LETTERS = {"relieving": "relieving_letter", "experience": "experience_letter",
                "acknowledgement": "exit_acknowledgement_letter", "final": "final_settlement_letter",
                **{k: t for k, (t, _kinds, _pay) in LETTER_KINDS.items()},
                "pension_notice": "pension_exit_notice", "fixed_asset_notice": "fixed_asset_notice",       # §80
                "counselling": "counselling_information", "separation_checklist": "separation_checklist"}
LETTER_TYPES = frozenset(EXIT_LETTERS.values())
LETTER_OPEN = ("requested", "acknowledged")


def _fmt(amount: float) -> str:
    return f"{amount:,.2f}"


# ─────────────────────────────────────────────────────────────── the resignation letter

def _remove(full: str) -> None:
    from app.services import filestore
    for f in (full, full + filestore.HELD):
        if os.path.isfile(f):
            try:
                os.remove(f)
            except OSError as e:
                log.warning("resignation letter: could not delete the old file: %s", e)


def save_resignation_letter(db: Session, case: ExitCase, user: Employee, filename: str, data: bytes,
                            request=None) -> ExitCase:
    from app.services import vault
    hr = user.role == "admin"
    if not hr and case.employee_id != user.id:
        raise HTTPException(404, "Exit not found")
    if case.kind != "resignation":
        raise AppError(409, "Only a resignation has a resignation letter", code="not_a_resignation")
    if not hr and case.status not in LETTER_OPEN:
        raise AppError(409, "HR has your resignation now; give them a new letter if it changed", code="letter_locked")
    if hr and case.status in ("completed", "withdrawn", "cancelled", "rejected"):
        raise AppError(409, "This exit is closed", code="exit_closed")
    saved = vault.store(f"resign-{case.id}", filename, data)
    old = (case.resignation_file or {}).get("stored")
    case.resignation_file = {**saved, "by": user.id, "at": datetime.utcnow().isoformat(timespec="seconds")}
    db.commit()
    if old and old != saved["stored"]:
        _remove(vault.path(old))
    log_action(db, "resignation_letter_saved", user.id, {"exit_id": case.id, "name": saved["name"],
                                                        "replaced": bool(old)},
               request=request, resource_type="exit", resource_id=case.id)
    return case


def resignation_letter_path(case: ExitCase, user: Employee) -> tuple[str, dict]:
    from app.services import vault
    f = case.resignation_file or {}
    if not f.get("stored") or not (user.role == "admin" or case.employee_id == user.id):
        raise HTTPException(404, "No resignation letter")
    return vault.path(f["stored"]), f


def resignation_letter_view(case: ExitCase) -> dict | None:
    f = case.resignation_file or {}
    return {k: f.get(k) for k in ("name", "type", "size", "at")} if f.get("stored") else None


# ─────────────────────────────────────────────────────────────── a restricted exit's letters and F&F (§78 C)

def _restricted_exits(db: Session, user: Employee | None) -> tuple[set[int], dict[int, list]]:
    """The exits restricted to other HR, and every exit of those people, oldest first."""
    from app.services import case_access
    hidden, people = case_access.hidden_ids(db, "exit", user), {}
    if hidden:
        theirs = select(ExitCase.employee_id).where(ExitCase.id.in_(hidden))
        for c in (db.query(ExitCase.id, ExitCase.employee_id, ExitCase.created_at, ExitCase.letters,
                           ExitCase.settlement_id)
                  .execution_options(skip_scope=True).filter(ExitCase.employee_id.in_(theirs)).order_by(ExitCase.id)):
            people.setdefault(c.employee_id, []).append(c)
    return hidden, people


def _of_restricted(db: Session, user: Employee | None, M, ids_in, *where, also=()) -> list:
    """Rows of M (id, employee_id, created_at, `also`) of an exit restricted to other HR: the exit that keeps the
    row's id (`ids_in`), else the last one started when the row was made (made before any: the first)."""
    hidden, people = _restricted_exits(db, user)
    if not people:
        return []
    kept = {i: c.id for cases in people.values() for c in cases for i in ids_in(c)}

    def exit_of(r) -> int:
        cases = people[r.employee_id]
        started = [c.id for c in cases if r.created_at and c.created_at <= r.created_at]
        return kept.get(r.id) or (started[-1] if started else cases[0].id)
    rows = db.query(M.id, M.employee_id, M.created_at, *also).execution_options(skip_scope=True)
    return [r for r in rows.filter(M.employee_id.in_(list(people)), *where) if exit_of(r) in hidden]


def hidden_letters(db: Session, user: Employee | None) -> list:
    """The letters of exits restricted to other HR: (id, employee_id, filename)."""
    from app.models.document import Document
    return _of_restricted(db, user, Document, lambda c: [(c.letters or {}).get(k) for k in EXIT_LETTERS],
                          Document.document_type.in_(LETTER_TYPES), also=(Document.filename,))


def hidden_settlements(db: Session, user: Employee | None) -> set[int]:
    """The F&Fs of exits restricted to other HR."""
    from app.models.compliance import FinalSettlement
    return {s.id for s in _of_restricted(db, user, FinalSettlement, lambda c: [c.settlement_id])}


def hidden_sign_requests(db: Session, user: Employee | None) -> set[int]:
    """§80: the separation checklists sent for signing on exits restricted to other HR."""
    hidden, people = _restricted_exits(db, user)
    return {int(rid) for cases in people.values() for c in cases if c.id in hidden
            for rid in [((c.letters or {}).get("checklist") or {}).get("request_id")] if rid}


def latest_exit_hidden(db: Session, user: Employee, employee_id: int) -> bool:
    """What is made now is of the person's latest exit: is that one restricted to other HR?"""
    hidden, people = _restricted_exits(db, user)
    return employee_id in people and people[employee_id][-1].id in hidden


# ─────────────────────────────────────────────────────────────── more letters

def _settlement(db: Session, case: ExitCase):
    from app.models.compliance import FinalSettlement
    return db.get(FinalSettlement, case.settlement_id) if case.settlement_id else None


def _items(settlement) -> list[dict]:
    return [{"label": i.get("label"), "amount": _fmt(float(i.get("amount") or 0))} for i in settlement.items or []]


def _assets_and_loans(db: Session, emp: Employee) -> tuple[list[dict], list[dict]]:
    from app.models.compliance import EmployeeLoan
    from app.services import assets, india_compliance
    held = [{"name": a.name, "tag": a.tag or ""} for a in assets.held_by(db, emp.id)]
    loans = [{"kind": loan.kind.title(), "balance": _fmt(india_compliance.loan_balance(loan))}
             for loan in db.query(EmployeeLoan).filter(EmployeeLoan.employee_id == emp.id, EmployeeLoan.status == "active")
             if india_compliance.loan_balance(loan) > 0.004]
    return held, loans


# ─────────────────────────────────────────────────────────────── §79 Jamaica

SYNOPSIS_CHARS = 700


def carries_pay(db: Session, case: ExitCase, kind: str) -> bool:
    """The letter shows pay (HR with pay access makes it); a Jamaican labour notice shows the redundancy working."""
    from app.services import jamaica_payroll
    if LETTER_KINDS.get(kind, (None, None, False))[2]:
        return True
    return kind == "labour_notice" and jamaica_payroll.is_jamaica(org_scope.entity_of(db, case.employee))


def _trn(v) -> str:
    v = str(v or "").strip()
    return f"{v[:3]}-{v[3:6]}-{v[6:]}" if len(v) == 9 and v.isdigit() else v


def _jm_ids(db: Session, ent, emp: Employee) -> dict:
    """The employer's TRN and NIS number (its registration) and the person's."""
    from app.models.compliance import EmployeeStatutory
    reg = {str(k).strip().lower(): str(v).strip() for k, v in ((ent.registration or {}) if ent else {}).items() if v}
    st = db.query(EmployeeStatutory).filter(EmployeeStatutory.employee_id == emp.id).first()
    return {"employer_trn": _trn(reg.get("trn")),
            "employer_nis": reg.get("nis_employer") or reg.get("nis employer") or reg.get("nis") or "",
            "trn": _trn(getattr(st, "trn", None)), "nis_number": getattr(st, "nis_number", None) or ""}


def job_synopsis(db: Session, emp: Employee) -> str:
    """A synopsis of their job: the JD they were hired on (requisition, else vacancy), else the JD template for their
    designation, else the designation and department."""
    from sqlalchemy import func, or_
    from app.models.candidate import Candidate
    from app.models.recruit import JobTemplate
    from app.services import candidates, recruit_panel
    text = None
    c = (db.query(Candidate).execution_options(skip_scope=True).filter(Candidate.employee_id == emp.id)
         .order_by(Candidate.id.desc()).first())
    app = candidates.application_of(db, c) if c is not None else None
    if app is not None and app.vacancy is not None:
        text = recruit_panel.job_description(app)
    if not (text or "").strip() and (emp.designation or "").strip():
        ent = org_scope.entity_of(db, emp)
        t = (db.query(JobTemplate).execution_options(skip_scope=True)
             .filter(func.lower(JobTemplate.designation) == emp.designation.strip().lower(),
                     JobTemplate.is_active == True,  # noqa: E712
                     or_(JobTemplate.entity_id.is_(None), JobTemplate.entity_id == (ent.id if ent else -1)))
             .order_by(JobTemplate.entity_id.is_(None), JobTemplate.id.desc()).first())
        text = t.description if t is not None else None
    plain = " ".join(html_lib.unescape(re.sub(r"<[^>]+>", " ", text or "")).split())
    if plain:
        return plain if len(plain) <= SYNOPSIS_CHARS else plain[:SYNOPSIS_CHARS].rsplit(" ", 1)[0] + " …"
    where = f" in the {emp.department} department" if emp.department else ""
    return f"{emp.designation or 'Employee'}{where} (no written job description on file)"


def _jm_redundancy(db: Session, case: ExitCase, ent) -> dict:
    """The redundancy working for the labour notice: service, a week's wage, weeks, amount (ETRP Act)."""
    from app.services import india_compliance, jamaica_payroll
    emp, last = case.employee, case.last_day
    rules = india_compliance.rules_of(ent)
    join = india_compliance.to_date(emp.join_date)
    weekly, how = exits.jm_weekly(emp, rules)
    amount, detail = jamaica_payroll.redundancy(rules, weekly, join, last)
    weeks = jamaica_payroll.redundancy(rules, 1.0, join, last, dp=4)[0]
    y, m, _d = india_compliance.service_years(join, last)
    _days, notice_weeks, _years = exits.law_notice(db, emp, last, "redundancy")
    out = {"service": f"{y} years {m} months" + (f" ({join:%d %B %Y} to {last:%d %B %Y})" if join else ""),
           "weekly": _fmt(weekly), "weekly_how": how, "weeks": f"{weeks:g}", "amount": _fmt(amount),
           "detail": detail, "notice_weeks": f"{notice_weeks:g}"}
    s = _settlement(db, case)
    line = next((i for i in (s.items or []) if i.get("code") == "redundancy"), None) if s is not None else None
    if line and line.get("changed"):
        out["fnf_amount"] = _fmt(float(line.get("amount") or 0))
    return out


def _jm_payslips(db: Session, emp: Employee, ent, upto: date, year: int | None = None) -> list:
    """Their final payslips with this employer (its currency) up to the month of `upto`; contractors left out.
    §83: with the months the old payroll paid (an HRMS payslip of the same month counts instead)."""
    from app.models.payroll import PayrollRecord
    from app.services import jamaica_returns
    q = db.query(PayrollRecord).filter(PayrollRecord.employee_id == emp.id, PayrollRecord.status == "final",
                                       PayrollRecord.year * 100 + PayrollRecord.month <= upto.year * 100 + upto.month)
    if year is not None:
        q = q.filter(PayrollRecord.year == year)
    if ent is not None and ent.currency:
        q = q.filter(PayrollRecord.currency == ent.currency)
    recs = [r for r in q.order_by(PayrollRecord.year, PayrollRecord.month, PayrollRecord.id) if not r.is_contractor]
    old = jamaica_returns.earlier(db, [emp.id], year=year, upto=upto, skip={(emp.id, r.year, r.month) for r in recs})
    return sorted(old + recs, key=lambda r: (r.year, r.month))


def _p45(db: Session, case: ExitCase, ent) -> dict:
    """The year's pay and deductions from 1 January (or joining) to the last day, by month and in total."""
    from app.services import india_compliance, jamaica_returns
    emp, last = case.employee, case.last_day
    join = india_compliance.to_date(emp.join_date)
    start = max(date(last.year, 1, 1), join) if join else date(last.year, 1, 1)
    recs = _jm_payslips(db, emp, ent, last, year=last.year)
    by_month: dict[int, list] = {}
    for r in recs:
        by_month.setdefault(r.month, []).append(r)

    def shown(records) -> dict:
        return {k: _fmt(v) for k, v in jamaica_returns._amounts(records).items()}
    regular = {r.month for r in recs if (r.run_kind or "regular") == "regular"}
    return {"year": last.year, "period_from": start.strftime("%d %B %Y"),
            "months": [{"month": date(last.year, n, 1).strftime("%B")
                        + (" (earlier payroll)" if all(getattr(r, "earlier", False) for r in rs) else ""), **shown(rs)}
                       for n, rs in sorted(by_month.items())],
            "totals": shown(recs), "last_month_open": last.strftime("%B %Y") if last.month not in regular else "",
            "earlier": any(getattr(r, "earlier", False) for r in recs)}


def _nis_years(db: Session, case: ExitCase, ent) -> dict:
    """NIS deducted and paid by the company each year of service, from their final payslips."""
    from app.services import india_compliance, jamaica_payroll, jamaica_returns
    emp = case.employee
    by_year: dict[int, list] = {}
    for r in _jm_payslips(db, emp, ent, case.last_day):
        if jamaica_payroll.item(r, "nis"):
            by_year.setdefault(r.year, []).append(r)
    rows, emp_total, er_total = [], 0.0, 0.0
    for y, rs in sorted(by_year.items()):
        a = jamaica_returns._amounts(rs)
        emp_total, er_total = emp_total + a["nis_employee"], er_total + a["nis_employer"]
        rows.append({"year": y, "months": len({r.month for r in rs}), "employee": _fmt(a["nis_employee"]),
                     "employer": _fmt(a["nis_employer"]), "total": _fmt(a["nis_employee"] + a["nis_employer"])})
    first = min((date(r.year, r.month, 1) for rs in by_year.values() for r in rs), default=None)
    join = india_compliance.to_date(emp.join_date)
    return {"rows": rows, "employee": _fmt(emp_total), "employer": _fmt(er_total), "total": _fmt(emp_total + er_total),
            "before": first.strftime("%B %Y") if first and join and join < first else ""}


def make_letter(db: Session, case: ExitCase, hr: Employee, kind: str, request=None) -> dict:
    from app.services import india_compliance, jamaica_payroll
    if kind not in LETTER_KINDS:
        raise HTTPException(404, "Unknown letter")
    doc_type, kinds, _pay = LETTER_KINDS[kind]
    if kinds and case.kind not in kinds:
        raise AppError(409, "This letter is not for this kind of exit", code="letter_not_for_kind")
    if case.status not in ("approved", "completed") or not case.last_day:
        raise HTTPException(409, "HR approves the exit (and its last day) first")
    if case.hidden and kind != "labour_notice":            # the person's documents would show it
        raise AppError(409, "Release the exit before making its letters", code="exit_confidential")
    emp = case.employee
    ent = org_scope.entity_of(db, emp)
    jm = jamaica_payroll.is_jamaica(ent)
    if kind in ("p45", "nis_contributions") and not jm:
        raise AppError(409, "The P45 and the NIS contribution letter are for Jamaica", code="not_jamaica")
    ctx = exits.letter_context(db, case)
    ctx.update(kind=case.kind, reason=(case.reason or "").strip(), notice_pay_days=case.notice_pay_days or 0)
    status = "published"
    settlement = _settlement(db, case)
    if jm:
        ctx.update(jamaica=True, **_jm_ids(db, ent, emp))
    if kind == "termination":
        ctx["assets"], ctx["loans"] = _assets_and_loans(db, emp)
    elif kind == "labour_notice":
        status = "draft"                                    # for HR to file; not shown to the person
        if jm:                                              # §79: to the Ministry, with the working and the job
            ctx.update(redundancy=_jm_redundancy(db, case, ent), synopsis=job_synopsis(db, emp))
    elif kind == "p45":
        ctx["p45"] = _p45(db, case, ent)
    elif kind == "nis_contributions":
        ctx["nis"] = _nis_years(db, case, ent)
    elif kind == "retirement":
        if settlement is None:
            raise AppError(409, "Make the F&F first: the statement lists its amounts", code="settlement_needed")
        from app.models.compliance import EmployeeStatutory
        from app.services import exit_playbooks
        st = db.query(EmployeeStatutory).filter(EmployeeStatutory.employee_id == emp.id).first()
        ctx.update(items=_items(settlement), total=_fmt(float(settlement.total or 0)),
                   currency_label=settlement.currency or ctx["currency_label"], india=india_compliance.is_indian(ent),
                   uan=getattr(st, "uan", None) or "", pf_number=getattr(st, "pf_number", None) or "",
                   cover_end=exit_playbooks.cover_end(db, emp, case.last_day).strftime("%d %B %Y"),
                   retirement_age=exits.retirement_age_for(db, emp),
                   pension_name=str(india_compliance.rules_of(ent).get("pension_name") or "").strip() if jm else "")
    elif kind == "leaving_tax":
        if not india_compliance.is_indian(ent):
            raise AppError(409, "The leaving tax statement is for India", code="not_india")
        from app.services import income_tax, tax_declarations
        fy = income_tax.fy_of(case.last_day.year, case.last_day.month)
        ctx.update(st=tax_declarations.statement(db, emp, fy), fy=fy,
                   fnf=_items(settlement) if settlement is not None and settlement.status == "approved" else [],
                   fnf_status=settlement.status if settlement is not None else None, currency_label="Rs.")
    doc = exits.publish_letter(db, emp, doc_type, ctx, hr.id, status=status)
    case.letters = {**(case.letters or {}), kind: doc.id}
    db.commit()
    log_action(db, "exit_letter_made", hr.id, {"exit_id": case.id, "letter": kind, "document_id": doc.id},
               request=request, resource_type="exit", resource_id=case.id)
    return {"letter": kind, "document_id": doc.id, "status": status}
