"""
Monthly India files and registers from the computed payroll (Phase 6 B):

  pf_ecr        EPFO ECR 2.0 text file (UAN#~#name#~#gross#~#EPF#~#EPS#~#EDLI#~#EE#~#EPS contr.#~#ER diff#~#NCP#~#refund)
  esic_rows     the ESIC monthly contribution upload (IP number, name, days, wages, reason, last day)
  bank_rows     the bulk NEFT file: net pay to each bank account
  cash_rows     the cash register: net pay of those paid in cash (or with no bank account)
  registers     one workbook: muster roll, overtime register, wage register, fines & deductions

Only payroll records already computed for the month are used (Payroll page);
scoped HR see only their people (org_scope applies to every query here).
"""
import calendar
from dataclasses import dataclass, field
from datetime import date, datetime

from sqlalchemy.orm import Session, joinedload

from app.models.attendance import AttendanceLog
from app.models.compliance import EmployeeStatutory
from app.models.employee import Employee
from app.models.org import LegalEntity
from app.models.payroll import PayrollRecord
from app.services import attendance_status, excel, india_compliance, org_scope
from app.services.shift_service import ShiftResolver


@dataclass
class Row:
    record: PayrollRecord
    employee: Employee
    entity: LegalEntity | None
    stat: EmployeeStatutory | None
    extra: list = field(default_factory=list)          # 26 E: the person's off-cycle payslips this month

    @property
    def records(self) -> list:
        return [self.record, *self.extra]


def month_rows(db: Session, year: int, month: int, india_only: bool = True, entity_id: int | None = None,
               final_only: bool = True) -> list[Row]:
    """The month's payroll records (final ones: statutory files are made from approved pay)."""
    q = (db.query(PayrollRecord).options(joinedload(PayrollRecord.employee))
         .filter(PayrollRecord.year == year, PayrollRecord.month == month))
    if final_only:
        q = q.filter(PayrollRecord.status == "final")
    if entity_id:       # load test 34 L: people at another entity's site are left in SQL (checked again below)
        from sqlalchemy import or_

        from app.models.location import Location
        other = [i for (i,) in db.query(Location.id).filter(Location.is_active == True, Location.entity_id.isnot(None),  # noqa: E712
                                                            Location.entity_id != entity_id)]
        if other:
            q = q.filter(PayrollRecord.employee_id.in_(db.query(Employee.id).filter(
                or_(Employee.location_id.is_(None), Employee.location_id.notin_(other)))))
    records = q.all()
    stats = {s.employee_id: s for s in db.query(EmployeeStatutory)
             .filter(EmployeeStatutory.employee_id.in_([r.employee_id for r in records] or [-1]))}
    out = []
    for r in records:
        emp = r.employee
        if emp is None:
            continue
        ent = org_scope.entity_of(db, emp)
        if india_only and not india_compliance.is_indian(ent):
            continue
        if entity_id and (ent is None or ent.id != entity_id):
            continue
        out.append(Row(r, emp, ent, stats.get(emp.id)))
    # 26 E: one row a person: the regular payslip, with that month's off-cycle ones alongside (ECR / ESIC /
    # the journal add them; the month's bank and cash files pay the regular one only)
    by: dict[int, Row] = {}
    for row in sorted(out, key=lambda x: (getattr(x.record, "run_kind", "regular") != "regular", x.record.id)):
        base = by.get(row.employee.id)
        if base is None:
            by[row.employee.id] = row
        else:
            base.extra.append(row.record)
    out = list(by.values())
    out.sort(key=lambda x: (x.employee.name or "").lower())
    return out


def _r(x) -> int:
    return int(round(float(x or 0)))


def ecr_line(row: Row) -> list:
    rec = row.record
    rules = india_compliance.rules_of(row.entity)
    # 26 B: EPF wages = the wages PF was worked out on (at the ceiling unless "PF on full basic"), with the
    # month's off-cycle PF wages (26 E); EE = the PF deducted
    epf = sum(_r(float(x.employee_pf or 0) / 0.12) for x in row.records)
    eps = min(epf, _r(india_compliance.capped_wage(rules, 10 ** 12, rec.year, rec.month, "eps_wage_ceiling")))
    ee = _r(sum(float(x.employee_pf or 0) for x in row.records))
    eps_c = (eps * 833 + 5000) // 10000                 # 8.33 %, half up (25,000 -> 2,083; 15,000 -> 1,250)
    gross = _r(sum(float(x.gross_salary or 0) for x in row.records))
    return [row.stat.uan, row.employee.name.upper(), gross, epf, eps, eps, ee, eps_c, ee - eps_c,
            _r(rec.lop_days), 0]


def pf_rows(rows: list[Row]) -> tuple[list[Row], list[Row]]:
    """(in the ECR, missing a UAN) among those PF was deducted for."""
    pf = [r for r in rows if not r.record.is_contractor and any((x.employee_pf or 0) > 0 for x in r.records)]
    return [r for r in pf if r.stat and r.stat.uan], [r for r in pf if not (r.stat and r.stat.uan)]


def pf_ecr(rows: list[Row]) -> str:
    ok, _ = pf_rows(rows)
    return "\n".join("#~#".join(str(v) for v in ecr_line(r)) for r in ok) + ("\n" if ok else "")


def esi_rows(rows: list[Row]) -> tuple[list[Row], list[Row]]:
    esi = [r for r in rows if not r.record.is_contractor and any((x.esi or 0) > 0 for x in r.records)]
    return [r for r in esi if r.stat and r.stat.esic_ip], [r for r in esi if not (r.stat and r.stat.esic_ip)]


def esic_sheet(rows: list[Row]) -> tuple[list[str], list[list]]:
    ok, _ = esi_rows(rows)
    headers = ["IP Number (10 Digits)", "IP Name (Only alphabets and space)",
               "No of Days for which wages paid/payable during the month", "Total Monthly Wages",
               "Reason Code for Zero workings days", "Last Working Day"]
    data = []
    for r in ok:
        days = _r(r.record.paid_days)
        wages = sum((x.esi_wages if getattr(x, "esi_wages", None) is not None else x.gross_salary) or 0
                    for x in r.records if (x.esi or 0) > 0)                       # 26 E: with off-cycle pay
        lwd = getattr(r.employee, "last_working_day", None)              # 26 B: the portal's reason codes
        left = lwd is not None and (lwd.year, lwd.month) == (r.record.year, r.record.month)
        reason = "2" if left else ("" if days else "1")                  # 2 left service; 1 on leave
        data.append([r.stat.esic_ip, r.employee.name, days, _r(wages), reason, lwd.strftime("%d/%m/%Y") if left else ""])
    return headers, data


# ─────────────────────────────────────────────────────────────── 48 A3: the draft report and its exceptions

def keep_exceptions(db: Session, file: str, year: int, month: int, left: list[dict], reason: str, by: int) -> None:
    """One row a person, file and month: the latest reason and who gave it."""
    from app.models.compliance import StatutoryException as E
    rows = {e.employee_id: e for e in db.query(E).filter(E.file == file, E.year == year, E.month == month)}
    for x in left:
        e = rows.get(x["employee_id"])
        if e is None:
            e = E(file=file, year=year, month=month, employee_id=x["employee_id"])
            db.add(e)
        e.amount, e.reason, e.created_by, e.created_at, e.resolved_at = x["amount"], reason, by, datetime.utcnow(), None
    db.commit()


def exceptions(db: Session, year: int | None = None, month: int | None = None, open_only: bool = False) -> list[dict]:
    """The exceptions, newest first; one is resolved once the person has the number."""
    from app.models.compliance import EmployeeStatutory
    from app.models.compliance import StatutoryException as E
    q = db.query(E)
    if year:
        q = q.filter(E.year == year)
    if month:
        q = q.filter(E.month == month)
    rows = q.order_by(E.year.desc(), E.month.desc(), E.id.desc()).limit(1000).all()
    ids = {e.employee_id for e in rows}
    stat = {s.employee_id: s for s in db.query(EmployeeStatutory).filter(EmployeeStatutory.employee_id.in_(ids or [-1]))}
    changed = False
    for e in rows:
        s = stat.get(e.employee_id)
        has = bool(s and (s.uan if e.file == "pf_ecr" else s.esic_ip))
        if has != bool(e.resolved_at):
            e.resolved_at, changed = (datetime.utcnow() if has else None), True
    if changed:
        db.commit()
    from app.models.employee import Employee
    by = dict(db.query(Employee.id, Employee.name).execution_options(skip_scope=True)
              .filter(Employee.id.in_({e.created_by for e in rows if e.created_by} or [-1])).all())
    return [{"id": e.id, "file": e.file, "year": e.year, "month": e.month, "employee_id": e.employee_id,
             "name": e.employee.name if e.employee else None, "amount": e.amount, "reason": e.reason,
             "by": by.get(e.created_by), "at": e.created_at.isoformat(),
             "status": "resolved" if e.resolved_at else "open",
             "resolved_at": e.resolved_at.isoformat() if e.resolved_at else None}
            for e in rows if not (open_only and e.resolved_at)]


def draft_pdf(rows: list[Row], file: str, year: int, month: int, left: list[dict], reason: str, by: str) -> bytes:
    """The month's PF / ESI people as a PDF, headed as a draft that is not for the portal."""
    import html

    from app.services.document_service import html_to_pdf
    pf = file == "pf_ecr"
    number, field = ("UAN", "employee_pf") if pf else ("ESIC IP Number", "esi")
    ok, missing = (pf_rows if pf else esi_rows)(rows)
    e, gone = html.escape, {x["employee_id"] for x in left}

    def line(r: Row) -> str:
        no = (r.stat.uan if pf else r.stat.esic_ip) if r.stat else None
        paid = sum(float(getattr(x, field) or 0) for x in r.records)
        style = " style='background-color:#fef3c7'" if r.employee.id in gone else ""
        return (f"<tr{style}><td>{e(r.employee.name)}</td><td>{e(no) if no else '<b>MISSING</b>'}</td>"
                f"<td align='right'>{paid:,.2f}</td></tr>")
    doc = ("<html><head><style>@page {size: a4; margin: 2cm;} body {font-family: Helvetica; font-size: 9.5pt;} "
           "td, th {padding: 3pt; border: 0.5pt solid #cbd5e1;} th {text-align: left; background-color: #f1f5f9;}"
           "</style></head><body>"
           f"<h2>{'PF' if pf else 'ESIC'} Draft / Exception Report: {date(year, month, 1):%B %Y}</h2>"
           f"<p><b>Draft. Not for submission to {'EPFO' if pf else 'ESIC'}.</b> {len(missing)} of {len(ok) + len(missing)} "
           f"people have no {number}. The file for the portal can be made only when everyone has one.</p>"
           f"<p>Reason: {e(reason)}<br/>Prepared by {e(by)} on {datetime.utcnow():%d %b %Y %H:%M} UTC</p>"
           f"<table><tr><th>Name</th><th>{number}</th><th>{'Employee PF' if pf else 'ESI'} (INR)</th></tr>"
           + "".join(line(r) for r in [*missing, *ok]) + "</table></body></html>")
    return html_to_pdf(doc)


def pays_by_bank(r: Row) -> bool:
    return bool(r.stat and r.stat.payment_mode != "cash" and r.stat.bank_account and r.stat.bank_ifsc)


def to_pay(r: Row) -> bool:
    """26 F: a held salary waits for its release; a released one is paid by the released file only."""
    return (getattr(r.record, "payment_status", None) not in ("held", "released")
            and getattr(r.record, "run_kind", "regular") == "regular")        # 26 E: off-cycle has its own file


def bank_rows(rows: list[Row], year: int, month: int) -> list[list]:
    label = f"Salary {calendar.month_abbr[month]} {year}"
    return [[r.employee.name, r.stat.bank_account, r.stat.bank_ifsc, f"{float(r.record.net_salary or 0):.2f}", label,
             r.employee.id, bank_changed(r, year, month)]
            for r in rows if pays_by_bank(r) and to_pay(r) and (r.record.net_salary or 0) > 0]


def bank_changed(r: Row, year: int, month: int) -> str:
    """Phase 14 F: the account was changed (approved by HR) in the pay month: worth a second look."""
    at = getattr(r.stat, "bank_changed_at", None)
    return f"Changed {at:%d %b %Y}" if at is not None and (at.year, at.month) == (year, month) else ""


BANK_HEADERS = ["Beneficiary Name", "Account Number", "IFSC", "Amount", "Narration", "Employee ID", "Bank changed this month"]


def cash_rows(rows: list[Row]) -> list[list]:
    return [[r.employee.id, r.employee.name, r.employee.designation or "", round(float(r.record.net_salary or 0), 2),
             "Cash" if r.stat and r.stat.payment_mode == "cash" else "No bank account on file", ""]
            for r in rows if not pays_by_bank(r) and to_pay(r) and (r.record.net_salary or 0) > 0]


CASH_HEADERS = ["Employee ID", "Name", "Designation", "Net pay", "Why cash", "Signature / thumb impression"]


# ─────────────────────────────────────────────────────────────── registers

CODES = {"present": "P", "late": "P(L)", "half_day": "HD", "absent": "A", "weekend": "WO", "holiday": "H",
         "sick_leave": "SL", "casual_leave": "CL", "paid_leave": "EL", "comp_off_leave": "CO", "unpaid_leave": "LOP",
         "wfh": "P(WFH)", "no_punch": "NP", "needs_check": "NC", "before_go_live": "-"}


def _leave_code(mark) -> str:
    """38 B: a leave day's register code: the type's muster code, else LV."""
    return getattr(mark, "muster", None) or CODES.get(str(mark)) or "LV"


def muster_code(st: attendance_status.DayStatus) -> str:
    code = CODES.get(st.status, "")
    if st.leave and st.status == st.leave and str(st.leave) != attendance_status.UNPAID_LEAVE:
        code = _leave_code(st.leave)
        if getattr(st.leave, "lop", 0):                  # a half-paid last LOP day
            code = f"{code}½/LOP½"
    if st.half_leave and st.leave:
        code = f"{_leave_code(st.leave)}½" + (f"/{CODES.get(st.status, '')}" if st.status in CODES else "")
    if getattr(st.leave, "parts", ()) and st.status == st.leave:          # 42: two half leaves
        code = "/".join(f"{_leave_code(p) if str(p) != attendance_status.UNPAID_LEAVE else 'LOP'}½" for p in st.leave.parts)
    return code


def muster_present(st: attendance_status.DayStatus) -> float:
    """Days present from the status (not the code's text): 1 at work or WFH, 0.5 a half day or a half leave worked."""
    if st.status in ("present", "late"):
        return 0.5 if st.half_leave else 1.0
    if st.status == attendance_status.WFH:
        return 1.0
    return 0.5 if st.status == "half_day" else 0.0


def registers(db: Session, year: int, month: int, entity_id: int | None = None) -> bytes:
    first, last = date(year, month, 1), date(year, month, calendar.monthrange(year, month)[1])
    rows = month_rows(db, year, month, entity_id=entity_id)
    book = excel.Book()

    # Muster roll: everyone active in scope (India entities), a code a day
    employees = [e for e in db.query(Employee).filter(Employee.is_active == True).order_by(Employee.name)  # noqa: E712
                 if india_compliance.is_indian(org_scope.entity_of(db, e))]
    days = [first.replace(day=d) for d in range(1, last.day + 1)]
    muster = []
    every = attendance_status.statuses_for_range_many(db, employees, first, last) if employees else {}
    for e in employees:
        statuses = every.get(e.id, {})
        codes = [muster_code(statuses[d][0]) if d in statuses else "" for d in days]
        present = sum(muster_present(statuses[d][0]) for d in days if d in statuses)
        muster.append([e.id, e.name, e.designation or "", *codes, present])
    book.sheet("Muster roll", ["Emp ID", "Name", "Designation", *[f"{d.day:02d}" for d in days], "Days present"],
               muster, note=f"Muster roll, {first:%B %Y}. P present, P(L) late, HD half day, A absent, WO weekly off, "
                            "H holiday, CL/SL/EL/CO leave, LOP unpaid leave, ½ half-day leave.")

    # Overtime register: each day with overtime; approved hours where the factory needs approval
    shifts = ShiftResolver(db)
    ot_rows = []
    logs = (db.query(AttendanceLog).filter(AttendanceLog.date >= first, AttendanceLog.date <= last,
                                           AttendanceLog.overtime_minutes > 0)
            .order_by(AttendanceLog.date).all())
    by_emp = {e.id: e for e in employees}
    approved_cache = {}
    for log in logs:
        e = by_emp.get(log.employee_id)
        if e is None:
            continue
        ent = org_scope.entity_of(db, e)
        rules = india_compliance.rules_of(ent)
        factory = india_compliance.factory_for(db, e, ent)
        p = shifts.policy(e.id, log.date)
        mult = p.holiday_ot_multiplier if log.is_holiday else p.overtime_multiplier
        if factory:
            mult = max(mult, float(rules["ot_multiplier_min"]))
        ot_h = (log.overtime_minutes or 0) / 60
        needs = factory and rules.get("ot_requires_approval")
        if needs:
            if e.id not in approved_cache:
                approved_cache[e.id] = india_compliance.approved_ot_hours(db, e.id, first, last)
            ok = approved_cache[e.id].get(log.date, 0.0)
            paid = min(ot_h, ok)
        else:
            ok, paid = None, ot_h
        from app.services.payroll_service import worked_minutes_of
        ot_rows.append([e.id, e.name, log.date.isoformat(), round(worked_minutes_of(log) / 60, 2), round(ot_h, 2),
                        "" if ok is None else round(ok, 2), round(paid, 2), mult])
    book.sheet("Overtime register", ["Emp ID", "Name", "Date", "Hours worked", "Overtime hours",
                                     "Approved hours", "Paid overtime hours", "Rate (x ordinary)"], ot_rows,
               note=f"Overtime register, {first:%B %Y}. Approved hours: factories that need overtime approved first.")

    # Wage register: the computed payroll
    wage = [[r.employee.id, r.employee.name, r.employee.designation or "", r.record.days_in_month, r.record.paid_days,
             r.record.basic_salary, r.record.hra, r.record.overtime_hours, r.record.overtime_pay, r.record.bonus,
             r.record.gross_salary, r.record.employee_pf, r.record.esi, r.record.tds, r.record.professional_tax or 0,
             r.record.lwf_employee or 0, r.record.deductions, r.record.loan_recovery or 0, r.record.net_salary,
             r.record.min_wage or "", "Yes" if r.record.below_min_wage else ""]
            for r in rows]
    book.sheet("Wage register", ["Emp ID", "Name", "Designation", "Days in month", "Paid days", "Basic", "HRA",
                                 "OT hours", "OT pay", "Bonus", "Gross", "PF", "ESI", "TDS", "Prof. tax", "LWF",
                                 "Other deductions", "Loan / advance", "Net pay", "Minimum wage", "Below minimum"],
               wage, note=f"Register of wages, {first:%B %Y} (computed payroll).")

    # Fines and deductions: what payroll took, item by item
    ded = []
    for r in rows:
        for item in r.record.deduction_items or []:
            ded.append([r.employee.id, r.employee.name, item.get("kind"), item.get("label"), item.get("amount")])
        if r.record.loan_recovery:
            ded.append([r.employee.id, r.employee.name, "loan", "Loan / advance instalment", r.record.loan_recovery])
    book.sheet("Fines & deductions", ["Emp ID", "Name", "Kind", "What", "Amount"], ded,
               note=f"Register of fines and deductions, {first:%B %Y}.")
    return book.bytes()
