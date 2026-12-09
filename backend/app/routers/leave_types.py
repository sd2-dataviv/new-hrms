"""
38 A: leave types (registered before routers/leaves, so /leaves/types/... never meets /leaves/{id}/...).

  GET    /leaves/types                 the switched-on types you (or ?employee_id=, filing for them) can ask for
  GET    /leaves/types/admin           HR: every type, switched off too, with the companies
  POST   /leaves/types                 HR: add a type
  PUT    /leaves/types/{code}          HR: change it (the code and kind only while unused)
  DELETE /leaves/types/{code}          HR: switch it off (never deleted; PUT {"active": true} switches it on)
  GET    /leaves/types/presets         HR: the statutory presets (India, UAE, Saudi) and where they are added
  POST   /leaves/types/presets/{key}   HR: add one for a company {entity_id} ("Confirm with your advisor")
"""
from typing import Literal, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import get_current_user, is_manager_of, require_permission
from app.core.permissions import LEAVE_APPROVE, LEAVE_READ_ALL
from app.models.employee import Employee
from app.services import leave_types as svc

router = APIRouter(prefix="/leaves/types", tags=["Leaves"])


class TierIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    days: float
    share: float


class LeaveTypeIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: Optional[str] = Field(None, max_length=40)
    names: Optional[dict[str, Optional[str]]] = None
    entity_id: Optional[int] = None
    kind: Optional[str] = Field(None, max_length=20)
    days: Optional[float] = None
    day_basis: Optional[Literal["working", "calendar"]] = None
    pay: Optional[Literal["full", "half", "unpaid"]] = None
    pay_tiers: Optional[list[TierIn]] = None
    over_balance: Optional[Literal["refuse", "lop"]] = None
    half_day_allowed: Optional[bool] = None
    carry_cap: Optional[float] = None
    encashable: Optional[bool] = None
    needs_hr: Optional[bool] = None
    muster_code: Optional[str] = Field(None, max_length=20)
    hide_from_team: Optional[bool] = None
    active: Optional[bool] = None
    sort: Optional[int] = None
    holidays: Optional[Literal["charged", "skipped"]] = None          # 38 C
    gender: Optional[Literal["female", "male"]] = None
    min_service_days: Optional[int] = None
    times_per_service: Optional[int] = None
    worked_days_12m: Optional[int] = None
    event: Optional[Literal["delivery", "birth", "adoption", "death", "marriage"]] = None
    reduced_days: Optional[float] = None


class PresetIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    entity_id: Optional[int] = None


def _given(m: LeaveTypeIn) -> dict:
    d = m.model_dump(exclude_unset=True)
    if "pay_tiers" in d and d["pay_tiers"] is not None:
        d["pay_tiers"] = [dict(t) for t in d["pay_tiers"]]
    return d


@router.get("")
def list_types(employee_id: Optional[int] = Query(None, ge=1), every: bool = False, db: Session = Depends(get_db),
               current_user: Employee = Depends(get_current_user)):
    """What can be asked for: switched on, for every company or this person's own.
    every=true: all types, switched off too (their names, for past leave)."""
    if every:
        if current_user.role == "admin":
            return [svc.view(t) for t in svc.catalog(db).values()]
        return [{"code": t.code, "name": t.name(), "names": dict(t.names or {}), "builtin": t.builtin,
                 "active": t.active, "kind": t.kind, "event": t.event} for t in svc.catalog(db).values()]
    who = current_user
    if employee_id and employee_id != current_user.id:
        who = db.query(Employee).filter(Employee.id == employee_id).first()
        if who is None:
            raise HTTPException(404, "Employee not found")
        if current_user.role != "admin" and not is_manager_of(current_user, who.id, db):
            raise HTTPException(403, "Only HR or their manager can see this")
    return [{**svc.view(t), "eligibility": _hints(db, who, t)} for t in svc.available(db, who)]


def _hints(db: Session, who: Employee, t) -> list[dict]:
    """38 C: the rules this person doesn't meet today (a hint on the form; the request is checked again)."""
    if not (t.gender or t.min_service_days or t.times_per_service or t.worked_days_12m):
        return []
    from app.services import leave_eligibility, location_service
    today = location_service.now_in(location_service.timezone_for(db, who)).date()
    warns, refusals = leave_eligibility.check(db, who, t, today, today)
    return ([{**w.view(), "warning": True} for w in warns]
            + [{**r.view(), "warning": False} for r in refusals if r.check != "event"])


@router.get("/admin")
def admin_types(db: Session = Depends(get_db), current_user: Employee = Depends(require_permission(LEAVE_READ_ALL))):
    return svc.hr_list(db, current_user)


@router.get("/presets")
def presets(db: Session = Depends(get_db), _: Employee = Depends(require_permission(LEAVE_READ_ALL))):
    from app.services import leave_presets
    return leave_presets.listing(db)


@router.post("/presets/{key}", status_code=201)
def add_preset(key: str, request: Request, payload: PresetIn = PresetIn(), db: Session = Depends(get_db),
               current_user: Employee = Depends(require_permission(LEAVE_APPROVE))):
    from app.services import leave_presets
    lt = leave_presets.add(db, current_user, key, payload.entity_id, request)
    return {**svc.view(lt, in_use=False), "balances_changed": 0}


@router.post("", status_code=201)
def add_type(payload: LeaveTypeIn, request: Request, db: Session = Depends(get_db),
             current_user: Employee = Depends(require_permission(LEAVE_APPROVE))):
    return {**svc.view(svc.save(db, current_user, _given(payload), None, request), in_use=False), "balances_changed": 0}


@router.put("/{code}")
def change_type(code: str, payload: LeaveTypeIn, request: Request, db: Session = Depends(get_db),
                if_match: Optional[str] = Header(None, alias="If-Match"),
                current_user: Employee = Depends(require_permission(LEAVE_APPROVE))):
    info: dict = {}
    lt = svc.save(db, current_user, _given(payload), code, request, if_match=if_match, info=info)
    return {**svc.view(lt, in_use=svc.used(db, lt.code)), "balances_changed": info.get("balances_changed", 0)}


@router.delete("/{code}")
def switch_off(code: str, request: Request, db: Session = Depends(get_db),
               current_user: Employee = Depends(require_permission(LEAVE_APPROVE))):
    lt = svc.switch(db, current_user, code, False, request)
    return svc.view(lt, in_use=svc.used(db, lt.code))
