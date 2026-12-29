"""
Roadmap 29 C: applicants (one person), their files and parsed fields, applications (person x vacancy),
stage moves with the candidate told, and the daily retention run (DPDP / PDPL).

  applicant_view(a)                never the embedding
  list_applicants / check / create / update / add_file / reparse / mark_checked
  application_view / make_application / set_answers / move_and_tell / set_owner
  run_retention(db)                deletion notice (keep / erase link), then erase when due
"""
from __future__ import annotations

import os
import uuid
from datetime import date, datetime, timedelta

from fastapi import HTTPException
from sqlalchemy import String, cast, func, or_
from sqlalchemy.orm import Session

from app.core.langs import LANGS
from app.models.employee import Employee
from app.models.org import LegalEntity
from app.models.recruit import (OPEN_STAGES, Applicant, ApplicantFile, Application, RecruitMessage, Vacancy)
from app.services import org_scope
from app.services import recruit_core as rc
from app.services import recruit_texts
from app.services.audit_service import log_action
from app.services.recruit_vacancies import _names, err, get_or_404, is_hr, iso

MAX_FILE = 10 * 1024 * 1024
ALLOWED = {"pdf": "application/pdf", "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
           "doc": "application/msword", "txt": "text/plain", "jpg": "image/jpeg", "jpeg": "image/jpeg",
           "png": "image/png", "webp": "image/webp"}
FILE_KINDS = ("resume", "certificate", "id", "other", "regret")          # §70: regret, the letter that went
EDITABLE = ("name", "phone", "email", "language", "city", "experience_years", "current_employer", "current_pay",
            "expected_pay", "notice_days", "skills", "education", "employers", "certifications", "languages",
            "tags", "notes", "source", "source_detail", "agency_id", "referrer_id")

recruit_texts.add({
    "en": {"shortlisted_nolink": "Good news, {name}: you are shortlisted for {job}. We will tell you the interview time soon.",
           "pool_invite": "{name}, a job that may suit you: {job}. To apply, open: {link}"},
    "hi": {"shortlisted_nolink": "अच्छी ख़बर, {name}: {job} के लिए आप शॉर्टलिस्ट हुए हैं। इंटरव्यू का समय हम जल्द बताएँगे।",
           "pool_invite": "{name}, आपके लायक एक नौकरी: {job}। आवेदन के लिए खोलें: {link}"},
    "ar": {"shortlisted_nolink": "خبر سار يا {name}: تم اختيارك مبدئياً لوظيفة {job}. سنخبرك بموعد المقابلة قريباً.",
           "pool_invite": "مرحباً {name}، وظيفة قد تناسبك: {job}. للتقديم افتح: {link}"},
    "mr": {
        "shortlisted_nolink": ("चांगली बातमी, {name}: {job} साठी तुम्ही शॉर्टलिस्ट झाला आहात. मुलाखतीची वेळ आम्ही "
                               "लवकरच कळवू."),
        "pool_invite": "{name}, तुम्हाला योग्य ठरू शकेल अशी नोकरी: {job}. अर्ज करण्यासाठी उघडा: {link}",
    },
    "ta": {
        "shortlisted_nolink": ("நல்ல செய்தி, {name}: {job} வேலைக்கான தேர்வுப் பட்டியலில் உள்ளீர்கள். நேர்காணல் "
                               "நேரத்தை விரைவில் சொல்வோம்."),
        "pool_invite": "{name}, உங்களுக்குப் பொருந்தக்கூடிய வேலை: {job}. விண்ணப்பிக்க, திறக்கவும்: {link}",
    },
    "te": {
        "shortlisted_nolink": ("శుభవార్త, {name}: {job} కోసం మీరు షార్ట్‌లిస్ట్ అయ్యారు. ఇంటర్వ్యూ సమయం త్వరలో "
                               "చెబుతాం."),
        "pool_invite": "{name}, మీకు సరిపడే ఒక ఉద్యోగం: {job}. దరఖాస్తు చేయడానికి తెరవండి: {link}",
    },
    "kn": {
        "shortlisted_nolink": ("ಒಳ್ಳೆಯ ಸುದ್ದಿ, {name}: ನೀವು {job} ಗೆ ಶಾರ್ಟ್‌ಲಿಸ್ಟ್ ಆಗಿದ್ದೀರಿ. ಸಂದರ್ಶನದ ಸಮಯವನ್ನು "
                               "ಶೀಘ್ರದಲ್ಲೇ ತಿಳಿಸುತ್ತೇವೆ."),
        "pool_invite": "{name}, ನಿಮಗೆ ಸರಿಹೊಂದಬಹುದಾದ ಉದ್ಯೋಗ: {job}. ಅರ್ಜಿ ಹಾಕಲು ತೆರೆಯಿರಿ: {link}",
    },
    "bn": {
        "shortlisted_nolink": "সুখবর, {name}: {job}-এর জন্য আপনি শর্টলিস্টেড। শীঘ্রই ইন্টারভিউয়ের সময় জানাব।",
        "pool_invite": "{name}, আপনার উপযুক্ত হতে পারে এমন একটা চাকরি: {job}। আবেদন করতে খুলুন: {link}",
    },
    "ml": {
        "shortlisted_nolink": ("സന്തോഷവാർത്ത, {name}: {job} ജോലിക്ക് നിങ്ങളെ ഷോർട്ട്ലിസ്റ്റ് ചെയ്തു. ഇന്റർവ്യൂ "
                               "സമയം ഉടൻ അറിയിക്കാം."),
        "pool_invite": "{name}, നിങ്ങൾക്ക് പറ്റിയ ഒരു ജോലി: {job}. അപേക്ഷിക്കാൻ തുറക്കൂ: {link}",
    },
    "ur": {
        "shortlisted_nolink": ("اچھی خبر، {name}: آپ {job} کے لیے شارٹ لسٹ ہو گئے ہیں۔ ہم جلد آپ کو انٹرویو کا "
                               "وقت بتائیں گے۔"),
        "pool_invite": "{name}، ایک نوکری جو آپ کے لیے ٹھیک ہو سکتی ہے: {job}۔ درخواست کے لیے کھولیں: {link}",
    },
})


# ─────────────────────────────────────────────── access

def acting_manager_ids(db: Session, user: Employee) -> set[int]:
    """§70: this person, and the managers they stand in for today (approval delegation)."""
    from app.services import workflow
    return {user.id, *workflow.delegators_for(db, user)}


def is_acting_manager(db: Session, user: Employee, v: Vacancy) -> bool:
    return v.hiring_manager_id is not None and v.hiring_manager_id in acting_manager_ids(db, user)


def manager_vacancy_ids(db: Session, user: Employee) -> list[int]:
    ids = acting_manager_ids(db, user)
    return [i for (i,) in db.query(Vacancy.id).execution_options(skip_scope=True)
            .filter(Vacancy.hiring_manager_id.in_(ids))]


def ensure_can_see_vacancy(db: Session, user: Employee, v: Vacancy) -> None:
    if not is_hr(user) and not is_acting_manager(db, user, v):
        raise HTTPException(404, "Vacancy not found")


def ensure_can_see_applicant(db: Session, user: Employee, a: Applicant) -> None:
    if is_hr(user):
        return
    mine = manager_vacancy_ids(db, user)
    if not mine or not db.query(Application.id).filter(Application.applicant_id == a.id,
                                                       Application.vacancy_id.in_(mine)).first():
        raise HTTPException(404, "Applicant not found")


# ─────────────────────────────────────────────── applicants

def file_view(f: ApplicantFile) -> dict:
    return {"id": f.id, "kind": f.kind, "filename": f.filename, "mime": f.mime, "size": f.size,
            "uploaded_at": iso(f.uploaded_at)}


def applicant_view(db: Session, a: Applicant, full: bool = True, hr: bool = True,
                   vacancy_ids: list[int] | None = None) -> dict:
    out = {"id": a.id, "entity_id": a.entity_id, "name": a.name, "phone": a.phone, "email": a.email,
           "language": a.language, "city": a.city, "experience_years": a.experience_years,
           "current_employer": a.current_employer, "skills": a.skills or [], "source": a.source,
           "pool_consent": a.pool_consent, "parse_status": a.parse_status, "last_activity_at": iso(a.last_activity_at),
           "erased": a.erased_at is not None, "former_employee_id": a.former_employee_id, "tags": a.tags or []}
    if hr and getattr(a, "internal_employee_id", None):            # §77: an employee who applied themselves
        from app.services import internal_applications
        out["internal"] = internal_applications.internal_view(db, a)
    if not full:
        return out
    apps = (db.query(Application, Vacancy).join(Vacancy, Vacancy.id == Application.vacancy_id)
            .filter(Application.applicant_id == a.id).order_by(Application.id.desc()).all())
    if vacancy_ids is not None:
        apps = [(app, v) for app, v in apps if v.id in vacancy_ids]
    out.update({"current_pay": a.current_pay, "expected_pay": a.expected_pay, "notice_days": a.notice_days,
                "education": a.education or [], "employers": a.employers or [], "certifications": a.certifications or [],
                "languages": a.languages or [], "resume_text": a.resume_text, "parsed": a.parsed,
                "parse_confidence": a.parse_confidence, "source_detail": a.source_detail, "agency_id": a.agency_id,
                "referrer_id": a.referrer_id, "phone_verified_at": iso(a.phone_verified_at),
                "consent_at": iso(a.consent_at), "consent_version": a.consent_version,
                "pool_consent_at": iso(a.pool_consent_at),
                "delete_after": a.delete_after.isoformat() if a.delete_after else None,
                "deletion_notice_at": iso(a.deletion_notice_at), "erased_at": iso(a.erased_at),
                "notes": a.notes if hr else None, "created_at": iso(a.created_at), "updated_at": iso(a.updated_at),
                "files": [file_view(f) for f in sorted(a.files, key=lambda f: f.id, reverse=True)],
                "applications": [{"id": app.id, "vacancy_id": v.id, "vacancy_code": v.code, "vacancy_title": v.title,
                                  "stage": app.stage, "score": app.score, "screening": app.screening,
                                  "hr_reason": app.hr_reason, "applied_at": iso(app.applied_at), **p4_fields(db, app)}
                                 for app, v in apps]})
    return out


def p4_fields(db: Session, app: Application) -> dict:
    """§70: the pre-screen, the manager's shortlist, the coded reason, the regret letter, the form, the rank."""
    from app.models.recruit import ShortlistRequest
    r = (db.query(ShortlistRequest).execution_options(skip_scope=True).filter(ShortlistRequest.application_id == app.id)
         .order_by(ShortlistRequest.id.desc()).first())
    names = _names(db, [r.manager_id, r.decided_by]) if r is not None else {}
    return {"prescreen": app.prescreen, "reason_code": app.reason_code, "regret_sent_at": iso(app.regret_sent_at),
            "regret_due_at": iso(app.regret_due_at), "form_submitted_at": iso(app.form_submitted_at),
            "reserve_rank": app.reserve_rank, "selection_call": app.selection_call,
            "shortlist": ({"id": r.id, "manager_name": names.get(r.manager_id), "due_on": r.due_on.isoformat(),
                           "decision": r.decision, "decided_by_name": names.get(r.decided_by),
                           "decided_at": iso(r.decided_at), "reason_code": r.reason_code,
                           "open": r.decision is None and app.stage == "hr_review",
                           "overdue": r.decision is None and app.stage == "hr_review" and date.today() > r.due_on}
                          if r is not None else None)}


def record_selection_call(db: Session, user: Employee, app: Application, called_on: date, called_by: int,
                          feedback: str) -> Application:
    """§80 D5: HR's call to the selected applicant before the offer: the day, who called, the feedback given."""
    if app.stage != "selected":
        raise HTTPException(409, "Record the call once the applicant is selected")
    if called_on > date.today():
        raise err("called_on", "Not a day in the future")
    caller = db.query(Employee).execution_options(skip_scope=True).filter(Employee.id == called_by).first()
    if caller is None or not caller.is_active:
        raise err("called_by", "Choose who called")
    text = " ".join((feedback or "").split())[:1000]
    if len(text) < 3:
        raise err("feedback", "Say what feedback was given")
    before = app.selection_call
    app.selection_call = {"on": called_on.isoformat(), "by": caller.id, "by_name": caller.name, "feedback": text,
                          "recorded_by": user.id, "recorded_by_name": user.name, "at": iso(datetime.utcnow())}
    log_action(db, "selection_call_recorded", user.id, {"on": called_on.isoformat(), "by": caller.id,
                                                         "changed": before is not None},
               resource_type="application", resource_id=app.id)
    db.commit()
    return app


def list_applicants(db: Session, user: Employee, q: str | None = None, stage: str | None = None,
                    vacancy_id: int | None = None, source: str | None = None, pool: bool | None = None,
                    limit: int = 200, offset: int = 0) -> dict:
    query = db.query(Applicant).filter(Applicant.erased_at.is_(None))
    if not is_hr(user):
        mine = manager_vacancy_ids(db, user)
        query = query.filter(Applicant.id.in_(db.query(Application.applicant_id)
                                              .filter(Application.vacancy_id.in_(mine or [-1]))))
    if stage or vacancy_id:
        sub = db.query(Application.applicant_id)
        if stage:
            sub = sub.filter(Application.stage == stage)
        if vacancy_id:
            sub = sub.filter(Application.vacancy_id == vacancy_id)
        query = query.filter(Applicant.id.in_(sub))
    if source:
        query = query.filter(Applicant.source == source)
    if pool is not None:
        query = query.filter(Applicant.pool_consent == bool(pool))
    if q and q.strip():
        like = f"%{q.strip().lower()}%"
        digits = rc.digits(q)
        conds = [func.lower(Applicant.name).like(like), func.lower(Applicant.email).like(like),
                 func.lower(Applicant.city).like(like), func.lower(cast(Applicant.skills, String)).like(like)]
        if len(digits) >= 4:
            conds.append(Applicant.phone.like(f"%{digits}%"))
        query = query.filter(or_(*conds))
    total = query.count()
    rows = query.order_by(Applicant.last_activity_at.desc()).offset(min(1_000_000, max(0, offset))).limit(min(500, max(1, limit))).all()
    return {"total": total, "items": [applicant_view(db, a, full=False) for a in rows]}


def check(db: Session, phone: str | None, email: str | None) -> dict:
    from app.services.candidates import duplicates
    found = []
    for (eid,) in db.query(LegalEntity.id):
        a = rc.find_applicant(db, eid, phone, email)
        if a is not None:
            found.append(applicant_view(db, a, full=False))
    d = duplicates(db, phone, email)
    return {"applicants": found, "applicant": found[0] if found else None, "candidates": d["candidates"],
            "employees": d["employees"], "former": d["former"]}


def _entity_for_new(db: Session, data: dict) -> int:
    if data.get("vacancy_id"):
        v = get_or_404(db, Vacancy, data["vacancy_id"], "Vacancy")
        return v.entity_id
    if data.get("entity_id"):
        return org_scope.ensure_entity(db, data["entity_id"])
    eid = org_scope.ensure_entity(db, None)
    if eid:
        return eid
    ent = org_scope.default_entity(db) or db.query(LegalEntity).first()
    if ent is None:
        raise err("entity_id", "Add a company first")
    return ent.id


def _phone(db: Session, entity_id: int, phone: str | None) -> str | None:
    if not phone:
        return None
    from app.services.messaging import e164
    return e164(phone, rc.country_of(db, entity_id)) or phone.strip()


def create(db: Session, user: Employee, data: dict) -> dict:
    eid = _entity_for_new(db, data)
    profile = {k: data[k] for k in rc.PROFILE_FIELDS if data.get(k) not in (None, "", [])}
    a, made = rc.upsert_applicant(db, eid, name=data.get("name") or "", phone=_phone(db, eid, data.get("phone")),
                                  email=data.get("email"), language=data.get("language") or "en",
                                  source=data.get("source") or "walk_in", source_detail=data.get("source_detail"),
                                  consent=bool(data.get("consent")), pool_consent=data.get("pool_consent"),
                                  agency_id=data.get("agency_id"), referrer_id=data.get("referrer_id"), by=user.id,
                                  **profile)
    if data.get("tags") is not None:
        a.tags = [str(t)[:40] for t in data["tags"]][:20]
    if data.get("notes"):
        a.notes = (a.notes + "\n" if a.notes and not made else "") + str(data["notes"])[:4000]
    app = None
    if data.get("vacancy_id"):
        v = get_or_404(db, Vacancy, data["vacancy_id"], "Vacancy")
        if v.status in ("closed", "filled"):
            raise HTTPException(409, "This job is closed")
        answers = _clean_answers(v, data.get("answers") or {})
        app, _ = rc.apply(db, a, v, source=a.source, answers=answers or None, by=user.id)
        rc.evaluate(db, app)
    log_action(db, "applicant_added" if made else "applicant_merged", user.id, {"source": a.source},
               resource_type="applicant", resource_id=a.id)
    db.commit()
    return {"applicant": applicant_view(db, a), "merged": not made, "application_id": app.id if app else None}


def update(db: Session, user: Employee, a: Applicant, data: dict) -> Applicant:
    if a.erased_at:
        raise HTTPException(409, "This applicant's data was deleted")
    if "phone" in data or "email" in data:
        phone = _phone(db, a.entity_id, data.get("phone", a.phone)) if data.get("phone", a.phone) else None
        email = (data.get("email", a.email) or "").strip().lower() or None
        if not phone and not email:
            raise err("phone", "A phone number or an e-mail, please")
        other = rc.find_applicant(db, a.entity_id, phone if "phone" in data else None, email if "email" in data else None)
        if other is not None and other.id != a.id:
            raise HTTPException(409, f"Another applicant has this phone or e-mail ({other.name}, #{other.id})")
        data = {**data, "phone": phone, "email": email}
    if "language" in data and data["language"] not in LANGS:
        raise err("language", "Language: en, hi or ar")
    for k in EDITABLE:
        if k in data:
            setattr(a, k, data[k])
    if "pool_consent" in data and data["pool_consent"] is not None and bool(data["pool_consent"]) != a.pool_consent:
        a.pool_consent, a.pool_consent_at = bool(data["pool_consent"]), datetime.utcnow()
    a.last_activity_at = datetime.utcnow()
    rc.set_retention(db, a)
    log_action(db, "applicant_updated", user.id, {"fields": sorted(k for k in data if k in EDITABLE)},
               resource_type="applicant", resource_id=a.id)
    db.commit()
    return a


def add_file(db: Session, user: Employee | None, a: Applicant, filename: str, data: bytes, kind: str = "resume",
             parse_now: bool = True) -> tuple[ApplicantFile, dict | None]:
    """Stored encrypted under FILES_DIR/<applicant id>/; a resume is read at once."""
    from app.services import filestore
    if a.erased_at:
        raise HTTPException(409, "This applicant's data was deleted")
    ext = (filename or "").rsplit(".", 1)[-1].lower() if "." in (filename or "") else ""
    if ext not in ALLOWED:
        raise err("file", "A PDF, Word (.docx / .doc), text, JPG, PNG or WebP file")
    if not data:
        raise err("file", "The file is empty")
    if len(data) > MAX_FILE:
        raise err("file", "Up to 10 MB")
    if kind not in FILE_KINDS:
        raise err("kind", f"Kind: {', '.join(FILE_KINDS)}")
    import hashlib
    path = os.path.join(rc.FILES_DIR, str(a.id), f"{uuid.uuid4().hex}.{ext}")
    filestore.write(path, data)
    f = ApplicantFile(applicant_id=a.id, kind=kind, filename=os.path.basename(filename)[:200], path=path,
                      mime=ALLOWED[ext], size=len(data), sha256=hashlib.sha256(data).hexdigest())
    a.files.append(f)
    db.flush()
    result = None
    if kind == "resume" and parse_now:
        from app.services import resume_parse
        result = resume_parse.parse(db, a, f)
        for app in a.applications:
            if app.stage in OPEN_STAGES:
                rc.evaluate(db, app)
    a.last_activity_at = datetime.utcnow()
    log_action(db, "applicant_file_added", user.id if user else None, {"kind": kind, "size": len(data)},
               resource_type="applicant", resource_id=a.id)
    return f, result


def reparse(db: Session, user: Employee, a: Applicant, file_id: int | None = None) -> dict:
    from app.services import resume_parse
    files = rc.files_of(a)
    f = next((x for x in files if x.id == file_id), None) if file_id else (files[0] if files else None)
    if f is None:
        raise HTTPException(404, "No resume to read")
    was_checked = a.parse_status == "checked"
    result = resume_parse.parse(db, a, f)
    if was_checked:
        result["note"] = "HR had checked the fields: they were kept. The new reading is under 'parsed'."
    log_action(db, "applicant_parsed", user.id, {"status": result["status"]}, resource_type="applicant",
               resource_id=a.id)
    db.commit()
    return result


def mark_checked(db: Session, user: Employee, a: Applicant, fields: dict) -> Applicant:
    from app.services import resume_parse
    if a.erased_at:
        raise HTTPException(409, "This applicant's data was deleted")
    if fields:
        update_fields = {k: v for k, v in fields.items() if k in EDITABLE}
        if update_fields:
            update(db, user, a, update_fields)
    elif a.parse_status == "parsed" and isinstance(a.parsed, dict):
        resume_parse.fill(a, a.parsed.get("fields") or {})
    a.parse_status, a.parse_confidence = "checked", 1.0
    for app in a.applications:
        if app.stage in OPEN_STAGES:
            rc.evaluate(db, app)
    log_action(db, "applicant_checked", user.id, {"fields": sorted(fields or {})}, resource_type="applicant",
               resource_id=a.id)
    db.commit()
    return a


# ─────────────────────────────────────────────── applications

def application_view(db: Session, app: Application, hr: bool = True) -> dict:
    a, v = app.applicant, app.vacancy
    qs = {q.get("id"): q for q in (v.questions or [])}
    answers = [{"id": k, "question": (qs.get(k) or {}).get("text"), "kind": (qs.get(k) or {}).get("kind"),
                "answer": val, "knockout": bool((qs.get(k) or {}).get("knockout"))}
               for k, val in (app.answers or {}).items()]
    msgs = db.query(RecruitMessage).filter(RecruitMessage.application_id == app.id)
    if not hr:
        msgs = msgs.filter(RecruitMessage.channel != "note")
    names = _names(db, [app.owner_id])
    return {"id": app.id, "stage": app.stage, "source": app.source, "score": app.score,
            "score_detail": app.score_detail, "screening": app.screening, "knockout_failed": app.knockout_failed,
            "hr_reason": app.hr_reason, "summary": app.summary, "expected_pay": app.expected_pay,
            "pay_decision": rc.pay_decision(v, app.expected_pay or a.expected_pay),
            "owner_id": app.owner_id, "owner_name": names.get(app.owner_id), "meera_active": app.meera_active,
            "candidate_id": app.candidate_id, "outcome_reason": app.outcome_reason, "told_at": iso(app.told_at),
            "applied_at": iso(app.applied_at), "stage_at": iso(app.stage_at), "answers": answers,
            "raw_answers": app.answers or {},
            "applicant": applicant_view(db, a, full=False), **p4_fields(db, app),
            "vacancy": {"id": v.id, "code": v.code, "title": v.title, "status": v.status, "questions": v.questions or [],
                        "currency": v.currency, "pay_min": v.pay_min, "pay_target": v.pay_target,
                        "pay_max": v.pay_max},
            "messages": [{"id": m.id, "author": m.author, "channel": m.channel, "body": m.body, "hr_id": m.hr_id,
                          "created_at": iso(m.created_at), "delivery": (m.meta or {}).get("delivery")}
                         for m in msgs.order_by(RecruitMessage.id.desc()).limit(50)][::-1]}


def _clean_answers(v: Vacancy, answers: dict) -> dict:
    if not isinstance(answers, dict):
        raise err("answers", "Answers: {question id: answer}")
    qs = {q.get("id"): q for q in (v.questions or [])}
    out = {}
    for k, val in answers.items():
        q = qs.get(k)
        if q is None:
            raise err(["answers", k], "No such question in this job")
        if val in (None, ""):
            continue
        kind = q.get("kind")
        if kind == "yes_no":
            if isinstance(val, bool):
                val = "yes" if val else "no"
            val = str(val).strip().lower()
            if val not in ("yes", "no"):
                raise err(["answers", k], "Yes or no")
        elif kind == "number":
            try:
                val = float(val)
            except (TypeError, ValueError):
                raise err(["answers", k], "A number") from None
        elif kind == "choice":
            opts = {str(o).lower(): o for o in (q.get("options") or [])}
            if str(val).strip().lower() not in opts:
                raise err(["answers", k], "One of the options")
            val = opts[str(val).strip().lower()]
        else:
            val = str(val).strip()[:500]
        out[k] = val
    return out


def make_application(db: Session, user: Employee, data: dict) -> tuple[Application, bool]:
    a = get_or_404(db, Applicant, data["applicant_id"], "Applicant")
    v = get_or_404(db, Vacancy, data["vacancy_id"], "Vacancy")
    if a.erased_at:
        raise HTTPException(409, "This applicant's data was deleted")
    if v.status in ("closed", "filled"):
        raise HTTPException(409, "This job is closed")
    answers = _clean_answers(v, data.get("answers") or {})
    app, made = rc.apply(db, a, v, source=data.get("source") or None, answers=answers or None,
                         expected_pay=data.get("expected_pay"), by=user.id)
    rc.evaluate(db, app)
    db.commit()
    return app, made


def set_answers(db: Session, user: Employee, app: Application, answers: dict) -> Application:
    clean = _clean_answers(app.vacancy, answers)
    app.answers = {**(app.answers or {}), **clean}
    rc.evaluate(db, app)
    log_action(db, "application_answers", user.id, {"ids": sorted(clean)}, resource_type="application",
               resource_id=app.id)
    db.commit()
    return app


def _book_link(db: Session, app: Application) -> str | None:
    """The interview booking link, only when 29 E's interviews service is there."""
    try:
        from app.services import recruit_interviews as ri
    except ImportError:
        return None
    try:
        if hasattr(ri, "book_link"):
            return ri.book_link(db, app)
        raw = rc.new_link(db, app.applicant, "book", application=app)
        return rc.public_url(f"/interview/{raw}")
    except Exception:  # noqa: BLE001
        return None


TELL_KEYS = {"applied": "applied", "shortlisted": "shortlisted", "on_hold": "on_hold", "rejected": "rejected"}


def tell_text(db: Session, app: Application, stage: str) -> str | None:
    a, v = app.applicant, app.vacancy
    key = TELL_KEYS.get(stage)
    if key is None:
        return None
    lang = a.language or "en"
    title = ((v.i18n or {}).get(lang) or {}).get("title") if isinstance((v.i18n or {}).get(lang), dict) else None
    kw = {"name": (a.name or "").split(" ")[0], "job": title or v.title, "code": v.code}
    if stage == "rejected" and a.pool_consent:
        key = "rejected_pool"
    if stage == "shortlisted":
        link = _book_link(db, app)
        if link:
            kw["link"] = link
        else:
            key = "shortlisted_nolink"
    return recruit_texts.t(lang, key, **kw)


def _joiner_live(db: Session, candidate_id: int) -> bool:
    from app.models.candidate import Candidate
    c = db.query(Candidate).execution_options(skip_scope=True).filter(Candidate.id == candidate_id).first()
    return c is not None and c.status != "dropped"


def move_and_tell(db: Session, user: Employee, app: Application, stage: str, reason: str | None = None,
                  tell: bool = False, reason_code: str | None = None) -> dict:
    a = app.applicant
    if a.erased_at:
        raise HTTPException(409, "This applicant's data was deleted")
    if stage == "selected":
        raise HTTPException(409, "Select from the interview panel (it makes the joiner's record)")
    if app.candidate_id and stage != app.stage and _joiner_live(db, app.candidate_id):
        raise HTTPException(409, "Already selected: drop the joiner instead")
    if stage in ("rejected", "withdrawn") and app.stage != stage:
        from app.services import recruit_interviews as ri
        for iv in ri.interviews_of(db, app):
            if iv.status == "scheduled":
                iv.status = "cancelled"
                ri._free(db, iv.slot_id)
    rc.move(db, app, stage, by=user.id, reason=reason, reason_code=reason_code)
    if stage not in ("rejected", "withdrawn"):
        app.outcome_reason = None if stage in OPEN_STAGES else app.outcome_reason
    told = False
    if tell and not a.erased_at and stage == "rejected":           # §70: the regret letter (once)
        from app.services import recruit_regret
        db.flush()
        told = recruit_regret.send(db, app, user) in ("sent", "already")
    elif tell and not a.erased_at:
        text = tell_text(db, app, stage)
        if text:
            rc.tell(db, a, text, application=app, hr_id=user.id, author="hr")
            told = True
            if stage in ("rejected", "on_hold"):
                app.told_at = datetime.utcnow()
    a.last_activity_at = datetime.utcnow()
    db.flush()
    rc.set_retention(db, a)
    db.commit()
    return {"stage": app.stage, "told": told}


def set_owner(db: Session, user: Employee, app: Application, owner_id: int | None) -> Application:
    if owner_id:
        e = db.query(Employee).execution_options(skip_scope=True).filter(Employee.id == owner_id).first()
        if e is None or not e.is_active or e.role not in ("admin", "manager"):
            raise err("owner_id", "The owner is an HR person or a manager")
    app.owner_id = owner_id
    log_action(db, "application_owner", user.id, {"owner": owner_id}, resource_type="application", resource_id=app.id)
    db.commit()
    return app


# ─────────────────────────────────────────────── retention (daily)

def run_retention(db: Session, now: datetime | None = None) -> dict:
    """A notice (with a keep / erase link) deletion_notice_hours before; then erase once the notice is that old."""
    now = now or datetime.utcnow()
    today = now.date()
    hours = int(rc.settings_of(db)["deletion_notice_hours"])
    horizon = today + timedelta(days=max(1, -(-hours // 24)))
    noticed = erased = 0
    rows = (db.query(Applicant).execution_options(skip_scope=True)
            .filter(Applicant.erased_at.is_(None), Applicant.delete_after.isnot(None), Applicant.delete_after <= horizon)
            .order_by(Applicant.delete_after).limit(2000).all())
    for a in rows:
        if a.deletion_notice_at is None:
            raw = rc.new_link(db, a, "erase", days=max(3, (a.delete_after - today).days + 7))
            when = max(a.delete_after, (now + timedelta(hours=hours)).date())
            text = recruit_texts.t(a.language or "en", "deletion_notice", name=(a.name or "").split(" ")[0],
                                   date=f"{when:%d %b %Y}", link=rc.public_url(f"/careers/link/{raw}"))
            try:
                rc.tell(db, a, text, author="system" if not (a.phone or a.email) else "hr")
            except Exception:  # noqa: BLE001  (a failed message must not stop the run)
                pass
            a.deletion_notice_at = now
            noticed += 1
        elif a.delete_after <= today and now - a.deletion_notice_at >= timedelta(hours=hours):
            rc.erase(db, a, why="retention")
            erased += 1
    db.commit()
    return {"noticed": noticed, "erased": erased}
