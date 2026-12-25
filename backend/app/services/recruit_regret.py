"""
§70 (gap analysis phase 4, REC-10): the regret letter to an applicant who is not taken further.

  letter_pdf(db, app, by)   the letter (English PDF, the company's letterhead); the coded reason is never in it
  send(db, app, by)         once per application: kept as an applicant file (kind "regret"); e-mail candidates get
                            it attached, phone candidates the polite text in their language
  queue(app) / send_due     bulk rejections (closing a job, Send Regret Letters) go from the 10-minute job
  queue_vacancy(db, v, by)  every rejected, untold applicant of a job (since §70) gets a letter queued
"""
from __future__ import annotations

import logging
from datetime import datetime

from sqlalchemy.orm import Session

from app.models.employee import Employee
from app.models.org import LegalEntity
from app.models.recruit import Applicant, Application, Vacancy
from app.services import recruit_core as rc
from app.services import recruit_texts
from app.services.audit_service import log_action

log = logging.getLogger(__name__)
SEND_PER_RUN = 100


def letter_html(db: Session, app: Application, by: Employee | None = None) -> str:
    from app.services import document_service, org_scope
    a, v = app.applicant, app.vacancy
    ent = db.query(LegalEntity).filter(LegalEntity.id == a.entity_id).execution_options(skip_scope=True).first()
    return document_service.render_html("regret_letter", {
        "company": org_scope.letterhead(ent), "ref_no": f"REG/{datetime.utcnow():%Y}/{app.id:05d}",
        "today": datetime.utcnow().strftime("%d %B %Y"), "name": a.name, "job": v.title, "code": v.code,
        "pool": bool(a.pool_consent), "signer_name": by.name if by is not None else "Human Resources"})


def letter_pdf(db: Session, app: Application, by: Employee | None = None) -> bytes:
    from app.services import document_service
    return document_service.html_to_pdf(letter_html(db, app, by))


def reachable(a: Applicant) -> bool:
    return bool(a.phone or a.email)


def send(db: Session, app: Application, by: Employee | None = None) -> str:
    """The letter, once. Returns sent / already / erased / no_contact (the letter is kept for HR either way)."""
    from app.services import recruit_applicants as apps_svc
    a, v = app.applicant, app.vacancy
    if app.regret_sent_at:
        return "already"
    if a is None or a.erased_at:
        app.regret_due_at = None
        return "erased"
    pdf = letter_pdf(db, app, by)
    name = f"Regret letter {v.code}.pdf"
    apps_svc.add_file(db, by, a, name, pdf, kind="regret", parse_now=False)
    lang = a.language or "en"
    title = (((v.i18n or {}).get(lang) or {}).get("title") if isinstance((v.i18n or {}).get(lang), dict) else None)
    text = recruit_texts.t(lang, "rejected_pool" if a.pool_consent else "rejected",
                           name=(a.name or "").split(" ")[0], job=title or v.title)
    now = datetime.utcnow()
    msg = rc.tell(db, a, text, application=app, hr_id=by.id if by else None,
                  attachments=[(name, pdf, "application/pdf")] if a.email and not a.phone else None)
    app.regret_sent_at, app.regret_due_at, app.told_at = now, None, now
    out = "no_contact" if (msg.meta or {}).get("delivery") == "no_contact" else "sent"
    log_action(db, "regret_sent", by.id if by else None, {"code": v.code, "delivery": (msg.meta or {}).get("delivery")
                                                          or "phone", "reason_code": app.reason_code},
               resource_type="application", resource_id=app.id)
    db.commit()
    return out


def queue(app: Application) -> bool:
    if app.regret_sent_at or app.regret_due_at:
        return False
    app.regret_due_at = datetime.utcnow()
    return True


def queue_vacancy(db: Session, v: Vacancy, by: Employee) -> dict:
    """Send Regret Letters: every applicant rejected with a coded reason (not a knock-out Meera already ended), not
    told and with no letter yet."""
    rows = (db.query(Application).join(Applicant, Applicant.id == Application.applicant_id)
            .filter(Application.vacancy_id == v.id, Application.stage == "rejected", Application.reason_code.isnot(None),
                    Application.reason_code != "knockout", Application.told_at.is_(None),
                    Application.regret_due_at.is_(None), Application.regret_sent_at.is_(None),
                    Applicant.erased_at.is_(None)).all())
    queued = sum(1 for app in rows if queue(app))
    unreachable = sum(1 for app in rows if not reachable(app.applicant))
    log_action(db, "regrets_queued", by.id, {"code": v.code, "queued": queued}, resource_type="vacancy",
               resource_id=v.id)
    db.commit()
    return {"queued": queued, "not_reachable": unreachable}


def send_due(db: Session, limit: int = SEND_PER_RUN) -> int:
    rows = (db.query(Application).execution_options(skip_scope=True)
            .filter(Application.regret_due_at.isnot(None), Application.regret_sent_at.is_(None))
            .order_by(Application.regret_due_at, Application.id).limit(limit).all())
    n = 0
    for app in rows:
        try:
            if send(db, app) in ("sent", "no_contact"):
                n += 1
        except Exception:  # noqa: BLE001  (one bad letter must not stop the others)
            db.rollback()
            log.warning("regret letter %s failed", app.id, exc_info=True)
    return n
