"""
Phase 15 D: job changes, pay grades and pay revision cycles.

Job changes (HR, and managers for their direct reports):
  GET    /job-changes/options                  what the propose form offers (people, grades, sites, ...)
  GET    /job-changes?status=&employee_id=     HR: everyone in scope; a manager: their team and their own proposals
  POST   /job-changes                          {employee_id, kind, effective_date, after: {...}, reason}
  GET    /job-changes/{id}
  POST   /job-changes/{id}/approve             HR (not their own); a dated-today-or-earlier change applies at once
  POST   /job-changes/{id}/reject              HR {reason} (the Inbox sends {note})
  POST   /job-changes/{id}/cancel              the proposer or HR (pending); HR (approved, not yet in effect)
  GET    /job-changes/employee/{id}            the timeline: the person, their manager, HR
Pay grades:
  GET    /pay-grades                           HR and managers
  POST   /pay-grades, PUT /pay-grades/{id}     HR
Pay revisions:
  GET    /pay-revisions                        HR: all; managers: cycles with their team in them
  GET    /pay-revisions/review-cycles          released review cycles (15 B) to take ratings from
  POST   /pay-revisions                        HR (a draft; the lines are made)
  GET    /pay-revisions/{id}                   the worksheet (managers: their team's lines)
  PUT    /pay-revisions/{id}                   HR (draft: everything; later: budget and matrix)
  POST   /pay-revisions/{id}/open | review | back | approve      HR
  PUT    /pay-revisions/{id}/lines/{line_id}   a manager (their team, open) or HR
  GET    /pay-revisions/{id}/export            the worksheet as Excel
"""
from datetime import date
from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import ensure_hr_area, get_current_user, require_admin, require_pay_hr
from app.models.employee import Employee
from app.models.job import JobChange, PayGrade, PayRevision, PayRevisionLine
from app.services import job_changes as svc
from app.services import pay_revision as rev_svc
from app.services.audit_service import log_action

router = APIRouter(tags=["Job changes and pay"])


class ProposeIn(BaseModel):
    employee_id: int
    kind: str = Field(..., max_length=20)
    effective_date: Optional[date] = None
    after: dict[str, Any] = {}
    reason: Optional[str] = Field(None, max_length=500)


class ReasonIn(BaseModel):
    reason: Optional[str] = Field(None, max_length=300)
    note: Optional[str] = Field(None, max_length=300)      # the Inbox sends "note"


class GradeIn(BaseModel):
    name: Optional[str] = Field(None, max_length=60)
    entity_id: Optional[int] = None
    currency: Optional[str] = Field(None, max_length=3)
    min_pay: Optional[float] = None
    mid_pay: Optional[float] = None
    max_pay: Optional[float] = None
    is_active: Optional[bool] = None
    level: Optional[int] = Field(None, ge=0, le=99)        # §80: seniority


class RevisionIn(BaseModel):
    name: Optional[str] = Field(None, max_length=120)
    entity_id: Optional[int] = None
    effective_date: Optional[date] = None
    budget_kind: Optional[str] = None
    budget_value: Optional[float] = None
    filters: Optional[dict[str, Any]] = None
    exclude_notice: Optional[bool] = None
    review_cycle_id: Optional[int] = None
    matrix: Optional[dict[str, Any]] = None


class LineIn(BaseModel):
    proposed_pct: Optional[float] = None
    new_pay: Optional[float] = None
    new_grade_id: Optional[int] = None
    new_designation: Optional[str] = Field(None, max_length=100)
    bonus: Optional[float] = None
    bonus_month: Optional[str] = Field(None, max_length=7)       # "YYYY-MM"
    comment: Optional[str] = Field(None, max_length=300)


# ─────────────────────────────────────────────────────────────── job changes

def _change(db: Session, user: Employee, cid: int) -> JobChange:
    jc = db.get(JobChange, cid)
    if jc is None or not svc.can_view(db, user, jc.employee_id) or (
            user.id == jc.employee_id and user.role != "admin" and jc.status not in ("approved", "applied")):
        raise HTTPException(404, "Job change not found")
    return jc


@router.get("/job-changes/options")
def options(db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    if current_user.role not in ("admin", "manager"):
        raise HTTPException(403, "HR and managers propose job changes")
    return svc.options(db, current_user)


@router.get("/job-changes")
def listing(status: Optional[str] = "pending", employee_id: Optional[int] = None, db: Session = Depends(get_db),
            current_user: Employee = Depends(get_current_user)):
    if current_user.role not in ("admin", "manager"):
        raise HTTPException(403, "HR and managers see job changes; your own history is on My profile")
    return svc.listing(db, current_user, status, employee_id)


@router.post("/job-changes", status_code=201)
def propose(body: ProposeIn, request: Request, db: Session = Depends(get_db),
            current_user: Employee = Depends(get_current_user)):
    emp = db.get(Employee, body.employee_id)
    if emp is None:
        raise HTTPException(404, "Employee not found")
    if svc.PAY_FIELDS_SET & set(body.after or {}) or body.kind == "pay_change":      # Phase 17 C
        ensure_hr_area(current_user, "pay", db, request, subject_id=-1)
    jc = svc.propose(db, current_user, emp, body.kind, body.effective_date, body.after, body.reason, request)
    return svc.change_view(db, jc, current_user)


@router.get("/job-changes/employee/{employee_id}")
def timeline(employee_id: int, db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    emp = db.get(Employee, employee_id)
    if emp is None:
        raise HTTPException(404, "Employee not found")
    return svc.timeline(db, current_user, emp)


@router.get("/job-changes/{cid}")
def one(cid: int, db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    return svc.change_view(db, _change(db, current_user, cid), current_user)


@router.post("/job-changes/{cid}/approve")
def approve(cid: int, request: Request, db: Session = Depends(get_db), current_user: Employee = Depends(require_admin)):
    jc = _change(db, current_user, cid)
    if svc.PAY_FIELDS_SET & set(jc.after or {}):                     # Phase 17 C: a pay change needs pay access
        ensure_hr_area(current_user, "pay", db, request)
    return svc.change_view(db, svc.approve(db, current_user, jc, request), current_user)


@router.post("/job-changes/{cid}/reject")
def reject(cid: int, body: ReasonIn, request: Request, db: Session = Depends(get_db),
           current_user: Employee = Depends(require_admin)):
    jc = svc.reject(db, current_user, _change(db, current_user, cid), body.reason or body.note, request)
    return svc.change_view(db, jc, current_user)


@router.post("/job-changes/{cid}/cancel")
def cancel(cid: int, request: Request, db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    return svc.change_view(db, svc.cancel(db, current_user, _change(db, current_user, cid), request), current_user)


# ─────────────────────────────────────────────────────────────── pay grades

@router.get("/pay-grades")
def grades(include_inactive: bool = False, db: Session = Depends(get_db),
           current_user: Employee = Depends(get_current_user)):
    if current_user.role not in ("admin", "manager"):
        raise HTTPException(403, "HR and managers see the pay grades")
    ensure_hr_area(current_user, "pay", db)                           # Phase 17 C
    return svc.grades(db, include_inactive and current_user.role == "admin")


@router.post("/pay-grades", status_code=201)
def create_grade(body: GradeIn, db: Session = Depends(get_db), current_user: Employee = Depends(require_pay_hr)):
    return svc.grade_view(svc.save_grade(db, current_user, body.model_dump(exclude_unset=True)))


@router.put("/pay-grades/{gid}")
def update_grade(gid: int, body: GradeIn, db: Session = Depends(get_db), current_user: Employee = Depends(require_pay_hr)):
    g = db.get(PayGrade, gid)
    if g is None:
        raise HTTPException(404, "Pay grade not found")
    return svc.grade_view(svc.save_grade(db, current_user, body.model_dump(exclude_unset=True), g))


# ─────────────────────────────────────────────────────────────── pay revisions

def _revision(db: Session, user: Employee, rid: int) -> PayRevision:
    rev = db.get(PayRevision, rid)
    if rev is None or (user.role != "admin" and (user.role != "manager" or rev.status == "draft"
                                                 or not rev_svc.visible_lines(db, user, rev))):
        raise HTTPException(404, "Pay revision not found")
    ensure_hr_area(user, "pay", db)                                   # Phase 17 C: pay revisions are pay
    return rev


@router.get("/pay-revisions")
def revisions(db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    if current_user.role not in ("admin", "manager"):
        raise HTTPException(403, "HR and managers see pay revisions")
    ensure_hr_area(current_user, "pay", db)                           # Phase 17 C
    return rev_svc.listing(db, current_user)


@router.get("/pay-revisions/review-cycles")
def review_cycles(db: Session = Depends(get_db), current_user: Employee = Depends(require_pay_hr)):
    return rev_svc.released_cycles(db)


@router.post("/pay-revisions", status_code=201)
def create_revision(body: RevisionIn, request: Request, db: Session = Depends(get_db),
                    current_user: Employee = Depends(require_pay_hr)):
    rev = rev_svc.create(db, current_user, body.model_dump(exclude_unset=True))
    return rev_svc.revision_view(db, rev, current_user)


@router.get("/pay-revisions/{rid}")
def revision(rid: int, db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    return rev_svc.revision_view(db, _revision(db, current_user, rid), current_user)


@router.put("/pay-revisions/{rid}")
def update_revision(rid: int, body: RevisionIn, db: Session = Depends(get_db),
                    current_user: Employee = Depends(require_pay_hr)):
    rev = rev_svc.update(db, current_user, _revision(db, current_user, rid), body.model_dump(exclude_unset=True))
    return rev_svc.revision_view(db, rev, current_user)


@router.post("/pay-revisions/{rid}/{step}")
def revision_step(rid: int, step: str, request: Request, db: Session = Depends(get_db),
                  current_user: Employee = Depends(require_pay_hr)):
    rev = _revision(db, current_user, rid)
    fn = {"open": rev_svc.open_, "review": rev_svc.to_review, "back": rev_svc.back_to_open}.get(step)
    if step == "approve":
        rev = rev_svc.approve(db, current_user, rev, request)
    elif fn is not None:
        rev = fn(db, current_user, rev)
    else:
        raise HTTPException(404, "Unknown step")
    log_action(db, f"pay_revision_{step}", current_user.id, {"revision_id": rev.id, "status": rev.status},
               request=request, resource_type="pay_revision", resource_id=rev.id)
    return rev_svc.revision_view(db, rev, current_user)


@router.put("/pay-revisions/{rid}/lines/{line_id}")
def set_line(rid: int, line_id: int, body: LineIn, db: Session = Depends(get_db),
             current_user: Employee = Depends(get_current_user)):
    rev = _revision(db, current_user, rid)
    line = db.get(PayRevisionLine, line_id)
    if line is None or line.revision_id != rev.id or line not in rev_svc.visible_lines(db, current_user, rev):
        raise HTTPException(404, "Line not found")
    rev_svc.set_line(db, current_user, rev, line, body.model_dump(exclude_unset=True))
    db.refresh(rev)
    return rev_svc.revision_view(db, rev, current_user)


@router.get("/pay-revisions/{rid}/export")
def export(rid: int, request: Request, db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    import re

    from app.services import excel
    rev = _revision(db, current_user, rid)
    data = rev_svc.export(db, current_user, rev)
    log_action(db, "pay_revision_exported", current_user.id, {"revision_id": rev.id}, request=request,
               resource_type="pay_revision", resource_id=rev.id)
    name = re.sub(r"[^A-Za-z0-9]+", "_", rev.name).strip("_") or "pay_revision"
    return Response(data, media_type=excel.XLSX, headers={"Content-Disposition": f'attachment; filename="{name}.xlsx"'})
