"""
Phase 8 B: webhooks to the client's systems.

  EVENTS                      what can be sent
  emit(db, event, data)       queue the event for every active webhook that wants it
                              (sent in the background; never slows or breaks the request)
  deliver(delivery_id)        POST it, signed: 3 quick tries, then (§66 phase 6) one try after 1 min, 5 min, 30 min,
                              2 h, 6 h and 12 h (retry_due, every minute; kept in the database, so a restart loses
                              nothing); then a dead letter (also at once when the receiver refuses it, 4xx)
  replay / replay_all / discard   HR's dead letters: sent again (the body keeps the first delivery's id, so the
                              receiver can drop a duplicate) or closed with a reason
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
from datetime import datetime, timedelta
from urllib.parse import urlparse

import httpx
from sqlalchemy import or_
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
RETRY_DELAYS = (0, 2, 10)          # seconds before each quick try
RETRY_SCHEDULE = (60, 300, 1800, 7200, 21600, 43200)     # then one try after each (about 21 h), then dead
LEASE = timedelta(minutes=10)      # a send cut off by a restart is picked again after this
DUE_PER_RUN = 50
REPLAY_ALL_MAX = 500
KEEP_DAYS = 90                     # delivered / discarded / replayed rows; dead letters stay until handled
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
            d = WebhookDelivery(webhook_id=h.id, event=event, payload=json.loads(json.dumps(data, default=str)),
                                state="queued", next_try_at=datetime.utcnow())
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


def _refused(code: int | None) -> bool:
    return code is not None and 400 <= code < 500 and code not in (408, 429)


def _claim(db: Session, delivery_id: int, now: datetime) -> bool:
    """Only one process sends a delivery at a time (the quick try, the minute job, a replay)."""
    n = (db.query(WebhookDelivery)
         .filter(WebhookDelivery.id == delivery_id, WebhookDelivery.state.in_(("queued", "sending")),
                 or_(WebhookDelivery.next_try_at.is_(None), WebhookDelivery.next_try_at <= now))
         .update({"state": "sending", "next_try_at": now + LEASE}, synchronize_session=False))
    db.commit()
    return n == 1


def deliver(delivery_id: int, quick: bool | None = None) -> None:
    from app.core.database import SessionLocal
    db = SessionLocal()
    try:
        if not _claim(db, delivery_id, datetime.utcnow()):
            return
        d = db.get(WebhookDelivery, delivery_id)
        hook = db.get(Webhook, d.webhook_id) if d else None
        if d is None or hook is None:
            return
        if not hook.is_active:
            d.state, d.dead_at, d.next_try_at, d.ok, d.error = "dead", datetime.utcnow(), None, False, "webhook switched off"
            db.commit()
            return
        body = _envelope(d.replay_of or d.id, d.event, d.payload, d.created_at)
        ok, code, err = False, None, None
        for wait in (RETRY_DELAYS if (d.attempts == 0 if quick is None else quick) else (0,)):
            if wait:
                time.sleep(wait)
            ok, code, err = _post(hook, d.id, d.event, body)
            d.attempts += 1
            if ok or _refused(code):
                break                          # done, or the receiver refused it: retrying won't help
        now = datetime.utcnow()
        d.ok, d.status_code, d.error = ok, code, err
        d.delivered_at = now if ok else None
        step = d.attempts - len(RETRY_DELAYS)
        if ok:
            d.state, d.next_try_at = "delivered", None
        elif _refused(code) or step >= len(RETRY_SCHEDULE):
            d.state, d.next_try_at, d.dead_at = "dead", None, now
        else:
            d.state, d.next_try_at = "queued", now + timedelta(seconds=RETRY_SCHEDULE[max(step, 0)])
        hook.last_status = str(code) if code else (err or "failed")[:40]
        hook.last_delivery_at = now
        hook.failures = 0 if ok else (hook.failures or 0) + 1
        db.commit()
        if d.state == "dead":
            from app.services.audit_service import log_action
            log_action(db, "webhook_dead", None, {"webhook": hook.name, "event": d.event, "attempts": d.attempts,
                                                  "error": (err or str(code or ""))[:120]},
                       resource_type="webhook_delivery", resource_id=d.id)
    except Exception:
        log.exception("webhook delivery %s", delivery_id)
        db.rollback()
    finally:
        db.close()


def retry_due(now: datetime | None = None) -> int:
    """Every minute: the deliveries whose next try is due (and sends a restart cut off), then the daily
    dead-letter alert. Returns how many were tried."""
    from app.core.database import SessionLocal
    db = SessionLocal()
    try:
        now = now or datetime.utcnow()
        ids = [i for (i,) in db.query(WebhookDelivery.id)
               .filter(WebhookDelivery.state.in_(("queued", "sending")), WebhookDelivery.next_try_at <= now)
               .order_by(WebhookDelivery.next_try_at).limit(DUE_PER_RUN)]
        _alert_dead(db, now)
    finally:
        db.close()
    list(_pool.map(deliver, ids))
    return len(ids)


def _alert_dead(db: Session, now: datetime) -> None:
    """Once a day while dead letters wait: in-app to full HR, e-mail to IT_ALERT_EMAIL."""
    from app.services import monitoring
    n = db.query(WebhookDelivery.id).filter(WebhookDelivery.state == "dead").count()
    if not n:
        return
    row, data = monitoring._load(db, "monitor.webhooks.dead", lock=True)
    if data.get("date") == now.date().isoformat():
        db.rollback()
        return
    monitoring._save(db, row, "monitor.webhooks.dead", {"date": now.date().isoformat(), "count": n})
    db.commit()
    monitoring.alert(db, "Webhook deliveries failed", f"{n} webhook deliver{'y' if n == 1 else 'ies'} could not be "
                     "delivered after a day of tries. Integrations → Webhooks → Dead Letters: send again or discard.")


def dead_count(db: Session) -> int:
    return db.query(WebhookDelivery.id).filter(WebhookDelivery.state == "dead").count()


def _new_try(d: WebhookDelivery) -> WebhookDelivery:
    return WebhookDelivery(webhook_id=d.webhook_id, event=d.event, payload=d.payload, state="queued",
                           next_try_at=datetime.utcnow(), replay_of=d.replay_of or d.id)


def replay(db: Session, d: WebhookDelivery, by, request=None) -> WebhookDelivery:
    from app.core.errors import AppError
    from app.services.audit_service import log_action
    if d.state != "dead":
        raise AppError(409, "Only a dead letter can be sent again", "delivery_not_dead")
    hook = db.get(Webhook, d.webhook_id)
    if hook is None or not hook.is_active:
        raise AppError(409, "Switch the webhook on first", "webhook_off")
    n = _new_try(d)
    d.state = "replayed"
    db.add(n)
    db.commit()
    log_action(db, "webhook_replayed", by.id, {"webhook": hook.name, "event": d.event, "delivery": d.id, "new": n.id},
               request=request, resource_type="webhook_delivery", resource_id=d.id)
    _pool.submit(deliver, n.id)
    return n


def replay_all(db: Session, by, hook_id: int | None = None, request=None) -> int:
    """Every dead letter (of one webhook) queued again, at most REPLAY_ALL_MAX; the minute job sends them."""
    from app.services.audit_service import log_action
    q = (db.query(WebhookDelivery).join(Webhook, Webhook.id == WebhookDelivery.webhook_id)
         .filter(WebhookDelivery.state == "dead", Webhook.is_active == True))  # noqa: E712
    if hook_id is not None:
        q = q.filter(WebhookDelivery.webhook_id == hook_id)
    rows = q.order_by(WebhookDelivery.id).limit(REPLAY_ALL_MAX).all()
    for d in rows:
        d.state = "replayed"
        db.add(_new_try(d))
    db.commit()
    if rows:
        log_action(db, "webhook_replayed", by.id, {"count": len(rows), "webhook_id": hook_id}, request=request,
                   resource_type="webhook", resource_id=hook_id)
    return len(rows)


def discard(db: Session, d: WebhookDelivery, by, reason: str, request=None) -> WebhookDelivery:
    from app.core.errors import AppError
    from app.services.audit_service import log_action
    if d.state != "dead":
        raise AppError(409, "Only a dead letter can be discarded", "delivery_not_dead")
    d.state, d.discarded_by, d.discard_reason = "discarded", by.id, reason.strip()[:300]
    db.commit()
    log_action(db, "webhook_discarded", by.id, {"event": d.event, "delivery": d.id, "reason": d.discard_reason},
               request=request, resource_type="webhook_delivery", resource_id=d.id)
    return d


def trim_old(db: Session, now: datetime | None = None) -> int:
    cut = (now or datetime.utcnow()) - timedelta(days=KEEP_DAYS)
    n = (db.query(WebhookDelivery).filter(WebhookDelivery.created_at < cut,
                                          WebhookDelivery.state.in_(("delivered", "discarded", "replayed")))
         .delete(synchronize_session=False))
    db.commit()
    return n


def delivery_view(d: WebhookDelivery, hook_name: str | None = None) -> dict:
    iso = lambda v: v.isoformat() + "Z" if v else None  # noqa: E731
    return {"id": d.id, "webhook_id": d.webhook_id, **({"webhook": hook_name} if hook_name is not None else {}),
            "event": d.event, "ok": d.ok, "state": d.state, "status_code": d.status_code, "error": d.error,
            "attempts": d.attempts, "created_at": iso(d.created_at), "delivered_at": iso(d.delivered_at),
            "next_try_at": iso(d.next_try_at) if d.state == "queued" else None, "dead_at": iso(d.dead_at),
            "replay_of": d.replay_of, "discard_reason": d.discard_reason}


def send_test(db: Session, hook: Webhook, by: str) -> dict:
    d = WebhookDelivery(webhook_id=hook.id, event="ping", payload={"message": "Test from the HRMS", "by": by},
                        state="sending")
    db.add(d)
    db.flush()
    ok, code, err = _post(hook, d.id, "ping", _envelope(d.id, "ping", d.payload, d.created_at or datetime.utcnow()))
    d.ok, d.status_code, d.error, d.attempts = ok, code, err, 1
    d.delivered_at = datetime.utcnow() if ok else None
    d.state = "delivered" if ok else "discarded"           # a test is never retried nor a dead letter
    d.discard_reason = None if ok else "test"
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
