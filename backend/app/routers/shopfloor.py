"""
The shop floor (Phase 7 D). Supervisors (managers, for their direct reports)
and HR; config (rates, lines, skills list, canteen) is HR's. Anyone may report
a safety incident.

  Piece rates   GET/POST /shopfloor/piece-rates, PUT /shopfloor/piece-rates/{id}
  Lines         GET/POST /shopfloor/lines, PUT /shopfloor/lines/{id}; GET /shopfloor/staffing?date&location_id
  Production    GET /shopfloor/production?date&line_id, PUT /shopfloor/production, GET /shopfloor/production/mine
  Skills        GET/POST /shopfloor/skills, GET /shopfloor/skills/matrix?line_id, PUT /shopfloor/skills/matrix,
                GET /shopfloor/skills/expiring
  Canteen       GET /shopfloor/canteen?date&meal, PUT /shopfloor/canteen, GET /shopfloor/canteen/month
  Safety        GET/POST /shopfloor/incidents, PUT /shopfloor/incidents/{id}, GET/POST /shopfloor/ppe,
                GET /shopfloor/safety
"""
from datetime import date, datetime
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func
from sqlalchemy.orm import Session, joinedload

from app.core.database import get_db
from app.core.dependencies import get_current_user, is_manager_of, require_admin, require_permission, team_member_ids
from app.core.permissions import TEAM_TIMESHEET_APPROVE
from app.models.employee import Employee
from app.models.shopfloor import (
    INCIDENT_LABELS,
    MEALS,
    SKILL_LEVELS,
    CanteenMeal,
    EmployeeSkill,
    PieceRate,
    PPEIssue,
    ProductionEntry,
    ProductionLine,
    SafetyIncident,
    Skill,
)
from app.schemas.employee import check_person_name, check_plain
from app.services import location_service, shopfloor, timesheet_service
from app.services.audit_service import log_action

router = APIRouter(prefix="/shopfloor", tags=["Shop floor"])
supervisor = require_permission(TEAM_TIMESHEET_APPROVE)
MAX_RATE = 1_000_000          # per piece; a typo like 1e9 is refused


def _bad(field: str, msg: str) -> HTTPException:
    return HTTPException(422, [{"loc": ["body", field], "msg": msg, "type": "value_error"}])


def _today(db: Session, user: Employee) -> date:
    return location_service.now_in(location_service.timezone_for(db, user)).date()


def _team(db: Session, user: Employee) -> set[int] | None:
    """Whose shop-floor records a user sees: None = everyone (HR), else their direct reports."""
    return None if user.role == "admin" else set(team_member_ids(user, db))


def _in_range(v):
    if v is not None and not (timesheet_service.MIN_DAY <= v <= timesheet_service.MAX_DAY):
        raise ValueError(timesheet_service.DAY_RANGE_TEXT)
    return v


YEAR = Query(..., ge=2000, le=2100)
MONTH = Query(..., ge=1, le=12)


def _may_manage(db: Session, user: Employee, employee_id: int) -> None:
    if user.role == "admin":
        return
    if not is_manager_of(user, employee_id, db):
        raise HTTPException(403, "Only their supervisor (manager) or HR can do this")


def _people(db: Session, user: Employee, line_id: int | None = None) -> list[Employee]:
    """The workers a supervisor sees: their direct reports (HR: everyone), on a line if given."""
    q = db.query(Employee).filter(Employee.is_active == True)  # noqa: E712
    if user.role != "admin":
        q = q.filter(Employee.reporting_manager_id == user.id)
    if line_id:
        q = q.filter(Employee.line_id == line_id)
    return q.order_by(Employee.name).all()


# ─────────────────────────────────────────────────────────────── piece rates

class RateIn(BaseModel):
    code: str = Field(..., min_length=1, max_length=30)
    name: str = Field(..., min_length=2, max_length=120)
    unit: str = Field("piece", max_length=20)
    rate: float = Field(ge=0, le=MAX_RATE)
    target_per_day: Optional[float] = Field(None, ge=0, le=1_000_000)
    incentive_rate: Optional[float] = Field(None, ge=0, le=MAX_RATE)

    @field_validator("name")
    @classmethod
    def _name(cls, v):
        return check_person_name(v)

    @field_validator("code", "unit")
    @classmethod
    def _plain(cls, v):
        v = check_plain((v or "").strip())
        if not v:
            raise ValueError("Cannot be empty")
        return v


class RateUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=2, max_length=120)
    unit: Optional[str] = Field(None, max_length=20)
    rate: Optional[float] = Field(None, ge=0, le=MAX_RATE)
    target_per_day: Optional[float] = Field(None, ge=0, le=1_000_000)
    incentive_rate: Optional[float] = Field(None, ge=0, le=MAX_RATE)
    is_active: Optional[bool] = None

    @field_validator("name")
    @classmethod
    def _name(cls, v):
        return check_person_name(v)

    @field_validator("unit")
    @classmethod
    def _plain(cls, v):
        return check_plain(v.strip()) if v is not None else v


def _rate_view(r: PieceRate) -> dict:
    return {"id": r.id, "code": r.code, "name": r.name, "unit": r.unit, "rate": r.rate,
            "target_per_day": r.target_per_day, "incentive_rate": r.incentive_rate, "is_active": r.is_active}


@router.get("/piece-rates")
def list_rates(db: Session = Depends(get_db), _: Employee = Depends(get_current_user)):
    return [_rate_view(r) for r in db.query(PieceRate).order_by(PieceRate.is_active.desc(), PieceRate.code)]


@router.post("/piece-rates", status_code=201)
def add_rate(payload: RateIn, request: Request, db: Session = Depends(get_db),
             current_user: Employee = Depends(require_admin)):
    if db.query(PieceRate).filter(func.lower(PieceRate.code) == payload.code.strip().lower()).first():
        raise HTTPException(409, f"Operation code {payload.code} already exists")
    r = PieceRate(**{**payload.model_dump(), "code": payload.code.strip().upper()})
    db.add(r)
    db.commit()
    db.refresh(r)
    log_action(db, "piece_rate_added", current_user.id, _rate_view(r), request=request, resource_type="piece_rate",
               resource_id=r.id)
    return _rate_view(r)


@router.put("/piece-rates/{rate_id}")
def update_rate(rate_id: int, payload: RateUpdate, request: Request, db: Session = Depends(get_db),
                current_user: Employee = Depends(require_admin)):
    r = db.get(PieceRate, rate_id)
    if r is None:
        raise HTTPException(404, "Operation not found")
    for k, v in payload.model_dump(exclude_unset=True).items():
        if v is not None or k in ("target_per_day", "incentive_rate"):     # those two may be cleared
            setattr(r, k, v)
    db.commit()
    log_action(db, "piece_rate_updated", current_user.id, _rate_view(r), request=request,
               resource_type="piece_rate", resource_id=r.id)
    return _rate_view(r)


# ─────────────────────────────────────────────────────────────── lines and staffing

class Requirement(BaseModel):
    skill_id: int
    min_level: int = Field(2, ge=1, le=4)
    count: int = Field(1, ge=1, le=200)


class LineIn(BaseModel):
    name: str = Field(..., min_length=2, max_length=100)
    location_id: Optional[int] = None
    headcount: int = Field(0, ge=0, le=1000)
    requirements: list[Requirement] = []

    @field_validator("name")
    @classmethod
    def _name(cls, v):
        return check_person_name(v)


class LineUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=2, max_length=100)

    @field_validator("name")
    @classmethod
    def _name(cls, v):
        return check_person_name(v)

    location_id: Optional[int] = None
    headcount: Optional[int] = Field(None, ge=0, le=1000)
    requirements: Optional[list[Requirement]] = None
    is_active: Optional[bool] = None


def _line_view(db: Session, l: ProductionLine) -> dict:
    return {"id": l.id, "name": l.name, "location_id": l.location_id, "location": l.location.name if l.location else None,
            "headcount": l.headcount, "requirements": l.requirements or [], "is_active": l.is_active,
            "members": db.query(Employee).filter(Employee.line_id == l.id, Employee.is_active == True).count()}  # noqa: E712


@router.get("/lines")
def list_lines(db: Session = Depends(get_db), _: Employee = Depends(supervisor)):
    return [_line_view(db, l) for l in db.query(ProductionLine).order_by(ProductionLine.is_active.desc(),
                                                                          ProductionLine.name)]


@router.post("/lines", status_code=201)
def add_line(payload: LineIn, request: Request, db: Session = Depends(get_db),
             current_user: Employee = Depends(require_admin)):
    l = ProductionLine(name=payload.name.strip(), location_id=payload.location_id, headcount=payload.headcount,
                       requirements=[r.model_dump() for r in payload.requirements])
    db.add(l)
    db.commit()
    db.refresh(l)
    log_action(db, "production_line_added", current_user.id, {"name": l.name}, request=request,
               resource_type="production_line", resource_id=l.id)
    return _line_view(db, l)


@router.put("/lines/{line_id}")
def update_line(line_id: int, payload: LineUpdate, request: Request, db: Session = Depends(get_db),
                current_user: Employee = Depends(require_admin)):
    l = db.get(ProductionLine, line_id)
    if l is None:
        raise HTTPException(404, "Line not found")
    data = payload.model_dump(exclude_unset=True)
    if "requirements" in data and data["requirements"] is not None:
        data["requirements"] = [dict(r) for r in data["requirements"]]
    for k, v in data.items():
        setattr(l, k, v)
    db.commit()
    log_action(db, "production_line_updated", current_user.id, {"name": l.name, **{k: str(v) for k, v in data.items()}},
               request=request, resource_type="production_line", resource_id=l.id)
    return _line_view(db, l)


@router.get("/staffing")
def staffing(day: Optional[date] = Query(None, alias="date"), location_id: Optional[int] = None,
             db: Session = Depends(get_db), current_user: Employee = Depends(supervisor)):
    timesheet_service.ensure_day_in_range(day, "date")
    day = day or _today(db, current_user)
    return {"date": day.isoformat(), "lines": shopfloor.staffing(db, day, location_id)}


# ─────────────────────────────────────────────────────────────── production

class EntryIn(BaseModel):
    employee_id: int
    piece_rate_id: int
    quantity: float = Field(ge=0, le=1_000_000)
    rejected: float = Field(0, ge=0, le=1_000_000)


class ProductionIn(BaseModel):
    date: date
    line_id: Optional[int] = None
    entries: list[EntryIn] = Field(min_length=1, max_length=2000)

    check_date = field_validator("date")(_in_range)


@router.get("/production")
def get_production(day: date = Query(..., alias="date"), line_id: Optional[int] = None,
                   db: Session = Depends(get_db), current_user: Employee = Depends(supervisor)):
    timesheet_service.ensure_day_in_range(day, "date")
    people = [p for p in _people(db, current_user, line_id) if p.id != current_user.id]     # nobody enters their own
    entries = (db.query(ProductionEntry).filter(ProductionEntry.date == day,
                                                ProductionEntry.employee_id.in_([p.id for p in people] or [-1])).all())
    return {"date": day.isoformat(), "rates": [_rate_view(r) for r in db.query(PieceRate).filter(PieceRate.is_active == True)  # noqa: E712
                                               .order_by(PieceRate.code)],
            "people": [{"id": p.id, "name": p.name, "line_id": p.line_id, "pay_basis": p.pay_basis} for p in people],
            "entries": [{"employee_id": e.employee_id, "piece_rate_id": e.piece_rate_id, "quantity": e.quantity,
                         "rejected": e.rejected} for e in entries]}


@router.put("/production")
def save_production(payload: ProductionIn, request: Request, db: Session = Depends(get_db),
                    current_user: Employee = Depends(supervisor)):
    """Set the day's pieces (an entry with 0 good and 0 rejected is removed). Checks run once for
    the whole grid: the people, their months, the operations and the day's rows are read in batches."""
    if payload.date > _today(db, current_user):
        raise _bad("date", "Production is entered for today or a past day")
    ids = {e.employee_id for e in payload.entries}
    if current_user.id in ids:
        raise HTTPException(403, "Someone else enters your own production")
    people = {p.id: p for p in db.query(Employee).filter(Employee.id.in_(ids))}
    team = _team(db, current_user)
    for i in sorted(ids):
        if i not in people:
            raise HTTPException(404, f"Employee {i} not found")
        if not people[i].is_active:
            raise _bad("entries", f"{people[i].name} has left")
        if team is not None and i not in team:
            raise HTTPException(403, "Only their supervisor (manager) or HR can do this")
    for emp_id, y, m in timesheet_service.locked_months(db, list(ids)):
        if (y, m) == (payload.date.year, payload.date.month):
            raise HTTPException(409, f"{payload.date:%B %Y} is signed off for {people[emp_id].name}. "
                                     "Ask HR to reopen it first.")
    rates = {r.id: r for r in db.query(PieceRate).filter(PieceRate.id.in_({e.piece_rate_id for e in payload.entries}))}
    existing = {(r.employee_id, r.piece_rate_id): r for r in db.query(ProductionEntry).filter(
        ProductionEntry.date == payload.date, ProductionEntry.employee_id.in_(ids))}
    saved = removed = 0
    for e in payload.entries:
        rate = rates.get(e.piece_rate_id)
        if rate is None:
            raise HTTPException(404, f"Operation {e.piece_rate_id} not found")
        row = existing.get((e.employee_id, e.piece_rate_id))
        if not rate.is_active and (e.quantity or e.rejected):
            raise _bad("entries", f"Operation {rate.code} is inactive")
        if e.quantity == 0 and e.rejected == 0:
            if row is not None:
                db.delete(row)
                existing.pop((e.employee_id, e.piece_rate_id))
                removed += 1
            continue
        if row is None:
            row = ProductionEntry(employee_id=e.employee_id, date=payload.date, piece_rate_id=e.piece_rate_id)
            shopfloor.snapshot_rates(row, rate)
            db.add(row)
            existing[(e.employee_id, e.piece_rate_id)] = row
        elif row.rate is None:
            shopfloor.snapshot_rates(row, rate)
        row.quantity, row.rejected, row.line_id, row.entered_by = e.quantity, e.rejected, payload.line_id, current_user.id
        saved += 1
    db.commit()
    log_action(db, "production_saved", current_user.id,
               {"date": payload.date.isoformat(), "saved": saved, "removed": removed, "line_id": payload.line_id},
               request=request, resource_type="production")
    return {"saved": saved, "removed": removed}


@router.get("/production/mine")
def my_production(year: int = YEAR, month: int = MONTH, db: Session = Depends(get_db),
                  current_user: Employee = Depends(get_current_user)):
    amount, items = shopfloor.production_pay(db, current_user, year, month)
    return {"year": year, "month": month, "pay": amount, "items": items, "pay_basis": current_user.pay_basis}


# ─────────────────────────────────────────────────────────────── skills

class SkillIn(BaseModel):
    name: str = Field(..., min_length=2, max_length=100)
    category: Optional[str] = Field(None, max_length=60)
    needs_certificate: bool = False

    @field_validator("name")
    @classmethod
    def _name(cls, v):
        return check_person_name(v)

    @field_validator("category")
    @classmethod
    def _plain(cls, v):
        return check_plain(v)


class SkillCellIn(BaseModel):
    employee_id: int
    skill_id: int
    level: int = Field(ge=0, le=4)                       # 0 = remove
    certified_until: Optional[date] = None

    check_until = field_validator("certified_until")(_in_range)


@router.get("/skills")
def list_skills(db: Session = Depends(get_db), _: Employee = Depends(get_current_user)):
    return {"levels": SKILL_LEVELS,
            "skills": [{"id": s.id, "name": s.name, "category": s.category, "needs_certificate": s.needs_certificate,
                        "is_active": s.is_active} for s in db.query(Skill).order_by(Skill.category, Skill.name)]}


@router.post("/skills", status_code=201)
def add_skill(payload: SkillIn, request: Request, db: Session = Depends(get_db),
              current_user: Employee = Depends(require_admin)):
    if db.query(Skill).filter(func.lower(Skill.name) == payload.name.strip().lower()).first():
        raise HTTPException(409, f"A skill called {payload.name} already exists")
    s = Skill(name=payload.name.strip(), category=(payload.category or "").strip() or None,
              needs_certificate=payload.needs_certificate)
    db.add(s)
    db.commit()
    db.refresh(s)
    log_action(db, "skill_added", current_user.id, {"name": s.name}, request=request, resource_type="skill",
               resource_id=s.id)
    return {"id": s.id, "name": s.name, "category": s.category, "needs_certificate": s.needs_certificate}


@router.get("/skills/matrix")
def skills_matrix(line_id: Optional[int] = None, db: Session = Depends(get_db),
                  current_user: Employee = Depends(supervisor)):
    people = _people(db, current_user, line_id)
    cells = (db.query(EmployeeSkill).filter(EmployeeSkill.employee_id.in_([p.id for p in people] or [-1])).all())
    return {"people": [{"id": p.id, "name": p.name, "line_id": p.line_id} for p in people],
            "cells": [{"employee_id": c.employee_id, "skill_id": c.skill_id, "level": c.level,
                       "certified_until": c.certified_until.isoformat() if c.certified_until else None} for c in cells]}


@router.put("/skills/matrix")
def set_skill(payload: SkillCellIn, request: Request, db: Session = Depends(get_db),
              current_user: Employee = Depends(supervisor)):
    _may_manage(db, current_user, payload.employee_id)
    skill = db.get(Skill, payload.skill_id)
    if skill is None:
        raise HTTPException(404, "Skill not found")
    row = (db.query(EmployeeSkill).filter(EmployeeSkill.employee_id == payload.employee_id,
                                          EmployeeSkill.skill_id == payload.skill_id).first())
    if payload.level == 0:
        if row is not None:
            db.delete(row)
            db.commit()
            log_action(db, "skill_removed", current_user.id, payload.model_dump(mode="json"), request=request,
                       resource_type="employee", resource_id=payload.employee_id)
        return {"removed": True}
    if skill.needs_certificate and payload.certified_until is None:
        raise HTTPException(400, f"{skill.name} needs a certificate: give its valid-until date")
    if row is None:
        row = EmployeeSkill(employee_id=payload.employee_id, skill_id=payload.skill_id, level=payload.level)
        db.add(row)
    row.level, row.certified_until, row.verified_by = payload.level, payload.certified_until, current_user.id
    db.commit()
    log_action(db, "skill_set", current_user.id, payload.model_dump(mode="json"), request=request,
               resource_type="employee", resource_id=payload.employee_id)
    return {"employee_id": row.employee_id, "skill_id": row.skill_id, "level": row.level,
            "certified_until": row.certified_until.isoformat() if row.certified_until else None}


@router.get("/skills/expiring")
def expiring(days: int = Query(30, ge=1, le=365), db: Session = Depends(get_db),
             current_user: Employee = Depends(supervisor)):
    team = _team(db, current_user)
    return [r for r in shopfloor.expiring_skills(db, days, _today(db, current_user))
            if team is None or r["employee_id"] in team]


# ─────────────────────────────────────────────────────────────── canteen

class CanteenIn(BaseModel):
    date: date
    meal: Literal["breakfast", "lunch", "dinner", "snack"]
    price: float = Field(ge=0, le=100000)
    employee_ids: list[int] = Field(max_length=5000)     # everyone who had this meal that day

    check_date = field_validator("date")(_in_range)


@router.get("/canteen")
def canteen_day(day: date = Query(..., alias="date"), meal: Literal["breakfast", "lunch", "dinner", "snack"] = "lunch",
                db: Session = Depends(get_db), _: Employee = Depends(require_admin)):
    timesheet_service.ensure_day_in_range(day, "date")
    rows = db.query(CanteenMeal).filter(CanteenMeal.date == day, CanteenMeal.meal == meal).all()
    return {"date": day.isoformat(), "meal": meal, "meals": MEALS,
            "employee_ids": [r.employee_id for r in rows], "price": rows[0].price if rows else None}


@router.put("/canteen")
def save_canteen(payload: CanteenIn, request: Request, db: Session = Depends(get_db),
                 current_user: Employee = Depends(require_admin)):
    """Who had this meal that day, at this price (the list replaces the day's list)."""
    want = set(payload.employee_ids)
    rows = {r.employee_id: r for r in db.query(CanteenMeal).filter(CanteenMeal.date == payload.date,
                                                                   CanteenMeal.meal == payload.meal)}
    # every person whose meals change: those ticked and those taken off the list
    for emp_id, y, m in timesheet_service.locked_months(db, list(want | rows.keys())):
        if (y, m) == (payload.date.year, payload.date.month):
            timesheet_service.ensure_unlocked(db, emp_id, payload.date)
    known = {i for (i,) in db.query(Employee.id).filter(Employee.id.in_(want - rows.keys() or {-1}))}
    added = removed = 0
    for e_id, r in rows.items():
        if e_id not in want:
            db.delete(r)
            removed += 1
        else:
            r.price = payload.price
    for e_id in want - rows.keys():
        if e_id not in known:
            raise HTTPException(404, f"Employee {e_id} not found")
        db.add(CanteenMeal(employee_id=e_id, date=payload.date, meal=payload.meal, price=payload.price,
                           entered_by=current_user.id))
        added += 1
    db.commit()
    log_action(db, "canteen_saved", current_user.id, {"date": payload.date.isoformat(), "meal": payload.meal,
                                                      "count": len(want), "price": payload.price},
               request=request, resource_type="canteen")
    return {"date": payload.date.isoformat(), "meal": payload.meal, "count": len(want), "added": added,
            "removed": removed}


@router.get("/canteen/month")
def canteen_month(year: int = YEAR, month: int = MONTH, db: Session = Depends(get_db),
                  _: Employee = Depends(require_admin)):
    from app.services import expenses
    first, last = shopfloor.month_range(year, month)
    rows = (db.query(CanteenMeal.employee_id, func.count(CanteenMeal.id), func.sum(CanteenMeal.price))
            .filter(CanteenMeal.date >= first, CanteenMeal.date <= last).group_by(CanteenMeal.employee_id).all())
    people = {e.id: e for e in db.query(Employee).filter(Employee.id.in_([r[0] for r in rows] or [-1]))}
    cur_by_site: dict = {}

    def currency(e):          # the entity's currency (a Gulf site's AED), one lookup per site
        if e.location_id not in cur_by_site:
            cur_by_site[e.location_id] = expenses.currency_of(db, e)
        return cur_by_site[e.location_id]
    return {"year": year, "month": month,
            "rows": sorted([{"employee_id": e, "name": people[e].name, "meals": n, "amount": round(float(s or 0), 2),
                             "currency": currency(people[e])}
                            for e, n, s in rows if e in people], key=lambda r: r["name"] or "")}


# ─────────────────────────────────────────────────────────────── safety

class IncidentIn(BaseModel):
    location_id: Optional[int] = None
    line_id: Optional[int] = None
    occurred_at: datetime
    kind: Literal["near_miss", "first_aid", "medical", "lost_time", "property"]
    description: str = Field(..., min_length=5, max_length=4000)
    actions: Optional[str] = Field(None, max_length=4000)
    people: list[int] = Field(default_factory=list, max_length=100)
    days_lost: float = Field(0, ge=0, le=3650)

    @field_validator("occurred_at")
    @classmethod
    def _when(cls, v):
        _in_range(v.date())
        return v


class IncidentUpdate(BaseModel):
    actions: Optional[str] = Field(None, max_length=4000)
    days_lost: Optional[float] = Field(None, ge=0, le=3650)
    status: Optional[Literal["open", "closed"]] = None


def _incident_view(db: Session, i: SafetyIncident) -> dict:
    names = {e.id: e.name for e in db.query(Employee).filter(Employee.id.in_(i.people or [-1]))}
    return {"id": i.id, "location_id": i.location_id, "location": i.location.name if i.location else None,
            "line_id": i.line_id, "occurred_at": i.occurred_at.isoformat(), "kind": i.kind,
            "kind_label": INCIDENT_LABELS.get(i.kind, i.kind), "description": i.description, "actions": i.actions,
            "people": [{"id": p, "name": names.get(p)} for p in i.people or []], "days_lost": i.days_lost,
            "status": i.status, "reported_by": i.reported_by,
            "closed_at": i.closed_at.isoformat() if i.closed_at else None}


@router.get("/incidents")
def list_incidents(status: Optional[Literal["open", "closed"]] = None, db: Session = Depends(get_db),
                   current_user: Employee = Depends(supervisor)):
    """HR: every incident. A manager: those they reported or that involve their direct reports."""
    q = db.query(SafetyIncident).options(joinedload(SafetyIncident.location))
    if status:
        q = q.filter(SafetyIncident.status == status)
    team = _team(db, current_user)
    q = q.order_by(SafetyIncident.occurred_at.desc())
    if team is None:
        return [_incident_view(db, i) for i in q.limit(300)]
    mine = [i for i in q.limit(3000)
            if i.reported_by == current_user.id or team.intersection(i.people or [])]
    return [_incident_view(db, i) for i in mine[:300]]


@router.post("/incidents", status_code=201)
def report_incident(payload: IncidentIn, request: Request, db: Session = Depends(get_db),
                    current_user: Employee = Depends(get_current_user)):
    """Anyone may report one (a near miss reported is an accident avoided)."""
    from app.models.location import Location
    from app.services import location_service
    loc = db.get(Location, payload.location_id) if payload.location_id else location_service.location_for(db, current_user)
    loc_id = loc.id if loc else None
    # The time is the site's local (wall-clock) time, as typed on the form
    tz = loc.timezone if loc is not None and loc.timezone else location_service.timezone_for(db, current_user)
    now_local = location_service.now_in(tz).replace(tzinfo=None)
    when = payload.occurred_at
    if when.tzinfo is not None:
        when = location_service.local_time(when, tz).replace(tzinfo=None)
    if (when - now_local).total_seconds() > 3600:
        raise HTTPException(400, "The time is in the future")
    data = payload.model_dump(exclude={"occurred_at"})
    found = {i for (i,) in db.query(Employee.id).filter(Employee.id.in_(set(payload.people) or {-1}))}
    if unknown := [p for p in payload.people if p not in found]:
        raise _bad("people", f"Unknown people: {', '.join(map(str, unknown[:10]))}")
    data["people"] = list(dict.fromkeys(payload.people))
    if current_user.role != "admin":         # follow-up actions and days lost are HR's to record
        data["actions"], data["days_lost"] = None, 0
    i = SafetyIncident(**{**data, "location_id": loc_id}, reported_by=current_user.id, occurred_at=when)
    db.add(i)
    db.commit()
    db.refresh(i)
    from app.services.device_service import _hr_heads_for
    from app.services.notification_service import notify
    for hr in _hr_heads_for(db, loc_id):     # the HR of that site's entity (and Group HR), not every HR Head
        if hr.id == current_user.id:
            continue
        notify(db, hr.id, title=f"Safety: {INCIDENT_LABELS[i.kind]} reported",
               message=f"{current_user.name}: {i.description[:140]}", category="general", link="/shop-floor?tab=safety",
               created_by=current_user.id, commit=False)
    db.commit()
    log_action(db, "incident_reported", current_user.id, {"kind": i.kind, "location_id": i.location_id},
               request=request, resource_type="safety_incident", resource_id=i.id)
    view = _incident_view(db, i)
    from app.services import webhooks                       # Phase 8 D
    webhooks.emit(db, "safety.reported", {k: view[k] for k in ("id", "kind", "kind_label", "location_id", "location",
                                                              "line_id", "occurred_at", "description", "days_lost")})
    return view


@router.put("/incidents/{incident_id}")
def update_incident(incident_id: int, payload: IncidentUpdate, request: Request, db: Session = Depends(get_db),
                    current_user: Employee = Depends(require_admin)):
    i = db.get(SafetyIncident, incident_id)
    if i is None:
        raise HTTPException(404, "Incident not found")
    data = payload.model_dump(exclude_unset=True)
    for k, v in data.items():
        if v is not None:
            setattr(i, k, v)
    if data.get("status") == "closed" and i.closed_at is None:
        i.closed_at = datetime.utcnow()
    elif data.get("status") == "open":
        i.closed_at = None
    db.commit()
    log_action(db, "incident_updated", current_user.id, {k: str(v) for k, v in data.items()}, request=request,
               resource_type="safety_incident", resource_id=i.id)
    return _incident_view(db, i)


class PPEIn(BaseModel):
    employee_id: int
    item: str = Field(..., min_length=2, max_length=60)
    size: Optional[str] = Field(None, max_length=20)
    quantity: int = Field(1, ge=1, le=100)
    issued_on: date
    replace_by: Optional[date] = None
    notes: Optional[str] = Field(None, max_length=200)

    check_dates = field_validator("issued_on", "replace_by")(_in_range)

    @field_validator("item")
    @classmethod
    def _item(cls, v):
        return check_person_name(v)

    @field_validator("size", "notes")
    @classmethod
    def _plain(cls, v):
        return check_plain(v)


@router.get("/ppe")
def list_ppe(employee_id: Optional[int] = None, db: Session = Depends(get_db),
             current_user: Employee = Depends(supervisor)):
    q = db.query(PPEIssue).options(joinedload(PPEIssue.employee))
    team = _team(db, current_user)
    if team is not None:
        if employee_id and employee_id not in team:
            raise HTTPException(403, "This employee is not one of your direct reports")
        q = q.filter(PPEIssue.employee_id.in_(team or {-1}))
    if employee_id:
        q = q.filter(PPEIssue.employee_id == employee_id)
    return [{"id": p.id, "employee_id": p.employee_id, "name": p.employee.name if p.employee else None,
             "item": p.item, "size": p.size, "quantity": p.quantity, "issued_on": p.issued_on.isoformat(),
             "replace_by": p.replace_by.isoformat() if p.replace_by else None, "notes": p.notes}
            for p in q.order_by(PPEIssue.issued_on.desc()).limit(500)]


@router.post("/ppe", status_code=201)
def issue_ppe(payload: PPEIn, request: Request, db: Session = Depends(get_db),
              current_user: Employee = Depends(supervisor)):
    _may_manage(db, current_user, payload.employee_id)
    if payload.issued_on > _today(db, current_user):
        raise _bad("issued_on", "The issue date can't be ahead of today")
    if payload.replace_by and payload.replace_by < payload.issued_on:
        raise HTTPException(400, "The replacement date is before the issue date")
    p = PPEIssue(**payload.model_dump(), issued_by=current_user.id)
    p.item = p.item.strip()
    db.add(p)
    db.commit()
    db.refresh(p)
    log_action(db, "ppe_issued", current_user.id, payload.model_dump(mode="json"), request=request,
               resource_type="employee", resource_id=payload.employee_id)
    return {"id": p.id}


@router.get("/safety")
def safety(db: Session = Depends(get_db), current_user: Employee = Depends(supervisor)):
    out = shopfloor.safety_summary(db, _today(db, current_user))
    team = _team(db, current_user)
    if team is not None:                     # counts stay; names only of their own people
        out["ppe_due"] = [p for p in out["ppe_due"] if p["employee_id"] in team]
    return out
