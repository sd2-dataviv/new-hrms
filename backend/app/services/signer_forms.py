"""
Phase 5 (ONB-03, acceptance 8): forms a joiner fills in and signs (a related-party disclosure, an ID signature sheet),
from an e-sign template whose signer fields they answer.

  ask(db, c, row, template_id)   a sign request to the joiner (candidate party) for an owed document; sent at once,
                                 open until the end of the item's due day at the site
  extend(db, c, row)             the joining day moved: the open request lasts until the new due day
  link_for(db, row, base)        the joiner's sign link, for the join page
  on_complete(db, r)             signed: the row is done; a hired joiner's copy goes to their vault
  at_hire(db, c, emp)            the forms signed before Day 1 go to the new employee's vault
"""
from __future__ import annotations

import logging
import math
from datetime import date, datetime, time

from sqlalchemy.orm import Session

from app.models.candidate import Candidate
from app.models.employee import Employee
from app.models.esign import OPEN, SignRequest, SignTemplate
from app.models.preboarding import JoinerDocument

log = logging.getLogger(__name__)


def _sender(db: Session, c: Candidate) -> Employee | None:
    from app.services import journeys
    by = db.query(Employee).execution_options(skip_scope=True).filter(Employee.id == c.created_by).first() \
        if c.created_by else None
    return by if by is not None and by.role == "admin" and by.is_active else next(iter(journeys.hr_heads(db)), None)


def sign_by(db: Session, c: Candidate, due: date) -> datetime:
    """The end of the item's due day at the joiner's site (naive UTC)."""
    from zoneinfo import ZoneInfo

    from app.services.recruit_interviews import tz_of
    end = datetime.combine(due, time(23, 59), tzinfo=ZoneInfo(tz_of(db, c.location_id)))
    return end.astimezone(ZoneInfo("UTC")).replace(tzinfo=None)


def ask(db: Session, c: Candidate, row: JoinerDocument, template_id: int) -> SignRequest | None:
    """A request from the template to the joiner; a missing template or a send failure leaves the row to HR."""
    from app.services import candidates, esign
    t = db.get(SignTemplate, template_id)
    by = _sender(db, c)
    if t is None or not t.is_active or by is None:
        return None
    until = sign_by(db, c, row.due_date)
    days = max(1, min(90, math.ceil((until - datetime.utcnow()).total_seconds() / 86400)))
    try:
        r = esign.create(db, by, {"template_id": t.id, "title": f"{t.name}: {c.name}"[:200], "expires_in_days": days,
                                  "signers": [{"party": "candidate", "candidate_id": c.id, "role": "signer"}]})
        r.restricted = row.restricted
        row.sign_request_id = r.id
        db.commit()
        esign.send(db, by, r, candidates.public_base(None))
        if datetime.utcnow() < until < r.expires_at:          # "sign by" is the due day, not the day after
            r.expires_at = until
            db.commit()
        return r
    except Exception:  # noqa: BLE001  (pre-boarding goes on; HR sees the form as not sent)
        db.rollback()
        log.exception("joiner form %s for candidate %s", template_id, c.id)
        return None


def extend(db: Session, c: Candidate, row: JoinerDocument) -> None:
    """The joining day moved: an open form request lasts until the new due day (never shortened). The caller commits."""
    from app.services.esign import LINK_AFTER
    r = db.get(SignRequest, row.sign_request_id) if row.sign_request_id else None
    if r is None or r.status not in OPEN or r.expires_at is None:
        return
    until = sign_by(db, c, row.due_date)
    if until > r.expires_at:
        r.expires_at = until
        for s in r.signers:
            for link in s.links:
                if link.revoked_at is None and link.expires_at < until + LINK_AFTER:
                    link.expires_at = until + LINK_AFTER


def link_for(db: Session, row: JoinerDocument, base: str) -> str | None:
    from app.services import esign
    r = db.get(SignRequest, row.sign_request_id) if row.sign_request_id else None
    s = esign.answerer(r) if r is not None and r.status in OPEN else None
    if s is None or s.status == "signed":
        return None
    raw = esign.live_token(s) or esign.new_link(db, s, r)
    db.commit()
    return f"{base}/sign/{raw}"


def _file(db: Session, row: JoinerDocument, r: SignRequest, emp: Employee) -> None:
    """The signed form in the person's vault (restricted as the owed document is), once."""
    from app.models.org import EmployeeIdDocument
    from app.services import esign, vault
    if row.vault_document_id:
        return
    f = vault.store(f"e{emp.id}-form", f"{r.number}.pdf", esign.final_pdf(r), pdf_only=True)
    doc = EmployeeIdDocument(employee_id=emp.id, kind="other", notes=f"Signed form: {r.title}"[:300],
                             status="verified", source="onboarding", file_stored=f["stored"], file_name=f["name"],
                             file_type=f["type"], file_size=f["size"], restricted=row.restricted)
    vault.apply_category_defaults(db, doc)                     # §77
    db.add(doc)
    db.flush()
    row.vault_document_id = doc.id


def on_complete(db: Session, r: SignRequest) -> None:
    for row in db.query(JoinerDocument).execution_options(skip_scope=True).filter(
            JoinerDocument.sign_request_id == r.id):
        if row.status != "waived":
            row.status, row.note = "verified", None
        c = row.candidate
        emp = db.get(Employee, c.employee_id) if c is not None and c.employee_id else None
        if emp is not None:
            try:
                _file(db, row, r, emp)
            except Exception:  # noqa: BLE001  (the signature stands; HR can download it from Agreements)
                log.exception("filing form %s", r.id)
    db.commit()


def at_hire(db: Session, c: Candidate, emp: Employee) -> None:
    for row in db.query(JoinerDocument).execution_options(skip_scope=True).filter(
            JoinerDocument.candidate_id == c.id, JoinerDocument.sign_request_id.isnot(None)):
        r = db.get(SignRequest, row.sign_request_id)
        if r is not None and r.status == "completed":
            try:
                _file(db, row, r, emp)
            except Exception:  # noqa: BLE001
                log.exception("filing form %s at hire", r.id)
