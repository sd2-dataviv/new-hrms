"""
Roadmap 28 I: salary advance on request.

The person:  GET /advances/me (what they can take, the working, their requests)   POST /advances/me {amount, reason}
             POST /advances/me/{id}/cancel
Pay HR:      GET /advances?status&year&month    POST /advances/{id}/approve {amount?}   POST /advances/{id}/reject
             POST /advances/{id}/paid-outside {note}    GET /advances/outstanding    GET /advances/not-computed?year&month
             GET/PUT /advances/settings?entity_id
"""
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import get_current_user, require_pay_hr
from app.core.params import Month, Year
from app.models.advance import STATUSES, SalaryAdvance
from app.models.employee import Employee
from app.services import salary_advances as svc

router = APIRouter(prefix="/advances", tags=["Salary advances"])


class AskIn(BaseModel):
    amount: float = Field(gt=0)
    reason: Optional[str] = Field(None, max_length=300)


class ApproveIn(BaseModel):
    amount: Optional[float] = Field(None, gt=0)


class ReasonIn(BaseModel):
    reason: Optional[str] = Field(None, max_length=300)


class NoteIn(BaseModel):
    note: Optional[str] = Field(None, max_length=300)


class SettingsIn(BaseModel):
    enabled: Optional[bool] = None
    share: Optional[float] = None
    cap: Optional[float] = None
    minimum: Optional[float] = None
    per_month: Optional[int] = None
    open_from: Optional[int] = None
    open_to: Optional[int] = None
    interns: Optional[bool] = None


def _adv(db: Session, aid: int) -> SalaryAdvance:
    a = db.get(SalaryAdvance, aid)
    if a is None or a.employee is None:
        raise HTTPException(404, "Advance not found")
    return a


def _entity(db: Session, entity_id: Optional[int]):
    from app.models.org import LegalEntity
    from app.services import org_scope
    if entity_id:
        ent = db.get(LegalEntity, entity_id)
        ids = org_scope.visible_entity_ids(db)
        if ent is None or (ids is not None and ent.id not in ids):
            raise HTTPException(404, "Company not found")
        return ent
    return org_scope.default_entity(db)


@router.get("/me")
def my_advances(db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    return svc.mine(db, current_user)


@router.post("/me", status_code=201)
def ask(payload: AskIn, request: Request, db: Session = Depends(get_db),
        current_user: Employee = Depends(get_current_user)):
    return svc.view(svc.ask(db, current_user, payload.amount, payload.reason, request))


@router.post("/me/{aid}/cancel")
def cancel(aid: int, db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    a = db.get(SalaryAdvance, aid)
    if a is None:
        raise HTTPException(404, "Advance not found")
    return svc.view(svc.cancel(db, current_user, a))


@router.get("")
def listing(status: Optional[Literal[STATUSES]] = None, year: Optional[int] = Query(None, ge=2000, le=2100),
            month: Optional[int] = Query(None, ge=1, le=12),
            db: Session = Depends(get_db), current_user: Employee = Depends(require_pay_hr)):
    return svc.listing(db, status, year, month)


@router.get("/outstanding")
def outstanding(db: Session = Depends(get_db), current_user: Employee = Depends(require_pay_hr)):
    return svc.outstanding(db)


@router.get("/not-computed")
def not_computed(year: Year, month: Month, db: Session = Depends(get_db),
                 current_user: Employee = Depends(require_pay_hr)):
    return svc.not_computed(db, year, month)


@router.get("/settings")
def get_settings(entity_id: Optional[int] = None, db: Session = Depends(get_db),
                 current_user: Employee = Depends(require_pay_hr)):
    ent = _entity(db, entity_id)
    return {"entity_id": ent.id if ent else None, **svc.settings_of(db, ent)}


@router.put("/settings")
def put_settings(payload: SettingsIn, request: Request, entity_id: Optional[int] = None,
                 db: Session = Depends(get_db), current_user: Employee = Depends(require_pay_hr)):
    ent = _entity(db, entity_id)
    s = svc.save_settings(db, current_user, ent, payload.model_dump(exclude_unset=True), request)
    return {"entity_id": ent.id if ent else None, **s}


@router.post("/{aid}/approve")
def approve(aid: int, payload: ApproveIn, request: Request, db: Session = Depends(get_db),
            current_user: Employee = Depends(require_pay_hr)):
    return svc.view(svc.approve(db, current_user, _adv(db, aid), payload.amount, request))


@router.post("/{aid}/reject")
def reject(aid: int, payload: ReasonIn, request: Request, db: Session = Depends(get_db),
           current_user: Employee = Depends(require_pay_hr)):
    return svc.view(svc.reject(db, current_user, _adv(db, aid), payload.reason, request))


@router.post("/{aid}/paid-outside")
def paid_outside(aid: int, payload: NoteIn, request: Request, db: Session = Depends(get_db),
                 current_user: Employee = Depends(require_pay_hr)):
    return svc.view(svc.paid_outside(db, current_user, _adv(db, aid), payload.note, request))
