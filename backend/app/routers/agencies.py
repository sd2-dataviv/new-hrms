"""
Contractor agencies (Phase 5 B), for the HR Head.

  GET    /agencies                          the agencies, with how many staff each has
  POST   /agencies                          add one
  PUT    /agencies/{id}                     change one (or deactivate: is_active false)
  GET    /agencies/{id}/summary?year&month  its staff's month: days, hours, overtime, amount
  GET    /agencies/{id}/summary.xlsx?year&month   the same as an Excel file, to check the invoice

Agency staff are employees with agency_id set; their pay basis (daily /
hourly / monthly) and rate are on the employee. The summary prices the month
with payroll_service.calculate, without storing a payroll record.
"""
import calendar
import re
from datetime import date
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import require_admin, require_pay_hr
from app.models.agency import Agency
from app.models.employee import Employee
from app.models.shift import Shift
from app.services import excel, payroll_service
from app.services.audit_service import log_action

router = APIRouter(prefix="/agencies", tags=["Agencies"])

GSTIN = re.compile(r"^\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]$")


class AgencyFields(BaseModel):
    contact_person: Optional[str] = Field(None, max_length=100)
    email: Optional[str] = Field(None, max_length=120)
    phone: Optional[str] = Field(None, max_length=30)
    gstin: Optional[str] = Field(None, max_length=15)
    default_shift_id: Optional[int] = None
    notes: Optional[str] = Field(None, max_length=2000)
    licence_no: Optional[str] = Field(None, max_length=60)     # Contract Labour Act licence
    licence_expiry: Optional[date] = None
    service_charge_pct: Optional[float] = Field(None, ge=0, le=50)
    licence_from: Optional[date] = None                         # 36 A: the rest of the licence
    licence_max_workers: Optional[int] = Field(None, ge=1, le=100000)
    licence_state: Optional[str] = Field(None, max_length=40)
    licence_work: Optional[str] = Field(None, max_length=200)
    pf_code: Optional[str] = Field(None, max_length=30)
    esic_code: Optional[str] = Field(None, max_length=20)
    deposit_note: Optional[str] = Field(None, max_length=200)

    @field_validator("gstin")
    @classmethod
    def valid_gstin(cls, v):
        if v:
            v = v.strip().upper()
            if not GSTIN.match(v):
                raise ValueError("GSTIN must be 15 characters, e.g. 27AAPFU0939F1ZV")
        return v or None

    @field_validator("email")
    @classmethod
    def valid_email(cls, v):
        if v and not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", v.strip()):
            raise ValueError("Enter a valid e-mail address")
        return v.strip() if v else None

    @field_validator("phone")
    @classmethod
    def valid_phone(cls, v):
        from app.schemas.employee import _validate_phone
        return _validate_phone(v)


class AgencyIn(AgencyFields):
    name: str = Field(..., min_length=2, max_length=120)


class AgencyUpdate(AgencyFields):
    name: Optional[str] = Field(None, min_length=2, max_length=120)
    is_active: Optional[bool] = None


def _view(a: Agency, staff: int = 0) -> dict:
    return {"id": a.id, "name": a.name, "contact_person": a.contact_person, "email": a.email, "phone": a.phone,
            "gstin": a.gstin, "default_shift_id": a.default_shift_id,
            "default_shift": a.default_shift.name if a.default_shift else None, "notes": a.notes,
            "licence_no": a.licence_no,
            "licence_expiry": a.licence_expiry.isoformat() if a.licence_expiry else None,
            "service_charge_pct": a.service_charge_pct, "is_active": a.is_active, "staff": staff,
            "licence_from": a.licence_from.isoformat() if a.licence_from else None,
            "licence_max_workers": a.licence_max_workers, "licence_state": a.licence_state,
            "licence_work": a.licence_work, "pf_code": a.pf_code, "esic_code": a.esic_code,
            "deposit_note": a.deposit_note}


def _staff_counts(db: Session) -> dict[int, int]:
    return dict(db.query(Employee.agency_id, func.count(Employee.id))
                .filter(Employee.agency_id.isnot(None), Employee.is_active == True)  # noqa: E712
                .group_by(Employee.agency_id).all())


def _agency_or_404(db: Session, agency_id: int) -> Agency:
    a = db.get(Agency, agency_id)
    if a is None:
        raise HTTPException(404, "Agency not found")
    return a


def _check_shift(db: Session, shift_id: int | None) -> None:
    if shift_id is not None:
        s = db.get(Shift, shift_id)
        if s is None or not s.is_active:
            raise HTTPException(400, "Pick an active shift as the agency's default")


def _unique_name(db: Session, name: str, except_id: int | None = None) -> None:
    q = db.query(Agency).filter(func.lower(Agency.name) == name.lower())
    if except_id:
        q = q.filter(Agency.id != except_id)
    if q.first():
        raise HTTPException(400, f"An agency called {name} already exists")


def _check_licence_dates(start, end) -> None:
    if start and end and end < start:
        raise HTTPException(422, [{"loc": ["body", "licence_expiry"], "msg": "Valid to is before Valid from",
                                   "type": "value_error"}])


@router.get("")
def list_agencies(db: Session = Depends(get_db), _: Employee = Depends(require_admin)):
    counts = _staff_counts(db)
    return [_view(a, counts.get(a.id, 0)) for a in db.query(Agency).order_by(Agency.name).all()]


@router.post("", status_code=201)
def add_agency(payload: AgencyIn, request: Request, db: Session = Depends(get_db),
               current_user: Employee = Depends(require_admin)):
    name = payload.name.strip()
    _unique_name(db, name)
    _check_shift(db, payload.default_shift_id)
    _check_licence_dates(payload.licence_from, payload.licence_expiry)
    a = Agency(name=name, **payload.model_dump(exclude={"name"}))
    db.add(a)
    db.commit()
    db.refresh(a)
    log_action(db, "agency_created", current_user.id, {"name": a.name}, request=request,
               resource_type="agency", resource_id=a.id)
    return _view(a)


@router.put("/{agency_id}")
def update_agency(agency_id: int, payload: AgencyUpdate, request: Request, db: Session = Depends(get_db),
                  current_user: Employee = Depends(require_admin)):
    a = _agency_or_404(db, agency_id)
    changes = payload.model_dump(exclude_unset=True)
    if "name" in changes:
        changes["name"] = changes["name"].strip()
        _unique_name(db, changes["name"], a.id)
    if "default_shift_id" in changes:
        _check_shift(db, changes["default_shift_id"])
    _check_licence_dates(changes.get("licence_from", a.licence_from), changes.get("licence_expiry", a.licence_expiry))
    for k, v in changes.items():
        setattr(a, k, v)
    db.commit()
    db.refresh(a)
    log_action(db, "agency_updated", current_user.id, changes, request=request, resource_type="agency",
               resource_id=a.id)
    return _view(a, _staff_counts(db).get(a.id, 0))


def _summary(db: Session, a: Agency, year: int, month: int) -> dict:
    staff = (db.query(Employee).filter(Employee.agency_id == a.id, Employee.is_active == True)  # noqa: E712
             .order_by(Employee.name).all())
    rows, total = [], 0.0
    for e in staff:
        row = {"employee_id": e.id, "name": e.name, "email": e.email, "designation": e.designation,
               "pay_basis": e.pay_basis, "rate": e.pay_rate if e.pay_basis != "monthly" else e.monthly_salary,
               "days": 0.0, "hours": 0.0, "overtime_hours": 0.0, "late_days": 0, "late_deduction": 0.0,
               "amount": 0.0, "note": None}
        try:
            f, warnings = payroll_service.calculate(db, e, month, year)
        except ValueError:
            row["note"] = "No attendance this month"
        else:
            row.update(days=f["paid_days"], hours=f["active_hours"],
                       overtime_hours=round(f["_overtime_minutes"] / 60, 2), late_days=f["late_days"],
                       late_deduction=f["late_deduction"], amount=f["gross_salary"], overtime_pay=f["overtime_pay"],
                       note="; ".join(warnings) or None)
        rows.append(row)
        total += row["amount"]
    last = calendar.monthrange(year, month)[1]
    return {"agency": _view(a, len(staff)), "year": year, "month": month,
            "period": f"{date(year, month, 1):%d %b} - {date(year, month, last):%d %b %Y}",
            "rows": rows, "total": round(total, 2)}


def _month(year: int | None, month: int | None) -> tuple[int, int]:
    today = date.today()
    y, m = year or today.year, month or today.month
    if not 1 <= m <= 12 or not 2020 <= y <= today.year + 1:
        raise HTTPException(400, "Pick a valid month")
    return y, m


@router.get("/{agency_id}/summary")
def agency_summary(agency_id: int, year: int | None = Query(None), month: int | None = Query(None),
                   db: Session = Depends(get_db), _: Employee = Depends(require_pay_hr)):
    y, m = _month(year, month)
    return _summary(db, _agency_or_404(db, agency_id), y, m)


@router.get("/{agency_id}/summary.xlsx")
def agency_summary_xlsx(agency_id: int, request: Request, year: int | None = Query(None),
                        month: int | None = Query(None), db: Session = Depends(get_db),
                        current_user: Employee = Depends(require_pay_hr)):
    y, m = _month(year, month)
    s = _summary(db, _agency_or_404(db, agency_id), y, m)
    book = excel.Book()
    book.sheet("Summary", ["Name", "Email", "Designation", "Pay basis", "Rate", "Days worked", "Hours worked",
                           "Overtime hours", "Late days", "Late deduction", "Overtime pay", "Amount", "Note"],
               [[r["name"], r["email"], r["designation"], r["pay_basis"], r["rate"], r["days"], r["hours"],
                 r["overtime_hours"], r["late_days"], r["late_deduction"], r.get("overtime_pay", 0), r["amount"],
                 r["note"] or ""] for r in s["rows"]]
               + [["Total", "", "", "", "", "", "", "", "", "", "", s["total"], ""]],
               note=f"{s['agency']['name']} · {s['period']} · GSTIN {s['agency']['gstin'] or '-'}")
    log_action(db, "agency_summary_downloaded", current_user.id, {"agency": s["agency"]["name"], "year": y,
                                                                  "month": m}, request=request,
               resource_type="agency", resource_id=agency_id)
    name = re.sub(r"[^A-Za-z0-9]+", "_", s["agency"]["name"]).strip("_")
    return Response(book.bytes(), media_type=excel.XLSX,
                    headers={"Content-Disposition": f'attachment; filename="{name}_{y}-{m:02d}.xlsx"'})
