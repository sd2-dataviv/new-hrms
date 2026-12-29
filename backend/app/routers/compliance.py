"""
India factory compliance for HR (Phase 6 B). Every route is HR's (require_admin);
a scoped HR Head sees only their people (org_scope).

  Minimum wages     GET/POST /compliance/minimum-wages, PUT/DELETE /compliance/minimum-wages/{id}
  PT and LWF        GET/POST /compliance/rates, PUT/DELETE /compliance/rates/{id}
  Staff details     GET/PUT  /compliance/employees/{id}/statutory   (UAN, ESIC IP, PAN, bank; the employee may read theirs)
                    POST /compliance/employees/{id}/statutory/reveal {fields}   the full numbers, audited (§66 phase 6)
  Month files       GET /compliance/files?year&month                 what is ready, who is missing details
                    GET /compliance/pf-ecr.txt | esic.xlsx | bank-file.csv | cash-register.xlsx | registers.xlsx
  Factory limits    GET /compliance/factory-limits?year&month
  Bonus             GET /compliance/bonus?fy=2025 (and bonus.xlsx)     Payment of Bonus Act, April-March
  Contractors       GET /compliance/challans?year&month, POST /compliance/challans (file),
                    GET /compliance/challans/{id}/file, DELETE /compliance/challans/{id}
  Loans, deductions GET/POST /compliance/loans, POST /compliance/loans/{id}/cancel,
                    GET/POST /compliance/deductions, DELETE /compliance/deductions/{id}
  Full & final      POST /compliance/settlements/preview, POST /compliance/settlements,
                    GET /compliance/settlements, POST /compliance/settlements/{id}/approve,
                    GET /compliance/settlements/{id}.xlsx
"""
import calendar
import math
import os
import re
from datetime import date, datetime, timedelta
from typing import Literal, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, Response, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import func
from sqlalchemy.orm import Session, joinedload

from app.core.database import get_db
from app.core.dependencies import ensure_self_or_admin, get_current_user, require_admin, require_pay_hr
from app.core.errors import AppError
from app.models.agency import Agency
from app.models.attendance import AttendanceLog
from app.models.compliance import (
    DEDUCTION_KINDS,
    LOAN_KINDS,
    SETTLEMENT_REASONS,
    STATUTORY_KINDS,
    ContractorChallan,
    EmployeeLoan,
    EmployeeStatutory,
    FinalSettlement,
    LoanRecovery,
    PayDeduction,
    StatutoryRate,
)
from app.models.employee import Employee
from app.models.org import SKILL_GRADES, MinimumWage
from app.models.payroll import PayrollRecord
from app.services import (
    excel, exit_extras, india_compliance, location_service, org_scope, payroll_service, statutory_files,
)
from app.services.audit_service import log_action
from app.services import filestore                    # 28 O: files decrypted when sent

router = APIRouter(prefix="/compliance", tags=["Compliance (India)"])


def _month(year: int, month: int) -> None:
    if not (1 <= month <= 12) or not (2000 <= year <= 2100):
        raise HTTPException(400, "Give a month 1-12 and a year")


def _xlsx(data: bytes, name: str) -> Response:
    return Response(data, media_type=excel.XLSX, headers={"Content-Disposition": f'attachment; filename="{name}"'})


# ─────────────────────────────────────────────────────────────── minimum wages

MW_MONTHLY = (1_000, 1_000_000)                            # a month's minimum, in rupees
MW_DAILY = (50, 50_000)


def _mw_from(v: date | None) -> date | None:
    today = date.today()
    if v is not None and not today - timedelta(days=3653) <= v <= today + timedelta(days=366):
        raise ValueError("Within the last 10 years or the next year")
    return v


def _mw_daily(v: float | None, info) -> float | None:
    m = info.data.get("monthly")
    if v and m and v > m:
        raise ValueError("The daily minimum is more than the monthly one: check them")
    return v


class MinWageIn(BaseModel):
    state: str = Field(..., min_length=2, max_length=40)
    skill_grade: Literal["unskilled", "semi_skilled", "skilled", "highly_skilled"]
    monthly: Optional[float] = Field(None, ge=MW_MONTHLY[0], le=MW_MONTHLY[1], allow_inf_nan=False)
    daily: Optional[float] = Field(None, ge=MW_DAILY[0], le=MW_DAILY[1], allow_inf_nan=False)
    effective_from: date
    notes: Optional[str] = Field(None, max_length=200)

    check_from = field_validator("effective_from")(_mw_from)
    check_daily = field_validator("daily")(_mw_daily)

    @model_validator(mode="after")
    def one_amount(self):
        if not self.monthly and not self.daily:
            raise ValueError("Give the monthly or the daily minimum (basic + VDA)")
        return self


class MinWageUpdate(BaseModel):
    monthly: Optional[float] = Field(None, ge=MW_MONTHLY[0], le=MW_MONTHLY[1], allow_inf_nan=False)
    daily: Optional[float] = Field(None, ge=MW_DAILY[0], le=MW_DAILY[1], allow_inf_nan=False)
    effective_from: Optional[date] = None
    notes: Optional[str] = Field(None, max_length=200)

    check_from = field_validator("effective_from")(_mw_from)
    check_daily = field_validator("daily")(_mw_daily)


def _mw_view(m: MinimumWage) -> dict:
    return {"id": m.id, "state": m.state, "skill_grade": m.skill_grade, "monthly": m.monthly, "daily": m.daily,
            "effective_from": m.effective_from.isoformat(), "notes": m.notes}


@router.get("/minimum-wages")
def list_min_wages(db: Session = Depends(get_db), _: Employee = Depends(require_admin)):
    rows = db.query(MinimumWage).order_by(MinimumWage.state, MinimumWage.skill_grade,
                                          MinimumWage.effective_from.desc()).all()
    return {"grades": list(SKILL_GRADES), "rows": [_mw_view(m) for m in rows]}


@router.post("/minimum-wages", status_code=201)
def add_min_wage(payload: MinWageIn, request: Request, db: Session = Depends(get_db),
                 current_user: Employee = Depends(require_pay_hr)):   # Stage 3: pay set-up
    state, known = india_compliance.state_name(payload.state)
    from app.models.location import Location             # or the state one of the company's sites is in
    if not state or not (known or db.query(Location.id).filter(Location.state.ilike(state)).first()):
        raise HTTPException(422, [{"loc": ["body", "state"], "type": "value_error",
                                   "msg": "An Indian state or union territory (e.g. Maharashtra or MH), or a state your sites are in"}])
    if db.query(MinimumWage).filter(MinimumWage.state.ilike(state), MinimumWage.skill_grade == payload.skill_grade,
                                    MinimumWage.effective_from == payload.effective_from).first():
        raise HTTPException(409, f"{state} already has a {payload.skill_grade} minimum from {payload.effective_from}")
    m = MinimumWage(state=state, skill_grade=payload.skill_grade, monthly=payload.monthly, daily=payload.daily,
                    effective_from=payload.effective_from, notes=payload.notes)
    db.add(m)
    db.commit()
    db.refresh(m)
    log_action(db, "minimum_wage_added", current_user.id, _mw_view(m), request=request,
               resource_type="minimum_wage", resource_id=m.id)
    return _mw_view(m)


@router.put("/minimum-wages/{mw_id}")
def update_min_wage(mw_id: int, payload: MinWageUpdate, request: Request, db: Session = Depends(get_db),
                    current_user: Employee = Depends(require_pay_hr)):   # Stage 3: pay set-up
    m = db.get(MinimumWage, mw_id)
    if m is None:
        raise HTTPException(404, "Minimum wage not found")
    for k, v in payload.model_dump(exclude_unset=True).items():
        setattr(m, k, v)
    if not m.monthly and not m.daily:
        raise HTTPException(400, "Give the monthly or the daily minimum")
    if m.monthly and m.daily and m.daily > m.monthly:
        db.rollback()
        raise HTTPException(422, [{"loc": ["body", "daily"], "type": "value_error",
                                   "msg": "The daily minimum is more than the monthly one: check them"}])
    db.commit()
    log_action(db, "minimum_wage_updated", current_user.id, _mw_view(m), request=request,
               resource_type="minimum_wage", resource_id=m.id)
    return _mw_view(m)


@router.delete("/minimum-wages/{mw_id}", status_code=204)
def delete_min_wage(mw_id: int, request: Request, db: Session = Depends(get_db),
                    current_user: Employee = Depends(require_pay_hr)):   # Stage 3: pay set-up
    m = db.get(MinimumWage, mw_id)
    if m is None:
        raise HTTPException(404, "Minimum wage not found")
    view = _mw_view(m)
    db.delete(m)
    db.commit()
    log_action(db, "minimum_wage_deleted", current_user.id, view, request=request,
               resource_type="minimum_wage", resource_id=mw_id)
    return Response(status_code=204)


# ─────────────────────────────────────────────────────────────── PT and LWF

def _num(v, what: str, allow_none: bool = False) -> float | None:
    if v is None and allow_none:
        return None
    if not isinstance(v, (int, float)) or isinstance(v, bool) or not 0 <= v <= RATE_MAX:
        raise HTTPException(400, f"{what}: a number from 0 to {RATE_MAX:,}")
    return v


RATE_MAX = 100_000_000                                   # any amount or wage limit in a rate table


def _amt(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and 0 <= v <= RATE_MAX


def _months(v, what: str) -> list[int]:
    if not isinstance(v, list) or not v or any(not isinstance(m, int) or isinstance(m, bool) or m not in range(1, 13) for m in v):
        raise HTTPException(400, f"{what}: the months, e.g. [6, 12]")
    return sorted(set(v))


def _slabs(slabs, what: str = "slabs") -> list[dict]:
    if not isinstance(slabs, list) or not slabs:
        raise HTTPException(400, 'Professional Tax needs slabs: [{"upto": 7500, "amount": 0}, '
                                 '{"upto": null, "amount": 200, "february": 300}]')
    clean, tops = [], 0
    for s in slabs:
        if not isinstance(s, dict):
            raise HTTPException(400, f'{what}: each slab is like {{"upto": 7500, "amount": 0}}')
        upto, amount = s.get("upto"), s.get("amount")
        if upto is None:
            tops += 1
        elif not _amt(upto):
            raise HTTPException(400, "Each slab's 'upto' is a monthly gross (or null for the top slab)")
        if not _amt(amount):
            raise HTTPException(400, "Each slab needs an amount, 0 or more")
        special = {}
        for key in ("february", "march"):                   # a different amount in that month
            v = s.get(key)
            if v is not None and not _amt(v):
                raise HTTPException(400, f"{key}: the amount in {key.title()}, 0 or more")
            if v is not None:
                special[key] = v
        clean.append({"upto": upto, "amount": amount, **special})
    if tops != 1:
        raise HTTPException(400, f"{what}: exactly one slab has no upper limit (upto null)")
    return clean


EXEMPTIONS = ("disability", "senior_citizen", "armed_forces", "parent_of_disabled")


def _check_rate_data(kind: str, data: dict) -> dict:
    """28 J: the shapes india_compliance.pt_detail / lwf read; "none" for a state without it."""
    extra = {}
    if data.get("due_day") is not None:
        d = data["due_day"]
        if not isinstance(d, int) or isinstance(d, bool) or not 1 <= d <= 28:
            raise HTTPException(400, "due_day: the day of the next month it is paid by, 1-28")
        extra["due_day"] = d
    if data.get("none"):
        return {"none": True, **extra}
    if kind == "pt":
        out = {"slabs": _slabs(data.get("slabs")), **extra}
        if data.get("women_slabs"):
            out["women_slabs"] = _slabs(data["women_slabs"], "women_slabs")
        period = data.get("period") or "monthly"
        if period not in ("monthly", "half_yearly", "yearly"):
            raise HTTPException(400, "period: monthly, half_yearly or yearly")
        if period != "monthly":
            out["period"] = period
        if period == "yearly" and data.get("each_month"):
            out["each_month"] = True                        # a twelfth each month: no deduction month
        elif period != "monthly":
            out["months"] = _months(data.get("months") or ([9, 3] if period == "half_yearly" else [3]), "months")
        ex = []
        if not isinstance(data.get("exemptions") or [], list):
            raise HTTPException(400, "exemptions: a list, e.g. [\"disability\"]")
        for x in data.get("exemptions") or []:
            base = str(x).split(":")[0]
            if base not in EXEMPTIONS:
                raise HTTPException(400, f"exemptions: from {', '.join(EXEMPTIONS)} (senior_citizen:65 with an age)")
            ex.append(str(x))
        if ex:
            out["exemptions"] = ex
        return out
    out = {"months": _months(data.get("months"), "LWF months"), **extra}
    if data.get("covered_wages_upto") is not None:
        out["covered_wages_upto"] = _num(data["covered_wages_upto"], "covered_wages_upto")
    if data.get("tiers"):
        if not isinstance(data["tiers"], list) or not all(isinstance(t, dict) for t in data["tiers"]):
            raise HTTPException(400, 'LWF tiers: a list like [{"wages_upto": null, "employee": 12, "employer": 36}]')
        tiers, tops = [], 0
        for t in data["tiers"]:
            up = _num(t.get("wages_upto"), "wages_upto", allow_none=True)
            tops += up is None
            tiers.append({"wages_upto": up, "employee": _num(t.get("employee"), "employee"),
                          "employer": _num(t.get("employer"), "employer")})
        if tops != 1:
            raise HTTPException(400, "LWF tiers: exactly one tier has no upper limit (wages_upto null)")
        return {**out, "tiers": tiers}
    if data.get("percent") is not None:
        pct = _num(data["percent"], "percent")
        if pct > 10:
            raise HTTPException(400, "percent: the employee's share of wages, e.g. 0.2")
        out.update(percent=pct, employee_max=_num(data.get("employee_max"), "employee_max", allow_none=True))
        if data.get("employer") is not None:
            out["employer"] = _num(data["employer"], "employer")
        else:
            out["employer_multiple"] = _num(data.get("employer_multiple") or 1, "employer_multiple")
        return out
    emp, er = data.get("employee"), data.get("employer")
    if not all(_amt(x) for x in (emp, er)):
        raise HTTPException(400, "LWF needs the employee and employer amounts")
    return {**out, "employee": emp, "employer": er}


class RateIn(BaseModel):
    kind: Literal["pt", "lwf"]
    state: str = Field(..., min_length=2, max_length=40)
    effective_from: date
    data: dict
    notes: Optional[str] = Field(None, max_length=300)
    source_url: Optional[str] = Field(None, max_length=400)


class RateUpdate(BaseModel):
    effective_from: Optional[date] = None
    data: Optional[dict] = None
    notes: Optional[str] = Field(None, max_length=300)
    source_url: Optional[str] = Field(None, max_length=400)


def _rate_view(r: StatutoryRate) -> dict:
    from app.services import india_compliance as ic
    return {"id": r.id, "kind": r.kind, "state": r.state, "effective_from": r.effective_from.isoformat(),
            "data": r.data, "notes": r.notes, "source_url": r.source_url,
            "text": ic.describe(r.kind, r.data or {}),                                       # 28 J
            "warnings": ic.pt_year_check(r.data or {}) if r.kind == "pt" else [],
            "confirmed": r.confirmed_at is not None,
            "confirmed_at": r.confirmed_at.isoformat() if r.confirmed_at else None}


@router.get("/rates")
def list_rates(kind: Optional[Literal["pt", "lwf"]] = None, db: Session = Depends(get_db),
               _: Employee = Depends(require_admin)):
    q = db.query(StatutoryRate)
    if kind:
        q = q.filter(StatutoryRate.kind == kind)
    return [_rate_view(r) for r in q.order_by(StatutoryRate.kind, StatutoryRate.state,
                                              StatutoryRate.effective_from.desc())]


@router.post("/rates", status_code=201)
def add_rate(payload: RateIn, request: Request, db: Session = Depends(get_db),
             current_user: Employee = Depends(require_pay_hr)):   # Stage 3: pay set-up
    state = payload.state.strip()
    if db.query(StatutoryRate).filter(StatutoryRate.kind == payload.kind, StatutoryRate.state.ilike(state),
                                      StatutoryRate.effective_from == payload.effective_from).first():
        raise HTTPException(409, f"{state} already has {payload.kind.upper()} from {payload.effective_from}")
    r = StatutoryRate(kind=payload.kind, state=state, effective_from=payload.effective_from,
                      data=_check_rate_data(payload.kind, payload.data), notes=payload.notes,
                      source_url=payload.source_url)
    db.add(r)
    db.commit()
    db.refresh(r)
    log_action(db, "statutory_rate_added", current_user.id, _rate_view(r), request=request,
               resource_type="statutory_rate", resource_id=r.id)
    return _rate_view(r)


@router.put("/rates/{rate_id}")
def update_rate(rate_id: int, payload: RateUpdate, request: Request, db: Session = Depends(get_db),
                current_user: Employee = Depends(require_pay_hr)):   # Stage 3: pay set-up
    r = db.get(StatutoryRate, rate_id)
    if r is None:
        raise HTTPException(404, "Rate not found")
    changes = payload.model_dump(exclude_unset=True)
    if changes.get("data") is not None:
        changes["data"] = _check_rate_data(r.kind, changes["data"])
    for k, v in changes.items():
        if v is not None or k in ("notes", "source_url"):
            setattr(r, k, v)
    if changes.get("data") is not None or changes.get("effective_from") is not None:
        r.confirmed_by = r.confirmed_at = None                  # 28 J: a changed rate is checked again
    db.commit()
    log_action(db, "statutory_rate_updated", current_user.id, _rate_view(r), request=request,
               resource_type="statutory_rate", resource_id=r.id)
    return _rate_view(r)


@router.delete("/rates/{rate_id}", status_code=204)
def delete_rate(rate_id: int, request: Request, db: Session = Depends(get_db),
                current_user: Employee = Depends(require_pay_hr)):   # Stage 3: pay set-up
    r = db.get(StatutoryRate, rate_id)
    if r is None:
        raise HTTPException(404, "Rate not found")
    view = _rate_view(r)
    db.delete(r)
    db.commit()
    log_action(db, "statutory_rate_deleted", current_user.id, view, request=request,
               resource_type="statutory_rate", resource_id=rate_id)
    return Response(status_code=204)

# ─────────────────────────────────────────────────────────────── 28 J: every state, confirmation, exemptions

INDIAN_STATES = (
    "Andaman and Nicobar Islands", "Andhra Pradesh", "Arunachal Pradesh", "Assam", "Bihar", "Chandigarh",
    "Chhattisgarh", "Dadra and Nagar Haveli and Daman and Diu", "Delhi", "Goa", "Gujarat", "Haryana",
    "Himachal Pradesh", "Jammu and Kashmir", "Jharkhand", "Karnataka", "Kerala", "Ladakh", "Lakshadweep",
    "Madhya Pradesh", "Maharashtra", "Manipur", "Meghalaya", "Mizoram", "Nagaland", "Odisha", "Puducherry",
    "Punjab", "Rajasthan", "Sikkim", "Tamil Nadu", "Telangana", "Tripura", "Uttar Pradesh", "Uttarakhand",
    "West Bengal")


@router.get("/rates/states")
def rates_by_state(on: Optional[date] = None, db: Session = Depends(get_db), _: Employee = Depends(require_admin)):
    """Each state's PT and LWF in force on a day (today), in words, with its source and confirmation."""
    from app.models.location import Location
    from app.services import india_compliance as ic
    on = on or date.today()
    sites = {}
    for loc in db.query(Location).filter(Location.state.isnot(None)):
        sites[(loc.state or "").strip().lower()] = sites.get((loc.state or "").strip().lower(), 0) + 1
    known = {s.lower(): s for s in INDIAN_STATES}
    for (st,) in db.query(StatutoryRate.state).distinct():
        known.setdefault(st.lower(), st)
    out = []
    for key, name in sorted(known.items(), key=lambda kv: kv[1]):
        row = {"state": name, "sites": sites.get(key, 0)}
        for kind in ("pt", "lwf"):
            r = ic.rate_for(db, kind, name, on)
            row[kind] = _rate_view(r) if r is not None else None
        out.append(row)
    return out


@router.post("/rates/{rate_id}/confirm")
def confirm_rate(rate_id: int, request: Request, db: Session = Depends(get_db),
                 current_user: Employee = Depends(require_pay_hr)):
    """Your advisor checked this row against the state's notification."""
    r = db.get(StatutoryRate, rate_id)
    if r is None:
        raise HTTPException(404, "Rate not found")
    r.confirmed_by, r.confirmed_at = current_user.id, datetime.utcnow()
    db.commit()
    log_action(db, "statutory_rate_confirmed", current_user.id, {"rate_id": r.id, "state": r.state, "kind": r.kind},
               request=request, resource_type="statutory_rate", resource_id=r.id)
    return _rate_view(r)


class PtExemptionIn(BaseModel):
    employee_id: int
    reason: Literal["disability", "senior_citizen", "armed_forces", "parent_of_disabled", "other"]
    valid_from: date
    valid_to: Optional[date] = None
    document_id: Optional[int] = None
    note: Optional[str] = Field(None, max_length=300)


def _exemption_view(x) -> dict:
    from app.services.india_compliance import PT_EXEMPT_LABELS
    return {"id": x.id, "employee_id": x.employee_id, "reason": x.reason,
            "label": PT_EXEMPT_LABELS.get(x.reason, x.reason), "valid_from": x.valid_from.isoformat(),
            "valid_to": x.valid_to.isoformat() if x.valid_to else None, "document_id": x.document_id,
            "note": x.note}


@router.get("/pt-exemptions")
def list_pt_exemptions(employee_id: int, db: Session = Depends(get_db), _: Employee = Depends(require_pay_hr)):
    from app.models.compliance import PtExemption
    if db.query(Employee.id).filter(Employee.id == employee_id).first() is None:
        raise HTTPException(404, "Employee not found")
    return [_exemption_view(x) for x in db.query(PtExemption).filter(PtExemption.employee_id == employee_id)
            .order_by(PtExemption.valid_from.desc())]


@router.post("/pt-exemptions", status_code=201)
def add_pt_exemption(payload: PtExemptionIn, request: Request, db: Session = Depends(get_db),
                     current_user: Employee = Depends(require_pay_hr)):
    from app.models.compliance import PtExemption
    if db.query(Employee.id).filter(Employee.id == payload.employee_id).first() is None:
        raise HTTPException(404, "Employee not found")
    if payload.valid_to and payload.valid_to < payload.valid_from:
        raise HTTPException(422, [{"loc": ["body", "valid_to"], "msg": "On or after the start", "type": "value_error"}])
    if payload.document_id:
        from app.models.document import Document
        d = db.get(Document, payload.document_id)
        if d is None or d.employee_id != payload.employee_id:
            raise HTTPException(422, [{"loc": ["body", "document_id"], "msg": "A document of this person",
                                       "type": "value_error"}])
    x = PtExemption(**payload.model_dump(), created_by=current_user.id)
    db.add(x)
    db.commit()
    log_action(db, "pt_exemption_added", current_user.id, _exemption_view(x), request=request,
               resource_type="employee", resource_id=payload.employee_id)
    return _exemption_view(x)


@router.delete("/pt-exemptions/{xid}", status_code=204)
def delete_pt_exemption(xid: int, request: Request, db: Session = Depends(get_db),
                        current_user: Employee = Depends(require_pay_hr)):
    from app.models.compliance import PtExemption
    x = db.get(PtExemption, xid)
    if x is None or db.query(Employee.id).filter(Employee.id == x.employee_id).first() is None:
        raise HTTPException(404, "Exemption not found")
    view = _exemption_view(x)
    db.delete(x)
    db.commit()
    log_action(db, "pt_exemption_deleted", current_user.id, view, request=request, resource_type="employee",
               resource_id=view["employee_id"])
    return Response(status_code=204)



# ─────────────────────────────────────────────────────────────── staff statutory details

UAN_RE, IP_RE = re.compile(r"^\d{12}$"), re.compile(r"^\d{10}$")
PAN_RE, IFSC_RE, ACC_RE = (re.compile(r"^[A-Z]{5}\d{4}[A-Z]$"), re.compile(r"^[A-Z]{4}0[A-Z0-9]{6}$"),
                           re.compile(r"^\d{6,18}$"))
# Phase 6 C (Gulf WPS): IBAN (AE 23, SA 24 characters), the bank routing code (UAE 9 digits; Qatar / Oman
# a bank code, 6 D), the person's WPS id
IBAN_RE, ROUTING_RE, WPS_ID_RE = (re.compile(r"^[A-Z]{2}\d{2}[A-Z0-9]{11,30}$"), re.compile(r"^[A-Za-z0-9]{3,9}$"),
                                  re.compile(r"^[A-Z0-9]{5,20}$"))


class StatutoryIn(BaseModel):
    @model_validator(mode="before")
    @classmethod
    def keep_masked(cls, data):
        # §66 phase 6: a masked number sent back from the screen ("••••1234") means "unchanged"
        from app.services.field_security import looks_masked
        return {k: v for k, v in data.items() if not looks_masked(v)} if isinstance(data, dict) else data

    uan: Optional[str] = None
    pf_number: Optional[str] = Field(None, max_length=30)
    esic_ip: Optional[str] = None
    pan: Optional[str] = None
    bank_name: Optional[str] = Field(None, max_length=100)
    bank_account: Optional[str] = None
    bank_ifsc: Optional[str] = None
    payment_mode: Optional[Literal["bank", "cash"]] = None
    wps_person_id: Optional[str] = None       # UAE: MOHRE no.; KSA: Iqama; Qatar: QID; Kuwait: Civil ID; Oman: civil / resident no.; Bahrain: CPR
    iban: Optional[str] = None
    bank_routing_code: Optional[str] = None   # UAE WPS: the bank's routing code; Qatar / Oman WPS: the bank code
    trn: Optional[str] = None                 # §79 Jamaica: Taxpayer Registration Number
    nis_number: Optional[str] = None          # §79 Jamaica: National Insurance number

    @field_validator("uan", "esic_ip", "pan", "bank_account", "bank_ifsc", "pf_number",
                     "wps_person_id", "iban", "bank_routing_code", "trn", "nis_number")
    @classmethod
    def strip(cls, v, info):
        v = (v or "").strip().replace(" ", "").upper() or None
        if v and info.field_name in ("trn", "nis_number"):    # §79: written 123-456-789 too
            v = v.replace("-", "")
        rx, msg = _FORMATS.get(info.field_name, (None, None))
        if v and rx is not None and not rx.match(v):
            raise ValueError(msg)                  # one error per field: an import lists them all at once
        return v

    @field_validator("bank_name")
    @classmethod
    def bank_name_as_written(cls, v):
        return " ".join((v or "").split()) or None          # a name keeps its spaces and case


_FORMATS = {"uan": (UAN_RE, "UAN: 12 digits"), "esic_ip": (IP_RE, "ESIC IP number: 10 digits"),
            "pan": (PAN_RE, "PAN: e.g. ABCDE1234F"),
            "bank_ifsc": (IFSC_RE, "IFSC: 11 characters, e.g. HDFC0001234"),
            "bank_account": (ACC_RE, "Bank account: 6 to 18 digits"),
            "iban": (IBAN_RE, "IBAN: e.g. AE07 0331 2345 6789 0123 456"),
            "bank_routing_code": (ROUTING_RE, "Bank routing / bank code: 3 to 9 letters or digits "
                                              "(UAE: the 9-digit routing code)"),
            "wps_person_id": (WPS_ID_RE, "Labour card / Iqama number: 5 to 20 letters or digits"),
            "trn": (re.compile(r"^\d{9}$"), "TRN: 9 digits, e.g. 123-456-789"),
            "nis_number": (re.compile(r"^[A-Z0-9]{6,12}$"), "NIS number: 6 to 12 letters or digits, e.g. A123456")}


def _mask(v: str | None, keep: int = 4) -> str | None:
    if not v:
        return v
    return "•" * max(0, len(v) - keep) + v[-keep:]


def _stat_view(s: EmployeeStatutory | None, employee_id: int, full: bool) -> dict:
    if s is None:
        return {"employee_id": employee_id, "uan": None, "pf_number": None, "esic_ip": None, "pan": None,
                "bank_name": None, "bank_account": None, "bank_ifsc": None, "payment_mode": "bank",
                "wps_person_id": None, "iban": None, "bank_routing_code": None, "trn": None, "nis_number": None}
    return {"employee_id": employee_id, "uan": s.uan, "pf_number": s.pf_number, "esic_ip": s.esic_ip,
            "pan": s.pan if full else _mask(s.pan), "bank_name": s.bank_name,
            "bank_account": s.bank_account if full else _mask(s.bank_account), "bank_ifsc": s.bank_ifsc,
            "payment_mode": s.payment_mode, "wps_person_id": s.wps_person_id,
            "iban": s.iban if full else _mask(s.iban), "bank_routing_code": s.bank_routing_code,
            "trn": s.trn if full else _mask(s.trn), "nis_number": s.nis_number if full else _mask(s.nis_number)}


def _hr_stat_view(db: Session, viewer: Employee, s: EmployeeStatutory | None, employee_id: int) -> dict:
    """HR's view: what the role may not see masked (17 C), the ID numbers masked for everyone (§66 phase 6),
    and which of them this viewer may Show."""
    from app.services import field_security as fs
    view = _stat_view(s, employee_id, full=True)
    if employee_id == viewer.id:
        return view
    full = dict(view)
    view = fs.mask_ids(viewer, employee_id, fs.apply(db, viewer, employee_id, view))
    view["can_reveal"] = sorted(f for f in fs.ID_FIELDS if full.get(f) and fs.may_reveal(db, viewer, f, employee_id))
    return view


@router.get("/employees/{employee_id}/statutory")
def get_statutory(employee_id: int, request: Request, db: Session = Depends(get_db),
                  current_user: Employee = Depends(get_current_user)):
    ensure_self_or_admin(employee_id, current_user, db, request, "statutory_details")
    s = db.query(EmployeeStatutory).filter(EmployeeStatutory.employee_id == employee_id).first()
    if current_user.role == "admin":
        return _hr_stat_view(db, current_user, s, employee_id)
    return _stat_view(s, employee_id, full=False)


class RevealIn(BaseModel):
    fields: list[str] = Field(..., min_length=1, max_length=12)


@router.post("/employees/{employee_id}/statutory/reveal")
def reveal_statutory(employee_id: int, payload: RevealIn, request: Request, db: Session = Depends(get_db),
                     current_user: Employee = Depends(get_current_user)):
    """§66 phase 6: the full ID numbers for one person, audited (who, whose, which fields)."""
    from app.services import field_security as fs
    ensure_self_or_admin(employee_id, current_user, db, request, "statutory_details")
    s = db.query(EmployeeStatutory).filter(EmployeeStatutory.employee_id == employee_id).first()
    view = _stat_view(s, employee_id, full=True)
    wanted = {f: view.get(f) for f in dict.fromkeys(payload.fields) if f in fs.ID_FIELDS}
    if not wanted:
        raise HTTPException(422, "Nothing to show")
    return fs.reveal(db, current_user, employee_id, wanted, request=request, screen="statutory")


@router.put("/employees/{employee_id}/statutory")
def put_statutory(employee_id: int, payload: StatutoryIn, request: Request, db: Session = Depends(get_db),
                  current_user: Employee = Depends(require_pay_hr)):
    if db.get(Employee, employee_id) is None:
        raise HTTPException(404, "Employee not found")
    s = db.query(EmployeeStatutory).filter(EmployeeStatutory.employee_id == employee_id).first()
    if s is None:
        s = EmployeeStatutory(employee_id=employee_id, payment_mode="bank")
        db.add(s)
    changes = payload.model_dump(exclude_unset=True)
    bank_keys = ("bank_account", "bank_ifsc", "iban", "bank_routing_code", "payment_mode")
    moved = [k for k in bank_keys if k in changes and changes[k] != getattr(s, k, None)
             and not (k == "payment_mode" and changes[k] is None)]
    if moved and employee_id == current_user.id:
        raise HTTPException(403, "Your own bank details: another pay HR person changes them")
    before = {k: _mask(getattr(s, k, None)) if k != "payment_mode" else getattr(s, k, None) for k in moved}
    for k, v in changes.items():
        if k == "payment_mode" and v is None:
            continue
        setattr(s, k, v)
    if moved:
        s.bank_changed_at = datetime.utcnow()               # payouts flag a recent bank change
    if changes.get("uan"):
        clash = (db.query(EmployeeStatutory).execution_options(skip_scope=True)
                 .filter(EmployeeStatutory.uan == changes["uan"], EmployeeStatutory.employee_id != employee_id).first())
        if clash:
            raise HTTPException(409, "Another employee already has this UAN")
    if changes.get("trn"):                                  # §79: one person per TRN
        clash = (db.query(EmployeeStatutory).execution_options(skip_scope=True)
                 .filter(EmployeeStatutory.trn == changes["trn"], EmployeeStatutory.employee_id != employee_id).first())
        if clash:
            raise HTTPException(409, "Another employee already has this TRN")
    db.commit()
    db.refresh(s)
    detail = {"employee_id": employee_id, "fields": sorted(changes)}
    if moved:
        detail["bank"] = {k: {"from": before[k], "to": _mask(getattr(s, k, None)) if k != "payment_mode" else getattr(s, k, None)}
                          for k in moved}
    log_action(db, "statutory_details_updated", current_user.id, detail, request=request,
               resource_type="employee", resource_id=employee_id)
    return _hr_stat_view(db, current_user, s, employee_id)


# ─────────────────────────────────────────────────────────────── month files

@router.get("/files")
def month_files(year: int, month: int, entity_id: Optional[int] = None, db: Session = Depends(get_db),
                _: Employee = Depends(require_pay_hr)):
    _month(year, month)
    rows = statutory_files.month_rows(db, year, month, entity_id=entity_id)
    pf_ok, esi_ok = statutory_files.pf_rows(rows)[0], statutory_files.esi_rows(rows)[0]
    bank = statutory_files.bank_rows(rows, year, month)
    cash = statutory_files.cash_rows(rows)

    def names(rs):
        return [{"employee_id": r.employee.id, "name": r.employee.name} for r in rs]

    def total(field):
        return round(sum(float(getattr(r.record, field) or 0) for r in rows), 2)

    drafts = (db.query(PayrollRecord).filter(PayrollRecord.year == year, PayrollRecord.month == month,
                                             PayrollRecord.status != "final").count())
    companies = sorted({(r.entity.id, r.entity.name) for r in rows if r.entity is not None})
    return {"year": year, "month": month, "payroll_records": len(rows), "drafts": drafts,
            "companies": [{"id": i, "name": n} for i, n in companies],
            "totals": {"employee_pf": total("employee_pf"), "employer_pf": total("employer_pf"), "esi": total("esi"),
                       "professional_tax": total("professional_tax"), "lwf_employee": total("lwf_employee"),
                       "lwf_employer": total("lwf_employer"), "net_salary": total("net_salary")},
            "pf": {"in_file": len(pf_ok), "missing_uan": _left_out(rows, "pf_ecr")},
            "esi": {"in_file": len(esi_ok), "missing_ip": _left_out(rows, "esic")},
            "bank": {"in_file": len(bank), "amount": round(sum(float(b[3]) for b in bank), 2)},
            "cash": {"count": len(cash), "amount": round(sum(c[3] for c in cash), 2)},
            "below_min_wage": names([r for r in rows if r.record.below_min_wage])}


def _one_company(db: Session, year: int, month: int, entity_id: Optional[int], what: str) -> list:
    """The month's rows of one company: PF and ESI are filed per establishment."""
    rows = statutory_files.month_rows(db, year, month, entity_id=entity_id)
    if entity_id is None and len({r.entity.id if r.entity else None for r in rows}) > 1:
        raise HTTPException(409, f"Choose the company: each one files its own {what}")
    return rows


MISSING = {"pf_ecr": ("UAN", statutory_files.pf_rows, "employee_pf"), "esic": ("ESIC IP number", statutory_files.esi_rows, "esi")}


def _left_out(rows: list, file: str) -> list[dict]:
    """The people with PF / ESI deducted who have no UAN / IP number, and what was deducted."""
    _, split, field = MISSING[file]
    return [{"employee_id": r.employee.id, "name": r.employee.name,
             "amount": round(sum(float(getattr(x, field) or 0) for x in r.records), 2)} for r in split(rows)[1]]


def _must_be_complete(rows: list, file: str) -> None:
    """48 A3: the file for the portal is never made with people missing from it."""
    left = _left_out(rows, file)
    if left:
        what = MISSING[file][0]
        names = ", ".join(x["name"] for x in left[:10]) + (f" and {len(left) - 10} more" if len(left) > 10 else "")
        raise AppError(409, f"This file can't be made yet: {len(left)} "
                            f"{'person has' if len(left) == 1 else 'people have'} no {what}: {names}. Add the {what} on "
                            "their employee page. Until then you can download a draft report.", code="missing_numbers")


def _not_empty(rows: list, in_file: list, year: int, month: int, nobody: str) -> None:
    """A file to submit is never empty: it would look like a filed month."""
    if not in_file:
        when = f"{calendar.month_name[month]} {year}"
        raise AppError(409, f"{nobody} in {when}, so there is no file to make." if rows else
                       f"No final payroll for {when} yet. Finalise it on Payroll, then download the file.",
                       code="nothing_to_file")


def _tag(entity_id: Optional[int]) -> str:
    return f"_{entity_id}" if entity_id else ""


def _suffix(rows: list) -> str:
    ent = rows[0].entity if rows else None
    return f"_{ent.id}" if ent is not None else ""


class DraftReportIn(BaseModel):
    file: Literal["pf_ecr", "esic"]
    year: int = Field(ge=2000, le=2100)
    month: int = Field(ge=1, le=12)
    entity_id: Optional[int] = None
    reason: str = Field(..., max_length=300)

    @field_validator("reason")
    @classmethod
    def said(cls, v):
        v = " ".join(v.split())
        if len(v) < 10:
            raise ValueError("Say why the numbers are missing (10 letters or more)")
        return v


@router.post("/draft-report")
def draft_report(payload: DraftReportIn, request: Request, db: Session = Depends(get_db),
                 current_user: Employee = Depends(require_pay_hr)):
    """48 A3: a draft report of the month, with the people who have no UAN / IP number; not for the portal."""
    rows = _one_company(db, payload.year, payload.month, payload.entity_id, "draft report")
    left = _left_out(rows, payload.file)
    if not left:
        raise HTTPException(409, "Nobody is missing a number: download the file itself")
    statutory_files.keep_exceptions(db, payload.file, payload.year, payload.month, left, payload.reason, current_user.id)
    pdf = statutory_files.draft_pdf(rows, payload.file, payload.year, payload.month, left, payload.reason,
                                    current_user.name)
    log_action(db, "statutory_draft_downloaded", current_user.id,
               {"file": payload.file, "year": payload.year, "month": payload.month, "entity_id": payload.entity_id,
                "reason": payload.reason, "missing": left}, request=request, resource_type="compliance")
    return Response(pdf, media_type="application/pdf", headers={
        "Content-Disposition": f'attachment; filename="DRAFT_{payload.file.upper()}_{payload.year}_{payload.month:02d}.pdf"'})


@router.get("/exceptions")
def list_exceptions(year: Optional[int] = None, month: Optional[int] = None, open_only: bool = False,
                    db: Session = Depends(get_db), _: Employee = Depends(require_pay_hr)):
    """48 A3: who was missing from a PF / ESIC month, why, who said so and whether the number was added since."""
    return statutory_files.exceptions(db, year, month, open_only)


@router.get("/pf-ecr.txt")
def pf_ecr(year: int, month: int, request: Request, entity_id: Optional[int] = None, db: Session = Depends(get_db),
           current_user: Employee = Depends(require_pay_hr)):
    _month(year, month)
    rows = _one_company(db, year, month, entity_id, "PF ECR")
    _must_be_complete(rows, "pf_ecr")
    _not_empty(rows, statutory_files.pf_rows(rows)[0], year, month, "Nobody has PF")
    text = statutory_files.pf_ecr(rows)
    log_action(db, "statutory_file_downloaded", current_user.id,
               {"file": "pf_ecr", "year": year, "month": month, "entity_id": entity_id},
               request=request, resource_type="compliance")
    return Response(text, media_type="text/plain",
                    headers={"Content-Disposition": f'attachment; filename="PF_ECR_{year}_{month:02d}{_suffix(rows)}.txt"'})


@router.get("/esic.xlsx")
def esic_file(year: int, month: int, request: Request, entity_id: Optional[int] = None, db: Session = Depends(get_db),
              current_user: Employee = Depends(require_pay_hr)):
    _month(year, month)
    rows = _one_company(db, year, month, entity_id, "ESIC return")
    _must_be_complete(rows, "esic")
    _not_empty(rows, statutory_files.esi_rows(rows)[0], year, month, "Nobody has ESI")
    headers, data = statutory_files.esic_sheet(rows)
    book = excel.Book()
    book.sheet("ESIC", headers, data)
    log_action(db, "statutory_file_downloaded", current_user.id,
               {"file": "esic", "year": year, "month": month, "entity_id": entity_id},
               request=request, resource_type="compliance")
    return _xlsx(book.bytes(), f"ESIC_{year}_{month:02d}{_suffix(rows)}.xlsx")


@router.get("/bank-file.csv")
def bank_file(_: Employee = Depends(require_pay_hr)):
    """Phase 7: the month's salaries are paid by an approved payment batch (Payroll -> Payouts)."""
    from app.services import payouts
    raise payouts.moved_to_batches()


@router.get("/cash-register.xlsx")
def cash_register(year: int, month: int, entity_id: Optional[int] = None, db: Session = Depends(get_db),
                  _: Employee = Depends(require_pay_hr)):
    _month(year, month)
    book = excel.Book()
    book.sheet("Cash register", statutory_files.CASH_HEADERS,
               statutory_files.cash_rows(statutory_files.month_rows(db, year, month, entity_id=entity_id)),
               note=f"Wages paid in cash, {calendar.month_name[month]} {year}")
    return _xlsx(book.bytes(), f"Cash_register_{year}_{month:02d}{_tag(entity_id)}.xlsx")


@router.get("/registers.xlsx")
def registers(year: int, month: int, request: Request, entity_id: Optional[int] = None, db: Session = Depends(get_db),
              current_user: Employee = Depends(require_pay_hr)):
    _month(year, month)
    data = statutory_files.registers(db, year, month, entity_id)
    log_action(db, "statutory_file_downloaded", current_user.id, {"file": "registers", "year": year, "month": month},
               request=request, resource_type="compliance")
    return _xlsx(data, f"Registers_{year}_{month:02d}{_tag(entity_id)}.xlsx")


# ─────────────────────────────────────────────────────────────── factory limits

@router.get("/factory-limits")
def factory_limits(year: int, month: int, db: Session = Depends(get_db), _: Employee = Depends(require_admin)):
    """Factory staff this month: Factories Act limits broken, and overtime worked without approval."""
    _month(year, month)
    first, last = date(year, month, 1), date(year, month, calendar.monthrange(year, month)[1])
    out = []
    for e in db.query(Employee).filter(Employee.is_active == True).order_by(Employee.name):  # noqa: E712
        ent = org_scope.entity_of(db, e)
        if not india_compliance.factory_for(db, e, ent):
            continue
        rules = india_compliance.rules_of(ent)
        today = location_service.now_in(location_service.timezone_for(db, e)).date()
        end = min(last, today)
        if end < first:
            continue
        breaches = india_compliance.factory_breaches(db, e.id, first, end, rules)
        unapproved = []
        if rules.get("ot_requires_approval"):
            ok = india_compliance.approved_ot_hours(db, e.id, first, end)
            for log in db.query(AttendanceLog).filter(AttendanceLog.employee_id == e.id, AttendanceLog.date >= first,
                                                      AttendanceLog.date <= end, AttendanceLog.overtime_minutes > 0):
                extra = (log.overtime_minutes or 0) / 60 - ok.get(log.date, 0.0)
                if extra > 0.004:
                    unapproved.append({"date": log.date.isoformat(), "hours": round(extra, 2)})
        if breaches or unapproved:
            out.append({"employee_id": e.id, "name": e.name, "entity": ent.name,
                        "breaches": [{**b, "date": b["date"].isoformat()} for b in breaches],
                        "unapproved_ot": sorted(unapproved, key=lambda u: u["date"])})
    return {"year": year, "month": month, "rows": out}


# ─────────────────────────────────────────────────────────────── bonus

TRAINEE_TYPES = ("intern", "apprentice", "trainee")     # not employees under the Payment of Bonus Act s. 2(13)


def _bonus_rows(db: Session, fy: int) -> list[dict]:
    months = [(fy, m) for m in range(4, 13)] + [(fy + 1, m) for m in range(1, 4)]
    recs = (db.query(PayrollRecord).options(joinedload(PayrollRecord.employee))
            .filter(PayrollRecord.status == "final", PayrollRecord.run_kind == "regular")
            .filter(((PayrollRecord.year == fy) & (PayrollRecord.month >= 4))
                    | ((PayrollRecord.year == fy + 1) & (PayrollRecord.month <= 3))).all())
    by_emp: dict[int, list[PayrollRecord]] = {}
    for r in recs:
        if r.employee is not None and not r.is_contractor:
            by_emp.setdefault(r.employee_id, []).append(r)
    out = []
    for emp_id, rs in by_emp.items():
        emp = rs[0].employee
        ent = org_scope.entity_of(db, emp)
        if not india_compliance.is_indian(ent):
            continue
        rules = india_compliance.rules_of(ent)
        from app.services import salary_structure   # 26 D: Bonus Act salary = Basic + DA
        basis = emp.pay_basis or "monthly"
        monthly = salary_structure.wages_monthly(db, emp) if basis == "monthly" else \
            float(emp.monthly_salary or 0) if basis == "stipend" else float(emp.pay_rate or 0) * 26
        trainee = basis in ("stipend", "unpaid") or (emp.employment_type or "") in TRAINEE_TYPES
        mw =india_compliance.minimum_wage_check(db, emp, date(fy + 1, 3, 31))
        ceiling = max(float(rules["bonus_wage_ceiling"]),
                      (mw.amount if mw and mw.basis == "a month" else (mw.amount * 26 if mw else 0)))
        days = sum(float(r.paid_days or 0) for r in rs)
        limit = float(rules["bonus_eligible_upto"])
        wages, counted = 0.0, 0
        for r in rs:
            # a daily / hourly worker's month is its 26 working days (weekly offs are unpaid, not absence)
            if basis in ("daily", "hourly"):
                share = min(1.0, float(r.paid_days or 0) / 26)
            else:
                share = (float(r.paid_days or 0) / r.days_in_month) if r.days_in_month else 1.0
            earned = salary_structure.record_wages(r)
            if share > 0 and earned / share > limit + 0.004:       # that month's salary was over the limit
                continue
            counted += 1
            wages += min(earned, ceiling * share)
        eligible = not trainee and counted > 0 and days >= 30
        pct = float(rules["bonus_percent"])
        bonus = round(max(wages * pct / 100, 100.0), 2) if eligible and wages > 0 else 0.0
        why = ("" if eligible else
               "apprentice / trainee: not an employee under the Bonus Act" if trainee else
               f"salary over {limit:,.0f} a month" if not counted else "worked under 30 days in the year")
        out.append({"employee_id": emp_id, "name": emp.name, "months": len(rs), "paid_days": round(days, 2),
                    "monthly_salary": monthly, "bonus_wages": round(wages, 2), "percent": pct, "eligible": eligible,
                    "bonus": bonus, "why_not": why, "currency": ent.currency if ent else "INR"})
    out.sort(key=lambda r: r["name"].lower())
    return out, months


@router.get("/bonus")
def bonus(fy: int = Query(..., ge=2000, le=2100), db: Session = Depends(get_db), _: Employee = Depends(require_pay_hr)):
    rows, _months = _bonus_rows(db, fy)
    return {"fy": fy, "label": f"April {fy} – March {fy + 1}", "rows": rows,
            "total": round(sum(r["bonus"] for r in rows), 2)}


@router.get("/bonus.xlsx")
def bonus_xlsx(fy: int = Query(..., ge=2000, le=2100), db: Session = Depends(get_db),
               _: Employee = Depends(require_pay_hr)):
    rows, _months = _bonus_rows(db, fy)
    book = excel.Book()
    book.sheet("Bonus", ["Emp ID", "Name", "Months", "Paid days", "Monthly salary", "Bonus wages", "Percent",
                         "Eligible", "Bonus", "Why not"],
               [[r["employee_id"], r["name"], r["months"], r["paid_days"], r["monthly_salary"], r["bonus_wages"],
                 r["percent"], "Yes" if r["eligible"] else "No", r["bonus"], r["why_not"]] for r in rows],
               note=f"Statutory bonus (Payment of Bonus Act), April {fy} – March {fy + 1}, from computed payroll")
    return _xlsx(book.bytes(), f"Bonus_FY{fy}-{str(fy + 1)[-2:]}.xlsx")


# ─────────────────────────────────────────────────────────────── contractor challans

def _challan_dir() -> str:
    from app.routers.employees import EMPLOYEE_DOCS_DIR
    d = os.path.join(EMPLOYEE_DOCS_DIR, "_challans")
    os.makedirs(d, exist_ok=True)
    return d


def _challan_view(c: ContractorChallan) -> dict:
    return {"id": c.id, "agency_id": c.agency_id, "year": c.year, "month": c.month, "kind": c.kind,
            "challan_no": c.challan_no, "amount": c.amount, "paid_on": c.paid_on.isoformat() if c.paid_on else None,
            "file_name": c.file_name, "has_file": bool(c.file_path),
            "uploaded_at": c.created_at.isoformat() if c.created_at else None}


def _contractor_seen(db: Session, agency_id: int) -> bool:
    """48: a contractor of this HR's sites, or one with nobody placed anywhere yet."""
    from app.models.contract_labour import ContractWorkOrder
    from app.services import org_scope
    if org_scope.current(db) is None:
        return True
    staff, orders = (db.query(Employee.id).filter(Employee.agency_id == agency_id),
                     db.query(ContractWorkOrder.id).filter(ContractWorkOrder.agency_id == agency_id))
    if staff.first() or orders.first():
        return True
    return not any(q.execution_options(skip_scope=True).first() for q in (staff, orders))


@router.get("/challans")
def list_challans(year: int, month: int, db: Session = Depends(get_db), _: Employee = Depends(require_admin)):
    """Each active agency with staff: its PF and ESI challans for the month, what is missing, its licence."""
    _month(year, month)
    staff = dict(db.query(Employee.agency_id, func.count(Employee.id))
                 .filter(Employee.agency_id.isnot(None), Employee.is_active == True)  # noqa: E712
                 .group_by(Employee.agency_id).all())
    month_end = date(year, month, calendar.monthrange(year, month)[1])
    out = []
    for a in db.query(Agency).filter(Agency.is_active == True).order_by(Agency.name):  # noqa: E712
        if not _contractor_seen(db, a.id):
            continue
        ch = {c.kind: c for c in db.query(ContractorChallan).filter(ContractorChallan.agency_id == a.id,
                                                                   ContractorChallan.year == year,
                                                                   ContractorChallan.month == month)}
        licence = ("missing" if not a.licence_no else
                   "expired" if a.licence_expiry and a.licence_expiry < month_end else "ok")
        out.append({"agency_id": a.id, "agency": a.name, "staff": staff.get(a.id, 0),
                    "licence_no": a.licence_no, "licence_expiry": a.licence_expiry.isoformat() if a.licence_expiry else None,
                    "licence": licence, "pf": _challan_view(ch["pf"]) if "pf" in ch else None,
                    "esi": _challan_view(ch["esi"]) if "esi" in ch else None,
                    "missing": [k for k in ("pf", "esi") if k not in ch] if staff.get(a.id) else []})
    return {"year": year, "month": month, "rows": out}


@router.post("/challans", status_code=201)
async def upload_challan(request: Request, agency_id: int = Form(...), year: int = Form(...), month: int = Form(...),
                         kind: Literal["pf", "esi"] = Form(...), challan_no: Optional[str] = Form(None),
                         amount: Optional[float] = Form(None), paid_on: Optional[date] = Form(None),
                         file: UploadFile = File(...), db: Session = Depends(get_db),
                         current_user: Employee = Depends(require_admin)):
    _month(year, month)
    a = db.get(Agency, agency_id)
    if a is None or not _contractor_seen(db, agency_id):
        raise HTTPException(404, "Agency not found")
    from app.routers.employees import ALLOWED_EXT, MAX_SIZE_BYTES
    ext = os.path.splitext(file.filename or "")[1].lower()
    if ext not in ALLOWED_EXT:
        raise HTTPException(400, "Upload the challan as PDF, JPG or PNG")
    data = await file.read(MAX_SIZE_BYTES + 1)
    if len(data) > MAX_SIZE_BYTES:
        raise HTTPException(400, "File size must be under 5 MB")
    from app.routers.dues import file_kind
    if file_kind(data) is None:                               # by content, not the name
        raise HTTPException(400, "Upload the challan as PDF, JPG or PNG")
    if amount is not None and (not math.isfinite(amount) or amount < 0 or amount > 10_000_000_000):
        raise HTTPException(400, "The amount: 0 to 10,00,00,00,000")
    path = os.path.join(_challan_dir(), f"{agency_id}_{year}{month:02d}_{kind}_{datetime.utcnow():%Y%m%d%H%M%S}{ext}")
    from app.services import filestore            # 28 O: encrypted at rest
    filestore.write(path, data)
    c = (db.query(ContractorChallan).filter(ContractorChallan.agency_id == agency_id, ContractorChallan.year == year,
                                            ContractorChallan.month == month, ContractorChallan.kind == kind).first())
    if c is None:
        c = ContractorChallan(agency_id=agency_id, year=year, month=month, kind=kind)
        db.add(c)
    elif c.file_path and os.path.exists(c.file_path):
        os.remove(c.file_path)
    c.challan_no = (challan_no or "").strip() or None
    c.amount, c.paid_on = amount, paid_on
    c.file_name, c.file_path, c.uploaded_by = (file.filename or f"challan{ext}")[:200], path, current_user.id
    c.created_at = datetime.utcnow()
    db.commit()
    db.refresh(c)
    log_action(db, "contractor_challan_uploaded", current_user.id,
               {"agency": a.name, "year": year, "month": month, "kind": kind, "challan_no": c.challan_no},
               request=request, resource_type="contractor_challan", resource_id=c.id)
    return _challan_view(c)


@router.get("/challans/{challan_id}/file")
def challan_file(challan_id: int, db: Session = Depends(get_db), _: Employee = Depends(require_admin)):
    c = db.get(ContractorChallan, challan_id)
    if c is None or not _contractor_seen(db, c.agency_id) or not c.file_path or not os.path.exists(c.file_path):
        raise HTTPException(404, "Challan file not found")
    return filestore.send(c.file_path, filename=c.file_name or os.path.basename(c.file_path))


@router.delete("/challans/{challan_id}", status_code=204)
def delete_challan(challan_id: int, request: Request, db: Session = Depends(get_db),
                   current_user: Employee = Depends(require_admin)):
    c = db.get(ContractorChallan, challan_id)
    if c is None or not _contractor_seen(db, c.agency_id):
        raise HTTPException(404, "Challan not found")
    if c.file_path and os.path.exists(c.file_path):
        os.remove(c.file_path)
    view = _challan_view(c)
    db.delete(c)
    db.commit()
    log_action(db, "contractor_challan_deleted", current_user.id, view, request=request,
               resource_type="contractor_challan", resource_id=challan_id)
    return Response(status_code=204)


# ─────────────────────────────────────────────────────────────── loans and deductions

class LoanIn(BaseModel):
    employee_id: int
    kind: Literal["advance", "loan"] = "advance"
    amount: float = Field(gt=0, le=100_000_000, allow_inf_nan=False)
    instalment: float = Field(gt=0, le=100_000_000, allow_inf_nan=False)
    start_year: int = Field(ge=2000, le=2100)
    start_month: int = Field(ge=1, le=12)
    reason: Optional[str] = Field(None, max_length=300)

    @model_validator(mode="after")
    def fits(self):
        if self.instalment > self.amount:
            raise ValueError("The monthly instalment can't be more than the amount")
        return self


def _loan_view(l: EmployeeLoan) -> dict:
    recovered = round(sum(r.amount for r in l.recoveries), 2)
    return {"id": l.id, "employee_id": l.employee_id, "employee_name": l.employee.name if l.employee else None,
            "kind": l.kind, "amount": l.amount, "instalment": l.instalment, "start_year": l.start_year,
            "start_month": l.start_month, "status": l.status, "reason": l.reason, "recovered": recovered,
            "balance": round(l.amount - recovered, 2),
            "recoveries": [{"year": r.year, "month": r.month, "amount": r.amount, "source": r.source}
                           for r in l.recoveries]}


@router.get("/loans")
def list_loans(employee_id: Optional[int] = None, status: Optional[Literal["active", "closed", "cancelled"]] = None,
               db: Session = Depends(get_db), _: Employee = Depends(require_pay_hr)):
    q = db.query(EmployeeLoan).options(joinedload(EmployeeLoan.employee))
    if employee_id:
        q = q.filter(EmployeeLoan.employee_id == employee_id)
    if status:
        q = q.filter(EmployeeLoan.status == status)
    return [_loan_view(l) for l in q.order_by(EmployeeLoan.created_at.desc()).limit(500)]


@router.post("/loans", status_code=201)
def add_loan(payload: LoanIn, request: Request, db: Session = Depends(get_db),
             current_user: Employee = Depends(require_pay_hr)):
    emp = db.get(Employee, payload.employee_id)
    if emp is None:
        raise HTTPException(404, "Employee not found")
    from app.services import probation                      # Phase 12: the policy may allow loans only once confirmed
    if probation.blocks_loans(db, emp):
        raise HTTPException(409, f"{emp.name} is on probation until {emp.probation_end:%d %b %Y}: "
                                 "the probation policy allows loans only after confirmation")
    l = EmployeeLoan(**payload.model_dump(), status="active", created_by=current_user.id)
    l.reason = (l.reason or "").strip() or None
    db.add(l)
    db.commit()
    db.refresh(l)
    log_action(db, "loan_added", current_user.id,
               {"employee_id": emp.id, "kind": l.kind, "amount": l.amount, "instalment": l.instalment,
                "from": f"{l.start_year}-{l.start_month:02d}"}, request=request, resource_type="loan", resource_id=l.id)
    return _loan_view(l)


@router.post("/loans/{loan_id}/cancel")
def cancel_loan(loan_id: int, request: Request, db: Session = Depends(get_db),
                current_user: Employee = Depends(require_pay_hr)):
    l = db.get(EmployeeLoan, loan_id)
    if l is None:
        raise HTTPException(404, "Loan not found")
    if l.status != "active":
        raise HTTPException(400, f"This {l.kind} is already {l.status}")
    l.status = "cancelled"          # no more instalments; what was recovered stays recorded
    db.commit()
    log_action(db, "loan_cancelled", current_user.id, {"employee_id": l.employee_id, "balance": india_compliance.loan_balance(l)},
               request=request, resource_type="loan", resource_id=l.id)
    return _loan_view(l)


class DeductionIn(BaseModel):
    employee_id: int
    year: int = Field(ge=2000, le=2100)
    month: int = Field(ge=1, le=12)
    kind: Literal["canteen", "uniform", "fine", "damage", "other", "shortage"]
    amount: float = Field(gt=0, le=10_000_000, allow_inf_nan=False)
    note: Optional[str] = Field(None, max_length=300)

    @model_validator(mode="after")
    def fine_reason(self):
        if self.kind in ("fine", "damage") and not (self.note or "").strip():
            raise ValueError("Say what the fine or damage is for (the register shows it)")
        return self


def _ded_view(d: PayDeduction) -> dict:
    return {"id": d.id, "employee_id": d.employee_id, "employee_name": d.employee.name if d.employee else None,
            "year": d.year, "month": d.month, "kind": d.kind, "amount": d.amount, "note": d.note,
            "source": getattr(d, "source", None) or "screen"}


@router.get("/deductions")
def list_deductions(year: int, month: int, employee_id: Optional[int] = None, db: Session = Depends(get_db),
                    _: Employee = Depends(require_pay_hr)):
    _month(year, month)
    q = (db.query(PayDeduction).options(joinedload(PayDeduction.employee))
         .filter(PayDeduction.year == year, PayDeduction.month == month))
    if employee_id:
        q = q.filter(PayDeduction.employee_id == employee_id)
    return [_ded_view(d) for d in q.order_by(PayDeduction.id)]


@router.post("/deductions", status_code=201)
def add_deduction(payload: DeductionIn, request: Request, db: Session = Depends(get_db),
                  current_user: Employee = Depends(require_pay_hr)):
    emp = db.get(Employee, payload.employee_id)
    if emp is None:
        raise HTTPException(404, "Employee not found")
    from app.services import monthly_inputs                       # 26 G: a final month is locked
    monthly_inputs.refuse_final(db, emp, payload.year, payload.month)
    d = PayDeduction(**payload.model_dump(), created_by=current_user.id, source="screen")
    d.note = (d.note or "").strip() or None
    db.add(d)
    db.commit()
    db.refresh(d)
    log_action(db, "pay_deduction_added", current_user.id, _ded_view(d), request=request,
               resource_type="pay_deduction", resource_id=d.id)
    return _ded_view(d)


@router.delete("/deductions/{deduction_id}", status_code=204)
def delete_deduction(deduction_id: int, request: Request, db: Session = Depends(get_db),
                     current_user: Employee = Depends(require_pay_hr)):
    d = db.get(PayDeduction, deduction_id)
    if d is None:
        raise HTTPException(404, "Deduction not found")
    from app.services import monthly_inputs                       # 26 G: a final month is locked
    monthly_inputs.refuse_final(db, d.employee, d.year, d.month)
    view = _ded_view(d)
    db.delete(d)
    db.commit()
    log_action(db, "pay_deduction_deleted", current_user.id, view, request=request,
               resource_type="pay_deduction", resource_id=deduction_id)
    return Response(status_code=204)


# ─────────────────────────────────────────────────────────────── full & final

class ExtraItem(BaseModel):
    label: str = Field(..., min_length=2, max_length=120)
    amount: float = Field(..., ge=-100_000_000, le=100_000_000, allow_inf_nan=False)


class SettlementIn(BaseModel):
    employee_id: int
    last_working_day: date
    reason: Literal["resignation", "termination", "retirement", "death", "end_of_contract", "other",
                    "redundancy"] = "resignation"
    notice_shortfall_days: float = Field(0, ge=0, le=180)
    notice_pay_days: Optional[int] = Field(None, ge=0, le=365)    # 69: paid in lieu of notice; §79: none = the law's
    redundancy_amount: Optional[float] = Field(None, ge=0, le=100_000_000, allow_inf_nan=False)   # 69: HR's figure
    redundancy_reason: Optional[str] = Field(None, max_length=300)
    extra_items: list[ExtraItem] = []
    notes: Optional[str] = Field(None, max_length=500)

    @model_validator(mode="after")
    def redundancy_why(self):
        if self.redundancy_amount is not None and len(" ".join((self.redundancy_reason or "").split())) < 5:
            raise ValueError("Say why the redundancy pay is changed (5 letters or more)")
        return self


def _day_rate(emp: Employee) -> float:
    return float(emp.monthly_salary or 0) / 30 if (emp.pay_basis or "monthly") == "monthly" else float(emp.pay_rate or 0)


def _settlement(db: Session, emp: Employee, p: SettlementIn) -> tuple[list[dict], list[str], str]:
    from app.services import jamaica_payroll
    ent = org_scope.entity_of(db, emp)
    rules = india_compliance.rules_of(ent)
    jm = jamaica_payroll.is_jamaica(ent)                    # §79: the ETRP Act's notice and redundancy pay
    currency = ent.currency if ent else "INR"
    lwd = p.last_working_day
    joined = india_compliance.to_date(emp.join_date)
    if joined and lwd < joined:
        raise HTTPException(422, [{"loc": ["body", "last_working_day"], "type": "value_error",
                                   "msg": f"Before they joined ({joined:%d %b %Y})"}])
    if lwd > date.today() + timedelta(days=366):
        raise HTTPException(422, [{"loc": ["body", "last_working_day"], "type": "value_error",
                                   "msg": "More than a year ahead: check the date"}])
    items, warnings = [], []

    paid = (db.query(PayrollRecord).filter(PayrollRecord.employee_id == emp.id, PayrollRecord.year == lwd.year,
                                           PayrollRecord.month == lwd.month, PayrollRecord.run_kind == "regular").first())
    if paid is not None:
        items.append({"code": "salary", "label": f"Salary for {lwd:%B %Y}", "amount": 0.0,
                      "detail": f"Already in payroll (net {currency} {paid.net_salary:,.2f}): paid with the month"})
    else:
        ahead = lwd > date.today()      # stage 7: the month isn't worked yet: work it out after the last day
        try:
            fields, w = payroll_service.calculate(db, emp, lwd.month, lwd.year)
            amount = round(float(fields["net_salary"]) + float(fields.get("loan_recovery") or 0), 2)
            items.append({"code": "salary", "label": f"Salary for {lwd:%B %Y} (to {lwd:%d %b})", "amount": amount,
                          "detail": f"{fields['paid_days']:g} paid day(s), after "
                                    + ("NIS / NHT / PAYE" if jm else "PF / ESI / tax")
                                    + (" (so far)" if ahead else ""), **({"pending": True} if ahead else {})})
            warnings.extend(x for x in w if "not over" not in x)
        except ValueError:
            items.append({"code": "salary", "label": f"Salary for {lwd:%B %Y}", "amount": 0.0,
                          "detail": "Not worked out yet: no attendance in that month so far" if ahead
                          else "No attendance in that month", **({"pending": True} if ahead else {})})
        if ahead:
            warnings.append(f"The last working day ({lwd:%d %b %Y}) is ahead: the salary for {lwd:%B} is worked out "
                            "from its attendance. Save this F&F again after that day, then approve it.")

    leave = india_compliance.leave_due(db, emp, lwd, rules)
    items.append({"code": "leave_encashment", "label": "Leave encashment", "amount": leave["amount"],
                  "detail": leave["detail"]})
    warnings.extend(leave["warnings"])
    if leave["over_days"]:                                  # 48 A4: HR decides; 0 until then
        items.append({"code": "leave_over", "label": "Leave taken beyond earned", "amount": 0.0, "pending_decision": True,
                      "days": leave["over_days"], "worth": leave["over_amount"],
                      "detail": f"{leave['over_days']:g} day(s), worth {leave['over_amount']:,.2f}: HR decides"})

    from app.services import gulf_payroll
    if india_compliance.is_indian(ent):
        from app.services import salary_structure   # 26 D: gratuity on Basic + DA
        basic = salary_structure.wages_monthly(db, emp, lwd) if (emp.pay_basis or "monthly") == "monthly" \
            else float(emp.pay_rate or 0) * 26
        g, gdetail = india_compliance.gratuity(basic, india_compliance.to_date(emp.join_date), lwd, p.reason, rules)
        items.append({"code": "gratuity", "label": "Gratuity", "amount": g, "detail": gdetail})
    elif gulf_payroll.is_gulf(ent):
        basic = gulf_payroll.basic_monthly(emp)
        join = india_compliance.to_date(emp.join_date)
        wage = basic + (gulf_payroll.allowances_on(db, emp.id, lwd).get("housing", 0.0)
                        if rules.get("eosb_includes_housing") else 0.0)
        if rules.get("eosb_formula") == "ksa":
            amount, detail = gulf_payroll.eosb_ksa(wage, join, lwd, p.reason, rules)
        elif rules.get("eosb_formula") == "tiers":                      # Phase 6 D
            amount, detail = gulf_payroll.eosb_tiers(wage, join, lwd, p.reason, rules,
                                                     national=gulf_payroll.is_national(emp, ent.country),
                                                     dp=gulf_payroll.money_dp(ent.currency))
        else:
            amount, detail = gulf_payroll.eosb_uae(basic, join, lwd, rules)
        items.append({"code": "eosb", "label": "End-of-service benefit", "amount": amount, "detail": detail})
        ticket, tdetail = gulf_payroll.air_ticket_accrued(db, emp.id, lwd)
        if ticket:
            items.append({"code": "air_ticket", "label": "Air ticket (accrued)", "amount": ticket, "detail": tdetail})
    elif not jm:                                            # §79: Jamaica has no gratuity or end-of-service
        warnings.append(f"{ent.name} is in {ent.country}: that country's end-of-service rules are not built "
                        "yet. Add it as an extra item for now.")

    from app.services import exits as exit_svc
    weekly, how = exit_svc.jm_weekly(emp, rules) if jm else (0.0, "")
    if p.notice_shortfall_days and jm:                      # §79: a week's wage over its 7 days
        items.append({"code": "notice", "label": "Notice period not served",
                      "amount": -round(weekly * p.notice_shortfall_days / 7, 2),
                      "detail": f"{p.notice_shortfall_days:g} day(s) × {weekly:,.2f} a week / 7 ({how})"})
    elif p.notice_shortfall_days:
        per_day = _day_rate(emp)
        items.append({"code": "notice", "label": "Notice period not served", "amount": -round(per_day * p.notice_shortfall_days, 2),
                      "detail": f"{p.notice_shortfall_days:g} day(s) × {per_day:,.2f}"})
    law_days, law_weeks, years = exit_svc.law_notice(db, emp, lwd, p.reason) if jm else (0, 0.0, 0.0)
    notice_days = law_days if p.notice_pay_days is None else p.notice_pay_days
    if notice_days and jm:                                  # §79: the ETRP Act's notice by service, in weeks
        detail = (f"{law_weeks:g} weeks' notice for {years:.1f} years' service (ETRP Act)" if p.notice_pay_days is None
                  else f"{notice_days} day(s) = {notice_days / 7:.4g} week(s)") + f" × {weekly:,.2f} a week ({how})"
        items.append({"code": "notice_pay", "label": "Notice pay in lieu", "amount": round(weekly * notice_days / 7, 2),
                      "detail": detail})
    elif notice_days:                                       # 69: the company ends it without the notice
        per_day = _day_rate(emp)
        items.append({"code": "notice_pay", "label": "Notice pay in lieu", "amount": round(per_day * notice_days, 2),
                      "detail": f"{notice_days} day(s) × {per_day:,.2f}"})
    if 0 < (p.notice_pay_days or 0) < law_days:
        warnings.append(f"The ETRP Act's notice for {years:.1f} years' service is {law_weeks:g} weeks "
                        f"({law_days} days): notice pay in lieu covers {p.notice_pay_days} days.")
    if p.reason == "redundancy":                            # 69: India's retrenchment compensation; HR may change it
        worked, wdetail = (0.0, "No separate redundancy pay here: the end-of-service benefit covers it")
        if india_compliance.is_indian(ent):
            from app.services import salary_structure
            basic = salary_structure.wages_monthly(db, emp, lwd) if (emp.pay_basis or "monthly") == "monthly" \
                else float(emp.pay_rate or 0) * 26
            worked, wdetail = india_compliance.retrenchment(basic, india_compliance.to_date(emp.join_date), lwd)
        elif jm:                                            # §79: the ETRP Act's schedule after 104 weeks' service
            worked, wdetail = jamaica_payroll.redundancy(rules, weekly, joined, lwd)
            wdetail = f"ETRP Act: {wdetail} (a week's wage: {how})"
        if p.redundancy_amount is not None:
            why = " ".join((p.redundancy_reason or "").split())[:200]
            items.append({"code": "redundancy", "label": "Redundancy pay", "amount": round(p.redundancy_amount, 2),
                          "detail": f"Changed by HR: {why} (worked out {worked:,.2f})", "changed": True})
        elif worked or jm or india_compliance.is_indian(ent):
            items.append({"code": "redundancy", "label": "Redundancy pay", "amount": worked, "detail": wdetail})
        else:
            warnings.append(wdetail + ". Add redundancy pay with its reason if the contract gives one.")

    for loan in db.query(EmployeeLoan).filter(EmployeeLoan.employee_id == emp.id, EmployeeLoan.status == "active"):
        bal = india_compliance.loan_balance(loan)
        if bal > 0.004 and p.reason == "death":             # 69: never recovered by itself: HR decides
            items.append({"code": f"loan:{loan.id}", "label": f"{loan.kind.title()} balance (#{loan.id})", "amount": 0.0,
                          "pending_decision": True, "worth": round(bal, 2),
                          "detail": f"{bal:,.2f} open: HR decides to recover it or waive it"})
        elif bal > 0.004:
            items.append({"code": f"loan:{loan.id}", "label": f"{loan.kind.title()} balance (#{loan.id})",
                          "amount": -bal, "detail": f"{loan.amount:,.2f} given, {loan.amount - bal:,.2f} recovered"})
    # Phase 14 A: approved expense claims not paid with a salary yet, and a travel advance still open
    from app.services import assets, expenses
    items.extend(expenses.settlement_items(db, emp.id))
    items.extend(assets.settlement_items(db, emp.id))     # Phase 14 C: assets not returned, at book value
    from app.services import benefits                      # 28 M: premium recovered at once, refunded
    items.extend(benefits.settlement_items(db, emp.id, p.last_working_day))
    for x in p.extra_items:
        items.append({"code": "extra", "label": x.label.strip(), "amount": round(x.amount, 2), "detail": "Added by HR"})
    return items, warnings, currency


def _total(items: list[dict]) -> float:
    bad = [i["label"] for i in items if not math.isfinite(float(i.get("amount") or 0)) or abs(float(i.get("amount") or 0)) > 1e10]
    total = round(sum(float(i.get("amount") or 0) for i in items), 2)
    if bad or not math.isfinite(total):
        raise HTTPException(422, f"Out of range: {', '.join(bad[:3]) or 'the total'}. Check the loans, items and pay set-up")
    return total


def _settlement_view(s: FinalSettlement, warnings: list | None = None) -> dict:
    return {"id": s.id, "employee_id": s.employee_id, "employee_name": s.employee.name if s.employee else None,
            "last_working_day": s.last_working_day.isoformat(), "reason": s.reason, "items": s.items,
            "total": s.total, "currency": s.currency, "status": s.status, "notes": s.notes,
            "leave_decision": s.leave_decision, "payee": s.payee,
            "created_at": s.created_at.isoformat() if s.created_at else None,
            "approved_at": s.approved_at.isoformat() if s.approved_at else None, "warnings": warnings or []}


def _leaver(db: Session, employee_id: int, user: Employee) -> Employee:
    emp = db.get(Employee, employee_id)
    if emp is None:
        raise HTTPException(404, "Employee not found")
    if exit_extras.latest_exit_hidden(db, user, emp.id):        # §78 C: only the HR named on the exit make its F&F
        raise HTTPException(403, "You can't make this person's full & final. Another HR person has to make it.")
    return emp


def _settlement_or_404(db: Session, settlement_id: int, user: Employee) -> FinalSettlement:
    s = db.get(FinalSettlement, settlement_id)
    if s is None or s.id in exit_extras.hidden_settlements(db, user):      # §78 C: of an exit restricted to other HR
        raise HTTPException(404, "Settlement not found")
    return s


@router.post("/settlements/preview")
def preview_settlement(payload: SettlementIn, db: Session = Depends(get_db),
                       current_user: Employee = Depends(require_pay_hr)):
    emp = _leaver(db, payload.employee_id, current_user)
    items, warnings, currency = _settlement(db, emp, payload)
    return {"employee_id": emp.id, "employee_name": emp.name, "items": items, "warnings": warnings,
            "currency": currency, "total": _total(items)}


@router.post("/settlements", status_code=201)
def save_settlement(payload: SettlementIn, request: Request, db: Session = Depends(get_db),
                    current_user: Employee = Depends(require_pay_hr)):
    emp = _leaver(db, payload.employee_id, current_user)
    theirs = db.query(FinalSettlement).filter(
        FinalSettlement.employee_id == emp.id,
        FinalSettlement.id.notin_(exit_extras.hidden_settlements(db, current_user)))     # an older, restricted exit's
    if theirs.filter(FinalSettlement.status == "approved").first():
        raise HTTPException(409, f"{emp.name}'s full & final is already approved")
    items, warnings, currency = _settlement(db, emp, payload)
    total = _total(items)
    s = theirs.filter(FinalSettlement.status == "draft").first()
    if s is None:
        s = FinalSettlement(employee_id=emp.id, created_by=current_user.id, status="draft")
        db.add(s)
    s.last_working_day, s.reason, s.currency = payload.last_working_day, payload.reason, currency
    _keep_decision(s, items)
    s.total = _total(s.items) if s.leave_decision else total
    s.notes = (payload.notes or "").strip() or None
    db.commit()
    db.refresh(s)
    log_action(db, "settlement_saved", current_user.id, {"employee_id": emp.id, "total": s.total,
                                                         "last_working_day": s.last_working_day.isoformat()},
               request=request, resource_type="final_settlement", resource_id=s.id)
    return _settlement_view(s, warnings)


LEAVE_CHOICES = {"recover": "Recovered from this F&F", "advance": "Approved advance leave: not recovered",
                 "waive": "Waived: not recovered"}


def _apply_decision(items: list[dict], d: dict) -> list[dict]:
    """The "leave taken beyond earned" line as HR decided it."""
    out = []
    for i in items:
        if i.get("code") == "leave_over":
            i = {**i, "amount": -round(float(i["worth"]), 2) if d["choice"] == "recover" else 0.0,
                 "detail": f"{i['days']:g} day(s), worth {float(i['worth']):,.2f}. {LEAVE_CHOICES[d['choice']]}: {d['reason']}"}
            i.pop("pending_decision", None)
        out.append(i)
    return out


def _keep_decision(s: FinalSettlement, items: list[dict]) -> None:
    """Saved again: HR's decision stays while the days and their worth are the same, else it is asked again."""
    line = next((i for i in items if i.get("code") == "leave_over"), None)
    d = s.leave_decision
    same = bool(line and d and d["days"] == line["days"] and abs(d["amount"] - line["worth"]) < 0.01)
    s.leave_decision = d if same else None
    s.items = _apply_decision(items, d) if same else items


class LeaveDecisionIn(BaseModel):
    choice: Literal["recover", "advance", "waive"]
    reason: str = Field(..., max_length=300)
    permitted: bool = False                      # recover: the law and their contract allow it

    @field_validator("reason")
    @classmethod
    def said(cls, v):
        v = " ".join(v.split())
        if len(v) < 5:
            raise ValueError("Say why (5 letters or more)")
        return v


@router.post("/settlements/{settlement_id}/leave-decision")
def decide_leave(settlement_id: int, payload: LeaveDecisionIn, request: Request, db: Session = Depends(get_db),
                 current_user: Employee = Depends(require_pay_hr)):
    """48 A4: what to do with leave taken beyond what was earned."""
    s = _settlement_or_404(db, settlement_id, current_user)
    if s.status != "draft":
        raise HTTPException(409, f"This settlement is already {s.status}")
    if s.employee_id == current_user.id:
        raise HTTPException(403, "You cannot decide on your own full & final")
    line = next((i for i in s.items or [] if i.get("code") == "leave_over"), None)
    if line is None:
        raise HTTPException(409, "No leave was taken beyond what was earned")
    if payload.choice == "recover" and not payload.permitted:
        raise HTTPException(422, [{"loc": ["body", "permitted"], "type": "value_error",
                                   "msg": "Confirm that the law and their contract allow this recovery"}])
    d = {"choice": payload.choice, "reason": payload.reason, "days": line["days"], "amount": line["worth"],
         "by": current_user.id, "by_name": current_user.name, "at": datetime.utcnow().isoformat(timespec="seconds")}
    s.items, s.leave_decision = _apply_decision(s.items, d), d
    s.total = _total(s.items)
    db.commit()
    db.refresh(s)
    log_action(db, "settlement_leave_decided", current_user.id, {"employee_id": s.employee_id, **d}, request=request,
               resource_type="final_settlement", resource_id=s.id)
    return _settlement_view(s)


class LoanDecisionIn(BaseModel):
    loan_id: int
    choice: Literal["recover", "waive"]
    reason: str = Field(..., max_length=300)

    @field_validator("reason")
    @classmethod
    def said(cls, v):
        v = " ".join(v.split())
        if len(v) < 5:
            raise ValueError("Say why (5 letters or more)")
        return v


@router.post("/settlements/{settlement_id}/loan-decision")
def decide_loan(settlement_id: int, payload: LoanDecisionIn, request: Request, db: Session = Depends(get_db),
                current_user: Employee = Depends(require_pay_hr)):
    """69: after a death an open loan is recovered from the F&F or waived, as HR decides."""
    s = _settlement_or_404(db, settlement_id, current_user)
    if s.status != "draft":
        raise HTTPException(409, f"This settlement is already {s.status}")
    code = f"loan:{payload.loan_id}"
    line = next((i for i in s.items or [] if i.get("code") == code and "worth" in i), None)
    if line is None:
        raise HTTPException(409, "That loan has no decision to make in this settlement")
    items = []
    for i in s.items or []:
        if i.get("code") == code:
            worth = float(i["worth"])
            i = {**i, "amount": -round(worth, 2) if payload.choice == "recover" else 0.0, "decision": payload.choice,
                 "detail": f"{worth:,.2f} open. {'Recovered' if payload.choice == 'recover' else 'Waived'}: {payload.reason}"}
            i.pop("pending_decision", None)
        items.append(i)
    s.items = items
    s.total = _total(items)
    db.commit()
    db.refresh(s)
    log_action(db, "settlement_loan_decided", current_user.id, {"employee_id": s.employee_id, "loan_id": payload.loan_id,
                                                               "choice": payload.choice, "reason": payload.reason},
               request=request, resource_type="final_settlement", resource_id=s.id)
    return _settlement_view(s)


@router.get("/settlements")
def list_settlements(db: Session = Depends(get_db), current_user: Employee = Depends(require_pay_hr)):
    rows = (db.query(FinalSettlement).options(joinedload(FinalSettlement.employee))
            .filter(FinalSettlement.id.notin_(exit_extras.hidden_settlements(db, current_user)))      # §78 C
            .order_by(FinalSettlement.created_at.desc()).limit(200).all())
    return [_settlement_view(s) for s in rows]


@router.post("/settlements/{settlement_id}/approve")
def approve_settlement(settlement_id: int, request: Request, db: Session = Depends(get_db),
                       current_user: Employee = Depends(require_pay_hr)):
    s = _settlement_or_404(db, settlement_id, current_user)
    if s.status != "draft":
        raise HTTPException(400, f"This settlement is already {s.status}")
    if s.employee_id == current_user.id:
        raise HTTPException(403, "You cannot approve your own full & final")
    if any(str(i.get("code", "")).startswith("loan:") and i.get("pending_decision") for i in s.items or []):
        raise AppError(409, "Decide on each open loan first: recover it or waive it.", code="loan_decision_needed")
    if any(i.get("pending") for i in s.items or []):          # approving now would drop the month's salary
        raise HTTPException(409, f"The salary for {s.last_working_day:%B %Y} isn't worked out yet. Save this F&F "
                                 f"again after the last working day ({s.last_working_day:%d %b %Y}), then approve it.")
    saved = next((i for i in s.items or [] if i.get("code") == "leave_encashment"), None)
    if saved is not None and s.employee is not None:         # 48 A4: leave taken (or the rule) changed since it was saved
        now = india_compliance.leave_due(db, s.employee, s.last_working_day,
                                         india_compliance.rules_of(org_scope.entity_of(db, s.employee)))
        line = next((i for i in s.items if i.get("code") == "leave_over"), None)
        if now["over_days"] != (line["days"] if line else 0):
            raise HTTPException(409, f"They have now taken {now['over_days']:g} day(s) of leave beyond what they earned. "
                                     "Save this F&F again, then decide on them.")
        if line and not s.leave_decision:
            raise AppError(409, f"{line['days']:g} day(s) of leave were taken beyond what was earned. Choose first: "
                                "recover them, treat them as approved advance leave, or waive them.",
                           code="leave_decision_needed")
        if abs(now["amount"] - float(saved.get("amount") or 0)) > 0.01:
            raise HTTPException(409, f"The leave encashment is now {now['amount']:,.2f} ({now['detail']}), not "
                                     f"{float(saved.get('amount') or 0):,.2f}. Save this F&F again, then approve it.")
    # The loan balances it recovers are recorded, and those loans close
    lwd = s.last_working_day
    for item in s.items or []:
        if str(item.get("code", "")).startswith("loan:"):
            loan = db.get(EmployeeLoan, int(item["code"].split(":")[1]))
            if loan is not None and loan.status == "active" and item.get("decision") == "waive":     # 69
                loan.status = "closed"
                loan.reason = f"{loan.reason or ''} (waived at F&F #{s.id})".strip()[:300]
            elif loan is not None and loan.status == "active":
                db.add(LoanRecovery(loan_id=loan.id, employee_id=loan.employee_id, year=lwd.year, month=lwd.month,
                                    amount=-float(item["amount"]), source="settlement"))
                loan.status = "closed"
    from app.services import assets, expenses
    expenses.settle_with_fnf(db, s.items or [])          # Phase 14 A: claims paid, advances settled
    assets.settle_with_fnf(db, s.items or [])            # Phase 14 C: unreturned assets written off as lost
    s.status, s.approved_by, s.approved_at = "approved", current_user.id, datetime.utcnow()
    if any(i.get("code") == "salary" for i in (s.items or [])):   # the month's salary is paid here, not twice
        db.query(PayrollRecord).filter(PayrollRecord.employee_id == s.employee_id, PayrollRecord.year == lwd.year,
                                       PayrollRecord.month == lwd.month, PayrollRecord.run_kind == "regular",
                                       PayrollRecord.status == "draft").delete(synchronize_session=False)
    db.commit()
    db.refresh(s)
    log_action(db, "settlement_approved", current_user.id, {"employee_id": s.employee_id, "total": s.total},
               request=request, resource_type="final_settlement", resource_id=s.id)
    from app.services import exit_playbooks                # 69: the final payments letter, from an exit
    exit_playbooks.final_letter(db, s, current_user)
    db.refresh(s)
    return _settlement_view(s)


@router.get("/settlements/{settlement_id}.xlsx")
def settlement_xlsx(settlement_id: int, db: Session = Depends(get_db),
                    current_user: Employee = Depends(require_pay_hr)):
    s = _settlement_or_404(db, settlement_id, current_user)
    book = excel.Book()
    name = s.employee.name if s.employee else f"Employee {s.employee_id}"
    rows = [[i["label"], i.get("detail") or "", i["amount"]] for i in s.items or []]
    rows.append(["Total", "", s.total])
    book.sheet("Full & final", ["Item", "How", f"Amount ({s.currency or 'INR'})"], rows,
               note=f"Full & final settlement: {name}, last working day {s.last_working_day:%d %b %Y}, "
                    f"{s.reason.replace('_', ' ')}, {s.status}")
    return _xlsx(book.bytes(), f"Full_and_final_{s.employee_id}.xlsx")
