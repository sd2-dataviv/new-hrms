"""§74 (§66 phase 8): succession planning (ADR 0009). HR leadership (full HR, a custom role with the Succession
area) manages; a manager sees and proposes for the roles they lead; nobody else (403). Every view is audited.

  GET  /api/succession/me                         what the menu may show
  GET  /api/succession/roles?status=              roles with holder, slate and gaps
  POST /api/succession/roles                      add a role (leadership)
  GET  /api/succession/roles/{id}                 the slate
  PUT  /api/succession/roles/{id}                 change it; POST .../retire {reason}
  POST /api/succession/roles/{id}/successors      {employee_id, readiness, note?, development?}
  PUT  /api/succession/successors/{id}            {readiness?, note?, development?, sort?}
  POST /api/succession/successors/{id}/accept | /decline | /remove
  GET  /api/succession/summary, /people?q=
  GET  /api/succession/reviews; POST; GET /{id}; POST /{id}/decisions; POST /{id}/close; GET /{id}/minutes.xlsx
"""
from datetime import date
from typing import Optional

from fastapi import APIRouter, Depends, Request
from fastapi.responses import Response
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.models.employee import Employee
from app.models.succession import CriticalRole
from app.services import succession as svc

router = APIRouter(prefix="/succession", tags=["Succession"])
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


class RoleIn(BaseModel):
    entity_id: Optional[int] = None
    title: Optional[str] = None
    department_id: Optional[int] = None
    location_id: Optional[int] = None
    holder_id: Optional[int] = None
    owner_id: Optional[int] = None
    why: Optional[str] = None
    impact: Optional[str] = None
    risk: Optional[str] = None
    risk_note: Optional[str] = None


class ReasonIn(BaseModel):
    reason: Optional[str] = None


class SuccessorIn(BaseModel):
    employee_id: Optional[int] = None
    readiness: Optional[str] = None
    note: Optional[str] = None
    development: Optional[str] = None


class SuccessorChange(BaseModel):
    readiness: Optional[str] = None
    note: Optional[str] = None
    development: Optional[str] = None
    move: Optional[str] = None                     # up / down


class DecisionIn(BaseModel):
    readiness: Optional[str] = None
    note: Optional[str] = None


class ReviewIn(BaseModel):
    name: str = ""
    entity_id: Optional[int] = None
    department_ids: list[int] = []
    role_ids: Optional[list[int]] = None
    review_cycle_id: Optional[int] = None
    held_on: Optional[date] = None
    owner_id: Optional[int] = None
    notes: Optional[str] = None


class ReviewDecisionIn(BaseModel):
    role_id: int
    kind: str
    successor_id: Optional[int] = None
    employee_id: Optional[int] = None
    to: Optional[str] = None
    note: Optional[str] = None


def _role(db: Session, role_id: int) -> CriticalRole | None:
    return db.get(CriticalRole, role_id)


@router.get("/me")
def me(db: Session = Depends(get_db), user: Employee = Depends(get_current_user)):
    return svc.can_open(db, user)


@router.get("/roles")
def roles(request: Request, status: str = "active", db: Session = Depends(get_db),
          user: Employee = Depends(get_current_user)):
    return svc.roles(db, user, status if status in ("active", "retired", "all") else "active", request)


@router.post("/roles", status_code=201)
def add_role(body: RoleIn, request: Request, db: Session = Depends(get_db),
             user: Employee = Depends(get_current_user)):
    r = svc.save_role(db, user, body.model_dump(exclude_unset=True), None, request)
    return svc.role_view(db, user, r, "lead")


@router.get("/roles/{role_id}")
def get_role(role_id: int, request: Request, db: Session = Depends(get_db),
             user: Employee = Depends(get_current_user)):
    return svc.role(db, user, role_id, request)


@router.put("/roles/{role_id}")
def change_role(role_id: int, body: RoleIn, request: Request, db: Session = Depends(get_db),
                user: Employee = Depends(get_current_user)):
    r = _role(db, role_id)
    svc.require(db, user, r, change=True)
    r = svc.save_role(db, user, body.model_dump(exclude_unset=True), r, request)
    return svc.role_view(db, user, r, "lead")


@router.post("/roles/{role_id}/retire")
def retire_role(role_id: int, body: ReasonIn, request: Request, db: Session = Depends(get_db),
                user: Employee = Depends(get_current_user)):
    r = svc.retire_role(db, user, _role(db, role_id) or svc.require(db, user, None), body.reason, request)
    return svc.role_view(db, user, r, "lead")


@router.post("/roles/{role_id}/successors", status_code=201)
def add_successor(role_id: int, body: SuccessorIn, request: Request, db: Session = Depends(get_db),
                  user: Employee = Depends(get_current_user)):
    r = _role(db, role_id)
    svc.add_successor(db, user, r or svc.require(db, user, None), body.employee_id, body.readiness, body.note,
                      body.development, request)
    return svc.role_view(db, user, r, svc.how(db, user, r) or "manager")


@router.put("/successors/{sid}")
def change_successor(sid: int, body: SuccessorChange, request: Request, db: Session = Depends(get_db),
                     user: Employee = Depends(get_current_user)):
    s = svc.update_successor(db, user, sid, body.model_dump(exclude_unset=True), request)
    return svc.role_view(db, user, s.role, "lead")


@router.post("/successors/{sid}/accept")
def accept(sid: int, body: DecisionIn, request: Request, db: Session = Depends(get_db),
           user: Employee = Depends(get_current_user)):
    s = svc.accept(db, user, sid, body.readiness, body.note, request)
    return svc.role_view(db, user, s.role, "lead")


@router.post("/successors/{sid}/decline")
def decline(sid: int, body: DecisionIn, request: Request, db: Session = Depends(get_db),
            user: Employee = Depends(get_current_user)):
    s = svc.decline(db, user, sid, body.note, request)
    return svc.role_view(db, user, s.role, "lead")


@router.post("/successors/{sid}/remove")
def remove(sid: int, body: ReasonIn, request: Request, db: Session = Depends(get_db),
           user: Employee = Depends(get_current_user)):
    s = svc.remove(db, user, sid, body.reason, request)
    return svc.role_view(db, user, s.role, "lead")


@router.get("/summary")
def summary(request: Request, db: Session = Depends(get_db), user: Employee = Depends(get_current_user)):
    return svc.summary(db, user, request)


@router.get("/options")
def options(db: Session = Depends(get_db), user: Employee = Depends(get_current_user)):
    return svc.options(db, user)


@router.get("/people")
def people(q: str = "", db: Session = Depends(get_db), user: Employee = Depends(get_current_user)):
    return {"people": svc.people(db, user, q)}


@router.get("/reviews")
def reviews(db: Session = Depends(get_db), user: Employee = Depends(get_current_user)):
    return {"reviews": svc.reviews(db, user)}


@router.post("/reviews", status_code=201)
def add_review(body: ReviewIn, request: Request, db: Session = Depends(get_db),
               user: Employee = Depends(get_current_user)):
    rv = svc.create_review(db, user, body.model_dump(), request)
    return svc.review_view(db, user, rv.id, request)


@router.get("/reviews/{rid}")
def get_review(rid: int, request: Request, db: Session = Depends(get_db),
               user: Employee = Depends(get_current_user)):
    return svc.review_view(db, user, rid, request)


@router.post("/reviews/{rid}/decisions", status_code=201)
def decide(rid: int, body: ReviewDecisionIn, request: Request, db: Session = Depends(get_db),
           user: Employee = Depends(get_current_user)):
    svc.decide(db, user, rid, body.model_dump(), request)
    return svc.review_view(db, user, rid, request)


@router.post("/reviews/{rid}/close")
def close(rid: int, request: Request, db: Session = Depends(get_db), user: Employee = Depends(get_current_user)):
    svc.close_review(db, user, rid, request)
    return svc.review_view(db, user, rid, request)


@router.get("/reviews/{rid}/minutes.xlsx")
def minutes(rid: int, request: Request, db: Session = Depends(get_db), user: Employee = Depends(get_current_user)):
    from app.core.permissions import has_switch, hr_role_of
    if hr_role_of(user) == "custom" and not has_switch(user, "download"):
        from fastapi import HTTPException
        raise HTTPException(403, "Your HR role does not let you download files")
    name, data = svc.minutes_book(db, user, rid, request)
    safe = "".join(c if c.isalnum() or c in "-_ " else "-" for c in name).strip() or "talent-review"
    return Response(data, media_type=XLSX, headers={"Content-Disposition": f'attachment; filename="{safe}.xlsx"'})
