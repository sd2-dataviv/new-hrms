"""§78 C (ADR 0018): the Restrict Access card of a discipline case, a grievance ticket and a confidential exit, under
each module's own path (so a custom HR role needs that module's area).

  GET /discipline/cases/{id}/access, /help/tickets/{id}/access, /exits/{id}/access     who sees it, who may be named
  PUT the same                      {restricted, people, reason}: restrict, change the list, or lift (a reason each)
"""
from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.models.employee import Employee
from app.services import case_access as svc

router = APIRouter(tags=["Case access"])
PATHS = {"discipline": "/discipline/cases", "grievance": "/help/tickets", "exit": "/exits"}


class AccessIn(BaseModel):
    restricted: bool
    people: list[int] = Field(default_factory=list, max_length=svc.MAX_PEOPLE)
    reason: str = Field("", max_length=500)


def _routes(kind: str, base: str) -> None:
    def read(case_id: int, request: Request, db: Session = Depends(get_db),
             current_user: Employee = Depends(get_current_user)):
        return svc.view(db, kind, case_id, current_user, request)

    def write(case_id: int, payload: AccessIn, request: Request, db: Session = Depends(get_db),
              current_user: Employee = Depends(get_current_user)):
        return svc.save(db, kind, case_id, current_user, payload.restricted, payload.people, payload.reason, request)

    router.add_api_route(f"{base}/{{case_id}}/access", read, methods=["GET"], name=f"{kind}_access")
    router.add_api_route(f"{base}/{{case_id}}/access", write, methods=["PUT"], name=f"{kind}_access_save")


for _kind, _base in PATHS.items():
    _routes(_kind, _base)
