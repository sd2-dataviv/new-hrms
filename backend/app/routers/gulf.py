"""
Gulf payroll for HR (Phase 6 C: UAE and Saudi Arabia; 6 D: Qatar, Kuwait, Oman, Bahrain).

  GET    /gulf/employees/{id}/allowances      HR (in scope) or the employee: allowances, the air ticket accrued
  POST   /gulf/employees/{id}/allowances      HR: housing / transport / food / other / air_ticket from a date
  DELETE /gulf/allowances/{id}                HR
  POST   /gulf/employees/{id}/air-ticket      HR: a ticket given (or paid); the accrual starts again
  GET    /gulf/files?year&month               per UAE / Saudi entity: what is ready, who is missing details
  GET    /gulf/wps-sif?entity_id&year&month   UAE WPS salary information file (.SIF)
  GET    /gulf/mudad.xlsx?entity_id&year&month   Saudi Mudad payroll upload
  GET    /gulf/gosi.xlsx?entity_id&year&month    Saudi GOSI contributions
  GET    /gulf/qatar-sif?entity_id&year&month    Qatar WPS salary information file (.csv, 6 D)
  GET    /gulf/oman-sif?entity_id&year&month     Oman WPS salary information file (.csv, 6 D)
  GET    /gulf/bank-salary.csv?entity_id&year&month   a bank salary transfer list (Kuwait, Bahrain, any)
  GET    /gulf/contributions.xlsx?entity_id&year&month  social insurance contributions (any Gulf entity)
  GET/PUT /gulf/bank-file-settings?entity_id   34 G: the bank's layout, the IBAN paid from, the employer's IDs
  GET    /gulf/bank-file?entity_id&year&month[&layout_id]   34 G: salaries in the bank's own layout

The SIF and Mudad layouts follow the public formats; check them with the
client's bank / Mudad before go-live (banks differ).
"""
import calendar
import re
from datetime import date, datetime
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field, model_validator
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import ensure_hr_area, ensure_self_or_admin, get_current_user, require_pay_hr
from app.models.compliance import ALLOWANCE_LABELS, AirTicketPayout, EmployeeAllowance
from app.models.employee import Employee
from app.models.org import LegalEntity
from app.models.payroll import PayrollRecord
from app.services import excel, gulf_payroll, india_compliance, statutory_files
from app.services.audit_service import log_action

router = APIRouter(prefix="/gulf", tags=["Gulf payroll"])


# ─────────────────────────────────────────────────────────────── allowances

class AllowanceIn(BaseModel):
    kind: Literal["housing", "transport", "food", "other", "air_ticket"]
    amount: float = Field(gt=0, le=10_000_000, allow_inf_nan=False)
    effective_from: date
    effective_to: Optional[date] = None
    note: Optional[str] = Field(None, max_length=200)

    @model_validator(mode="after")
    def dates(self):
        if self.effective_to and self.effective_to < self.effective_from:
            raise ValueError("The end date is before the start date")
        return self


class TicketIn(BaseModel):
    date: date
    amount: Optional[float] = Field(None, ge=0, le=10_000_000, allow_inf_nan=False)     # default: what has accrued
    note: Optional[str] = Field(None, max_length=200)


def _allow_view(a: EmployeeAllowance) -> dict:
    return {"id": a.id, "kind": a.kind, "label": ALLOWANCE_LABELS.get(a.kind, a.kind), "amount": a.amount,
            "effective_from": a.effective_from.isoformat(),
            "effective_to": a.effective_to.isoformat() if a.effective_to else None, "note": a.note}


def _emp(db: Session, employee_id: int) -> Employee:
    e = db.get(Employee, employee_id)
    if e is None:
        raise HTTPException(404, "Employee not found")
    return e


@router.get("/employees/{employee_id}/allowances")
def list_allowances(employee_id: int, request: Request, db: Session = Depends(get_db),
                    current_user: Employee = Depends(get_current_user)):
    ensure_self_or_admin(employee_id, current_user, db, request, "allowances")
    ensure_hr_area(current_user, "pay", db, request, subject_id=employee_id)     # Phase 17 C
    emp = _emp(db, employee_id)
    rows = (db.query(EmployeeAllowance).filter(EmployeeAllowance.employee_id == employee_id)
            .order_by(EmployeeAllowance.kind, EmployeeAllowance.effective_from.desc()).all())
    today = date.today()
    accrued, detail = gulf_payroll.air_ticket_accrued(db, employee_id, today)
    tickets = (db.query(AirTicketPayout).filter(AirTicketPayout.employee_id == employee_id)
               .order_by(AirTicketPayout.date.desc()).all())
    from app.services import org_scope
    ent = org_scope.entity_of(db, emp)
    return {"employee_id": employee_id, "currency": ent.currency if ent else "INR", "gulf": gulf_payroll.is_gulf(ent),
            "rows": [_allow_view(a) for a in rows], "current": gulf_payroll.allowances_on(db, employee_id, today),
            "air_ticket": {"accrued": accrued, "detail": detail,
                           "given": [{"id": t.id, "date": t.date.isoformat(), "amount": t.amount, "note": t.note}
                                     for t in tickets]}}


@router.post("/employees/{employee_id}/allowances", status_code=201)
def add_allowance(employee_id: int, payload: AllowanceIn, request: Request, db: Session = Depends(get_db),
                  current_user: Employee = Depends(require_pay_hr)):
    emp = _emp(db, employee_id)
    from app.services import monthly_inputs, org_scope
    from app.services.india_compliance import to_date
    if not gulf_payroll.is_gulf(org_scope.entity_of(db, emp)):
        raise HTTPException(409, f"{emp.name} is not in a Gulf company: allowances are part of Gulf pay")
    eff = payload.effective_from
    joined = to_date(emp.join_date)
    if joined and eff < joined:
        raise HTTPException(422, [{"loc": ["body", "effective_from"], "type": "value_error",
                                   "msg": f"Before they joined ({joined:%d %b %Y})"}])
    monthly_inputs.refuse_final(db, emp, eff.year, eff.month)
    if db.query(EmployeeAllowance.id).filter(EmployeeAllowance.employee_id == employee_id,
                                             EmployeeAllowance.kind == payload.kind,
                                             EmployeeAllowance.effective_from == eff).first():
        raise HTTPException(422, [{"loc": ["body", "effective_from"], "type": "value_error",
                                   "msg": "This allowance already starts on that day: delete or end that one first"}])
    a = EmployeeAllowance(employee_id=employee_id, created_by=current_user.id, **payload.model_dump())
    a.note = (a.note or "").strip() or None
    db.add(a)
    db.commit()
    db.refresh(a)
    log_action(db, "allowance_added", current_user.id, {"employee_id": employee_id, **_allow_view(a)},
               request=request, resource_type="allowance", resource_id=a.id)
    return _allow_view(a)


@router.delete("/allowances/{allowance_id}", status_code=204)
def delete_allowance(allowance_id: int, request: Request, db: Session = Depends(get_db),
                     current_user: Employee = Depends(require_pay_hr)):
    a = db.get(EmployeeAllowance, allowance_id)
    if a is None or db.query(Employee.id).filter(Employee.id == a.employee_id).first() is None:
        raise HTTPException(404, "Allowance not found")
    end = min(a.effective_to or date.today(), date.today())
    used = (db.query(PayrollRecord.id).filter(PayrollRecord.employee_id == a.employee_id, PayrollRecord.status == "final",
                                              PayrollRecord.year * 100 + PayrollRecord.month >= a.effective_from.year * 100 + a.effective_from.month,
                                              PayrollRecord.year * 100 + PayrollRecord.month <= end.year * 100 + end.month).first())
    if used:
        raise HTTPException(409, "Final payslips already pay this allowance: give it an end date instead (add the new amount)")
    view = {"employee_id": a.employee_id, **_allow_view(a)}
    db.delete(a)
    db.commit()
    log_action(db, "allowance_deleted", current_user.id, view, request=request, resource_type="allowance",
               resource_id=allowance_id)
    return Response(status_code=204)


@router.post("/employees/{employee_id}/air-ticket", status_code=201)
def give_air_ticket(employee_id: int, payload: TicketIn, request: Request, db: Session = Depends(get_db),
                    current_user: Employee = Depends(require_pay_hr)):
    emp = _emp(db, employee_id)
    accrued, _ = gulf_payroll.air_ticket_accrued(db, employee_id, payload.date)
    amount = payload.amount if payload.amount is not None else accrued
    from app.services import org_scope
    ent = org_scope.entity_of(db, emp)
    t = AirTicketPayout(employee_id=employee_id, date=payload.date,
                        amount=round(amount, gulf_payroll.money_dp(ent.currency if ent else None)),
                        note=(payload.note or "").strip() or None, created_by=current_user.id)
    db.add(t)
    db.commit()
    db.refresh(t)
    log_action(db, "air_ticket_given", current_user.id,
               {"employee_id": employee_id, "date": t.date.isoformat(), "amount": t.amount},
               request=request, resource_type="air_ticket", resource_id=t.id)
    return {"id": t.id, "date": t.date.isoformat(), "amount": t.amount, "note": t.note}


# ─────────────────────────────────────────────────────────────── files

def _month(year: int, month: int) -> None:
    if not (1 <= month <= 12) or not (2000 <= year <= 2100):
        raise HTTPException(400, "Give a month 1-12 and a year")


PACK_NAMES = {"uae": "UAE", "ksa": "Saudi", "qatar": "Qatar", "kuwait": "Kuwait", "oman": "Oman", "bahrain": "Bahrain"}


def _entity(db: Session, entity_id: int, pack: str | tuple) -> LegalEntity:
    e = db.get(LegalEntity, entity_id)
    if e is None:
        raise HTTPException(404, "Entity not found")
    packs = (pack,) if isinstance(pack, str) else pack
    if e.payroll_pack not in packs:
        raise HTTPException(400, f"{e.name} is not a {' / '.join(PACK_NAMES.get(p, p) for p in packs)} entity")
    return e


# Phase 6 D: which files each country gets (the Compliance page lists them)
FILES_BY_PACK = {
    "uae": [("wps-sif", "WPS SIF")],
    "ksa": [("mudad.xlsx", "Mudad"), ("gosi.xlsx", "GOSI")],
    "qatar": [("qatar-sif", "WPS SIF (Qatar)"), ("contributions.xlsx", "GRSIA contributions")],
    "kuwait": [("bank-salary.csv", "Bank salary file"), ("contributions.xlsx", "PIFSS contributions")],
    "oman": [("oman-sif", "WPS SIF (Oman)"), ("contributions.xlsx", "SPF contributions")],
    "bahrain": [("bank-salary.csv", "Bank salary file"), ("contributions.xlsx", "SIO contributions")],
}
SETUP_BY_PACK = {
    "uae": (("MOHRE establishment id", "wps_employer_id"), ("bank routing code", "wps_bank_routing_code")),
    "qatar": (("employer establishment id", "wps_payer_id"), ("payer bank", "wps_payer_bank"),
              ("payer IBAN", "wps_payer_iban")),
    "oman": (("employer CR number", "wps_payer_id"), ("payer bank", "wps_payer_bank"), ("payer account", "wps_payer_iban")),
}


def _person_ok(pack: str, st) -> bool:
    if not (st and st.wps_person_id and st.iban):
        return False
    return bool(st.bank_routing_code) if pack in ("uae", "qatar", "oman") else True


def _amt(x, dp: int) -> str:
    return f"{round(float(x or 0), dp):.{dp}f}"


_NUMBER = re.compile(r"-?[0-9]+(\.[0-9]+)?")


def _cell(v) -> str:
    """Text that would start a spreadsheet formula (= + - @, a tab or CR) is shown as text; numbers stay."""
    t = "" if v is None else str(v)
    return t if _NUMBER.fullmatch(t) else str(excel.csv_safe(t))


def _csv(cells) -> str:
    return ",".join(_cell(c).replace(",", " ").replace("\n", " ") for c in cells)


def _rows(db: Session, ent: LegalEntity, year: int, month: int, pay: bool = True):
    """pay: a salary file (held salaries left out, 26 F); False: contributions (they are owed anyway)."""
    return [r for r in statutory_files.month_rows(db, year, month, india_only=False, entity_id=ent.id)
            if not r.record.is_contractor and (not pay or statutory_files.to_pay(r))]


def _split(rec) -> tuple[float, float]:
    """(fixed, variable) of what is paid: fixed = basic + allowances, variable = the rest of the net."""
    net = round(float(rec.net_salary or 0), 2)
    fixed = round(float(rec.basic_salary or 0) + float(rec.allowances_total or 0), 2)
    if net <= fixed:
        return max(0.0, net), 0.0
    return fixed, round(net - fixed, 2)


def sif_text(ent: LegalEntity, rows, year: int, month: int, now: datetime) -> tuple[str, str, list]:
    rules = india_compliance.rules_of(ent)
    first, last = date(year, month, 1), date(year, month, calendar.monthrange(year, month)[1])
    lines, missing, total, edrs = [], [], 0.0, 0
    for r in rows:
        st = r.stat
        if not (st and st.wps_person_id and st.iban and st.bank_routing_code):
            missing.append({"employee_id": r.employee.id, "name": r.employee.name})
            continue
        fixed, variable = _split(r.record)
        total += fixed + variable
        pid = st.wps_person_id.zfill(14)
        lines.append(",".join(["EDR", pid, st.bank_routing_code, st.iban, first.isoformat(),
                               last.isoformat(), str(r.record.days_in_month or (last - first).days + 1),
                               f"{fixed:.2f}", f"{variable:.2f}", str(int(round(float(r.record.lop_days or 0))))]))
        edrs += 1
        if variable > 0:
            # Phase 9: the variable pay's breakdown (EVP), required by banks when variable > 0:
            # housing, conveyance, medical, annual passage, overtime, all other, leave encashment
            ot = min(variable, round(float(r.record.overtime_pay or 0), 2))
            lines.append(",".join(["EVP", pid, st.bank_routing_code, "0.00", "0.00", "0.00", "0.00", f"{ot:.2f}",
                                   f"{round(variable - ot, 2):.2f}", "0.00"]))
    employer = (rules.get("wps_employer_id") or "").zfill(13) if rules.get("wps_employer_id") else ""
    lines.append(",".join(["SCR", employer, rules.get("wps_bank_routing_code") or "", now.date().isoformat(),
                           now.strftime("%H%M"), f"{month:02d}{year}", str(edrs), f"{total:.2f}", "AED",
                           _cell(ent.name[:35]).replace(",", " ")]))
    name = f"{employer or 'EMPLOYER'}{now:%y%m%d%H%M%S}.SIF"
    return name, "\n".join(lines) + "\n", missing


@router.get("/files")
def gulf_files(year: int, month: int, db: Session = Depends(get_db), _: Employee = Depends(require_pay_hr)):
    from app.services import gulf_bank_files
    _month(year, month)
    out = []
    for ent in db.query(LegalEntity).filter(LegalEntity.is_active == True,  # noqa: E712
                                            LegalEntity.payroll_pack.in_(gulf_payroll.GULF_PACKS)).order_by(LegalEntity.name):
        rows = _rows(db, ent, year, month)
        rules = india_compliance.rules_of(ent)
        pack = ent.payroll_pack
        missing = [{"employee_id": r.employee.id, "name": r.employee.name} for r in rows if not _person_ok(pack, r.stat)]
        setup = [x for x, k in SETUP_BY_PACK.get(pack, ()) if not rules.get(k)]
        out.append({"entity_id": ent.id, "entity": ent.name, "country": ent.country, "pack": pack,
                    "files": [{"path": p, "label": l} for p, l in FILES_BY_PACK.get(pack, [])],
                    "currency": ent.currency, "payroll_records": len(rows),
                    "net": round(sum(float(r.record.net_salary or 0) for r in rows), 2),
                    "social_employee": round(sum(float(r.record.social_employee or 0) for r in rows), 2),
                    "social_employer": round(sum(float(r.record.social_employer or 0) for r in rows), 2),
                    "missing": missing, "setup_missing": setup,
                    "bank_file": {"layout_id": gulf_bank_files.settings_of(db, ent)["layout_id"],
                                  "left_out": gulf_bank_files.people(db, ent, year, month)[1]},
                    "drafts": len(statutory_files.month_rows(db, year, month, india_only=False, entity_id=ent.id,
                                                             final_only=False)) - len(rows)})
    return {"year": year, "month": month, "entities": out}


@router.get("/wps-sif")
def wps_sif(entity_id: int, year: int, month: int, request: Request, db: Session = Depends(get_db),
            current_user: Employee = Depends(require_pay_hr)):
    _month(year, month)
    ent = _entity(db, entity_id, "uae")
    name, text, missing = sif_text(ent, _rows(db, ent, year, month), year, month, datetime.now())
    log_action(db, "statutory_file_downloaded", current_user.id,
               {"file": "wps_sif", "entity": ent.name, "year": year, "month": month, "left_out": len(missing)},
               request=request, resource_type="compliance")
    return Response(text, media_type="text/plain", headers={"Content-Disposition": f'attachment; filename="{name}"'})


def _statutory_log(db, request, user, file, ent, year, month, left_out=None):
    log_action(db, "statutory_file_downloaded", user.id,
               {"file": file, "entity": ent.name, "year": year, "month": month,
                **({"left_out": left_out} if left_out is not None else {})},
               request=request, resource_type="compliance")


QATAR_HEADER = ["Employer EID", "File Creation Date", "File Creation Time", "Payer EID", "Payer QID",
                 "Payer Bank Short Name", "Payer IBAN", "Salary Year and Month", "Total Salaries", "Total Records",
                 "SIF Version"]
QATAR_RECORD = ["Record Sequence", "Employee QID", "Employee Visa ID", "Employee Name", "Employee Bank Short Name",
                "Employee Account", "Salary Frequency", "Number of Working days", "Net Salary", "Basic Salary",
                "Extra hours", "Extra income", "Deductions", "Payment Type", "Notes / Comments", "Housing Allowance",
                "Food Allowance", "Transportation Allowance", "Over Time Allowance", "Deduction Reason Code",
                "Extra Field 1", "Extra Field 2"]


def _rfc4180(rows: list[list]) -> str:
    import csv
    import io as _io
    buf = _io.StringIO()
    csv.writer(buf, lineterminator="\r\n").writerows([[_cell(c) for c in row] for row in rows])
    return buf.getvalue()


def qatar_sif_text(ent: LegalEntity, rows, year: int, month: int, now: datetime) -> tuple[str, str, list]:
    """Qatar WPS (Qatar Central Bank; the layout in CBQ's "WPS File Format Specifications"):
    row 1 header labels, row 2 header values, row 3 record labels, then one record per
    employee. RFC 4180 CSV. Check the SIF version with the client's bank."""
    rules, dp = india_compliance.rules_of(ent), gulf_payroll.money_dp(ent.currency)
    recs, missing, total = [], [], 0.0
    for r in rows:
        if not _person_ok("qatar", r.stat):
            missing.append({"employee_id": r.employee.id, "name": r.employee.name})
            continue
        rec = r.record
        net = round(float(rec.net_salary or 0), dp)
        total += net
        allow = {i.get("kind"): float(i.get("amount") or 0) for i in rec.allowance_items or []}
        extra = float(rec.gross_salary or 0) - float(rec.basic_salary or 0)
        ded = round(float(rec.gross_salary or 0) - net, dp)
        pid = (r.stat.wps_person_id or "").strip()
        qid, visa = (pid, "") if pid.isdigit() and len(pid) == 11 else ("", pid)    # a QID has 11 digits
        recs.append([f"{len(recs) + 1:06d}", qid, visa, r.employee.name[:70], (r.stat.bank_routing_code or "")[:4],
                     r.stat.iban, "M", int(round(float(rec.paid_days or 0))), _amt(net, dp), _amt(rec.basic_salary, dp),
                     f"{min(float(rec.overtime_hours or 0), 9.99):.2f}", _amt(max(0.0, extra), dp), _amt(ded, dp),
                     "Normal Payment", "Deductions as per the payslip" if ded else "",
                     _amt(allow.get("housing", 0), dp), _amt(allow.get("food", 0), dp),
                     _amt(allow.get("transport", 0), dp), _amt(rec.overtime_pay, dp), "99" if ded else "", "", ""])
    payer = rules.get("wps_payer_id") or ""
    text = _rfc4180([QATAR_HEADER,
                     [payer, f"{now:%Y%m%d}", f"{now:%H%M}", payer, "", (rules.get("wps_payer_bank") or "")[:4],
                      rules.get("wps_payer_iban") or "", f"{year}{month:02d}", _amt(total, dp), len(recs), "1"],
                     QATAR_RECORD, *recs])
    name = f"SIF_{payer or 'EMPLOYER'}_{rules.get('wps_payer_bank') or 'BANK'}_{now:%Y%m%d}_{now:%H%M}.csv"
    return name, text, missing


def oman_sif_text(ent: LegalEntity, rows, year: int, month: int, now: datetime, seq: int = 1) -> tuple[str, str, list]:
    """Oman WPS (Central Bank of Oman): the employer line, then one line per
    employee (civil id or passport). Check the layout with the client's bank."""
    rules, dp = india_compliance.rules_of(ent), gulf_payroll.money_dp(ent.currency)
    recs, missing, total = [], [], 0.0
    for r in rows:
        if not _person_ok("oman", r.stat):
            missing.append({"employee_id": r.employee.id, "name": r.employee.name})
            continue
        rec = r.record
        net = round(float(rec.net_salary or 0), dp)
        total += net
        extra = float(rec.gross_salary or 0) - float(rec.basic_salary or 0) - float(rec.overtime_pay or 0)
        recs.append(_csv(["C" if gulf_payroll.is_national(r.employee, ent.country) else "P", r.stat.wps_person_id,
                          r.employee.id,
                          r.employee.name, r.stat.bank_routing_code, r.stat.iban, "M",
                          int(round(float(rec.paid_days or 0))), _amt(net, dp), _amt(rec.basic_salary, dp),
                          round(float(rec.overtime_hours or 0), 2),
                          _amt(max(0.0, extra) + float(rec.overtime_pay or 0), dp),
                          _amt(float(rec.gross_salary or 0) - net - float(rec.social_employee or 0), dp),
                          _amt(rec.social_employee, dp), ""]))
    payer = rules.get("wps_payer_id") or ""
    lines = [_csv(["Employer CR-NO", "Payer CR-NO", "Payer Bank Short Name", "Payer Account Number", "Salary Year",
                   "Salary Month", "Total Salaries", "Number Of Records", "Payment Type"]),
             _csv([payer, payer, rules.get("wps_payer_bank") or "", rules.get("wps_payer_iban") or "", year,
                   f"{month:02d}", _amt(total, dp), len(recs), "Salary"]),
             _csv(["Employee ID Type", "Employee ID", "Reference Number", "Employee Name", "Employee BIC Code",
                   "Employee Account", "Salary Frequency", "Number Of Working days", "Net Salary", "Basic Salary",
                   "Extra Hours", "Extra Income", "Deductions", "Social Security Deductions", "Notes / Comments"]),
             *recs]
    name = f"SIF_{(payer or 'EMPLOYER')[:17]}_{(rules.get('wps_payer_bank') or 'BANK')[:4]}_{now:%Y%m%d}_{seq:03d}.csv"
    return name, "\n".join(lines) + "\n", missing


@router.get("/qatar-sif")
def qatar_sif(entity_id: int, year: int, month: int, request: Request, db: Session = Depends(get_db),
              current_user: Employee = Depends(require_pay_hr)):
    _month(year, month)
    ent = _entity(db, entity_id, "qatar")
    name, text, missing = qatar_sif_text(ent, _rows(db, ent, year, month), year, month, datetime.now())
    _statutory_log(db, request, current_user, "qatar_sif", ent, year, month, len(missing))
    return Response(text, media_type="text/csv", headers={"Content-Disposition": f'attachment; filename="{name}"'})


@router.get("/oman-sif")
def oman_sif(entity_id: int, year: int, month: int, request: Request, db: Session = Depends(get_db),
             current_user: Employee = Depends(require_pay_hr)):
    _month(year, month)
    ent = _entity(db, entity_id, "oman")
    name, text, missing = oman_sif_text(ent, _rows(db, ent, year, month), year, month, datetime.now())
    _statutory_log(db, request, current_user, "oman_sif", ent, year, month, len(missing))
    return Response(text, media_type="text/csv", headers={"Content-Disposition": f'attachment; filename="{name}"'})


@router.get("/bank-salary.csv")
def bank_salary(entity_id: int, year: int, month: int, request: Request, db: Session = Depends(get_db),
                current_user: Employee = Depends(require_pay_hr)):
    """A plain salary transfer list for the bank (Kuwait, Bahrain; works for any Gulf entity)."""
    _month(year, month)
    ent = _entity(db, entity_id, gulf_payroll.GULF_PACKS)
    dp = gulf_payroll.money_dp(ent.currency)
    lines = [_csv(["Employee ID (Civil ID / CPR / residence no.)", "Name", "IBAN", "Bank code", "Net salary",
                   "Currency", "Month", "Status"])]
    total = left = 0
    for r in _rows(db, ent, year, month):
        ok = bool(r.stat and r.stat.wps_person_id and r.stat.iban)
        left += 0 if ok else 1
        total += round(float(r.record.net_salary or 0), dp) if ok else 0
        lines.append(_csv([(r.stat.wps_person_id if r.stat else "") or "", r.employee.name,
                           (r.stat.iban if r.stat else "") or "", (r.stat.bank_routing_code if r.stat else "") or "",
                           _amt(r.record.net_salary, dp), ent.currency, f"{year}-{month:02d}",
                           "" if ok else "MISSING ID OR IBAN: not paid by this file"]))
    lines.append(_csv(["TOTAL", "", "", "", _amt(total, dp), ent.currency, f"{year}-{month:02d}", ""]))
    _statutory_log(db, request, current_user, "bank_salary", ent, year, month, left)
    name = f"Salaries_{ent.country}_{year}_{month:02d}.csv"
    return Response("\n".join(lines) + "\n", media_type="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="{name}"'})


class BankFileSettingsIn(BaseModel):
    entity_id: int
    layout_id: Optional[int] = None
    debit_iban: Optional[str] = Field(None, max_length=40)
    bank_customer_id: Optional[str] = Field(None, max_length=20)
    mol_id: Optional[str] = Field(None, max_length=20)


@router.get("/bank-file-settings")
def bank_file_settings(entity_id: int, db: Session = Depends(get_db), _: Employee = Depends(require_pay_hr)):
    """34 G: the bank layout, the IBAN paid from and the employer's IDs for this company's bank file."""
    from app.services import bank_files, gulf_bank_files
    ent = _entity(db, entity_id, gulf_payroll.GULF_PACKS)
    s = gulf_bank_files.settings_of(db, ent)
    return {**s, "layouts": [l for l in bank_files.layouts(db) if l["region"] == "gulf" and l["is_active"]
                             and l["country"] in (None, s["country"])]}


@router.put("/bank-file-settings")
def save_bank_file_settings(payload: BankFileSettingsIn, request: Request, db: Session = Depends(get_db),
                            current_user: Employee = Depends(require_pay_hr)):
    from app.services import gulf_bank_files
    data = payload.model_dump(exclude_unset=True)
    ent = _entity(db, data.pop("entity_id"), gulf_payroll.GULF_PACKS)
    out = gulf_bank_files.save_settings(db, ent, data)
    log_action(db, "gulf_bank_file_settings_saved", current_user.id,
               {"entity": ent.name, "layout_id": out["layout_id"], "changed": sorted(data)}, request=request,
               resource_type="company", resource_id=ent.id)
    return out


@router.get("/bank-file")
def bank_file(entity_id: int, year: int, month: int, request: Request, layout_id: Optional[int] = None,
              value_date: Optional[date] = None, db: Session = Depends(get_db),
              current_user: Employee = Depends(require_pay_hr)):
    """34 G: the month's salaries in the bank's own layout (Saudi WPS payroll file, ENBD SIF, or a copy)."""
    from app.services import gulf_bank_files
    _month(year, month)
    ent = _entity(db, entity_id, gulf_payroll.GULF_PACKS)
    name, data, media, left = gulf_bank_files.build(db, ent, year, month, layout_id, value_date)
    _statutory_log(db, request, current_user, "gulf_bank_file", ent, year, month, len(left))
    return Response(data, media_type=media, headers={"Content-Disposition": f'attachment; filename="{name}"',
                                                     "X-Left-Out": str(len(left))})


@router.get("/contributions.xlsx")
def contributions(entity_id: int, year: int, month: int, db: Session = Depends(get_db),
                  _: Employee = Depends(require_pay_hr)):
    """Each person's social insurance lines for the month (any Gulf entity)."""
    _month(year, month)
    ent = _entity(db, entity_id, gulf_payroll.GULF_PACKS)
    dp = gulf_payroll.money_dp(ent.currency)
    data = []
    for r in _rows(db, ent, year, month, pay=False):
        rec = r.record
        data.append([(r.stat.wps_person_id if r.stat else "") or "", r.employee.name, r.employee.nationality or "",
                     round(float(rec.social_employee or 0), dp), round(float(rec.social_employer or 0), dp),
                     "; ".join(f"{i['label']} {i['employee']:.{dp}f} / {i['employer']:.{dp}f}"
                               for i in rec.social_items or [])])
    book = excel.Book()
    book.sheet("Contributions", ["ID", "Name", "Nationality", f"Employee share ({ent.currency})",
                                 f"Employer share ({ent.currency})", "Detail (employee / employer)"], data,
               note=f"{ent.name}: social insurance, {calendar.month_name[month]} {year} (check with the insurer)")
    return Response(book.bytes(), media_type=excel.XLSX,
                    headers={"Content-Disposition": f'attachment; filename="Contributions_{ent.country}_{year}_{month:02d}.xlsx"'})


@router.get("/mudad.xlsx")
def mudad(entity_id: int, year: int, month: int, request: Request, db: Session = Depends(get_db),
          current_user: Employee = Depends(require_pay_hr)):
    _month(year, month)
    ent = _entity(db, entity_id, "ksa")
    data = []
    for r in _rows(db, ent, year, month):
        rec = r.record
        housing = sum(float(i["amount"]) for i in (rec.allowance_items or []) if i.get("kind") == "housing")
        gross, net = float(rec.gross_salary or 0), float(rec.net_salary or 0)
        data.append([(r.stat.wps_person_id if r.stat else "") or "", r.employee.name, r.employee.nationality or "",
                     (r.stat.iban if r.stat else "") or "", round(float(rec.basic_salary or 0), 2), round(housing, 2),
                     round(gross - float(rec.basic_salary or 0) - housing, 2), round(gross - net, 2), round(net, 2)])
    book = excel.Book()
    book.sheet("Mudad", ["ID / Iqama", "Name", "Nationality", "IBAN", "Basic salary", "Housing allowance",
                         "Other earnings", "Deductions", "Net salary"], data,
               note=f"{ent.name}: payroll {calendar.month_name[month]} {year} (check the column order with Mudad)")
    log_action(db, "statutory_file_downloaded", current_user.id,
               {"file": "mudad", "entity": ent.name, "year": year, "month": month}, request=request,
               resource_type="compliance")
    return Response(book.bytes(), media_type=excel.XLSX,
                    headers={"Content-Disposition": f'attachment; filename="Mudad_{year}_{month:02d}.xlsx"'})


@router.get("/gosi.xlsx")
def gosi(entity_id: int, year: int, month: int, db: Session = Depends(get_db), _: Employee = Depends(require_pay_hr)):
    _month(year, month)
    ent = _entity(db, entity_id, "ksa")
    data = []
    for r in _rows(db, ent, year, month):
        rec = r.record
        data.append([(r.stat.wps_person_id if r.stat else "") or "", r.employee.name, r.employee.nationality or "",
                     rec.social_employee or 0, rec.social_employer or 0,
                     "; ".join(f"{i['label']} {i['employee']:.2f} / {i['employer']:.2f}" for i in rec.social_items or [])])
    book = excel.Book()
    book.sheet("GOSI", ["ID / Iqama", "Name", "Nationality", "Employee share", "Employer share",
                        "Detail (employee / employer)"], data,
               note=f"{ent.name}: GOSI contributions, {calendar.month_name[month]} {year}")
    return Response(book.bytes(), media_type=excel.XLSX,
                    headers={"Content-Disposition": f'attachment; filename="GOSI_{year}_{month:02d}.xlsx"'})
