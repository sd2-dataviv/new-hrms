"""
§70 (gap analysis phase 4, REC-07/08): the panel, reception and the candidate before an interview, and the panel's
one joint rating sheet.

  notice(db)                       how long ahead a candidate may book (Hiring Settings, was a fixed hour)
  default_reception(db, v)         the site's gate keepers; HR changes them per interview
  send_pack(db, iv, ids)           each (new) panel member: the schedule and a link to the candidate pack; reception:
                                   the schedule only (no resume); on_cancel tells both
  reply(db, user, iv, ...)         a panel member confirms or says they can't come (HR is told)
  ask_candidate(db, iv)            "please confirm you will come" and the application form link
  confirm(db, app) / form_*        the candidate's confirmation and application form (no login, link tokens)
  pack_of(db, iv, user)            what the panel reads; the summary and pay only for HR, the hiring manager, or when
                                   the company lets the panel see pay
  file_for(db, iv, user, fid)      a panel member opens the resume through their own interview (logged)
  sheet_view / save_sheet / sign   the joint rating sheet: total and band, final when every panel member has signed the
                                   same content; any change clears the signatures; on_panel_change keeps it honest
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.models.employee import Employee
from app.models.recruit import Application, ApplicantFile, Interview, PanelSheet
from app.services import recruit_core as rc
from app.services import recruit_texts
from app.services.audit_service import log_action

PACK_DAYS = 30                                    # a panel member opens the pack until this long after the interview
REPLIES = ("yes", "no")

recruit_texts.add({
    "en": {"interview_confirm_ask": "{name}, please confirm you will come to your {round} interview for {job} on "
                                    "{when}: {link} Before the interview, please fill in your application form: {form}"},
    "hi": {"interview_confirm_ask": "{name}, कृपया पुष्टि करें कि आप {job} के {round} इंटरव्यू में {when} को आएँगे: "
                                    "{link} इंटरव्यू से पहले अपना आवेदन फ़ॉर्म भर दें: {form}"},
    "ar": {"interview_confirm_ask": "{name}، يرجى تأكيد حضورك مقابلة {round} لوظيفة {job} في {when}: {link} "
                                    "قبل المقابلة، يرجى تعبئة نموذج الطلب: {form}"},
    "mr": {"interview_confirm_ask": "{name}, {job} साठीच्या {round} मुलाखतीला {when} ला तुम्ही येणार आहात याची खात्री "
                                    "करा: {link} मुलाखतीपूर्वी तुमचा अर्ज फॉर्म भरा: {form}"},
    "ta": {"interview_confirm_ask": "{name}, {job} வேலைக்கான {round} நேர்காணலுக்கு {when} அன்று வருவதை உறுதிசெய்யுங்கள்: "
                                    "{link} நேர்காணலுக்கு முன் உங்கள் விண்ணப்பப் படிவத்தை நிரப்புங்கள்: {form}"},
    "te": {"interview_confirm_ask": "{name}, {job} కోసం {round} ఇంటర్వ్యూకి {when}కి వస్తున్నారని నిర్ధారించండి: {link} "
                                    "ఇంటర్వ్యూకి ముందు మీ దరఖాస్తు ఫారం నింపండి: {form}"},
    "kn": {"interview_confirm_ask": "{name}, {job} ಗಾಗಿ {round} ಸಂದರ್ಶನಕ್ಕೆ {when} ರಂದು ಬರುತ್ತೀರಿ ಎಂದು ದೃಢೀಕರಿಸಿ: {link} "
                                    "ಸಂದರ್ಶನಕ್ಕೆ ಮೊದಲು ನಿಮ್ಮ ಅರ್ಜಿ ನಮೂನೆ ತುಂಬಿ: {form}"},
    "bn": {"interview_confirm_ask": "{name}, {job}-এর {round} ইন্টারভিউতে {when}-এ আসছেন তা নিশ্চিত করুন: {link} "
                                    "ইন্টারভিউয়ের আগে আপনার আবেদন ফর্মটি পূরণ করুন: {form}"},
    "ml": {"interview_confirm_ask": "{name}, {job} ജോലിക്കുള്ള {round} ഇന്റർവ്യൂവിന് {when}-ന് വരുമെന്ന് ഉറപ്പാക്കുക: "
                                    "{link} ഇന്റർവ്യൂവിന് മുമ്പ് നിങ്ങളുടെ അപേക്ഷാ ഫോം പൂരിപ്പിക്കുക: {form}"},
    "ur": {"interview_confirm_ask": "{name}، براہ کرم تصدیق کریں کہ آپ {job} کے {round} انٹرویو کے لیے {when} کو آئیں "
                                    "گے: {link} انٹرویو سے پہلے اپنا درخواست فارم بھر دیں: {form}"},
})


def notice(db: Session) -> timedelta:
    return timedelta(hours=int(rc.settings_of(db)["booking_notice_hours"] or 0))


def _ri():
    from app.services import recruit_interviews
    return recruit_interviews


def default_reception(db: Session, location_id: int | None) -> list[int]:
    if not location_id:
        return []
    return [i for (i,) in db.query(Employee.id).execution_options(skip_scope=True)
            .filter(Employee.gate_location_id == location_id, Employee.is_active == True)  # noqa: E712
            .order_by(Employee.id).limit(10)]


def set_reception(db: Session, iv: Interview, ids: list[int] | None) -> None:
    ids = sorted({int(i) for i in ids or []})
    if ids:
        _ri()._check_people(db, ids)
    iv.reception_ids = ids


def _when(db: Session, iv: Interview) -> tuple[str, str]:
    ri = _ri()
    local = ri.to_local(iv.starts_at, ri.vacancy_tz(db, iv.application.vacancy))
    return ri.label(local), f"{local:%H:%M}"


def send_pack(db: Session, iv: Interview, ids: list[int] | None = None, reception: bool = True) -> None:
    """The panel member gets the schedule and their link; reception the schedule only."""
    from app.services import notification_service
    app = iv.application
    a, v = app.applicant, app.vacancy
    when, hhmm = _when(db, iv)
    where = f" ({iv.place})" if iv.place else ""
    for pid in sorted({int(i) for i in (iv.interviewer_ids if ids is None else ids) or []}):
        notification_service.notify(db, pid, f"Interview: {a.name}, {when} {hhmm}",
                                    f"{iv.round_name} for {v.title} ({v.code}){where}. Confirm you can come; the resume, "
                                    "answers and the rating sheet are on the interview page.", category="hiring",
                                    link=f"/my-interviews/{iv.id}", commit=False)
    if reception:
        for pid in iv.reception_ids or []:
            notification_service.notify(db, pid, f"Interview visitor: {a.name}, {when} {hhmm}",
                                        f"{a.name} comes for the {iv.round_name} interview ({v.title}){where}.",
                                        category="hiring", commit=False)
    db.commit()


def on_cancel(db: Session, iv: Interview) -> None:
    from app.services import notification_service
    when, hhmm = _when(db, iv)
    name = iv.application.applicant.name
    for pid in {*(iv.interviewer_ids or []), *(iv.reception_ids or [])}:
        notification_service.notify(db, int(pid), f"Interview cancelled: {name}, {when} {hhmm}",
                                    f"The {iv.round_name} interview is cancelled.", category="hiring", commit=False)
    db.commit()


def _locked(db: Session, iv: Interview) -> Interview:
    return (db.query(Interview).execution_options(skip_scope=True).filter(Interview.id == iv.id)
            .with_for_update().populate_existing().one())


def reply(db: Session, user: Employee, iv: Interview, answer: str, note: str | None) -> Interview:
    from app.services import notification_service
    if user.id not in [int(i) for i in iv.interviewer_ids or []]:
        raise HTTPException(403, "Only the panel replies")
    if answer not in REPLIES:
        raise HTTPException(422, [{"loc": ["body", "reply"], "msg": "Yes or no", "type": "value_error"}])
    iv = _locked(db, iv)
    if iv.status != "scheduled" or iv.starts_at <= datetime.utcnow():
        raise HTTPException(409, "This interview is over or cancelled")
    note = " ".join((note or "").split())[:300] or None
    iv.panel_replies = {**(iv.panel_replies or {}), str(user.id): {"reply": answer, "note": note,
                                                                    "at": datetime.utcnow().isoformat()}}
    log_action(db, "interview_panel_reply", user.id, {"reply": answer, "note": note}, resource_type="interview",
               resource_id=iv.id)
    db.commit()
    if answer == "no":
        v = iv.application.vacancy
        when, hhmm = _when(db, iv)
        for pid in {v.recruiter_id or v.created_by} - {None, user.id}:
            notification_service.notify(db, pid, f"Panel member can't come: {iv.application.applicant.name}",
                                        f"{user.name} can't make the {iv.round_name} interview on {when} {hhmm}"
                                        + (f": {note}" if note else "."), category="hiring",
                                        link=f"/hiring/interviews/{iv.id}", created_by=user.id)
    return iv


# ─────────────────────────────────────────────── the candidate

def ask_candidate(db: Session, iv: Interview) -> None:
    """After booking: a confirmation request and the application form link (their language)."""
    ri = _ri()
    app = iv.application
    a, v = app.applicant, app.vacancy
    if a.erased_at or not (a.phone or a.email):
        return
    lang = a.language or "en"
    book = rc.public_url(f"/interview/{rc.new_link(db, a, 'book', application=app, days=30)}")
    form = rc.public_url(f"/interview-form/{rc.new_link(db, a, 'form', application=app, days=30)}")
    when, _ = _when(db, iv)
    r = {**next(iter(ri.rounds_of(v)[iv.round_no - 1:iv.round_no]), {}), "name": iv.round_name}
    db.commit()
    rc.tell(db, a, recruit_texts.t(lang, "interview_confirm_ask", name=(a.name or "").split(" ")[0],
                                   round=ri.round_name(r, lang), job=ri.job_title(v, lang), when=when, link=book,
                                   form=form), application=app)
    db.commit()


def form_link(db: Session, app: Application) -> str:
    """A fresh application-form link for the candidate (asked from their booking page)."""
    if app.applicant.erased_at or app.stage in ("selected", "rejected", "withdrawn"):
        raise HTTPException(409, "This application is closed")
    raw = rc.new_link(db, app.applicant, "form", application=app, days=30)
    db.commit()
    return f"/interview-form/{raw}"


def next_interview(db: Session, app: Application) -> Interview | None:
    return (db.query(Interview).execution_options(skip_scope=True)
            .filter(Interview.application_id == app.id, Interview.status == "scheduled",
                    Interview.starts_at > datetime.utcnow()).order_by(Interview.starts_at).first())


def confirm(db: Session, app: Application) -> Interview:
    iv = next_interview(db, app)
    if iv is None:
        raise HTTPException(409, "No interview is booked")
    iv.confirmed_at = datetime.utcnow()
    log_action(db, "interview_confirmed", None, {"application": app.id}, resource_type="interview", resource_id=iv.id)
    db.commit()
    return iv


FORM_LISTS = {"education": ("degree", "institute", "year"), "employers": ("name", "title", "from", "to"),
              "references": ("name", "relation", "phone")}


def _rows(raw, keys: tuple, most: int) -> list[dict]:
    out = []
    for r in (raw or [])[:most]:
        if isinstance(r, dict):
            row = {k: " ".join(str(r.get(k) or "").split())[:120] for k in keys}
            if any(row.values()):
                out.append(row)
    return out


def form_view(app: Application) -> dict:
    a, v = app.applicant, app.vacancy
    f = app.form or {}
    return {"name": a.name, "job": v.title, "code": v.code, "phone": a.phone, "email": a.email, "city": a.city,
            "education": [x for x in a.education or [] if isinstance(x, dict)], "employers": a.employers or [],
            "references": f.get("references") or [], "typed_name": f.get("typed_name"),
            "submitted_at": app.form_submitted_at.isoformat() if app.form_submitted_at else None}


def save_form(db: Session, app: Application, data: dict, ip: str | None = None) -> dict:
    a = app.applicant
    if a.erased_at or app.stage in ("selected", "rejected", "withdrawn"):
        raise HTTPException(409, "This application is closed")
    typed = " ".join(str(data.get("typed_name") or "").split())[:120]
    if not data.get("declaration"):
        raise HTTPException(422, [{"loc": ["body", "declaration"], "msg": "Tick the declaration", "type": "value_error"}])
    if len(typed) < 2:
        raise HTTPException(422, [{"loc": ["body", "typed_name"], "msg": "Type your full name", "type": "value_error"}])
    if data.get("city") is not None:
        a.city = " ".join(str(data["city"]).split())[:100] or None
    if data.get("email"):
        _, email = rc.check_contact(None, str(data["email"]))
        a.email = email or a.email
    a.education = _rows(data.get("education"), FORM_LISTS["education"], 10)
    a.employers = _rows(data.get("employers"), FORM_LISTS["employers"], 15)
    now = datetime.utcnow()
    app.form = {"references": _rows(data.get("references"), FORM_LISTS["references"], 3),
                "declaration_at": now.isoformat(), "typed_name": typed, "ip": (ip or "")[:45] or None}
    app.form_submitted_at, a.last_activity_at = now, now
    log_action(db, "application_form_saved", None, {"application": app.id}, resource_type="application",
               resource_id=app.id)
    db.commit()
    return {"saved_at": now.isoformat()}


# ─────────────────────────────────────────────── the pack

def _sees_pay(db: Session, user: Employee, app: Application) -> bool:
    from app.services.recruit_applicants import is_acting_manager
    return (user.role == "admin" or is_acting_manager(db, user, app.vacancy)
            or bool(rc.settings_of(db)["panel_sees_pay"]))


def job_description(app: Application) -> str | None:
    v = app.vacancy
    jd = v.requisition.job_description if v.requisition is not None else None
    return (jd or v.description or None)


def pack_of(db: Session, iv: Interview, user: Employee) -> dict:
    ri = _ri()
    app = iv.application
    a, v = app.applicant, app.vacancy
    try:
        r = ri.round_of(v, iv.round_no)
    except HTTPException:
        r = {}
    out = {"applicant": {"name": a.name, "city": a.city, "experience_years": a.experience_years,
                         "current_employer": a.current_employer, "skills": a.skills or [],
                         "education": a.education or [], "employers": a.employers or [], "notice_days": a.notice_days},
           "files": [{"id": f.id, "kind": f.kind, "filename": f.filename, "mime": f.mime}
                     for f in a.files if f.kind != "regret"] if not a.erased_at else [],
           "answers": [{"question": (q or {}).get("text") or k, "answer": val} for k, val, q in
                       ((k, val, next((x for x in v.questions or [] if x.get("id") == k), None))
                        for k, val in (app.answers or {}).items())],
           "prescreen": app.prescreen, "form": {k: x for k, x in (app.form or {}).items() if k != "ip"} or None,
           "form_submitted_at": app.form_submitted_at.isoformat() if app.form_submitted_at else None,
           "job_description": job_description(app), "questions": r.get("questions") or [],
           "sheet": r.get("sheet") or "individual", "pay_visible": _sees_pay(db, user, app)}
    if out["pay_visible"]:
        out.update(summary=app.summary, expected_pay=app.expected_pay or a.expected_pay, currency=v.currency)
    return out


def may_open_pack(db: Session, iv: Interview, user: Employee) -> bool:
    from app.services.recruit_applicants import is_acting_manager
    if user.role == "admin" or is_acting_manager(db, user, iv.application.vacancy):
        return True
    on = user.id in [int(i) for i in iv.interviewer_ids or []]
    open_until = iv.starts_at + timedelta(minutes=iv.minutes or 30, days=PACK_DAYS)
    return on and iv.status != "cancelled" and datetime.utcnow() <= open_until


def file_for(db: Session, iv: Interview, user: Employee, file_id: int) -> ApplicantFile:
    if not may_open_pack(db, iv, user):
        raise HTTPException(403, "Only this interview's panel opens its pack")
    a = iv.application.applicant
    f = db.query(ApplicantFile).filter(ApplicantFile.id == file_id, ApplicantFile.applicant_id == a.id).first()
    if f is None or f.kind == "regret" or a.erased_at:
        raise HTTPException(404, "File not found")
    log_action(db, "applicant_file_opened", user.id, {"file": f.id, "via": "interview", "interview": iv.id},
               resource_type="applicant", resource_id=a.id)
    db.commit()
    return f


# ─────────────────────────────────────────────── the joint rating sheet

def is_joint(iv: Interview) -> bool:
    try:
        return _ri().round_of(iv.application.vacancy, iv.round_no).get("sheet") == "joint"
    except HTTPException:
        return False


def sheet_of(db: Session, iv: Interview, lock: bool = False) -> PanelSheet | None:
    q = db.query(PanelSheet).execution_options(skip_scope=True).filter(PanelSheet.interview_id == iv.id)
    return (q.with_for_update().populate_existing() if lock else q).first()


def _content_sha(sh: PanelSheet) -> str:
    return rc.sha(json.dumps({"ratings": sh.ratings or [], "comments": sh.comments or "",
                              "recommendation": sh.recommendation}, sort_keys=True, ensure_ascii=False))


def _band(bands: list[dict], total: int | None) -> str | None:
    if total is None:
        return None
    return next((b["label"] for b in bands if b["min"] <= total <= b["max"]), None)


def _panel(iv: Interview) -> list[int]:
    return sorted({int(i) for i in iv.interviewer_ids or []})


def _new_sheet(db: Session, iv: Interview) -> PanelSheet:
    cfg = rc.rating_sheet(db)
    traits = [dict(t) for t in cfg["traits"]]
    return PanelSheet(interview_id=iv.id, entity_id=iv.entity_id, traits=traits, ratings=[], signatures=[],
                      max_total=5 * len(traits), status="draft", version=1)


def _complete(sh: PanelSheet) -> bool:
    scored = {r["trait"] for r in sh.ratings or [] if r.get("score")}
    return bool(sh.recommendation) and all(t["key"] in scored for t in sh.traits or [])


def sheet_view(db: Session, iv: Interview, user: Employee) -> dict:
    ri = _ri()
    if not is_joint(iv):
        raise HTTPException(409, "This round uses individual scorecards")
    sh = sheet_of(db, iv) or _new_sheet(db, iv)
    panel = _panel(iv)
    names = ri.names_of(db, panel)
    signed = {s["id"] for s in sh.signatures or []}
    started = iv.starts_at is not None and iv.starts_at <= datetime.utcnow()
    return {"interview_id": iv.id, "applicant": iv.application.applicant.name, "round_name": iv.round_name,
            "vacancy": {"id": iv.application.vacancy.id, "code": iv.application.vacancy.code,
                        "title": iv.application.vacancy.title},
            "traits": sh.traits, "ratings": sh.ratings or [], "total": sh.total, "max_total": sh.max_total,
            "band": sh.band, "bands": rc.rating_sheet(db)["bands"], "comments": sh.comments,
            "recommendation": sh.recommendation, "signatures": sh.signatures or [], "status": sh.status,
            "version": sh.version, "panel": [{"id": i, "name": names.get(i), "signed": i in signed} for i in panel],
            "can_edit": (user.id in panel or user.role == "admin") and sh.status != "final" and started
                        and iv.status != "cancelled" and bool(panel),
            "can_sign": user.id in panel and sh.status != "final" and started and iv.status != "cancelled"
                        and user.id not in signed and _complete(sh),
            "started": started}


def _check_open(iv: Interview, sh: PanelSheet | None, version: int | None) -> None:
    if iv.status == "cancelled":
        raise HTTPException(409, "This interview was cancelled")
    if iv.starts_at and iv.starts_at > datetime.utcnow():
        raise HTTPException(409, "The rating sheet opens when the interview starts")
    if not _panel(iv):
        raise HTTPException(409, "Add the panel first")
    if sh is not None and sh.status == "final":
        raise HTTPException(409, "Every panel member has signed: the sheet is final")
    if sh is not None and version is not None and int(version) != sh.version:
        raise AppError(409, "Someone saved this sheet just now: check it and save again.", code="sheet_changed")


def save_sheet(db: Session, iv: Interview, user: Employee, *, ratings: list[dict], comments: str | None,
               recommendation: str | None, version: int | None) -> PanelSheet:
    ri = _ri()
    if not is_joint(iv):
        raise HTTPException(409, "This round uses individual scorecards")
    if user.id not in _panel(iv) and user.role != "admin":
        raise HTTPException(403, "Only the panel (or HR) fills the rating sheet")
    sh = sheet_of(db, iv, lock=True)
    _check_open(iv, sh, version)
    made = sh is None
    if made:
        sh = _new_sheet(db, iv)
        db.add(sh)
    keys = {t["key"] for t in sh.traits}
    clean = []
    for i, r in enumerate(ratings or []):
        key, score = (r or {}).get("trait"), (r or {}).get("score")
        if key not in keys:
            raise HTTPException(422, [{"loc": ["body", "ratings", i, "trait"], "msg": "Not a trait of this sheet",
                                       "type": "value_error"}])
        if score is not None and (not isinstance(score, int) or isinstance(score, bool) or not 1 <= score <= 5):
            raise HTTPException(422, [{"loc": ["body", "ratings", i, "score"], "msg": "1 to 5", "type": "value_error"}])
        clean.append({"trait": key, "score": score, "note": " ".join(str(r.get("note") or "").split())[:500] or None})
    if recommendation is not None and recommendation not in ri.RECOMMENDATIONS:
        raise HTTPException(422, [{"loc": ["body", "recommendation"], "msg": ", ".join(ri.RECOMMENDATIONS),
                                   "type": "value_error"}])
    before = None if made else _content_sha(sh)
    order = {t["key"]: n for n, t in enumerate(sh.traits)}
    sh.ratings = sorted({c["trait"]: c for c in clean}.values(), key=lambda c: order[c["trait"]])
    sh.comments = (comments or "").strip()[:4000] or None
    sh.recommendation = recommendation
    scores = [c["score"] for c in sh.ratings if c["score"]]
    sh.total = sum(scores) if scores else None
    sh.band = _band(rc.rating_sheet(db)["bands"], sh.total) if _complete(sh) else None
    if before is not None and before != _content_sha(sh) and sh.signatures:
        log_action(db, "panel_sheet_unsigned", user.id, {"cleared": [s["id"] for s in sh.signatures]},
                   resource_type="interview", resource_id=iv.id)
        sh.signatures = []
    sh.version = (sh.version or 0) + 1
    sh.updated_by, sh.updated_at = user.id, datetime.utcnow()
    db.flush()
    log_action(db, "panel_sheet_saved", user.id, {"total": sh.total, "band": sh.band}, resource_type="interview",
               resource_id=iv.id)
    db.commit()
    return sh


def sign(db: Session, iv: Interview, user: Employee, version: int | None) -> PanelSheet:
    from app.services import notification_service
    if not is_joint(iv):
        raise HTTPException(409, "This round uses individual scorecards")
    if user.id not in _panel(iv):
        raise HTTPException(403, "Only the panel signs the rating sheet")
    sh = sheet_of(db, iv, lock=True)
    if sh is None:
        raise HTTPException(409, "Rate every trait and choose a recommendation")
    _check_open(iv, sh, version)
    if not _complete(sh):
        raise HTTPException(409, "Rate every trait and choose a recommendation")
    sha = _content_sha(sh)
    if any(s["id"] == user.id and s["sha256"] == sha for s in sh.signatures or []):
        raise HTTPException(409, "You have signed this sheet")
    sh.signatures = [s for s in sh.signatures or [] if s["id"] != user.id] + [
        {"id": user.id, "name": user.name, "at": datetime.utcnow().isoformat(), "sha256": sha}]
    log_action(db, "panel_sheet_signed", user.id, {"sha256": sha}, resource_type="interview", resource_id=iv.id)
    final = set(_panel(iv)) <= {s["id"] for s in sh.signatures if s["sha256"] == sha}
    if final:
        sh.status, sh.finalised_at = "final", datetime.utcnow()
        log_action(db, "panel_sheet_final", user.id, {"total": sh.total, "band": sh.band}, resource_type="interview",
                   resource_id=iv.id)
    sh.version = (sh.version or 0) + 1
    db.commit()
    if final:
        v = iv.application.vacancy
        for pid in {v.recruiter_id or v.created_by} - {None}:
            notification_service.notify(db, pid, f"Rating sheet final: {iv.application.applicant.name}",
                                        f"{iv.round_name}: {sh.total} of {sh.max_total}"
                                        + (f" ({sh.band})" if sh.band else "") + ", signed by the whole panel.",
                                        category="hiring", link=f"/hiring/applications/{iv.application_id}")
    return sh


def on_panel_change(db: Session, iv: Interview, old_ids: list[int], by: int | None = None) -> None:
    """A member removed: their signature and reply go and a final sheet opens again; a member added gets the pack."""
    new, old = set(_panel(iv)), {int(i) for i in old_ids or []}
    if new == old:
        return
    if iv.panel_replies:
        iv.panel_replies = {k: x for k, x in iv.panel_replies.items() if int(k) in new}
    sh = sheet_of(db, iv)
    if sh is not None:
        kept = [s for s in sh.signatures or [] if s["id"] in new]
        sha = _content_sha(sh)
        final = bool(new) and new <= {s["id"] for s in kept if s["sha256"] == sha}
        if len(kept) != len(sh.signatures or []) or (sh.status == "final") != final:
            dropped = len(kept) != len(sh.signatures or [])
            sh.signatures = kept
            sh.status, sh.finalised_at = ("final", sh.finalised_at or datetime.utcnow()) if final else ("draft", None)
            sh.version = (sh.version or 0) + 1
            log_action(db, "panel_sheet_unsigned" if dropped or not final else "panel_sheet_final", by,
                       {"panel_from": sorted(old), "panel_to": sorted(new)}, resource_type="interview",
                       resource_id=iv.id)
    db.commit()
    if new - old and iv.status == "scheduled":
        send_pack(db, iv, sorted(new - old), reception=False)


def sheet_summary(db: Session, iv: Interview) -> dict | None:
    if not is_joint(iv):
        return None
    sh = sheet_of(db, iv)
    if sh is None:
        return {"status": "empty", "total": None, "max_total": None, "band": None, "signed": 0, "panel": len(_panel(iv))}
    return {"status": sh.status, "total": sh.total, "max_total": sh.max_total, "band": sh.band,
            "signed": len({s["id"] for s in sh.signatures or []}), "panel": len(_panel(iv))}
