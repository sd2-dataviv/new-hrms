"""
Gulf payroll for HR (Phase 6 C: UAE and Saudi Arabia; 6 D: Qatar, Kuwait, Oman, Bahrain).

  GET    /gulf/employees/{id}/allowances      HR (in scope) or the employee: allowances, the air ticket accrued
  POST   /gulf/employees/{id}/allowances      HR: housing / transport / food / other / air_ticket from a date
  DELETE /gulf/allowances/{id}                HR
  POST   /gulf/employees/{id}/air-ticket      HR: a ticket given (or paid); the accrual starts again
  GET    /gulf/files?year&month               per Gulf entity: what is ready, who is missing details
  GET    /gulf/mudad.xlsx?entity_id&year&month   Saudi Mudad payroll upload
  GET    /gulf/gosi.xlsx?entity_id&year&month    Saudi GOSI contributions
  GET    /gulf/contributions.xlsx?entity_id&year&month  social insurance contributions (any Gulf entity)
  GET/PUT /gulf/bank-file-settings?entity_id   the bank's layout, the IBAN paid from, the employer's IDs, the file
                                              format, the payment limits
  GET    /gulf/wps-sif | qatar-sif | oman-sif | bank-salary.csv | bank-file   410: Phase 7, the salary files (WPS SIF,
                                              bank list, bank layout) come only from an approved payment batch

The SIF and Mudad layouts follow the public formats; check them with the
client's bank / Mudad before go-live (banks differ).
"""
import calendar
import re
from datetime import date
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
FILES_BY_PACK = {          # Phase 7: the salary files (WPS SIF, bank list, bank layout) come from payment batches
    "uae": [],
    "ksa": [("mudad.xlsx", "Mudad"), ("gosi.xlsx", "GOSI")],
    "qatar": [("contributions.xlsx", "GRSIA contributions")],
    "kuwait": [("contributions.xlsx", "PIFSS contributions")],
    "oman": [("contributions.xlsx", "SPF contributions")],
    "bahrain": [("contributions.xlsx", "SIO contributions")],
}
SETUP_BY_PACK = {
    "uae": (("MOHRE establishment id", "wps_employer_id"), ("bank routing code", "wps_bank_routing_code")),
    "qatar": (("employer establishment id", "wps_payer_id"), ("payer bank", "wps_payer_bank"),
              ("payer IBAN", "wps_payer_iban")),
    "oman": (("employer CR number", "wps_payer_id"), ("payer bank", "wps_payer_bank"), ("payer account", "wps_payer_iban")),
}


def _rows(db: Session, ent: LegalEntity, year: int, month: int, pay: bool = True):
    """pay: a salary file (held salaries left out, 26 F); False: contributions (they are owed anyway)."""
    return [r for r in statutory_files.month_rows(db, year, month, india_only=False, entity_id=ent.id)
            if not r.record.is_contractor and (not pay or statutory_files.to_pay(r))]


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
        missing = [{"employee_id": r.employee.id, "name": r.employee.name} for r in rows
                   if not gulf_bank_files._person_ok(pack, r.stat)]
        setup = [x for x, k in SETUP_BY_PACK.get(pack, ()) if not rules.get(k)]
        settings = gulf_bank_files.settings_of(db, ent)
        out.append({"entity_id": ent.id, "entity": ent.name, "country": ent.country, "pack": pack,
                    "files": [{"path": p, "label": l} for p, l in FILES_BY_PACK.get(pack, [])],
                    "currency": ent.currency, "payroll_records": len(rows),
                    "net": round(sum(float(r.record.net_salary or 0) for r in rows), 2),
                    "social_employee": round(sum(float(r.record.social_employee or 0) for r in rows), 2),
                    "social_employer": round(sum(float(r.record.social_employer or 0) for r in rows), 2),
                    "missing": missing, "setup_missing": setup,
                    # Phase 7: salaries are paid by an approved payment batch (Payroll -> Payouts)
                    "bank_file": {"file_format": settings["file_format"], "layout_id": settings["layout_id"],
                                  "left_out": gulf_bank_files.people(db, ent, year, month)[1]},
                    "drafts": len(statutory_files.month_rows(db, year, month, india_only=False, entity_id=ent.id,
                                                             final_only=False)) - len(rows)})
    return {"year": year, "month": month, "entities": out}


@router.get("/wps-sif")
@router.get("/qatar-sif")
@router.get("/oman-sif")
@router.get("/bank-salary.csv")
@router.get("/bank-file")
def moved_to_batches(_: Employee = Depends(require_pay_hr)):
    """Phase 7: a salary file comes only from an approved payment batch."""
    from app.services import payouts
    raise payouts.moved_to_batches()


class BankFileSettingsIn(BaseModel):
    entity_id: int
    layout_id: Optional[int] = None
    debit_iban: Optional[str] = Field(None, max_length=40)
    bank_customer_id: Optional[str] = Field(None, max_length=20)
    mol_id: Optional[str] = Field(None, max_length=20)
    file_format: Optional[Literal["sif", "layout", "list"]] = None
    per_person_limit: Optional[float] = Field(None, gt=0)
    per_batch_limit: Optional[float] = Field(None, gt=0)


@router.get("/bank-file-settings")
def bank_file_settings(entity_id: int, db: Session = Depends(get_db),
                       current_user: Employee = Depends(require_pay_hr)):
    """34 G / Phase 7: the bank layout, the IBAN paid from, the employer's IDs, the file format and the limits."""
    from app.services import bank_files, gulf_bank_files
    ent = _entity(db, entity_id, gulf_payroll.GULF_PACKS)
    s = gulf_bank_files.settings_of(db, ent, current_user)
    return {**s, "layouts": [l for l in bank_files.layouts(db) if l["region"] == "gulf" and l["is_active"]
                             and l["country"] in (None, s["country"])]}


@router.put("/bank-file-settings")
def save_bank_file_settings(payload: BankFileSettingsIn, request: Request, db: Session = Depends(get_db),
                            current_user: Employee = Depends(require_pay_hr)):
    from app.services import gulf_bank_files
    data = payload.model_dump(exclude_unset=True)
    ent = _entity(db, data.pop("entity_id"), gulf_payroll.GULF_PACKS)
    out = gulf_bank_files.save_settings(db, ent, data, current_user)
    log_action(db, "gulf_bank_file_settings_saved", current_user.id,
               {"entity": ent.name, "layout_id": out["layout_id"], "file_format": out["file_format"],
                "changed": sorted(data)}, request=request, resource_type="company", resource_id=ent.id)
    return out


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
