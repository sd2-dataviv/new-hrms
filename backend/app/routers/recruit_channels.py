"""Roadmap 29 F: posting, portal connectors, e-mail-in, referrals, agency submissions.

  HR (/api/recruit/channels)
  GET  /accounts?entity_id                 portal / mailbox accounts (secrets shown as ***)
  PUT  /accounts/{channel}                 {enabled, config}: *** keeps the stored secret; e-mail webhook_secret "new"
  POST /accounts/{channel}/test
  GET  /vacancies/{id}/posts               POST /vacancies/{id}/post {channels[], names[]}   POST /vacancies/{id}/sync
  PUT  /posts/{id} {status, url, cost, currency, external_id}   POST /posts/{id}/close   GET /posts/{id}/kit
  POST /posts/{id}/fetch                   applicants from a connected portal
  POST /vacancies/{id}/agency-link         {agency_id, fee?} → a link for the agency
  GET  /mail?status=                       mails e-mail-in read (skipped / failed ones for HR to look at)
  POST /mail/upload                        an .eml file     POST /mail/poll   read the mailboxes now
  GET  /referrals?status=&vacancy_id=      POST /referrals/{id}/close
  Any signed-in employee
  GET  /internal-jobs     POST /referrals (multipart)     GET /referrals/mine

  Public (/api/public/hiring)
  GET/POST /agency/{token}                 the agency's page: the vacancy, its own submissions; submit a candidate
  POST /mail/{secret}                      a mail provider's inbound-parse webhook (raw MIME)
  GET  /{entity_id}/indeed.xml             the Indeed XML feed of public open jobs
"""
from datetime import date
from typing import Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import get_current_user, require_admin
from app.core.rate_limit import limiter
from app.models.employee import Employee
from app.models.recruit import Applicant, Application, ChannelPost, InboundMail, Referral, Vacancy
from app.services import email_in, org_scope, referrals
from app.services import recruit_channels as svc
from app.services import recruit_core as rc

router = APIRouter(prefix="/recruit/channels", tags=["Hiring channels"])
public = APIRouter(prefix="/public/hiring", tags=["Hiring feeds and agencies (public)"])


class AccountIn(BaseModel):
    enabled: bool = False
    config: dict = Field(default_factory=dict)


class PostIn(BaseModel):
    channels: list[str] = Field([], max_length=20)
    names: list[str] = Field([], max_length=30)              # §80 D1: named channels from Hiring Settings


class PostUpdate(BaseModel):
    status: Optional[str] = None
    url: Optional[str] = Field(None, max_length=500)
    cost: Optional[float] = Field(None, ge=0, le=100_000_000)
    currency: Optional[str] = Field(None, max_length=3)
    external_id: Optional[str] = Field(None, max_length=120)
    runs_from: Optional[date] = None                        # §70
    runs_to: Optional[date] = None


class AgencyLinkIn(BaseModel):
    agency_id: int
    fee: Optional[float] = Field(None, ge=0, le=100_000_000)


def _entity(db: Session, entity_id: Optional[int]) -> int:
    eid = org_scope.ensure_entity(db, entity_id)
    if eid is None:
        ent = org_scope.default_entity(db)
        if ent is None:
            raise HTTPException(422, "Add a company first (Organisation → Companies)")
        eid = ent.id
    return eid


def _vacancy(db: Session, vacancy_id: int) -> Vacancy:
    v = db.query(Vacancy).filter(Vacancy.id == vacancy_id).first()
    if v is None:
        raise HTTPException(404, "Vacancy not found")
    return v


def _post(db: Session, post_id: int) -> ChannelPost:
    p = db.query(ChannelPost).filter(ChannelPost.id == post_id).first()
    if p is None:
        raise HTTPException(404, "Post not found")
    return p


# ─────────────────────────────────────────────── accounts

@router.get("/accounts")
def accounts(entity_id: Optional[int] = None, db: Session = Depends(get_db), user: Employee = Depends(require_admin)):
    eid = _entity(db, entity_id)
    return {"entity_id": eid,
            "accounts": [svc.account_view(svc.account_of(db, eid, c), c) for c in svc.ACCOUNT_CHANNELS],
            "feeds": {"indeed_xml": rc.public_url(f"/api/public/hiring/{eid}/indeed.xml"),
                      "careers": rc.public_url(f"/careers/{eid}")}}


@router.put("/accounts/{channel}")
def save_account(channel: str, payload: AccountIn, entity_id: Optional[int] = None, db: Session = Depends(get_db),
                 user: Employee = Depends(require_admin)):
    out = svc.save_account(db, _entity(db, entity_id), channel, payload.enabled, payload.config, by=user)
    db.commit()
    return out


@router.post("/accounts/{channel}/test")
def test_account(channel: str, entity_id: Optional[int] = None, db: Session = Depends(get_db),
                 user: Employee = Depends(require_admin)):
    if channel not in svc.ACCOUNT_CHANNELS:
        raise HTTPException(404, "Unknown channel")
    out = svc.test_account(db, _entity(db, entity_id), channel)
    db.commit()
    return out


# ─────────────────────────────────────────────── posts

@router.get("/vacancies/{vacancy_id}/posts")
def vacancy_posts(vacancy_id: int, db: Session = Depends(get_db), user: Employee = Depends(require_admin)):
    v = _vacancy(db, vacancy_id)
    rows = db.query(ChannelPost).filter(ChannelPost.vacancy_id == v.id).order_by(ChannelPost.id).all()
    counts = _apps_per_post(db, v.id)
    out = []
    for p in rows:
        view = svc.post_view(p, db)
        view["applicants"] = counts.get(p.id, 0) if p.channel != "agency" else _agency_count(db, v.id)
        out.append(view)
    return {"vacancy_id": v.id, "code": v.code, "status": v.status, "posts": out,
            "named_channels": rc.posting_channels(db),                                     # §80 D1
            "channels": list(svc.POSTABLE), "connected": [c for c in svc.CONNECTORS
                                                          if svc.jc.get(c, svc.account_of(db, v.entity_id, c)).has_credentials()]}


def _apps_per_post(db: Session, vacancy_id: int) -> dict:
    from sqlalchemy import func
    return dict(db.query(Application.channel_post_id, func.count(Application.id))
                .filter(Application.vacancy_id == vacancy_id, Application.channel_post_id.isnot(None))
                .group_by(Application.channel_post_id).all())


def _agency_count(db: Session, vacancy_id: int) -> int:
    return db.query(Application).filter(Application.vacancy_id == vacancy_id, Application.source == "agency").count()


@router.post("/vacancies/{vacancy_id}/post")
def post_vacancy(vacancy_id: int, payload: PostIn, db: Session = Depends(get_db),
                 user: Employee = Depends(require_admin)):
    out = svc.post(db, _vacancy(db, vacancy_id), payload.channels, by=user, names=payload.names)
    db.commit()
    return {"posts": out}


@router.post("/vacancies/{vacancy_id}/sync")
def sync_vacancy(vacancy_id: int, db: Session = Depends(get_db), user: Employee = Depends(require_admin)):
    """After a status change: a vacancy that is not open closes its posts; Google follows public + open."""
    v = _vacancy(db, vacancy_id)
    closed = 0 if svc.is_open(v) else svc.close_posts(db, v)
    svc.sync_google(db, v)
    db.commit()
    return {"closed": closed}


@router.put("/posts/{post_id}")
def update_post(post_id: int, payload: PostUpdate, db: Session = Depends(get_db),
                user: Employee = Depends(require_admin)):
    p = svc.update_post(_post(db, post_id), payload.model_dump(exclude_unset=True))
    from app.services.audit_service import log_action
    log_action(db, "channel_post_updated", performed_by=user.id, resource_type="channel_post", resource_id=p.id,
               details=payload.model_dump(mode="json", exclude_unset=True))
    db.commit()
    return svc.post_view(p, db)


@router.post("/posts/{post_id}/close")
def close_post(post_id: int, db: Session = Depends(get_db), user: Employee = Depends(require_admin)):
    p = svc.close_post(db, _post(db, post_id))
    db.commit()
    return svc.post_view(p, db)


@router.get("/posts/{post_id}/kit")
def post_kit(post_id: int, db: Session = Depends(get_db), user: Employee = Depends(require_admin)):
    return svc.kit_of(db, _post(db, post_id))


@router.post("/posts/{post_id}/fetch")
def fetch_post(post_id: int, db: Session = Depends(get_db), user: Employee = Depends(require_admin)):
    out = svc.fetch_post(db, _post(db, post_id), by=user)
    db.commit()
    return out


@router.post("/vacancies/{vacancy_id}/agency-link")
def agency_link(vacancy_id: int, payload: AgencyLinkIn, db: Session = Depends(get_db),
                user: Employee = Depends(require_admin)):
    from app.models.agency import Agency
    v = _vacancy(db, vacancy_id)
    ag = db.get(Agency, payload.agency_id)
    if ag is None or not ag.is_active:
        raise HTTPException(422, [{"loc": ["body", "agency_id"], "msg": "Choose an active agency",
                                   "type": "value_error"}])
    out = svc.agency_link(db, v, ag, payload.fee, by=user)
    db.commit()
    return out


# ─────────────────────────────────────────────── e-mail-in

def _mail_view(m: InboundMail) -> dict:
    return {"id": m.id, "sender": m.sender, "subject": m.subject, "vacancy_id": m.vacancy_id,
            "applicant_id": m.applicant_id, "channel": m.channel, "status": m.status, "error": m.error,
            "received_at": m.received_at.isoformat()}


@router.get("/mail")
def mails(status: Optional[str] = None, limit: int = Query(200, ge=1, le=1000), db: Session = Depends(get_db),
          user: Employee = Depends(require_admin)):
    q = db.query(InboundMail)
    seen = org_scope.visible_entity_ids(db)
    if seen is not None:                       # InboundMail is not in the scope hook (its entity may be empty)
        q = q.filter(InboundMail.entity_id.in_(seen))
    if status:
        q = q.filter(InboundMail.status == status)
    return [_mail_view(m) for m in q.order_by(InboundMail.id.desc()).limit(limit)]


@router.post("/mail/upload")
async def upload_mail(file: UploadFile = File(...), entity_id: Optional[int] = Form(None),
                      db: Session = Depends(get_db), user: Employee = Depends(require_admin)):
    data = await file.read(email_in.MAX_MAIL + 1)
    if not data:
        raise HTTPException(422, [{"loc": ["body", "file"], "msg": "An .eml file, please", "type": "value_error"}])
    eid = org_scope.ensure_entity(db, entity_id)
    row, made = email_in.ingest(db, data, entity_id=eid, via="upload", by=user)
    db.commit()
    return {**_mail_view(row), "new": made}


@router.post("/mail/poll")
def poll_mail(entity_id: Optional[int] = None, db: Session = Depends(get_db), user: Employee = Depends(require_admin)):
    acc = svc.account_of(db, _entity(db, entity_id), "email")
    if acc is None or not acc.enabled or not (acc.config or {}).get("host"):
        raise HTTPException(409, "Connect and enable a mailbox first (Channels → E-mail)")
    return email_in.poll(db, acc)


# ─────────────────────────────────────────────── referrals

@router.get("/internal-jobs")
def internal_jobs(db: Session = Depends(get_db), user: Employee = Depends(get_current_user)):
    return referrals.internal_jobs(db)


@router.post("/internal-jobs/{vacancy_id}/apply", status_code=201)
async def apply_internal(vacancy_id: int, note: Optional[str] = Form(None, max_length=500),
                         resume: Optional[UploadFile] = File(None), db: Session = Depends(get_db),
                         user: Employee = Depends(get_current_user)):
    """§77: an employee applies for an open internal job themselves."""
    from app.services import internal_applications
    file = None
    if resume is not None and resume.filename:
        file = (resume.filename, await resume.read(svc.MAX_RESUME + 1), resume.content_type)
    return internal_applications.apply(db, user, vacancy_id, note, file)


@router.get("/internal-applications/mine")
def my_internal_applications(db: Session = Depends(get_db), user: Employee = Depends(get_current_user)):
    from app.services import internal_applications
    return internal_applications.mine(db, user)


@router.post("/internal-applications/{application_id}/withdraw")
def withdraw_internal(application_id: int, db: Session = Depends(get_db), user: Employee = Depends(get_current_user)):
    from app.services import internal_applications
    return internal_applications.withdraw(db, user, application_id)


@router.post("/referrals")
async def make_referral(vacancy_id: int = Form(...), name: str = Form(..., min_length=2, max_length=120),
                        phone: Optional[str] = Form(None, max_length=20), email: Optional[str] = Form(None, max_length=120),
                        note: Optional[str] = Form(None, max_length=500), resume: Optional[UploadFile] = File(None),
                        db: Session = Depends(get_db), user: Employee = Depends(get_current_user)):
    file = None
    if resume is not None and resume.filename:
        file = (resume.filename, await resume.read(svc.MAX_RESUME + 1), resume.content_type)
    r = referrals.refer(db, user, vacancy_id=vacancy_id, name=name, phone=(phone or "").strip() or None,
                        email=(email or "").strip() or None, note=note, resume=file)
    db.commit()
    return next(x for x in referrals.mine(db, user) if x["id"] == r.id)


@router.get("/referrals/mine")
def my_referrals(db: Session = Depends(get_db), user: Employee = Depends(get_current_user)):
    return referrals.mine(db, user)


@router.get("/referrals")
def all_referrals(status: Optional[str] = None, vacancy_id: Optional[int] = None, db: Session = Depends(get_db),
                  user: Employee = Depends(require_admin)):
    return referrals.hr_list(db, status, vacancy_id)


@router.post("/referrals/{referral_id}/close")
def close_referral(referral_id: int, db: Session = Depends(get_db), user: Employee = Depends(require_admin)):
    r = db.query(Referral).filter(Referral.id == referral_id).first()
    if r is None:
        raise HTTPException(404, "Referral not found")
    referrals.close(db, r, user)
    db.commit()
    return referrals.hr_view(db, r)


# ─────────────────────────────────────────────── public: agencies

def _agency_page(db: Session, p: ChannelPost, v: Vacancy, link: dict) -> dict:
    from app.models.location import Location
    from app.models.org import LegalEntity
    loc = db.query(Location).execution_options(skip_scope=True).filter(Location.id == v.location_id).first()
    ent = db.query(LegalEntity).execution_options(skip_scope=True).filter(LegalEntity.id == v.entity_id).first()
    subs = (db.query(Application, Applicant).execution_options(skip_scope=True)
            .join(Applicant, Applicant.id == Application.applicant_id)
            .filter(Application.vacancy_id == v.id, Application.source == "agency",
                    Applicant.agency_id == link["agency_id"]).order_by(Application.id.desc()).limit(500).all())
    return {"agency": link.get("agency"), "company": (ent.legal_name or ent.name) if ent else None,
            "open": svc.is_open(v) and p.status != "closed",
            "vacancy": {"code": v.code, "title": v.title, "description": v.description, "site": loc.name if loc else None,
                        "openings": v.openings, "employment_type": v.employment_type,
                        "experience_min": v.experience_min, "education": v.education, "pay": rc.pay_text(v, "en"),
                        "closes_on": v.closes_on.isoformat() if v.closes_on else None},
            "submissions": sorted([{"id": app.id, "name": a.name, "where": referrals.STAGE_WORDS.get(app.stage, "Received"),
                                    "submitted_on": app.applied_at.date().isoformat()} for app, a in subs]
                                  + svc.held_submissions(p, link["agency_id"]),
                                  key=lambda s: s["submitted_on"], reverse=True)}


@public.get("/agency/{token}")
@limiter.limit("60/minute")
def agency_page(token: str, request: Request, db: Session = Depends(get_db)):
    p, v, link = svc.open_agency(db, token)
    return _agency_page(db, p, v, link)


@public.post("/agency/{token}")
@limiter.limit("20/minute")
async def agency_submit(token: str, request: Request, name: str = Form(..., min_length=2, max_length=120),
                        phone: str = Form(..., min_length=6, max_length=20),
                        email: Optional[str] = Form(None, max_length=120), note: Optional[str] = Form(None, max_length=500),
                        consent: bool = Form(False), resume: Optional[UploadFile] = File(None),
                        db: Session = Depends(get_db)):
    p, v, link = svc.open_agency(db, token)
    if not svc.is_open(v) or p.status == "closed":
        raise HTTPException(409, "This job is closed")
    if not consent:
        raise HTTPException(422, [{"loc": ["body", "consent"], "msg": "Confirm the candidate agreed to share their "
                                   "details for this job", "type": "value_error"}])
    file = None
    if resume is not None and resume.filename:
        file = (resume.filename, await resume.read(svc.MAX_RESUME + 1), resume.content_type)
        svc.validate_resume(file[0], file[1])
    phone, mail = rc.check_contact(phone, email)
    mail = mail.lower() if mail else None
    found = rc.find_applicant(db, v.entity_id, phone, mail)
    employee = rc.current_employee(db, phone, mail) is not None
    if (found is not None and found.agency_id != link["agency_id"]) or employee:
        # the same answer as a new person: the agency never learns who the company knows
        svc.hold_agency_submission(db, p, v, link, name, phone, found, employee)
        db.commit()
        return _agency_page(db, p, v, link)
    if found is not None and db.query(Application.id).filter(Application.applicant_id == found.id,
                                                             Application.vacancy_id == v.id).first():
        raise HTTPException(409, "You have already submitted this person for this job")
    a, _ = rc.upsert_applicant(db, v.entity_id, name=name, phone=phone, email=mail, source="agency",
                               source_detail=f"Agency: {link.get('agency')}"[:150], agency_id=link["agency_id"],
                               consent=True)
    if file:
        svc.store_resume(db, a, *file)
    app, _ = rc.apply(db, a, v, source="agency", channel_post_id=p.id)
    if note:
        rc.add_message(db, a, f"Agency note ({link.get('agency')}): {note.strip()[:500]}", "system", application=app)
    db.commit()
    return _agency_page(db, p, v, link)


# ─────────────────────────────────────────────── public: mail webhook, feeds

@public.post("/mail/{secret}")
@limiter.limit("120/minute")
async def mail_webhook(secret: str, request: Request, db: Session = Depends(get_db)):
    acc = email_in.account_for_secret(db, secret)
    if acc is None:
        raise HTTPException(404, "Not found")
    ctype = request.headers.get("content-type", "")
    raw = b""
    if ctype.startswith(("multipart/form-data", "application/x-www-form-urlencoded")):
        form = await request.form()
        for key in ("email", "body-mime", "mime", "raw", "file"):       # SendGrid "email", Mailgun "body-mime"
            val = form.get(key)
            if val is None:
                continue
            raw = (await val.read()) if hasattr(val, "read") else str(val).encode()
            break
    else:
        raw = await request.body()
    if not raw:
        raise HTTPException(422, "No mail in the request (send the raw MIME message)")
    if len(raw) > email_in.MAX_MAIL:
        raise HTTPException(413, "The mail is over 15 MB")
    row, made = email_in.ingest(db, raw, entity_id=acc.entity_id, via="webhook")
    db.commit()
    return {"status": row.status, "new": made}


@public.get("/{entity_id}/indeed.xml")
@limiter.limit("60/minute")
def indeed_feed(entity_id: int, request: Request, db: Session = Depends(get_db)):
    return Response(svc.indeed_xml(db, entity_id), media_type="application/xml",
                    headers={"Cache-Control": "public, max-age=900"})
