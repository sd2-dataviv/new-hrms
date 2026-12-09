"""Roadmap 29 D: the public careers page and Meera (public); the HR conversations inbox (router).

  Public /api/public/careers (no login, rate-limited):
  GET  /{entity_id}                       company, logo (URL or null), sites, languages, assistant name
  GET  /{entity_id}/logo                  the company's logo image (404 when none)
  GET  /{entity_id}/jobs?q&location_id&lang   open public jobs (pay_text, pay_basis, pay_per, currency)
  GET  /{entity_id}/jobs/{code}?lang      one job + questions + JSON-LD
  GET  /{entity_id}/sitemap.xml           POST /{entity_id}/otp {phone, lang?, name?}
  POST /{entity_id}/otp/check {phone, code, lang?} -> {ok: true, otp_required}: the code is right and stays usable
       once for /apply; else the same errors as /apply (422 [{loc: [body, code], msg}] with tries left, 409 no
       code yet, 410 expired, 429 locked + Retry-After). A wrong code here counts towards the lock.
  POST /{entity_id}/apply (multipart)     sends the status link by WhatsApp / SMS once per new application
  POST /{entity_id}/chat {token?, message, lang?, option?}   POST /chat/upload (token + resume)
  GET  /chat/history?token&after          {messages[{id, author, text, at, options, jobs}], state}; after = the
       last message id seen (polling); candidate, Meera and HR messages only (never notes or system lines)
  GET  /link/{token}?lang   POST /link/{token}/keep   POST /link/{token}/erase
  Language of texts and errors: ?lang= (or the form's language / body lang), else Accept-Language, else en.
  Field errors keep the shape 422 [{loc, msg, type}]; a refused link also sends X-Reason (invalid / expired / erased).

  HR /api/recruit/conversations:
  GET  /?q&needs_hr&visitors   threads; visitors=true adds chats with no applicant active in the last 24 h
  GET  /count                  {needs_hr, unread} for the tab's badge (polled)
  GET  /{applicant_id}   POST /{applicant_id}/send|note|takeover|handback
  GET  /sessions/{id}   POST /sessions/{id}/send|note|takeover|handback   (chats with no applicant yet)
"""
from datetime import datetime, timedelta
from typing import Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import require_admin
from app.core.rate_limit import client_ip, limiter
from app.models.employee import Employee
from app.models.recruit import OPEN_STAGES, Applicant, Application, MeeraSession, RecruitMessage
from app.services import careers as svc
from app.services import meera
from app.services import recruit_core as rc
from app.services.audit_service import log_action
from app.services.recruit_texts import t

router = APIRouter(prefix="/recruit/conversations", tags=["Hiring conversations"])
public = APIRouter(prefix="/public/careers", tags=["Careers (public)"])


class PhoneIn(BaseModel):
    phone: str = Field(..., min_length=5, max_length=25)
    lang: Optional[str] = Field(None, max_length=5)
    name: Optional[str] = Field(None, max_length=120)


class CodeIn(BaseModel):
    phone: str = Field(..., min_length=5, max_length=25)
    code: str = Field("", max_length=10)
    lang: Optional[str] = Field(None, max_length=5)


class ChatIn(BaseModel):
    token: Optional[str] = Field(None, max_length=100)
    message: Optional[str] = Field("", max_length=1000)
    lang: Optional[str] = Field(None, max_length=5)
    option: Optional[str] = Field(None, max_length=60)


class TextIn(BaseModel):
    text: str = Field(..., min_length=1, max_length=4000)
    application_id: Optional[int] = None

    @field_validator("text")
    @classmethod
    def _not_blank(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("Write a message")
        return v


class TakeIn(BaseModel):
    application_id: Optional[int] = None


def _lang(request: Request, *given: Optional[str], default: str = "en") -> str:
    """The candidate's language: what they gave, else ?lang=, else Accept-Language, else default."""
    return svc.pick_lang(*given, request.query_params.get("lang"), accept=request.headers.get("accept-language"),
                         default=default)


# ─────────────────────────────────────────────── public: chat and links (before /{entity_id}/…)

@public.post("/chat/upload")
@limiter.limit("10/minute")
async def chat_upload(request: Request, token: str = Form(..., max_length=100), file: UploadFile = File(...),
                      lang: Optional[str] = Form(None, max_length=5), db: Session = Depends(get_db)):
    data = await file.read(svc.RESUME_MAX + 1)
    return meera.upload(db, token, file.filename or "resume", data, lang=_lang(request, lang))


@public.get("/chat/history")
@limiter.limit("60/minute")
def chat_history(request: Request, token: str = Query(..., max_length=100), after: Optional[int] = Query(None, ge=0),
                 db: Session = Depends(get_db)):
    return meera.history(db, token, after=after, lang=_lang(request))


@public.get("/link/{token}")
@limiter.limit("30/minute")
def link_status(token: str, request: Request, lang: Optional[str] = Query(None, max_length=5),
                db: Session = Depends(get_db)):
    return svc.link_view(db, token, lang if lang in svc.LANGS else None, request.headers.get("accept-language"))


@public.post("/link/{token}/keep")
@limiter.limit("10/minute")
def link_keep(token: str, request: Request, db: Session = Depends(get_db)):
    return svc.link_keep(db, token, _lang(request))


@public.post("/link/{token}/erase")
@limiter.limit("10/minute")
def link_erase(token: str, request: Request, db: Session = Depends(get_db)):
    lang = request.query_params.get("lang")
    return svc.link_erase(db, token, lang if lang in svc.LANGS else None)


# ─────────────────────────────────────────────── public: the careers page

@public.get("/{entity_id:int}")
@limiter.limit("60/minute")
def careers_home(entity_id: int, request: Request, db: Session = Depends(get_db)):
    return svc.careers_home(db, svc.entity_or_404(db, entity_id, _lang(request)))


@public.get("/{entity_id:int}/logo")
@limiter.limit("60/minute")
def logo(entity_id: int, request: Request, db: Session = Depends(get_db)):
    found = svc.logo_bytes(svc.entity_or_404(db, entity_id, _lang(request)))
    if found is None:
        raise HTTPException(404, "No logo")
    return Response(found[0], media_type=found[1], headers={"Cache-Control": "public, max-age=3600",
                                                            "X-Content-Type-Options": "nosniff"})


@public.get("/{entity_id:int}/jobs")
@limiter.limit("60/minute")
def jobs(entity_id: int, request: Request, q: Optional[str] = Query(None, max_length=100),
         location_id: Optional[int] = None, lang: Optional[str] = Query(None, max_length=5),
         db: Session = Depends(get_db)):
    lang = _lang(request, lang)
    svc.entity_or_404(db, entity_id, lang)
    return [svc.job_view(db, v, lang) for v in svc.open_vacancies(db, entity_id, q, location_id)]


@public.get("/{entity_id:int}/jobs/{code}")
@limiter.limit("60/minute")
def job(entity_id: int, code: str, request: Request, lang: Optional[str] = Query(None, max_length=5),
        db: Session = Depends(get_db)):
    lang = _lang(request, lang)
    svc.entity_or_404(db, entity_id, lang)
    return svc.job_view(db, svc.live_vacancy(db, entity_id, code[:20], lang), lang, full=True)


@public.get("/{entity_id:int}/sitemap.xml")
@limiter.limit("30/minute")
def sitemap(entity_id: int, request: Request, db: Session = Depends(get_db)):
    svc.entity_or_404(db, entity_id)
    return Response(svc.sitemap_xml(db, entity_id), media_type="application/xml")


@public.post("/{entity_id:int}/otp")
@limiter.limit("5/minute")
def otp(entity_id: int, payload: PhoneIn, request: Request, db: Session = Depends(get_db)):
    lang = _lang(request, payload.lang)
    svc.entity_or_404(db, entity_id, lang)
    return svc.send_otp(db, entity_id, payload.phone, lang, payload.name or "")


@public.post("/{entity_id:int}/otp/check")
@limiter.limit("10/minute")
def otp_check(entity_id: int, payload: CodeIn, request: Request, db: Session = Depends(get_db)):
    lang = _lang(request, payload.lang)
    svc.entity_or_404(db, entity_id, lang)
    return svc.check_otp(db, entity_id, payload.phone, payload.code, lang)


@public.post("/{entity_id:int}/apply", status_code=201)
@limiter.limit("10/minute")
async def apply(entity_id: int, request: Request, name: str = Form("", max_length=200),
                phone: str = Form("", max_length=25), code: Optional[str] = Form(None, max_length=10),
                email: Optional[str] = Form(None, max_length=120), vacancy: str = Form(..., max_length=20),
                answers: Optional[str] = Form(None, max_length=20000), consent: bool = Form(False),
                pool_consent: bool = Form(False), language: Optional[str] = Form(None, max_length=5),
                src: Optional[str] = Form(None, max_length=150), expected_pay: Optional[float] = Form(None, ge=0, le=1_000_000_000),
                resume: Optional[UploadFile] = File(None), db: Session = Depends(get_db)):
    lang = _lang(request, language)
    svc.entity_or_404(db, entity_id, lang)
    file = None
    if resume is not None and resume.filename:
        file = (resume.filename, await resume.read(svc.RESUME_MAX + 1))
    out = svc.apply_form(db, entity_id, name=name, phone=phone, code=code, email=email or None, vacancy_code=vacancy,
                         answers=svc.parse_answers(answers, lang), consent=consent, pool_consent=pool_consent,
                         language=lang, src=src, expected_pay=expected_pay, resume=file)
    log_action(db, "careers_apply", None, {"vacancy": out["code"], "new": out["new"], "outcome": out["outcome"]},
               request=request, resource_type="application")
    return out


@public.post("/{entity_id:int}/chat")
@limiter.limit("30/minute")
def chat(entity_id: int, payload: ChatIn, request: Request, db: Session = Depends(get_db)):
    lang = payload.lang if payload.lang in svc.LANGS else None
    return meera.chat(db, entity_id, payload.token, payload.message, lang or _lang(request), payload.option,
                      ip=client_ip(request))


# ─────────────────────────────────────────────── HR: conversations

def _applicant(db: Session, aid: int) -> Applicant:
    a = db.query(Applicant).filter(Applicant.id == aid).first()          # org-scoped
    if a is None:
        raise HTTPException(404, "Applicant not found")
    return a


def _msg(m: RecruitMessage, names: dict) -> dict:
    return {"id": m.id, "author": m.author, "channel": m.channel, "text": m.body, "note": m.channel == "note",
            "hr_id": m.hr_id, "hr_name": names.get(m.hr_id), "application_id": m.application_id,
            "session_id": m.session_id, "meta": m.meta, "read_at": m.read_at.isoformat() if m.read_at else None,
            "at": m.created_at.isoformat() + "Z"}


def _names(db: Session, ids) -> dict:
    ids = {i for i in ids if i}
    return {e.id: e.name for e in db.query(Employee).filter(Employee.id.in_(ids))} if ids else {}


VISITOR_HOURS = 24


def _visitor_sessions(db: Session, live: bool = False) -> list[MeeraSession]:
    """Chats with no applicant yet: handed to HR (or a question for HR), plus, with live, any active in 24 h."""
    rows = (db.query(MeeraSession).filter(MeeraSession.applicant_id.is_(None), MeeraSession.channel != "otp",
                                          MeeraSession.last_at >= datetime.utcnow() - timedelta(days=30))
            .order_by(MeeraSession.last_at.desc()).limit(500).all())
    since = datetime.utcnow() - timedelta(hours=VISITOR_HOURS)
    return [s for s in rows if (s.state or {}).get("hr") or (s.state or {}).get("hr_question")
            or (live and s.last_at >= since)]


@router.get("/count")
def count(db: Session = Depends(get_db), _: Employee = Depends(require_admin)):
    """Threads waiting for HR and candidate messages HR hasn't opened (applicants + handed-over visitors)."""
    need = (db.query(func.count(func.distinct(Application.applicant_id)))
            .filter(Application.screening == "needs_hr", Application.stage.in_(OPEN_STAGES)).scalar() or 0)
    unread = (db.query(func.count(RecruitMessage.id))
              .filter(RecruitMessage.applicant_id.isnot(None), RecruitMessage.author == "candidate",
                      RecruitMessage.read_at.is_(None)).scalar() or 0)
    waiting = [s.id for s in _visitor_sessions(db)]
    if waiting:
        need += len(waiting)
        unread += (db.query(func.count(RecruitMessage.id))
                   .filter(RecruitMessage.session_id.in_(waiting), RecruitMessage.applicant_id.is_(None),
                           RecruitMessage.author == "candidate", RecruitMessage.read_at.is_(None)).scalar() or 0)
    return {"needs_hr": need, "unread": unread}


@router.get("")
def threads(q: Optional[str] = Query(None, max_length=60), needs_hr: Optional[bool] = None,
            visitors: bool = False, limit: int = Query(100, ge=1, le=500), db: Session = Depends(get_db),
            _: Employee = Depends(require_admin)):
    last = (db.query(RecruitMessage.applicant_id, func.max(RecruitMessage.id).label("mid"))
            .filter(RecruitMessage.applicant_id.isnot(None)).group_by(RecruitMessage.applicant_id).subquery())
    rows = (db.query(Applicant, RecruitMessage).join(last, last.c.applicant_id == Applicant.id)
            .join(RecruitMessage, RecruitMessage.id == last.c.mid).filter(Applicant.erased_at.is_(None)))
    if q:
        like = f"%{q.strip()}%"
        rows = rows.filter(Applicant.name.ilike(like) | Applicant.phone.ilike(like) | Applicant.email.ilike(like))
    out = []
    for a, m in rows.order_by(RecruitMessage.id.desc()).limit(limit * 2 if needs_hr is not None else limit):
        apps = [x for x in a.applications if x.stage in OPEN_STAGES]
        unread = (db.query(func.count(RecruitMessage.id)).filter(
            RecruitMessage.applicant_id == a.id, RecruitMessage.author == "candidate",
            RecruitMessage.read_at.is_(None)).scalar())
        need = any(x.screening == "needs_hr" for x in apps)
        if needs_hr is not None and need != needs_hr:
            continue
        out.append({"applicant_id": a.id, "session_id": None, "name": a.name, "language": a.language,
                    "last": {"author": m.author, "text": m.body[:200], "channel": m.channel,
                             "at": m.created_at.isoformat() + "Z"},
                    "unread": unread, "needs_hr": need,
                    "hr_reasons": sorted({x.hr_reason for x in apps if x.screening == "needs_hr" and x.hr_reason}),
                    "meera_active": all(x.meera_active for x in apps) if apps else True,
                    "applications": [{"id": x.id, "code": x.vacancy.code, "title": x.vacancy.title, "stage": x.stage}
                                     for x in apps]})
    for s in _visitor_sessions(db, live=visitors):
        st = s.state or {}
        waiting = bool(st.get("hr") or st.get("hr_question"))
        if needs_hr is not None and waiting != needs_hr:
            continue
        if q and q.strip().lower() not in " ".join(str(x) for x in (st.get("name"), s.phone, st.get("phone")) if x).lower():
            continue
        m = (db.query(RecruitMessage).filter(RecruitMessage.session_id == s.id)
             .order_by(RecruitMessage.id.desc()).first())
        out.append({"applicant_id": None, "session_id": s.id, "name": st.get("name") or "Visitor",
                    "language": s.language, "channel": s.channel,
                    "last": {"author": m.author, "text": m.body[:200], "channel": m.channel,
                             "at": m.created_at.isoformat() + "Z"} if m else None,
                    "unread": (db.query(func.count(RecruitMessage.id)).filter(
                        RecruitMessage.session_id == s.id, RecruitMessage.author == "candidate",
                        RecruitMessage.read_at.is_(None)).scalar()),
                    "needs_hr": waiting, "visitor": True,
                    "hr_reasons": (["asked_person" if st.get("hr") else "question"]) if waiting else [],
                    "meera_active": not st.get("hr"), "applications": []})
    out.sort(key=lambda x: (x["last"] or {}).get("at") or "", reverse=True)
    return out[:limit]


def _sessions_of(db: Session, a: Applicant) -> list[MeeraSession]:
    return db.query(MeeraSession).filter(MeeraSession.applicant_id == a.id).all()


@router.get("/sessions/{sid}")
def session_thread(sid: int, db: Session = Depends(get_db), _: Employee = Depends(require_admin)):
    s = _session(db, sid)
    msgs = db.query(RecruitMessage).filter(RecruitMessage.session_id == s.id).order_by(RecruitMessage.id).all()
    for m in msgs:
        if m.author == "candidate" and m.read_at is None:
            m.read_at = datetime.utcnow()
    db.commit()
    names = _names(db, [m.hr_id for m in msgs])
    st = s.state or {}
    return {"session_id": s.id, "channel": s.channel, "language": s.language, "name": st.get("name"),
            "phone": s.phone if s.channel == "whatsapp" else st.get("phone"), "handover": bool(st.get("hr")),
            "messages": [_msg(m, names) for m in msgs]}


def _session(db: Session, sid: int) -> MeeraSession:
    s = db.query(MeeraSession).filter(MeeraSession.id == sid, MeeraSession.channel != "otp").first()
    if s is None:
        raise HTTPException(404, "Chat not found")
    return s


@router.post("/sessions/{sid}/send")
def session_send(sid: int, payload: TextIn, request: Request, db: Session = Depends(get_db),
                 current_user: Employee = Depends(require_admin)):
    s = _session(db, sid)
    if s.channel == "whatsapp" and s.phone:
        from app.services import messaging
        messaging.notify_phone(db, s.phone, rc.country_of(db, s.entity_id), "hr_message", lang=s.language,
                               name=((s.state or {}).get("name") or "").split(" ")[0], message=payload.text)
    m = rc.add_message(db, None, payload.text, "hr", channel=s.channel, session=s, hr_id=current_user.id)
    db.commit()
    log_action(db, "recruit_message_sent", current_user.id, {"session_id": s.id}, request=request,
               resource_type="meera_session", resource_id=s.id)
    return _msg(m, {current_user.id: current_user.name})


@router.post("/sessions/{sid}/note")
def session_note(sid: int, payload: TextIn, request: Request, db: Session = Depends(get_db),
                 current_user: Employee = Depends(require_admin)):
    s = _session(db, sid)
    m = rc.add_message(db, None, payload.text.strip(), "hr", channel="note", session=s, hr_id=current_user.id)
    db.commit()
    log_action(db, "recruit_note_added", current_user.id, {"session_id": s.id, "message_id": m.id}, request=request,
               resource_type="meera_session", resource_id=s.id)
    return _msg(m, {current_user.id: current_user.name})


@router.post("/sessions/{sid}/takeover")
def session_takeover(sid: int, request: Request, db: Session = Depends(get_db),
                     current_user: Employee = Depends(require_admin)):
    s = _session(db, sid)
    s.state = {**(s.state or {}), "hr": True, "step": None}
    text = t(s.language, "hr_took_over")
    if s.channel == "whatsapp" and s.phone:
        from app.services import messaging
        messaging.notify_phone(db, s.phone, rc.country_of(db, s.entity_id), "hr_message", lang=s.language,
                               name=((s.state or {}).get("name") or "").split(" ")[0], message=text)
    m = rc.add_message(db, None, text, "hr", channel=s.channel, session=s, hr_id=current_user.id)
    db.commit()
    log_action(db, "recruit_takeover", current_user.id, {"session_id": s.id}, request=request,
               resource_type="meera_session", resource_id=s.id)
    return {"ok": True, "meera_active": False, "message": _msg(m, {current_user.id: current_user.name})}


@router.post("/sessions/{sid}/handback")
def session_handback(sid: int, request: Request, db: Session = Depends(get_db),
                     current_user: Employee = Depends(require_admin)):
    s = _session(db, sid)
    s.state = {k: v for k, v in (s.state or {}).items() if k not in ("hr", "hr_question")}
    rc.add_message(db, None, t(s.language, "hr_handed_back"), "meera", channel=s.channel, session=s)
    db.commit()
    log_action(db, "recruit_handback", current_user.id, {"session_id": s.id}, request=request,
               resource_type="meera_session", resource_id=s.id)
    return {"ok": True}


@router.get("/{applicant_id}")
def thread(applicant_id: int, db: Session = Depends(get_db), _: Employee = Depends(require_admin)):
    a = _applicant(db, applicant_id)
    msgs = (db.query(RecruitMessage).filter(RecruitMessage.applicant_id == a.id)
            .order_by(RecruitMessage.id).limit(2000).all())
    now = datetime.utcnow()
    for m in msgs:
        if m.author == "candidate" and m.read_at is None:
            m.read_at = now
    db.commit()
    names = _names(db, [m.hr_id for m in msgs])
    return {"applicant": {"id": a.id, "name": a.name, "phone": a.phone, "email": a.email, "language": a.language,
                          "source": a.source, "pool_consent": a.pool_consent,
                          "phone_verified": bool(a.phone_verified_at)},
            "applications": [{"id": x.id, "vacancy_id": x.vacancy_id, "code": x.vacancy.code,
                              "title": x.vacancy.title, "stage": x.stage, "screening": x.screening,
                              "hr_reason": x.hr_reason, "meera_active": x.meera_active, "score": x.score,
                              "summary": x.summary, "answers": x.answers, "expected_pay": x.expected_pay,
                              "owner_id": x.owner_id}
                             for x in sorted(a.applications, key=lambda x: x.id, reverse=True)],
            "sessions": [{"id": s.id, "channel": s.channel, "last_at": s.last_at.isoformat() + "Z"}
                         for s in _sessions_of(db, a)],
            "messages": [_msg(m, names) for m in msgs]}


def _app_of(db: Session, a: Applicant, application_id: Optional[int]) -> Optional[Application]:
    if application_id is None:
        return None
    app = next((x for x in a.applications if x.id == application_id), None)
    if app is None:
        raise HTTPException(422, [{"loc": ["body", "application_id"], "msg": "Not this applicant's application",
                                   "type": "value_error"}])
    return app


def _channel(db: Session, a: Applicant) -> Optional[str]:
    """Where the candidate talks: a web-only chat gets the reply in the chat, else WhatsApp / SMS."""
    chans = {s.channel for s in _sessions_of(db, a)}
    return "web" if chans == {"web"} or not a.phone else None


@router.post("/{applicant_id}/send")
def send(applicant_id: int, payload: TextIn, request: Request, db: Session = Depends(get_db),
         current_user: Employee = Depends(require_admin)):
    a = _applicant(db, applicant_id)
    if a.erased_at:
        raise HTTPException(409, "This applicant's details were deleted")
    app = _app_of(db, a, payload.application_id)
    m = rc.tell(db, a, payload.text.strip(), application=app, hr_id=current_user.id, author="hr",
                channel=_channel(db, a))
    db.commit()
    log_action(db, "recruit_message_sent", current_user.id, {"applicant_id": a.id}, request=request,
               resource_type="applicant", resource_id=a.id)
    return _msg(m, {current_user.id: current_user.name})


@router.post("/{applicant_id}/note")
def note(applicant_id: int, payload: TextIn, request: Request, db: Session = Depends(get_db),
         current_user: Employee = Depends(require_admin)):
    a = _applicant(db, applicant_id)
    app = _app_of(db, a, payload.application_id)
    m = rc.add_message(db, a, payload.text.strip(), "hr", channel="note", application=app, hr_id=current_user.id)
    db.commit()
    log_action(db, "recruit_note_added", current_user.id, {"applicant_id": a.id, "message_id": m.id},
               request=request, resource_type="applicant", resource_id=a.id)
    return _msg(m, {current_user.id: current_user.name})


@router.post("/{applicant_id}/takeover")
def takeover(applicant_id: int, request: Request, payload: Optional[TakeIn] = None, db: Session = Depends(get_db),
             current_user: Employee = Depends(require_admin)):
    a = _applicant(db, applicant_id)
    app = _app_of(db, a, payload.application_id if payload else None)
    apps = [app] if app else [x for x in a.applications if x.stage in OPEN_STAGES]
    for x in apps:
        x.meera_active = False
        x.owner_id = x.owner_id or current_user.id
    for s in _sessions_of(db, a):
        s.state = {**(s.state or {}), "hr": True, "step": None}
    m = rc.tell(db, a, t(a.language, "hr_took_over"), application=apps[0] if apps else None, hr_id=current_user.id,
                author="hr", channel=_channel(db, a))
    db.commit()
    log_action(db, "recruit_takeover", current_user.id, {"applicant_id": a.id}, request=request,
               resource_type="applicant", resource_id=a.id)
    return {"ok": True, "meera_active": False, "message": _msg(m, {current_user.id: current_user.name})}


@router.post("/{applicant_id}/handback")
def handback(applicant_id: int, request: Request, payload: Optional[TakeIn] = None, db: Session = Depends(get_db),
             current_user: Employee = Depends(require_admin)):
    a = _applicant(db, applicant_id)
    app = _app_of(db, a, payload.application_id if payload else None)
    apps = [app] if app else [x for x in a.applications if x.stage in OPEN_STAGES]
    for x in apps:
        x.meera_active = True
        if x.screening == "needs_hr" and x.hr_reason in ("asked_person", "question"):
            x.hr_reason = None
            rc.evaluate(db, x)
    for s in _sessions_of(db, a):
        s.state = {k: v for k, v in (s.state or {}).items() if k not in ("hr", "hr_question")}
    m = rc.tell(db, a, t(a.language, "hr_handed_back"), application=apps[0] if apps else None, author="meera",
                channel=_channel(db, a))
    db.commit()
    log_action(db, "recruit_handback", current_user.id, {"applicant_id": a.id}, request=request,
               resource_type="applicant", resource_id=a.id)
    return {"ok": True, "meera_active": True, "message": _msg(m, {})}
