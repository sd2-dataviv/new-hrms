"""§80 D7: yearly disclosures. The person answers their own; the forms, rounds and answers are restricted to full HR
and custom HR roles with the Disclosures area (View reads, Change saves). Every save is audited, and so is every
answer HR opens.

  GET  /api/disclosures/mine                      my disclosures to fill and the ones I sent
  GET  /api/disclosures/mine/count                how many wait for me
  POST /api/disclosures/mine/{answer_id}          {answers: {key: true | false | "text" | [[cell, ...]]}}
  GET  /api/disclosures/meta                      HR: grade levels in use and the companies (for the editor)
  GET  /api/disclosures/forms                     HR: the forms (people in scope, next yearly date, pending)
  POST /api/disclosures/forms                     HR: a new form; PUT /forms/{id} changes it
  GET  /api/disclosures/forms/{id}
  POST /api/disclosures/forms/{id}/ask            HR: ask now {employee_ids?, note?}
  GET  /api/disclosures/rounds?form_id=           HR: each round with asked / sent / pending / overdue
  GET  /api/disclosures/rounds/{id}               HR: each person's state, overdue first
  POST /api/disclosures/rounds/{id}/remind        HR: remind everyone still to answer, now
  GET  /api/disclosures/answers/{id}              HR: one person's answers (audited)
"""
from typing import Any, Optional

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import get_current_user, require_admin
from app.models.employee import Employee
from app.services import disclosures as svc

router = APIRouter(prefix="/disclosures", tags=["Disclosures"])


class QuestionIn(BaseModel):
    key: Optional[str] = None
    kind: str = "yes_no"
    text: str = ""
    help: Optional[str] = None
    required: bool = True
    columns: list[str] = Field(default_factory=list, max_length=svc.MAX_COLUMNS)
    when_yes: Optional[str] = None


class FormIn(BaseModel):
    title: Optional[str] = None
    intro: Optional[str] = None
    questions: Optional[list[QuestionIn]] = Field(None, max_length=svc.MAX_QUESTIONS)
    audience: Optional[str] = None
    min_level: Optional[int] = None
    people: Optional[list[int]] = Field(None, max_length=2000)
    entity_id: Optional[int] = None
    on_joining: Optional[bool] = None
    yearly: Optional[str] = None
    yearly_month: Optional[int] = None
    yearly_day: Optional[int] = None
    due_days: Optional[int] = None
    remind_days: Optional[int] = None
    is_active: Optional[bool] = None


class AskIn(BaseModel):
    employee_ids: Optional[list[int]] = Field(None, max_length=2000)
    note: Optional[str] = Field(None, max_length=500)


class AnswersIn(BaseModel):
    answers: dict[str, Any] = Field(default_factory=dict)


# ─────────────────────────────────────────────────────────────── my own

@router.get("/mine")
def mine(db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    return svc.mine(db, current_user)


@router.get("/mine/count")
def mine_count(db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    return {"count": svc.pending_count(db, current_user)}


@router.post("/mine/{answer_id}")
def submit(answer_id: int, body: AnswersIn, request: Request, db: Session = Depends(get_db),
           current_user: Employee = Depends(get_current_user)):
    a = svc.submit(db, current_user, answer_id, body.answers, request)
    return {"id": a.id, "status": a.status, "submitted_at": svc._iso(a.submitted_at)}


# ─────────────────────────────────────────────────────────────── HR

def _data(body: FormIn) -> dict:
    return body.model_dump(exclude_unset=True)


@router.get("/meta")
def meta(request: Request, db: Session = Depends(get_db), current_user: Employee = Depends(require_admin)):
    svc.require(db, current_user, request=request)
    return svc.meta(db)


@router.get("/forms")
def forms(request: Request, db: Session = Depends(get_db), current_user: Employee = Depends(require_admin)):
    svc.require(db, current_user, request=request)
    return [svc.form_view(db, f) for f in svc.visible_forms(db)]


@router.post("/forms", status_code=201)
def create_form(body: FormIn, request: Request, db: Session = Depends(get_db),
                current_user: Employee = Depends(require_admin)):
    svc.require(db, current_user, change=True, request=request)
    return svc.form_view(db, svc.save_form(db, current_user, _data(body), request=request))


@router.get("/forms/{form_id}")
def get_form(form_id: int, request: Request, db: Session = Depends(get_db),
             current_user: Employee = Depends(require_admin)):
    svc.require(db, current_user, request=request)
    return svc.form_view(db, svc.get_form(db, form_id))


@router.put("/forms/{form_id}")
def update_form(form_id: int, body: FormIn, request: Request, db: Session = Depends(get_db),
                current_user: Employee = Depends(require_admin)):
    svc.require(db, current_user, change=True, request=request)
    f = svc.get_form(db, form_id)
    return svc.form_view(db, svc.save_form(db, current_user, _data(body), f, request=request))


@router.post("/forms/{form_id}/ask")
def ask(form_id: int, body: AskIn, request: Request, db: Session = Depends(get_db),
        current_user: Employee = Depends(require_admin)):
    svc.require(db, current_user, change=True, request=request)
    return svc.ask_now(db, current_user, svc.get_form(db, form_id), body.employee_ids, body.note, request)


@router.get("/rounds")
def rounds(request: Request, form_id: Optional[int] = None, db: Session = Depends(get_db),
           current_user: Employee = Depends(require_admin)):
    svc.require(db, current_user, request=request)
    return svc.rounds(db, form_id)


@router.get("/rounds/{round_id}")
def round_detail(round_id: int, request: Request, db: Session = Depends(get_db),
                 current_user: Employee = Depends(require_admin)):
    svc.require(db, current_user, request=request)
    return svc.round_view(db, svc.get_round(db, round_id))


@router.post("/rounds/{round_id}/remind")
def remind(round_id: int, request: Request, db: Session = Depends(get_db),
           current_user: Employee = Depends(require_admin)):
    svc.require(db, current_user, change=True, request=request)
    return {"reminded": svc.remind_round(db, current_user, svc.get_round(db, round_id), request)}


@router.get("/answers/{answer_id}")
def answer(answer_id: int, request: Request, db: Session = Depends(get_db),
           current_user: Employee = Depends(require_admin)):
    svc.require(db, current_user, request=request)
    return svc.answer_view(db, current_user, answer_id, request)
