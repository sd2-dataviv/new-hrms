"""One identification from a face model, turned into a punch (2026-11-24).

Two ways in, one rule:
  - the webhook POST /api/attendance/detected (a model that posts to this HRMS, the older way)
  - the live link (services/model_link.py): this HRMS keeps a WebSocket open on the model's /ws/detections

process(db, server, d, via=...) does what the webhook always did: the camera (its site and entry / exit),
watch-only cameras, the liveness check, the face picture, another site's camera, record_sighting.
A person this HRMS doesn't know: through the webhook as before (Not matched, or created when
CAMERA_AUTO_CREATE_EMPLOYEES); through the link, which also carries other companies' people, only an
e-mail in one of this company's domains goes to Not matched, anyone else is skipped.
"""
from __future__ import annotations

import os
import secrets
from datetime import datetime, timedelta

from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import hash_password
from app.models.device import UnmatchedFace
from app.models.employee import Employee
from app.services import device_service, liveness, location_service
from app.services.attendance_punch import PunchExtra, punch_context, record_sighting

MAX_SEEN_AGE = timedelta(hours=48)       # the model keeps unidentified faces for a day; older is not a punch
CLOCK_DRIFT = timedelta(minutes=5)       # the model's clock may run a little ahead of this server's
MIN_SCORE = 0.45                         # the default bar; §77: liveness.match_for (setting, camera override)


def _outside_server(db: Session, server, employee: Employee) -> bool:
    """A plant's face server punches its own entities' people only (another site of theirs is flagged)."""
    from app.models.location import Location
    from app.services import org_scope
    ids = list(getattr(server, "location_ids", None) or []) if server is not None else []
    if not ids:
        return False
    ents = {loc.entity_id for loc in db.query(Location).execution_options(skip_scope=True).filter(Location.id.in_(ids))}
    ent = org_scope.entity_of(db, employee)
    return ent is not None and None not in ents and ent.id not in ents


class SeenAtError(ValueError):
    pass


def parse_seen_at(value: str | None) -> datetime | None:
    """`seen_at` as an aware datetime (None = now). SeenAtError if unusable, in the future or too old."""
    if not value:
        return None
    try:
        seen = datetime.fromisoformat(value)
    except ValueError:
        seen = None
    if seen is None or seen.tzinfo is None:
        raise SeenAtError("seen_at must be an ISO 8601 time with its UTC offset, e.g. 2026-10-26T09:05:12+05:30")
    now = location_service.utc_now()
    if seen > now + CLOCK_DRIFT:
        raise SeenAtError("seen_at is in the future")
    if seen < now - MAX_SEEN_AGE:
        raise SeenAtError(f"seen_at is more than {MAX_SEEN_AGE.total_seconds() / 3600:.0f} hours ago")
    return min(seen, now)


def company_domains(db: Session) -> set[str]:
    """The e-mail domains of this company's active people (dataviv.in, ...)."""
    return {e.split("@", 1)[1].lower() for (e,) in db.query(Employee.email).execution_options(skip_scope=True)
            .filter(Employee.is_active == True, Employee.email.isnot(None)) if e and "@" in e}  # noqa: E712


def process(db: Session, server, d: dict, *, via: str = "webhook", seen_at: datetime | None = None,
            domains: set[str] | None = None) -> dict:
    """d: email, name, camera_id, camera_name, liveness, photo. `seen_at` already parsed (None = now).
    via "webhook" or "link". Returns the webhook's answer (recorded / punch / reason ...)."""
    email = (d.get("email") or "").strip().lower()
    score = d.get("score")
    camera = device_service.camera_for(db, server, d.get("camera_id"))
    need = liveness.match_for(db, camera)
    if score is not None and score < need:
        return {"recorded": False, "reason": f"Match too low ({score:.2f}, needs {need:.2f})", "email": email}
    if camera is not None and camera.direction == "watch":
        return {"recorded": False, "reason": f"{camera.name} is a watch-only camera", "email": email}

    employee = device_service.employee_for_email(db, email)
    if employee is None and via == "link":
        domain = email.split("@", 1)[1] if "@" in email else ""
        ours = domain in (domains if domains is not None else company_domains(db))
        from app.services import face_options
        if face_options.unknown_faces(db) == "off" or not ours:
            return {"recorded": False, "skipped": True, "reason": "not one of this company's people", "email": email}
    # A face that failed the liveness check (a photo or a screen held up to the camera) in "block" mode:
    # nothing recorded, nobody created, HR told.
    verdict = liveness.judge(db, d.get("liveness"))
    if verdict.blocked:
        if employee is not None:
            liveness.alert_hr(db, employee, f"Refused on a CCTV camera: {liveness.BLOCK_TEXT}")
        return {"recorded": False, "refused": True, "reason": verdict.message, "email": email}
    created = False
    if employee is None:
        if via == "link" or not settings.CAMERA_AUTO_CREATE_EMPLOYEES:
            # Phase 7 A: no silent new employees; HR links the face (Devices -> Not matched)
            photo = device_service.save_photo(d.get("photo"), "unmatched")
            db.add(UnmatchedFace(email=email, name=d.get("name"), camera_id=camera.id if camera else None,
                                 location_id=camera.location_id if camera else None,
                                 seen_at=seen_at or location_service.utc_now(), photo_path=photo))
            db.commit()
            return {"recorded": False, "reason": "No employee has this e-mail: waiting on Devices -> Not matched",
                    "email": email}
        employee = Employee(
            name=d.get("name") or email.split("@")[0],
            email=email,
            hashed_password=hash_password(secrets.token_urlsafe(16)),
            join_date=location_service.joining_today(),           # roadmap 22
            role="employee",
            is_active=True,
            profile_complete=False,
        )
        db.add(employee)
        db.commit()
        db.refresh(employee)
        created = True

    if not created and _outside_server(db, server, employee):
        return {"recorded": False, "reason": "Not one of this face server's companies' people", "email": email}
    from app.services import timesheet_service
    ctx = punch_context(db, employee, seen_at)
    if timesheet_service.is_locked(db, employee.id, ctx.day):
        return {"recorded": False, "reason": f"{ctx.day:%B %Y} is signed off for {employee.name}", "email": email}
    flags = list(verdict.flags)
    if camera is not None and camera.location_id and not employee.multi_site:
        home = location_service.location_for(db, employee)
        if home is not None and home.id != camera.location_id:
            flags.append(("other_site", f"Seen on {camera.name}, a camera at another site"))
    photo = device_service.save_photo(d.get("photo"), f"e{employee.id}")
    result = record_sighting(db, employee, seen_at, ctx=ctx,
                             direction=device_service.direction_of(camera.direction) if camera else None,
                             device_id=(camera.name if camera else d.get("camera_name")),
                             face_score=d.get("score"),
                             extra=PunchExtra(flags=flags, liveness_score=d.get("liveness"),
                                              camera_id=camera.id if camera else None,
                                              location_id=camera.location_id if camera else None,
                                              photo_path=photo))
    if photo and result.get("duplicate"):
        os.remove(photo)                 # a repeat within the de-duplication window: nothing new kept
    result["created"] = created          # was the employee auto-registered just now?
    result["identified_later"] = seen_at is not None
    result["camera"] = camera.name if camera else None
    return result
