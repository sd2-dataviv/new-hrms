"""
Roadmap §68: CCTV alerts for cash-handling and vault areas (the HRMS side; video and detection stay outside).

  verify / ingest / heartbeat    the signed event API a detection source calls (docs/integrations/cctv-event-api.md)
  levels / need_site             CCTV staff per site (operator / supervisor); HR sets things up, never reviews alerts
  alerts / alert_view / act      the queue: acknowledge, assign, note, escalate, resolve, false positive; a supervisor
                                 also reopens, holds and releases
  evidence_jpeg / export_zip     a snapshot checked against its hash and watermarked; every view and export logged
  run_minutely / purge_evidence  escalation and offline cameras; pictures removed after the zone's days
  setup_*                        zones, cameras, rules, sources, staff (HR, access area "cctv")
  dashboard                      counts, response times, false positives, camera uptime
An alert is never a finding about a person: nothing here writes to an employee's record or a discipline case.
"""
from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import io
import json
import logging
import os
import secrets
import statistics
import time
import zipfile
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from PIL import Image
from sqlalchemy import case, func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.models.cctv import (LEVELS, OPEN, SEVERITIES, WHEN, ZONE_KINDS, CctvAction, CctvAlert, CctvCamera,
                             CctvCameraOutage, CctvEvent, CctvEvidence, CctvEvidenceAccess, CctvRule, CctvSource,
                             CctvStaff, CctvZone)
from app.models.employee import Employee
from app.models.location import Location
from app.services import filestore, secretbox
from app.services.audit_service import log_action

log = logging.getLogger(__name__)

EVIDENCE_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), "stored_documents", "cctv")
MAX_PICTURE = 300 * 1024          # bytes, each
MAX_PICTURES = 3                  # per alert
MAX_BODY = 1_500_000              # an event's JSON: three pictures in base64 and the rest
SKEW_SECONDS = 300                # the signature's time stamp, either way
MAX_AGE_HOURS = 48                # an event older than this is refused (a backlog after an outage is fine)
RATE_PER_MINUTE = 30              # events from one camera; more are kept as not alerted (rate_limited)
ESCALATE_MINUTES = 5              # a new high / critical alert nobody acknowledged: supervisors are told once
OFFLINE_MINUTES = 10              # no heartbeat or event from a camera: offline
_SEV = {s: i for i, s in enumerate(SEVERITIES)}


def _now() -> datetime:
    return datetime.utcnow().replace(microsecond=0)


def _iso(v: datetime | None) -> str | None:
    return v.isoformat() + "Z" if v else None


def _err(field: str, msg: str) -> HTTPException:
    return HTTPException(422, [{"loc": ["body", field], "type": "value_error", "msg": msg}])


def _q(db: Session, *entities):
    """CCTV staff are not HR: their rows are found by site here, not by HR's company scope."""
    return db.query(*entities).execution_options(skip_scope=True)


def utc_of(value: str, field: str = "occurred_at") -> datetime:
    """An ISO time with its offset (or Z) as naive UTC."""
    try:
        v = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        raise _err(field, "An ISO time with its offset, e.g. 2026-12-24T10:15:00+05:30") from None
    if v.tzinfo is None:
        raise _err(field, "Give the time zone offset, e.g. +05:30 or Z")
    return v.astimezone(timezone.utc).replace(tzinfo=None, microsecond=0)


def _tz(loc: Location | None) -> str:
    return loc.timezone if loc is not None and loc.timezone else "Asia/Kolkata"


# ─────────────────────────────────────────────────────────────── staff per site

def levels(db: Session, user: Employee) -> dict[int, str]:
    from app.core.dependencies import cctv_levels
    return cctv_levels(db, user)


def staff_or_403(db: Session, user: Employee) -> dict[int, str]:
    lv = levels(db, user)
    if not lv:
        raise HTTPException(403, "You have no CCTV role. Ask HR to give you one for your site.")
    return lv


def need_site(db: Session, user: Employee, location_id: int, supervisor: bool = False) -> str:
    lv = staff_or_403(db, user).get(location_id)
    if lv is None:
        raise HTTPException(404, "Alert not found")
    if supervisor and lv != "supervisor":
        raise HTTPException(403, "Only a CCTV supervisor of this site can do this")
    return lv


def _staff_of(db: Session, location_id: int, supervisors_first: bool = False) -> list[Employee]:
    rows = (_q(db, CctvStaff).filter(CctvStaff.location_id == location_id).all())
    ids = [r.employee_id for r in rows if not supervisors_first or r.level == "supervisor"] or \
          [r.employee_id for r in rows]
    if not ids:
        return []
    return [e for e in _q(db, Employee).filter(Employee.id.in_(ids)).all() if e.is_active]


def _tell(db: Session, people: list[Employee], title: str, message: str, link: str) -> None:
    from app.services.notification_service import notify
    for e in people:
        notify(db, e.id, title=title[:200], message=message, category="task", link=link, commit=False,
               event="cctv_alert")
    db.commit()


# ─────────────────────────────────────────────────────────────── the signed event API

def verify(db: Session, source_id: str | None, ts: str | None, signature: str | None, raw: bytes) -> CctvSource:
    """The source named in X-Cctv-Source, if X-Signature is the HMAC of "<X-Timestamp>." + the raw body."""
    from app.services import webhooks
    bad = AppError(401, "The signature is missing or wrong", code="bad_signature")
    try:
        sid, t = int(source_id or ""), int(ts or "")
    except ValueError:
        raise bad from None
    src = _q(db, CctvSource).filter(CctvSource.id == sid).first()
    if src is None or not src.is_active:
        raise bad
    if abs(time.time() - t) > SKEW_SECONDS:
        raise AppError(401, "The time stamp is more than 5 minutes off", code="stale_signature")
    secret = secretbox.open_(src.secret_enc) or ""
    if not secret or not hmac.compare_digest(webhooks.sign(secret, f"{t}.".encode() + raw), signature or ""):
        src.refused_count = (src.refused_count or 0) + 1
        src.last_error = "A request with a wrong signature"
        db.commit()
        raise bad
    from app.models.org import LegalEntity
    from app.services import company_kind
    ent = db.get(LegalEntity, src.entity_id)
    if ent is None or not ent.is_active or "cctv" in company_kind.off_of(ent):
        raise AppError(409, "CCTV Alerts is switched off for this company", code="module_off")
    return src


def pictures_of(items: list[str] | None) -> list[bytes]:
    out = []
    for i, b64 in enumerate(items or []):
        text = b64.split(",", 1)[1] if b64.startswith("data:") else b64
        try:
            raw = base64.b64decode(text, validate=True)
        except (binascii.Error, ValueError):
            raise _err(f"snapshots.{i}", "Not base64") from None
        if len(raw) > MAX_PICTURE:
            raise AppError(413, f"Picture {i + 1} is over 300 KB", code="too_big")
        try:
            with Image.open(io.BytesIO(raw)) as im:
                fmt = im.format
                im.verify()
        except Exception:  # noqa: BLE001  (any decoder error: not a picture)
            fmt = None
        if fmt != "JPEG":
            raise _err(f"snapshots.{i}", "Not a JPEG picture")
        out.append(raw)
    return out


def _answer(ev: CctvEvent) -> dict:
    return {"event_id": ev.event_id, "outcome": ev.outcome, "alert_id": ev.alert_id, "reason": ev.reason}


def _prior(db: Session, source_id: int, event_id: str) -> dict | None:
    ev = _q(db, CctvEvent).filter(CctvEvent.source_id == source_id, CctvEvent.event_id == event_id).first()
    return _answer(ev) if ev is not None else None


def _in_hours(zone: CctvZone, loc: Location | None, at_utc: datetime) -> bool | None:
    h = zone.hours or {}
    if not h.get("start") or not h.get("end"):
        return None
    local = at_utc.replace(tzinfo=timezone.utc).astimezone(ZoneInfo(_tz(loc)))
    days = h.get("days") if isinstance(h.get("days"), list) and h.get("days") else list(range(7))
    hm = local.strftime("%H:%M")
    start, end = h["start"], h["end"]
    inside = start <= hm < end if start <= end else (hm >= start or hm < end)   # overnight: 22:00 to 06:00
    return inside and local.weekday() in days


def _decide(db: Session, src: CctvSource, cam: CctvCamera, zone: CctvZone, data: dict,
            now: datetime) -> tuple[CctvRule | None, str | None]:
    """(the rule, None) to alert; (rule or None, the reason) not to."""
    if not zone.is_active:
        return None, "zone_off"
    rule = (_q(db, CctvRule).filter(CctvRule.zone_id == zone.id, CctvRule.event_type == data["type"],
                                   CctvRule.is_active == True).first())  # noqa: E712
    if rule is None:
        return None, "no_rule"
    approved = [str(v) for v in (src.approved_versions or [])]
    if approved and str((data.get("model") or {}).get("version") or "") not in approved:
        return rule, "model_not_approved"
    if (data.get("confidence") or 0) < rule.min_confidence:
        return rule, "low_confidence"
    if rule.when != "always":
        inside = _in_hours(zone, db.get(Location, zone.location_id), data["occurred_at"])
        if inside is not None and inside != (rule.when == "in_hours"):
            return rule, "outside_hours" if rule.when == "in_hours" else "inside_hours"
    recent = (_q(db, func.count(CctvEvent.id)).filter(CctvEvent.camera_id == cam.id,
                                                       CctvEvent.received_at >= now - timedelta(minutes=1)).scalar())
    if recent >= RATE_PER_MINUTE:
        return rule, "rate_limited"
    return rule, None


def ingest(db: Session, src: CctvSource, data: dict, pictures: list[bytes]) -> dict:
    """One event: kept once per (source, event_id); alerted, merged into an open alert, or kept as not alerted."""
    prior = _prior(db, src.id, data["event_id"])
    if prior is not None:
        return prior
    now = _now()
    if data["occurred_at"] < now - timedelta(hours=MAX_AGE_HOURS) or data["occurred_at"] > now + timedelta(minutes=5):
        raise _err("occurred_at", f"Not within the last {MAX_AGE_HOURS} hours")
    cam = (_q(db, CctvCamera).filter(CctvCamera.source_id == src.id, CctvCamera.source_ref == data["camera"],
                                     CctvCamera.is_active == True).first())  # noqa: E712
    if cam is None:
        src.refused_count = (src.refused_count or 0) + 1
        src.last_error = f"Unknown camera: {data['camera'][:60]}"
        db.commit()
        raise AppError(422, f"Unknown camera: {data['camera']}. Add it under CCTV Setup, Cameras.", code="unknown_camera")
    zone = db.get(CctvZone, cam.zone_id)
    src.last_seen_at, src.last_error = now, None
    _seen(db, cam, now)
    rule, reason = _decide(db, src, cam, zone, data, now)
    model = data.get("model") or {}
    alert, outcome = None, "not_alerted"
    if reason is None:
        alert = (_q(db, CctvAlert).filter(CctvAlert.camera_id == cam.id, CctvAlert.event_type == data["type"],
                                          CctvAlert.status.in_(OPEN),
                                          CctvAlert.last_seen_at >= data["occurred_at"] - timedelta(minutes=rule.dedupe_minutes))
                 .order_by(CctvAlert.id.desc()).first())
        if alert is not None:
            outcome = "merged"
            alert.repeat_count += 1
            alert.last_seen_at = max(alert.last_seen_at, data["occurred_at"])
            alert.confidence = max(alert.confidence or 0, data.get("confidence") or 0)
            alert.clip_url = alert.clip_url or data.get("clip_url")
        else:
            outcome = "alerted"
            alert = CctvAlert(location_id=cam.location_id, zone_id=zone.id, camera_id=cam.id, rule_id=rule.id,
                              source_id=src.id, event_type=data["type"], label=rule.label, severity=rule.severity,
                              confidence=data.get("confidence"), model_name=model.get("name"),
                              model_version=model.get("version"), occurred_at=data["occurred_at"], received_at=now,
                              last_seen_at=data["occurred_at"], clip_url=data.get("clip_url"))
            db.add(alert)
    ev = CctvEvent(source_id=src.id, event_id=data["event_id"], camera_id=cam.id, location_id=cam.location_id,
                   outcome=outcome, reason=reason, event_type=data["type"], confidence=data.get("confidence"),
                   model_name=model.get("name"), model_version=model.get("version"),
                   occurred_at=data["occurred_at"], received_at=now)
    db.add(ev)
    try:
        db.flush()
        if alert is not None:
            ev.alert_id = alert.id
            db.flush()
    except IntegrityError:
        db.rollback()
        prior = _prior(db, src.id, data["event_id"])
        if prior is not None:
            return prior
        raise
    noisy = reason == "rate_limited" and (cam.noisy_since is None or cam.noisy_since < now - timedelta(minutes=10))
    if noisy:
        cam.noisy_since = now
    written = []
    try:
        if alert is not None and pictures:
            have = {s for (s,) in _q(db, CctvEvidence.sha256).filter(CctvEvidence.alert_id == alert.id)}
            for raw in pictures:
                if len(have) >= MAX_PICTURES:
                    break
                sha = hashlib.sha256(raw).hexdigest()
                if sha in have:
                    continue
                rel = f"{alert.id}/{sha}.jpg"
                full = os.path.join(EVIDENCE_DIR, rel)
                existed = os.path.isfile(full)
                filestore.write(full, raw)
                if not existed:
                    written.append(full)
                db.add(CctvEvidence(alert_id=alert.id, event_ref=ev.id, path=rel, sha256=sha, size=len(raw),
                                    captured_at=data["occurred_at"]))
                have.add(sha)
        db.commit()
    except Exception:
        db.rollback()
        for f in written:
            _remove_file(f)
        raise
    if outcome == "alerted":
        z = db.get(CctvZone, alert.zone_id)
        site = db.get(Location, alert.location_id)
        _tell(db, _staff_of(db, alert.location_id), f"CCTV alert: {alert.label}",
              f"{z.name if z else ''}, {site.name if site else ''} ({alert.severity})", f"/cctv/alerts/{alert.id}")
    elif noisy:
        _tell(db, _staff_of(db, cam.location_id, supervisors_first=True), f"Camera sends too many events: {cam.name}",
              f"More than {RATE_PER_MINUTE} a minute; the extra ones are not alerted. Check the camera or its rules.",
              "/cctv?tab=dashboard")
    return _answer(ev)


def _seen(db: Session, cam: CctvCamera, now: datetime) -> None:
    """A heartbeat saying online, or any event: the camera works (an open outage ends)."""
    cam.last_seen_at = now
    if cam.offline_since is not None:
        for o in _q(db, CctvCameraOutage).filter(CctvCameraOutage.camera_id == cam.id,
                                                  CctvCameraOutage.ended_at.is_(None)):
            o.ended_at = now
        cam.offline_since = None
    cam.state, cam.last_error = "online", None


def _offline(db: Session, cam: CctvCamera, now: datetime, error: str | None, state: str = "offline") -> bool:
    """True when this starts an outage (supervisors are then told once)."""
    cam.state, cam.last_error = state, (error or None)
    if cam.offline_since is not None:
        return False
    cam.offline_since = now
    db.add(CctvCameraOutage(camera_id=cam.id, location_id=cam.location_id, started_at=now))
    return True


def heartbeat(db: Session, src: CctvSource, cameras: list[dict]) -> dict:
    now = _now()
    src.last_seen_at = now
    by_ref = {str(c["camera"]): c for c in cameras}
    found, went = set(), []
    for cam in _q(db, CctvCamera).filter(CctvCamera.source_id == src.id, CctvCamera.source_ref.in_(list(by_ref) or [""])):
        found.add(cam.source_ref)
        c = by_ref[cam.source_ref]
        if c.get("state") == "online":
            _seen(db, cam, now)
        elif _offline(db, cam, now, c.get("error"), "error" if c.get("state") == "error" else "offline"):
            went.append(cam)
    unknown = sorted(set(by_ref) - found)
    src.last_error = f"Unknown cameras in the heartbeat: {', '.join(unknown)[:200]}" if unknown else None
    db.commit()
    for cam in went:
        _tell(db, _staff_of(db, cam.location_id, supervisors_first=True), f"Camera offline: {cam.name}",
              (cam.last_error or "The detection service reports it offline.")[:300], "/cctv?tab=dashboard")
    return {"cameras": len(found), "unknown": unknown}


# ─────────────────────────────────────────────────────────────── the queue

def _names(db: Session, ids) -> dict[int, str]:
    ids = {i for i in ids if i}
    return {e.id: e.name for e in _q(db, Employee).filter(Employee.id.in_(ids))} if ids else {}


def _row(a: CctvAlert, zones: dict, sites: dict, cams: dict, names: dict) -> dict:
    return {"id": a.id, "status": a.status, "severity": a.severity, "label": a.label, "event_type": a.event_type,
            "zone": zones.get(a.zone_id), "site": sites.get(a.location_id), "location_id": a.location_id,
            "camera": cams.get(a.camera_id), "confidence": a.confidence, "occurred_at": _iso(a.occurred_at),
            "received_at": _iso(a.received_at), "last_seen_at": _iso(a.last_seen_at), "repeat_count": a.repeat_count,
            "assignee": names.get(a.assignee_id), "assignee_id": a.assignee_id, "legal_hold": a.legal_hold,
            "has_clip": bool(a.clip_url)}


def _maps(db: Session, rows: list[CctvAlert]) -> tuple[dict, dict, dict, dict]:
    zones = {z.id: z.name for z in _q(db, CctvZone).filter(CctvZone.id.in_({a.zone_id for a in rows} or {-1}))}
    sites = {s.id: s.name for s in _q(db, Location).filter(Location.id.in_({a.location_id for a in rows} or {-1}))}
    cams = {c.id: c.name for c in _q(db, CctvCamera).filter(CctvCamera.id.in_({a.camera_id for a in rows} or {-1}))}
    return zones, sites, cams, _names(db, {a.assignee_id for a in rows})


def alerts(db: Session, user: Employee, status: str | None = None, severity: str | None = None,
           site: int | None = None, zone: int | None = None, day_from: date | None = None,
           day_to: date | None = None, page: int = 1, size: int = 50) -> dict:
    lv = staff_or_403(db, user)
    sites = set(lv) if site is None else ({site} & set(lv))
    q = _q(db, CctvAlert).filter(CctvAlert.location_id.in_(sites or {-1}))
    if status == "open":
        q = q.filter(CctvAlert.status.in_(OPEN))
    elif status:
        q = q.filter(CctvAlert.status == status)
    if severity:
        q = q.filter(CctvAlert.severity == severity)
    if zone:
        q = q.filter(CctvAlert.zone_id == zone)
    if day_from:
        q = q.filter(CctvAlert.occurred_at >= datetime.combine(day_from, datetime.min.time()))
    if day_to:
        q = q.filter(CctvAlert.occurred_at < datetime.combine(day_to + timedelta(days=1), datetime.min.time()))
    total = q.count()
    order = [case({"new": 0, "escalated": 1, "acknowledged": 2}, value=CctvAlert.status, else_=3),
             case(_SEV, value=CctvAlert.severity, else_=0).desc(), CctvAlert.received_at.desc()]
    size = max(1, min(size, 100))
    rows = q.order_by(*order).offset((max(page, 1) - 1) * size).limit(size).all()
    zones, site_names, cams, names = _maps(db, rows)
    return {"total": total, "page": max(page, 1), "size": size,
            "rows": [_row(a, zones, site_names, cams, names) for a in rows],
            "sites": [{"id": i, "name": n, "level": lv[i]}
                      for i, n in sorted(((s.id, s.name) for s in _q(db, Location).filter(Location.id.in_(set(lv)))),
                                         key=lambda x: x[1])]}


def _alert(db: Session, user: Employee, alert_id: int, supervisor: bool = False) -> CctvAlert:
    a = _q(db, CctvAlert).filter(CctvAlert.id == alert_id).first()
    if a is None:
        staff_or_403(db, user)
        raise HTTPException(404, "Alert not found")
    need_site(db, user, a.location_id, supervisor)
    return a


def alert_view(db: Session, user: Employee, alert_id: int) -> dict:
    a = _alert(db, user, alert_id)
    zones, sites, cams, names = _maps(db, [a])
    evs = (_q(db, CctvEvent).filter(CctvEvent.alert_id == a.id).order_by(CctvEvent.id.desc()).limit(20).all())
    pics = _q(db, CctvEvidence).filter(CctvEvidence.alert_id == a.id).order_by(CctvEvidence.id).all()
    acts = _q(db, CctvAction).filter(CctvAction.alert_id == a.id).order_by(CctvAction.id).all()
    who = _names(db, {x.actor_id for x in acts} | {a.acknowledged_by, a.closed_by})
    staff = [{"id": e.id, "name": e.name} for e in sorted(_staff_of(db, a.location_id), key=lambda e: e.name)]
    return {**_row(a, zones, sites, cams, names), "clip_url": a.clip_url, "model_name": a.model_name,
            "model_version": a.model_version, "acknowledged_at": _iso(a.acknowledged_at),
            "acknowledged_by": who.get(a.acknowledged_by), "closed_at": _iso(a.closed_at), "closed_by": who.get(a.closed_by),
            "my_level": levels(db, user).get(a.location_id),
            "events": [{"event_id": e.event_id, "occurred_at": _iso(e.occurred_at), "confidence": e.confidence,
                        "outcome": e.outcome} for e in evs],
            "pictures": [{"id": p.id, "size": p.size, "captured_at": _iso(p.captured_at), "removed": p.purged_at is not None,
                          "checking": p.purged_at is None and filestore.is_held(os.path.join(EVIDENCE_DIR, p.path))}
                         for p in pics],
            "actions": [{"action": x.action, "note": x.note, "by": who.get(x.actor_id), "at": _iso(x.at)} for x in acts],
            "staff": staff}


# action: (states it may start from, the new state or None, note required, supervisor only)
ACTIONS = {
    "acknowledge":    (("new", "escalated"), "acknowledged", False, False),
    "assign":         (OPEN, None, False, False),
    "note":           (None, None, True, False),
    "escalate":       (("new", "acknowledged"), "escalated", False, False),
    "resolve":        (OPEN, "resolved", True, False),
    "false-positive": (OPEN, "false_positive", True, False),
    "reopen":         (("resolved", "false_positive"), "acknowledged", True, True),
    "hold":           (None, None, True, True),
    "release":        (None, None, True, True),
}


def act(db: Session, user: Employee, alert_id: int, action: str, note: str | None = None,
        assignee_id: int | None = None, request=None) -> dict:
    if action not in ACTIONS:
        raise HTTPException(404, "Unknown action")
    starts, to, needs_note, sup = ACTIONS[action]
    a = _alert(db, user, alert_id, supervisor=sup)
    note = (note or "").strip() or None
    if needs_note and (not note or len(note) < 3):
        raise _err("note", "Write a short note (3 characters or more)")
    if starts is not None and a.status not in starts:
        raise HTTPException(409, f"This alert is {a.status.replace('_', ' ')}: it can't be done now")
    if action == "acknowledge" and a.status == "escalated" and levels(db, user).get(a.location_id) != "supervisor":
        raise HTTPException(403, "An escalated alert is acknowledged by a supervisor")
    if action in ("hold", "release") and a.legal_hold == (action == "hold"):
        raise HTTPException(409, "Already on legal hold" if action == "hold" else "Not on legal hold")
    now = _now()
    values: dict = {}
    if to is not None:
        values["status"] = to
    if action == "acknowledge" or (action == "assign" and a.status == "new"):
        values.update(status="acknowledged", acknowledged_at=a.acknowledged_at or now,
                      acknowledged_by=a.acknowledged_by or user.id)
    if action == "assign":
        if not assignee_id or assignee_id not in {e.id for e in _staff_of(db, a.location_id)}:
            raise _err("assignee_id", "Choose CCTV staff of this site")
        values["assignee_id"] = assignee_id
    if to in ("resolved", "false_positive"):
        values.update(closed_at=now, closed_by=user.id)
    if action == "reopen":
        values.update(closed_at=None, closed_by=None)
    if action in ("hold", "release"):
        values["legal_hold"] = action == "hold"
    if values:
        n = (_q(db, CctvAlert).filter(CctvAlert.id == a.id, CctvAlert.status == a.status)
             .update(values, synchronize_session="fetch"))
        if n == 0:
            db.rollback()
            raise HTTPException(409, "Someone changed this alert just now: look again")
    db.add(CctvAction(alert_id=a.id, actor_id=user.id, action=action, note=note, at=now))
    db.commit()
    db.refresh(a)
    link = f"/cctv/alerts/{a.id}"
    if action == "escalate":
        _tell(db, [e for e in _staff_of(db, a.location_id, supervisors_first=True) if e.id != user.id],
              f"CCTV alert escalated: {a.label}", f"By {user.name}." + (f" {note}" if note else ""), link)
    elif action == "assign" and assignee_id != user.id:
        _tell(db, [e for e in _staff_of(db, a.location_id) if e.id == assignee_id],
              f"CCTV alert for you: {a.label}", f"Assigned by {user.name}.", link)
    if action in ("hold", "release", "reopen"):
        log_action(db, f"cctv_alert_{action}", user.id, {"alert_id": a.id, "note": note}, request=request,
                   resource_type="cctv_alert", resource_id=a.id)
    return alert_view(db, user, a.id)


# ─────────────────────────────────────────────────────────────── evidence

def _remove_file(full: str) -> None:
    for f in (full, full + filestore.HELD):
        if os.path.isfile(f):
            try:
                os.remove(f)
            except OSError as e:
                log.warning("cctv: could not delete a picture: %s", e)


def _read_checked(db: Session, ev: CctvEvidence) -> bytes:
    if ev.purged_at is not None:
        raise HTTPException(410, "This picture was removed after the zone's keeping time")
    full = os.path.join(EVIDENCE_DIR, ev.path)
    if filestore.is_held(full):
        raise AppError(409, "This picture is waiting for its virus check: try again in a few minutes",
                       code="evidence_held")
    try:
        raw = filestore.read(full)
    except HTTPException as e:
        if e.status_code == 404:
            raw = None
        else:
            raise
    except Exception:  # noqa: BLE001  (it does not open with our key: changed)
        raw = b""
    if raw is None or hashlib.sha256(raw).hexdigest() != ev.sha256:
        log_action(db, "cctv_evidence_changed", None, {"evidence_id": ev.id, "alert_id": ev.alert_id,
                                                       "missing": raw is None},
                   resource_type="cctv_alert", resource_id=ev.alert_id)
        raise AppError(409, "This picture does not match the one received. Tell your supervisor.",
                       code="evidence_changed")
    return raw


def _watermark(raw: bytes, mark: str) -> bytes:
    from app.services.letter_view import watermark
    with Image.open(io.BytesIO(raw)) as im:
        out = watermark(im, mark).convert("RGB")
    buf = io.BytesIO()
    out.save(buf, "JPEG", quality=85)
    return buf.getvalue()


def _mark(user: Employee, a: CctvAlert) -> str:
    return f"{user.name} - {_now():%d %b %Y %H:%M} UTC - CCTV alert {a.id}"


def _ip(request) -> str | None:
    return (request.client.host if request is not None and request.client else None)


def evidence_jpeg(db: Session, user: Employee, evidence_id: int, request=None) -> bytes:
    ev = _q(db, CctvEvidence).filter(CctvEvidence.id == evidence_id).first()
    if ev is None:
        staff_or_403(db, user)
        raise HTTPException(404, "Picture not found")
    a = _alert(db, user, ev.alert_id)
    jpeg = _watermark(_read_checked(db, ev), _mark(user, a))
    db.add(CctvEvidenceAccess(evidence_id=ev.id, actor_id=user.id, action="view", ip=_ip(request)))
    db.commit()
    return jpeg


def export_zip(db: Session, user: Employee, alert_id: int, reason: str, request=None) -> tuple[bytes, str]:
    a = _alert(db, user, alert_id, supervisor=True)
    reason = (reason or "").strip()
    if len(reason) < 3:
        raise _err("reason", "Write why it is exported (3 characters or more)")
    view = alert_view(db, user, a.id)
    mark, files = _mark(user, a), []
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for ev in _q(db, CctvEvidence).filter(CctvEvidence.alert_id == a.id, CctvEvidence.purged_at.is_(None)):
            marked = _watermark(_read_checked(db, ev), mark)
            name = f"picture-{ev.id}.jpg"
            z.writestr(name, marked)
            files.append({"file": name, "original_sha256": ev.sha256,
                          "file_sha256": hashlib.sha256(marked).hexdigest(), "captured_at": _iso(ev.captured_at)})
            db.add(CctvEvidenceAccess(evidence_id=ev.id, actor_id=user.id, action="export", ip=_ip(request)))
        z.writestr("alert.json", json.dumps({k: v for k, v in view.items() if k not in ("staff", "my_level")},
                                            indent=2, ensure_ascii=False))
        z.writestr("manifest.json", json.dumps({"alert_id": a.id, "exported_by": user.name, "exported_at": _iso(_now()),
                                                "reason": reason, "files": files}, indent=2, ensure_ascii=False))
    db.add(CctvAction(alert_id=a.id, actor_id=user.id, action="export", note=reason[:500], at=_now()))
    db.commit()
    log_action(db, "cctv_evidence_exported", user.id, {"alert_id": a.id, "files": len(files)}, request=request,
               resource_type="cctv_alert", resource_id=a.id)
    return buf.getvalue(), f"cctv-alert-{a.id}.zip"


# ─────────────────────────────────────────────────────────────── jobs

def run_minutely(db: Session, now: datetime | None = None) -> dict:
    """Escalate new high / critical alerts nobody acknowledged; mark silent cameras offline."""
    now = now or _now()
    late = (_q(db, CctvAlert).filter(CctvAlert.status == "new", CctvAlert.severity.in_(("high", "critical")),
                                     CctvAlert.received_at <= now - timedelta(minutes=ESCALATE_MINUTES),
                                     CctvAlert.escalation_sent_at.is_(None)).all())
    for a in late:
        a.escalation_sent_at = now
    silent = (_q(db, CctvCamera).filter(CctvCamera.is_active == True, CctvCamera.offline_since.is_(None),  # noqa: E712
                                        CctvCamera.last_seen_at.isnot(None),
                                        CctvCamera.last_seen_at < now - timedelta(minutes=OFFLINE_MINUTES)).all())
    went = [c for c in silent if _offline(db, c, now, f"Nothing from it for {OFFLINE_MINUTES} minutes")]
    db.commit()
    for a in late:
        _tell(db, _staff_of(db, a.location_id, supervisors_first=True), f"CCTV alert waiting: {a.label}",
              f"Not acknowledged after {ESCALATE_MINUTES} minutes ({a.severity}).", f"/cctv/alerts/{a.id}")
    for c in went:
        _tell(db, _staff_of(db, c.location_id, supervisors_first=True), f"Camera offline: {c.name}",
              c.last_error or "", "/cctv?tab=dashboard")
    return {"escalated": len(late), "offline": len(went)}


def purge_evidence(db: Session, now: datetime | None = None) -> int:
    """Pictures past their zone's days are removed (the row and its hash stay); open and held alerts keep theirs.
    Files with no row (a write whose commit failed) go after a day."""
    now = now or _now()
    n = 0
    rows = (_q(db, CctvEvidence).join(CctvAlert, CctvAlert.id == CctvEvidence.alert_id)
            .outerjoin(CctvZone, CctvZone.id == CctvAlert.zone_id)
            .filter(CctvEvidence.purged_at.is_(None), CctvAlert.legal_hold == False,  # noqa: E712
                    CctvAlert.status.notin_(OPEN))
            .with_entities(CctvEvidence, CctvZone.retention_days).all())
    for ev, days in rows:
        if ev.created_at > now - timedelta(days=days or 30):
            continue
        _remove_file(os.path.join(EVIDENCE_DIR, ev.path))
        ev.purged_at = now
        n += 1
    db.commit()
    known = {p for (p,) in _q(db, CctvEvidence.path).filter(CctvEvidence.purged_at.is_(None))}
    if os.path.isdir(EVIDENCE_DIR):
        for root, _dirs, files in os.walk(EVIDENCE_DIR):
            for f in files:
                if f.endswith(filestore.HELD) or f.startswith(".tmp-"):
                    continue
                full = os.path.join(root, f)
                rel = os.path.relpath(full, EVIDENCE_DIR).replace(os.sep, "/")
                if rel not in known and os.path.getmtime(full) < time.time() - 86400:
                    _remove_file(full)
    return n


# ─────────────────────────────────────────────────────────────── setup (HR)

def _visible_site(db: Session, location_id: int) -> Location:
    loc = db.query(Location).filter(Location.id == location_id).first()   # HR's company scope applies
    if loc is None or not loc.is_active:
        raise _err("location_id", "Choose an active site you look after")
    return loc


def _get(db: Session, model, oid: int, what: str):
    row = db.query(model).filter(model.id == oid).first()               # scoped for HR
    if row is None:
        raise HTTPException(404, f"{what} not found")
    return row


def _site_names(db: Session, ids) -> dict:
    ids = {i for i in ids if i}
    return {s.id: s.name for s in db.query(Location).filter(Location.id.in_(ids))} if ids else {}


def zone_view(z: CctvZone, sites: dict, names: dict) -> dict:
    return {"id": z.id, "location_id": z.location_id, "site": sites.get(z.location_id), "code": z.code, "name": z.name,
            "kind": z.kind, "purpose": z.purpose, "owner_id": z.owner_id, "owner": names.get(z.owner_id),
            "retention_days": z.retention_days, "hours": z.hours, "is_active": z.is_active}


def setup_list(db: Session) -> dict:
    zones = db.query(CctvZone).order_by(CctvZone.location_id, CctvZone.name).all()
    cams = db.query(CctvCamera).order_by(CctvCamera.name).all()
    rules = db.query(CctvRule).order_by(CctvRule.zone_id, CctvRule.event_type).all()
    srcs = db.query(CctvSource).order_by(CctvSource.name).all()
    staff = db.query(CctvStaff).all()
    sites = _site_names(db, {z.location_id for z in zones} | {s.location_id for s in staff})
    names = _names(db, {z.owner_id for z in zones} | {s.employee_id for s in staff})
    zname = {z.id: z.name for z in zones}
    sname = {s.id: s.name for s in srcs}
    return {
        "zones": [zone_view(z, sites, names) for z in zones],
        "cameras": [{"id": c.id, "name": c.name, "source_id": c.source_id, "source": sname.get(c.source_id),
                     "source_ref": c.source_ref, "zone_id": c.zone_id, "zone": zname.get(c.zone_id),
                     "vms_channel": c.vms_channel, "state": c.state, "last_error": c.last_error,
                     "last_seen_at": _iso(c.last_seen_at), "is_active": c.is_active} for c in cams],
        "rules": [{"id": r.id, "zone_id": r.zone_id, "zone": zname.get(r.zone_id), "event_type": r.event_type,
                   "label": r.label, "min_confidence": r.min_confidence, "severity": r.severity, "when": r.when,
                   "dedupe_minutes": r.dedupe_minutes, "is_active": r.is_active} for r in rules],
        "sources": [source_view(s) for s in srcs],
        "staff": [{"id": s.id, "employee_id": s.employee_id, "name": names.get(s.employee_id),
                   "location_id": s.location_id, "site": sites.get(s.location_id), "level": s.level,
                   "granted_at": _iso(s.granted_at)} for s in staff],
        "kinds": list(ZONE_KINDS), "severities": list(SEVERITIES), "when": list(WHEN), "levels": list(LEVELS),
    }


def source_view(s: CctvSource) -> dict:
    return {"id": s.id, "entity_id": s.entity_id, "name": s.name, "approved_versions": s.approved_versions or [],
            "is_active": s.is_active, "last_seen_at": _iso(s.last_seen_at), "last_error": s.last_error,
            "refused_count": s.refused_count}


def _audit(db: Session, hr: Employee, action: str, details: dict, request=None, rid=None) -> None:
    log_action(db, action, hr.id, details, request=request, resource_type="cctv_setup", resource_id=rid)


def _check_hours(hours: dict | None) -> dict | None:
    if not hours:
        return None
    ok = all(isinstance(hours.get(k), str) and len(hours[k]) == 5 and hours[k][2] == ":" for k in ("start", "end"))
    days = hours.get("days") or list(range(7))
    if not ok or not isinstance(days, list) or any(d not in range(7) for d in days):
        raise _err("hours", 'Hours like {"start": "09:00", "end": "18:00", "days": [0, 1, 2, 3, 4, 5]}')
    return {"start": hours["start"], "end": hours["end"], "days": sorted(set(days))}


def save_zone(db: Session, hr: Employee, zid: int | None, data: dict, request=None) -> dict:
    z = _get(db, CctvZone, zid, "Zone") if zid else CctvZone()
    if not zid or "location_id" in data:
        z.location_id = _visible_site(db, data["location_id"]).id
    for k in ("code", "name", "kind", "purpose", "owner_id", "retention_days", "is_active"):
        if k in data:
            setattr(z, k, data[k])
    if "hours" in data:
        z.hours = _check_hours(data["hours"])
    if not zid:
        db.add(z)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "A zone with this code is already at this site") from None
    db.query(CctvCamera).filter(CctvCamera.zone_id == z.id).update({"location_id": z.location_id})
    db.query(CctvRule).filter(CctvRule.zone_id == z.id).update({"location_id": z.location_id})
    db.commit()
    _audit(db, hr, "cctv_zone_saved", {"zone": z.name, "site_id": z.location_id}, request, z.id)
    return zone_view(z, _site_names(db, {z.location_id}), _names(db, {z.owner_id}))


def _in_use(db: Session, *checks) -> None:
    if any(db.query(q.exists()).scalar() for q in checks):
        raise HTTPException(409, "It is in use: switch it off instead")


def delete_zone(db: Session, hr: Employee, zid: int, request=None) -> None:
    z = _get(db, CctvZone, zid, "Zone")
    _in_use(db, _q(db, CctvCamera).filter(CctvCamera.zone_id == z.id), _q(db, CctvAlert).filter(CctvAlert.zone_id == z.id))
    db.query(CctvRule).filter(CctvRule.zone_id == z.id).delete()
    db.delete(z)
    db.commit()
    _audit(db, hr, "cctv_zone_deleted", {"zone": z.name}, request, zid)


def save_source(db: Session, hr: Employee, sid: int | None, data: dict, request=None) -> dict:
    from app.models.org import LegalEntity
    s = _get(db, CctvSource, sid, "Detection source") if sid else CctvSource(created_by=hr.id)
    secret = None
    if not sid:
        ent = db.query(LegalEntity).filter(LegalEntity.id == data.get("entity_id")).first()
        if ent is None:
            raise _err("entity_id", "Choose a company you look after")
        s.entity_id = ent.id
        secret = secrets.token_urlsafe(32)
        s.secret_enc = secretbox.seal(secret)
        s.approved_versions = []
    for k in ("name", "is_active"):
        if k in data:
            setattr(s, k, data[k])
    if "approved_versions" in data:
        s.approved_versions = sorted({str(v).strip() for v in (data["approved_versions"] or []) if str(v).strip()})
    if not sid:
        db.add(s)
    db.commit()
    _audit(db, hr, "cctv_source_saved", {"source": s.name, "made": not sid}, request, s.id)
    return {**source_view(s), **({"secret": secret} if secret else {})}


def rotate_source(db: Session, hr: Employee, sid: int, request=None) -> dict:
    s = _get(db, CctvSource, sid, "Detection source")
    secret = secrets.token_urlsafe(32)
    s.secret_enc = secretbox.seal(secret)
    db.commit()
    _audit(db, hr, "cctv_source_secret_rotated", {"source": s.name}, request, s.id)
    return {**source_view(s), "secret": secret}


def delete_source(db: Session, hr: Employee, sid: int, request=None) -> None:
    s = _get(db, CctvSource, sid, "Detection source")
    _in_use(db, _q(db, CctvCamera).filter(CctvCamera.source_id == s.id), _q(db, CctvEvent).filter(CctvEvent.source_id == s.id))
    db.delete(s)
    db.commit()
    _audit(db, hr, "cctv_source_deleted", {"source": s.name}, request, sid)


def save_camera(db: Session, hr: Employee, cid: int | None, data: dict, request=None) -> dict:
    c = _get(db, CctvCamera, cid, "Camera") if cid else CctvCamera()
    src = _get(db, CctvSource, data.get("source_id", c.source_id), "Detection source")
    zone = _get(db, CctvZone, data.get("zone_id", c.zone_id), "Zone")
    site = _visible_site(db, zone.location_id)
    if site.entity_id is not None and site.entity_id != src.entity_id:
        raise _err("zone_id", "The zone's site belongs to another company than the detection source")
    c.source_id, c.zone_id, c.location_id = src.id, zone.id, zone.location_id
    for k in ("name", "source_ref", "vms_channel", "is_active"):
        if k in data:
            setattr(c, k, data[k])
    if not cid:
        db.add(c)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "This detection source already has a camera with this name") from None
    _audit(db, hr, "cctv_camera_saved", {"camera": c.name, "zone": zone.name}, request, c.id)
    return {"id": c.id, "name": c.name, "source_id": c.source_id, "source_ref": c.source_ref, "zone_id": c.zone_id,
            "vms_channel": c.vms_channel, "is_active": c.is_active}


def delete_camera(db: Session, hr: Employee, cid: int, request=None) -> None:
    c = _get(db, CctvCamera, cid, "Camera")
    _in_use(db, _q(db, CctvAlert).filter(CctvAlert.camera_id == c.id))
    db.delete(c)
    db.commit()
    _audit(db, hr, "cctv_camera_deleted", {"camera": c.name}, request, cid)


def save_rule(db: Session, hr: Employee, rid: int | None, data: dict, request=None) -> dict:
    r = _get(db, CctvRule, rid, "Rule") if rid else CctvRule()
    zone = _get(db, CctvZone, data.get("zone_id", r.zone_id), "Zone")
    r.zone_id, r.location_id = zone.id, zone.location_id
    for k in ("event_type", "label", "min_confidence", "severity", "when", "dedupe_minutes", "is_active"):
        if k in data:
            setattr(r, k, data[k])
    if r.when != "always" and not (zone.hours or {}).get("start"):
        raise _err("when", "Set the zone's hours first, or choose Always")
    if not rid:
        db.add(r)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "This zone already has a rule for this event type") from None
    _audit(db, hr, "cctv_rule_saved", {"zone": zone.name, "event_type": r.event_type}, request, r.id)
    return {"id": r.id, "zone_id": r.zone_id, "event_type": r.event_type, "label": r.label,
            "min_confidence": r.min_confidence, "severity": r.severity, "when": r.when,
            "dedupe_minutes": r.dedupe_minutes, "is_active": r.is_active}


def delete_rule(db: Session, hr: Employee, rid: int, request=None) -> None:
    r = _get(db, CctvRule, rid, "Rule")
    db.delete(r)
    db.commit()
    _audit(db, hr, "cctv_rule_deleted", {"event_type": r.event_type}, request, rid)


def save_staff(db: Session, hr: Employee, data: dict, request=None) -> dict:
    """A CCTV role at a site (made again: the level changes). Never one's own; only people and sites in scope."""
    emp = db.query(Employee).filter(Employee.id == data["employee_id"]).first()   # scoped for HR
    if emp is None or not emp.is_active:
        raise _err("employee_id", "Choose an active person you look after")
    if emp.id == hr.id:
        raise HTTPException(403, "Another HR person gives you a CCTV role")
    site = _visible_site(db, data["location_id"])
    row = (db.query(CctvStaff).filter(CctvStaff.employee_id == emp.id, CctvStaff.location_id == site.id).first())
    before = row.level if row else None
    if row is None:
        row = CctvStaff(employee_id=emp.id, location_id=site.id)
        db.add(row)
    row.level, row.granted_by, row.granted_at = data["level"], hr.id, _now()
    db.commit()
    _audit(db, hr, "cctv_role_granted", {"employee_id": emp.id, "name": emp.name, "site_id": site.id,
                                         "level": row.level, "before": before}, request, row.id)
    return {"id": row.id, "employee_id": emp.id, "name": emp.name, "location_id": site.id, "site": site.name,
            "level": row.level, "granted_at": _iso(row.granted_at)}


def delete_staff(db: Session, hr: Employee, staff_id: int, request=None) -> None:
    row = _get(db, CctvStaff, staff_id, "CCTV role")
    db.delete(row)
    db.commit()
    _audit(db, hr, "cctv_role_removed", {"employee_id": row.employee_id, "site_id": row.location_id,
                                         "level": row.level}, request, staff_id)


# ─────────────────────────────────────────────────────────────── dashboard

def _median(values: list[float]) -> float | None:
    return round(statistics.median(values), 1) if values else None


def dashboard(db: Session, user: Employee, day_from: date, day_to: date, site: int | None = None) -> dict:
    lv = staff_or_403(db, user)
    sites = set(lv) if site is None else ({site} & set(lv))
    start = datetime.combine(day_from, datetime.min.time())
    end = min(datetime.combine(day_to + timedelta(days=1), datetime.min.time()), _now())
    rows = (_q(db, CctvAlert).filter(CctvAlert.location_id.in_(sites or {-1}), CctvAlert.received_at >= start,
                                     CctvAlert.received_at < end).all())
    zones, site_names, cams, _ = _maps(db, rows)

    def count(key):
        out: dict = {}
        for a in rows:
            k = key(a)
            out[k] = out.get(k, 0) + 1
        return sorted(({"key": k, "count": v} for k, v in out.items()), key=lambda x: -x["count"])

    closed = [a for a in rows if a.status in ("resolved", "false_positive")]
    acks = [(a.acknowledged_at - a.received_at).total_seconds() / 60 for a in rows if a.acknowledged_at]
    done = [(a.closed_at - a.received_at).total_seconds() / 60 for a in closed if a.closed_at]
    outcomes = dict(_q(db, CctvEvent.outcome, func.count(CctvEvent.id))
                    .filter(CctvEvent.location_id.in_(sites or {-1}), CctvEvent.received_at >= start,
                            CctvEvent.received_at < end).group_by(CctvEvent.outcome).all())
    span = max((end - start).total_seconds(), 1)
    cameras = []
    for c in _q(db, CctvCamera).filter(CctvCamera.location_id.in_(sites or {-1}), CctvCamera.is_active == True):  # noqa: E712
        down = 0.0
        for o in _q(db, CctvCameraOutage).filter(CctvCameraOutage.camera_id == c.id,
                                                  CctvCameraOutage.started_at < end,
                                                  (CctvCameraOutage.ended_at.is_(None)) | (CctvCameraOutage.ended_at > start)):
            down += (min(o.ended_at or end, end) - max(o.started_at, start)).total_seconds()
        cameras.append({"id": c.id, "name": c.name, "state": c.state, "last_seen_at": _iso(c.last_seen_at),
                        "uptime": round(100 * (1 - down / span), 1)})
    open_now = _q(db, func.count(CctvAlert.id)).filter(CctvAlert.location_id.in_(sites or {-1}),
                                                       CctvAlert.status.in_(OPEN)).scalar()
    return {"from": day_from.isoformat(), "to": day_to.isoformat(), "total": len(rows), "open_now": open_now,
            "by_status": count(lambda a: a.status), "by_severity": count(lambda a: a.severity),
            "by_type": count(lambda a: a.label), "by_zone": count(lambda a: zones.get(a.zone_id) or "-"),
            "by_site": count(lambda a: site_names.get(a.location_id) or "-"),
            "median_ack_minutes": _median(acks), "median_close_minutes": _median(done),
            "false_positive_rate": round(100 * sum(a.status == "false_positive" for a in closed) / len(closed), 1)
            if closed else None,
            "events": {k: int(outcomes.get(k, 0)) for k in ("alerted", "merged", "not_alerted")},
            "cameras": sorted(cameras, key=lambda x: x["uptime"])}
