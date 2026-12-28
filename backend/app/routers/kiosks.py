"""
Shared tablet kiosks (Phase 4 B).

HR (HR Head):
  GET    /kiosks                    the kiosks, their site and status
  POST   /kiosks                    add one: {name, location_id} -> a 6-digit pairing code
  POST   /kiosks/{id}/code          a new pairing code (the tablet paired now stops working)
  PUT    /kiosks/{id}               rename / move to another site
  POST   /kiosks/{id}/revoke        unpair: its token stops working at once
  DELETE /kiosks/{id}

The tablet (header X-Kiosk-Token; no employee signs in, so this works in
the HR-only portal too):
  POST /kiosk/pair                  {code} -> {token}
  GET  /kiosk/me                    its name, site and geofence
  POST /kiosk/identify              a camera frame -> who it is, their allowed punches, a ticket
  POST /kiosk/punch                 {ticket, kind, GPS} -> the punch, at the kiosk's site
  POST /kiosk/offline               a photo taken while offline, sent later -> a sighting

Every punch is judged by the tablet's own GPS against the site's geofence. An
employee of another site is recorded but flagged. A person is punched at most
once a minute per kiosk.
"""
import asyncio
from datetime import timedelta
from typing import Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.core.dependencies import require_admin
from app.core.rate_limit import limiter
from app.models.attendance import AttendancePunch
from app.models.employee import Employee
from app.models.kiosk import KioskDevice
from app.models.location import Location
from app.services import face_model, geofence, kiosk_service, liveness, location_service, offline_punch, selfie_photos
from app.services.attendance_punch import (
    EXPLICIT_KINDS,
    KIND_LABEL,
    PunchExtra,
    fits,
    punch_context,
    record_punch,
    record_sighting,
    replay,
    sighting_slot,
)
from app.services.audit_service import log_action
from app.services.timesheet_service import ensure_unlocked

admin_router = APIRouter(prefix="/kiosks", tags=["Kiosks"])
device_router = APIRouter(prefix="/kiosk", tags=["Kiosk device"])

MIN_SCORE = 0.45                 # as /face/checkin
COOLDOWN = timedelta(seconds=60)
ALERT_EVERY = timedelta(minutes=10)
_spoof_alerted: dict = {}        # (kiosk id, employee id) -> when HR was last told
MAX_FRAME_BYTES = 4 * 1024 * 1024


# ─────────────────────────────────────────────────────────────── HR

class KioskIn(BaseModel):
    name: str = Field(..., min_length=2, max_length=60)
    location_id: int

    @field_validator("name")
    @classmethod
    def _name(cls, v):
        from app.schemas.employee import check_person_name
        return check_person_name(v)


class KioskUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=2, max_length=60)
    location_id: Optional[int] = None

    @field_validator("name")
    @classmethod
    def _name(cls, v):
        from app.schemas.employee import check_person_name
        return check_person_name(v)


def _kiosk_or_404(db: Session, kiosk_id: int) -> KioskDevice:
    k = db.get(KioskDevice, kiosk_id)
    if k is None:
        raise HTTPException(404, "Kiosk not found")
    return k


def _site_or_400(db: Session, location_id: int) -> Location:
    loc = db.get(Location, location_id)
    if loc is None or not loc.is_active:
        raise HTTPException(400, "Pick an active site for the kiosk.")
    return loc


@admin_router.get("")
def list_kiosks(db: Session = Depends(get_db), _: Employee = Depends(require_admin)):
    return [kiosk_service.view(k) for k in db.query(KioskDevice).order_by(KioskDevice.name).all()]


@admin_router.post("", status_code=201)
def add_kiosk(payload: KioskIn, request: Request, db: Session = Depends(get_db),
              current_user: Employee = Depends(require_admin)):
    _site_or_400(db, payload.location_id)
    k = KioskDevice(name=payload.name.strip(), location_id=payload.location_id, created_by=current_user.id)
    db.add(k)
    code = kiosk_service.new_pair_code(k)
    db.commit()
    db.refresh(k)
    log_action(db, "kiosk_created", current_user.id, {"name": k.name, "location_id": k.location_id},
               request=request, resource_type="kiosk", resource_id=k.id)
    return {**kiosk_service.view(k), "pair_code": code}


@admin_router.post("/{kiosk_id}/code")
def new_code(kiosk_id: int, request: Request, db: Session = Depends(get_db),
             current_user: Employee = Depends(require_admin)):
    """A fresh pairing code. The tablet paired until now is unpaired: pair it (or another) with this code."""
    k = _kiosk_or_404(db, kiosk_id)
    k.token_hash = None
    k.revoked_at = None
    code = kiosk_service.new_pair_code(k)
    db.commit()
    log_action(db, "kiosk_code", current_user.id, {"name": k.name}, request=request,
               resource_type="kiosk", resource_id=k.id)
    return {**kiosk_service.view(k), "pair_code": code}


@admin_router.put("/{kiosk_id}")
def update_kiosk(kiosk_id: int, payload: KioskUpdate, request: Request, db: Session = Depends(get_db),
                 current_user: Employee = Depends(require_admin)):
    k = _kiosk_or_404(db, kiosk_id)
    changes = payload.model_dump(exclude_unset=True)
    if "location_id" in changes:
        _site_or_400(db, changes["location_id"])
    for key, value in changes.items():
        setattr(k, key, value.strip() if isinstance(value, str) else value)
    db.commit()
    log_action(db, "kiosk_updated", current_user.id, changes, request=request, resource_type="kiosk", resource_id=k.id)
    return kiosk_service.view(k)


@admin_router.post("/{kiosk_id}/revoke")
def revoke_kiosk(kiosk_id: int, request: Request, db: Session = Depends(get_db),
                 current_user: Employee = Depends(require_admin)):
    k = _kiosk_or_404(db, kiosk_id)
    k.revoked_at = kiosk_service.utcnow()
    k.token_hash = k.pair_code_hash = k.pair_expires_at = None
    db.commit()
    log_action(db, "kiosk_revoked", current_user.id, {"name": k.name}, request=request,
               resource_type="kiosk", resource_id=k.id)
    return kiosk_service.view(k)


@admin_router.delete("/{kiosk_id}", status_code=204)
def delete_kiosk(kiosk_id: int, request: Request, db: Session = Depends(get_db),
                 current_user: Employee = Depends(require_admin)):
    k = _kiosk_or_404(db, kiosk_id)
    name = k.name
    db.delete(k)
    db.commit()
    log_action(db, "kiosk_deleted", current_user.id, {"name": name}, request=request,
               resource_type="kiosk", resource_id=kiosk_id)
    return Response(status_code=204)


# ─────────────────────────────────────────────────────────────── the tablet

class PairIn(BaseModel):
    code: str = Field(..., min_length=6, max_length=6)


@device_router.post("/pair")
@limiter.limit(settings.LOGIN_RATE_LIMIT)
def pair(payload: PairIn, request: Request, db: Session = Depends(get_db)):
    kiosk, token = kiosk_service.pair(db, payload.code)
    log_action(db, "kiosk_paired", None, {"name": kiosk.name, "location_id": kiosk.location_id},
               request=request, resource_type="kiosk", resource_id=kiosk.id)
    return {"token": token, "kiosk": kiosk_service.view(kiosk)}


def _me(kiosk: KioskDevice) -> dict:
    loc = kiosk.location
    return {"kiosk": kiosk_service.view(kiosk), "site": geofence.fence_view(loc), "timezone": loc.timezone,
            "now": location_service.now_in(loc.timezone).isoformat(timespec="seconds"),
            "offline_hours": settings.OFFLINE_PUNCH_HOURS}


@device_router.get("/me")
def me(kiosk: KioskDevice = Depends(kiosk_service.current_kiosk)):
    return _me(kiosk)


async def _read_frame(upload: UploadFile) -> tuple[str, bytes, str]:
    data = await upload.read()
    if not data:
        raise HTTPException(400, "The picture is empty.")
    if len(data) > MAX_FRAME_BYTES:
        raise HTTPException(413, "The picture is larger than 4 MB.")
    return (upload.filename or "frame.jpg", data, upload.content_type or "image/jpeg")


def _recognise(db: Session, frame) -> tuple[list, list]:
    try:
        faces = face_model.recognize(db, frame).get("faces", [])
    except face_model.FaceModelError as err:
        raise HTTPException(err.status_code, err.detail)
    from app.services import liveness
    return faces, kiosk_service.recognised_employees(db, faces, liveness.match_threshold(db))   # §77: the setting


def _last_kiosk_punch(db: Session, kiosk: KioskDevice, employee: Employee) -> AttendancePunch | None:
    return (db.query(AttendancePunch)
            .filter(AttendancePunch.employee_id == employee.id, AttendancePunch.kiosk_id == kiosk.id,
                    AttendancePunch.offline == False)  # noqa: E712
            .order_by(AttendancePunch.created_at.desc()).first())


def _cooling(db: Session, kiosk: KioskDevice, employee: Employee) -> AttendancePunch | None:
    last = _last_kiosk_punch(db, kiosk, employee)
    now = location_service.utc_now().replace(tzinfo=None)
    return last if last is not None and now - last.created_at < COOLDOWN else None


def _refused_spoof(db: Session, kiosk: KioskDevice, employee: Employee) -> None:
    """Tell HR a face at this kiosk failed the liveness check (at most every 10 minutes per person)."""
    now = location_service.utc_now()
    last = _spoof_alerted.get((kiosk.id, employee.id))
    if last is None or now - last > ALERT_EVERY:
        _spoof_alerted[(kiosk.id, employee.id)] = now
        liveness.alert_hr(db, employee, f"Refused at the {kiosk.name} kiosk: {liveness.BLOCK_TEXT}")


def _site_flags(kiosk: KioskDevice, ctx) -> list:
    home = ctx.location
    if home is not None and home.id != kiosk.location_id:
        return [("other_site", f"Punched at the {kiosk.name} kiosk ({kiosk.location.name}), not at {home.name}")]
    return []


@device_router.post("/identify")
async def identify(image: UploadFile = File(...),
                   lat: Optional[float] = Form(None, ge=-90, le=90),
                   lng: Optional[float] = Form(None, ge=-180, le=180),
                   db: Session = Depends(get_db), kiosk: KioskDevice = Depends(kiosk_service.current_kiosk)):
    """Who is in front of the kiosk? Nothing is recorded here."""
    kiosk_service.note_position(db, kiosk, lat, lng)
    frame = await _read_frame(image)
    faces, people = await asyncio.to_thread(_recognise, db, frame)
    if not people:
        return {"faces": len(faces), "person": None,
                "message": "Face not recognised. Ask HR to register your face." if faces else None}
    emp, face = people[0]
    live = liveness.score_of(face)
    verdict = liveness.judge(db, live)
    ctx = punch_context(db, emp)
    person = {"employee_id": emp.id, "name": emp.name, "score": face.get("score"),
              "state": ctx.state, "allowed": list(ctx.allowed), "ticket": None, "message": None,
              "liveness": live}
    recent = _cooling(db, kiosk, emp)
    if verdict.blocked:
        person["allowed"], person["message"] = [], verdict.message
        _refused_spoof(db, kiosk, emp)
    elif recent is not None:
        person["allowed"] = []
        person["message"] = f"{KIND_LABEL.get(recent.kind, recent.kind)} at {recent.punched_at:%H:%M} recorded."
    else:
        held = selfie_photos.hold(db, frame[1], emp.id)               # 46 A: the face, kept if they punch
        person["ticket"] = kiosk_service.issue_ticket(kiosk, emp, face.get("score", 0), live, photo=held)
    return {"faces": len(faces), "person": person, "message": None}


class KioskPunchIn(BaseModel):
    ticket: str
    kind: str
    lat: Optional[float] = Field(None, ge=-90, le=90)
    lng: Optional[float] = Field(None, ge=-180, le=180)
    accuracy: Optional[float] = Field(None, ge=0)
    client_uuid: Optional[str] = Field(None, min_length=8, max_length=64)


@device_router.post("/punch")
def kiosk_punch(payload: KioskPunchIn, request: Request, db: Session = Depends(get_db),
                kiosk: KioskDevice = Depends(kiosk_service.current_kiosk)):
    if payload.kind not in EXPLICIT_KINDS:
        raise HTTPException(422, f"kind must be one of {', '.join(EXPLICIT_KINDS)}")
    if (payload.lat is None) != (payload.lng is None):
        raise HTTPException(422, "Send both lat and lng, or neither.")
    t = kiosk_service.read_ticket(payload.ticket, kiosk)
    emp = db.get(Employee, t.employee_id)
    if emp is None or not emp.is_active:
        raise HTTPException(403, "This employee is no longer active.")
    if payload.client_uuid:
        sent = db.query(AttendancePunch).filter(AttendancePunch.client_uuid == payload.client_uuid).first()
        if sent is not None:
            if sent.employee_id != emp.id:
                raise HTTPException(409, "This punch id is already used.")
            return replay(db, emp, sent)
    recent = _cooling(db, kiosk, emp)
    if recent is not None:
        raise HTTPException(429, f"{emp.name}: {KIND_LABEL.get(recent.kind, recent.kind).lower()} at "
                                 f"{recent.punched_at:%H:%M} is already recorded. Wait a minute.")
    verdict = liveness.judge(db, t.liveness)
    if verdict.blocked:
        _refused_spoof(db, kiosk, emp)
        raise HTTPException(403, verdict.message)
    kiosk_service.note_position(db, kiosk, payload.lat, payload.lng)
    ctx = punch_context(db, emp)
    if not fits(ctx.log.punches if ctx.log is not None else [], payload.kind, ctx.now_local):
        raise HTTPException(409, f"{emp.name} can't {KIND_LABEL[payload.kind].lower()} now.")
    geo = geofence.check(kiosk.location, payload.kind, payload.lat, payload.lng, payload.accuracy)
    if geo.refused:
        log_action(db, "punch_refused", emp.id,
                   {"kind": payload.kind, "reason": geo.problem, "kiosk": kiosk.name, "distance_m": geo.distance_m},
                   request=request, resource_type="attendance", resource_id=emp.id)
        raise HTTPException(403, f"This kiosk is not at its site: {geo.problem}")
    extra = PunchExtra(flags=_site_flags(kiosk, ctx) + verdict.flags, kiosk_id=kiosk.id,
                       location_id=kiosk.location_id, liveness_score=t.liveness,
                       photo_path=selfie_photos.take(db, t.photo, emp.id))
    result = record_punch(db, ctx, payload.kind, source="kiosk", geo=geo,
                          gps={"lat": payload.lat, "lng": payload.lng, "accuracy_m": payload.accuracy},
                          face_score=t.score, device_id=f"kiosk-{kiosk.id}", client_uuid=payload.client_uuid,
                          extra=extra)
    log_action(db, "kiosk_punch", emp.id,
               {"kiosk": kiosk.name, "kind": payload.kind, "score": t.score, "liveness": t.liveness,
                "flagged": result["record"]["flagged"]},
               request=request, resource_type="attendance", resource_id=emp.id)
    return result


@device_router.post("/offline")
async def kiosk_offline(request: Request, image: UploadFile = File(...),
                        captured_at: str = Form(...), sent_at: Optional[str] = Form(None),
                        client_uuid: str = Form(..., min_length=8, max_length=64),
                        lat: Optional[float] = Form(None, ge=-90, le=90),
                        lng: Optional[float] = Form(None, ge=-180, le=180),
                        accuracy: Optional[float] = Form(None, ge=0),
                        db: Session = Depends(get_db), kiosk: KioskDevice = Depends(kiosk_service.current_kiosk)):
    """A photo the kiosk took while it had no connection, recognised now. It
    counts as a sighting at the time it was taken (check-in / lunch /
    check-out by the shift's windows), like the CCTV cameras."""
    sent = db.query(AttendancePunch).filter(AttendancePunch.client_uuid == client_uuid).first()
    if sent is not None:
        emp = db.get(Employee, sent.employee_id)
        return replay(db, emp, sent)
    capture = offline_punch.resolve(captured_at, sent_at)
    frame = await _read_frame(image)
    faces, people = await asyncio.to_thread(_recognise, db, frame)
    if not people:
        raise HTTPException(422, "No registered face in this photo." if faces else "No face in this photo.")
    emp, face = people[0]
    live = liveness.score_of(face)
    verdict = liveness.judge(db, live)
    if verdict.blocked:
        _refused_spoof(db, kiosk, emp)
        raise HTTPException(403, verdict.message)
    ctx = punch_context(db, emp, capture.at)
    ensure_unlocked(db, emp.id, ctx.day)
    judged_as = {"check_in": "in", "check_out": "out"}.get(sighting_slot(ctx), "sighting")
    geo = geofence.check(kiosk.location, judged_as, lat, lng, accuracy)
    if geo.refused:
        raise HTTPException(403, f"This kiosk was not at its site: {geo.problem}")
    extra = PunchExtra(flags=list(capture.flags) + _site_flags(kiosk, ctx) + verdict.flags, offline=True,
                       captured_at=capture.at, clock_skew_s=capture.skew_s, kiosk_id=kiosk.id,
                       location_id=kiosk.location_id, liveness_score=live,
                       photo_path=selfie_photos.save(db, frame[1], emp.id, "kiosk"))
    result = record_sighting(db, emp, ctx=ctx, source="kiosk", geo=geo,
                             gps={"lat": lat, "lng": lng, "accuracy_m": accuracy}, face_score=face.get("score"),
                             device_id=f"kiosk-{kiosk.id}", client_uuid=client_uuid, extra=extra)
    log_action(db, "kiosk_punch", emp.id,
               {"kiosk": kiosk.name, "kind": "sighting", "offline": True, "score": face.get("score"),
                "flagged": result["record"]["flagged"]},
               request=request, resource_type="attendance", resource_id=emp.id)
    return result
