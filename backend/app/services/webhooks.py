"""
Phase 8 B: webhooks to the client's systems.

  EVENTS                      what can be sent
  emit(db, event, data)       queue the event for every active webhook that wants it
                              (sent in the background; never slows or breaks the request)
  deliver(delivery_id)        POST it, signed; up to 3 tries
  send_test(db, hook)         a "ping", sent now, once
  check_url(url)              http(s) only; never loopback or link-local (cloud metadata)

Each POST carries:
  X-HRMS-Event, X-HRMS-Delivery, X-HRMS-Timestamp and
  X-HRMS-Signature: sha256=<HMAC-SHA256 of the raw body with the webhook's secret>
"""
import hashlib
import hmac
import ipaddress
import json
import logging
import socket
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from urllib.parse import urlparse

import httpx
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.integrations import Webhook, WebhookDelivery
from app.services import secretbox

log = logging.getLogger(__name__)

EVENTS = {
    "punch.created": "A punch (camera, machine, phone or kiosk)",
    "punch.flagged": "A punch flagged (outside the geofence, liveness, TimeGuard)",
    "leave.requested": "A leave request made",
    "leave.decided": "A leave request approved or rejected",
    "leave.cancelled": "A leave withdrawn or cancelled (37 A1)",
    "correction.decided": "An attendance correction approved or rejected",
    "overtime.decided": "Overtime approved or rejected",
    "timesheet.signed": "A month's timesheets signed off",
    "payroll.finalised": "Payroll finalised for a month",
    "employee.created": "A new employee (form, bulk import or API)",
    "employee.updated": "An employee's details changed",
    "employee.deactivated": "An employee made inactive (left)",
    "device.offline": "A camera or machine went offline",
    "device.online": "A camera or machine is back online",
    "safety.reported": "A safety incident reported",
    "journey.step": "A journey step for the company's IT (e.g. create the joiner's accounts)",
    "journey.completed": "Every task of a journey (e.g. onboarding) is done",
    "offer.sent": "An offer letter sent to a candidate",
    "offer.accepted": "A candidate accepted their offer",
    "offer.declined": "A candidate declined their offer",
    "preboarding.submitted": "A candidate sent their pre-boarding details",
    "preboarding.verified": "A candidate is ready to join (all checked, BGV, appointment letter signed)",
    "resignation.submitted": "An employee resigned",
    "resignation.approved": "A resignation approved (the last day is set)",
    "exit.started": "HR started an exit (termination, end of contract, retirement, ...)",
    "employee.exited": "An employee's last day ended: access off",
    "employee.hired": "A joiner became an employee on Day 1 (Phase 11 D)",
    "employee.rehired": "Someone who had left was brought back (roadmap 21)",
    "probation.checkin_due": "A probation check-in or decision is due today (Phase 12)",
    "probation.decided": "A probation decision was approved: confirm, extend or not confirmed",
    "employee.confirmed": "An employee was confirmed after probation",
    "internship.ended": "An internship or apprenticeship ended: completed, ended early or converted to a job",
    # 28 P: the payroll extras
    "expense.decided": "An expense claim approved or sent back by HR / Finance",
    "expense.paid": "An expense claim paid (with the salary, or at once)",
    "advance.requested": "A salary advance asked for",
    "advance.decided": "A salary advance approved or rejected",
    "advance.paid": "A salary advance paid",
    "bill.approved": "A contractor / freelancer bill approved",
    "bill.paid": "A contractor / freelancer bill paid",
    "payout.batch_done": "A payment batch finished (all paid, or with failures)",
    "payout.line_failed": "A payment in a batch failed or was reversed",
    "benefit.change_decided": "A benefits enrolment / change approved or rejected",
    "appointment.signed": "A joiner signed the appointment letter",
    "statutory_due.overdue": "A statutory due (PF, ESI, TDS, PT, LWF) passed its date unpaid",
    "application.stage": "A job application moved to another stage (roadmap 29)",
}
RETRY_DELAYS = (0, 2, 10)          # seconds before each try
TIMEOUT = 5.0
_pool = ThreadPoolExecutor(max_workers=4, thread_name_prefix="webhook")
client_factory = lambda: httpx.Client(timeout=TIMEOUT, follow_redirects=False)  # noqa: E731  (tests replace it)


class BadUrl(ValueError):
    pass


CGNAT = ipaddress.ip_network("100.64.0.0/10")


def _blocked_ip(ip: str) -> bool:
    a = ipaddress.ip_address(ip)
    if getattr(a, "ipv4_mapped", None):
        a = a.ipv4_mapped
    if getattr(settings, "WEBHOOK_ALLOW_LOOPBACK", False) and a.is_loopback:
        return False
    if a.is_loopback or a.is_link_local or a.is_multicast or a.is_unspecified or a.is_reserved:
        return True
    private = a.is_private or (a.version == 4 and a in CGNAT)
    return private and not getattr(settings, "WEBHOOK_ALLOW_PRIVATE", False)


def check_url(url: str, resolve: bool = False) -> str:
    """The address must be http(s) with a host; loopback, link-local (169.254.x: cloud metadata) and
    private networks are refused (39 BUG-09; WEBHOOK_ALLOW_PRIVATE lets an on-premise ERP in)."""
    u = urlparse((url or "").strip())
    if u.scheme not in ("http", "https") or not u.hostname:
        raise BadUrl("Give the full address, starting with https://")
    if u.username or u.password:
        raise BadUrl("Don't put a user name or password in the address")
    host = u.hostname
    try:
        ips = [host] if _is_ip(host) else ([i[4][0] for i in socket.getaddrinfo(host, None)] if resolve else [])
    except socket.gaierror:
        raise BadUrl(f"Can't find the server {host}")
    if host.lower() in ("localhost", "metadata.google.internal") or any(_blocked_ip(i) for i in ips):
        raise BadUrl("That address is not allowed (this machine, a private network or a cloud metadata address)")
    return url.strip()


def _is_ip(h: str) -> bool:
    try:
        ipaddress.ip_address(h)
        return True
    except ValueError:
        return False


def sign(secret: str, body: bytes) -> str:
    return "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


def _envelope(delivery_id: int, event: str, data: dict, created: datetime) -> bytes:
    return json.dumps({"id": delivery_id, "event": event, "created_at": created.isoformat() + "Z", "data": data},
                      default=str, separators=(",", ":")).encode()


def _post(hook: Webhook, delivery_id: int, event: str, body: bytes) -> tuple[bool, int | None, str | None]:
    secret = secretbox.open_(hook.secret_enc) or ""
    ts = str(int(time.time()))
    headers = {"Content-Type": "application/json", "User-Agent": "HRMS-Webhooks/1",
               "X-HRMS-Event": event, "X-HRMS-Delivery": str(delivery_id), "X-HRMS-Timestamp": ts,
               "X-HRMS-Signature": sign(secret, body)}
    try:
        check_url(hook.url, resolve=True)
        with client_factory() as c:
            r = c.post(hook.url, content=body, headers=headers)
        return 200 <= r.status_code < 300, r.status_code, None if r.status_code < 300 else f"HTTP {r.status_code}"
    except BadUrl as e:
        return False, None, str(e)
    except httpx.TimeoutException:
        return False, None, "timeout"
    except httpx.HTTPError as e:
        return False, None, f"{type(e).__name__}: {str(e)[:200]}"


def emit(db: Session, event: str, data: dict) -> int:
    """Queue `event` for each active webhook subscribed to it; returns how many."""
    if event not in EVENTS:
        raise ValueError(event)
    from app.services import workflow                 # Phase 10 C: HR's automations on the same events
    workflow.run_automations(db, event, data)
    try:                                              # 28 P: Slack / Teams channels on the same events
        from app.services import chat_channels
        chat_channels.post_event(db, event, data)
    except Exception:
        log.exception("chat post %s", event)
    try:
        hooks = [h for h in db.query(Webhook).filter(Webhook.is_active == True) if event in (h.events or [])]  # noqa: E712
        if not hooks:
            return 0
        ids = []
        for h in hooks:
            d = WebhookDelivery(webhook_id=h.id, event=event, payload=json.loads(json.dumps(data, default=str)))
            db.add(d)
            db.flush()
            ids.append(d.id)
        db.commit()
    except Exception:                         # a webhook problem never breaks the HR action
        log.exception("webhook emit %s", event)
        db.rollback()
        return 0
    for i in ids:
        _pool.submit(deliver, i)
    return len(ids)


def queue(db: Session, event: str, data: dict) -> None:
    """For code in the middle of a transaction: the event goes out only once it
    commits (and is dropped on a rollback), from its own session."""
    if event not in EVENTS:
        raise ValueError(event)
    if not any(event in (h.events or []) for h in db.query(Webhook).filter(Webhook.is_active == True)):  # noqa: E712
        return
    db.info.setdefault("webhook_events", []).append((event, json.loads(json.dumps(data, default=str))))


def _emit_alone(event: str, data: dict) -> None:
    from app.core.database import SessionLocal
    db = SessionLocal()
    try:
        emit(db, event, data)
    finally:
        db.close()


def _after_commit(session) -> None:
    for event, data in session.info.pop("webhook_events", []):
        _pool.submit(_emit_alone, event, data)


def _after_rollback(session) -> None:
    session.info.pop("webhook_events", None)


from sqlalchemy import event as _sa_event  # noqa: E402

_sa_event.listen(Session, "after_commit", _after_commit)
_sa_event.listen(Session, "after_rollback", _after_rollback)


def deliver(delivery_id: int) -> None:
    from app.core.database import SessionLocal
    db = SessionLocal()
    try:
        d = db.get(WebhookDelivery, delivery_id)
        hook = db.get(Webhook, d.webhook_id) if d else None
        if d is None or hook is None:
            return
        body = _envelope(d.id, d.event, d.payload, d.created_at)
        ok, code, err = False, None, None
        for wait in RETRY_DELAYS:
            if wait:
                time.sleep(wait)
            ok, code, err = _post(hook, d.id, d.event, body)
            d.attempts += 1
            if ok or (code is not None and 400 <= code < 500 and code not in (408, 429)):
                break                          # done, or the receiver refused it: retrying won't help
        d.ok, d.status_code, d.error = ok, code, err
        d.delivered_at = datetime.utcnow() if ok else None
        hook.last_status = str(code) if code else (err or "failed")[:40]
        hook.last_delivery_at = datetime.utcnow()
        hook.failures = 0 if ok else (hook.failures or 0) + 1
        db.commit()
    except Exception:
        log.exception("webhook delivery %s", delivery_id)
        db.rollback()
    finally:
        db.close()


def send_test(db: Session, hook: Webhook, by: str) -> dict:
    d = WebhookDelivery(webhook_id=hook.id, event="ping", payload={"message": "Test from the HRMS", "by": by})
    db.add(d)
    db.flush()
    ok, code, err = _post(hook, d.id, "ping", _envelope(d.id, "ping", d.payload, d.created_at or datetime.utcnow()))
    d.ok, d.status_code, d.error, d.attempts = ok, code, err, 1
    d.delivered_at = datetime.utcnow() if ok else None
    hook.last_status, hook.last_delivery_at = (str(code) if code else (err or "failed")[:40]), datetime.utcnow()
    hook.failures = 0 if ok else (hook.failures or 0) + 1
    db.commit()
    return {"ok": ok, "status_code": code, "error": err}


# ─────────────────────────────────────────────────────────────── the events' data

def employee_data(e) -> dict:
    return {"employee_id": e.id, "employee_code": e.employee_code, "name": e.name,
            "email": e.email if e.has_email else None, "role": e.role, "location_id": e.location_id,
            "department": e.department, "designation": e.designation,
            "join_date": e.join_date.date().isoformat() if e.join_date else None}


def punch_data(employee, punch) -> dict:
    return {"punch_id": punch.id, "employee_id": employee.id, "employee_code": employee.employee_code,
            "name": employee.name, "kind": punch.kind, "source": punch.source,
            "punched_at": punch.punched_at.isoformat() if punch.punched_at else None,
            "location_id": punch.location_id, "camera_id": punch.camera_id, "biometric_id": punch.biometric_id,
            "flagged": bool(punch.flagged)}
