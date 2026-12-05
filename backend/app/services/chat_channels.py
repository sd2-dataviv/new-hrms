"""
Roadmap 28 P, part 3: messages to Slack and Microsoft Teams channels.

A channel is an incoming-webhook address (Slack) or a Teams Workflows / connector address, sealed, with the
events HR chose (the same events as webhooks). webhooks.emit calls post_event for each event; each message is a
short line with a link into the app. Reasons, pay, bank or personal details never go into a channel.

  text_for(event, data)     the message (a safe template per event; else the event's name)
  post_event(db, event, data)   queued for each active channel that wants it (in the background)
  send(channel, text)       Slack: {"text"}; Teams: an Adaptive Card
"""
from __future__ import annotations

import logging
from datetime import datetime

from sqlalchemy.orm import Session

from app.models.integrations import ChatChannel
from app.services import secretbox

log = logging.getLogger(__name__)
KINDS = ("slack", "teams")


def _n(data: dict, *keys) -> str:
    for k in keys:
        if data.get(k):
            return str(data[k])
    return ""


def _money(data: dict, key: str) -> str:
    v = data.get(key)
    return f"{data.get('currency') or 'INR'} {float(v):,.0f}" if v not in (None, "") else ""


# a safe line per event: names, dates and counts; never reasons, pay lines, bank or personal details
TEXTS = {
    "leave.requested": lambda d: f"{_n(d, 'name', 'employee_name')} asked for leave {_n(d, 'start_date')} to {_n(d, 'end_date')}: waiting for approval",
    "leave.decided": lambda d: f"Leave of {_n(d, 'name', 'employee_name')} {_n(d, 'status')}",
    "payroll.finalised": lambda d: f"Payroll finalised for {_n(d, 'month')}/{_n(d, 'year')}: {_n(d, 'count', 'records')} payslips",
    "payout.batch_done": lambda d: f"Payment batch #{_n(d, 'batch_id')} ({_n(d, 'label')}) finished: {_n(d, 'status')}",
    "payout.line_failed": lambda d: f"A payment in batch #{_n(d, 'batch_id')} failed: open Payouts to retry",
    "statutory_due.overdue": lambda d: f"Overdue: {_n(d, 'what')} (due {_n(d, 'due_date')})",
    "device.offline": lambda d: f"Offline: {_n(d, 'name', 'device_name')} {('at ' + _n(d, 'site')) if d.get('site') else ''}".strip(),
    "device.online": lambda d: f"Back online: {_n(d, 'name', 'device_name')}",
    "punch.flagged": lambda d: f"A punch of {_n(d, 'name', 'employee_name')} was flagged: check TimeGuard",
    "expense.decided": lambda d: f"Expense claim #{_n(d, 'claim_id')} {_n(d, 'decision')}",
    "advance.requested": lambda d: f"A salary advance was asked for (#{_n(d, 'advance_id')}): waiting for approval",
    "bill.approved": lambda d: f"Bill {_n(d, 'number')} of {_n(d, 'payee')} approved: {_money(d, 'net')}",
    "employee.hired": lambda d: f"Welcome {_n(d, 'name')} ({_n(d, 'designation', 'department')}), joining today",
    "employee.created": lambda d: f"New employee: {_n(d, 'name')}",
    "offer.accepted": lambda d: f"{_n(d, 'name')} accepted the {_n(d, 'designation')} offer",
    "preboarding.verified": lambda d: f"{_n(d, 'name')} is ready to join",
    "resignation.submitted": lambda d: f"{_n(d, 'name', 'employee_name')} resigned",
    "safety.reported": lambda d: "A safety incident was reported: open the app",
}


def text_for(event: str, data: dict) -> str:
    from app.services.webhooks import EVENTS
    try:
        if event in TEXTS:
            return " ".join(TEXTS[event](data or {}).split())
    except Exception:  # noqa: BLE001  (a missing field never stops the message)
        pass
    return EVENTS.get(event, event)


def check_url(kind: str, url: str) -> str:
    from urllib.parse import urlparse

    from app.services.webhooks import BadUrl, check_url as base
    url = base(url)
    host = (urlparse(url).hostname or "").lower()
    if urlparse(url).scheme != "https":
        raise BadUrl("The channel's address starts with https://")
    if kind == "slack" and host != "hooks.slack.com":
        raise BadUrl("A Slack incoming-webhook address (https://hooks.slack.com/...)")
    if kind == "teams" and not (host.endswith(".webhook.office.com") or host.endswith(".logic.azure.com")
                                or host.endswith(".powerplatform.com") or host.endswith(".environment.api.powerplatform.com")):
        raise BadUrl("A Teams Workflows or connector address (…webhook.office.com, …logic.azure.com, …powerplatform.com)")
    return url


def _body(kind: str, text: str, link: str | None) -> dict:
    if kind == "slack":
        return {"text": f"{text}" + (f"\n<{link}|Open in the HRMS>" if link else "")}
    body = [{"type": "TextBlock", "text": text, "wrap": True}]
    card = {"type": "AdaptiveCard", "$schema": "http://adaptivecards.io/schemas/adaptive-card.json", "version": "1.4",
            "body": body}
    if link:
        card["actions"] = [{"type": "Action.OpenUrl", "title": "Open in the HRMS", "url": link}]
    return {"type": "message", "attachments": [{"contentType": "application/vnd.microsoft.card.adaptive", "content": card}]}


def _link() -> str | None:
    from app.core.config import settings
    return (settings.PUBLIC_APP_URL or "").strip().rstrip("/") or None


def send(channel: ChatChannel, text: str) -> tuple[bool, str]:
    from app.services import webhooks
    try:
        with webhooks.client_factory() as c:
            r = c.post(secretbox.open_(channel.url_sealed), json=_body(channel.kind, text, _link()))
        return (200 <= r.status_code < 300), str(r.status_code)
    except Exception as e:  # noqa: BLE001
        return False, type(e).__name__


def _deliver(channel_id: int, text: str) -> None:
    from app.core.database import SessionLocal
    db = SessionLocal()
    try:
        ch = db.get(ChatChannel, channel_id)
        if ch is None or not ch.is_active:
            return
        ok, status = send(ch, text)
        ch.last_status, ch.last_sent_at = status[:40], datetime.utcnow()
        ch.failures = 0 if ok else (ch.failures or 0) + 1
        db.commit()
    except Exception:
        log.exception("chat delivery %s", channel_id)
        db.rollback()
    finally:
        db.close()


def post_event(db: Session, event: str, data: dict) -> int:
    """Called by webhooks.emit: queue the message for each active channel that chose this event."""
    from app.services.webhooks import _pool
    chans = [c for c in db.query(ChatChannel).filter(ChatChannel.is_active == True)  # noqa: E712
             if event in (c.events or [])]
    if not chans:
        return 0
    text = text_for(event, data)
    for c in chans:
        _pool.submit(_deliver, c.id, text)
    return len(chans)


def mask_url(url: str) -> str:
    """The host and the last characters only: the address is a secret (anyone with it can post)."""
    from urllib.parse import urlparse
    u = urlparse(url or "")
    return f"{u.scheme}://{u.hostname}/…{url[-6:]}" if u.hostname else ""


def view(c: ChatChannel) -> dict:
    return {"id": c.id, "kind": c.kind, "name": c.name, "url": mask_url(secretbox.open_(c.url_sealed) or ""),
            "events": c.events or [], "is_active": c.is_active, "last_status": c.last_status,
            "last_sent_at": c.last_sent_at.isoformat() if c.last_sent_at else None, "failures": c.failures or 0}
