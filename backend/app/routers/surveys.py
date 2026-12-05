"""
Phase 16 A: surveys and eNPS (services/surveys.py has the rules; app/models/survey.py how anonymity is kept).

Everyone:
  GET  /surveys/me                       my surveys: to answer, answered, missed
  GET  /surveys/me/count                 {count}: open surveys I haven't answered (the dashboard card)
  GET  /surveys/{id}?lang=hi             one survey to answer, in my language (English when a text is missing)
  POST /surveys/{id}/answer              {answers: {question id: value}}: once; no edits after
HR (role admin):
  GET  /surveys/admin                    every survey with its response rate
  GET  /surveys/admin/templates          the ready-made pulse, eNPS and engagement surveys
  POST /surveys/admin/audience           {entity_ids, location_ids, department_ids, worker_type}: how many people
  POST /surveys/admin                    a new draft (from {template} or {questions})
  GET  /surveys/admin/{id}               the survey to edit
  PUT  /surveys/admin/{id}               a draft: everything; open: the title, the last day, WhatsApp
  DELETE /surveys/admin/{id}             a draft
  POST /surveys/admin/{id}/open          invite the audience (or schedule it for its first day)
  POST /surveys/admin/{id}/close         {stop_repeat}: a repeating survey's next round is made unless stopped
  GET  /surveys/admin/{id}/results       the results (the rule of 5 for anonymous surveys)
  GET  /surveys/admin/{id}/export        Excel (the same rule)
  POST /surveys/admin/{id}/ai-summary    themes and tone of the comments from the AI model (HR edits it)
  PUT  /surveys/admin/{id}/summary       {text}: HR's summary
  POST /surveys/admin/{id}/share         {text}: a results post to the feed

The /admin routes are declared before /{id} so "admin" is never read as a survey id.
"""
from datetime import date
from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import get_current_user, require_admin
from app.models.employee import Employee
from app.models.survey import MIN_GROUP, QUESTION_KINDS, REPEATS, SURVEY_KINDS, WORKER_TYPES, Survey
from app.services import surveys as svc

router = APIRouter(prefix="/surveys", tags=["Surveys"])


class SurveyIn(BaseModel):
    title: Optional[str] = Field(None, max_length=160)
    template: Optional[str] = None
    kind: Optional[str] = None
    intro: Optional[Any] = None
    anonymous: Optional[bool] = None
    whatsapp: Optional[bool] = None
    entity_ids: Optional[list[int]] = None
    location_ids: Optional[list[int]] = None
    department_ids: Optional[list[int]] = None
    worker_type: Optional[str] = None
    opens_on: Optional[date] = None
    closes_on: Optional[date] = None
    repeat: Optional[str] = None
    questions: Optional[list[dict]] = None


class AudienceIn(BaseModel):
    entity_ids: list[int] = []
    location_ids: list[int] = []
    department_ids: list[int] = []
    worker_type: str = "all"


class AnswerIn(BaseModel):
    answers: dict[str, Any] = {}


class CloseIn(BaseModel):
    stop_repeat: bool = False


class TextIn(BaseModel):
    text: Optional[str] = None


def _survey(db: Session, sid: int) -> Survey:
    s = db.get(Survey, sid)
    if s is None:
        raise HTTPException(404, "Survey not found")
    return s


def _body(body: BaseModel) -> dict:
    d = body.model_dump()
    if "intro" in body.model_fields_set:
        d["intro"] = body.intro
    else:
        d.pop("intro", None)
    return d


# ─────────────────────────────────────────────────────────────── everyone

@router.get("/me")
def my_surveys(db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    return svc.my_page(db, current_user)


@router.get("/me/count")
def my_count(db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    return {"count": svc.my_open_count(db, current_user)}


# ─────────────────────────────────────────────────────────────── HR (before /{sid})

@router.get("/admin")
def admin_list(db: Session = Depends(get_db), current_user: Employee = Depends(require_admin)):
    return svc.admin_list(db)


@router.get("/admin/templates")
def templates(current_user: Employee = Depends(require_admin)):
    return {"templates": svc.templates(), "kinds": list(SURVEY_KINDS), "question_kinds": list(QUESTION_KINDS),
            "repeats": list(REPEATS), "worker_types": list(WORKER_TYPES), "min_group": MIN_GROUP}


@router.post("/admin/audience")
def audience(body: AudienceIn, db: Session = Depends(get_db), current_user: Employee = Depends(require_admin)):
    return svc.audience_preview(db, body.model_dump())


@router.post("/admin", status_code=201)
def create(body: SurveyIn, request: Request, db: Session = Depends(get_db), current_user: Employee = Depends(require_admin)):
    s = svc.save_survey(db, current_user, None, _body(body), request=request)
    return svc.admin_view(db, s)


@router.get("/admin/{sid}")
def admin_get(sid: int, db: Session = Depends(get_db), current_user: Employee = Depends(require_admin)):
    return svc.admin_view(db, _survey(db, sid))


@router.put("/admin/{sid}")
def update(sid: int, body: SurveyIn, request: Request, db: Session = Depends(get_db),
           current_user: Employee = Depends(require_admin)):
    s = svc.save_survey(db, current_user, _survey(db, sid), _body(body), request=request)
    return svc.admin_view(db, s)


@router.delete("/admin/{sid}", status_code=204)
def delete(sid: int, request: Request, db: Session = Depends(get_db), current_user: Employee = Depends(require_admin)):
    svc.delete_draft(db, current_user, _survey(db, sid), request=request)
    return Response(status_code=204)


@router.post("/admin/{sid}/open")
def open_(sid: int, request: Request, db: Session = Depends(get_db), current_user: Employee = Depends(require_admin)):
    s = _survey(db, sid)
    out = svc.open_survey(db, current_user, s, request=request)
    return {**svc.admin_view(db, s), **out}


@router.post("/admin/{sid}/close")
def close(sid: int, request: Request, body: CloseIn = CloseIn(), db: Session = Depends(get_db),
          current_user: Employee = Depends(require_admin)):
    s = _survey(db, sid)
    nxt = svc.close_survey(db, s, by=current_user, stop_repeat=body.stop_repeat, request=request)
    return {**svc.admin_view(db, s), "next_round": svc.survey_row(nxt) if nxt else None}


@router.get("/admin/{sid}/results")
def results(sid: int, db: Session = Depends(get_db), current_user: Employee = Depends(require_admin)):
    return svc.results(db, _survey(db, sid))


@router.get("/admin/{sid}/export")
def export(sid: int, db: Session = Depends(get_db), current_user: Employee = Depends(require_admin)):
    s = _survey(db, sid)
    data = svc.export(db, s)
    safe = "".join(ch if ch.isalnum() else "_" for ch in s.title)[:40] or "survey"
    return Response(data, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f'attachment; filename="{safe}_results.xlsx"'})


@router.post("/admin/{sid}/ai-summary")
def ai_summary(sid: int, db: Session = Depends(get_db), current_user: Employee = Depends(require_admin)):
    return {"text": svc.ai_summary(db, current_user, _survey(db, sid))}


@router.put("/admin/{sid}/summary")
def save_summary(sid: int, body: TextIn, request: Request, db: Session = Depends(get_db),
                 current_user: Employee = Depends(require_admin)):
    s = svc.save_summary(db, current_user, _survey(db, sid), body.text, request=request)
    return {"summary": s.summary, "summary_at": svc._iso(s.summary_at)}


@router.post("/admin/{sid}/share")
def share(sid: int, request: Request, body: TextIn = TextIn(), db: Session = Depends(get_db),
          current_user: Employee = Depends(require_admin)):
    return svc.share(db, current_user, _survey(db, sid), body.text, request=request)


# ─────────────────────────────────────────────────────────────── one survey to answer

@router.get("/{sid}")
def get_one(sid: int, lang: Optional[str] = None, db: Session = Depends(get_db),
            current_user: Employee = Depends(get_current_user)):
    return svc.answer_view(db, current_user, _survey(db, sid), lang)


@router.post("/{sid}/answer")
def answer(sid: int, body: AnswerIn, db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    return svc.respond(db, current_user, _survey(db, sid), body.answers)
