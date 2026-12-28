"""Phase 12: probation and confirmation.

  GET  /probation                           people on probation: ?view=ending|overdue|extended|decisions|all&days=30
                                            (HR: everyone; a manager: their team)
  GET  /probation/me                        my status, end date, outcomes and letters (no ratings)
  GET  /probation/employees/{id}            one person's probation (HR / their manager)
  POST /probation/employees/{id}/start      put them on probation (HR), from {start_date} or their joining day
  GET  /probation/reviews/{id}              a check-in or the decision, with the attendance summary
  POST /probation/reviews/{id}/submit       a check-in: {ratings:{attendance,skill,safety,behaviour}, comment, answers}
  POST /probation/reviews/{id}/recommend    the decision: {outcome, reason, extend_days}
  POST /probation/decisions/{id}/approve    HR: {note}
  POST /probation/decisions/{id}/reject     HR sends it back: {note}
  GET  /probation/policies                  HR: one per company (and employment type)
  PUT  /probation/policies/{entity_id}      HR
  POST /probation/run                       HR: the daily job now
"""
from datetime import date, timedelta
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import get_current_user, require_admin
from app.models.employee import Employee
from app.models.probation import ProbationDecision, ProbationPolicy, ProbationReview
from app.services import probation as svc
from app.services.audit_service import log_action

router = APIRouter(prefix="/probation", tags=["Probation"])


def _emp(db: Session, eid: int, user: Employee) -> Employee:
    e = db.get(Employee, eid)
    if e is None or not svc.may_review(db, user, e):
        raise HTTPException(404, "Employee not found")
    return e


def _scope(db: Session, user: Employee):
    q = db.query(Employee).filter(Employee.is_active == True)  # noqa: E712
    if not svc.is_hr(user):
        from app.core.dependencies import team_member_ids
        ids = team_member_ids(user, db)
        if not ids:
            return None
        q = q.filter(Employee.id.in_(ids))
    return q


@router.get("")
def list_probation(view: Literal["ending", "overdue", "extended", "decisions", "all"] = "all", days: int = Query(30, ge=1, le=365),
                   db: Session = Depends(get_db), user: Employee = Depends(get_current_user)):
    q = _scope(db, user)
    if q is None:
        if user.role == "employee":
            raise HTTPException(403, "Only HR and managers see probations")
        return {"items": [], "counts": {}}
    today = date.today()
    people = q.filter(Employee.employment_status == "probation").all()
    ids = [e.id for e in people]
    open_rows = (db.query(ProbationReview).filter(ProbationReview.employee_id.in_(ids), ProbationReview.status == "open")
                 .order_by(ProbationReview.due_date).all()) if ids else []
    pending = {d.employee_id for d in db.query(ProbationDecision).filter(ProbationDecision.employee_id.in_(ids),
                                                                          ProbationDecision.status == "pending_hr")} if ids else set()
    nxt, late = {}, {}
    for r in open_rows:
        nxt.setdefault(r.employee_id, r)
        if r.due_date < today:
            late[r.employee_id] = late.get(r.employee_id, 0) + 1
    soon = today + timedelta(days=max(1, min(days, 365)))

    def row(e):
        r = nxt.get(e.id)
        return {"id": e.id, "name": e.name, "employee_code": e.employee_code, "designation": e.designation,
                "department": e.department, "manager_id": e.reporting_manager_id,
                "joined": svc._start_of(e).isoformat() if e.join_date else None,
                "probation_end": e.probation_end.isoformat() if e.probation_end else None,
                "extended_days": e.probation_extended_days or 0, "overdue": late.get(e.id, 0),
                "awaiting_hr": e.id in pending,
                "next": {"id": r.id, "kind": r.kind, "day_no": r.day_no, "due_date": r.due_date.isoformat()} if r else None}
    tests = {"ending": lambda e: e.probation_end and e.probation_end <= soon, "overdue": lambda e: late.get(e.id),
             "extended": lambda e: (e.probation_extended_days or 0) > 0, "decisions": lambda e: e.id in pending,
             "all": lambda e: True}
    counts = {k: sum(1 for e in people if t(e)) for k, t in tests.items()}
    items = sorted((row(e) for e in people if tests[view](e)), key=lambda x: (x["probation_end"] or "9999", x["name"]))
    return {"items": items, "counts": counts}


@router.get("/me")
def mine(db: Session = Depends(get_db), user: Employee = Depends(get_current_user)):
    return svc.employee_view(db, user, full=False)


@router.get("/employees/{eid}")
def one(eid: int, db: Session = Depends(get_db), user: Employee = Depends(get_current_user)):
    if eid == user.id and not svc.is_hr(user):
        return svc.employee_view(db, user, full=False)
    return svc.employee_view(db, _emp(db, eid, user), full=True)


class StartIn(BaseModel):
    start_date: Optional[date] = None


@router.post("/employees/{eid}/start")
def start(eid: int, payload: StartIn, request: Request, db: Session = Depends(get_db), user: Employee = Depends(require_admin)):
    e = _emp(db, eid, user)
    if payload.start_date and payload.start_date > date.today() + timedelta(days=60):
        raise svc._err("start_date", "At most 60 days ahead")
    svc.start(db, e, payload.start_date)
    log_action(db, "probation_started", user.id, {"employee_id": e.id, "until": e.probation_end.isoformat()},
               request=request, resource_type="employee", resource_id=e.id)
    return svc.employee_view(db, e, full=True)


@router.get("/reviews/{rid}")
def review(rid: int, db: Session = Depends(get_db), user: Employee = Depends(get_current_user)):
    return svc.review_view(db, svc._review(db, rid, user))


class CheckinIn(BaseModel):
    ratings: dict = Field(default_factory=dict)
    comment: Optional[str] = Field(None, max_length=1000)
    answers: Optional[dict] = None


@router.post("/reviews/{rid}/submit")
def submit(rid: int, payload: CheckinIn, db: Session = Depends(get_db), user: Employee = Depends(get_current_user)):
    return svc.review_view(db, svc.submit_checkin(db, rid, user, payload.ratings, payload.comment, payload.answers))


class RecommendIn(BaseModel):
    outcome: Literal["confirm", "extend", "not_confirmed"]
    reason: Optional[str] = Field(None, max_length=1000)
    extend_days: Optional[int] = None


@router.post("/reviews/{rid}/recommend")
def recommend(rid: int, payload: RecommendIn, request: Request, db: Session = Depends(get_db),
              user: Employee = Depends(get_current_user)):
    d = svc.recommend(db, rid, user, payload.outcome, payload.reason, payload.extend_days, request)
    return svc.decision_view(d)


class NoteIn(BaseModel):
    note: Optional[str] = Field(None, max_length=500)


@router.post("/decisions/{did}/approve")
def approve(did: int, request: Request, payload: NoteIn = NoteIn(), db: Session = Depends(get_db),
            user: Employee = Depends(require_admin)):
    return svc.decision_view(svc.approve(db, did, user, payload.note, request))


@router.post("/decisions/{did}/reject")
def reject(did: int, payload: NoteIn, db: Session = Depends(get_db), user: Employee = Depends(require_admin)):
    return svc.decision_view(svc.send_back(db, did, user, payload.note or ""))


@router.get("/policies")
def policies(db: Session = Depends(get_db), _: Employee = Depends(require_admin)):
    from app.models.org import LegalEntity
    ents = {e.id: e for e in db.query(LegalEntity)}
    rows = db.query(ProbationPolicy).order_by(ProbationPolicy.entity_id, ProbationPolicy.employment_type).all()
    have = {p.entity_id for p in rows if p.employment_type is None}
    out = [svc.policy_view(p, ents.get(p.entity_id)) for p in rows]
    for e in ents.values():                                # a company without one: its country's default
        if e.id not in have:
            out.append({**_default_for(e), "default": True})
    return sorted(out, key=lambda p: (p["entity"] or "", p["employment_type"] or ""))


def _default_for(ent) -> dict:
    from app.models.probation import COUNTRY_DEFAULTS, DEFAULT_CHECKINS
    length, ext, notice = COUNTRY_DEFAULTS.get(ent.country or "IN", (180, 90, 15))
    return svc.policy_view(ProbationPolicy(entity_id=ent.id, length_days=length, checkin_days=list(DEFAULT_CHECKINS),
                                           max_extension_days=ext, notice_days=notice, decision_lead_days=7,
                                           leave_after_confirmation=False, loans_after_confirmation=False,
                                           is_active=True), ent)


class PolicyIn(BaseModel):
    employment_type: Optional[Literal["full_time", "part_time", "contract", "intern"]] = None
    length_days: int = Field(..., ge=7, le=730)
    checkin_days: list[int] = Field(default_factory=lambda: [30, 60, 90])
    max_extension_days: int = Field(0, ge=0, le=365)
    notice_days: int = Field(0, ge=0, le=180)
    decision_lead_days: int = Field(7, ge=0, le=60)
    early_reminder_days: int = Field(0, ge=0, le=60)          # §77: 0 = off
    leave_after_confirmation: bool = False
    loans_after_confirmation: bool = False
    is_active: bool = True

    @field_validator("checkin_days")
    @classmethod
    def _days(cls, v):
        v = sorted({int(x) for x in v})
        if any(x < 1 or x > 730 for x in v) or len(v) > 12:
            raise ValueError("Days after joining, 1 to 730, at most 12")
        return v


@router.put("/policies/{entity_id}")
def set_policy(entity_id: int, payload: PolicyIn, request: Request, db: Session = Depends(get_db),
               user: Employee = Depends(require_admin)):
    from app.models.org import LegalEntity
    ent = db.get(LegalEntity, entity_id)
    if ent is None:
        raise HTTPException(404, "Company not found")
    if any(d >= payload.length_days for d in payload.checkin_days):
        raise svc._err("checkin_days", f"Each check-in must fall before day {payload.length_days} (the end)")
    p = (db.query(ProbationPolicy).filter(ProbationPolicy.entity_id == entity_id,
                                          ProbationPolicy.employment_type == payload.employment_type).first())
    if p is None:
        p = ProbationPolicy(entity_id=entity_id, employment_type=payload.employment_type)
        db.add(p)
    for k, v in payload.model_dump().items():
        setattr(p, k, v)
    log_action(db, "probation_policy_set", user.id, {"entity_id": entity_id, **payload.model_dump()},
               request=request, resource_type="legal_entity", resource_id=entity_id)
    db.commit()
    db.refresh(p)
    return svc.policy_view(p, ent)


@router.post("/run")
def run_now(db: Session = Depends(get_db), _: Employee = Depends(require_admin)):
    return svc.run_daily(db)
