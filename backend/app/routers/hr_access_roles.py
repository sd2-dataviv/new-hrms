"""Roadmap 28 K: custom HR roles. HR reads them; only full Group HR creates, edits or deletes one.
Logic in services/hr_access_roles.py; the areas in core/access_areas.py."""
from typing import Optional

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import require_admin, require_hr_access_admin
from app.models.employee import Employee
from app.services import hr_access_roles as svc

router = APIRouter(prefix="/hr-access-roles", tags=["HR roles"])


class RoleIn(BaseModel):
    name: str = Field(..., max_length=120)
    description: Optional[str] = Field(None, max_length=600)
    areas: dict[str, str] = {}
    switches: dict[str, bool] = {}


@router.get("/catalogue")
def catalogue(current_user: Employee = Depends(require_admin)):
    return svc.catalogue()


@router.get("/options")
def options(db: Session = Depends(get_db), current_user: Employee = Depends(require_admin)):
    return svc.options(db)


@router.get("")
def listing(db: Session = Depends(get_db), current_user: Employee = Depends(require_admin)):
    return svc.listing(db)


@router.get("/{rid}")
def detail(rid: int, db: Session = Depends(get_db), current_user: Employee = Depends(require_admin)):
    return svc.detail(db, rid)


@router.post("", status_code=201)
def create(payload: RoleIn, db: Session = Depends(get_db),
           current_user: Employee = Depends(require_hr_access_admin)):
    return svc.save(db, current_user, payload.model_dump())


@router.put("/{rid}")
def update(rid: int, payload: RoleIn, db: Session = Depends(get_db),
           current_user: Employee = Depends(require_hr_access_admin)):
    return svc.save(db, current_user, payload.model_dump(), rid)


@router.delete("/{rid}", status_code=204)
def delete(rid: int, request: Request, db: Session = Depends(get_db),
           current_user: Employee = Depends(require_hr_access_admin)):
    svc.delete(db, current_user, rid)
