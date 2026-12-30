"""Roadmap 29 B-C: HR side: templates, requisitions, vacancies, applicants, applications, talent pool.

  GET/PUT /recruit/settings                                    (PUT: full HR)
  /recruit/templates[/{id}[/archive]]
  /recruit/requisitions[/{id}[/submit|approve|reject|return|cancel|vacancy]]   managers raise their own
  /recruit/vacancies[/{id}[/status|draft|band|pipeline]]               managers: where they are hiring manager
  /recruit/applicants[/check|/{id}[/files[/{fid}]|/parse|/checked|/erase]]
  /recruit/applications[/{id}[/answers|/move|/evaluate|/owner]]
  /recruit/pool/search, /recruit/pool/invite
  §70: /recruit/vacancies/{id}/advert/ask|approve|changes, /recruit/vacancies/{id}/send-to-manager|regrets,
       /recruit/shortlist[/{id}/decide|/{id}/files/{fid}], /recruit/applications/{id}/prescreen
  §77: /recruit/templates/{id}/versions|restore|file|proposals, /recruit/template-proposals[/{id}/approve|return|withdraw]
  §80: GET/PUT/DELETE /recruit/regret-signature (the named signatory's own), POST /recruit/applications/{id}/selection-call
"""
from datetime import date
from typing import Any, Literal, Optional

from fastapi import APIRouter, Depends, File, Form, Header, HTTPException, Query, UploadFile
from pydantic import BaseModel, EmailStr, Field, field_validator
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.errors import AppError
from app.core.dependencies import get_current_user, hr_role, require_admin
from app.core.langs import Lang
from app.models.employee import Employee
from app.models.recruit import (CHANNELS, REQ_STATUSES, STAGES, VACANCY_STATUSES, Applicant, ApplicantFile,
                                Application, JobTemplate, Requisition, Vacancy)
from app.services import recruit_applicants as apps_svc
from app.services import recruit_core as rc
from app.services import recruit_vacancies as vac_svc
from app.services import talent_pool
from app.services.audit_service import log_action
from app.services.recruit_vacancies import err, get_or_404, is_hr

router = APIRouter(prefix="/recruit", tags=["Hiring"])


def hr_or_manager(user: Employee = Depends(get_current_user)) -> Employee:
    if user.role not in ("admin", "manager"):
        raise HTTPException(403, "Hiring is for HR and managers")
    return user


def _dump(body: BaseModel) -> dict:
    return body.model_dump(exclude_unset=True)


# ─────────────────────────────────────────────── settings

class SettingsIn(BaseModel):
    pool_months: Optional[int] = Field(None, ge=1, le=120)
    application_months: Optional[int] = Field(None, ge=1, le=120)
    deletion_notice_hours: Optional[int] = Field(None, ge=1, le=720)
    assistant_name: Optional[str] = Field(None, min_length=1, max_length=40)
    meera_knockout: Optional[bool] = None
    consent_version: Optional[str] = Field(None, min_length=1, max_length=20)
    referral_wait_days: Optional[int] = Field(None, ge=0, le=730)
    low_confidence: Optional[float] = Field(None, ge=0, le=1)
    chat_per_hour: Optional[int] = Field(None, ge=1, le=10_000)
    # §70
    advert_approval: Optional[bool] = None
    shortlist_sla_days: Optional[int] = Field(None, ge=1, le=10)
    booking_notice_hours: Optional[int] = Field(None, ge=0, le=336)
    offer_reply_days: Optional[int] = Field(None, ge=1, le=30)
    offer_attach_jd: Optional[bool] = None
    panel_sees_pay: Optional[bool] = None
    rating_sheet: Optional[dict] = None
    reason_codes: Optional[list] = Field(None, max_length=30)
    internal_tell_manager: Optional[bool] = None    # §77
    # §80
    posting_channels: Optional[list] = Field(None, max_length=30)
    panel_confirm_days: Optional[int] = Field(None, ge=0, le=14)
    candidate_confirm_days: Optional[int] = Field(None, ge=0, le=14)
    form_due_days: Optional[int] = Field(None, ge=0, le=14)
    hire_question: Optional[Literal["four_levels", "yes_no"]] = None
    regret_signatory: Optional[dict] = None         # {person_id, title}; {person_id: null}: none


@router.get("/lookups")
def lookups(db: Session = Depends(get_db), user: Employee = Depends(hr_or_manager)):
    """Sites (with their company's currency), departments, shifts and, for a manager, their team: for the forms."""
    from app.models.department import Department
    from app.models.location import Location
    from app.models.org import LegalEntity
    from app.models.shift import Shift
    ents = {e.id: e for e in db.query(LegalEntity).all()}
    sites = [{"id": l.id, "name": l.name, "entity_id": l.entity_id,
              "currency": ents[l.entity_id].currency if l.entity_id in ents else None,
              "payroll_pack": ents[l.entity_id].payroll_pack if l.entity_id in ents else None}   # offers: HRA in India only
             for l in db.query(Location).filter(Location.is_active.is_(True)).order_by(Location.name)]
    team_q = db.query(Employee).filter(Employee.is_active.is_(True))
    if user.role != "admin":
        team_q = team_q.filter(Employee.reporting_manager_id == user.id)
    return {"sites": sites,
            "departments": [{"id": d.id, "name": d.name} for d in db.query(Department).filter(Department.is_active.is_(True)).order_by(Department.name)],
            "shifts": [{"id": s.id, "name": s.name} for s in db.query(Shift).filter(Shift.is_active.is_(True)).order_by(Shift.name)],
            "people": [{"id": e.id, "name": e.name, "employee_code": e.employee_code, "designation": e.designation}
                       for e in team_q.order_by(Employee.name).limit(2000)],
            "reason_codes": rc.reason_codes(db)}                                       # §70


def _settings_view(db: Session, values: dict) -> dict:
    from app.services import recruit_regret
    return {**values, "rating_sheet": rc.rating_sheet(db), "reason_codes": rc.reason_codes(db),
            "regret_signatory": recruit_regret.signatory_view(db)}


@router.get("/settings")
def get_settings(db: Session = Depends(get_db), user: Employee = Depends(require_admin)):
    return _settings_view(db, rc.settings_of(db))


@router.put("/settings")
def put_settings(body: SettingsIn, db: Session = Depends(get_db), user: Employee = Depends(require_admin)):
    if hr_role(user) != "full":
        raise HTTPException(403, "Only full HR changes the hiring settings")
    values = {k: v for k, v in _dump(body).items() if v is not None}
    if "rating_sheet" in values:                                                   # §70
        values["rating_sheet"] = rc.clean_rating_sheet(values["rating_sheet"])
    if "reason_codes" in values:
        values["reason_codes"] = rc.clean_reason_codes(db, values["reason_codes"])
    if "posting_channels" in values:                                               # §80
        values["posting_channels"] = rc.clean_posting_channels(values["posting_channels"])
    before_signer = (rc.settings_of(db)["regret_signatory"] or {}).get("person_id")
    if "regret_signatory" in values:
        values["regret_signatory"] = rc.clean_regret_signatory(db, values["regret_signatory"])
    out = rc.save_settings(db, values)
    signer = (values.get("regret_signatory") or {}).get("person_id") if "regret_signatory" in values else None
    if signer and signer != before_signer and signer != user.id:      # §81: they save it from My Profile
        from app.services import notification_service
        notification_service.notify(db, signer, "You sign the regret letters",
                                    "HR named you to sign the letters to applicants who were not selected. Draw "
                                    "your signature once in My Profile; it goes on every regret letter.",
                                    category="hiring", link="/my-profile#my-signature", created_by=user.id,
                                    commit=False)
    log_action(db, "recruit_settings", user.id, out, resource_type="settings")
    db.commit()
    return _settings_view(db, out)


class SignatureIn(BaseModel):
    drawing: str = Field(..., min_length=20, max_length=420_000)


@router.get("/regret-signature")
def regret_signature(db: Session = Depends(get_db), user: Employee = Depends(require_admin)):
    """§80 D4: the saved signature, to see it in Hiring Settings."""
    from fastapi.responses import Response

    from app.services import recruit_regret
    png = recruit_regret.signature_png(recruit_regret.signatory(db))
    if png is None:
        raise HTTPException(404, "No signature saved")
    return Response(png, media_type="image/png", headers={"Cache-Control": "no-store"})


@router.put("/regret-signature")
def save_regret_signature(body: SignatureIn, db: Session = Depends(get_db), user: Employee = Depends(require_admin)):
    from app.services import candidates, recruit_regret
    return recruit_regret.save_signature(db, user, candidates.drawing_bytes(body.drawing))


@router.get("/regret-signature/mine")
def my_regret_signature(db: Session = Depends(get_db), user: Employee = Depends(get_current_user)):
    """§81: am I the regret letters' signatory (anyone working here), and is my signature saved?"""
    from app.services import recruit_regret
    who = recruit_regret.signatory(db)
    if not who or who["person_id"] != user.id:
        return {"signatory": False}
    return {"signatory": True, "name": who["name"], "title": who["title"], "has_signature": bool(who.get("signature")),
            "signed_at": who.get("signed_at")}


@router.get("/regret-signature/mine.png")
def my_regret_signature_png(db: Session = Depends(get_db), user: Employee = Depends(get_current_user)):
    from fastapi.responses import Response

    from app.services import recruit_regret
    who = recruit_regret.signatory(db)
    png = recruit_regret.signature_png(who) if who and who["person_id"] == user.id else None
    if png is None:
        raise HTTPException(404, "No signature saved")
    return Response(png, media_type="image/png", headers={"Cache-Control": "no-store"})


@router.put("/regret-signature/mine")
def save_my_regret_signature(body: SignatureIn, db: Session = Depends(get_db),
                             user: Employee = Depends(get_current_user)):
    """§81: the signatory saves their own signature from My Profile (no HR access needed)."""
    from app.services import candidates, recruit_regret
    return recruit_regret.save_signature(db, user, candidates.drawing_bytes(body.drawing))


@router.delete("/regret-signature/mine")
def remove_my_regret_signature(db: Session = Depends(get_db), user: Employee = Depends(get_current_user)):
    from app.services import recruit_regret
    if (rc.settings_of(db)["regret_signatory"] or {}).get("person_id") != user.id:
        raise HTTPException(403, "Only the signatory removes their own signature here")
    return recruit_regret.save_signature(db, user, None)


@router.delete("/regret-signature")
def remove_regret_signature(db: Session = Depends(get_db), user: Employee = Depends(require_admin)):
    from app.services import recruit_regret
    if ((rc.settings_of(db)["regret_signatory"] or {}).get("person_id") != user.id and hr_role(user) != "full"):
        raise HTTPException(403, "Only the signatory or full HR removes the signature")
    return recruit_regret.save_signature(db, user, None)


# ─────────────────────────────────────────────── templates

class TemplateIn(BaseModel):
    name: Optional[str] = Field(None, min_length=2, max_length=120)
    designation: Optional[str] = Field(None, min_length=2, max_length=100)
    description: Optional[str] = Field(None, max_length=10_000)
    i18n: Optional[dict] = None
    questions: Optional[list] = None
    skills: Optional[list] = None
    rounds: Optional[list] = None
    experience_min: Optional[float] = Field(None, ge=0, le=50)
    education: Optional[str] = Field(None, max_length=200)
    grade_id: Optional[int] = Field(None, ge=1, le=2_147_483_647)
    entity_id: Optional[int] = Field(None, ge=1, le=2_147_483_647)
    is_active: Optional[bool] = None
    version_note: Optional[str] = Field(None, max_length=300)       # §77: what this save changes


@router.get("/templates")
def list_templates(active: Optional[bool] = None, designation: Optional[str] = None, db: Session = Depends(get_db),
                   user: Employee = Depends(hr_or_manager)):
    q = db.query(JobTemplate)
    if active is not None:
        q = q.filter(JobTemplate.is_active == active)
    if designation:
        q = q.filter(JobTemplate.designation.ilike(f"%{designation}%"))
    return [vac_svc.template_view(t) for t in q.order_by(JobTemplate.designation, JobTemplate.name)]


@router.post("/templates")
def create_template(body: TemplateIn, db: Session = Depends(get_db), user: Employee = Depends(require_admin)):
    data = _dump(body)
    note = data.pop("version_note", None)
    if not data.get("name") or not data.get("designation"):
        raise err("name", "A name and a designation")
    return vac_svc.template_view(vac_svc.template_save(db, user, data, note=note))


@router.put("/templates/{tid}")
def update_template(tid: int, body: TemplateIn, db: Session = Depends(get_db), user: Employee = Depends(require_admin)):
    t = get_or_404(db, JobTemplate, tid, "Template")
    data = _dump(body)
    note = data.pop("version_note", None)
    return vac_svc.template_view(vac_svc.template_save(db, user, data, t, note=note))


# §77: versions, the JD document, managers' proposals

class RestoreIn(BaseModel):
    version: int = Field(..., ge=1)


class ProposalIn(BaseModel):
    changes: dict
    note: Optional[str] = Field(None, max_length=500)


class DecideNoteIn(BaseModel):
    note: Optional[str] = Field(None, max_length=500)


@router.get("/templates/{tid}/versions")
def template_versions(tid: int, db: Session = Depends(get_db), user: Employee = Depends(hr_or_manager)):
    from app.services import job_template_versions as jtv
    return jtv.versions(db, get_or_404(db, JobTemplate, tid, "Template"))


@router.post("/templates/{tid}/restore")
def restore_template(tid: int, body: RestoreIn, db: Session = Depends(get_db), user: Employee = Depends(require_admin)):
    from app.services import job_template_versions as jtv
    return vac_svc.template_view(jtv.restore(db, get_or_404(db, JobTemplate, tid, "Template"), body.version, user))


@router.post("/templates/{tid}/file")
async def template_file_upload(tid: int, file: UploadFile = File(...), db: Session = Depends(get_db),
                               user: Employee = Depends(require_admin)):
    from app.services import job_template_versions as jtv, vault
    t = get_or_404(db, JobTemplate, tid, "Template")
    return vac_svc.template_view(jtv.save_file(db, t, user, file.filename or "jd.pdf", await file.read(vault.MAX_FILE + 1)))


@router.delete("/templates/{tid}/file")
def template_file_remove(tid: int, db: Session = Depends(get_db), user: Employee = Depends(require_admin)):
    from app.services import job_template_versions as jtv
    return vac_svc.template_view(jtv.remove_file(db, get_or_404(db, JobTemplate, tid, "Template"), user))


@router.get("/templates/{tid}/file")
def template_file(tid: int, version: Optional[int] = Query(None, ge=1), db: Session = Depends(get_db),
                  user: Employee = Depends(hr_or_manager)):
    from app.services import filestore, job_template_versions as jtv
    path, f = jtv.file_path(get_or_404(db, JobTemplate, tid, "Template"), version, db)
    return filestore.send(path, media_type="application/pdf", filename=f.get("name") or "jd.pdf",
                          headers={"Cache-Control": "no-store"})


@router.post("/templates/{tid}/proposals", status_code=201)
def propose_template_change(tid: int, body: ProposalIn, db: Session = Depends(get_db),
                            user: Employee = Depends(hr_or_manager)):
    from app.services import job_template_versions as jtv
    return jtv.propose(db, get_or_404(db, JobTemplate, tid, "Template"), user, body.changes, body.note)


@router.get("/template-proposals")
def template_proposals(status: Optional[Literal["pending", "approved", "returned", "withdrawn"]] = None,
                       template_id: Optional[int] = None, db: Session = Depends(get_db),
                       user: Employee = Depends(hr_or_manager)):
    from app.services import job_template_versions as jtv
    return jtv.proposals(db, user, template_id, status)


@router.post("/template-proposals/{pid}/approve")
def approve_template_proposal(pid: int, body: DecideNoteIn, db: Session = Depends(get_db),
                              user: Employee = Depends(require_admin)):
    from app.models.recruit import JobTemplateProposal
    from app.services import job_template_versions as jtv
    return jtv.decide(db, get_or_404(db, JobTemplateProposal, pid, "Proposal"), user, True, body.note)


@router.post("/template-proposals/{pid}/return")
def return_template_proposal(pid: int, body: DecideNoteIn, db: Session = Depends(get_db),
                             user: Employee = Depends(require_admin)):
    from app.models.recruit import JobTemplateProposal
    from app.services import job_template_versions as jtv
    return jtv.decide(db, get_or_404(db, JobTemplateProposal, pid, "Proposal"), user, False, body.note)


@router.post("/template-proposals/{pid}/withdraw")
def withdraw_template_proposal(pid: int, db: Session = Depends(get_db), user: Employee = Depends(hr_or_manager)):
    from app.models.recruit import JobTemplateProposal
    from app.services import job_template_versions as jtv
    return jtv.withdraw(db, get_or_404(db, JobTemplateProposal, pid, "Proposal"), user)


@router.post("/templates/{tid}/archive")
def archive_template(tid: int, db: Session = Depends(get_db), user: Employee = Depends(require_admin)):
    t = get_or_404(db, JobTemplate, tid, "Template")
    return vac_svc.template_view(vac_svc.template_save(db, user, {"is_active": False}, t))


# ─────────────────────────────────────────────── requisitions

class RequisitionIn(BaseModel):
    location_id: Optional[int] = None
    department_id: Optional[int] = None
    designation: Optional[str] = Field(None, min_length=2, max_length=100)
    headcount: Optional[int] = Field(None, ge=1, le=1000)
    grade_id: Optional[int] = None
    employment_type: Optional[str] = None
    budget_monthly: Optional[float] = Field(None, ge=0, le=100_000_000)
    reason: Optional[Literal["new", "replacement", "seasonal"]] = None
    replacing_id: Optional[int] = None
    justification: Optional[str] = Field(None, max_length=4000)
    needed_by: Optional[date] = None
    template_id: Optional[int] = None
    approver_id: Optional[int] = None
    job_description: Optional[str] = Field(None, max_length=20_000)     # §70


class NoteIn(BaseModel):
    note: Optional[str] = Field(None, max_length=500)


class FromRequisitionIn(BaseModel):
    title: Optional[str] = Field(None, min_length=2, max_length=150)
    hiring_manager_id: Optional[int] = None
    recruiter_id: Optional[int] = None
    closes_on: Optional[date] = None
    pay_disclosure: Optional[Literal["none", "up_to", "range"]] = None


def _over_plan_ids(db: Session, user: Employee) -> set[int]:
    """34 B / 48 B1: requisitions this person may decide at the business-head stage."""
    from app.services import manpower
    rows = (db.query(Requisition).execution_options(skip_scope=True)
            .filter(Requisition.status == "pending", Requisition.head_approved_by.is_(None)).limit(500).all())
    return {r.id for r in rows if manpower.can_decide_over_plan(db, user, r)}


def _req_for(db: Session, user: Employee, rid: int) -> Requisition:
    if is_hr(user):
        return get_or_404(db, Requisition, rid, "Requisition")
    r = db.query(Requisition).execution_options(skip_scope=True).filter(Requisition.id == rid).first()
    if r is None or not (vac_svc.can_see_requisition(db, user, r) or rid in _over_plan_ids(db, user)):
        raise HTTPException(404, "Requisition not found")
    return r


def _with_decide(db: Session, user: Employee, r: Requisition, view: dict, comments: dict | None = None) -> dict:
    from app.services import manpower
    if manpower.head_waiting(db, r):
        view["can_decide"] = manpower.can_decide_over_plan(db, user, r)
    else:
        view["can_decide"] = r.status == "pending" and is_hr(user)
    view["can_recommend"] = r.status == "pending" and r.raised_by != user.id and not view["can_decide"]
    view["comments"] = (vac_svc.comments_of(db, [r.id]) if comments is None else comments).get(r.id, [])
    return view


@router.get("/requisitions")
def list_requisitions(status: Optional[str] = None, mine: bool = False, db: Session = Depends(get_db),
                      user: Employee = Depends(hr_or_manager)):
    q = db.query(Requisition)
    if status:
        if status not in REQ_STATUSES:
            raise HTTPException(422, f"Status: {', '.join(REQ_STATUSES)}")
        q = q.filter(Requisition.status == status)
    if mine or not is_hr(user):
        extra = set() if mine else _over_plan_ids(db, user)
        below = set() if mine else vac_svc.people_below(db, user)     # 48 B1: the managers above see them
        q = q.execution_options(skip_scope=bool(extra or below)).filter(
            (Requisition.raised_by == user.id) | Requisition.id.in_(extra or [-1])
            | (Requisition.raised_by.in_(below or [-1]) & (Requisition.status != "draft")))
    rows = q.order_by(Requisition.id.desc()).limit(500).all()
    names = vac_svc._names(db, [i for r in rows for i in (r.raised_by, r.approver_id, r.decided_by)])
    said = vac_svc.comments_of(db, [r.id for r in rows])
    return [_with_decide(db, user, r, vac_svc.requisition_view(db, r, names), said) for r in rows]


class PlanCheckIn(BaseModel):
    location_id: int
    department_id: Optional[int] = None
    designation: str = Field(..., min_length=1, max_length=100)
    headcount: int = Field(1, ge=1, le=1000)
    reason: Literal["new", "replacement", "seasonal"] = "new"
    needed_by: Optional[date] = None


@router.post("/requisitions/plan-check")
def requisition_plan_check(body: PlanCheckIn, db: Session = Depends(get_db), user: Employee = Depends(hr_or_manager)):
    """34 B: what the headcount plan says before sending (null: no approved plan, or a replacement)."""
    from types import SimpleNamespace

    from app.services import manpower
    _, ent = vac_svc.entity_for_location(db, body.location_id)
    r = SimpleNamespace(id=None, entity_id=ent.id, **body.model_dump())
    return {"check": manpower.check_requisition(db, r)}


@router.post("/requisitions")
def create_requisition(body: RequisitionIn, db: Session = Depends(get_db), user: Employee = Depends(hr_or_manager)):
    return vac_svc.requisition_view(db, vac_svc.requisition_save(db, user, _dump(body)))


@router.get("/requisitions/{rid}")
def get_requisition(rid: int, db: Session = Depends(get_db), user: Employee = Depends(hr_or_manager)):
    r = _req_for(db, user, rid)
    return _with_decide(db, user, r, vac_svc.requisition_view(db, r))


@router.put("/requisitions/{rid}")
def update_requisition(rid: int, body: RequisitionIn, db: Session = Depends(get_db),
                       user: Employee = Depends(hr_or_manager)):
    r = _req_for(db, user, rid)
    return vac_svc.requisition_view(db, vac_svc.requisition_save(db, user, _dump(body), r))


@router.post("/requisitions/{rid}/vacancy")
def requisition_to_vacancy(rid: int, body: Optional[FromRequisitionIn] = None, db: Session = Depends(get_db),
                           user: Employee = Depends(require_admin)):
    r = get_or_404(db, Requisition, rid, "Requisition")
    v = vac_svc.vacancy_from_requisition(db, user, r, _dump(body) if body else {})
    return vac_svc.vacancy_view(db, v)


class ReqCommentIn(BaseModel):
    kind: Literal["comment", "recommend", "not_recommend"] = "comment"
    text: Optional[str] = Field(None, max_length=500)


@router.post("/requisitions/{rid}/comments")
def comment_requisition(rid: int, body: ReqCommentIn, db: Session = Depends(get_db), user: Employee = Depends(hr_or_manager)):
    """48 B1: a comment or a recommendation; it never approves."""
    r = _req_for(db, user, rid)
    return {"comments": vac_svc.requisition_comment(db, user, r, body.kind, body.text)}


@router.post("/requisitions/{rid}/{action}")
def act_requisition(rid: int, action: Literal["submit", "approve", "reject", "return", "cancel"],
                    body: Optional[NoteIn] = None,
                    db: Session = Depends(get_db), user: Employee = Depends(hr_or_manager)):
    r = _req_for(db, user, rid)
    return vac_svc.requisition_view(db, vac_svc.requisition_act(db, user, r, action, body.note if body else None))


# ─────────────────────────────────────────────── vacancies

class VacancyIn(BaseModel):
    requisition_id: Optional[int] = None
    template_id: Optional[int] = None
    location_id: Optional[int] = None
    department_id: Optional[int] = None
    designation: Optional[str] = Field(None, min_length=2, max_length=100)
    title: Optional[str] = Field(None, min_length=2, max_length=150)
    description: Optional[str] = Field(None, max_length=20_000)
    i18n: Optional[dict] = None
    openings: Optional[int] = Field(None, ge=1, le=1000)
    employment_type: Optional[str] = None
    shift_id: Optional[int] = None
    grade_id: Optional[int] = None
    pay_basis: Optional[Literal["monthly", "daily", "ctc_year"]] = None
    pay_min: Optional[float] = Field(None, ge=0, le=1_000_000_000)
    pay_target: Optional[float] = Field(None, ge=0, le=1_000_000_000)
    pay_max: Optional[float] = Field(None, ge=0, le=1_000_000_000)
    pay_disclosure: Optional[Literal["none", "up_to", "range"]] = None
    notice_max_days: Optional[int] = Field(None, ge=0, le=365)
    experience_min: Optional[float] = Field(None, ge=0, le=50)
    education: Optional[str] = Field(None, max_length=200)
    questions: Optional[list] = None
    skills: Optional[list] = None
    rounds: Optional[list] = None
    is_public: Optional[bool] = None
    opens_on: Optional[date] = None
    closes_on: Optional[date] = None
    hiring_manager_id: Optional[int] = None
    recruiter_id: Optional[int] = None
    posting_budget: Optional[dict] = None
    referral_bonus: Optional[float] = Field(None, ge=0, le=10_000_000)
    instant_booking: Optional[bool] = None                               # §70: book right after screening
    date_reason: Optional[str] = Field(None, max_length=300)             # §70: why the closing date moves later


class StatusIn(BaseModel):
    status: str
    reject_open: bool = False
    message: Optional[str] = Field(None, max_length=1000)


def _vac_for(db: Session, user: Employee, vid: int) -> Vacancy:
    v = get_or_404(db, Vacancy, vid, "Vacancy")
    apps_svc.ensure_can_see_vacancy(db, user, v)
    return v


@router.get("/vacancies")
def list_vacancies(status: Optional[str] = None, q: Optional[str] = None, location_id: Optional[int] = None,
                   db: Session = Depends(get_db), user: Employee = Depends(hr_or_manager)):
    query = db.query(Vacancy)
    if status:
        if status not in VACANCY_STATUSES:
            raise HTTPException(422, f"Status: {', '.join(VACANCY_STATUSES)}")
        query = query.filter(Vacancy.status == status)
    if location_id:
        query = query.filter(Vacancy.location_id == location_id)
    if q and q.strip():
        like = f"%{q.strip()}%"
        query = query.filter(Vacancy.title.ilike(like) | Vacancy.designation.ilike(like) | Vacancy.code.ilike(like))
    if not is_hr(user):
        query = query.filter(Vacancy.hiring_manager_id.in_(apps_svc.acting_manager_ids(db, user)))
    rows = query.order_by(Vacancy.id.desc()).limit(500).all()
    counts = vac_svc.stage_counts(db, [v.id for v in rows])
    return [vac_svc.vacancy_view(db, v, counts.get(v.id), brief=True) for v in rows]


@router.post("/vacancies")
def create_vacancy(body: VacancyIn, db: Session = Depends(get_db), user: Employee = Depends(require_admin)):
    return vac_svc.vacancy_view(db, vac_svc.vacancy_save(db, user, _dump(body)))


@router.get("/vacancies/{vid}")
def get_vacancy(vid: int, db: Session = Depends(get_db), user: Employee = Depends(hr_or_manager)):
    v = _vac_for(db, user, vid)
    return vac_svc.vacancy_view(db, v, vac_svc.stage_counts(db, [v.id])[v.id])


@router.put("/vacancies/{vid}")
def update_vacancy(vid: int, body: VacancyIn, if_match: Optional[str] = Header(None, alias="If-Match"),
                   db: Session = Depends(get_db), user: Employee = Depends(require_admin)):
    v = get_or_404(db, Vacancy, vid, "Vacancy")
    if isinstance(if_match, str) and if_match.strip('"') != vac_svc.iso(v.updated_at):
        raise AppError(412, f"{v.code} was changed by someone else after you opened it. Reload and try again.",
                       code="edit_conflict")
    data = _dump(body)
    data.pop("requisition_id", None)
    data.pop("template_id", None)
    return vac_svc.vacancy_view(db, vac_svc.vacancy_save(db, user, data, v))


@router.post("/vacancies/{vid}/status")
def vacancy_status(vid: int, body: StatusIn, db: Session = Depends(get_db), user: Employee = Depends(require_admin)):
    v = get_or_404(db, Vacancy, vid, "Vacancy")
    return vac_svc.vacancy_view(db, vac_svc.vacancy_status(db, user, v, body.status, body.reject_open, body.message))


class AdvertNoteIn(BaseModel):
    note: Optional[str] = Field(None, max_length=500)


@router.post("/vacancies/{vid}/advert/ask")
def advert_ask(vid: int, db: Session = Depends(get_db), user: Employee = Depends(require_admin)):
    """§70: the hiring manager is asked to approve the advert."""
    v = vac_svc.advert_ask(db, user, get_or_404(db, Vacancy, vid, "Vacancy"))
    return vac_svc.vacancy_view(db, v)


@router.post("/vacancies/{vid}/advert/{decision}")
def advert_decide(vid: int, decision: Literal["approve", "changes"], body: Optional[AdvertNoteIn] = None,
                  db: Session = Depends(get_db), user: Employee = Depends(get_current_user)):
    """§70: the hiring manager (or the person standing in for them) approves or asks for changes."""
    v = db.query(Vacancy).execution_options(skip_scope=True).filter(Vacancy.id == vid).first()
    if v is None:
        raise HTTPException(404, "Vacancy not found")
    v = vac_svc.advert_decide(db, user, v, decision == "approve", body.note if body else None)
    return {"id": v.id, "advert": vac_svc.advert_view(db, v, full=True)}


@router.post("/vacancies/{vid}/draft")
def vacancy_draft(vid: int, db: Session = Depends(get_db), user: Employee = Depends(require_admin)):
    return vac_svc.draft(db, get_or_404(db, Vacancy, vid, "Vacancy"))


@router.get("/vacancies/{vid}/band")
def vacancy_band(vid: int, db: Session = Depends(get_db), user: Employee = Depends(require_admin)):
    return vac_svc.band(db, get_or_404(db, Vacancy, vid, "Vacancy"))


@router.get("/vacancies/{vid}/pipeline")
def vacancy_pipeline(vid: int, db: Session = Depends(get_db), user: Employee = Depends(hr_or_manager)):
    return vac_svc.pipeline(db, _vac_for(db, user, vid), user)


# ─────────────────────────────────────────────── applicants

class ApplicantIn(BaseModel):
    name: Optional[str] = Field(None, min_length=2, max_length=120)
    phone: Optional[str] = Field(None, min_length=6, max_length=20)
    email: Optional[EmailStr] = None
    language: Optional[Lang] = None
    city: Optional[str] = Field(None, max_length=100)
    experience_years: Optional[float] = Field(None, ge=0, le=60)
    current_employer: Optional[str] = Field(None, max_length=150)
    current_pay: Optional[float] = Field(None, ge=0, le=1_000_000_000)
    expected_pay: Optional[float] = Field(None, ge=0, le=1_000_000_000)
    notice_days: Optional[int] = Field(None, ge=0, le=365)
    skills: Optional[list[str]] = None
    education: Optional[list] = None
    employers: Optional[list[dict]] = None
    certifications: Optional[list[str]] = None
    languages: Optional[list[str]] = None
    tags: Optional[list[str]] = None
    notes: Optional[str] = Field(None, max_length=4000)
    source: Optional[Literal[CHANNELS]] = None
    source_detail: Optional[str] = Field(None, max_length=150)
    agency_id: Optional[int] = None
    referrer_id: Optional[int] = None
    pool_consent: Optional[bool] = None

    @field_validator("phone")
    @classmethod
    def valid_phone(cls, v):
        from app.schemas.employee import _validate_phone
        return _validate_phone(v)


class ApplicantNew(ApplicantIn):
    name: str = Field(..., min_length=2, max_length=120)
    consent: bool = False
    entity_id: Optional[int] = None
    vacancy_id: Optional[int] = None
    answers: Optional[dict] = None


class EraseIn(BaseModel):
    reason: Optional[str] = Field(None, max_length=300)


def _applicant_for(db: Session, user: Employee, aid: int) -> Applicant:
    a = get_or_404(db, Applicant, aid, "Applicant")
    apps_svc.ensure_can_see_applicant(db, user, a)
    return a


def _view(db: Session, user: Employee, a: Applicant) -> dict:
    if is_hr(user):
        return apps_svc.applicant_view(db, a)
    return apps_svc.applicant_view(db, a, hr=False, vacancy_ids=apps_svc.manager_vacancy_ids(db, user))


@router.get("/applicants")
def list_applicants(q: Optional[str] = Query(None, max_length=60), stage: Optional[str] = None,
                    vacancy_id: Optional[int] = Query(None, ge=1, le=2_147_483_647),
                    source: Optional[str] = Query(None, max_length=40), pool: Optional[bool] = None,
                    limit: int = Query(200, ge=1, le=500), offset: int = Query(0, ge=0, le=1_000_000),
                    db: Session = Depends(get_db),
                    user: Employee = Depends(hr_or_manager)):
    if stage and stage not in STAGES:
        raise HTTPException(422, f"Stage: {', '.join(STAGES)}")
    return apps_svc.list_applicants(db, user, q, stage, vacancy_id, source, pool, limit, offset)


@router.get("/applicants/check")
def check_applicant(phone: Optional[str] = None, email: Optional[str] = None, db: Session = Depends(get_db),
                    user: Employee = Depends(require_admin)):
    return apps_svc.check(db, phone, email)


@router.post("/applicants")
def create_applicant(body: ApplicantNew, db: Session = Depends(get_db), user: Employee = Depends(require_admin)):
    data = _dump(body)
    data["name"] = body.name
    return apps_svc.create(db, user, data)


@router.get("/applicants/{aid}")
def get_applicant(aid: int, db: Session = Depends(get_db), user: Employee = Depends(hr_or_manager)):
    return _view(db, user, _applicant_for(db, user, aid))


@router.put("/applicants/{aid}")
def update_applicant(aid: int, body: ApplicantIn, db: Session = Depends(get_db), user: Employee = Depends(require_admin)):
    a = get_or_404(db, Applicant, aid, "Applicant")
    return apps_svc.applicant_view(db, apps_svc.update(db, user, a, _dump(body)))


@router.post("/applicants/{aid}/files")
async def upload_file(aid: int, file: UploadFile = File(...), kind: str = Form("resume"),
                      db: Session = Depends(get_db), user: Employee = Depends(require_admin)):
    a = get_or_404(db, Applicant, aid, "Applicant")
    data = await file.read(apps_svc.MAX_FILE + 1)
    f, result = apps_svc.add_file(db, user, a, file.filename or "file", data, kind)
    db.commit()
    return {"file": apps_svc.file_view(f), "parse": result, "applicant": apps_svc.applicant_view(db, a)}


@router.get("/applicants/{aid}/files/{fid}")
def download_file(aid: int, fid: int, db: Session = Depends(get_db), user: Employee = Depends(hr_or_manager)):
    from app.services import filestore
    a = _applicant_for(db, user, aid)
    f = db.query(ApplicantFile).filter(ApplicantFile.id == fid, ApplicantFile.applicant_id == a.id).first()
    if f is None:
        raise HTTPException(404, "File not found")
    log_action(db, "applicant_file_opened", user.id, {"file": f.id}, resource_type="applicant", resource_id=a.id)
    db.commit()
    return filestore.send(f.path, f.mime, f.filename, inline=(f.mime or "").startswith(("image/", "application/pdf")))


@router.post("/applicants/{aid}/parse")
def parse_applicant(aid: int, file_id: Optional[int] = None, db: Session = Depends(get_db),
                    user: Employee = Depends(require_admin)):
    a = get_or_404(db, Applicant, aid, "Applicant")
    result = apps_svc.reparse(db, user, a, file_id)
    return {"parse": result, "applicant": apps_svc.applicant_view(db, a)}


@router.post("/applicants/{aid}/checked")
def applicant_checked(aid: int, body: Optional[ApplicantIn] = None, db: Session = Depends(get_db),
                      user: Employee = Depends(require_admin)):
    a = get_or_404(db, Applicant, aid, "Applicant")
    return apps_svc.applicant_view(db, apps_svc.mark_checked(db, user, a, _dump(body) if body else {}))


@router.post("/applicants/{aid}/erase")
def erase_applicant(aid: int, body: Optional[EraseIn] = None, db: Session = Depends(get_db),
                    user: Employee = Depends(require_admin)):
    a = get_or_404(db, Applicant, aid, "Applicant")
    if a.erased_at:
        raise HTTPException(409, "Already deleted")
    rc.erase(db, a, by=user.id, why=(body.reason if body and body.reason else "hr"))
    db.commit()
    return apps_svc.applicant_view(db, a)


# ─────────────────────────────────────────────── applications

class ApplicationIn(BaseModel):
    applicant_id: int
    vacancy_id: int
    answers: Optional[dict[str, Any]] = None
    source: Optional[Literal[CHANNELS]] = None
    expected_pay: Optional[float] = Field(None, ge=0, le=1_000_000_000)


class AnswersIn(BaseModel):
    answers: dict[str, Any]


class MoveIn(BaseModel):
    stage: Literal[STAGES]
    reason: Optional[str] = Field(None, max_length=300)
    reason_code: Optional[str] = Field(None, max_length=30)      # §70: needed to reject
    tell: bool = False


class OwnerIn(BaseModel):
    owner_id: Optional[int] = None


def _app_for(db: Session, user: Employee, app_id: int) -> Application:
    app = get_or_404(db, Application, app_id, "Application")
    if not is_hr(user):
        apps_svc.ensure_can_see_vacancy(db, user, app.vacancy)
    return app


@router.post("/applications")
def create_application(body: ApplicationIn, db: Session = Depends(get_db), user: Employee = Depends(require_admin)):
    app, made = apps_svc.make_application(db, user, _dump(body))
    return {**apps_svc.application_view(db, app), "made": made}


@router.get("/applications/{app_id}")
def get_application(app_id: int, db: Session = Depends(get_db), user: Employee = Depends(hr_or_manager)):
    return apps_svc.application_view(db, _app_for(db, user, app_id), hr=is_hr(user))


@router.put("/applications/{app_id}/answers")
def put_answers(app_id: int, body: AnswersIn, db: Session = Depends(get_db), user: Employee = Depends(require_admin)):
    app = get_or_404(db, Application, app_id, "Application")
    return apps_svc.application_view(db, apps_svc.set_answers(db, user, app, body.answers))


@router.post("/applications/{app_id}/move")
def move_application(app_id: int, body: MoveIn, db: Session = Depends(get_db), user: Employee = Depends(require_admin)):
    app = get_or_404(db, Application, app_id, "Application")
    result = apps_svc.move_and_tell(db, user, app, body.stage, body.reason, body.tell, body.reason_code)
    return {**apps_svc.application_view(db, app), **result}


@router.post("/applications/{app_id}/evaluate")
def evaluate_application(app_id: int, db: Session = Depends(get_db), user: Employee = Depends(require_admin)):
    app = get_or_404(db, Application, app_id, "Application")
    result = rc.evaluate(db, app)
    db.commit()
    return {**apps_svc.application_view(db, app), "result": result}


@router.post("/applications/{app_id}/owner")
def application_owner(app_id: int, body: OwnerIn, db: Session = Depends(get_db), user: Employee = Depends(require_admin)):
    app = get_or_404(db, Application, app_id, "Application")
    return apps_svc.application_view(db, apps_svc.set_owner(db, user, app, body.owner_id))


# ─────────────────────────────────────────────── §70: pre-screen, the manager's shortlist, regret letters

class PrescreenIn(BaseModel):
    outcome: Literal["pass", "fail", "hold"]
    notes: Optional[str] = Field(None, max_length=2000)


class SendToManagerIn(BaseModel):
    application_ids: list[int] = Field(..., min_length=1, max_length=200)
    note: Optional[str] = Field(None, max_length=500)


class DecideIn(BaseModel):
    decision: Literal["shortlist", "reject"]
    reason_code: Optional[str] = Field(None, max_length=30)
    note: Optional[str] = Field(None, max_length=500)


class SelectionCallIn(BaseModel):
    called_on: date
    called_by: int = Field(..., ge=1, le=2_147_483_647)
    feedback: str = Field(..., max_length=1000)


@router.post("/applications/{app_id}/selection-call")
def selection_call(app_id: int, body: SelectionCallIn, db: Session = Depends(get_db),
                   user: Employee = Depends(require_admin)):
    """§80 D5: the call to the selected applicant before the offer (date, who called, the feedback given)."""
    app = get_or_404(db, Application, app_id, "Application")
    return apps_svc.application_view(db, apps_svc.record_selection_call(db, user, app, body.called_on, body.called_by,
                                                                        body.feedback))


@router.post("/applications/{app_id}/prescreen")
def prescreen_application(app_id: int, body: PrescreenIn, db: Session = Depends(get_db),
                          user: Employee = Depends(require_admin)):
    from app.services import recruit_shortlist
    app = get_or_404(db, Application, app_id, "Application")
    return apps_svc.application_view(db, recruit_shortlist.prescreen(db, user, app, body.outcome, body.notes))


@router.post("/vacancies/{vid}/send-to-manager")
def send_to_manager(vid: int, body: SendToManagerIn, db: Session = Depends(get_db),
                    user: Employee = Depends(require_admin)):
    from app.services import recruit_shortlist
    v = get_or_404(db, Vacancy, vid, "Vacancy")
    return recruit_shortlist.send_to_manager(db, user, v, body.application_ids, body.note)


@router.get("/shortlist")
def shortlist_queue(vacancy_id: Optional[int] = Query(None, ge=1, le=2_147_483_647), db: Session = Depends(get_db),
                    user: Employee = Depends(get_current_user)):
    """The hiring manager's (or their delegate's) applicants to shortlist and adverts to approve; HR: all open."""
    from app.services import recruit_shortlist
    return {**recruit_shortlist.open_for(db, user, vacancy_id), "reason_codes": rc.reason_codes(db)}


@router.get("/shortlist/sla")
def shortlist_sla(db: Session = Depends(get_db), user: Employee = Depends(require_admin)):
    from app.services import recruit_shortlist
    return {"managers": recruit_shortlist.sla_report(db), "sla_days": rc.settings_of(db)["shortlist_sla_days"]}


@router.post("/shortlist/{rid}/decide")
def shortlist_decide(rid: int, body: DecideIn, db: Session = Depends(get_db),
                     user: Employee = Depends(get_current_user)):
    from app.services import recruit_shortlist
    r = recruit_shortlist.decide(db, user, rid, body.decision, body.reason_code, body.note)
    return recruit_shortlist.request_view(db, r)


@router.get("/shortlist/{rid}/files/{fid}")
def shortlist_file(rid: int, fid: int, db: Session = Depends(get_db), user: Employee = Depends(get_current_user)):
    from app.services import filestore, recruit_shortlist
    f = recruit_shortlist.file_for(db, user, rid, fid)
    return filestore.send(f.path, f.mime, f.filename, inline=(f.mime or "").startswith(("image/", "application/pdf")))


@router.post("/vacancies/{vid}/regrets")
def send_regrets(vid: int, db: Session = Depends(get_db), user: Employee = Depends(require_admin)):
    """Queue one regret letter for every rejected applicant of this job not told yet (sent within minutes)."""
    from app.services import recruit_regret
    return recruit_regret.queue_vacancy(db, get_or_404(db, Vacancy, vid, "Vacancy"), user)


# ─────────────────────────────────────────────── talent pool

class PoolSearchIn(BaseModel):
    vacancy_id: Optional[int] = None
    q: Optional[str] = Field(None, max_length=500)
    location: Optional[str] = Field(None, max_length=100)
    min_experience: Optional[float] = Field(None, ge=0, le=60)
    skills: Optional[list[str]] = None
    consent_only: bool = False
    limit: int = Field(50, ge=1, le=200)


class InviteIn(BaseModel):
    vacancy_id: int
    applicant_ids: list[int] = Field(..., min_length=1, max_length=500)


@router.post("/pool/search")
def pool_search(body: PoolSearchIn, db: Session = Depends(get_db), user: Employee = Depends(require_admin)):
    return talent_pool.search(db, user, body.vacancy_id, body.q, body.location, body.min_experience, body.skills,
                              body.consent_only, body.limit)


@router.post("/pool/invite")
def pool_invite(body: InviteIn, db: Session = Depends(get_db), user: Employee = Depends(require_admin)):
    return talent_pool.invite(db, user, body.vacancy_id, body.applicant_ids)


# ─────────────────────────────────────────────── careers page logo

@router.post("/branding/{entity_id}/logo")
async def upload_logo(entity_id: int, file: UploadFile = File(...), db: Session = Depends(get_db),
                      user: Employee = Depends(require_admin)):
    """The company's logo on its careers page (PNG, JPG or WebP, up to 2 MB)."""
    import os

    from app.models.org import LegalEntity
    from app.services import careers, filestore, org_scope
    seen = org_scope.visible_entity_ids(db)
    if seen is not None and entity_id not in seen:
        raise HTTPException(403, "This company is outside the ones you manage")
    if db.get(LegalEntity, entity_id) is None:
        raise HTTPException(404, "No such company")
    data = await file.read(careers.LOGO_MAX + 1)
    ext = os.path.splitext(file.filename or "")[1].lower()
    if ext not in careers.LOGO_TYPES or len(data) > careers.LOGO_MAX or not data.startswith(careers.LOGO_TYPES[ext][1]):
        raise err("file", "A PNG, JPG or WebP image up to 2 MB, please")
    os.makedirs(careers.BRANDING_DIR, exist_ok=True)
    for x in careers.LOGO_TYPES:
        old = os.path.join(careers.BRANDING_DIR, f"entity-{entity_id}{x}")
        if os.path.exists(old):
            os.remove(old)
    filestore.write(os.path.join(careers.BRANDING_DIR, f"entity-{entity_id}{ext}"), data)
    log_action(db, "careers_logo", user.id, {"entity_id": entity_id}, resource_type="legal_entity", resource_id=entity_id)
    db.commit()
    return {"logo": f"/api/public/careers/{entity_id}/logo"}
