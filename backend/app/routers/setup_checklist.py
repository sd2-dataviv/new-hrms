"""§53 S3: the HR first-run checklist (services/company_firstrun.py).

  GET  /api/setup-checklist          the company's list for HR
  POST /api/setup-checklist/mark     {key, done}: ticked by hand, or un-ticked
  POST /api/setup-checklist/hide     {hidden}: the Dashboard card off / on
"""
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import require_admin
from app.models.employee import Employee
from app.services import company_firstrun, org_scope
from app.services.audit_service import log_action

router = APIRouter(prefix="/setup-checklist", tags=["setup-checklist"])


class MarkIn(BaseModel):
    key: str = Field(..., max_length=30)
    done: bool


class HideIn(BaseModel):
    hidden: bool


def _company(db: Session, me: Employee):
    e = org_scope.entity_of(db, me) or org_scope.default_entity(db)
    if e is None:
        raise HTTPException(404, "No company is set up yet")
    return e


@router.get("")
def checklist(db: Session = Depends(get_db), me: Employee = Depends(require_admin)):
    return company_firstrun.view(db, _company(db, me))


@router.post("/mark")
def mark(payload: MarkIn, request: Request, db: Session = Depends(get_db), me: Employee = Depends(require_admin)):
    e = _company(db, me)
    if payload.key not in company_firstrun.ITEMS:
        raise HTTPException(422, [{"loc": ["body", "key"], "msg": "Unknown checklist item", "type": "value_error"}])
    out = company_firstrun.mark(db, e, payload.key, payload.done)
    db.commit()
    log_action(db, "setup_checklist_marked", me.id, {"key": payload.key, "done": payload.done},
               request=request, resource_type="legal_entity", resource_id=e.id)
    return out


@router.post("/hide")
def hide(payload: HideIn, request: Request, db: Session = Depends(get_db), me: Employee = Depends(require_admin)):
    e = _company(db, me)
    out = company_firstrun.hide(db, e, payload.hidden)
    db.commit()
    log_action(db, "setup_checklist_hidden", me.id, {"hidden": payload.hidden},
               request=request, resource_type="legal_entity", resource_id=e.id)
    return out
