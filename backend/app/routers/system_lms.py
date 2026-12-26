"""§75 (§66 phase 9): the outside LMS connector, set by the system root (System Console → Settings → Outside LMS).

  GET/PUT /api/system/settings/lms     the connector (the key is never returned: "set …1234")
  POST    /api/system/settings/lms/check   try it without saving
A REST connector is saved only after the LMS answered ("Nothing was saved." otherwise); every change and test is
audited without the key. HR sees the state on Learning Admin → Outside LMS.
"""
from typing import Literal, Optional

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.models.system_user import SystemUser
from app.services import lms, system_root
from app.services.central_settings import Actor

router = APIRouter(prefix="/system/settings/lms", tags=["System settings"])
Root = system_root.current


class LmsIn(BaseModel):
    mode: Literal["off", "file", "rest"] = "off"
    name: Optional[str] = Field(None, max_length=60)
    base_url: Optional[str] = Field(None, max_length=300)
    auth: Optional[Literal["bearer", "header", "basic"]] = None
    header_name: Optional[str] = Field(None, max_length=60)
    username: Optional[str] = Field(None, max_length=120)
    secret: Optional[str] = Field(None, max_length=500)          # omit to keep the saved one; "" clears it
    match_by: Optional[Literal["email", "employee_code"]] = None
    every_hours: Optional[int] = None
    first_sync_from: Optional[str] = Field(None, max_length=10)
    courses: Optional[dict] = None
    completions: Optional[dict] = None


def _data(payload: LmsIn) -> dict:
    return payload.model_dump(exclude_unset=True, exclude={"secret"}) | {"mode": payload.mode}


@router.get("")
def get_lms(db: Session = Depends(get_db), _: SystemUser = Depends(Root)):
    return lms.root_view(db)


@router.put("")
def put_lms(payload: LmsIn, request: Request, db: Session = Depends(get_db), root: SystemUser = Depends(Root)):
    return lms.save(db, Actor(root, root=True), _data(payload), payload.secret, request)


@router.post("/check")
def check_lms(payload: LmsIn, request: Request, db: Session = Depends(get_db), root: SystemUser = Depends(Root)):
    return lms.check(db, Actor(root, root=True), _data(payload), payload.secret, request)
