"""Internships and apprenticeships (roadmap §11).

  GET  /internships                     ?status=open|ended|all&track=&ending_days=  (HR: all; mentor / manager: theirs)
  GET  /internships/me                  my internship (dates, mentor, goals, outcome; no ratings)
  GET  /internships/me/can-list         {list}: whether GET /internships answers me
  POST /internships                     HR: start one for an employee {employee_id, track, start_date, end_date, ...}
  GET  /internships/{id}
  PUT  /internships/{id}                HR: dates (an extension needs a reason), mentor, stipend, college, contract
  PUT  /internships/{id}/goals          the mentor / HR: {goals: [title, ...]}
  POST /internships/reviews/{rid}       the mentor: {ratings, goals: {goal_id: outcome}, comment}
  POST /internships/{id}/complete       HR: completed; the certificate is released
  POST /internships/{id}/end            HR: {reason, certificate}
  POST /internships/{id}/convert        HR: offer a job {joining_date, designation, department, employment_type}
  GET  /internships/rules/{entity_id}   HR: the company's stipend deductions and intern leave
  PUT  /internships/rules/{entity_id}
  GET  /internships/apprentice-seats    HR: per site, the workforce, apprentices and the quota band
  PUT  /internships/apprentice-seats/{location_id}   HR: {quota_percent, stipend_floors}
  POST /internships/run                 HR: the daily job now
"""
from datetime import date, timedelta
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, EmailStr, Field, field_validator
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import ensure_hr_area, get_current_user, require_admin
from app.models.employee import Employee
from app.models.internship import ApprenticeSite, Internship
from app.services import internship as svc
from app.services.audit_service import log_action

router = APIRouter(prefix="/internships", tags=["Internships"])


class CollegeIn(BaseModel):
    name: Optional[str] = Field(None, max_length=120)
    course: Optional[str] = Field(None, max_length=120)
    coordinator_name: Optional[str] = Field(None, max_length=120)
    coordinator_email: Optional[EmailStr] = None


@router.get("")
def list_internships(status: Literal["open", "ended", "all"] = "open", track: Optional[Literal["intern", "apprentice"]] = None,
                     ending_days: Optional[int] = Query(None, ge=0, le=3650), db: Session = Depends(get_db),
                     user: Employee = Depends(get_current_user)):
    q = db.query(Internship).join(Employee, Employee.id == Internship.employee_id)
    if not svc.is_hr(user):
        from sqlalchemy import or_
        from app.core.dependencies import team_member_ids
        ids = team_member_ids(user, db)
        q = q.filter(or_(Internship.mentor_id == user.id, Internship.employee_id.in_(ids or [-1])))
    if status == "open":
        q = q.filter(Internship.status.in_(svc.OPEN))
    elif status == "ended":
        q = q.filter(Internship.status.notin_(svc.OPEN))
    if track:
        q = q.filter(Internship.track == track)
    if ending_days is not None:
        q = q.filter(Internship.end_date.isnot(None), Internship.end_date <= date.today() + timedelta(days=max(0, ending_days)))
    rows = q.order_by(Internship.end_date.is_(None), Internship.end_date, Employee.name).limit(500).all()
    if not rows and user.role == "employee" and not db.query(Internship.id).filter(Internship.mentor_id == user.id).first():
        raise HTTPException(403, "Only HR, managers and mentors see internships")
    out = []
    for i in rows:
        v = svc.view(db, i, user, full=True)
        nxt = next((r for r in v["reviews"] if r["status"] == "open"), None)
        out.append({k: v[k] for k in ("id", "track", "status", "start_date", "end_date", "actual_end", "days_left",
                                      "employee", "mentor", "stipend", "certificate_id", "college")}
                   | {"next_review": nxt, "goals": len(v["goals"]), "warning": v["warning"]})
    return out


@router.get("/me")
def mine(db: Session = Depends(get_db), user: Employee = Depends(get_current_user)):
    i = svc.latest(db, user.id)
    return svc.view(db, i, user, full=False) if i else None


@router.get("/me/can-list")
def can_list(db: Session = Depends(get_db), user: Employee = Depends(get_current_user)):
    """Whether GET /internships may answer this person: /interns asks first and skips a refused call."""
    if user.role != "employee" or svc.is_hr(user):
        return {"list": True}
    return {"list": db.query(Internship.id).filter(Internship.mentor_id == user.id).first() is not None}


class StartIn(BaseModel):
    employee_id: int
    track: Literal["intern", "apprentice"] = "intern"
    start_date: Optional[date] = None
    end_date: Optional[date] = None
    mentor_id: Optional[int] = None
    college: Optional[CollegeIn] = None
    college_reports: bool = False
    stipend: Optional[float] = Field(None, ge=0, le=10_000_000)
    trade: Optional[str] = Field(None, max_length=80)
    contract_no: Optional[str] = Field(None, max_length=60)
    note: Optional[str] = Field(None, max_length=500)


@router.post("", status_code=201)
def start(payload: StartIn, request: Request, db: Session = Depends(get_db), user: Employee = Depends(require_admin)):
    emp = db.get(Employee, payload.employee_id)
    if emp is None or not emp.is_active:
        raise HTTPException(404, "Employee not found")
    if payload.stipend is not None:                         # the stipend is their pay
        ensure_hr_area(user, "pay", db, request)
    data = payload.model_dump(exclude={"employee_id"})
    data["college"] = payload.college.model_dump() if payload.college else None
    i = svc.create(db, emp, by=user, **data)
    log_action(db, "internship_started", user.id, {"employee_id": emp.id, "track": i.track,
                                                  "end": i.end_date.isoformat() if i.end_date else None},
               request=request, resource_type="internship", resource_id=i.id)
    return svc.view(db, i, user)


@router.get("/rules/{entity_id}")
def get_rules(entity_id: int, db: Session = Depends(get_db), _: Employee = Depends(require_admin)):
    from app.models.org import LegalEntity
    ent = db.get(LegalEntity, entity_id)
    if ent is None:
        raise HTTPException(404, "Company not found")
    return _rules_view(ent)


def _rules_view(ent) -> dict:
    r = ent.rules or {}
    return {"entity_id": ent.id, "entity": ent.name, "country": ent.country,
            "stipend_pf": bool(r.get("stipend_pf", False)), "stipend_esi": bool(r.get("stipend_esi", False)),
            "stipend_tds": bool(r.get("stipend_tds", True)), "stipend_pt": bool(r.get("stipend_pt", True)),
            "intern_casual_days_per_month": float(r.get("intern_casual_days_per_month") or 0)}


class RulesIn(BaseModel):
    stipend_pf: bool = False
    stipend_esi: bool = False
    stipend_tds: bool = True
    stipend_pt: bool = True
    intern_casual_days_per_month: float = Field(0, ge=0, le=5)


@router.put("/rules/{entity_id}")
def set_rules(entity_id: int, payload: RulesIn, request: Request, db: Session = Depends(get_db),
              user: Employee = Depends(require_admin)):
    from app.models.org import LegalEntity
    ensure_hr_area(user, "pay", db, request)                # PF / ESI / TDS on stipends are pay rules
    ent = db.get(LegalEntity, entity_id)
    if ent is None:
        raise HTTPException(404, "Company not found")
    ent.rules = {**(ent.rules or {}), **payload.model_dump()}
    log_action(db, "internship_rules_set", user.id, {"entity_id": entity_id, **payload.model_dump()},
               request=request, resource_type="legal_entity", resource_id=entity_id)
    db.commit()
    return _rules_view(ent)


@router.get("/apprentice-seats")
def seats(db: Session = Depends(get_db), _: Employee = Depends(require_admin)):
    return svc.apprentice_seats(db)


class SeatsIn(BaseModel):
    quota_percent: float = Field(..., ge=2.5, le=15)
    stipend_floors: dict = Field(default_factory=dict)

    @field_validator("stipend_floors")
    @classmethod
    def _floors(cls, v):
        out = {}
        for k, x in (v or {}).items():
            if str(k) not in ("1", "2", "3", "4"):
                raise ValueError("Training years 1 to 4")
            if x in (None, ""):
                continue
            x = float(x)
            if not 0 < x <= 1_000_000:
                raise ValueError("A stipend a month, more than 0")
            out[str(k)] = x
        return out


@router.put("/apprentice-seats/{location_id}")
def set_seats(location_id: int, payload: SeatsIn, request: Request, db: Session = Depends(get_db),
              user: Employee = Depends(require_admin)):
    from app.models.location import Location
    if db.get(Location, location_id) is None:
        raise HTTPException(404, "Site not found")
    s = db.query(ApprenticeSite).filter(ApprenticeSite.location_id == location_id).first()
    if s is None:
        s = ApprenticeSite(location_id=location_id)
        db.add(s)
    s.quota_percent, s.stipend_floors = payload.quota_percent, payload.stipend_floors
    log_action(db, "apprentice_seats_set", user.id, {"location_id": location_id, **payload.model_dump()},
               request=request, resource_type="location", resource_id=location_id)
    db.commit()
    return next(x for x in svc.apprentice_seats(db) if x["location_id"] == location_id)


@router.get("/{iid}")
def one(iid: int, db: Session = Depends(get_db), user: Employee = Depends(get_current_user)):
    i = svc.get(db, iid, user)
    own = i.employee_id == user.id and not svc.is_hr(user)
    return svc.view(db, i, user, full=not own)


class UpdateIn(BaseModel):
    end_date: Optional[date] = None
    reason: Optional[str] = Field(None, max_length=300)
    mentor_id: Optional[int] = None
    stipend: Optional[float] = Field(None, ge=0, le=10_000_000)
    college: Optional[CollegeIn] = None
    college_reports: Optional[bool] = None
    trade: Optional[str] = Field(None, max_length=80)
    contract_no: Optional[str] = Field(None, max_length=60)
    contract_registered_on: Optional[date] = None
    note: Optional[str] = Field(None, max_length=500)


@router.put("/{iid}")
def update(iid: int, payload: UpdateIn, request: Request, db: Session = Depends(get_db),
           user: Employee = Depends(require_admin)):
    i = svc.get(db, iid, user)
    f = payload.model_dump(exclude_unset=True)
    if "stipend" in f:
        ensure_hr_area(user, "pay", db, request)
    if "college" in f:
        f["college"] = payload.college.model_dump() if payload.college else None
    i = svc.update(db, i, user, **f)
    log_action(db, "internship_updated", user.id, {"internship_id": i.id, **{k: str(v) for k, v in f.items()}},
               request=request, resource_type="internship", resource_id=i.id)
    return svc.view(db, i, user)


class GoalsIn(BaseModel):
    goals: list[str] = Field(default_factory=list)


@router.put("/{iid}/goals")
def goals(iid: int, payload: GoalsIn, db: Session = Depends(get_db), user: Employee = Depends(get_current_user)):
    i = svc.get(db, iid, user)
    return svc.view(db, svc.set_goals(db, i, user, payload.goals), user)


class ReviewIn(BaseModel):
    ratings: dict = Field(default_factory=dict)
    goals: Optional[dict] = None
    comment: Optional[str] = Field(None, max_length=1000)


@router.post("/reviews/{rid}")
def review(rid: int, payload: ReviewIn, db: Session = Depends(get_db), user: Employee = Depends(get_current_user)):
    r = svc.submit_review(db, rid, user, payload.ratings, payload.goals, payload.comment)
    return svc.review_view(r)


@router.post("/{iid}/complete")
def complete(iid: int, request: Request, db: Session = Depends(get_db), user: Employee = Depends(require_admin)):
    i = svc.complete(db, svc.get(db, iid, user), user, request)
    log_action(db, "internship_completed", user.id, {"internship_id": i.id}, request=request,
               resource_type="internship", resource_id=i.id)
    return svc.view(db, i, user)


class EndIn(BaseModel):
    reason: str = Field(..., max_length=500)
    certificate: bool = False


@router.post("/{iid}/end")
def end(iid: int, payload: EndIn, request: Request, db: Session = Depends(get_db), user: Employee = Depends(require_admin)):
    i = svc.end_early(db, svc.get(db, iid, user), user, payload.reason, payload.certificate, request)
    log_action(db, "internship_ended_early", user.id, {"internship_id": i.id, "reason": payload.reason},
               request=request, resource_type="internship", resource_id=i.id)
    return svc.view(db, i, user)


class ConvertIn(BaseModel):
    joining_date: date
    designation: Optional[str] = Field(None, max_length=100)
    department: Optional[str] = Field(None, max_length=100)
    employment_type: Literal["full_time", "part_time", "contract"] = "full_time"


@router.post("/{iid}/convert", status_code=201)
def convert(iid: int, payload: ConvertIn, request: Request, db: Session = Depends(get_db),
            user: Employee = Depends(require_admin)):
    i = svc.get(db, iid, user)
    cid = svc.convert(db, i, user, payload.joining_date, payload.designation, payload.department, payload.employment_type)
    log_action(db, "internship_job_offer", user.id, {"internship_id": i.id, "candidate_id": cid},
               request=request, resource_type="internship", resource_id=i.id)
    return {"candidate_id": cid, "link": f"/joiners/{cid}"}


@router.post("/run")
def run_now(db: Session = Depends(get_db), _: Employee = Depends(require_admin)):
    return svc.run_daily(db)
