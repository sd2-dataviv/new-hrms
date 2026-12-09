"""Notifications.

Every read and write path filters on `employee_id == current_user.id`. There is
no endpoint that returns another employee's notifications — not even for
admins, who send them but do not read other people's feeds.
"""

import threading
from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, Field, StrictInt, field_validator
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.permissions import NOTIFICATION_SEND
from app.core.dependencies import get_current_user, require_permission
from app.models.employee import Employee
from app.models.location import Location
from app.models.notification import NOTIFICATION_CATEGORIES, Notification
from app.services.audit_service import log_action
from app.services.notification_service import broadcast, notify

router = APIRouter(prefix="/notifications", tags=["Notifications"])


class NotificationSend(BaseModel):
    employee_id: StrictInt | None = None    # omit to broadcast
    department: str | None = None       # scope a broadcast to one department
    location_id: StrictInt | None = None    # ... or to one site
    email_copy: bool = False            # also e-mail it (when SMTP is set up)
    title: str = Field(min_length=1, max_length=200)
    message: str | None = Field(None, max_length=2000)
    category: str = "announcement"
    link: str | None = None

    @field_validator("title")
    @classmethod
    def title_words(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("Write the title")
        return v.strip()


def _serialise(n: Notification) -> dict:
    return {
        "id": n.id,
        "title": n.title,
        "message": n.message,
        "category": n.category,
        "link": n.link,
        "is_read": n.is_read,
        "created_at": n.created_at.isoformat() if n.created_at else None,
    }


# ── Everyone: my own feed ────────────────────────────────────────────────────

@router.get("/me")
def my_notifications(
    unread_only: bool = False,
    limit: int = Query(50, ge=1, le=200),
    db: Session = Depends(get_db),
    current_user: Employee = Depends(get_current_user),
):
    q = db.query(Notification).filter(Notification.employee_id == current_user.id)
    if unread_only:
        q = q.filter(Notification.is_read == False)  # noqa: E712

    rows = q.order_by(Notification.created_at.desc()).limit(limit).all()

    unread = (
        db.query(Notification)
        .filter(Notification.employee_id == current_user.id, Notification.is_read == False)  # noqa: E712
        .count()
    )
    return {"unread_count": unread, "notifications": [_serialise(n) for n in rows]}


@router.get("/me/unread-count")
def unread_count(
    db: Session = Depends(get_db),
    current_user: Employee = Depends(get_current_user),
):
    """Cheap endpoint for the header badge — polled far more often than the feed."""
    count = (
        db.query(Notification)
        .filter(Notification.employee_id == current_user.id, Notification.is_read == False)  # noqa: E712
        .count()
    )
    return {"unread_count": count}


@router.post("/me/{notification_id}/read")
def mark_read(
    notification_id: int,
    db: Session = Depends(get_db),
    current_user: Employee = Depends(get_current_user),
):
    # The employee_id filter is part of the lookup, not a check afterwards:
    # someone else's notification is simply not found, so there is no way to
    # mark — or probe the existence of — a row that isn't yours.
    n = (
        db.query(Notification)
        .filter(Notification.id == notification_id, Notification.employee_id == current_user.id)
        .first()
    )
    if not n:
        raise HTTPException(status_code=404, detail="Notification not found")

    if not n.is_read:
        n.is_read = True
        n.read_at = datetime.utcnow()
        db.commit()
    return _serialise(n)


@router.post("/me/read-all")
def mark_all_read(
    db: Session = Depends(get_db),
    current_user: Employee = Depends(get_current_user),
):
    updated = (
        db.query(Notification)
        .filter(Notification.employee_id == current_user.id, Notification.is_read == False)  # noqa: E712
        .update({"is_read": True, "read_at": datetime.utcnow()}, synchronize_session=False)
    )
    db.commit()
    return {"marked_read": updated}


# ── Admin: send ──────────────────────────────────────────────────────────────

def _email_later(addresses: list[str], subject: str, body: str) -> None:
    """The e-mail copies go out after the answer, one by one: 5,000 of them never hold the request open."""
    from app.services.alert_service import _send_email

    def work():
        for to in addresses:
            try:
                _send_email(to, subject, body)
            except Exception as err:  # noqa: BLE001  (one bad address never stops the rest)
                print(f"[ANNOUNCEMENT] e-mail to {to[:3]}… failed: {err}")
    threading.Thread(target=work, daemon=True, name="announcement-mail").start()


@router.post("", status_code=status.HTTP_201_CREATED)
def send_notification(
    payload: NotificationSend,
    request: Request,
    db: Session = Depends(get_db),
    current_user: Employee = Depends(require_permission(NOTIFICATION_SEND)),
):
    if payload.category not in NOTIFICATION_CATEGORIES:
        raise HTTPException(
            status_code=400,
            detail=f"Category must be one of {', '.join(NOTIFICATION_CATEGORIES)}",
        )
    # An absolute URL here would let an announcement bounce staff to an
    # attacker-controlled site from inside the trusted UI.
    from app.services.notification_service import safe_link
    if payload.link and safe_link(payload.link) is None:        # also "//host" and "/(backslash)host": other sites
        raise HTTPException(status_code=400, detail="link must be a relative path starting with /")

    message = (payload.message or "").strip() or None
    # a double click or a retry without the same Idempotency-Key: the same message once
    if db.query(Notification.id).filter(Notification.created_by == current_user.id, Notification.title == payload.title,
                                        Notification.message == message if message else Notification.message.is_(None),
                                        Notification.created_at >= datetime.utcnow() - timedelta(minutes=2)).first():
        raise HTTPException(status_code=409, detail="This was just sent. Wait two minutes to send it again.")
    if payload.employee_id is not None:
        recipient = db.query(Employee).filter(Employee.id == payload.employee_id).first()
        if not recipient or not recipient.is_active:
            raise HTTPException(status_code=404, detail="Employee not found")
        notify(
            db, recipient.id, payload.title, message,
            payload.category, payload.link, created_by=current_user.id,
        )
        sent = 1
    else:
        sent = broadcast(
            db, payload.title, message, payload.category,
            payload.link, created_by=current_user.id, department=payload.department,
            location_id=payload.location_id,
        )
    emailed = 0
    if payload.email_copy:
        from html import escape

        from app.core.config import settings
        from app.models.employee import NO_EMAIL_DOMAIN
        q = db.query(Employee).filter(Employee.is_active == True)  # noqa: E712
        if payload.employee_id is not None:
            q = q.filter(Employee.id == payload.employee_id)
        if payload.department:
            q = q.filter(Employee.department == payload.department)
        if payload.location_id:
            q = q.filter((Employee.location_id == payload.location_id) | (Employee.location_id.is_(None))
                         if getattr(db.get(Location, payload.location_id), "is_default", False)
                         else Employee.location_id == payload.location_id)
        body = f"<h3>{escape(payload.title)}</h3><p>{escape(message or '')}</p>"
        addresses = [e for (e,) in q.with_entities(Employee.email).filter(Employee.email.isnot(None))
                     if e and not e.lower().endswith("@" + NO_EMAIL_DOMAIN)]
        if addresses and settings.SMTP_USER and settings.SMTP_PASSWORD:
            _email_later(addresses, payload.title, body)
            emailed = len(addresses)                    # on their way

    log_action(
        db, "notification_sent", current_user.id,
        {"recipients": sent, "title": payload.title, "department": payload.department,
         "location_id": payload.location_id, "targeted": payload.employee_id, "emailed": emailed},
        request=request, resource_type="notification",
    )
    return {"sent": sent, "emailed": emailed}
