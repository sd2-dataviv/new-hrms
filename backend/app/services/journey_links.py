"""
Phase 5 (ONB-05, acceptance 4): an outside vendor (the landlord, a card printer) closes their journey step from an
e-mailed link; no login.

  contact_for(db, t)          the step's own contact, else the site's vendor contact, else everywhere's
  send(db, t, by=None)        a new link by e-mail (the old one stops); it expires 14 days after the due date
  send_new(db)                the hourly job: each open vendor step with no link yet (never an unreleased confidential exit)
  remind(db, t)               the due-day e-mail with the same link
  page(db, raw) / done(...)   the public page: the step and the joiner, then Mark Done with a note (once)
"""
from __future__ import annotations

import hashlib
import secrets
from datetime import datetime, time, timedelta

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models.journey import Journey, JourneyOwner, JourneyTask, TaskLink

LINK_AFTER_DUE = timedelta(days=14)


def _sha(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()


def contact_for(db: Session, t: JourneyTask) -> dict | None:
    """{name, email} of whoever does a vendor step for this person."""
    own = (t.config or {}).get("contact") or {}
    if own.get("email"):
        return {"name": own.get("name") or "", "email": own["email"]}
    person = t.journey.employee or t.journey.candidate
    rows = db.query(JourneyOwner).filter(JourneyOwner.owner == "vendor", JourneyOwner.contact_email.isnot(None)).all()
    loc = getattr(person, "location_id", None)
    pick = next((r for r in rows if r.location_id and r.location_id == loc), None) or \
        next((r for r in rows if r.location_id is None), None)
    return {"name": pick.contact_name or "", "email": pick.contact_email} if pick else None


def _live(db: Session, t: JourneyTask) -> TaskLink | None:
    return (db.query(TaskLink).filter(TaskLink.task_id == t.id, TaskLink.revoked_at.is_(None), TaskLink.used_at.is_(None),
                                      TaskLink.expires_at > datetime.utcnow()).order_by(TaskLink.id.desc()).first())


def _company(db: Session, t: JourneyTask) -> str:
    from app.services import org_scope
    person = t.journey.employee or t.journey.candidate
    ent = org_scope.entity_of_location(db, getattr(person, "location", None)) if person is not None else None
    return org_scope.letterhead(ent)["name"]


def _mail(db: Session, t: JourneyTask, email: str, raw: str, reminder: bool = False) -> str:
    from app.services import candidates, messaging
    person = t.journey.employee or t.journey.candidate
    company, url = _company(db, t), f"{candidates.public_base(None)}/task/{raw}"
    site = getattr(person, "location", None)
    text = (f"{'Reminder: ' if reminder else ''}{company} asks you to: {t.title}.\n"
            f"For: {person.name}" + (f", {person.designation}" if person.designation else "")
            + (f", {site.name}" if site is not None else "") + f", joining {t.journey.anchor_date:%d %b %Y}.\n"
            f"Due by {t.due_date:%d %b %Y}.\nWhen it is done, open this link and press Mark Done: {url}")
    log = messaging.notify_email(db, email, "vendor_task", f"{company}: {t.title}", text)
    return log.status


def send(db: Session, t: JourneyTask, by: int | None = None) -> str:
    """A new link (an earlier one stops) to the step's contact; the answer says whether the e-mail went."""
    from app.services import secretbox
    who = contact_for(db, t)
    if who is None:
        raise HTTPException(409, "No outside contact for this step: add one under Journeys → Owners, or on the step")
    now = datetime.utcnow()
    for old in db.query(TaskLink).filter(TaskLink.task_id == t.id, TaskLink.revoked_at.is_(None)):
        old.revoked_at = now
    raw = secrets.token_urlsafe(32)
    db.add(TaskLink(task_id=t.id, token_sha256=_sha(raw), token_sealed=secretbox.seal(raw), email=who["email"],
                    expires_at=datetime.combine(t.due_date + LINK_AFTER_DUE, time.max)))
    db.commit()
    status = _mail(db, t, who["email"], raw)
    from app.services.audit_service import log_action
    log_action(db, "journey_vendor_link_sent", by, {"task_id": t.id, "to": who["email"], "status": status},
               resource_type="journey_task", resource_id=t.id)
    return status


def send_new(db: Session) -> int:
    """Each open vendor step with no link yet, once its journey is visible (an unreleased confidential exit waits)."""
    from app.services import exits
    hidden = exits.hidden_journey_ids(db)
    n = 0
    for t in (db.query(JourneyTask).join(Journey).filter(Journey.status == "active", JourneyTask.owner == "vendor",
                                                         JourneyTask.status == "open").all()):
        if t.journey_id in hidden or db.query(TaskLink.id).filter(TaskLink.task_id == t.id).first():
            continue
        try:
            if contact_for(db, t) is not None:
                send(db, t)
                n += 1
        except Exception:  # noqa: BLE001  (one vendor never stops the rest)
            db.rollback()
    return n


def remind(db: Session, t: JourneyTask) -> None:
    from app.services import secretbox
    link = _live(db, t)
    if link is not None and link.token_sealed:
        _mail(db, t, link.email, secretbox.open_(link.token_sealed), reminder=True)


def _link(db: Session, raw: str) -> TaskLink:
    link = db.query(TaskLink).filter(TaskLink.token_sha256 == _sha(raw or "")).first()
    if link is None:
        raise HTTPException(404, "This link is not valid")
    t = link.task
    if link.used_at is not None and t is not None:          # done from this link: the page still shows it
        return link
    if link.revoked_at or link.expires_at < datetime.utcnow() or t is None or t.journey.status != "active" \
            or t.status != "open":
        raise HTTPException(410, "This link has expired. Please contact the company's HR.")
    return link


def page(db: Session, raw: str) -> dict:
    """What the vendor sees: the step, the joiner's name, designation, site and joining day; nothing more."""
    link = _link(db, raw)
    t = link.task
    if link.opened_at is None:
        link.opened_at = datetime.utcnow()
        db.commit()
    person = t.journey.employee or t.journey.candidate
    site = getattr(person, "location", None)
    return {"company": _company(db, t), "title": t.title, "help": t.help, "due_date": t.due_date.isoformat(),
            "joiner": {"name": person.name, "designation": person.designation,
                       "site": site.name if site is not None else None,
                       "joining_date": t.journey.anchor_date.isoformat()},
            "status": "done" if link.used_at else t.status, "note": t.note if link.used_at else None,
            "done_at": link.used_at.date().isoformat() if link.used_at else None}


def done(db: Session, raw: str, note: str, request=None) -> dict:
    from app.services import journeys
    from app.services.audit_service import log_action
    link = _link(db, raw)
    if link.used_at is not None:
        raise HTTPException(409, "This step is already marked done")
    note = (note or "").strip()
    if len(note) < 3:
        raise HTTPException(422, [{"loc": ["body", "note"], "msg": "Say what was done (3 to 500 characters)",
                                   "type": "value_error"}])
    t = link.task
    t.evidence = {**(t.evidence or {}), "by_vendor": link.email}
    link.used_at = datetime.utcnow()
    journeys.complete(db, t, None, note=note[:500])
    log_action(db, "journey_task_done_by_vendor", None, {"task_id": t.id, "journey_id": t.journey_id, "by": link.email},
               request=request, resource_type="journey_task", resource_id=t.id)
    return page(db, raw)
