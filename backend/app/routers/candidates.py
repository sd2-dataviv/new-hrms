"""
Phase 11 B: joiners (selected candidates) and their offers, for HR.

  GET  /candidates                       list (status, site, joining week, search) + counts by status
  GET  /candidates/check?phone&email     duplicates as you type: open candidates, employees, people who left
  POST /candidates                       add (409 for an open candidate or an active employee with the same phone / email)
  GET/PUT /candidates/{id}               (PUT with If-Match: version)
  POST /candidates/{id}/drop             {reason}
  POST /candidates/{id}/offer            {note, expires_in_days}: a new draft letter (an older one is withdrawn)
  GET  /offers/{id}/preview              the letter as the candidate will see it
  POST /offers/{id}/send                 the link by WhatsApp / SMS; the link comes back to copy or show as a QR
  POST /offers/{id}/withdraw             {reason}
  GET  /offers/{id}/pdf                  the signed PDF, after acceptance

  Public (no login), for the candidate's phone:
  GET  /public/offer/{token}             who it is for, the company, whether a code is needed
  POST /public/offer/{token}/otp         send a code         POST /public/offer/{token}/verify {code} -> {session}
  GET  /public/offer/{token}/letter      (X-Link-Session)    POST .../accept {full_name}   POST .../decline {reason}
"""
import os
from datetime import date, timedelta
from typing import Literal, Optional

from fastapi import APIRouter, Depends, File, Form, Header, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, EmailStr, Field, field_validator
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import require_admin
from app.core.errors import AppError
from app.core.langs import Lang
from app.core.rate_limit import limiter
from app.models.candidate import CANDIDATE_STATUSES, OPEN_STATUSES, SOURCES, Candidate, Offer
from app.models.employee import Employee
from app.services import candidates as svc
from app.services.audit_service import log_action
from app.services import filestore                    # 28 O: files decrypted when sent

router = APIRouter(tags=["Joiners"])
public = APIRouter(prefix="/public/offer", tags=["Candidate links"])
PAY_BASES = ("monthly", "daily", "hourly", "piece", "stipend", "unpaid")   # stipend / unpaid: interns only
TRACK_NAMES = ("intern", "apprentice")


class CollegeIn(BaseModel):
    name: Optional[str] = Field(None, max_length=120)
    course: Optional[str] = Field(None, max_length=120)
    coordinator_name: Optional[str] = Field(None, max_length=120)
    coordinator_email: Optional[EmailStr] = None
EMPLOYMENT = ("full_time", "part_time", "contract", "intern")


# ─────────────────────────────────────────────────────────────── schemas

class CandidateBase(BaseModel):
    name: str = Field(..., min_length=2, max_length=120)
    phone: str = Field(..., min_length=6, max_length=20)
    email: Optional[EmailStr] = None
    location_id: int
    department: Optional[str] = Field(None, max_length=100)
    designation: str = Field(..., min_length=2, max_length=100)
    reporting_manager_id: Optional[int] = None
    shift_id: Optional[int] = None
    line_id: Optional[int] = None
    employment_type: Literal[EMPLOYMENT] = "full_time"
    grade_id: Optional[int] = None                               # Phase 5: rules by grade (card, vehicle, ...)
    pay_basis: Literal[PAY_BASES] = "monthly"
    monthly_salary: Optional[float] = Field(None, ge=0, le=10_000_000)
    pay_rate: Optional[float] = Field(None, ge=0, le=1_000_000)
    salary_structure_id: Optional[int] = None                    # 26 D: offered as a CTC on a structure
    ctc_annual: Optional[float] = Field(None, ge=0, le=1_000_000_000)
    joining_date: date
    source: Literal[SOURCES] = "walk_in"
    referred_by_id: Optional[int] = None
    agency_id: Optional[int] = None
    rejoin_of_id: Optional[int] = None
    language: Lang = "en"
    notes: Optional[str] = Field(None, max_length=2000)
    internship_track: Optional[Literal[TRACK_NAMES]] = None
    internship_end: Optional[date] = None
    mentor_id: Optional[int] = None
    college: Optional[CollegeIn] = None

    @field_validator("name", "designation")
    @classmethod
    def strip(cls, v):
        v = " ".join(v.split())
        if len(v) < 2:
            raise ValueError("At least 2 letters")
        return v

class CandidateIn(CandidateBase):
    pass


def _check_pay(basis: str, salary, rate, employment_type: str = "full_time") -> None:
    """The pay a pay basis needs, as a field error (shown under the right box)."""
    if basis in ("stipend", "unpaid") and employment_type != "intern":
        raise HTTPException(422, [{"loc": ["body", "pay_basis"], "type": "value_error",
                                   "msg": "A stipend or unpaid is only for interns and apprentices"}])
    if basis == "stipend" and not salary:
        raise HTTPException(422, [{"loc": ["body", "monthly_salary"], "type": "missing",
                                   "msg": "Stipend: enter the monthly amount"}])
    if basis == "monthly" and not salary:
        raise HTTPException(422, [{"loc": ["body", "monthly_salary"], "type": "missing",
                                   "msg": "Monthly pay: enter the monthly salary"}])
    if basis in ("daily", "hourly") and not rate:
        raise HTTPException(422, [{"loc": ["body", "pay_rate"], "type": "missing",
                                   "msg": f"{basis.title()} pay: enter the rate per {'day' if basis == 'daily' else 'hour'}"}])


def _ctc_terms(db: Session, target, monthly=None, ctc=None) -> None:
    """26 D: offered as a CTC on a salary structure: monthly_salary becomes the monthly gross.
    48 A6: monthly / ctc are the figures typed now; the two must agree."""
    from app.services import salary_structure
    get = (lambda k: target.get(k)) if isinstance(target, dict) else (lambda k: getattr(target, k))

    def put(k, v):
        if isinstance(target, dict):
            target[k] = v
        else:
            setattr(target, k, v)
    got = salary_structure.offer_pay(db, get("salary_structure_id"), get("ctc_annual"), get("location_id"),
                                     get("pay_basis"))
    if got is None:
        if ctc:
            raise HTTPException(422, [{"loc": ["body", "ctc_annual"], "type": "value_error",
                                       "msg": "A CTC needs a salary structure and monthly pay. Choose the structure, "
                                              "or leave the CTC empty"}])
        put("ctc_annual", None)
        return
    if monthly and abs(float(monthly) - got[0]) > 1:
        inr = svc._money
        raise HTTPException(422, [{"loc": ["body", "monthly_salary"], "type": "value_error",
                                   "msg": f"The two figures don't match: you gave {inr(monthly)} a month, but a CTC of "
                                          f"{inr(get('ctc_annual'))} a year is {inr(got[0])} a month (gross) on this "
                                          "structure. Correct one, or leave the monthly salary empty"}])
    put("monthly_salary", got[0])


def _check_intern(employment_type: str, joining, end, track) -> None:
    """An intern / apprentice joiner: the last day (after the first), and the track."""
    if employment_type != "intern":
        return
    if end is None:
        raise HTTPException(422, [{"loc": ["body", "internship_end"], "type": "missing",
                                   "msg": "The internship's last day"}])
    if joining and end <= joining:
        raise HTTPException(422, [{"loc": ["body", "internship_end"], "type": "value_error",
                                   "msg": "The last day must be after the joining day"}])
    if joining and (end - joining).days > 4 * 366:
        raise HTTPException(422, [{"loc": ["body", "internship_end"], "type": "value_error",
                                   "msg": "At most 4 years (an apprenticeship's longest)"}])


def _intern_fields(data: dict, employment_type: str) -> dict:
    """Intern fields only for interns (cleared for anyone else); the track defaults to intern."""
    if employment_type != "intern":
        return {"internship_track": None, "internship_end": None, "mentor_id": None, "college": None}
    college = data.get("college")
    if isinstance(college, dict):
        college = {k: v for k, v in college.items() if v} or None
    return {"internship_track": data.get("internship_track") or "intern", "internship_end": data.get("internship_end"),
            "mentor_id": data.get("mentor_id"), "college": college}


class CandidateUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=2, max_length=120)
    phone: Optional[str] = Field(None, min_length=6, max_length=20)
    email: Optional[EmailStr] = None
    location_id: Optional[int] = None
    department: Optional[str] = Field(None, max_length=100)
    designation: Optional[str] = Field(None, min_length=2, max_length=100)
    reporting_manager_id: Optional[int] = None
    shift_id: Optional[int] = None
    line_id: Optional[int] = None
    employment_type: Optional[Literal[EMPLOYMENT]] = None
    grade_id: Optional[int] = None
    pay_basis: Optional[Literal[PAY_BASES]] = None
    monthly_salary: Optional[float] = Field(None, ge=0, le=10_000_000)
    pay_rate: Optional[float] = Field(None, ge=0, le=1_000_000)
    salary_structure_id: Optional[int] = None
    ctc_annual: Optional[float] = Field(None, ge=0, le=1_000_000_000)
    joining_date: Optional[date] = None
    source: Optional[Literal[SOURCES]] = None
    referred_by_id: Optional[int] = None
    agency_id: Optional[int] = None
    rejoin_of_id: Optional[int] = None
    language: Optional[Lang] = None
    notes: Optional[str] = Field(None, max_length=2000)
    internship_track: Optional[Literal[TRACK_NAMES]] = None
    internship_end: Optional[date] = None
    mentor_id: Optional[int] = None
    college: Optional[CollegeIn] = None

    @field_validator("name", "designation")
    @classmethod
    def strip(cls, v):
        if v is None:
            return v
        v = " ".join(v.split())
        if len(v) < 2:
            raise ValueError("At least 2 letters")
        return v


class ReasonIn(BaseModel):
    reason: str = Field("", max_length=300)


class OfferIn(BaseModel):
    note: Optional[str] = Field(None, max_length=500)
    expires_in_days: int = Field(7, ge=1, le=60)
    signatory_id: Optional[int] = None                           # 48 A5: who signs for the company


class CodeIn(BaseModel):
    code: str = Field(..., min_length=4, max_length=10)


class AcceptIn(BaseModel):
    full_name: str = Field(..., min_length=2, max_length=120)
    drawing: str = Field(..., min_length=20, max_length=420_000)     # 28 O: the signature drawn on the screen


class DeclineIn(BaseModel):
    reason: Optional[str] = Field(None, max_length=500)


# ─────────────────────────────────────────────────────────────── helpers

def _cand(db: Session, cid: int) -> Candidate:
    c = db.get(Candidate, cid)
    if c is None:
        raise HTTPException(404, "Joiner not found")
    return c


def _offer(db: Session, oid: int) -> Offer:
    o = db.get(Offer, oid)
    # the joiner's scope applies: a scoped HR sees offers of their sites only
    if o is None or db.query(Candidate).filter(Candidate.id == o.candidate_id).first() is None:
        raise HTTPException(404, "Offer not found")
    return o


def _check_refs(db: Session, data: dict) -> None:
    from app.models.location import Location
    if data.get("location_id") is not None and db.get(Location, data["location_id"]) is None:
        raise HTTPException(422, [{"loc": ["body", "location_id"], "msg": "Choose a site", "type": "value_error"}])
    for key, label in (("reporting_manager_id", "manager"), ("referred_by_id", "referrer"), ("mentor_id", "mentor")):
        if data.get(key) is not None:
            e = db.get(Employee, data[key])
            if e is None or not e.is_active:
                raise HTTPException(422, [{"loc": ["body", key], "msg": f"That {label} was not found", "type": "value_error"}])
    if data.get("grade_id") is not None:                         # Phase 5
        from app.models.job import PayGrade
        g = db.get(PayGrade, data["grade_id"])
        if g is None or not g.is_active:
            raise HTTPException(422, [{"loc": ["body", "grade_id"], "msg": "Choose a grade from the list", "type": "value_error"}])


def _check_joining(db: Session, location_id: Optional[int], day: Optional[date]) -> None:
    """37 B7: a joining date is today or later, at the site's time."""
    from app.models.location import Location
    from app.services import location_service
    if day is None:
        return
    site = db.get(Location, location_id) if location_id else None
    today = location_service.now_in(site.timezone if site is not None and site.timezone
                                    else location_service.FALLBACK_TIMEZONE).date()
    if day < today:
        raise HTTPException(422, [{"loc": ["body", "joining_date"], "msg": "Choose today or a later day", "type": "value_error"}])
    if day > today + timedelta(days=366):
        raise HTTPException(422, [{"loc": ["body", "joining_date"], "msg": "Choose a day within the next year",
                                   "type": "value_error"}])


def _refuse_duplicates(db: Session, phone: str, email: Optional[str], exclude_id: Optional[int] = None,
                       same_person_id: Optional[int] = None) -> dict:
    d = svc.duplicates(db, phone, email, exclude_id, same_person_id=same_person_id)
    if d["candidates"]:
        x = d["candidates"][0]
        raise AppError(409, f"{x['name']} is already a joiner with this phone or email ({x['status']}).",
                       code="duplicate_candidate")
    if d["employees"]:
        x = d["employees"][0]
        raise AppError(409, f"{x['name']} ({x['employee_code'] or 'no code'}) already works here with this phone or email.",
                       code="already_employee")
    return d


# ─────────────────────────────────────────────────────────────── joiners

@router.get("/candidates")
def list_candidates(status: Optional[str] = None, location_id: Optional[int] = None, q: Optional[str] = Query(None, max_length=60),
                    joining_from: Optional[date] = None, joining_to: Optional[date] = None,
                    db: Session = Depends(get_db), _: Employee = Depends(require_admin)):
    svc.expire_offers(db)                                  # past its date reads as expired at once
    base = db.query(Candidate)
    if location_id:
        base = base.filter(Candidate.location_id == location_id)
    if joining_from:
        base = base.filter(Candidate.joining_date >= joining_from)
    if joining_to:
        base = base.filter(Candidate.joining_date <= joining_to)
    if q and q.strip():
        like = f"%{q.strip()}%"
        base = base.filter(or_(Candidate.name.ilike(like), Candidate.phone.ilike(like), Candidate.designation.ilike(like)))
    counts = dict(base.with_entities(Candidate.status, func.count(Candidate.id)).group_by(Candidate.status).all())
    rows = base
    if status == "open":
        rows = rows.filter(Candidate.status.in_(OPEN_STATUSES))
    elif status and status != "all":
        rows = rows.filter(Candidate.status == status)
    elif not (joining_from or joining_to or (q and q.strip())):
        # "all" with no other filter: everyone still on the way in, plus those hired / closed
        # in the last 90 days (older ones by asking for that status or a date range)
        from datetime import timedelta
        rows = rows.filter(or_(Candidate.status.in_(OPEN_STATUSES), Candidate.joining_date >= date.today() - timedelta(days=90)))
    items = rows.order_by(Candidate.joining_date, Candidate.id).limit(501).all()
    return {"counts": {s: counts.get(s, 0) for s in CANDIDATE_STATUSES}, "more": len(items) > 500,
            "items": [svc.view(c) for c in items[:500]]}


@router.get("/candidates/check")
def check(phone: Optional[str] = None, email: Optional[str] = None, exclude_id: Optional[int] = None,
          db: Session = Depends(get_db), _: Employee = Depends(require_admin)):
    return svc.duplicates(db, phone, email, exclude_id)


@router.post("/candidates", status_code=201)
def add_candidate(payload: CandidateIn, request: Request, db: Session = Depends(get_db),
                  current_user: Employee = Depends(require_admin)):
    data = payload.model_dump()
    _ctc_terms(db, data, data["monthly_salary"], data["ctc_annual"])
    _check_pay(payload.pay_basis, data["monthly_salary"], payload.pay_rate, payload.employment_type)
    _check_intern(payload.employment_type, payload.joining_date, payload.internship_end, payload.internship_track)
    _check_refs(db, data)
    _check_joining(db, payload.location_id, payload.joining_date)
    data.update(_intern_fields(data, payload.employment_type))
    data["phone"] = svc.phone_e164(db, payload.location_id, payload.phone)
    data["email"] = str(payload.email).lower() if payload.email else None
    dup = _refuse_duplicates(db, data["phone"], data["email"], same_person_id=payload.rejoin_of_id)
    c = Candidate(**data, created_by=current_user.id)
    db.add(c)
    db.commit()
    db.refresh(c)
    log_action(db, "candidate_added", current_user.id, {"name": c.name, "designation": c.designation},
               request=request, resource_type="candidate", resource_id=c.id)
    out = svc.view(c)
    if dup["former"] and not c.rejoin_of_id:
        out["possible_rejoin"] = dup["former"]                  # "rejoining? link the old record"
    return out


@router.get("/candidates/{cid}")
def get_candidate(cid: int, db: Session = Depends(get_db), _: Employee = Depends(require_admin)):
    svc.expire_offers(db)
    c = _cand(db, cid)
    out = svc.view(c)
    out["public_url_set"] = bool(svc.settings.PUBLIC_APP_URL)     # 13: links follow the HR's address otherwise
    tok = svc.live_token(db, c, "offer")                 # the offer link, to show / copy again
    o = out.get("offer")
    out["offer_link"] = f"{svc.public_base(None)}/offer/{tok}" if tok and o and o["status"] == "sent" else None
    out["codes"], out["times"] = svc.codes_of(db, c), svc.times_of(db, c)            # 48 B7, B9
    return out


@router.post("/candidates/{cid}/allow-codes")
def allow_codes(cid: int, request: Request, db: Session = Depends(get_db), current_user: Employee = Depends(require_admin)):
    """48 B7: the joiner used up the hour's codes; HR lets them ask again."""
    c = _cand(db, cid)
    out = svc.allow_codes(db, c)
    log_action(db, "joiner_codes_allowed", current_user.id, {"candidate": c.name}, request=request,
               resource_type="candidate", resource_id=c.id)
    return out


ACCEPTED = ("accepted", "preboarding", "ready")
OFFER_TERMS = {"designation", "department", "location_id", "pay_basis", "monthly_salary", "pay_rate",
               "salary_structure_id", "ctc_annual", "internship_end", "mentor_id", "internship_track", "college",
               "joining_date", "employment_type"}


@router.put("/candidates/{cid}")
def update_candidate(cid: int, payload: CandidateUpdate, request: Request,
                     if_match: Optional[str] = Header(None, alias="If-Match"), db: Session = Depends(get_db),
                     current_user: Employee = Depends(require_admin)):
    c = _cand(db, cid)
    if c.status in ("hired", "dropped"):
        raise HTTPException(409, f"{c.name} is {c.status}: nothing to change here")
    if isinstance(if_match, str) and if_match.strip('"') != svc.view(c)["version"]:
        raise AppError(412, f"{c.name}'s details were changed by someone else after you opened them. Reload and try again.",
                       code="edit_conflict")
    data = payload.model_dump(exclude_unset=True)
    if c.status in ACCEPTED:
        locked = sorted(k for k in OFFER_TERMS & set(data) if data[k] != getattr(c, k))
        if locked:
            raise HTTPException(409, f"{c.name} accepted the offer on these terms, so they can't change here "
                                     f"({', '.join(k.replace('_', ' ') for k in locked)}). Move the joining day with "
                                     "Postpone; change pay after joining with a pay revision.")
    _check_refs(db, data)
    if data.get("joining_date") is not None and data["joining_date"] != c.joining_date:
        _check_joining(db, data.get("location_id", c.location_id), data["joining_date"])
    if "phone" in data or "location_id" in data:
        data["phone"] = svc.phone_e164(db, data.get("location_id", c.location_id), data.get("phone", c.phone))
    if "email" in data:
        data["email"] = str(data["email"]).lower() if data["email"] else None
    if "phone" in data or "email" in data:
        _refuse_duplicates(db, data.get("phone", c.phone), data.get("email", c.email), exclude_id=c.id,
                           same_person_id=data.get("rejoin_of_id", c.rejoin_of_id))
    retyped = any(data.get(k) is not None and data[k] != getattr(c, k) for k in ("monthly_salary", "ctc_annual"))
    regraded = "grade_id" in data and data["grade_id"] != c.grade_id
    for k, v in data.items():
        setattr(c, k, v)
    if "college" in data and isinstance(data["college"], dict):
        c.college = {k: v for k, v in data["college"].items() if v} or None
    try:
        if {"salary_structure_id", "ctc_annual", "location_id", "pay_basis", "monthly_salary"} & set(data):
            _ctc_terms(db, c, data.get("monthly_salary") if retyped else None, data.get("ctc_annual"))
        _check_pay(c.pay_basis, c.monthly_salary, c.pay_rate, c.employment_type)
        _check_intern(c.employment_type, c.joining_date, c.internship_end, c.internship_track)
    except HTTPException:
        db.rollback()
        raise
    if (c.employment_type or "") != "intern":
        c.internship_track = c.internship_end = c.mentor_id = c.college = None
    elif not c.internship_track:
        c.internship_track = "intern"
    changed_terms = bool({"designation", "department", "location_id", "pay_basis", "monthly_salary", "pay_rate",
                          "salary_structure_id", "ctc_annual",
                          "internship_end", "mentor_id", "internship_track", "college",
                          "joining_date", "employment_type"} & set(data))
    o = svc.current_offer(c)
    if changed_terms and o and o.status in ("draft", "sent"):
        o.status = "withdrawn"                      # its terms are no longer true: make a new one
        svc._revoke_links(db, c, "offer")
        if c.status == "offered":
            c.status = "selected"
    db.commit()
    db.refresh(c)
    if regraded:                                                  # Phase 5: steps and documents by grade follow
        from app.models.journey import Journey
        from app.services import joiner_documents, journeys
        for j in db.query(Journey).filter(Journey.candidate_id == c.id, Journey.status == "active"):
            journeys.refit(db, j, by=current_user.id)
        joiner_documents.refit(db, c)
        db.commit()
    log_action(db, "candidate_updated", current_user.id, {"name": c.name, "fields": sorted(data)}, request=request,
               resource_type="candidate", resource_id=c.id)
    out = svc.view(c)
    if changed_terms and o and o.status == "withdrawn":
        out["offer_withdrawn"] = True
    return out


@router.post("/candidates/{cid}/drop")
def drop_candidate(cid: int, payload: ReasonIn, request: Request, db: Session = Depends(get_db),
                   current_user: Employee = Depends(require_admin)):
    c = _cand(db, cid)
    if c.status in ("hired", "dropped"):
        raise HTTPException(409, f"{c.name} is already {c.status}")
    if not payload.reason.strip():
        raise HTTPException(422, [{"loc": ["body", "reason"], "msg": "Say why", "type": "missing"}])
    for o in c.offers:
        if o.status in ("draft", "sent"):
            o.status = "withdrawn"
    svc._revoke_links(db, c, "offer")
    c.status, c.drop_reason = "dropped", payload.reason.strip()
    db.commit()
    from app.models.journey import Journey
    from app.services import helpdesk                             # Phase 5: IT stops preparing access
    for j in db.query(Journey).filter(Journey.candidate_id == c.id):
        helpdesk.note_on_joiner_tickets(db, j, "The joiner is not joining", close=True)
    log_action(db, "candidate_dropped", current_user.id, {"name": c.name, "reason": c.drop_reason}, request=request,
               resource_type="candidate", resource_id=c.id)
    return svc.view(c)


# ─────────────────────────────────────────────────────────────── offers

@router.post("/candidates/{cid}/offer", status_code=201)
def new_offer(cid: int, payload: OfferIn, request: Request, db: Session = Depends(get_db),
              current_user: Employee = Depends(require_admin)):
    c = _cand(db, cid)
    o = svc.make_offer(db, c, current_user, payload.note, payload.expires_in_days, payload.signatory_id)
    log_action(db, "offer_created", current_user.id, {"candidate": c.name, "version": o.version}, request=request,
               resource_type="offer", resource_id=o.id)
    return svc.offer_view(o)


@router.get("/offers/{oid}/preview")
def preview_offer(oid: int, db: Session = Depends(get_db), _: Employee = Depends(require_admin)):
    o = _offer(db, oid)
    return {"html": o.html, "offer": svc.offer_view(o)}


class SignatoryIn(BaseModel):
    signatory_id: int


@router.get("/candidates/{cid}/signatories")
def letter_signatories(cid: int, db: Session = Depends(get_db), _: Employee = Depends(require_admin)):
    """48 A5: who may sign this joiner's letters for the company."""
    from app.services import signatories
    ent = svc.entity_of(db, _cand(db, cid))
    return {"entity_id": ent.id if ent else None, "company": ent.name if ent else None,
            "signatories": signatories.listed(db, ent.id if ent else None)}


@router.post("/offers/{oid}/signatory")
def ask_signatory(oid: int, payload: SignatoryIn, request: Request, db: Session = Depends(get_db),
                  current_user: Employee = Depends(require_admin)):
    """48 A5: choose who signs this draft; they are told (unless it is the user)."""
    from app.services import signatories
    o = _offer(db, oid)
    signatories.ask(db, o, current_user, signatories.pick(db, o.candidate, current_user, payload.signatory_id))
    db.commit()
    log_action(db, "letter_signatory_chosen", current_user.id, {"candidate": o.candidate.name, "kind": o.kind,
                                                                "signatory": o.terms["signatory"]["name"]},
               request=request, resource_type="offer", resource_id=o.id)
    return svc.offer_view(o)


@router.post("/offers/{oid}/send")
def send_offer(oid: int, request: Request, db: Session = Depends(get_db), current_user: Employee = Depends(require_admin)):
    o = _offer(db, oid)
    if (o.kind or "offer") != "offer":
        raise HTTPException(409, "Send the appointment letter from pre-boarding")
    origin = request.headers.get("origin") or str(request.base_url)
    out = svc.send_offer(db, o, current_user, svc.public_base(origin))
    out["public_url_set"] = bool(svc.settings.PUBLIC_APP_URL)
    log_action(db, "offer_sent", current_user.id, {"candidate": o.candidate.name, "message": out["message"]},
               request=request, resource_type="offer", resource_id=o.id)
    return {**out, "offer": svc.offer_view(o)}


@router.post("/offers/{oid}/withdraw")
def withdraw_offer(oid: int, payload: ReasonIn, request: Request, db: Session = Depends(get_db),
                   current_user: Employee = Depends(require_admin)):
    o = _offer(db, oid)
    if o.status not in ("draft", "sent"):
        raise HTTPException(409, f"This offer is {o.status}")
    from datetime import datetime
    o.status, o.decline_reason, o.decided_at = "withdrawn", payload.reason.strip() or None, datetime.utcnow()
    svc._revoke_links(db, o.candidate, "offer")
    if o.candidate.status == "offered":
        o.candidate.status = "selected"
    db.commit()
    log_action(db, "offer_withdrawn", current_user.id, {"candidate": o.candidate.name}, request=request,
               resource_type="offer", resource_id=o.id)
    return svc.offer_view(o)


# ─────────────────────────────────────────────────────────────── 28 O: the company's seal, checking a signed PDF

@router.get("/hiring/seal")
def get_seal(entity_id: Optional[int] = None, db: Session = Depends(get_db), _: Employee = Depends(require_admin)):
    from app.models.org import LegalEntity
    from app.services import org_scope, pdf_seal
    ent = db.get(LegalEntity, entity_id) if entity_id else org_scope.default_entity(db)
    s = pdf_seal.seal_for(db, ent)
    return {"entity_id": s.entity_id, "source": s.source, "subject": s.subject,
            "valid_to": s.valid_to.isoformat() if s.valid_to else None,
            "trusted_by_adobe": s.source == "uploaded",
            "note": None if s.source == "uploaded" else
            "A seal the app made: changes to a signed PDF are detected, but Adobe shows the signer as not trusted. "
            "Upload a document-signing certificate (.pfx) for a trusted seal."}


@router.post("/hiring/seal", status_code=201)
async def upload_seal(request: Request, entity_id: Optional[int] = Form(None), password: Optional[str] = Form(None),
                      file: UploadFile = File(...), db: Session = Depends(get_db),
                      current_user: Employee = Depends(require_admin)):
    from app.models.org import LegalEntity
    from app.services import org_scope, pdf_seal
    data = await file.read(200_001)
    if not data or len(data) > 200_000:
        raise HTTPException(400, "A .pfx / .p12 certificate file (up to 200 KB)")
    ent = db.get(LegalEntity, entity_id) if entity_id else org_scope.default_entity(db)
    s = pdf_seal.upload(db, current_user, ent, data, password)
    log_action(db, "company_seal_uploaded", current_user.id, {"entity_id": s.entity_id, "subject": s.subject},
               request=request, resource_type="offer")
    return {"source": s.source, "subject": s.subject, "valid_to": s.valid_to.isoformat() if s.valid_to else None}


@router.post("/hiring/check-pdf")
async def check_pdf(file: UploadFile = File(...), db: Session = Depends(get_db), _: Employee = Depends(require_admin)):
    """Is this the PDF we signed, and is its seal intact?"""
    from app.services import pdf_seal
    data = await file.read(20_000_001)
    if not data or len(data) > 20_000_000:
        raise HTTPException(400, "A PDF (up to 20 MB)")
    from starlette.concurrency import run_in_threadpool     # pyHanko runs its own event loop
    return await run_in_threadpool(pdf_seal.check, db, data)


@router.get("/offers/{oid}/pdf")
def offer_pdf(oid: int, db: Session = Depends(get_db), _: Employee = Depends(require_admin)):
    o = _offer(db, oid)
    path = os.path.join(svc.OFFERS_DIR, os.path.basename(o.pdf_file)) if o.pdf_file else None
    if not path or not os.path.exists(path):
        raise HTTPException(404, "There is no signed letter yet")
    return filestore.send(path, media_type="application/pdf",
                        filename=f"offer-{o.candidate.name.replace(' ', '-')}-v{o.version}-signed.pdf")


# ─────────────────────────────────────────────────────────────── the candidate's link (no login)

def _public_view(db: Session, l) -> dict:
    c, o = l.candidate, l.offer
    return {"first_name": c.name.split(" ")[0], "company": (o.terms or {}).get("company") if o else None,
            "designation": c.designation, "joining_date": c.joining_date.isoformat(), "language": c.language,
            "status": o.status if o else None, "expires_at": o.expires_at.isoformat() if o else None,
            "otp_required": svc.otp_required(db), "phone": svc.mask(c.phone)}


@public.get("/{token}")
@limiter.limit("60/minute")
def public_offer(token: str, request: Request, db: Session = Depends(get_db)):
    return _public_view(db, svc.link(db, token, "offer"))


@public.post("/{token}/otp")
@limiter.limit("10/minute")
def public_otp(token: str, request: Request, db: Session = Depends(get_db)):
    return svc.send_otp(db, svc.link(db, token, "offer"))


@public.post("/{token}/verify")
@limiter.limit("20/minute")
def public_verify(token: str, payload: CodeIn, request: Request, db: Session = Depends(get_db)):
    return {"session": svc.verify_otp(db, svc.link(db, token, "offer"), payload.code)}


@public.get("/{token}/letter")
@limiter.limit("60/minute")
def public_letter(token: str, request: Request, x_link_session: Optional[str] = Header(None),
                  db: Session = Depends(get_db)):
    l = svc.link(db, token, "offer")
    svc.check_session(db, l, x_link_session)
    o = l.offer
    t = o.terms or {}
    from app.services import letter_view                # 28 O: view-only: page images, never the text
    return {**_public_view(db, l), "pages": letter_view.page_count(o.html), "pay": svc.pay_text(t) if t else None,
            "pay_parts": svc.pay_parts(t) if t else None,
            "signed_name": (o.signature or {}).get("name")}


@public.get("/{token}/letter/pages/{page}")
@limiter.limit("120/minute")
def public_letter_page(token: str, page: int, request: Request, x_link_session: Optional[str] = Header(None),
                       db: Session = Depends(get_db)):
    """28 O: one page of the letter as an image with the candidate's watermark (not kept by the browser)."""
    from fastapi.responses import Response

    from app.services import letter_view
    l = svc.link(db, token, "offer")
    svc.check_session(db, l, x_link_session)
    png = letter_view.page_png(l.offer.html, page, svc.view_mark(l.candidate))
    return Response(png, media_type="image/png", headers={"Cache-Control": "no-store, private",
                                                          "Content-Disposition": "inline"})


@public.post("/{token}/accept")
@limiter.limit("20/minute")
def public_accept(token: str, payload: AcceptIn, request: Request, x_link_session: Optional[str] = Header(None),
                  db: Session = Depends(get_db)):
    l = svc.link(db, token, "offer")
    svc.check_session(db, l, x_link_session)
    from app.core.rate_limit import client_key
    o = svc.accept(db, l, payload.full_name, client_key(request), request.headers.get("user-agent"),
                   svc.drawing_bytes(payload.drawing))
    from app.services import preboarding
    c = l.candidate
    if svc.is_conversion(c):
        # already an employee (an intern offered a job): bank, IDs and face are on file, so no
        # pre-boarding: ready for Day 1 at once
        preboarding.mark_ready_without_preboarding(db, c)
        return {"status": o.status, "joining_date": c.joining_date.isoformat(), "preboarding_link_sent": False,
                "ready": True}
    # Phase 11 C: the pre-boarding link goes out at once, and the onboarding journey starts
    started = preboarding.start(db, c, svc.public_base(request.headers.get("origin") or str(request.base_url)))
    return {"status": o.status, "joining_date": c.joining_date.isoformat(),
            "preboarding_link_sent": started.get("message") not in (None, "not sent")}


@public.post("/{token}/decline")
@limiter.limit("20/minute")
def public_decline(token: str, payload: DeclineIn, request: Request, x_link_session: Optional[str] = Header(None),
                   db: Session = Depends(get_db)):
    l = svc.link(db, token, "offer")
    svc.check_session(db, l, x_link_session)
    o = svc.decline(db, l, payload.reason or "")
    return {"status": o.status}
