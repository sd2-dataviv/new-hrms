"""
Phase 13: exits.

  GET  /exits                         HR: all; a manager: their team's; an employee: their own
  GET  /exits/me                      my exit (if any) and my notice: days, the earliest last day
  POST /exits/resign                  {reason_code, reason, requested_last_day}
  POST /exits                         HR starts one: {employee_id, kind, reason, last_day, note}
  GET  /exits/suggestions             HR: on notice (not confirmed) without an exit yet
  GET/PUT /exits/settings             HR: notice days per country, alumni days
  GET  /exits/interviews/summary      HR: exit interview totals (anonymous answers only here)
  GET  /exits/{id}
  POST /exits/{id}/acknowledge        the manager: {note, proposed_last_day}
  POST /exits/{id}/approve            HR: {last_day, shortfall: waived|recovered, note}
  POST /exits/{id}/withdraw           the employee (or HR) before approval: {note}
  PUT  /exits/{id}/last-day           HR: {last_day, shortfall}
  POST /exits/{id}/interview          the employee: {main_reason, ratings{...}, would_return, comments, anonymous}
  POST /exits/{id}/settlement         HR: F&F prefilled as a draft ({override} if clearance is open)
  POST /exits/{id}/letters            HR: relieving + experience letters, published
  POST /exits/{id}/letters/{kind}     §77 HR: termination / labour_notice (HR's draft) / retirement / leaving_tax;
                                      §79 Jamaica: p45 / nis_contributions
  POST/GET /exits/{id}/resignation-letter   §77 the signed letter: the person while it is open, or HR
  POST /exits/{id}/end-access         HR: access off now (otherwise at the end of the last day); {urgent: true}:
                                      69: any approved exit, with tasks for IT, Security and Finance
  POST /exits/{id}/release            69 HR: a confidential exit told to the person and their manager
  PUT  /exits/{id}/next-of-kin        69 HR: {name, relation, phone, email, address}
  PUT  /exits/{id}/documents-posted   69 HR: {posted_on, address} (absconding)
  PUT  /exits/{id}/meeting            69 HR: {at, minutes, place, note, send}
  GET  /exits/alerts, POST /exits/alerts/{id}/close|start   69 HR: absent with no word, retirement due
  §80 (phase 14):
  PUT  /exits/alerts/{id}/confirmations/{manager|kin}   HR: who confirmed an absence, when and how
  POST/DELETE/GET /exits/settings/counselling-file      HR: the counselling PDF shared with a redundancy
  GET  /exits/interview-templates     HR: the SOP's exit interview form, to start from
  POST /exits/{id}/pension-notice     HR (pay): {member_type, plan_number}: the notice, HR's draft; the statement due
  POST /exits/{id}/checklist          HR: the separation checklist to the person, signed by e-sign
  POST /exits/{id}/fixed-asset-notice HR: the assets returned, for Finance
  POST /exits/{id}/counselling        HR: the counselling information to the person (again)
  PUT  /exits/{id}/meetings/{manager|hr}   HR: a redundancy's two meetings
  POST /exits/{id}/email-documents    HR: {to}: the final documents by e-mail
  POST /exits/{id}/death-notice/show  HR: the notice in the feed and by e-mail to all staff
  PUT  /exits/{id}/payee-split        HR (pay): {nominees: [{name, relation, share}]}: a death's F&F by shares
"""
from datetime import date, datetime, timedelta
from typing import Literal, Optional

from fastapi import APIRouter, Depends, File, HTTPException, Query, Request, UploadFile
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import get_current_user, is_manager_of, require_admin, require_pay_hr
from app.models.employee import Employee
from app.models.exit import KINDS, OPEN, REASONS, ExitCase
from app.services import exits as svc
from app.services.audit_service import log_action

router = APIRouter(prefix="/exits", tags=["Exits"])
LABELS = {
    "kinds": {"resignation": "Resignation", "termination": "Termination", "end_of_contract": "End of contract",
              "absconding": "Absconding", "retirement": "Retirement", "death": "Death",
              "not_confirmed": "Not confirmed after probation", "other": "Other", "redundancy": "Redundancy"},
    "reasons": {"better_pay": "Better pay elsewhere", "career_growth": "Career growth", "relocation": "Moving city",
                "family": "Family reasons", "health": "Health", "studies": "Studies", "manager": "My manager",
                "workload": "Workload / hours", "culture": "Work culture", "retirement": "Retirement", "other": "Other"},
    "ratings": {"manager": "My manager", "pay": "Pay", "growth": "Growth", "workload": "Workload", "culture": "Culture"},
    "confirm_how": {"phone": "Phone call", "email": "E-mail", "in_person": "In person",                    # §80
                    "message": "Message (WhatsApp or SMS)", "letter": "Letter", "other": "Other"},
}


class ResignIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reason_code: Optional[Literal[REASONS]] = None
    reason: Optional[str] = Field(None, max_length=2000)
    requested_last_day: Optional[date] = None


class KinIn(BaseModel):
    name: Optional[str] = Field(None, max_length=120)
    relation: Optional[str] = Field(None, max_length=60)
    phone: Optional[str] = Field(None, max_length=30)
    email: Optional[str] = Field(None, max_length=120)
    address: Optional[str] = Field(None, max_length=300)


class StartIn(BaseModel):
    employee_id: int
    kind: Literal[KINDS]
    reason: Optional[str] = Field(None, max_length=2000)
    last_day: date
    note: Optional[str] = Field(None, max_length=500)
    reports_to_id: Optional[int] = None
    confidential: bool = False                       # 69: termination, redundancy, not confirmed
    notice_pay_days: Optional[int] = Field(None, ge=0, le=365)   # 69: paid in lieu of notice; §79: none = the law's
    next_of_kin: Optional[KinIn] = None              # 69: default from the emergency contact (death, absconding)


class AckIn(BaseModel):
    note: Optional[str] = Field(None, max_length=500)
    proposed_last_day: Optional[date] = None


class ApproveIn(BaseModel):
    last_day: date
    shortfall: Literal["none", "waived", "recovered"] = "none"
    note: Optional[str] = Field(None, max_length=500)
    reports_to_id: Optional[int] = None      # 37 B4: their reportees' new manager (default: the leaver's manager)


class LastDayIn(BaseModel):
    last_day: date
    shortfall: Optional[Literal["none", "waived", "recovered"]] = None


class NoteIn(BaseModel):
    note: Optional[str] = Field(None, max_length=300)


class InterviewIn(BaseModel):
    main_reason: Optional[Literal[REASONS]] = None
    ratings: dict = {}
    answers: Optional[dict] = Field(None, max_length=30)   # §80: HR's form, by section
    would_return: Optional[bool] = None
    comments: Optional[str] = Field(None, max_length=2000)
    anonymous: bool = False


class SettlementIn(BaseModel):
    override: Optional[str] = Field(None, max_length=300)


class SettingsIn(BaseModel):
    notice_days: Optional[dict[str, int]] = None
    alumni_days: Optional[int] = Field(None, ge=0, le=3 * 365)
    abandon_days: Optional[int] = None               # 69: 0 = off
    retirement_age: Optional[int] = None             # 69: 0 = none
    retirement_ages: Optional[dict[str, Optional[int]]] = None   # 69: per company id; null = the default
    retirement_ages_by_gender: Optional[dict[str, Optional[dict[str, Optional[int]]]]] = None   # §79: {id: {male, female}}
    cover_months: Optional[dict[str, int]] = None    # 69: health cover after the last day, by kind
    welfare_amounts: Optional[dict[str, Optional[float]]] = None   # §77: per company id; 0 or null = none
    pension_statement_days: Optional[int] = None     # §80: working days for the pension administrator's statement
    interview_form: Optional[dict] = None            # §80: {} = the five ratings
    counselling_text: Optional[str] = Field(None, max_length=8000)  # §80: checked to 4000 by the service


class PensionIn(BaseModel):                          # §80
    member_type: Optional[str] = Field(None, max_length=30)
    plan_number: Optional[str] = Field(None, max_length=120)


class ConfirmIn(BaseModel):                          # §80
    name: str = Field(..., max_length=200)
    relation: Optional[str] = Field(None, max_length=120)
    at: datetime
    how: str = Field(..., max_length=20)
    note: Optional[str] = Field(None, max_length=600)


class EmailDocsIn(BaseModel):                        # §80
    to: Optional[str] = Field(None, max_length=200)


class SplitIn(BaseModel):                            # §80
    nominees: list[dict] = Field(default_factory=list, max_length=10)


class PostedIn(BaseModel):
    posted_on: date
    address: str = Field(..., max_length=300)


class MeetingIn(BaseModel):
    at: datetime                                     # the person's site time
    minutes: int = Field(30, ge=10, le=240)
    place: Optional[str] = Field(None, max_length=120)
    note: Optional[str] = Field(None, max_length=300)
    send: bool = False


class EndAccessIn(BaseModel):
    urgent: bool = False


class AlertCloseIn(BaseModel):
    reason: str = Field(..., max_length=300)


class AlertStartIn(BaseModel):
    last_day: Optional[date] = None


def _case(db: Session, cid: int, user: Employee) -> ExitCase:
    c = db.get(ExitCase, cid)
    if c is None or not _may_see(db, user, c):
        raise HTTPException(404, "Exit not found")
    return c


def _may_see(db: Session, user: Employee, c: ExitCase) -> bool:
    from app.services import case_access
    if user.role == "admin" and c.employee_id != user.id and not case_access.may_see(db, "exit", c.id, user):
        return False                                 # §78 C: restricted to the HR named on it
    if c.hidden:                                     # 69: a confidential exit: HR only until released
        return user.role == "admin"
    return user.role == "admin" or c.employee_id == user.id or c.manager_id == user.id \
        or is_manager_of(user, c.employee_id, db)


# ─────────────────────────────────────────────────────────────── lists, me, settings

@router.get("/meta")
def meta(_: Employee = Depends(get_current_user)):
    from app.services import exit_details
    return {"kinds": list(KINDS), "reasons": list(REASONS), "ratings": list(svc.INTERVIEW_RATINGS),
            "labels": {**LABELS, "member_exit_types": exit_details.MEMBER_EXIT_TYPES}}          # §80


@router.get("")
def list_exits(status: str = "open", kind: Optional[str] = None, q: Optional[str] = Query(None, max_length=60),
               db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    query = db.query(ExitCase).join(Employee, ExitCase.employee_id == Employee.id)
    if current_user.role != "admin":
        from app.core.dependencies import team_member_ids
        query = svc.shown(query.filter(or_(ExitCase.employee_id == current_user.id, ExitCase.manager_id == current_user.id,
                                           ExitCase.employee_id.in_(team_member_ids(current_user, db)))))
    else:
        from app.services import case_access
        hidden = case_access.hidden_ids(db, "exit", current_user)      # §78 C: restricted to other HR
        if hidden:
            query = query.filter(ExitCase.id.notin_(hidden))
    if status == "open":
        query = query.filter(ExitCase.status.in_(OPEN))
    elif status != "all":
        query = query.filter(ExitCase.status == status)
    if kind:
        query = query.filter(ExitCase.kind == kind)
    if q and q.strip():
        like = f"%{q.strip()}%"
        query = query.filter(or_(Employee.name.ilike(like), Employee.employee_code.ilike(like)))
    return [svc.view(db, c, current_user) for c in query.order_by(ExitCase.created_at.desc()).limit(300)]


@router.get("/me")
def my_exit(db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    days = svc.notice_for(db, current_user)
    today = svc.today_for(db, current_user)
    c = (svc.shown(db.query(ExitCase).filter(ExitCase.employee_id == current_user.id))
         .order_by(ExitCase.id.desc()).first())
    return {"notice_days": days, "earliest_last_day": (today + timedelta(days=days)).isoformat(), "today": today.isoformat(),
            "exit": svc.view(db, c, current_user) if c else None}


@router.post("/resign", status_code=201)
def resign(payload: ResignIn, request: Request, db: Session = Depends(get_db),
           current_user: Employee = Depends(get_current_user)):
    c = svc.resign(db, current_user, payload.reason_code, payload.reason, payload.requested_last_day)
    log_action(db, "resignation_submitted", current_user.id, {"exit_id": c.id}, request=request,
               resource_type="exit", resource_id=c.id)
    return svc.view(db, c, current_user)


@router.post("", status_code=201)
def start(payload: StartIn, request: Request, db: Session = Depends(get_db),
          current_user: Employee = Depends(require_admin)):
    emp = db.get(Employee, payload.employee_id)
    if emp is None:
        raise HTTPException(404, "Employee not found")
    c = svc.start_by_hr(db, current_user, emp, payload.kind, payload.reason, payload.last_day, payload.note,
                        payload.reports_to_id, confidential=payload.confidential,
                        notice_pay_days=payload.notice_pay_days,
                        next_of_kin=payload.next_of_kin.model_dump() if payload.next_of_kin else None)
    log_action(db, "exit_started", current_user.id, {"employee": emp.name, "kind": c.kind,
                                                     "last_day": c.last_day.isoformat(),
                                                     "confidential": bool(c.confidential)}, request=request,
               resource_type="exit", resource_id=c.id)
    return svc.view(db, c, current_user)


@router.get("/suggestions")
def suggestions(db: Session = Depends(get_db), _: Employee = Depends(require_admin)):
    return svc.suggestions(db)


def _settings_out(s: dict) -> dict:
    """§80: the counselling file without its stored name."""
    f = (s.get("counselling") or {}).get("file")
    return {**s, "counselling": {**s["counselling"],
                                 "file": {k: f.get(k) for k in ("name", "size", "at")} if f else None}}


@router.get("/settings")
def get_settings(db: Session = Depends(get_db), _: Employee = Depends(require_admin)):
    return _settings_out(svc.settings_of(db))


@router.put("/settings")
def put_settings(payload: SettingsIn, request: Request, db: Session = Depends(get_db),
                 current_user: Employee = Depends(require_admin)):
    out = _settings_out(svc.save_settings(db, payload.model_dump(exclude_none=True)))
    log_action(db, "exit_settings_changed", current_user.id, out, request=request, resource_type="settings")
    return out


@router.post("/settings/counselling-file")
async def counselling_file(request: Request, file: UploadFile = File(...), db: Session = Depends(get_db),
                           current_user: Employee = Depends(require_admin)):
    """§80: a PDF (8 MB) shared with the counselling text; a new one replaces the old one."""
    from app.services import exit_details, vault
    data = await file.read(vault.MAX_FILE + 1)
    return _settings_out(exit_details.save_counselling_file(db, current_user, file.filename, data, request))


@router.delete("/settings/counselling-file")
def counselling_file_remove(request: Request, db: Session = Depends(get_db),
                            current_user: Employee = Depends(require_admin)):
    from app.services import exit_details
    return _settings_out(exit_details.save_counselling_file(db, current_user, None, None, request))


@router.get("/settings/counselling-file")
def counselling_file_get(db: Session = Depends(get_db), _: Employee = Depends(require_admin)):
    from app.services import filestore, vault
    f = svc.settings_of(db)["counselling"].get("file")
    if not f:
        raise HTTPException(404, "No counselling file")
    return filestore.send(vault.path(f["stored"]), media_type=f.get("type"), filename=f.get("name"),
                          headers={"Cache-Control": "no-store"})


@router.get("/interview-templates")
def interview_templates(_: Employee = Depends(require_admin)):
    """§80: the SOP's exit interview form, for HR to start from."""
    from app.services import exit_details
    return [{"key": "sop", "name": "The SOP's Exit Interview Form (six sections)", "form": exit_details.SOP_INTERVIEW_FORM}]


@router.get("/alerts")
def list_alerts(status: Literal["open", "closed", "started", "all"] = "open", db: Session = Depends(get_db),
                _: Employee = Depends(require_admin)):
    from app.services import exit_playbooks
    return exit_playbooks.alerts(db, status)


@router.post("/alerts/{aid}/close")
def close_alert(aid: int, payload: AlertCloseIn, request: Request, db: Session = Depends(get_db),
                current_user: Employee = Depends(require_admin)):
    from app.services import exit_playbooks
    return exit_playbooks.close_alert(db, aid, current_user, payload.reason, request)


@router.post("/alerts/{aid}/start", status_code=201)
def start_from_alert(aid: int, payload: AlertStartIn, request: Request, db: Session = Depends(get_db),
                     current_user: Employee = Depends(require_admin)):
    from app.services import exit_playbooks
    return exit_playbooks.start_from_alert(db, aid, current_user, payload.last_day, request)


@router.put("/alerts/{aid}/confirmations/{who}")
def confirm_alert(aid: int, who: Literal["manager", "kin"], payload: ConfirmIn, request: Request,
                  db: Session = Depends(get_db), current_user: Employee = Depends(require_admin)):
    """§80: the manager or the next of kin confirmed the absence: who, when, how."""
    from app.services import exit_playbooks
    return exit_playbooks.save_confirmation(db, aid, current_user, who, payload.model_dump(), request)


@router.get("/interviews/summary")
def interview_summary(start: Optional[date] = None, end: Optional[date] = None, db: Session = Depends(get_db),
                      _: Employee = Depends(require_admin)):
    return svc.interview_summary(db, start, end)


# ─────────────────────────────────────────────────────────────── one exit

@router.get("/{cid}")
def get_exit(cid: int, request: Request, db: Session = Depends(get_db),
             current_user: Employee = Depends(get_current_user)):
    c = _case(db, cid, current_user)
    if c.hidden:                                     # 69: every look at a confidential exit is on record
        log_action(db, "exit_confidential_viewed", current_user.id, {"exit_id": c.id}, request=request,
                   resource_type="exit", resource_id=c.id)
    return svc.view(db, c, current_user)


@router.post("/{cid}/release")
def release(cid: int, request: Request, db: Session = Depends(get_db), current_user: Employee = Depends(require_admin)):
    c = svc.release(db, _case(db, cid, current_user), current_user)
    log_action(db, "exit_released", current_user.id, {"exit_id": c.id, "kind": c.kind}, request=request,
               resource_type="exit", resource_id=c.id)
    return svc.view(db, c, current_user)


@router.put("/{cid}/next-of-kin")
def next_of_kin(cid: int, payload: KinIn, request: Request, db: Session = Depends(get_db),
                current_user: Employee = Depends(require_admin)):
    from app.services import exit_playbooks
    c = exit_playbooks.save_kin(db, _case(db, cid, current_user), current_user, payload.model_dump(), request)
    return svc.view(db, c, current_user)


@router.put("/{cid}/documents-posted")
def documents_posted(cid: int, payload: PostedIn, request: Request, db: Session = Depends(get_db),
                     current_user: Employee = Depends(require_admin)):
    from app.services import exit_playbooks
    c = exit_playbooks.save_posted(db, _case(db, cid, current_user), current_user, payload.posted_on, payload.address,
                                   request)
    return svc.view(db, c, current_user)


@router.put("/{cid}/meeting")
def meeting(cid: int, payload: MeetingIn, request: Request, db: Session = Depends(get_db),
            current_user: Employee = Depends(require_admin)):
    from app.services import exit_playbooks
    c = exit_playbooks.save_meeting(db, _case(db, cid, current_user), current_user, payload.at, payload.minutes,
                                    payload.place, payload.note, payload.send, request)
    return svc.view(db, c, current_user)


@router.post("/{cid}/acknowledge")
def acknowledge(cid: int, payload: AckIn, request: Request, db: Session = Depends(get_db),
                current_user: Employee = Depends(get_current_user)):
    c = svc.acknowledge(db, _case(db, cid, current_user), current_user, payload.note, payload.proposed_last_day)
    log_action(db, "resignation_acknowledged", current_user.id, {"exit_id": c.id}, request=request,
               resource_type="exit", resource_id=c.id)
    return svc.view(db, c, current_user)


@router.post("/{cid}/approve")
def approve(cid: int, payload: ApproveIn, request: Request, db: Session = Depends(get_db),
            current_user: Employee = Depends(require_admin)):
    c = svc.approve(db, _case(db, cid, current_user), current_user, payload.last_day, payload.shortfall, payload.note,
                    payload.reports_to_id)
    log_action(db, "exit_approved", current_user.id, {"exit_id": c.id, "last_day": c.last_day.isoformat(),
                                                      "shortfall": c.shortfall}, request=request,
               resource_type="exit", resource_id=c.id)
    return svc.view(db, c, current_user)


@router.post("/{cid}/withdraw")
def withdraw(cid: int, payload: NoteIn, request: Request, db: Session = Depends(get_db),
             current_user: Employee = Depends(get_current_user)):
    c = svc.withdraw(db, _case(db, cid, current_user), current_user, payload.note)
    log_action(db, "resignation_withdrawn", current_user.id, {"exit_id": c.id}, request=request,
               resource_type="exit", resource_id=c.id)
    return svc.view(db, c, current_user)


class CancelIn(BaseModel):
    reason: str = Field(..., min_length=3, max_length=300)


@router.post("/{cid}/cancel")
def cancel(cid: int, payload: CancelIn, request: Request, db: Session = Depends(get_db),
           current_user: Employee = Depends(require_admin)):
    """Roadmap 21: an approved exit called off (they stay), before their access ends."""
    c = svc.cancel(db, _case(db, cid, current_user), current_user, payload.reason)
    log_action(db, "exit_cancelled", current_user.id, {"exit_id": c.id, "reason": c.closed_note}, request=request,
               resource_type="exit", resource_id=c.id)
    return svc.view(db, c, current_user)


class RehireIn(BaseModel):
    join_date: Optional[date] = None             # default: today (their site's)
    location_id: Optional[int] = None            # default: the site they had
    designation: Optional[str] = Field(None, max_length=100)
    monthly_salary: Optional[float] = Field(None, ge=0)
    probation: bool = True
    employee_code: Optional[str] = Field(None, max_length=30)
    confirm: bool = False                        # after absconding / termination

    @field_validator("monthly_salary")
    @classmethod
    def cap_salary(cls, v):
        from app.schemas.employee import check_salary
        return check_salary(v)

    @field_validator("designation")
    @classmethod
    def plain_designation(cls, v):
        from app.schemas.employee import check_plain
        return check_plain(v)

    @field_validator("employee_code")
    @classmethod
    def clean_code(cls, v):
        from app.schemas.employee import _clean_code
        return _clean_code(v)


@router.post("/rehire/{employee_id}")
def rehire(employee_id: int, payload: RehireIn, request: Request, db: Session = Depends(get_db),
           current_user: Employee = Depends(require_admin)):
    """Roadmap 21: bring back someone who left (the same record, a new joining day)."""
    from app.core.dependencies import ensure_hr_area, hr_may
    emp = db.query(Employee).filter(Employee.id == employee_id).first()          # HR scope applies
    if emp is None:
        raise HTTPException(404, "Employee not found")
    if payload.monthly_salary is not None and not hr_may(current_user, "pay"):
        ensure_hr_area(current_user, "pay", db, request)
    out = svc.rehire(db, emp, current_user, join_date=payload.join_date, location_id=payload.location_id,
                     designation=payload.designation, monthly_salary=payload.monthly_salary,
                     probation=payload.probation, employee_code=payload.employee_code, confirm=payload.confirm,
                     request=request)
    log_action(db, "employee_rehired", current_user.id,
               {"employee": emp.email, "join_date": out["join_date"], "warning": out["warning"]},
               request=request, resource_type="employee", resource_id=emp.id)
    return out


@router.put("/{cid}/last-day")
def last_day(cid: int, payload: LastDayIn, request: Request, db: Session = Depends(get_db),
             current_user: Employee = Depends(require_admin)):
    c = svc.change_last_day(db, _case(db, cid, current_user), current_user, payload.last_day, payload.shortfall)
    log_action(db, "exit_last_day_changed", current_user.id, {"exit_id": c.id, "last_day": c.last_day.isoformat()},
               request=request, resource_type="exit", resource_id=c.id)
    return svc.view(db, c, current_user)


@router.post("/{cid}/interview")
def interview(cid: int, payload: InterviewIn, db: Session = Depends(get_db),
              current_user: Employee = Depends(get_current_user)):
    c = svc.save_interview(db, _case(db, cid, current_user), current_user, payload.model_dump())
    return svc.view(db, c, current_user)


@router.post("/{cid}/settlement", status_code=201)
def settlement(cid: int, payload: SettlementIn, request: Request, db: Session = Depends(get_db),
               current_user: Employee = Depends(require_pay_hr)):   # Stage 3: pay
    c = _case(db, cid, current_user)
    out = svc.make_settlement(db, c, current_user, payload.override)
    log_action(db, "exit_settlement_made", current_user.id, {"exit_id": c.id, "settlement_id": out["settlement_id"],
                                                             "override": payload.override}, request=request,
               resource_type="exit", resource_id=c.id)
    return out


@router.post("/{cid}/letters")
def letters(cid: int, request: Request, db: Session = Depends(get_db), current_user: Employee = Depends(require_admin)):
    c = _case(db, cid, current_user)
    out = svc.make_letters(db, c, current_user)
    log_action(db, "exit_letters_made", current_user.id, {"exit_id": c.id, **out}, request=request,
               resource_type="exit", resource_id=c.id)
    return svc.view(db, c, current_user)


@router.post("/{cid}/letters/{kind}")
def extra_letter(cid: int, kind: str, request: Request, db: Session = Depends(get_db),
                 current_user: Employee = Depends(require_admin)):
    """§77: termination / labour_notice / retirement / leaving_tax; §79: p45 / nis_contributions (pay: the pay area)."""
    from app.core.dependencies import ensure_hr_area
    from app.services import exit_extras
    c = _case(db, cid, current_user)
    if exit_extras.carries_pay(db, c, kind):
        ensure_hr_area(current_user, "pay", db, request)
    exit_extras.make_letter(db, c, current_user, kind, request=request)
    return svc.view(db, c, current_user)


@router.post("/{cid}/resignation-letter")
async def resignation_letter(cid: int, request: Request, file: UploadFile = File(...), db: Session = Depends(get_db),
                             current_user: Employee = Depends(get_current_user)):
    """§77: the signed letter (a photo or PDF, 8 MB); the person while it is with their manager, or HR."""
    from app.services import exit_extras, vault
    c = _case(db, cid, current_user)
    data = await file.read(vault.MAX_FILE + 1)
    exit_extras.save_resignation_letter(db, c, current_user, file.filename or "", data, request=request)
    return svc.view(db, c, current_user)


@router.get("/{cid}/resignation-letter")
def resignation_letter_file(cid: int, request: Request, db: Session = Depends(get_db),
                            current_user: Employee = Depends(get_current_user)):
    from app.services import exit_extras, filestore
    c = _case(db, cid, current_user)
    path, f = exit_extras.resignation_letter_path(c, current_user)
    if current_user.id != c.employee_id:
        log_action(db, "resignation_letter_viewed", current_user.id, {"exit_id": c.id}, request=request,
                   resource_type="employee", resource_id=c.employee_id)
    return filestore.send(path, media_type=f.get("type"), filename=f.get("name"), headers={"Cache-Control": "no-store"})


@router.post("/{cid}/end-access")
def end_access(cid: int, request: Request, payload: Optional[EndAccessIn] = None, db: Session = Depends(get_db),
               current_user: Employee = Depends(require_admin)):
    c = _case(db, cid, current_user)
    if c.employee_id == current_user.id:
        raise HTTPException(403, "Another HR person ends your own access")
    if c.access_off_at and payload is not None and payload.urgent:      # pressed twice: nothing new
        return svc.view(db, c, current_user)
    if c.status != "approved":
        raise HTTPException(409, "Only an approved exit can end access")
    if payload is not None and payload.urgent:                          # 69: End Access Now
        svc.end_access_now(db, c, current_user)
        log_action(db, "exit_access_ended_urgent", current_user.id, {"exit_id": c.id}, request=request,
                   resource_type="exit", resource_id=c.id)
        return svc.view(db, c, current_user)
    svc.end_access(db, c, current_user)
    log_action(db, "exit_access_ended", current_user.id, {"exit_id": c.id}, request=request,
               resource_type="exit", resource_id=c.id)
    return svc.view(db, c, current_user)


# ─────────────────────────────────────────────────────────────── §80 (phase 14): the SOP's details

@router.post("/{cid}/pension-notice")
def pension_notice(cid: int, payload: PensionIn, request: Request, db: Session = Depends(get_db),
                   current_user: Employee = Depends(require_admin)):
    """The notice to the pension administrator (HR's draft, pay data: the pay area); the statement step is due."""
    from app.core.dependencies import ensure_hr_area
    from app.services import exit_details
    c = _case(db, cid, current_user)
    ensure_hr_area(current_user, "pay", db, request)
    exit_details.pension_notice(db, c, current_user, payload.member_type, payload.plan_number, request)
    return svc.view(db, c, current_user)


@router.post("/{cid}/checklist")
def separation_checklist(cid: int, request: Request, db: Session = Depends(get_db),
                         current_user: Employee = Depends(require_admin)):
    from app.services import exit_details
    c = exit_details.send_checklist(db, _case(db, cid, current_user), current_user, request)
    return svc.view(db, c, current_user)


@router.post("/{cid}/fixed-asset-notice")
def fixed_asset_notice(cid: int, request: Request, db: Session = Depends(get_db),
                       current_user: Employee = Depends(require_admin)):
    from app.services import exit_details
    c = _case(db, cid, current_user)
    exit_details.fixed_asset_notice(db, c, current_user, request)
    return svc.view(db, c, current_user)


@router.post("/{cid}/counselling")
def counselling(cid: int, request: Request, db: Session = Depends(get_db),
                current_user: Employee = Depends(require_admin)):
    from app.services import exit_details
    c = _case(db, cid, current_user)
    exit_details.share_counselling(db, c, current_user, request=request)
    return svc.view(db, c, current_user)


@router.put("/{cid}/meetings/{which}")
def redundancy_meeting(cid: int, which: Literal["manager", "hr"], payload: MeetingIn, request: Request,
                       db: Session = Depends(get_db), current_user: Employee = Depends(require_admin)):
    from app.services import exit_playbooks
    c = exit_playbooks.save_redundancy_meeting(db, _case(db, cid, current_user), current_user, which, payload.at,
                                               payload.minutes, payload.place, payload.note, payload.send, request)
    return svc.view(db, c, current_user)


@router.post("/{cid}/email-documents")
def email_documents(cid: int, payload: EmailDocsIn, request: Request, db: Session = Depends(get_db),
                    current_user: Employee = Depends(require_admin)):
    """The final documents by e-mail to the address on file (or the one HR gives), as well as by post."""
    from app.core.dependencies import ensure_hr_area
    from app.services import exit_details
    c = _case(db, cid, current_user)
    if any(d.document_type in ("final_settlement_letter", "retirement_statement", "leaving_tax_statement", "p45",
                               "nis_contribution_letter") for d in exit_details.final_documents(db, c)):
        ensure_hr_area(current_user, "pay", db, request)
    exit_details.email_documents(db, c, current_user, payload.to, request)
    return svc.view(db, c, current_user)


@router.post("/{cid}/death-notice/show")
def show_death_notice(cid: int, request: Request, db: Session = Depends(get_db),
                      current_user: Employee = Depends(require_admin)):
    from app.services import exit_playbooks
    c = exit_playbooks.show_death_notice(db, _case(db, cid, current_user), current_user, request)
    return svc.view(db, c, current_user)


@router.put("/{cid}/payee-split")
def payee_split(cid: int, payload: SplitIn, request: Request, db: Session = Depends(get_db),
                current_user: Employee = Depends(require_pay_hr)):
    """A death's F&F paid to the nominees by their shares (empty: to the next of kin)."""
    from app.services import exit_details
    c = _case(db, cid, current_user)
    exit_details.save_split(db, c, current_user, payload.nominees, request)
    return svc.view(db, c, current_user)
