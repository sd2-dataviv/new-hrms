"""
Face attendance from inside the HRMS, through the face-attendance model's API.

  GET/PUT /face/settings          the default model (shown; set on Devices -> Face Models), liveness, selfie
                                  photos, unknown faces, photo days (change: Group HR)
  GET     /face/status            is the model up, who is enrolled (HR Head)
  GET     /face/watchdog          the model watchdog: up/down, restarts on the AI Ecosystem (HR Head)
  POST    /face/employees/{id}    register an employee's face from photos (HR Head)
  DELETE  /face/employees/{id}    remove an employee's face (HR Head)
  POST    /face/checkin           punch with a photo (+ kind, GPS) (any signed-in user)
  WS      /face/stream            live camera with names, relayed from the model (Group HR)
  (CCTV cameras: Devices -> Cameras, routers/devices.py)
  (§78 L: live video from a site gateway instead, or none: routers/face_live.py; /face/stream then refuses)

The browser only ever talks to the HRMS; the model's address and API key stay here.
"""
import asyncio
import json
from typing import List, Optional

import websockets
import websockets.exceptions
from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile, WebSocket
from jwt import PyJWTError as JWTError
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.database import SessionLocal, get_db
from app.core.dependencies import get_current_user, require_admin, require_group_hr
from app.core.security import decode_token
from app.models.attendance import AttendancePunch
from app.models.employee import Employee
from app.services import central_settings, face_model, face_watchdog, geofence, liveness, offline_punch, org_scope, selfie_photos
from app.services.attendance_punch import (
    EXPLICIT_KINDS,
    KIND_LABEL,
    PunchExtra,
    day_state,
    fits,
    punch_context,
    record_punch,
    record_sighting,
    replay,
    sighting_slot,
)
from app.services.audit_service import log_action
from app.services.timesheet_service import ensure_unlocked

router = APIRouter(prefix="/face", tags=["Face Attendance"])

# Same bar the model uses before it marks attendance on its own (§77: the default of liveness.match_threshold).
CHECKIN_MIN_SCORE = 0.45
MAX_PHOTO_BYTES = 8 * 1024 * 1024


def _model_call(fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except face_model.FaceModelError as err:
        raise HTTPException(status_code=err.status_code, detail=err.detail)


async def _read_photo(upload: UploadFile) -> tuple[str, bytes, str]:
    data = await upload.read()
    if not data:
        raise HTTPException(400, "The photo is empty.")
    if len(data) > MAX_PHOTO_BYTES:
        raise HTTPException(413, "The photo is larger than 8 MB.")
    return (upload.filename or "photo.jpg", data, upload.content_type or "image/jpeg")


# ------------------------------------------------------------------ settings
class FaceSettingsIn(BaseModel):
    liveness_mode: Optional[str] = None          # off / flag / block (a face that fails the anti-spoof check)
    liveness_threshold: Optional[float] = Field(None, ge=0.3, le=0.99)
    match_threshold: Optional[float] = Field(None, ge=0.3, le=0.9)   # §77: the face match a punch needs
    keep_selfie_photos: Optional[bool] = None    # 46 A: the punch selfie kept as proof
    unknown_faces: Optional[str] = None          # domain / off (services/face_options.py)
    photo_days: Optional[int] = Field(None, ge=0, le=3650)


def _model_summary(db: Session) -> dict | None:
    """The default face model, for the page (the system root changes it: System Console -> Settings, roadmap 57)."""
    s = face_model.default_server(db)
    if s is None:
        return None
    return {"id": s.id, "name": s.name, "online": s.online, "last_error": central_settings.scrub(s.last_error, s.url),
            "has_api_key": bool(s.api_key_enc), "has_camera": bool(s.live_camera_id or s.camera_url_enc)}


def _settings_view(db: Session) -> dict:
    from app.services import face_options
    return {
        "model": _model_summary(db),
        "liveness": liveness.get_config(db),
        "match_threshold": liveness.match_threshold(db),            # §77
        "keep_selfie_photos": selfie_photos.keep(db),
        **face_options.view(db),
    }


@router.get("/link")
def link_status(db: Session = Depends(get_db), _: Employee = Depends(require_admin)):
    """2026-11-24: the live link to each face model (services/model_link.py): connected / reconnecting,
    since when, the last identification, and why it is down. Kept by the process that holds the link."""
    from app.services import model_link
    from app.core.config import settings as app_settings
    st = model_link.status(db)
    wanted = model_link.targets(db)
    links = []
    for t in wanted:
        cur = st.get(t["key"]) or {"state": "starting"}
        links.append({"key": t["key"], "name": t["name"], **{k: v for k, v in cur.items() if k != "url"}})   # 57: no address
    return {"enabled": app_settings.MODEL_LINK_ENABLED, "links": links}


@router.get("/settings")
def get_settings(db: Session = Depends(get_db), _: Employee = Depends(require_admin)):
    return _settings_view(db)


@router.put("/settings")
def put_settings(payload: FaceSettingsIn, request: Request, db: Session = Depends(get_db),
                 current_user: Employee = Depends(require_group_hr)):
    from app.services import face_options
    if payload.liveness_mode is not None and payload.liveness_mode not in liveness.MODES:
        raise HTTPException(422, f"liveness_mode must be one of {', '.join(liveness.MODES)}")
    if payload.unknown_faces is not None and payload.unknown_faces not in face_options.UNKNOWN_MODES:
        raise HTTPException(422, f"unknown_faces must be one of {', '.join(face_options.UNKNOWN_MODES)}")
    liveness.save_config(db, mode=payload.liveness_mode, threshold=payload.liveness_threshold)
    liveness.save_match_threshold(db, payload.match_threshold)                  # §77
    selfie_photos.set_keep(db, payload.keep_selfie_photos)
    face_options.save(db, unknown=payload.unknown_faces, days=payload.photo_days)
    db.commit()
    log_action(db, "face_settings_updated", current_user.id, payload.model_dump(exclude_none=True),
               request=request, resource_type="settings", resource_id="face")
    return _settings_view(db)


# -------------------------------------------------------------------- status
@router.get("/status")
def status(db: Session = Depends(get_db), _: Employee = Depends(require_admin)):
    health = _model_call(face_model.health, db)
    enrolled = _model_call(face_model.people, db).get("people", [])
    by_email = {e.email.lower(): e for e in db.query(Employee).all()}
    for person in enrolled:
        email = ((person.get("employee") or {}).get("email") or "").lower()
        emp = by_email.get(email)
        person["employee_id"] = emp.id if emp else None
    if org_scope.current(db) is not None:
        # a scoped HR Head sees only their own entities' people
        enrolled = [p for p in enrolled if p["employee_id"] is not None]
    else:
        # a model shared by several HRMS: only this company's people (an employee, or its e-mail domain)
        from app.services.face_events import company_domains
        domains = company_domains(db)
        enrolled = [p for p in enrolled if p["employee_id"] is not None or
                    ((p.get("employee") or {}).get("email") or "").lower().rpartition("@")[2] in domains]
    return {"health": health, "people": enrolled}


@router.get("/watchdog")
def watchdog(_: Employee = Depends(require_admin)):
    """Is the model up, and has the HRMS had to restart it on the AI Ecosystem?"""
    return face_watchdog.state()


# ------------------------------------------------------------------ enrolment
def _employee_or_404(db: Session, employee_id: int) -> Employee:
    emp = db.query(Employee).filter(Employee.id == employee_id).first()
    if emp is None:
        raise HTTPException(404, "Employee not found")
    return emp


@router.post("/employees/{employee_id}")
async def register_face(employee_id: int, request: Request,
                        images: List[UploadFile] = File(..., description="3 or more photos of the employee"),
                        replace: bool = Form(False),
                        db: Session = Depends(get_db), current_user: Employee = Depends(require_admin)):
    emp = _employee_or_404(db, employee_id)
    if len(images) < 3:
        raise HTTPException(400, "Add at least 3 photos of the employee (front, slightly left, slightly right).")
    photos = [await _read_photo(img) for img in images]
    result = await asyncio.to_thread(_model_call, face_model.register, db, emp.email, emp.name, photos, replace)
    log_action(db, "face_registered", current_user.id,
               {"email": emp.email, "samples_added": result.get("samples_added"), "replace": replace},
               request=request, resource_type="employee", resource_id=emp.id)
    return result


class CameraRegisterIn(BaseModel):
    camera_id: int          # a camera on Devices -> Cameras (it is on its own face model)
    replace: bool = False


@router.post("/employees/{employee_id}/camera")
async def register_face_from_camera(employee_id: int, payload: CameraRegisterIn, request: Request,
                                    db: Session = Depends(get_db), current_user: Employee = Depends(require_admin)):
    """Register the employee standing in front of a CCTV camera (the model watches it for ~8 s)."""
    from app.models.device import Camera
    emp = _employee_or_404(db, employee_id)
    cam = db.get(Camera, payload.camera_id)
    if cam is None or not cam.is_active or not cam.model_camera_id:
        raise HTTPException(404, "Camera not found")
    server = cam.server if cam.server is not None else face_model.default_server(db)
    result = await asyncio.to_thread(_model_call, face_model.register_from_camera, db,
                                     cam.model_camera_id, emp.email, emp.name, payload.replace, server)
    log_action(db, "face_registered", current_user.id,
               {"email": emp.email, "samples_added": result.get("samples_added"), "replace": payload.replace,
                "camera": result.get("camera")},
               request=request, resource_type="employee", resource_id=emp.id)
    return result


@router.delete("/employees/{employee_id}")
def remove_face(employee_id: int, request: Request, db: Session = Depends(get_db),
                current_user: Employee = Depends(require_admin)):
    emp = _employee_or_404(db, employee_id)
    enrolled = _model_call(face_model.people, db).get("people", [])
    label = next((p["label"] for p in enrolled
                  if ((p.get("employee") or {}).get("email") or "").lower() == emp.email.lower()), None)
    if label is None:
        raise HTTPException(404, f"{emp.name} has no face registered.")
    result = _model_call(face_model.delete, db, label)
    log_action(db, "face_removed", current_user.id, {"email": emp.email, "label": label},
               request=request, resource_type="employee", resource_id=emp.id)
    return result


# ------------------------------------------------------------------- check-in
STATE_TEXT = {"out": "You are not punched in", "in": "You are already punched in", "break": "You are on a break"}
WAS_TEXT = {"out": "punched out", "in": "punched in", "break": "on a break"}
NEXT_TEXT = {"in": "punch in", "out": "punch out", "break_start": "start a break", "break_end": "end your break"}


@router.post("/checkin")
async def checkin(request: Request, image: UploadFile = File(..., description="A photo of your face"),
                  kind: Optional[str] = Form(None, description="in / break_start / break_end / out; omit for a sighting"),
                  lat: Optional[float] = Form(None, ge=-90, le=90),
                  lng: Optional[float] = Form(None, ge=-180, le=180),
                  accuracy: Optional[float] = Form(None, ge=0, description="GPS accuracy in metres"),
                  device_id: Optional[str] = Form(None, max_length=100),
                  client_uuid: Optional[str] = Form(None, min_length=8, max_length=64),
                  captured_at: Optional[str] = Form(None, description="offline punch: when it was taken (ISO 8601 with offset)"),
                  sent_at: Optional[str] = Form(None, description="offline punch: the device's clock when sending"),
                  db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    """Punch with a photo. Only YOUR face counts: the HRMS confirms the
    recognised person is the signed-in employee before it records anything,
    so nobody can punch for someone else.

    `kind` is an explicit punch (the /punch page); without it the photo is a
    sighting and fills check-in / lunch / check-out by the shift's windows.
    `lat`/`lng`/`accuracy` are judged against the employee's location's
    geofence (services/geofence.py) before the face is even checked: strict
    mode refuses a punch from outside, lenient records it flagged.
    `client_uuid` makes a retry safe: the same id is recorded once.

    An offline punch (taken without a connection, sent later) carries
    `captured_at` and `sent_at`: it is recorded at the time it was taken,
    corrected for the phone's clock (services/offline_punch.py), if that is
    within the offline window, the month is not signed off and it fits the
    day's punches already recorded."""
    kind = (kind or "").strip() or None
    if kind is not None and kind not in EXPLICIT_KINDS:
        raise HTTPException(422, f"kind must be one of {', '.join(EXPLICIT_KINDS)}")
    if (lat is None) != (lng is None):
        raise HTTPException(422, "Send both lat and lng, or neither.")

    if client_uuid:
        sent = db.query(AttendancePunch).filter(AttendancePunch.client_uuid == client_uuid).first()
        if sent is not None:
            if sent.employee_id != current_user.id:
                raise HTTPException(409, "This punch id is already used.")
            return replay(db, current_user, sent)

    capture = offline_punch.resolve(captured_at, sent_at) if captured_at else None
    ctx = punch_context(db, current_user, capture.at if capture else None)
    if capture is not None:
        ensure_unlocked(db, current_user.id, ctx.day)
    day_punches = ctx.log.punches if ctx.log is not None else []
    if kind is not None and capture is None and kind not in ctx.allowed:
        nxt = " or ".join(NEXT_TEXT[k] for k in ctx.allowed)
        raise HTTPException(409, f"{STATE_TEXT[ctx.state]}. You can {nxt}.")
    if kind is not None and not fits(day_punches, kind, ctx.now_local):
        was = WAS_TEXT[day_state(day_punches, before=ctx.now_local)]
        raise HTTPException(409, f"{KIND_LABEL[kind]} at {ctx.now_local:%H:%M} doesn't fit the punches already "
                                 f"recorded that day (by then you were {was}).")
    judged_as = kind or {"check_in": "in", "check_out": "out"}.get(sighting_slot(ctx), "sighting")
    from app.services.attendance_status import wfh_on
    home = wfh_on(db, current_user.id, ctx.day)              # working from home: the office fence doesn't apply
    geo = geofence.check(None if home else ctx.location, judged_as, lat, lng, accuracy)
    if geo.refused:
        log_action(db, "punch_refused", current_user.id,
                   {"kind": judged_as, "reason": geo.problem, "distance_m": geo.distance_m,
                    "lat": lat, "lng": lng, "accuracy_m": accuracy},
                   request=request, resource_type="attendance", resource_id=current_user.id)
        raise HTTPException(403, geo.problem)

    photo = await _read_photo(image)
    result = await asyncio.to_thread(_model_call, face_model.recognize, db, photo)
    faces = result.get("faces", [])
    if not faces:
        raise HTTPException(422, "No face found in the photo. Face the camera in good light and try again.")
    me = current_user.email.lower()
    mine = [f for f in faces if ((f.get("employee") or {}).get("email") or "").lower() == me]
    if not mine:
        others = [(f.get("employee") or {}).get("name") or f.get("label") for f in faces if f.get("recognised")]
        if others:
            raise HTTPException(403, f"The photo shows {', '.join(others)}, not you.")
        raise HTTPException(422, "Your face was not recognised. Ask HR to register your face, or try a clearer photo.")
    best = max(mine, key=lambda f: f.get("score", 0))
    if best.get("score", 0) < liveness.match_threshold(db):                     # §77: the setting
        raise HTTPException(422, f"Not sure it is you (match {best.get('score', 0):.2f}). Try a clearer, front-facing photo.")
    live = liveness.score_of(best)
    verdict = liveness.judge(db, live)
    if verdict.blocked:
        log_action(db, "punch_refused", current_user.id, {"kind": judged_as, "reason": "liveness", "liveness": live},
                   request=request, resource_type="attendance", resource_id=current_user.id)
        liveness.alert_hr(db, current_user, f"Refused on the Punch page: {liveness.BLOCK_TEXT}")
        raise HTTPException(403, verdict.message)
    gps = {"lat": lat, "lng": lng, "accuracy_m": accuracy}
    extra = PunchExtra(flags=list(capture.flags) if capture else [], offline=capture is not None,
                       captured_at=capture.at if capture else None,
                       clock_skew_s=capture.skew_s if capture else None)
    extra.flags += verdict.flags
    extra.liveness_score = live
    extra.photo_path = selfie_photos.save(db, photo[1], current_user.id)   # 46 A: kept as proof
    common = dict(source="selfie", geo=geo, gps=gps, face_score=best.get("score"),
                  device_id=device_id, client_uuid=client_uuid, extra=extra)
    try:
        if kind is not None:
            punch = record_punch(db, ctx, kind, **common)
        else:
            punch = record_sighting(db, current_user, ctx=ctx, **common)
    except Exception:
        selfie_photos.discard(extra.photo_path)
        raise
    log_action(db, "face_checkin", current_user.id,
               {"punch": punch["punch"], "score": best.get("score"), "distance_m": geo.distance_m,
                "inside_geofence": geo.inside, "flagged": punch["record"]["flagged"],
                "offline": capture is not None, "clock_skew_s": capture.skew_s if capture else None,
                "liveness": live},
               request=request, resource_type="attendance", resource_id=current_user.id)
    return {**punch, "score": best.get("score")}


class ButtonPunchIn(BaseModel):
    kind: str = Field(..., description="in / break_start / break_end / out")
    lat: Optional[float] = Field(None, ge=-90, le=90)
    lng: Optional[float] = Field(None, ge=-180, le=180)
    accuracy: Optional[float] = Field(None, ge=0)
    device_id: Optional[str] = Field(None, max_length=100)
    client_uuid: Optional[str] = Field(None, min_length=8, max_length=64)


from app.services.location_service import on_office_network  # noqa: E402,F401  (45 C, kept here for callers)


@router.post("/punch")
def button_punch(body: ButtonPunchIn, request: Request, db: Session = Depends(get_db),
                 current_user: Employee = Depends(get_current_user)):
    """45 C: punch with a button (no photo), for a site whose punch method is button or both. The
    geofence still applies; off the site's office network the punch is recorded and flagged."""
    from app.core.rate_limit import client_ip
    from app.routers.attendance import punch_method_of
    kind = (body.kind or "").strip()
    if kind not in EXPLICIT_KINDS:
        raise HTTPException(422, f"kind must be one of {', '.join(EXPLICIT_KINDS)}")
    if (body.lat is None) != (body.lng is None):
        raise HTTPException(422, "Send both lat and lng, or neither.")
    if body.client_uuid:
        sent = db.query(AttendancePunch).filter(AttendancePunch.client_uuid == body.client_uuid).first()
        if sent is not None:
            if sent.employee_id != current_user.id:
                raise HTTPException(409, "This punch id is already used.")
            return replay(db, current_user, sent)
    ctx = punch_context(db, current_user)
    if punch_method_of(ctx.location) == "face":
        raise HTTPException(403, "Your site punches with a face photo. Use Punch with Face.")
    if kind not in ctx.allowed:
        nxt = " or ".join(NEXT_TEXT[k] for k in ctx.allowed)
        raise HTTPException(409, f"{STATE_TEXT[ctx.state]}. You can {nxt}.")
    from app.services.attendance_status import wfh_on
    home = wfh_on(db, current_user.id, ctx.day)
    geo = geofence.check(None if home else ctx.location, kind, body.lat, body.lng, body.accuracy)
    if geo.refused:
        log_action(db, "punch_refused", current_user.id,
                   {"kind": kind, "reason": geo.problem, "distance_m": geo.distance_m, "source": "web"},
                   request=request, resource_type="attendance", resource_id=current_user.id)
        raise HTTPException(403, geo.problem)
    extra = PunchExtra()
    ip = client_ip(request)
    ips = getattr(ctx.location, "office_ips", None) or []
    if ips and not home and not on_office_network(ip, ips):
        extra.flags.append(("network", f"Punched from {ip or 'an unknown address'}, not the office network"))
    gps = {"lat": body.lat, "lng": body.lng, "accuracy_m": body.accuracy}
    try:
        punch = record_punch(db, ctx, kind, source="web", geo=geo, gps=gps, device_id=body.device_id,
                             client_uuid=body.client_uuid, extra=extra)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from None
    log_action(db, "button_punch", current_user.id,
               {"punch": punch["punch"], "ip": ip, "flagged": punch["record"]["flagged"],
                "inside_geofence": geo.inside},
               request=request, resource_type="attendance", resource_id=current_user.id)
    return punch


# --------------------------------------------------------------- live camera
def _stream_error(err: Exception) -> dict:
    """Roadmap 25: why the model's live stream didn't open, in words. `error_kind` "model" means the face
    model server (or what is in front of it), not the camera."""
    status = getattr(getattr(err, "response", None), "status_code", None) or getattr(err, "status_code", None)
    if status:
        if status in (401, 403):
            text = (f"The face model server refused the live view (HTTP {status}): a proxy or firewall in front of "
                    f"it doesn't allow WebSocket connections to /ws/, or this model has no live view there. "
                    f"Attendance from its CCTV cameras is not affected.")
        elif status == 404:
            text = "The face model has no live view (HTTP 404): the system admin checks its address under System Console \u2192 Settings."
        elif status in (502, 503, 504):
            text = f"The face model server isn't running or is restarting (HTTP {status}). Try again in a minute."
        else:
            text = f"The face model server answered HTTP {status} instead of opening the live view."
    elif isinstance(err, websockets.exceptions.ConnectionClosed):
        text = "The face model server closed the live view (it restarted, or the network dropped)."
    elif isinstance(err, (asyncio.TimeoutError, TimeoutError)):
        text = "The face model server didn't answer in 10 seconds."
    elif isinstance(err, OSError):
        text = f"The face model server isn't answering ({type(err).__name__}): is it running?"
    else:
        text = f"Can't open the model's live view ({type(err).__name__})."
    return {"error": text, "error_kind": "model"}


def _role_may_watch(db: Session, user: Employee) -> bool:
    """A custom HR role (28 K) needs the camera area, as the HTTP routes do."""
    from types import SimpleNamespace
    from app.core.dependencies import custom_role_guard
    try:
        custom_role_guard(SimpleNamespace(method="GET", url=SimpleNamespace(path="/api/face/stream")), user, db, log=False)
    except HTTPException:
        return False
    return True


@router.websocket("/stream")
async def stream(websocket: WebSocket):
    """Relays the model's live camera to an HR Head's browser.

    Browsers can't set headers on a WebSocket, so the access token comes in the first message
    ({"token": ...}), never in the URL (it would be logged). Group HR only, and a custom HR role needs
    the area the camera pages belong to. The camera is the
    one saved in the settings (go-live Stage 3: a ?camera= override let any
    HR user point the model at an arbitrary address, and the page never used it).
    """
    await websocket.accept()
    try:
        first = await asyncio.wait_for(websocket.receive_json(), timeout=10)
        token = str((first or {}).get("token") or "") if isinstance(first, dict) else ""
    except Exception:  # noqa: BLE001  (no message, not JSON, or closed)
        token = ""
    db = SessionLocal()
    try:
        try:
            claims = decode_token(token)
            user_id = int(claims.get("sub"))
        except (JWTError, TypeError, ValueError):
            await websocket.send_json({"error": "Sign in again."}); await websocket.close(code=4401); return
        user = db.query(Employee).filter(Employee.id == user_id).first()
        from app.core.dependencies import session_still_valid
        if user is not None and not session_still_valid(db, claims, user):     # signed out / blocked by SCIM
            await websocket.send_json({"error": "Sign in again."}); await websocket.close(code=4401); return
        if user is None or not user.is_active or user.role != "admin" or not org_scope.is_group_hr(db, user):
            await websocket.send_json({"error": "Only Group HR can watch the camera."}); await websocket.close(code=4403); return
        if not _role_may_watch(db, user):
            await websocket.send_json({"error": "Your HR role does not let you watch the camera."})
            await websocket.close(code=4403); return
        from app.services import face_live
        refused = face_live.stream_refusal(db)              # §78 L: video from the site gateway, or none
        if refused:
            await websocket.send_json({"error": refused, "error_kind": "mode"}); await websocket.close(code=4409); return
        try:
            url = face_model.stream_url(db)
        except face_model.FaceModelError as err:
            await websocket.send_json({"error": err.detail}); await websocket.close(); return
        # 2026-11-24: the model asks for its API key to watch its own running camera
        api_key = face_model.get_config(db).get("api_key") or ""
    finally:
        db.close()

    try:
        async with websockets.connect(url, max_size=None, open_timeout=10,
                                      additional_headers={"X-API-Key": api_key} if api_key else None) as model:
            async def to_browser():
                async for message in model:
                    await websocket.send_text(message if isinstance(message, str) else json.dumps({"error": "unexpected binary frame"}))

            async def to_model():
                while True:
                    msg = await websocket.receive()
                    if msg.get("type") == "websocket.disconnect":
                        return
                    if msg.get("text"):
                        await model.send(msg["text"])   # e.g. {"command": "stop"}

            done, pending = await asyncio.wait(
                [asyncio.create_task(to_browser()), asyncio.create_task(to_model())],
                return_when=asyncio.FIRST_COMPLETED,
            )
            for task in pending:
                task.cancel()
    except (OSError, websockets.WebSocketException, asyncio.TimeoutError) as err:
        try:
            await websocket.send_json(_stream_error(err))
        except Exception:
            pass
    finally:
        try:
            await websocket.close()
        except Exception:
            pass
