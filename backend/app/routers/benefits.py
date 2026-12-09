"""
Roadmap 28 M: benefits and group insurance.

Pay HR:  GET/POST /benefits/plans   PUT /benefits/plans/{id}   POST /benefits/plans/{id}/renew | /enrol-eligible
         GET /benefits/plans/{id}/members.xlsx    GET /benefits/members?plan_id   PUT /benefits/members/{id} {member_id}
         POST /benefits/enrol (on a person's behalf)   GET /benefits/changes?status   POST /benefits/changes/{id}/approve | reject
         GET /benefits/endorsements?plan_id&year&month (+ .xlsx)   POST /benefits/endorsements/sent
         POST /benefits/cards/upload?plan_id   GET /benefits/cards?plan_id   POST /benefits/cards/{id}/match
         GET /benefits/employees/{id}/dependants   GET /benefits/report?plan_id
The person: GET /benefits/me   POST/PUT /benefits/me/dependants   POST /benefits/me/preview
         POST /benefits/me/changes   POST /benefits/me/changes/{id}/cancel   GET /benefits/cards/{id}/file
"""
from datetime import date
from typing import Optional

from fastapi import APIRouter, Depends, File, Header, HTTPException, Query, Request, Response, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import get_current_user, require_pay_hr
from app.core.versioning import check_version
from app.models.benefits import BenefitCard, BenefitChange, BenefitEndorsement, BenefitEnrolment, BenefitPlan, Dependant
from app.models.employee import Employee
from app.services import benefits as svc
from app.services import excel
from app.services import filestore                    # 28 O: files decrypted when sent

router = APIRouter(prefix="/benefits", tags=["Benefits"])
MAX_UPLOAD = 200 * 1024 * 1024


class PlanIn(BaseModel):
    kind: Optional[str] = None
    name: Optional[str] = Field(None, max_length=120)
    insurer: Optional[str] = Field(None, max_length=120)
    policy_no: Optional[str] = Field(None, max_length=60)
    tpa_name: Optional[str] = Field(None, max_length=120)
    tpa_helpline: Optional[str] = Field(None, max_length=60)
    claim_url: Optional[str] = Field(None, max_length=300)
    valid_from: Optional[date] = None
    valid_to: Optional[date] = None
    window_from: Optional[date] = None
    window_to: Optional[date] = None
    cover_type: Optional[str] = None
    sum_insured: Optional[float] = Field(None, ge=0)
    ctc_multiple: Optional[float] = Field(None, ge=0)
    mandatory: Optional[bool] = None
    eligibility: Optional[dict] = None
    dependants: Optional[dict] = None
    premium: Optional[dict] = None
    top_ups: Optional[list[dict]] = None
    recovery: Optional[str] = None
    refund_on_exit: Optional[bool] = None
    join_days: Optional[int] = None
    life_event_days: Optional[int] = None
    entity_id: Optional[int] = None
    file_layout: Optional[list[str]] = None
    is_active: Optional[bool] = None


class ChangeIn(BaseModel):
    plan_id: int
    action: str = "enrol"
    reason: str = "window"
    event: Optional[str] = None
    event_date: Optional[date] = None
    dependant_ids: list[int] = []
    top_up: Optional[str] = None
    document_id: Optional[int] = None
    note: Optional[str] = Field(None, max_length=300)


class HrEnrolIn(ChangeIn):
    employee_id: int
    reason: str = "hr"
    effective: Optional[date] = None


class PreviewIn(BaseModel):
    plan_id: int
    dependant_ids: list[int] = []
    top_up: Optional[str] = None


class DependantIn(BaseModel):
    name: Optional[str] = Field(None, max_length=120)
    relation: Optional[str] = None
    date_of_birth: Optional[date] = None
    gender: Optional[str] = None
    document_id: Optional[int] = None
    is_active: Optional[bool] = None


class ReasonIn(BaseModel):
    reason: Optional[str] = Field(None, max_length=300)


class MemberIn(BaseModel):
    member_id: Optional[str] = Field(None, max_length=40)


class SentIn(BaseModel):
    plan_id: int
    year: int = Field(ge=2000, le=2100)
    month: int = Field(ge=1, le=12)


class MatchIn(BaseModel):
    employee_id: int


def _plan(db: Session, pid: int) -> BenefitPlan:
    from app.services.org_scope import visible_entity_ids
    p = db.get(BenefitPlan, pid)
    ids = visible_entity_ids(db)
    if p is None or (ids is not None and p.entity_id is not None and p.entity_id not in ids):
        raise HTTPException(404, "Plan not found")
    return p


def _change(db: Session, cid: int) -> BenefitChange:
    c = db.get(BenefitChange, cid)
    if c is None or c.employee is None:
        raise HTTPException(404, "Change not found")
    return c


def _given(m: BaseModel) -> dict:
    return m.model_dump(exclude_unset=True)


# ─────────────────────────────────────────────────────────────── plans (pay HR)

@router.get("/plans")
def list_plans(db: Session = Depends(get_db), current_user: Employee = Depends(require_pay_hr)):
    from app.services.org_scope import visible_entity_ids
    ids = visible_entity_ids(db)
    return [svc.plan_view(db, p) for p in db.query(BenefitPlan).order_by(BenefitPlan.valid_from.desc(), BenefitPlan.name)
            if ids is None or p.entity_id is None or p.entity_id in ids]


@router.post("/plans", status_code=201)
def create_plan(payload: PlanIn, request: Request, db: Session = Depends(get_db),
                current_user: Employee = Depends(require_pay_hr)):
    return svc.plan_view(db, svc.save_plan(db, current_user, _given(payload), None, request))


@router.put("/plans/{pid}")
def update_plan(pid: int, payload: PlanIn, request: Request, db: Session = Depends(get_db),
                current_user: Employee = Depends(require_pay_hr), if_match: Optional[str] = Header(None, alias="If-Match")):
    p = _plan(db, pid)
    check_version(p, if_match, f"The plan {p.name}")
    return svc.plan_view(db, svc.save_plan(db, current_user, _given(payload), p, request))


@router.post("/plans/{pid}/renew", status_code=201)
def renew_plan(pid: int, payload: PlanIn, request: Request, db: Session = Depends(get_db),
               current_user: Employee = Depends(require_pay_hr)):
    return svc.plan_view(db, svc.renew(db, current_user, _plan(db, pid), _given(payload), request))


@router.post("/plans/{pid}/enrol-eligible")
def enrol_eligible(pid: int, db: Session = Depends(get_db), current_user: Employee = Depends(require_pay_hr)):
    p = _plan(db, pid)
    if not p.mandatory:
        raise HTTPException(409, "An optional plan: people enrol themselves (or HR enrols them one by one)")
    return {"enrolled": svc.enrol_eligible(db, p)}


@router.get("/plans/{pid}/members.xlsx")
def members_xlsx(pid: int, on: Optional[date] = None, db: Session = Depends(get_db),
                 current_user: Employee = Depends(require_pay_hr)):
    p = _plan(db, pid)
    return Response(svc.members_xlsx(db, p, on), media_type=excel.XLSX,
                    headers={"Content-Disposition": f'attachment; filename="Members_{p.id}.xlsx"'})


@router.get("/members")
def members(plan_id: int, db: Session = Depends(get_db), current_user: Employee = Depends(require_pay_hr)):
    _plan(db, plan_id)
    rows = (db.query(BenefitEnrolment).filter(BenefitEnrolment.plan_id == plan_id)
            .order_by(BenefitEnrolment.from_date.desc()).all())
    return [svc.enrolment_view(db, e) for e in rows if e.employee is not None]


@router.put("/members/{eid}")
def set_member_id(eid: int, payload: MemberIn, db: Session = Depends(get_db),
                  current_user: Employee = Depends(require_pay_hr)):
    e = db.get(BenefitEnrolment, eid)
    if e is None or e.employee is None:
        raise HTTPException(404, "Member not found")
    e.member_id = (payload.member_id or "").strip() or None
    db.commit()
    return svc.enrolment_view(db, e)


@router.post("/enrol", status_code=201)
def hr_enrol(payload: HrEnrolIn, request: Request, db: Session = Depends(get_db),
             current_user: Employee = Depends(require_pay_hr)):
    emp = db.query(Employee).filter(Employee.id == payload.employee_id).first()
    if emp is None:
        raise HTTPException(404, "Employee not found")
    data = _given(payload)
    data["reason"] = "hr"
    return svc.change_view(svc.ask(db, emp, _plan(db, payload.plan_id), data, by=current_user, request=request))


@router.get("/changes")
def list_changes(status: Optional[str] = "requested", db: Session = Depends(get_db),
                 current_user: Employee = Depends(require_pay_hr)):
    q = db.query(BenefitChange)
    if status:
        q = q.filter(BenefitChange.status == status)
    return [svc.change_view(c) for c in q.order_by(BenefitChange.created_at.desc()).limit(500) if c.employee is not None]


@router.post("/changes/{cid}/approve")
def approve(cid: int, request: Request, db: Session = Depends(get_db), current_user: Employee = Depends(require_pay_hr)):
    return svc.change_view(svc.approve(db, current_user, _change(db, cid), request))


@router.post("/changes/{cid}/reject")
def reject(cid: int, payload: ReasonIn, request: Request, db: Session = Depends(get_db),
           current_user: Employee = Depends(require_pay_hr)):
    return svc.change_view(svc.reject(db, current_user, _change(db, cid), payload.reason, request))


@router.get("/endorsements")
def endorsements(plan_id: int, year: int = Query(..., ge=2000, le=2100), month: int = Query(..., ge=1, le=12), db: Session = Depends(get_db),
                 current_user: Employee = Depends(require_pay_hr)):
    p = _plan(db, plan_id)
    data = svc.endorsement(db, p, year, month)
    saved = (db.query(BenefitEndorsement).filter(BenefitEndorsement.plan_id == p.id, BenefitEndorsement.year == year,
                                                 BenefitEndorsement.month == month).first())
    return {**data, "sent_at": saved.sent_at.isoformat() if saved and saved.sent_at else None}


@router.get("/endorsements.xlsx")
def endorsements_xlsx(plan_id: int, year: int = Query(..., ge=2000, le=2100), month: int = Query(..., ge=1, le=12), db: Session = Depends(get_db),
                      current_user: Employee = Depends(require_pay_hr)):
    p = _plan(db, plan_id)
    return Response(svc.endorsement_xlsx(db, p, year, month), media_type=excel.XLSX,
                    headers={"Content-Disposition": f'attachment; filename="Endorsements_{p.id}_{year}_{month:02d}.xlsx"'})


@router.post("/endorsements/sent")
def mark_sent(payload: SentIn, request: Request, db: Session = Depends(get_db),
              current_user: Employee = Depends(require_pay_hr)):
    row = svc.save_endorsement(db, current_user, _plan(db, payload.plan_id), payload.year, payload.month, True)
    from app.services.audit_service import log_action
    log_action(db, "benefit_endorsement_sent", current_user.id, {"plan_id": payload.plan_id, "year": payload.year,
                                                                 "month": payload.month}, request=request,
               resource_type="benefits")
    return {"id": row.id, "additions": row.additions, "deletions": row.deletions, "premium": row.premium,
            "sent_at": row.sent_at.isoformat()}


@router.post("/cards/upload", status_code=201)
async def upload_cards(plan_id: int, request: Request, file: UploadFile = File(...), db: Session = Depends(get_db),
                       current_user: Employee = Depends(require_pay_hr)):
    p = _plan(db, plan_id)
    data = await file.read(MAX_UPLOAD + 1)
    if not data:
        raise HTTPException(400, "The file is empty")
    if len(data) > MAX_UPLOAD:
        raise HTTPException(413, "The upload is larger than 200 MB: split the zip")
    return svc.upload_cards(db, current_user, p, file.filename or "", data, request)


@router.get("/cards")
def list_cards(plan_id: int, db: Session = Depends(get_db), current_user: Employee = Depends(require_pay_hr)):
    _plan(db, plan_id)
    rows = db.query(BenefitCard).filter(BenefitCard.plan_id == plan_id, BenefitCard.status == "current").all()
    names = {e.id: e.name for e in db.query(Employee).filter(Employee.id.in_([c.employee_id for c in rows if c.employee_id] or [-1]))}
    return [{"id": c.id, "employee_id": c.employee_id, "name": names.get(c.employee_id), "file_name": c.file_name,
             "key_in_name": c.key_in_name, "uploaded_at": c.uploaded_at.isoformat()} for c in rows]


@router.post("/cards/{card_id}/match")
def match_card(card_id: int, payload: MatchIn, db: Session = Depends(get_db),
               current_user: Employee = Depends(require_pay_hr)):
    c = db.get(BenefitCard, card_id)
    if c is None:
        raise HTTPException(404, "Card not found")
    _plan(db, c.plan_id)
    if db.query(Employee.id).filter(Employee.id == payload.employee_id).first() is None:
        raise HTTPException(404, "Employee not found")
    for old in db.query(BenefitCard).filter(BenefitCard.plan_id == c.plan_id, BenefitCard.employee_id == payload.employee_id,
                                            BenefitCard.status == "current", BenefitCard.id != c.id):
        old.status = "replaced"
    c.employee_id = payload.employee_id
    db.commit()
    return {"id": c.id, "employee_id": c.employee_id}


@router.get("/employees/{emp_id}/dependants")
def employee_dependants(emp_id: int, db: Session = Depends(get_db), current_user: Employee = Depends(require_pay_hr)):
    if db.query(Employee.id).filter(Employee.id == emp_id).first() is None:
        raise HTTPException(404, "Employee not found")
    return [svc.dependant_view(d) for d in db.query(Dependant).filter(Dependant.employee_id == emp_id)]


@router.get("/report")
def report(plan_id: int, year: Optional[int] = None, month: Optional[int] = None, db: Session = Depends(get_db),
           current_user: Employee = Depends(require_pay_hr)):
    """The plan's premium by department: the year's (or a month's) employer and employee shares."""
    import calendar
    p = _plan(db, plan_id)
    if month is not None and not 1 <= month <= 12:
        raise HTTPException(422, [{"loc": ["query", "month"], "msg": "A month from 1 to 12", "type": "value_error"}])
    if year is not None and not 2000 <= year <= 2100:
        raise HTTPException(422, [{"loc": ["query", "year"], "msg": "A year from 2000 to 2100", "type": "value_error"}])
    first, last = (date(year, month, 1), date(year, month, calendar.monthrange(year, month)[1])) if year and month \
        else (p.valid_from, p.valid_to)
    by: dict[str, dict] = {}
    for e in db.query(BenefitEnrolment).filter(BenefitEnrolment.plan_id == p.id):
        if e.employee is None:
            continue
        x = by.setdefault(e.employee.department or "Unassigned", {"members": 0, "employer": 0.0, "employee": 0.0})
        er, ee = svc._share(e, first, last, "employer"), svc._share(e, first, last)
        if er or ee:
            x["members"] += len((e.premium or {}).get("members") or [])
        x["employer"] = round(x["employer"] + er, 2)
        x["employee"] = round(x["employee"] + ee, 2)
    pending = db.query(BenefitChange).filter(BenefitChange.plan_id == p.id, BenefitChange.status == "requested").count()
    with_card = {c.employee_id for c in db.query(BenefitCard.employee_id).filter(BenefitCard.plan_id == p.id,
                                                                                  BenefitCard.status == "current")}
    active = {e.employee_id for e in db.query(BenefitEnrolment).filter(BenefitEnrolment.plan_id == p.id,
                                                                        BenefitEnrolment.status == "active")}
    return {"from": first.isoformat(), "to": last.isoformat(),
            "departments": [{"department": k, **v} for k, v in sorted(by.items())],
            "employer": round(sum(v["employer"] for v in by.values()), 2),
            "employee": round(sum(v["employee"] for v in by.values()), 2),
            "pending_changes": pending, "cards_missing": len(active - with_card)}


# ─────────────────────────────────────────────────────────────── the person

@router.get("/me")
def me(db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    return svc.my_benefits(db, current_user)


@router.post("/me/dependants", status_code=201)
def add_dependant(payload: DependantIn, db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    return svc.dependant_view(svc.save_dependant(db, current_user, _given(payload)))


@router.put("/me/dependants/{did}")
def edit_dependant(did: int, payload: DependantIn, db: Session = Depends(get_db),
                   current_user: Employee = Depends(get_current_user)):
    d = db.get(Dependant, did)
    if d is None or d.employee_id != current_user.id:
        raise HTTPException(404, "Not found")
    return svc.dependant_view(svc.save_dependant(db, current_user, _given(payload), d))


@router.post("/me/preview")
def my_preview(payload: PreviewIn, db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    p = db.get(BenefitPlan, payload.plan_id)
    if p is None or svc.eligible(db, p, current_user):
        raise HTTPException(404, "Plan not found")
    return svc.preview(db, current_user, p, payload.dependant_ids, payload.top_up)


@router.post("/me/changes", status_code=201)
def my_change(payload: ChangeIn, request: Request, db: Session = Depends(get_db),
              current_user: Employee = Depends(get_current_user)):
    p = db.get(BenefitPlan, payload.plan_id)
    if p is None:
        raise HTTPException(404, "Plan not found")
    return svc.change_view(svc.ask(db, current_user, p, _given(payload), request=request))


@router.post("/me/changes/{cid}/cancel")
def cancel_change(cid: int, db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    c = db.get(BenefitChange, cid)
    if c is None:
        raise HTTPException(404, "Change not found")
    return svc.change_view(svc.cancel(db, current_user, c))


@router.get("/cards/{card_id}/file")
def card_file(card_id: int, db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    import os

    from app.core.dependencies import hr_area_allowed
    c = db.get(BenefitCard, card_id)
    hr = current_user.role == "admin" and hr_area_allowed(current_user, "pay")
    if c is None or (not hr and (c.employee_id != current_user.id or c.status != "current")):
        raise HTTPException(404, "Card not found")
    if not os.path.exists(c.file_path):
        raise HTTPException(404, "The file is missing: ask HR to upload it again")
    return filestore.send(c.file_path, filename=c.file_name, media_type="application/pdf")
