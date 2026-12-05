"""Phase 11 D: Day 1 (HR only).

  GET  /candidates/{cid}/hire-check         what Hire now would do: the code, what is still to do, problems
  POST /candidates/{cid}/hire               Hire now (the Day-1 job does this at 00:05 site time)
  POST /candidates/{cid}/postpone           a new joining day, with a reason; the journey moves with it
  GET  /hiring/code-series                  each company's employee code series, with the next code
  PUT  /hiring/code-series/{entity_id}      set one up / change it
  POST /hiring/tasks/{task_id}/retry        a follow-up's Retry (face enrolment)
  POST /hiring/run                          run the Day-1 job now (HR; the scheduler runs it every 5 minutes)
"""
import re
from datetime import date
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import require_admin
from app.models.candidate import Candidate
from app.models.employee import Employee
from app.models.hiring import EmployeeCodeSeries
from app.models.journey import JourneyTask
from app.services import hiring
from app.services.audit_service import log_action

router = APIRouter(tags=["Day 1"])


def _cand(db: Session, cid: int) -> Candidate:
    c = db.get(Candidate, cid)
    if c is None:
        raise HTTPException(404, "Joiner not found")
    return c


@router.get("/candidates/{cid}/hire-check")
def hire_check(cid: int, db: Session = Depends(get_db), _: Employee = Depends(require_admin)):
    return hiring.check(db, _cand(db, cid))


@router.post("/candidates/{cid}/hire")
def hire_now(cid: int, request: Request, db: Session = Depends(get_db), current_user: Employee = Depends(require_admin)):
    _cand(db, cid)
    return hiring.hire(db, cid, current_user, request)


class PostponeIn(BaseModel):
    joining_date: date
    reason: str = Field(..., max_length=300)


@router.post("/candidates/{cid}/postpone")
def postpone(cid: int, payload: PostponeIn, request: Request, db: Session = Depends(get_db),
             current_user: Employee = Depends(require_admin)):
    c = hiring.postpone(db, _cand(db, cid), payload.joining_date, payload.reason, current_user, request)
    return {"id": c.id, "status": c.status, "joining_date": c.joining_date.isoformat()}


@router.get("/hiring/code-series")
def list_series(db: Session = Depends(get_db), _: Employee = Depends(require_admin)):
    from app.models.org import LegalEntity
    rows = {s.entity_id: s for s in db.query(EmployeeCodeSeries)}
    return [hiring.series_view(rows.get(e.id), e, db=db) for e in db.query(LegalEntity).order_by(LegalEntity.name)]


class SeriesIn(BaseModel):
    prefix: str = Field(..., min_length=1, max_length=12)
    with_year: bool = True
    digits: int = Field(4, ge=2, le=8)
    next_seq: Optional[int] = Field(None, ge=1, le=99_999_999)
    is_active: bool = True

    @field_validator("prefix")
    @classmethod
    def _prefix(cls, v):
        v = (v or "").strip().upper()
        if not hiring.PREFIX_RE.match(v):
            raise ValueError("Letters and digits only, e.g. PN or DXB")
        return v


@router.put("/hiring/code-series/{entity_id}")
def set_series(entity_id: int, payload: SeriesIn, request: Request, db: Session = Depends(get_db),
               current_user: Employee = Depends(require_admin)):
    from app.models.org import LegalEntity
    ent = db.get(LegalEntity, entity_id)
    if ent is None:
        raise HTTPException(404, "Company not found")
    other = (db.query(EmployeeCodeSeries).filter(EmployeeCodeSeries.prefix == payload.prefix,
                                                 EmployeeCodeSeries.entity_id != entity_id).first())
    if other is not None:
        raise HTTPException(409, [{"loc": ["body", "prefix"], "msg": "Another company uses this prefix", "type": "value_error"}])
    s = db.query(EmployeeCodeSeries).filter(EmployeeCodeSeries.entity_id == entity_id).first()
    if s is None:
        s = EmployeeCodeSeries(entity_id=entity_id, next_seq=1, year=date.today().year)
        db.add(s)
    s.prefix, s.with_year, s.digits, s.is_active = payload.prefix, payload.with_year, payload.digits, payload.is_active
    if payload.next_seq is not None:
        s.next_seq, s.year = payload.next_seq, date.today().year
    db.flush()
    nxt = hiring.next_code(db, entity_id, take=False)
    if nxt and not re.fullmatch(r"[A-Z0-9][A-Z0-9\-_/.]{0,29}", nxt):
        raise HTTPException(422, "The codes would be too long (at most 30 characters)")
    log_action(db, "code_series_set", current_user.id, {"entity_id": entity_id, "prefix": s.prefix,
                                                        "with_year": s.with_year, "digits": s.digits, "next": nxt},
               request=request, resource_type="legal_entity", resource_id=entity_id)
    db.commit()
    return hiring.series_view(s, ent, db=db)


@router.post("/hiring/tasks/{task_id}/retry")
def retry(task_id: int, db: Session = Depends(get_db), current_user: Employee = Depends(require_admin)):
    from app.services import journeys
    t = db.get(JourneyTask, task_id)
    if t is None or not (t.config or {}).get("followup"):
        raise HTTPException(404, "Task not found")
    if t.status != "open":
        raise HTTPException(409, f"This task is already {t.status}")
    if (t.config or {}).get("action") != "retry_face":
        raise HTTPException(409, "This task has no retry; do it, then mark it done")
    t = hiring.retry_face(db, t, current_user)
    return journeys.task_view(t)


@router.post("/hiring/run")
def run_now(db: Session = Depends(get_db), _: Employee = Depends(require_admin)):
    return hiring.run_due(db)
