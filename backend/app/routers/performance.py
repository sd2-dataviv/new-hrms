"""
Phase 15 B: performance review cycles (services/performance.py has the rules).

Everyone:
  GET  /performance/meta                         scale, statuses, potentials, PIP lengths / outcomes
  GET  /performance/me                           my reviews, peer requests to answer, my team's reviews, PIPs
  GET  /performance/forms/{id}                   one form: the self, peer, manager or HR view (server decides)
  PUT  /performance/forms/{id}/self              {ratings, goal_ratings, answers, submit}
  POST /performance/forms/{id}/peers             {peer_ids}: the person nominates (up to 5)
  POST /performance/peers/{id}/approve|reject    the manager
  PUT  /performance/peers/{id}                   {ratings, comment}: the peer answers
  POST /performance/peers/{id}/decline           the peer
  PUT  /performance/forms/{id}/manager           {ratings, answers, comment, proposed_rating, potential, submit}
  POST /performance/forms/{id}/ai-draft          a first draft of the manager's comment
  POST /performance/forms/{id}/acknowledge       {comment, disagree}: "I disagree" opens a helpdesk ticket
  POST /performance/forms/{id}/calibrate         {rating, potential, reason}: HR / the department head
  POST /performance/forms/{id}/approve|return    §78 {note}: the current stage's approver (HR may step in)
  GET  /performance/forms/{id}/versions          §78: the saved versions (HR: both parts; each author theirs)
  GET  /performance/forms/{id}/versions/compare  ?part&a&b: two versions side by side
  GET  /performance/employees/{id}/ratings       past final ratings (the person, their managers, HR)
  GET  /performance/people                       active colleagues to choose as peers
PIPs:
  GET  /performance/pips                         the team's (HR: all open)
  POST /performance/pips                         {employee_id, form_id, reason, goals, support, length_days}
  GET  /performance/pips/{id}
  POST /performance/pips/{id}/approve|reject     HR {note}
  POST /performance/pips/{id}/checkins           {note, progress}
  POST /performance/pips/{id}/outcome            {outcome, note, extend_days}
  POST /performance/pips/{id}/outcome/approve|reject   HR {note}
  POST /performance/pips/{id}/letter             HR: the PIP letter
HR:
  GET/POST /performance/templates, PUT /performance/templates/{id}
  GET/POST /performance/cycles, GET/PUT/DELETE /performance/cycles/{id}   (DELETE: drafts only)
  GET  /performance/cycles/{id}/preview          who would get a form, who is left out and why
  POST /performance/cycles/{id}/launch|release|close
  GET  /performance/cycles/{id}/calibration      the 9-box, the distribution, warnings (HR and department heads)
  GET  /performance/cycles/{id}/export           Excel
"""
from datetime import date
from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import get_current_user, require_review_hr
from app.models.employee import Employee
from app.models.performance import (DEFAULT_GUIDELINE, MAX_PEERS, MAX_STAGES, PIP_LENGTHS, PIP_OUTCOMES, PIP_PROGRESS,
                                    POTENTIALS, SCALE_5, WORKER_TYPES, ReviewCycle, ReviewTemplate)
from app.services import performance as svc

router = APIRouter(prefix="/performance", tags=["Performance"])


class TemplateIn(BaseModel):
    name: str = Field(..., max_length=120)
    kind: str = "staff"
    scale_labels: Optional[list[str]] = None
    competencies: list[dict] = []
    questions: list[dict] = []
    goals_weight: Optional[int] = None
    self_review: bool = True
    peer_feedback: Optional[bool] = None
    is_active: Optional[bool] = None
    stages: Optional[list[Any]] = None                # §78: [{name, who, people}]; left out: kept


class CycleIn(BaseModel):
    name: Optional[str] = Field(None, max_length=120)
    period_start: Optional[date] = None
    period_end: Optional[date] = None
    template_id: Optional[int] = None
    worker_template_id: Optional[int] = None
    entity_ids: list[int] = []
    location_ids: list[int] = []
    department_ids: list[int] = []
    worker_type: str = "all"
    joined_before: Optional[date] = None
    min_tenure_days: Optional[int] = Field(None, ge=0, le=3650)
    self_review: bool = True
    self_due: Optional[date] = None
    peer_due: Optional[date] = None
    manager_due: Optional[date] = None
    calibration_due: Optional[date] = None
    release_due: Optional[date] = None
    guideline: Optional[list[int]] = None


class SelfIn(BaseModel):
    ratings: dict[str, Any] = {}
    goal_ratings: dict[str, Any] = {}
    answers: dict[str, Any] = {}
    submit: bool = False


class ManagerIn(BaseModel):
    ratings: dict[str, Any] = {}
    answers: dict[str, Any] = {}
    comment: Optional[str] = Field(None, max_length=5000)
    proposed_rating: Optional[int] = None
    potential: Optional[str] = None
    submit: bool = False


class PeersIn(BaseModel):
    peer_ids: list[int] = []


class PeerAnswerIn(BaseModel):
    ratings: dict[str, Any] = {}
    comment: Optional[str] = Field(None, max_length=2000)


class AckIn(BaseModel):
    comment: Optional[str] = Field(None, max_length=2000)
    disagree: bool = False


class CalibrateIn(BaseModel):
    rating: Optional[int] = None
    potential: Optional[str] = None
    reason: Optional[str] = Field(None, max_length=500)


class ReleaseIn(BaseModel):
    include_incomplete: bool = False


class NoteIn(BaseModel):
    note: Optional[str] = Field(None, max_length=500)


class PipIn(BaseModel):
    employee_id: int
    form_id: Optional[int] = None
    reason: Optional[str] = Field(None, max_length=3000)
    goals: list[Any] = []
    support: Optional[str] = Field(None, max_length=2000)
    length_days: Optional[int] = None


class CheckinIn(BaseModel):
    note: Optional[str] = Field(None, max_length=2000)
    progress: Optional[str] = None


class OutcomeIn(BaseModel):
    outcome: Optional[str] = None
    note: Optional[str] = Field(None, max_length=3000)
    extend_days: Optional[int] = None


def _cycle(db: Session, cid: int) -> ReviewCycle:
    c = db.get(ReviewCycle, cid)
    if c is None:
        raise HTTPException(404, "Review cycle not found")
    return c


def _form_out(db: Session, f, user: Employee, role: str | None = None) -> dict:
    if role is None:
        role = svc.role_of(db, user, f)
    return svc.form_view(db, f, user, role)


# ─────────────────────────────────────────────────────────────── everyone

@router.get("/meta")
def meta(db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    return {"scale": SCALE_5, "potentials": list(POTENTIALS), "status_labels": svc.STATUS_LABEL,
            "pip_lengths": list(PIP_LENGTHS), "pip_outcomes": svc.OUTCOME_LABEL, "pip_progress": list(PIP_PROGRESS),
            "worker_types": list(WORKER_TYPES), "guideline": DEFAULT_GUIDELINE, "max_peers": MAX_PEERS,
            "stage_who": svc.STAGE_WHO_LABEL, "max_stages": MAX_STAGES,
            "is_hr": svc.is_hr(current_user), "heads_departments": bool(svc.headed_departments(db, current_user))}


@router.get("/me")
def me(db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    return svc.my_page(db, current_user)


@router.get("/people")
def people(q: Optional[str] = None, db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    rows = db.query(Employee).filter(Employee.is_active == True, Employee.id != current_user.id)  # noqa: E712
    if q and q.strip():
        rows = rows.filter(Employee.name.ilike(f"%{q.strip()[:40]}%"))
    return [{"id": e.id, "name": e.name, "designation": e.designation, "department": e.department,
             "employee_code": e.employee_code} for e in rows.order_by(Employee.name).limit(50)]


@router.get("/forms/{fid}")
def form(fid: int, db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    f, role = svc.get_form(db, current_user, fid)
    return svc.form_view(db, f, current_user, role)


@router.put("/forms/{fid}/self")
def save_self(fid: int, body: SelfIn, request: Request, db: Session = Depends(get_db),
              current_user: Employee = Depends(get_current_user)):
    f, _ = svc.get_form(db, current_user, fid)
    svc.save_self(db, current_user, f, body.model_dump(), body.submit, request=request)
    return _form_out(db, f, current_user)


@router.post("/forms/{fid}/peers")
def nominate(fid: int, body: PeersIn, db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    f, _ = svc.get_form(db, current_user, fid)
    svc.nominate(db, current_user, f, body.peer_ids)
    return _form_out(db, f, current_user)


@router.post("/peers/{pid}/approve")
def approve_peer(pid: int, db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    r = svc.decide_peer(db, current_user, svc._peer(db, pid), True)
    return {"id": r.id, "status": r.status}


@router.post("/peers/{pid}/reject")
def reject_peer(pid: int, body: Optional[NoteIn] = None, db: Session = Depends(get_db),
                current_user: Employee = Depends(get_current_user)):
    r = svc.decide_peer(db, current_user, svc._peer(db, pid), False)
    return {"id": r.id, "status": r.status}


@router.put("/peers/{pid}")
def answer_peer(pid: int, body: PeerAnswerIn, db: Session = Depends(get_db),
                current_user: Employee = Depends(get_current_user)):
    r = svc.answer_peer(db, current_user, svc._peer(db, pid), body.ratings, body.comment)
    return {"id": r.id, "status": r.status}


@router.post("/peers/{pid}/decline")
def decline_peer(pid: int, db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    r = svc.decline_peer(db, current_user, svc._peer(db, pid))
    return {"id": r.id, "status": r.status}


@router.put("/forms/{fid}/manager")
def save_manager(fid: int, body: ManagerIn, request: Request, db: Session = Depends(get_db),
                 current_user: Employee = Depends(get_current_user)):
    f, _ = svc.get_form(db, current_user, fid)
    svc.save_manager(db, current_user, f, body.model_dump(), body.submit, request=request)
    return _form_out(db, f, current_user)


@router.post("/forms/{fid}/ai-draft")
def ai_draft(fid: int, db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    f, _ = svc.get_form(db, current_user, fid)
    return {"text": svc.ai_draft(db, current_user, f)}


@router.post("/forms/{fid}/acknowledge")
def acknowledge(fid: int, body: AckIn, db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    f, _ = svc.get_form(db, current_user, fid)
    svc.acknowledge(db, current_user, f, body.comment, body.disagree)
    return _form_out(db, f, current_user)


@router.post("/forms/{fid}/calibrate")
def calibrate(fid: int, body: CalibrateIn, request: Request, db: Session = Depends(get_db),
              current_user: Employee = Depends(get_current_user)):
    f, _ = svc.get_form(db, current_user, fid)
    svc.calibrate(db, current_user, f, body.rating, body.potential, body.reason, request=request)
    return _form_out(db, f, current_user)


@router.post("/forms/{fid}/approve")
def approve_stage(fid: int, request: Request, body: Optional[NoteIn] = None, db: Session = Depends(get_db),
                  current_user: Employee = Depends(get_current_user)):
    f, _ = svc.get_form(db, current_user, fid)
    svc.decide_stage(db, current_user, f, True, body.note if body else None, request=request)
    return _form_out(db, f, current_user)


@router.post("/forms/{fid}/return")
def return_stage(fid: int, request: Request, body: Optional[NoteIn] = None, db: Session = Depends(get_db),
                 current_user: Employee = Depends(get_current_user)):
    f, _ = svc.get_form(db, current_user, fid)
    svc.decide_stage(db, current_user, f, False, body.note if body else None, request=request)
    return _form_out(db, f, current_user)


@router.get("/forms/{fid}/versions")
def form_versions(fid: int, db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    f, _ = svc.get_form(db, current_user, fid)
    return svc.versions(db, current_user, f)


@router.get("/forms/{fid}/versions/compare")
def compare_versions(fid: int, part: str = Query(...), a: int = Query(...), b: int = Query(...),
                     db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    f, _ = svc.get_form(db, current_user, fid)
    return svc.compare_versions(db, current_user, f, part, a, b)


@router.get("/employees/{emp_id}/ratings")
def employee_ratings(emp_id: int, db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    if not svc.may_see_employee(db, current_user, emp_id):
        raise HTTPException(404, "Employee not found")
    return svc.employee_ratings(db, emp_id)


# ─────────────────────────────────────────────────────────────── PIPs

@router.get("/pips")
def pips(db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    return [svc.pip_row(p) for p in svc.team_pips(db, current_user)]


@router.post("/pips", status_code=201)
def start_pip(body: PipIn, db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    p = svc.start_pip(db, current_user, body.employee_id, body.model_dump())
    return svc.pip_view(db, p, current_user, svc.pip_role(db, current_user, p))


@router.get("/pips/{pid}")
def pip(pid: int, db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    p, role = svc.get_pip(db, current_user, pid)
    return svc.pip_view(db, p, current_user, role)


@router.post("/pips/{pid}/approve")
def approve_pip(pid: int, body: Optional[NoteIn] = None, db: Session = Depends(get_db),
                current_user: Employee = Depends(require_review_hr)):
    p, role = svc.get_pip(db, current_user, pid)
    svc.approve_pip(db, current_user, p, body.note if body else None)
    return svc.pip_view(db, p, current_user, role)


@router.post("/pips/{pid}/reject")
def reject_pip(pid: int, body: Optional[NoteIn] = None, db: Session = Depends(get_db),
               current_user: Employee = Depends(require_review_hr)):
    p, role = svc.get_pip(db, current_user, pid)
    svc.reject_pip(db, current_user, p, body.note if body else None)
    return svc.pip_view(db, p, current_user, role)


@router.post("/pips/{pid}/checkins")
def checkin(pid: int, body: CheckinIn, db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    p, role = svc.get_pip(db, current_user, pid)
    svc.add_checkin(db, current_user, p, body.note, body.progress)
    return svc.pip_view(db, p, current_user, role)


@router.post("/pips/{pid}/outcome")
def outcome(pid: int, body: OutcomeIn, db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    p, role = svc.get_pip(db, current_user, pid)
    if body.outcome not in PIP_OUTCOMES:
        raise svc._err("outcome", "Successful, extended or not successful")
    svc.set_outcome(db, current_user, p, body.outcome, body.note, body.extend_days)
    return svc.pip_view(db, p, current_user, role)


@router.post("/pips/{pid}/outcome/approve")
def approve_outcome(pid: int, body: Optional[NoteIn] = None, db: Session = Depends(get_db),
                    current_user: Employee = Depends(require_review_hr)):
    p, role = svc.get_pip(db, current_user, pid)
    svc.decide_outcome(db, current_user, p, True, body.note if body else None)
    return svc.pip_view(db, p, current_user, role)


@router.post("/pips/{pid}/outcome/reject")
def reject_outcome(pid: int, body: Optional[NoteIn] = None, db: Session = Depends(get_db),
                   current_user: Employee = Depends(require_review_hr)):
    p, role = svc.get_pip(db, current_user, pid)
    svc.decide_outcome(db, current_user, p, False, body.note if body else None)
    return svc.pip_view(db, p, current_user, role)


@router.post("/pips/{pid}/letter")
def pip_letter(pid: int, request: Request, db: Session = Depends(get_db), current_user: Employee = Depends(require_review_hr)):
    p, role = svc.get_pip(db, current_user, pid)
    svc.pip_letter(db, current_user, p, request)
    return svc.pip_view(db, p, current_user, role)


# ─────────────────────────────────────────────────────────────── HR: templates and cycles

@router.get("/templates")
def list_templates(db: Session = Depends(get_db), current_user: Employee = Depends(require_review_hr)):
    return [svc.template_view(t) for t in svc.templates(db, all_=True)]


@router.post("/templates", status_code=201)
def create_template(body: TemplateIn, request: Request, db: Session = Depends(get_db),
                    current_user: Employee = Depends(require_review_hr)):
    t = svc.save_template(db, current_user, None, body.model_dump())
    svc._audit(db, "review_template_created", current_user.id, {"template_id": t.id, "name": t.name}, request=request)
    return svc.template_view(t)


@router.put("/templates/{tid}")
def update_template(tid: int, body: TemplateIn, request: Request, db: Session = Depends(get_db),
                    current_user: Employee = Depends(require_review_hr)):
    t = db.get(ReviewTemplate, tid)
    if t is None:
        raise HTTPException(404, "Template not found")
    svc.save_template(db, current_user, t, body.model_dump())
    svc._audit(db, "review_template_changed", current_user.id, {"template_id": t.id, "name": t.name}, request=request)
    return svc.template_view(t)


@router.get("/cycles")
def list_cycles(db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    if not (svc.is_hr(current_user) or svc.headed_departments(db, current_user)):
        raise HTTPException(403, "HR runs the review cycles")
    rows = db.query(ReviewCycle).order_by(ReviewCycle.id.desc()).limit(200).all()
    if not svc.is_hr(current_user):
        rows = [c for c in rows if c.status in ("calibration", "open")]
    return [svc.cycle_view(db, c) for c in rows]


@router.post("/cycles", status_code=201)
def create_cycle(body: CycleIn, request: Request, db: Session = Depends(get_db), current_user: Employee = Depends(require_review_hr)):
    c = svc.save_cycle(db, current_user, None, body.model_dump())
    svc._audit(db, "review_cycle_created", current_user.id, {"cycle_id": c.id, "name": c.name}, request=request)
    return svc.cycle_view(db, c)


@router.get("/cycles/{cid}")
def get_cycle(cid: int, db: Session = Depends(get_db), current_user: Employee = Depends(require_review_hr)):
    return svc.cycle_view(db, _cycle(db, cid), with_forms=True)


@router.put("/cycles/{cid}")
def update_cycle(cid: int, body: CycleIn, request: Request, db: Session = Depends(get_db),
                 current_user: Employee = Depends(require_review_hr)):
    changes = body.model_dump(exclude_unset=True)
    c = svc.save_cycle(db, current_user, _cycle(db, cid), changes)
    svc._audit(db, "review_cycle_changed", current_user.id,
               {"cycle_id": c.id, "name": c.name, "fields": sorted(changes)}, request=request)
    return svc.cycle_view(db, c, with_forms=True)


@router.delete("/cycles/{cid}", status_code=204)
def delete_cycle(cid: int, request: Request, db: Session = Depends(get_db), current_user: Employee = Depends(require_review_hr)):
    svc.delete_cycle(db, current_user, _cycle(db, cid), request=request)
    return Response(status_code=204)


@router.get("/cycles/{cid}/preview")
def preview(cid: int, db: Session = Depends(get_db), current_user: Employee = Depends(require_review_hr)):
    return svc.preview(db, _cycle(db, cid))


@router.post("/cycles/{cid}/launch")
def launch(cid: int, db: Session = Depends(get_db), current_user: Employee = Depends(require_review_hr)):
    c = _cycle(db, cid)
    out = svc.launch(db, current_user, c)
    return {**svc.cycle_view(db, c, with_forms=True), "launched": out["forms"]}


@router.get("/cycles/{cid}/calibration")
def calibration(cid: int, db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    if not (svc.is_hr(current_user) or svc.headed_departments(db, current_user)):
        raise HTTPException(403, "HR and department heads calibrate")
    return svc.calibration_view(db, current_user, _cycle(db, cid))


@router.post("/cycles/{cid}/release")
def release(cid: int, request: Request, body: Optional[ReleaseIn] = None, db: Session = Depends(get_db),
            current_user: Employee = Depends(require_review_hr)):
    c = _cycle(db, cid)
    out = svc.release(db, current_user, c, bool(body and body.include_incomplete), request=request)
    return {**svc.cycle_view(db, c, with_forms=True), **out}


@router.post("/cycles/{cid}/close")
def close(cid: int, request: Request, db: Session = Depends(get_db), current_user: Employee = Depends(require_review_hr)):
    c = svc.close(db, current_user, _cycle(db, cid))
    svc._audit(db, "review_cycle_closed", current_user.id, {"cycle_id": c.id, "name": c.name}, request=request)
    return svc.cycle_view(db, c, with_forms=True)


@router.get("/cycles/{cid}/export")
def export(cid: int, db: Session = Depends(get_db), current_user: Employee = Depends(require_review_hr)):
    c = _cycle(db, cid)
    data = svc.export(db, c)
    safe = "".join(ch if ch.isalnum() else "_" for ch in c.name)[:40] or "reviews"
    return Response(data, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f'attachment; filename="{safe}.xlsx"'})
