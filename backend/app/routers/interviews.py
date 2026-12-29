"""
Roadmap 29 E: interview slots, interviews, scorecards, walk-in drives, decision.

  HR / managers (/api/recruit/interviews)
  GET  /?from=&to=&mine=&vacancy_id=&application_id=&status=   HR: all; others: theirs / their vacancies'
  POST /                                  schedule a round {application_id, slot_id | starts_at, ...}
  PUT  /{id}                              reschedule (counted) / change details
  POST /{id}/status                       {done | no_show | cancelled, result?}
  GET/PUT /{id}/scorecard                 the current interviewer's (or HR's) marks
  GET  /applications/{id}/panel           all rounds' scorecards side by side (HR, the hiring manager)
  POST /applications/{id}/select          -> the existing Candidate (offer flow)
  POST /applications/{id}/reject          {reason, tell}
  POST /applications/{id}/invite          a booking link by WhatsApp / SMS
  GET/POST /slots, POST /slots/suggest, DELETE /slots/{id}
  GET/POST /drives, PUT /drives/{id}, POST /drives/{id}/tokens, POST /drives/{id}/checkin,
  GET  /drives/{id}/queue, PUT /drive-tokens/{id}
  §70: POST /{id}/reply (a panel member: yes / no), GET /{id}/files/{fid} (the panel's pack),
       GET/PUT /{id}/sheet, POST /{id}/sheet/sign (the joint rating sheet), POST /applications/{id}/reserve

  Public (/api/public/interview), no login; ?lang= (else the candidate's language, else Accept-Language) for
  labels and errors
  GET/POST /book/{token}, POST /book/{token}/cancel, GET /token/{code}, GET /token/{code}/qr.png (the code as a QR)
"""
import io
from datetime import date, datetime, timedelta
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import get_current_user, require_admin
from app.core.langs import LANGS, direction
from app.core.rate_limit import limiter
from app.models.employee import Employee
from app.models.recruit import (MODES, Applicant, Application, DriveToken, Interview, InterviewSlot, Vacancy,
                                WalkInDrive)
from app.routers.candidates import EMPLOYMENT, PAY_BASES, TRACK_NAMES
from app.services import careers as careers_svc
from app.services import recruit_core as rc
from app.services import recruit_interviews as svc
from app.services.audit_service import log_action
from app.services.recruit_texts import t

router = APIRouter(prefix="/recruit/interviews", tags=["Interviews"])
public = APIRouter(prefix="/public/interview", tags=["Interview booking (public)"])

PAGE_TEXTS = ("book_title", "book_none", "book_done", "book_change", "book_cancel", "mode_in_person", "mode_phone",
              "mode_video", "app_closed")


# ─────────────────────────────────────────────────────────────── schemas

class ScheduleIn(BaseModel):
    application_id: int
    round_no: Optional[int] = Field(None, ge=1, le=20)
    slot_id: Optional[int] = None
    starts_at: Optional[datetime] = None            # no offset: the site's local time
    minutes: Optional[int] = Field(None, ge=5, le=480)
    mode: Optional[Literal[MODES]] = None
    place: Optional[str] = Field(None, max_length=300)
    interviewer_ids: Optional[list[int]] = None
    reception_ids: Optional[list[int]] = Field(None, max_length=10)      # §70
    notify: bool = True
    notice_reason: Optional[str] = Field(None, max_length=300)           # §80 D2: inside the minimum notice


class RescheduleIn(BaseModel):
    slot_id: Optional[int] = None
    starts_at: Optional[datetime] = None
    minutes: Optional[int] = Field(None, ge=5, le=480)
    mode: Optional[Literal[MODES]] = None
    place: Optional[str] = Field(None, max_length=300)
    interviewer_ids: Optional[list[int]] = None
    reception_ids: Optional[list[int]] = Field(None, max_length=10)      # §70
    notify: bool = True
    notice_reason: Optional[str] = Field(None, max_length=300)           # §80 D2


class StatusIn(BaseModel):
    status: Literal["done", "no_show", "cancelled"]
    result: Optional[Literal["pass", "fail", "hold"]] = None
    reason: Optional[str] = Field(None, max_length=300)
    notify: bool = True


class RatingIn(BaseModel):
    criterion: str = Field(..., min_length=1, max_length=120)
    score: Optional[int] = Field(None, ge=1, le=5)
    note: Optional[str] = Field(None, max_length=500)


class ScorecardIn(BaseModel):
    ratings: list[RatingIn] = []
    overall: Optional[int] = Field(None, ge=1, le=5)
    recommendation: Optional[Literal[svc.RECOMMENDATIONS]] = None
    note: Optional[str] = Field(None, max_length=4000)
    submit: bool = False


class ReplyIn(BaseModel):
    reply: Literal["yes", "no"]
    note: Optional[str] = Field(None, max_length=300)


class SheetRatingIn(BaseModel):
    trait: str = Field(..., max_length=40)
    score: Optional[int] = Field(None, ge=1, le=5)
    note: Optional[str] = Field(None, max_length=500)


class SheetIn(BaseModel):
    ratings: list[SheetRatingIn] = Field([], max_length=20)
    comments: Optional[str] = Field(None, max_length=4000)
    recommendation: Optional[Literal[svc.RECOMMENDATIONS]] = None
    version: Optional[int] = None


class VersionIn(BaseModel):
    version: Optional[int] = None


class ReserveIn(BaseModel):
    rank: Optional[Literal[2, 3]] = None


class FormIn(BaseModel):
    city: Optional[str] = Field(None, max_length=100)
    email: Optional[str] = Field(None, max_length=120)
    education: list[dict] = Field([], max_length=10)
    employers: list[dict] = Field([], max_length=15)
    references: list[dict] = Field([], max_length=3)
    declaration: bool = False
    typed_name: str = Field("", max_length=120)


class SelectIn(BaseModel):
    location_id: Optional[int] = None
    joining_date: date
    pay_basis: Literal[PAY_BASES] = "monthly"
    monthly_salary: Optional[float] = Field(None, ge=0, le=10_000_000)
    pay_rate: Optional[float] = Field(None, ge=0, le=1_000_000)
    salary_structure_id: Optional[int] = None
    ctc_annual: Optional[float] = Field(None, ge=0, le=1_000_000_000)
    shift_id: Optional[int] = None
    reporting_manager_id: Optional[int] = None
    department: Optional[str] = Field(None, max_length=100)
    designation: Optional[str] = Field(None, min_length=2, max_length=100)
    employment_type: Optional[Literal[EMPLOYMENT]] = None
    rejoin_of_id: Optional[int] = None
    internship_track: Optional[Literal[TRACK_NAMES]] = None
    internship_end: Optional[date] = None
    mentor_id: Optional[int] = None
    notes: Optional[str] = Field(None, max_length=2000)
    tell: bool = False


class RejectIn(BaseModel):
    reason: str = Field("", max_length=300)
    reason_code: Optional[str] = Field(None, max_length=30)      # §70: required (422 "Choose a reason")
    tell: bool = True


class SlotsIn(BaseModel):
    model_config = ConfigDict(populate_by_name=True)
    vacancy_id: int
    round_no: int = Field(1, ge=1, le=20)
    day: date
    day_to: Optional[date] = None
    from_: str = Field("09:00", alias="from", max_length=5)
    to: str = Field("17:00", max_length=5)
    minutes: int = Field(30, ge=5, le=480)
    gap: int = Field(0, ge=0, le=240)
    capacity: int = Field(1, ge=1, le=500)
    interviewer_ids: Optional[list[int]] = None
    mode: Optional[Literal[MODES]] = None
    place: Optional[str] = Field(None, max_length=300)
    skip_off_days: bool = True


class SuggestIn(BaseModel):
    vacancy_id: int
    round_no: int = Field(1, ge=1, le=20)
    day: date
    day_to: Optional[date] = None
    minutes: Optional[int] = Field(None, ge=5, le=480)
    interviewer_ids: Optional[list[int]] = None
    create: bool = False
    pick: Optional[list[str]] = None                # starts_at values to open (create); none: all
    capacity: int = Field(1, ge=1, le=500)
    mode: Optional[Literal[MODES]] = None
    place: Optional[str] = Field(None, max_length=300)


class DriveIn(BaseModel):
    location_id: int
    title: str = Field(..., min_length=2, max_length=150)
    vacancy_ids: list[int] = []
    day: date
    starts: str = Field("09:00", max_length=5)
    ends: str = Field("17:00", max_length=5)
    capacity: int = Field(100, ge=1, le=5000)
    venue: Optional[str] = Field(None, max_length=300)


class DriveUpdate(BaseModel):
    title: Optional[str] = Field(None, min_length=2, max_length=150)
    vacancy_ids: Optional[list[int]] = None
    day: Optional[date] = None
    starts: Optional[str] = Field(None, max_length=5)
    ends: Optional[str] = Field(None, max_length=5)
    capacity: Optional[int] = Field(None, ge=1, le=5000)
    venue: Optional[str] = Field(None, max_length=300)
    status: Optional[Literal[svc.DRIVE_STATUSES]] = None


class TokenIn(BaseModel):
    application_id: Optional[int] = None
    applicant_id: Optional[int] = None
    vacancy_id: Optional[int] = None
    name: Optional[str] = Field(None, min_length=2, max_length=120)     # a walk-in with no record yet
    phone: Optional[str] = Field(None, min_length=6, max_length=20)
    language: Literal[LANGS] = "en"
    consent: bool = False
    notify: bool = True

    @field_validator("phone")
    @classmethod
    def valid_phone(cls, v):
        from app.schemas.employee import _validate_phone
        return _validate_phone(v)


class CheckinIn(BaseModel):
    code: str = Field(..., min_length=4, max_length=64)


class TokenUpdate(BaseModel):
    status: Optional[Literal[svc.TOKEN_STATUSES]] = None
    test_marks: Optional[dict] = None


class BookIn(BaseModel):
    slot_id: int


class CancelIn(BaseModel):
    reason: Optional[str] = Field(None, max_length=300)


# ─────────────────────────────────────────────────────────────── helpers

def _one(db: Session, model, oid: int, what: str):
    row = db.query(model).filter(model.id == oid).first()
    if row is None:
        raise HTTPException(404, f"{what} not found")
    return row


def _application(db: Session, aid: int) -> Application:
    return _one(db, Application, aid, "Application")


def _interview(db: Session, iid: int) -> Interview:
    return _one(db, Interview, iid, "Interview")


def _drive(db: Session, did: int) -> WalkInDrive:
    return _one(db, WalkInDrive, did, "Drive")


def _manages(db: Session, user: Employee, v: Vacancy) -> bool:
    from app.services.recruit_applicants import is_acting_manager
    return svc.is_hr(user) or is_acting_manager(db, user, v)


def _utc(db: Session, v: Vacancy, dt: datetime | None) -> datetime | None:
    return svc.to_utc(dt, svc.vacancy_tz(db, v)) if dt is not None else None


def _view(db: Session, iv: Interview, user: Employee | None = None, tzs: dict | None = None,
          names: dict | None = None) -> dict:
    app = iv.application
    v = app.vacancy
    tzs = tzs if tzs is not None else {}
    tz = tzs.get(v.id) or tzs.setdefault(v.id, svc.vacancy_tz(db, v))
    names = names if names is not None else svc.names_of(db, iv.interviewer_ids or [])
    local = svc.to_local(iv.starts_at, tz)
    out = {"id": iv.id, "application_id": app.id, "applicant": {"id": app.applicant_id, "name": app.applicant.name},
           "vacancy": {"id": v.id, "code": v.code, "title": v.title}, "stage": app.stage, "round_no": iv.round_no,
           "round_name": iv.round_name, "kind": iv.kind, "mode": iv.mode, "starts_at": svc.iso(iv.starts_at),
           "local": local.isoformat(timespec="minutes"), "label": svc.label(local), "timezone": tz,
           "minutes": iv.minutes, "place": iv.place, "slot_id": iv.slot_id, "interviewer_ids": iv.interviewer_ids or [],
           "interviewers": [{"id": i, "name": names.get(i)} for i in iv.interviewer_ids or []], "status": iv.status,
           "result": iv.result, "booked_by": iv.booked_by, "reschedules": iv.reschedules, "reminders": iv.reminders or {},
           # §70
           "reception_ids": iv.reception_ids or [], "panel_replies": iv.panel_replies or {},
           "confirmed_at": svc.iso(iv.confirmed_at), "form_submitted": app.form_submitted_at is not None}
    from app.services import recruit_panel
    out.update(recruit_panel.follow_view(db, iv))                     # §80 D2: reply-by, not confirmed, form due
    if user is not None:
        mine = svc.my_card(db, iv, user)
        out["may_score"] = svc.may_score(user, iv)
        out["my_scorecard"] = "submitted" if mine and mine.submitted_at else ("draft" if mine else None)
    return out


def _public_interview(db: Session, iv: Interview, lang: str) -> dict:
    tz = svc.vacancy_tz(db, iv.application.vacancy)
    local = svc.to_local(iv.starts_at, tz)
    return {"id": iv.id, "round_no": iv.round_no, "round_name": iv.round_name, "starts_at": svc.iso(iv.starts_at),
            "local": local.isoformat(timespec="minutes"), "label": svc.label(local, lang), "timezone": tz,
            "minutes": iv.minutes, "mode": iv.mode, "place": iv.place, "status": iv.status, "slot_id": iv.slot_id,
            "confirmed": iv.confirmed_at is not None}


# ─────────────────────────────────────────────────────────────── interviews

@router.get("")
def list_interviews(from_: Optional[date] = Query(None, alias="from"), to: Optional[date] = None, mine: bool = False,
                    vacancy_id: Optional[int] = None, application_id: Optional[int] = None,
                    status: Optional[str] = None, db: Session = Depends(get_db),
                    user: Employee = Depends(get_current_user)):
    q = db.query(Interview)
    if application_id:
        q = q.filter(Interview.application_id == application_id)
    else:
        first = from_ or date.today() - timedelta(days=1)
        last = to or first + timedelta(days=30)
        q = q.filter(Interview.starts_at >= datetime.combine(first, datetime.min.time()) - timedelta(hours=14),
                     Interview.starts_at < datetime.combine(last + timedelta(days=1), datetime.min.time())
                     + timedelta(hours=14))
    if status:
        q = q.filter(Interview.status == status)
    if vacancy_id:
        q = q.join(Application, Application.id == Interview.application_id).filter(Application.vacancy_id == vacancy_id)
    tzs, out = {}, []
    rows = q.order_by(Interview.starts_at).limit(1000).all()
    names = svc.names_of(db, {i for iv in rows for i in iv.interviewer_ids or []})
    from app.services.recruit_applicants import acting_manager_ids
    acting = acting_manager_ids(db, user)
    for iv in rows:
        on = user.id in [int(i) for i in iv.interviewer_ids or []]
        if mine and not on:
            continue
        if not svc.is_hr(user) and not on and iv.application.vacancy.hiring_manager_id not in acting:
            continue
        row = _view(db, iv, user, tzs, names)
        if not application_id and not (from_ or date.min) <= date.fromisoformat(row["local"][:10]) <= (to or date.max):
            continue
        out.append(row)
    return out[:500]


@router.post("", status_code=201)
def schedule_interview(payload: ScheduleIn, db: Session = Depends(get_db), user: Employee = Depends(require_admin)):
    app = _application(db, payload.application_id)
    if payload.slot_id:
        iv = svc.book(db, app, payload.slot_id, by="hr", hr_id=user.id, send=payload.notify, warn=True,
                      notice_reason=payload.notice_reason)
    else:
        if payload.starts_at is None:
            raise svc.field_error("starts_at", "Pick a time or an open slot")
        n = payload.round_no or svc.next_round(db, app)
        if n is None:
            raise svc.field_error("round_no", "Every round is done: pick the round")
        iv = svc.schedule(db, app, round_no=n, starts_at=_utc(db, app.vacancy, payload.starts_at),
                          minutes=payload.minutes, mode=payload.mode, place=payload.place,
                          interviewer_ids=payload.interviewer_ids, hr_id=user.id, send=payload.notify,
                          reception_ids=payload.reception_ids, warn=True, notice_reason=payload.notice_reason)
    if payload.slot_id and payload.reception_ids is not None:
        from app.services import recruit_panel
        recruit_panel.set_reception(db, iv, payload.reception_ids)
        db.commit()
    return _view(db, iv, user)


# ─────────────────────────────────────────────────────────────── slots

@router.get("/slots")
def list_slots(vacancy_id: Optional[int] = None, round_no: Optional[int] = None,
               from_: Optional[date] = Query(None, alias="from"), to: Optional[date] = None, open_only: bool = False,
               db: Session = Depends(get_db), _: Employee = Depends(require_admin)):
    q = db.query(InterviewSlot)
    if vacancy_id:
        q = q.filter(InterviewSlot.vacancy_id == vacancy_id)
    if round_no:
        q = q.filter(InterviewSlot.round_no == round_no)
    first = from_ or date.today()
    q = q.filter(InterviewSlot.starts_at >= datetime.combine(first, datetime.min.time()) - timedelta(hours=14))
    if to:
        q = q.filter(InterviewSlot.starts_at < datetime.combine(to + timedelta(days=1), datetime.min.time())
                     + timedelta(hours=14))
    if open_only:
        q = q.filter(InterviewSlot.booked < InterviewSlot.capacity)
    rows = q.order_by(InterviewSlot.starts_at).limit(1000).all()
    names = svc.names_of(db, {i for s in rows for i in s.interviewer_ids or []})
    tzs: dict = {}
    out = []
    for s in rows:
        if s.vacancy_id not in tzs:
            v = db.query(Vacancy).filter(Vacancy.id == s.vacancy_id).first()
            tzs[s.vacancy_id] = svc.vacancy_tz(db, v) if v else "UTC"
        out.append(svc.slot_view(s, tzs[s.vacancy_id], names=names))
    return out


@router.post("/slots", status_code=201)
def make_slots(payload: SlotsIn, db: Session = Depends(get_db), user: Employee = Depends(require_admin)):
    v = _one(db, Vacancy, payload.vacancy_id, "Vacancy")
    made = svc.bulk_slots(db, v, round_no=payload.round_no, day=payload.day, day_to=payload.day_to,
                          start=payload.from_, end=payload.to, minutes=payload.minutes, capacity=payload.capacity,
                          interviewer_ids=payload.interviewer_ids, mode=payload.mode, place=payload.place,
                          gap=payload.gap, skip_off_days=payload.skip_off_days, by=user.id)
    db.commit()
    tz = svc.vacancy_tz(db, v)
    names = svc.names_of(db, {i for s in made for i in s.interviewer_ids or []})
    return {"made": len(made), "items": [svc.slot_view(s, tz, names=names) for s in made]}


@router.post("/slots/suggest")
def suggest_slots(payload: SuggestIn, db: Session = Depends(get_db), user: Employee = Depends(require_admin)):
    v = _one(db, Vacancy, payload.vacancy_id, "Vacancy")
    found = svc.suggest(db, v, round_no=payload.round_no, day=payload.day, day_to=payload.day_to,
                        minutes=payload.minutes, interviewer_ids=payload.interviewer_ids)
    if not payload.create:
        return {"items": found, "made": 0}
    picks = [f for f in found if payload.pick is None or f["starts_at"] in set(payload.pick)]
    made = svc.make_suggested(db, v, picks, capacity=payload.capacity, mode=payload.mode, place=payload.place,
                              by=user.id)
    db.commit()
    tz = svc.vacancy_tz(db, v)
    return {"items": [svc.slot_view(s, tz) for s in made], "made": len(made)}


@router.delete("/slots/{sid}")
def delete_slot(sid: int, db: Session = Depends(get_db), user: Employee = Depends(require_admin)):
    s = _one(db, InterviewSlot, sid, "Slot")
    if s.booked > 0:
        raise HTTPException(409, f"{s.booked} booked on this slot: move or cancel those interviews first")
    db.delete(s)
    log_action(db, "interview_slot_deleted", user.id, {"vacancy": s.vacancy_id}, resource_type="interview_slot",
               resource_id=sid)
    db.commit()
    return {"ok": True}


# ─────────────────────────────────────────────────────────────── per application

@router.get("/applications/{aid}/panel")
def application_panel(aid: int, db: Session = Depends(get_db), user: Employee = Depends(get_current_user)):
    app = _application(db, aid)
    if not _manages(db, user, app.vacancy):
        raise HTTPException(403, "Only HR or the job's hiring manager see the panel")
    return svc.panel(db, app)


@router.post("/applications/{aid}/select", status_code=201)
def select_application(aid: int, payload: SelectIn, db: Session = Depends(get_db),
                       user: Employee = Depends(require_admin)):
    from app.services import candidates as csvc
    app = _application(db, aid)
    c, dup, filled, warning = svc.select(db, app, payload.model_dump(), user)
    out = {"candidate": csvc.view(c), "application_id": app.id, "stage": app.stage, "vacancy_filled": filled,
           "band_warning": warning}
    if dup["former"] and not c.rejoin_of_id:
        out["possible_rejoin"] = dup["former"]
    return out


@router.post("/applications/{aid}/reject")
def reject_application(aid: int, payload: RejectIn, db: Session = Depends(get_db),
                       user: Employee = Depends(require_admin)):
    app = svc.reject(db, _application(db, aid), reason=payload.reason.strip(), tell=payload.tell, user=user,
                     reason_code=payload.reason_code)
    return {"id": app.id, "stage": app.stage, "told": bool(app.told_at and payload.tell)}


@router.post("/applications/{aid}/reserve")
def reserve_application(aid: int, payload: ReserveIn, db: Session = Depends(get_db),
                        user: Employee = Depends(require_admin)):
    """§70: mark the 2nd / 3rd choice (null: none)."""
    app = svc.reserve(db, _application(db, aid), payload.rank, user)
    return svc.panel(db, app)


@router.post("/applications/{aid}/invite")
def invite_application(aid: int, db: Session = Depends(get_db), user: Employee = Depends(require_admin)):
    return svc.invite(db, _application(db, aid), hr_id=user.id)


# ─────────────────────────────────────────────────────────────── walk-in drives

def _drive_vacancies(db: Session, entity_id: int, ids: list[int]) -> list[int]:
    ids = sorted({int(i) for i in ids or []})
    got = {v.id for v in db.query(Vacancy).filter(Vacancy.id.in_(ids or [-1]), Vacancy.entity_id == entity_id)}
    if got != set(ids):
        raise svc.field_error("vacancy_ids", "A job was not found in this company")
    return ids


@router.get("/drives")
def list_drives(status: Optional[str] = None, from_: Optional[date] = Query(None, alias="from"),
                db: Session = Depends(get_db), _: Employee = Depends(require_admin)):
    q = db.query(WalkInDrive)
    if status:
        q = q.filter(WalkInDrive.status == status)
    if from_:
        q = q.filter(WalkInDrive.day >= from_)
    return [svc.drive_view(db, d) for d in q.order_by(WalkInDrive.day.desc(), WalkInDrive.id.desc()).limit(200)]


def _check_drive_day(db: Session, location_id: int, entity_id: int, day: date) -> None:
    today = svc.to_local(svc.utcnow(), svc.tz_of(db, location_id, entity_id)).date()
    if day < today:
        raise svc.field_error("day", "Pick today or a later day")
    if day > today + timedelta(days=366):
        raise svc.field_error("day", "Pick a day within the next year")


@router.post("/drives", status_code=201)
def make_drive(payload: DriveIn, db: Session = Depends(get_db), user: Employee = Depends(require_admin)):
    from app.models.location import Location
    from app.services import org_scope
    loc = db.query(Location).filter(Location.id == payload.location_id).first()
    if loc is None:
        raise svc.field_error("location_id", "Choose a site")
    ent = org_scope.entity_of_location(db, loc)
    if ent is None:
        raise svc.field_error("location_id", "This site has no company")
    if svc.hhmm(payload.ends, "ends") <= svc.hhmm(payload.starts, "starts"):
        raise svc.field_error("ends", "The end must be after the start")
    _check_drive_day(db, loc.id, ent.id, payload.day)
    d = WalkInDrive(entity_id=ent.id, location_id=loc.id, title=payload.title.strip(),
                    vacancy_ids=_drive_vacancies(db, ent.id, payload.vacancy_ids), day=payload.day,
                    starts=payload.starts, ends=payload.ends, capacity=payload.capacity, venue=payload.venue,
                    created_by=user.id)
    db.add(d)
    db.flush()
    log_action(db, "drive_made", user.id, {"title": d.title, "day": d.day.isoformat()}, resource_type="walkin_drive",
               resource_id=d.id)
    db.commit()
    return svc.drive_view(db, d)


@router.put("/drives/{did}")
def update_drive(did: int, payload: DriveUpdate, db: Session = Depends(get_db), user: Employee = Depends(require_admin)):
    d = _drive(db, did)
    data = payload.model_dump(exclude_unset=True)
    if "vacancy_ids" in data:
        data["vacancy_ids"] = _drive_vacancies(db, d.entity_id, data["vacancy_ids"])
    if svc.hhmm(data.get("ends", d.ends), "ends") <= svc.hhmm(data.get("starts", d.starts), "starts"):
        raise svc.field_error("ends", "The end must be after the start")
    if data.get("day") is not None and data["day"] != d.day:
        _check_drive_day(db, d.location_id, d.entity_id, data["day"])
    elif "day" in data and data["day"] is None:
        data.pop("day")
    if "capacity" in data:
        n = db.query(DriveToken).filter(DriveToken.drive_id == d.id).count()
        if data["capacity"] < n:
            raise svc.field_error("capacity", f"{n} tokens are already given")
    for k, v in data.items():
        setattr(d, k, v)
    log_action(db, "drive_changed", user.id, {k: str(v) for k, v in data.items()}, resource_type="walkin_drive",
               resource_id=d.id)
    db.commit()
    return svc.drive_view(db, d)


@router.post("/drives/{did}/tokens", status_code=201)
def give_token(did: int, payload: TokenIn, db: Session = Depends(get_db), user: Employee = Depends(require_admin)):
    d = _drive(db, did)
    app = None
    if payload.application_id:
        app = _application(db, payload.application_id)
        a = app.applicant
    elif payload.applicant_id:
        a = _one(db, Applicant, payload.applicant_id, "Applicant")
    elif payload.name and payload.phone:
        if not payload.consent:
            raise svc.field_error("consent", "The person must agree to us keeping their details")
        a, _ = rc.upsert_applicant(db, d.entity_id, name=payload.name, phone=payload.phone, language=payload.language,
                                   source="walk_in", source_detail=d.title, consent=True, by=user.id)
    else:
        raise svc.field_error("applicant_id", "Pick the applicant (or type the name and phone)")
    if a.erased_at:
        raise svc.field_error("applicant_id", "This applicant's data was deleted", 409)
    if a.entity_id != d.entity_id:
        raise svc.field_error("applicant_id", "This person applied to another company")
    if app is None:
        vid = payload.vacancy_id or (d.vacancy_ids[0] if len(d.vacancy_ids or []) == 1 else None)
        if vid is not None:
            if vid not in (d.vacancy_ids or []):
                raise svc.field_error("vacancy_id", "This job is not part of the drive")
            vac = _one(db, Vacancy, vid, "Vacancy")
            if vac.status in ("closed", "filled"):
                raise svc.field_error("vacancy_id", f"This job is {vac.status}: no new applications", 409)
            app, _ = rc.apply(db, a, vac, source="walk_in", by=user.id)
    tok = svc.issue_token(db, d, a, app, send=payload.notify, by=user.id)
    return svc.token_view(db, tok)


@router.post("/drives/{did}/checkin")
def check_in(did: int, payload: CheckinIn, db: Session = Depends(get_db), user: Employee = Depends(require_admin)):
    return svc.checkin(db, _drive(db, did), payload.code, by=user.id)


@router.get("/drives/{did}/queue")
def drive_queue(did: int, db: Session = Depends(get_db), _: Employee = Depends(require_admin)):
    return svc.queue(db, _drive(db, did))


@router.put("/drive-tokens/{tid}")
def update_token(tid: int, payload: TokenUpdate, db: Session = Depends(get_db),
                 user: Employee = Depends(require_admin)):
    tok = db.query(DriveToken).filter(DriveToken.id == tid).first()
    if tok is None:
        raise HTTPException(404, "Token not found")
    d = _drive(db, tok.drive_id)                         # in this HR's companies
    svc.update_token(db, tok, d, status=payload.status, marks=payload.test_marks, by=user.id)
    return svc.token_view(db, tok)


# ─────────────────────────────────────────────────────────────── one interview

@router.put("/{iid}")
def reschedule_interview(iid: int, payload: RescheduleIn, db: Session = Depends(get_db),
                         user: Employee = Depends(require_admin)):
    iv = _interview(db, iid)
    iv = svc.reschedule(db, iv, starts_at=_utc(db, iv.application.vacancy, payload.starts_at), slot_id=payload.slot_id,
                        minutes=payload.minutes, mode=payload.mode, place=payload.place,
                        interviewer_ids=payload.interviewer_ids, hr_id=user.id, send=payload.notify,
                        reception_ids=payload.reception_ids, warn=True, notice_reason=payload.notice_reason)
    return _view(db, iv, user)


@router.post("/{iid}/status")
def interview_status(iid: int, payload: StatusIn, db: Session = Depends(get_db),
                     user: Employee = Depends(require_admin)):
    iv = svc.set_status(db, _interview(db, iid), payload.status, result=payload.result, reason=payload.reason,
                        hr_id=user.id, send=payload.notify)
    return _view(db, iv, user)


@router.get("/{iid}/scorecard")
def get_scorecard(iid: int, db: Session = Depends(get_db), user: Employee = Depends(get_current_user)):
    iv = _interview(db, iid)
    writer, reader = svc.may_score(user, iv), svc.may_read_cards(user, iv)
    if not (writer or reader):
        raise HTTPException(403, "Only the interviewers on this interview, HR or the hiring manager see its scorecard")
    return {"interview": _view(db, iv, user), "criteria": svc.criteria_of(iv.application.vacancy, iv.round_no),
            "scorecard": svc.card_view(svc.my_card(db, iv, user)) if writer else None, "read_only": not writer,
            "scorecards": svc.visible_cards(db, iv, user) if reader else [],
            "recommendations": list(rc.hire_choices(db))}                 # §80 D3


@router.put("/{iid}/scorecard")
def put_scorecard(iid: int, payload: ScorecardIn, db: Session = Depends(get_db),
                  user: Employee = Depends(get_current_user)):
    iv = _interview(db, iid)
    sc = svc.save_scorecard(db, iv, user, ratings=[r.model_dump() for r in payload.ratings], overall=payload.overall,
                            recommendation=payload.recommendation, note=payload.note, submit=payload.submit)
    return {"criteria": svc.criteria_of(iv.application.vacancy, iv.round_no), "scorecard": svc.card_view(sc)}


@router.get("/{iid}")
def get_interview(iid: int, db: Session = Depends(get_db), user: Employee = Depends(get_current_user)):
    iv = _interview(db, iid)
    if not (svc.may_score(user, iv) or _manages(db, user, iv.application.vacancy)):
        raise HTTPException(403, "Not your interview")
    out = _view(db, iv, user)
    mine = svc.my_card(db, iv, user)
    out["scorecards"] = (svc.visible_cards(db, iv, user) if svc.may_read_cards(user, iv)
                         else [svc.card_view(mine)] if mine else [])
    out["criteria"] = svc.criteria_of(iv.application.vacancy, iv.round_no)
    out["recommendations"] = list(rc.hire_choices(db))                      # §80 D3
    from app.services import recruit_panel                                  # §70: the candidate pack and the sheet
    out["pack"] = recruit_panel.pack_of(db, iv, user) if recruit_panel.may_open_pack(db, iv, user) else None
    out["sheet"] = recruit_panel.sheet_summary(db, iv)
    out["reception"] = [{"id": i, "name": n} for i, n in svc.names_of(db, iv.reception_ids or []).items()]
    return out


@router.post("/{iid}/reply")
def panel_reply(iid: int, payload: ReplyIn, db: Session = Depends(get_db), user: Employee = Depends(get_current_user)):
    """§70: a panel member confirms the time or says they can't come."""
    from app.services import recruit_panel
    iv = recruit_panel.reply(db, user, _interview(db, iid), payload.reply, payload.note)
    return _view(db, iv, user)


@router.get("/{iid}/files/{fid}")
def pack_file(iid: int, fid: int, db: Session = Depends(get_db), user: Employee = Depends(get_current_user)):
    """§70: the resume (or another file) of this interview's candidate, for its panel."""
    from app.services import filestore, recruit_panel
    f = recruit_panel.file_for(db, _interview(db, iid), user, fid)
    return filestore.send(f.path, f.mime, f.filename, inline=(f.mime or "").startswith(("image/", "application/pdf")))


@router.get("/{iid}/sheet")
def get_sheet(iid: int, db: Session = Depends(get_db), user: Employee = Depends(get_current_user)):
    from app.services import recruit_panel
    iv = _interview(db, iid)
    if not (svc.may_score(user, iv) or _manages(db, user, iv.application.vacancy)):
        raise HTTPException(403, "Only the panel, HR or the hiring manager see the rating sheet")
    return recruit_panel.sheet_view(db, iv, user)


@router.put("/{iid}/sheet")
def put_sheet(iid: int, payload: SheetIn, db: Session = Depends(get_db), user: Employee = Depends(get_current_user)):
    from app.services import recruit_panel
    iv = _interview(db, iid)
    recruit_panel.save_sheet(db, iv, user, ratings=[r.model_dump() for r in payload.ratings], comments=payload.comments,
                             recommendation=payload.recommendation, version=payload.version)
    return recruit_panel.sheet_view(db, iv, user)


@router.post("/{iid}/sheet/sign")
def sign_sheet(iid: int, payload: Optional[VersionIn] = None, db: Session = Depends(get_db),
               user: Employee = Depends(get_current_user)):
    from app.services import recruit_panel
    iv = _interview(db, iid)
    recruit_panel.sign(db, iv, user, payload.version if payload else None)
    return recruit_panel.sheet_view(db, iv, user)


# ─────────────────────────────────────────────────────────────── public: the candidate's link

def _ask_lang(request: Request, lang: Optional[str] = None) -> Optional[str]:
    """?lang= when it is one of ours, else None (the candidate's own language is used)."""
    want = lang or request.query_params.get("lang")
    return want if want in LANGS else None


def _err_lang(request: Request, lang: Optional[str] = None) -> str:
    return careers_svc.pick_lang(_ask_lang(request, lang), accept=request.headers.get("accept-language"))


def _booking(db: Session, token: str, lang: str = "en") -> Application:
    try:
        link = rc.open_link(db, token, "book")
    except HTTPException as e:
        raise careers_svc.link_error(e, lang) from None
    app = (db.query(Application).filter(Application.id == link.application_id).execution_options(skip_scope=True)
           .first()) if link.application_id else None
    if app is None or app.applicant.erased_at:
        raise HTTPException(404, t(lang, "e_link_bad"), headers={"X-Reason": "invalid"})
    return app


def _cand_lang(request: Request, app: Application, lang: Optional[str] = None) -> str:
    a = app.applicant
    return _ask_lang(request, lang) or (a.language if a.language in LANGS else _err_lang(request))


@public.get("/book/{token}")
@limiter.limit("60/minute")
def public_booking(token: str, request: Request, lang: Optional[str] = None, db: Session = Depends(get_db)):
    app = _booking(db, token, _err_lang(request, lang))
    a, v = app.applicant, app.vacancy
    lang = _cand_lang(request, app, lang)
    n = svc.next_round(db, app)
    r = svc.round_of(v, n) if n else None
    cur = svc.scheduled(db, app, n) if n else None
    closed = app.stage in svc.CLOSED
    return {"name": (a.name or "").split(" ")[0], "job": svc.job_title(v, lang), "code": v.code, "language": lang,
            "dir": direction(lang), "timezone": svc.vacancy_tz(db, v), "closed": closed,
            "round": ({"no": n, "name": svc.round_name(r, lang), "kind": r["kind"], "mode": r["mode"],
                       "minutes": r["minutes"]} if r else None),
            "current": _public_interview(db, cur, lang) if cur else None,
            "moves_left": max(0, svc.MAX_CANDIDATE_MOVES - (cur.reschedules if cur else 0)),
            "form_submitted": app.form_submitted_at is not None,                     # §70
            "slots": [] if closed else svc.open_slots(db, app, lang=lang),
            "texts": {k: t(lang, k) for k in PAGE_TEXTS}}


@public.post("/book/{token}")
@limiter.limit("10/minute")
def public_book(token: str, payload: BookIn, request: Request, lang: Optional[str] = None,
                db: Session = Depends(get_db)):
    app = _booking(db, token, _err_lang(request, lang))
    lang = _cand_lang(request, app, lang)
    iv = svc.book(db, app, payload.slot_id, by="candidate", lang=lang)
    return {"ok": True, "interview": _public_interview(db, iv, lang)}


@public.post("/book/{token}/cancel")
@limiter.limit("10/minute")
def public_cancel(token: str, request: Request, payload: Optional[CancelIn] = None, lang: Optional[str] = None,
                  db: Session = Depends(get_db)):
    app = _booking(db, token, _err_lang(request, lang))
    iv = svc.scheduled(db, app)
    if iv is None:
        raise HTTPException(404, t(_cand_lang(request, app, lang), "e_no_interview"))
    svc.cancel(db, iv, by="candidate", reason=payload.reason if payload else None)
    return {"ok": True}


@public.post("/book/{token}/form")
@limiter.limit("10/minute")
def public_form_link(token: str, request: Request, lang: Optional[str] = None, db: Session = Depends(get_db)):
    """§70: the application form, from the booking page (a fresh link)."""
    from app.services import recruit_panel
    app = _booking(db, token, _err_lang(request, lang))
    return {"path": recruit_panel.form_link(db, app)}


@public.post("/book/{token}/confirm")
@limiter.limit("10/minute")
def public_confirm(token: str, request: Request, lang: Optional[str] = None, db: Session = Depends(get_db)):
    """§70: the candidate confirms they will come."""
    from app.services import recruit_panel
    app = _booking(db, token, _err_lang(request, lang))
    iv = recruit_panel.confirm(db, app)
    return {"ok": True, "confirmed_at": svc.iso(iv.confirmed_at)}


def _form_app(db: Session, token: str, lang: str) -> Application:
    try:
        link = rc.open_link(db, token, "form")
    except HTTPException as e:
        raise careers_svc.link_error(e, lang) from None
    app = (db.query(Application).filter(Application.id == link.application_id).execution_options(skip_scope=True)
           .first()) if link.application_id else None
    if app is None or app.applicant.erased_at:
        raise HTTPException(404, t(lang, "e_link_bad"), headers={"X-Reason": "invalid"})
    return app


@public.get("/form/{token}")
@limiter.limit("60/minute")
def public_form(token: str, request: Request, lang: Optional[str] = None, db: Session = Depends(get_db)):
    """§70: the application form before the interview (filled from the resume)."""
    from app.services import recruit_panel
    app = _form_app(db, token, _err_lang(request, lang))
    lang = _cand_lang(request, app, lang)
    return {**recruit_panel.form_view(app), "language": lang, "dir": direction(lang),
            "closed": app.stage in svc.CLOSED}


@public.post("/form/{token}")
@limiter.limit("10/minute")
def public_form_save(token: str, payload: FormIn, request: Request, lang: Optional[str] = None,
                     db: Session = Depends(get_db)):
    from app.services import recruit_panel
    app = _form_app(db, token, _err_lang(request, lang))
    return recruit_panel.save_form(db, app, payload.model_dump(), ip=request.client.host if request.client else None)


def _token(db: Session, code: str, lang: str) -> DriveToken:
    tok = db.query(DriveToken).filter(DriveToken.code == code[:64]).first() if code else None
    if tok is None:
        raise HTTPException(404, t(lang, "e_token_bad"))
    return tok


@public.get("/token/{code}")
@limiter.limit("60/minute")
def public_token(code: str, request: Request, lang: Optional[str] = None, db: Session = Depends(get_db)):
    tok = _token(db, code, _err_lang(request, lang))
    d = db.query(WalkInDrive).filter(WalkInDrive.id == tok.drive_id).execution_options(skip_scope=True).first()
    a = db.query(Applicant).filter(Applicant.id == tok.applicant_id).execution_options(skip_scope=True).first()
    view = svc.drive_view(db, d)
    return {"number": tok.number, "status": tok.status, "name": (a.name or "").split(" ")[0] if a else None,
            "code": tok.code, "qr": f"/api/public/interview/token/{tok.code}/qr.png",
            "drive": {"title": d.title, "day": view["day"], "starts": d.starts, "ends": d.ends,
                      "venue": d.venue, "location": view["location"], "status": d.status}}


@public.get("/token/{code}/qr.png")
@limiter.limit("30/minute")
def public_token_qr(code: str, request: Request, db: Session = Depends(get_db)):
    import segno
    tok = _token(db, code, _err_lang(request))
    buf = io.BytesIO()
    segno.make(tok.code, error="m").save(buf, kind="png", scale=10, border=2)
    return Response(buf.getvalue(), media_type="image/png",
                    headers={"Cache-Control": "private, max-age=3600", "X-Content-Type-Options": "nosniff"})
