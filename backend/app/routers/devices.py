"""
Attendance devices for HR (Phase 7 A): CCTV cameras first, then biometric machines.

  GET      /devices/servers, PUT /devices/servers/{id}              face models, one the default; HR sees their state
                                                                    and sets the live view (roadmap 57: adding, the
                                                                    address, key, secret and sites are the root's,
                                                                    System Console -> Settings, sharing these functions)
  GET      /devices/cameras                                         cameras with their state
  POST     /devices/cameras, PUT/DELETE /devices/cameras/{id}       added to / removed from their server
  GET      /devices/cameras/available?server_id=                    a model's cameras not added here yet
  POST     /devices/cameras/import                                  the ones HR picked from that list
  GET      /devices/cameras/{id}/snapshot
  POST     /devices/cameras/{id}/retry                              the model tries a camera that won't open, now (roadmap 25)
  GET      /devices/biometric, PUT /devices/biometric/{id}          machines (new ones wait for HR)
  POST     /devices/biometric/import                                a punch export (CSV)
  GET      /devices/unmatched, POST /devices/unmatched/{id}/link | ignore,  GET /devices/unmatched/{id}/photo
  GET      /devices/outages?date=                                   a day's outages (Attendance banner)
  POST     /devices/check                                           check the health now
  GET      /attendance/punches/{id}/photo                           (in attendance_photos_router) HR or the employee
"""
import os
from datetime import date, datetime, timezone
from typing import Literal, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, Response, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field, StrictInt, field_validator
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import ensure_self_or_admin, get_current_user, require_admin
from app.models.attendance import AttendancePunch
from app.models.device import (
    DIRECTION_LABELS,
    BiometricDevice,
    Camera,
    DeviceOutage,
    FaceAlias,
    FaceServer,
    UnmatchedFace,
)
from app.models.employee import Employee
from app.models.location import Location
from app.schemas.employee import check_person_name
from app.services import (
    central_settings,
    device_service,
    face_live,
    face_model,
    location_service,
    org_scope,
    secretbox,
    timesheet_service,
)
from app.services.audit_service import log_action, log_view_once
from app.services.central_settings import Actor
from app.services import filestore                    # 28 O: files decrypted when sent

router = APIRouter(prefix="/devices", tags=["Devices"])
photos_router = APIRouter(prefix="/attendance", tags=["Attendance"])

Direction = Literal["entry", "exit", "both", "watch"]


def _group_hr(db: Session = Depends(get_db), current_user: Employee = Depends(require_admin)) -> Employee:
    if not org_scope.is_group_hr(db, current_user):
        raise HTTPException(403, "Only Group HR can manage face-model servers")
    return current_user


def _model(fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except face_model.FaceModelError as err:
        raise HTTPException(err.status_code, err.detail)


def _iso(dt):
    return dt.isoformat() if dt else None


# ─────────────────────────────────────────────────────────────── servers

class _Named(BaseModel):
    @field_validator("name", check_fields=False)
    @classmethod
    def _name(cls, v):
        return check_person_name(v)


class ServerIn(_Named):
    name: str = Field(..., min_length=2, max_length=100)
    url: str = Field(..., min_length=8, max_length=300)
    api_key: Optional[str] = Field(None, max_length=200)
    location_ids: list[int] = []
    is_default: bool = False
    camera_url: Optional[str] = Field(None, max_length=500)       # a typed live-view camera (older forms)
    live_camera_id: Optional[int] = None                          # the live view's camera, from Devices -> Cameras
    aie_project_id: Optional[str] = Field(None, max_length=100)   # the watchdog restarts this project


class ServerUpdate(_Named):
    name: Optional[str] = Field(None, min_length=2, max_length=100)
    url: Optional[str] = Field(None, min_length=8, max_length=300)
    api_key: Optional[str] = Field(None, max_length=200)     # "" clears it; a new address without one: cleared
    location_ids: Optional[list[int]] = None
    is_active: Optional[bool] = None
    is_default: Optional[bool] = None                         # True: this one becomes the default
    camera_url: Optional[str] = Field(None, max_length=500)   # "" clears it; the masked one sent back: kept
    live_camera_id: Optional[int] = None                      # None = the model's own CAMERA_URL
    aie_project_id: Optional[str] = Field(None, max_length=100)
    gateway_url: Optional[str] = Field(None, max_length=300)       # §78 L: the site's video gateway; "" removes it
    gateway_secret: Optional[str] = Field(None, max_length=300)    # its sign-in; empty keeps it (never sent back)
    gateway_secret_clear: Optional[bool] = None                    # True removes the sign-in


SERVER_FIELDS = ("name", "url", "api_key", "location_ids", "is_active", "is_default", "aie_project_id")


def _server_view(s: FaceServer, secret: str | None = None, root: bool = False) -> dict:
    key = secretbox.open_(s.api_key_enc) or ""
    out = {"id": s.id, "name": s.name, "url": s.url, "has_api_key": bool(key),
           "api_key_hint": central_settings.hint(key),
           "location_ids": s.location_ids or [], "is_active": s.is_active, "online": s.online,
           "last_check_at": _iso(s.last_check_at), "last_error": s.last_error, "info": s.info,
           "is_default": bool(s.is_default), "default": bool(s.is_default),
           "camera_url": secretbox.hide_password(secretbox.open_(s.camera_url_enc) or ""),
           "live_camera_id": s.live_camera_id, "aie_project_id": s.aie_project_id or ""}
    out.update(face_live.server_view(s))     # §78 L: the gateway's address; its sign-in only as set / not set
    if not root:                             # roadmap 57: the address and key stay with the root
        for k in ("url", "api_key_hint", "aie_project_id"):
            out.pop(k)
        out["last_error"] = central_settings.scrub(s.last_error, s.url)
        out["managed"] = True
    if secret:
        out["webhook_secret"] = secret       # shown once: put it in that model's ATTENDANCE_WEBHOOK_SECRET
    return out


def _check_url(url: str, name: str = "url") -> str:
    """Plants run the model on their LAN, so private addresses are fine; cloud metadata and link-local are not."""
    import ipaddress
    from urllib.parse import urlparse
    url = url.strip().rstrip("/")
    u = urlparse(url)
    if u.scheme not in ("http", "https") or not u.hostname:
        raise _field(name, "The address starts with http:// or https://")
    if u.username or u.password:
        raise _field(name, "Don't put a user name or password in the address")
    host = u.hostname.lower()
    try:
        ip = ipaddress.ip_address(host)
        bad = ip.is_link_local or ip.is_multicast or ip.is_unspecified
    except ValueError:
        bad = host in ("metadata.google.internal", "metadata")
    if bad:
        raise _field(name, "That address is not allowed (a link-local or cloud metadata address)")
    return url


def _gateway(s: FaceServer, data: dict, actor: Actor) -> None:
    """§78 L: the site's video gateway. An empty sign-in keeps the saved one; a new or removed address drops it, so
    it is never sent to another address."""
    if "gateway_url" in data:
        raw = (data["gateway_url"] or "").strip()
        url = _check_url(raw, "gateway_url") if raw else None
        if url and ("?" in url or "#" in url or url.lower().endswith("/whep")):
            raise _field("gateway_url", "Only the gateway's address, e.g. http://192.168.1.10:8889 (no stream name)")
        if not face_model.same_url(url, s.gateway_url):
            s.gateway_secret_enc = None
        s.gateway_url = url
    if data.get("gateway_secret"):
        try:
            secret = face_live.check_secret(data["gateway_secret"])
        except ValueError as err:
            raise _field("gateway_secret", str(err)) from None
        if secret:
            actor.not_own({"gateway sign-in": secret, "gateway password": secret.partition(":")[2]})
            s.gateway_secret_enc = secretbox.seal(secret)
    elif data.get("gateway_secret_clear"):
        s.gateway_secret_enc = None


def _field(name: str, msg: str) -> HTTPException:
    return HTTPException(422, [{"loc": ["body", name], "msg": msg, "type": "value_error"}])


def _unique(db: Session, s_id: int | None, name: str | None, url: str | None) -> None:
    for o in db.query(FaceServer).execution_options(skip_scope=True).filter(FaceServer.id != (s_id or 0)):
        if name and o.name.lower() == name.lower():
            raise _field("name", f"A face model called {o.name} already exists")
        if url and face_model.same_url(o.url, url):
            raise _field("url", f"This model is already added as {o.name}")


def _make_default(db: Session, s: FaceServer) -> None:
    db.query(FaceServer).filter(FaceServer.id != s.id).update({FaceServer.is_default: False}, synchronize_session=False)
    s.is_default, s.is_active = True, True


def _camera_url(value: str | None, old_enc: str | None) -> str | None:
    """The sealed camera address: None keeps it (also the masked one sent back), "" clears it."""
    if value is None:
        return old_enc
    value = value.strip()
    if ":***@" in value:
        if value != secretbox.hide_password(secretbox.open_(old_enc) or ""):
            raise _field("camera_url", "Type the camera's password again (it is hidden as ***)")
        return old_enc
    if value and not value.lower().startswith(("rtsp://", "rtsps://", "http://", "https://")):
        raise _field("camera_url", "The camera address starts with rtsp:// (or http:// for an MJPEG camera)")
    return secretbox.seal(value) if value else None


def _live_camera(db: Session, s: FaceServer, camera_id: int | None) -> int | None:
    """The live view's camera: one of this model's cameras with its address saved here."""
    if not camera_id:
        return None
    c = db.query(Camera).execution_options(skip_scope=True).filter(Camera.id == camera_id).first()
    if c is None or not c.is_active or c.server_id not in (s.id, None):
        raise _field("live_camera_id", "Pick one of this model's cameras")
    if not c.url_enc:
        raise _field("live_camera_id", f"{c.name} has no address saved here: add it on Devices -> Cameras")
    return c.id


def _health(db: Session, s: FaceServer) -> None:
    try:
        s.info, s.online, s.last_error = face_model.health(db, server=s), True, None
    except face_model.FaceModelError as err:
        s.online, s.last_error = False, err.detail[:300]
    s.last_check_at = datetime.utcnow()


@router.get("/servers")
def list_servers(db: Session = Depends(get_db), _: Employee = Depends(require_admin)):
    return server_list(db)


def server_list(db: Session, root: bool = False) -> list[dict]:
    rows = db.query(FaceServer).order_by(FaceServer.is_default.desc(), FaceServer.name).all()
    return [_server_view(s, root=root) for s in rows]


@router.post("/servers", status_code=201)
def add_server(payload: ServerIn, _: Employee = Depends(_group_hr)):
    central_settings.root_only(True)


def add(db: Session, payload: ServerIn, actor: Actor, request: Request | None = None) -> dict:
    name, url = payload.name.strip(), _check_url(payload.url)
    _unique(db, None, name, url)
    actor.not_own({"model's API key": payload.api_key})
    secret = device_service.new_secret()
    s = FaceServer(name=name, url=url, api_key_enc=secretbox.seal(payload.api_key) if payload.api_key else None,
                   secret_enc=secretbox.seal(secret), location_ids=payload.location_ids,
                   camera_url_enc=_camera_url(payload.camera_url or "", None),
                   aie_project_id=(payload.aie_project_id or "").strip() or None)
    db.add(s)
    db.flush()
    s.live_camera_id = _live_camera(db, s, payload.live_camera_id)
    if s.live_camera_id:
        s.camera_url_enc = None
    if payload.is_default or face_model.default_server(db) is None:     # the first model is the default
        _make_default(db, s)
    db.commit()
    db.refresh(s)
    _health(db, s)
    db.commit()
    actor.audit(db, "face_server_added", {"name": s.name, "url": s.url, "default": s.is_default},
                request=request, resource_type="face_server", resource_id=s.id)
    return _server_view(s, secret, root=actor.root)


def _get_server(db: Session, server_id: int) -> FaceServer:
    s = db.get(FaceServer, server_id)
    if s is None:
        raise HTTPException(404, "Face model not found")
    return s


@router.put("/servers/{server_id}")
def update_server(server_id: int, payload: ServerUpdate, request: Request, db: Session = Depends(get_db),
                  current_user: Employee = Depends(_group_hr)):
    data = payload.model_dump(exclude_unset=True)
    central_settings.root_only([k for k in SERVER_FIELDS if k in data])
    return update(db, server_id, payload, Actor(current_user), request)


def update(db: Session, server_id: int, payload: ServerUpdate, actor: Actor, request: Request | None = None) -> dict:
    s = _get_server(db, server_id)
    data = payload.model_dump(exclude_unset=True)
    name = data["name"].strip() if data.get("name") else None
    url = _check_url(data["url"]) if data.get("url") else None
    _unique(db, s.id, name, url)
    if "api_key" in data:
        actor.not_own({"model's API key": data["api_key"]})
        s.api_key_enc = secretbox.seal(data["api_key"]) if data["api_key"] else None
    elif url and not face_model.same_url(url, s.url):
        s.api_key_enc = None                  # a key is never sent to another address: typed again if needed
    if name:
        s.name = name
    if url:
        s.url = url
    if "camera_url" in data:
        s.camera_url_enc = _camera_url(data["camera_url"], s.camera_url_enc)
    if "live_camera_id" in data:
        s.live_camera_id = _live_camera(db, s, data["live_camera_id"])
        if s.live_camera_id:
            s.camera_url_enc = None           # a picked camera replaces a typed address
    if "aie_project_id" in data:
        s.aie_project_id = (data["aie_project_id"] or "").strip() or None
    _gateway(s, data, actor)
    if data.get("location_ids") is not None:
        s.location_ids = data["location_ids"]
    if data.get("is_active") is not None:
        if data["is_active"] is False and s.is_default:
            raise _field("is_active", "Make another model the default first")
        s.is_active = data["is_active"]
    if data.get("is_default"):
        _make_default(db, s)
    if url or "api_key" in data:
        _health(db, s)
    db.commit()
    actor.audit(db, "face_server_updated",
                {k: v for k, v in data.items() if k not in ("api_key", "camera_url", "gateway_secret")} |
                {"api_key_changed": "api_key" in data, "camera_changed": "camera_url" in data} |
                ({"gateway_secret_changed": True} if data.get("gateway_secret") else {}),
                request=request, resource_type="face_server", resource_id=s.id)
    return _server_view(s, root=actor.root)


@router.post("/servers/{server_id}/secret")
def new_server_secret(server_id: int, _: Employee = Depends(_group_hr)):
    central_settings.root_only(True)


def new_secret(db: Session, server_id: int, actor: Actor, request: Request | None = None) -> dict:
    s = _get_server(db, server_id)
    secret = device_service.new_secret()
    s.secret_enc = secretbox.seal(secret)
    db.commit()
    actor.audit(db, "face_server_secret_changed", {"name": s.name}, request=request,
                resource_type="face_server", resource_id=s.id)
    return _server_view(s, secret, root=actor.root)


def check(db: Session, server_id: int) -> dict:
    s = _get_server(db, server_id)
    _health(db, s)
    db.commit()
    return _server_view(s, root=True)


@router.delete("/servers/{server_id}", status_code=204)
def delete_server(server_id: int, _: Employee = Depends(_group_hr)):
    central_settings.root_only(True)


def remove(db: Session, server_id: int, actor: Actor, request: Request | None = None) -> None:
    s = _get_server(db, server_id)
    if db.query(Camera).filter(Camera.server_id == s.id, Camera.is_active == True).count():  # noqa: E712
        raise HTTPException(409, "Move or remove this model's cameras first")
    if s.is_default and db.query(FaceServer.id).filter(FaceServer.id != s.id).first():
        raise HTTPException(409, "Make another model the default first")
    db.delete(s)
    db.commit()
    actor.audit(db, "face_server_deleted", {"name": s.name}, request=request,
                resource_type="face_server", resource_id=server_id)


# ─────────────────────────────────────────────────────────────── cameras

class CameraIn(_Named):
    name: str = Field(..., min_length=2, max_length=100)
    server_id: Optional[int] = None                 # None: the default model
    location_id: int
    direction: Direction = "both"
    live_path: Optional[str] = Field(None, max_length=120)    # §78 L: its stream name on the video gateway
    url: str = Field(..., min_length=8, max_length=500)   # rtsp://user:password@host:554/...
    min_score: Optional[float] = Field(None, ge=0.3, le=0.9)   # §77: this camera's face match; None = the setting


class CameraUpdate(_Named):
    name: Optional[str] = Field(None, min_length=2, max_length=100)
    location_id: Optional[int] = None
    direction: Optional[Direction] = None
    live_path: Optional[str] = Field(None, max_length=120)    # §78 L: "" removes it
    url: Optional[str] = Field(None, min_length=8, max_length=500)
    is_active: Optional[bool] = None
    min_score: Optional[float] = Field(None, ge=0.3, le=0.9)   # §77: null clears it (the setting applies)


def _camera_view(db: Session, c: Camera, today_counts: dict | None = None, same_as: dict | None = None,
                 last_seen: dict | None = None) -> dict:
    from app.services import camera_status
    return {"id": c.id, "name": c.name, "server_id": c.server_id, "server": c.server.name if c.server else "Default",
            "location_id": c.location_id, "location": c.location.name if c.location else None,
            "direction": c.direction, "direction_label": DIRECTION_LABELS.get(c.direction, c.direction),
            "url": secretbox.hide_password(secretbox.open_(c.url_enc)), "model_camera_id": c.model_camera_id,
            "live_path": c.live_path or "",                                           # §78 L
            "is_active": c.is_active, "state": c.state, "last_frame_at": _iso(c.last_frame_at),
            "people_now": c.people_now or [], "last_error": c.last_error,
            "offline_since": _iso(c.offline_since), "online": c.offline_since is None and c.state == "running",
            "today": (today_counts or {}).get(c.id, 0),
            # roadmap 25: what is wrong in words, when the model tries again, the same camera added twice
            "status": camera_status.describe(c.state, c.last_error_code, c.last_error),
            "next_try_at": _iso(c.next_try_at), "same_as": (same_as or {}).get(c.id, []),
            "last_seen": (last_seen or {}).get(c.id), "min_score": c.min_score}           # §77


def _last_seen(db: Session, since: datetime) -> dict:
    """{camera id: {name, time}}: the last person each camera punched since `since` (the site's local time)."""
    from sqlalchemy import func
    last = (db.query(func.max(AttendancePunch.id)).filter(AttendancePunch.camera_id.isnot(None),
                                                          AttendancePunch.punched_at >= since)
            .group_by(AttendancePunch.camera_id))
    rows = (db.query(AttendancePunch.camera_id, AttendancePunch.punched_at, Employee.name)
            .join(Employee, Employee.id == AttendancePunch.employee_id).filter(AttendancePunch.id.in_(last)).all())
    return {cid: {"name": name, "time": at.strftime("%H:%M")} for cid, at, name in rows}


def _server(db: Session, server_id: int | None) -> FaceServer | None:
    """A model by id; None: the default one (None again when there is none: cameras from before)."""
    if server_id is None:
        return face_model.default_server(db)
    s = db.get(FaceServer, server_id)
    if s is None:
        raise HTTPException(404, "Face model not found")
    return s


def _server_for_new(db: Session, server_id: int | None) -> FaceServer:
    s = _server(db, server_id)
    if s is None:
        raise HTTPException(400, face_model.NO_MODEL)
    return s


def _site(db: Session, location_id: int) -> Location:
    loc = db.get(Location, location_id)
    if loc is None:
        raise HTTPException(404, "Site not found")
    return loc


def _on_model_already(db: Session, server: FaceServer, url: str) -> dict | None:
    """The model already runs this camera (added there, or from its own .env): this HRMS uses that one."""
    from app.services import camera_status
    key = camera_status.camera_key(url)
    listed = _model(face_model.cameras, db, server=server).get("cameras") or []
    m = next((c for c in listed if c.get("id") and camera_status.camera_key(c.get("url")) == key), None)
    if m is None:
        return None
    known = (db.query(Camera).execution_options(skip_scope=True)
             .filter(Camera.server_id == server.id, Camera.model_camera_id == str(m["id"])).first())
    if known is not None:
        raise _field("url", f"This camera is already added here as {known.name}")
    return m


def _rtsp(url: str) -> str:
    url = url.strip()
    if not url.lower().startswith(("rtsp://", "rtsps://", "http://", "https://")):
        raise HTTPException(400, "The camera address starts with rtsp:// (or http:// for an MJPEG camera)")
    return url


def _live_path(value: str | None) -> str | None:
    """§78 L: the camera's stream name on the site's video gateway (empty: none)."""
    try:
        return face_live.clean_path(value)
    except ValueError as err:
        raise _field("live_path", str(err)) from None


@router.get("/cameras")
def list_cameras(db: Session = Depends(get_db), current_user: Employee = Depends(require_admin)):
    from sqlalchemy import func
    today = location_service.now_in(location_service.timezone_for(db, current_user)).date()   # the site's day, not UTC's
    counts = dict(db.query(AttendancePunch.camera_id, func.count(AttendancePunch.id))
                  .filter(AttendancePunch.camera_id.isnot(None),
                          AttendancePunch.punched_at >= datetime.combine(today, datetime.min.time()))
                  .group_by(AttendancePunch.camera_id).all())
    cams = db.query(Camera).order_by(Camera.is_active.desc(), Camera.name).all()
    from app.services import camera_status
    same = camera_status.same_cameras([(c.id, c.name, secretbox.open_(c.url_enc)) for c in cams if c.is_active])
    seen = _last_seen(db, datetime.combine(today, datetime.min.time()))
    return [_camera_view(db, c, counts, same, seen) for c in cams]


@router.post("/cameras", status_code=201)
def add_camera(payload: CameraIn, request: Request, db: Session = Depends(get_db),
               current_user: Employee = Depends(require_admin)):
    server = _server_for_new(db, payload.server_id)
    _site(db, payload.location_id)
    url = _rtsp(payload.url)
    live_path = _live_path(payload.live_path)            # §78 L: checked before the model is asked
    adopted = False
    try:
        made = face_model.add_camera(db, payload.name.strip(), url, server=server)
    except face_model.FaceModelError as err:
        made = _on_model_already(db, server, url) if err.status_code == 409 else None
        if made is None:
            raise HTTPException(err.status_code, err.detail)
        adopted = True
    c = Camera(name=payload.name.strip(), server_id=server.id, location_id=payload.location_id,
               direction=payload.direction, url_enc=secretbox.seal(url), model_camera_id=str(made.get("id") or ""),
               state=made.get("state"), min_score=payload.min_score)
    db.add(c)
    c.live_path = live_path
    db.flush()
    if adopted:                           # punches the model sent under its own name for it
        device_service.link_earlier_punches(db, c, made.get("name"))
    db.commit()
    db.refresh(c)
    log_action(db, "camera_added", current_user.id,
               {"name": c.name, "site": payload.location_id, "direction": c.direction,
                "url": secretbox.hide_password(url)}, request=request, resource_type="camera", resource_id=c.id)
    return _camera_view(db, c)


@router.put("/cameras/{camera_id}")
def update_camera(camera_id: int, payload: CameraUpdate, request: Request, db: Session = Depends(get_db),
                  current_user: Employee = Depends(require_admin)):
    c = db.get(Camera, camera_id)
    if c is None:
        raise HTTPException(404, "Camera not found")
    data = payload.model_dump(exclude_unset=True)
    if "min_score" in data:                                   # §77
        c.min_score = data["min_score"]
    if data.get("location_id") is not None:
        _site(db, data["location_id"])
        c.location_id = data["location_id"]
    if data.get("direction"):
        c.direction = data["direction"]
    if data.get("name"):
        c.name = data["name"].strip()
    if "live_path" in data:
        c.live_path = _live_path(data["live_path"])          # §78 L
    if data.get("url"):                           # a new address: the server reads it from now on
        url = _rtsp(data["url"])
        server = _server(db, c.server_id)
        if c.model_camera_id:
            try:
                face_model.remove_camera(db, c.model_camera_id, server=server)
            except face_model.FaceModelError:
                pass
        made = _model(face_model.add_camera, db, c.name, url, server=server)
        c.url_enc, c.model_camera_id = secretbox.seal(url), str(made.get("id") or "")
    elif c.is_active and c.state == "missing" and data.get("is_active") is not False and c.url_enc:
        url, server = secretbox.open_(c.url_enc), _server(db, c.server_id)     # Save adds it again (its help text)
        if url:
            made = (server is not None and _on_model_already(db, server, url)) or \
                _model(face_model.add_camera, db, c.name, url, server=server)
            c.model_camera_id, c.state, c.last_error = str(made.get("id") or ""), "connecting", None
    if data.get("is_active") is False and c.is_active:
        if c.model_camera_id:
            try:
                face_model.remove_camera(db, c.model_camera_id, server=_server(db, c.server_id))
            except face_model.FaceModelError:
                pass
        c.is_active, c.offline_since = False, None
    elif data.get("is_active") is True and not c.is_active:
        url = secretbox.open_(c.url_enc)
        if url:
            made = _model(face_model.add_camera, db, c.name, url, server=_server(db, c.server_id))
            c.model_camera_id = str(made.get("id") or "")
        c.is_active = True
    db.commit()
    log_action(db, "camera_updated", current_user.id, {k: (v if k != "url" else secretbox.hide_password(v))
                                                       for k, v in data.items()},
               request=request, resource_type="camera", resource_id=c.id)
    return _camera_view(db, c)


@router.delete("/cameras/{camera_id}", status_code=204)
def delete_camera(camera_id: int, request: Request, db: Session = Depends(get_db),
                  current_user: Employee = Depends(require_admin)):
    c = db.get(Camera, camera_id)
    if c is None:
        raise HTTPException(404, "Camera not found")
    if c.model_camera_id and c.is_active:
        try:
            face_model.remove_camera(db, c.model_camera_id, server=_server(db, c.server_id))
        except face_model.FaceModelError:
            pass
    name = c.name
    db.query(FaceServer).filter(FaceServer.live_camera_id == c.id).update({FaceServer.live_camera_id: None},
                                                                        synchronize_session=False)
    db.delete(c)
    db.commit()
    log_action(db, "camera_deleted", current_user.id, {"name": name}, request=request, resource_type="camera",
               resource_id=camera_id)
    return Response(status_code=204)


class ImportIn(BaseModel):
    server_id: Optional[int] = None
    location_id: int
    model_camera_ids: list[str] = Field(..., min_length=1, max_length=200)   # the ones HR ticked


def _not_known(db: Session, server: FaceServer) -> list[dict]:
    """The model's cameras this HRMS has not added (a shared model lists other companies' too)."""
    listed = _model(face_model.cameras, db, server=server).get("cameras") or []
    known = {c.model_camera_id for c in db.query(Camera).execution_options(skip_scope=True)
             .filter(Camera.server_id == server.id)}
    return [m for m in listed if str(m.get("id") or "") and str(m.get("id")) not in known]


@router.get("/cameras/available")
def available_cameras(server_id: Optional[int] = None, db: Session = Depends(get_db),
                      _: Employee = Depends(require_admin)):
    """A model's cameras not added here yet, for HR to pick from (names and states only)."""
    server = _server_for_new(db, server_id)
    return [{"id": str(m.get("id")), "name": m.get("name") or f"Camera {m.get('id')}", "state": m.get("state")}
            for m in _not_known(db, server)]


@router.post("/cameras/import")
def import_cameras(payload: ImportIn, request: Request, db: Session = Depends(get_db),
                   current_user: Employee = Depends(require_admin)):
    """The model's cameras HR picked, put at a site with direction "both"."""
    server = _server_for_new(db, payload.server_id)
    _site(db, payload.location_id)
    picked = {str(i) for i in payload.model_camera_ids}
    added = []
    for m in _not_known(db, server):
        mid = str(m.get("id"))
        if mid in picked:
            c = Camera(name=(m.get("name") or f"Camera {mid}")[:100], server_id=server.id,
                       location_id=payload.location_id, direction="both", model_camera_id=mid, state=m.get("state"))
            db.add(c)
            db.flush()
            device_service.link_earlier_punches(db, c, m.get("name"))
            added.append(c)
    db.commit()
    log_action(db, "cameras_imported", current_user.id, {"count": len(added), "site": payload.location_id},
               request=request, resource_type="camera")
    return {"imported": len(added), "cameras": [_camera_view(db, c) for c in added]}


@router.post("/cameras/{camera_id}/retry")
def retry_camera(camera_id: int, request: Request, db: Session = Depends(get_db),
                 current_user: Employee = Depends(require_admin)):
    """Roadmap 25: the model tries this camera again now (after fixing its power, network or password)."""
    c = db.get(Camera, camera_id)
    if c is None or not c.model_camera_id or not c.is_active:
        raise HTTPException(404, "Camera not found")
    result = _model(face_model.retry_camera, db, c.model_camera_id, server=_server(db, c.server_id))
    if result.get("retried"):
        c.state, c.next_try_at = "connecting", None
        db.commit()
    log_action(db, "camera_retry", current_user.id, {"name": c.name, "retried": result.get("retried")},
               request=request, resource_type="camera", resource_id=c.id)
    return {"retried": bool(result.get("retried")), "camera": _camera_view(db, c)}


@router.get("/cameras/{camera_id}/snapshot")
def camera_snapshot(camera_id: int, request: Request, db: Session = Depends(get_db),
                    current_user: Employee = Depends(require_admin)):
    c = db.get(Camera, camera_id)
    if c is None or not c.model_camera_id:
        raise HTTPException(404, "Camera not found")
    jpeg = _model(face_model.camera_snapshot, db, c.model_camera_id, server=_server(db, c.server_id))
    log_view_once(db, "camera_snapshot_viewed", current_user.id, f"camera:{c.id}", details={"camera": c.name},
                  request=request, resource_type="camera", resource_id=c.id)          # §77
    return Response(content=jpeg, media_type="image/jpeg", headers={"Cache-Control": "no-store"})


# ─────────────────────────────────────────────────────────────── biometric machines

class MachineUpdate(_Named):
    name: Optional[str] = Field(None, max_length=100)
    kind: Optional[Literal["zkteco", "essl", "turnstile", "other"]] = None
    location_id: Optional[int] = None
    direction: Optional[Direction] = None
    is_active: Optional[bool] = None


def _machine_view(m: BiometricDevice) -> dict:
    return {"id": m.id, "serial": m.serial, "name": m.name, "kind": m.kind, "location_id": m.location_id,
            "location": m.location.name if m.location else None, "direction": m.direction,
            "direction_label": DIRECTION_LABELS.get(m.direction, m.direction), "is_active": m.is_active,
            "last_seen_at": _iso(m.last_seen_at), "last_ip": m.last_ip, "offline_since": _iso(m.offline_since),
            "online": m.is_active and m.offline_since is None and m.last_seen_at is not None, "info": m.info}


@router.get("/biometric")
def list_machines(db: Session = Depends(get_db), _: Employee = Depends(require_admin)):
    # New machines have no site yet: Group HR sees them (a scoped HR Head only theirs)
    q = db.query(BiometricDevice) if org_scope.current(db) is not None else \
        db.query(BiometricDevice).execution_options(skip_scope=True)
    return [_machine_view(m) for m in q.order_by(BiometricDevice.is_active, BiometricDevice.serial)]


@router.put("/biometric/{machine_id}")
def update_machine(machine_id: int, payload: MachineUpdate, request: Request, db: Session = Depends(get_db),
                   current_user: Employee = Depends(require_admin)):
    m = (db.query(BiometricDevice).execution_options(skip_scope=org_scope.current(db) is None)
         .filter(BiometricDevice.id == machine_id).first())
    if m is None:
        raise HTTPException(404, "Machine not found")
    data = payload.model_dump(exclude_unset=True)
    if data.get("location_id") is not None:
        _site(db, data["location_id"])
    if data.get("is_active") and not (data.get("location_id") or m.location_id):
        raise HTTPException(400, "Give the machine its site before turning it on")
    for k, v in data.items():
        if v is not None:          # a name is changed, never cleared
            setattr(m, k, v)
    if data.get("is_active") is False:
        m.offline_since = None
    db.commit()
    log_action(db, "biometric_device_updated", current_user.id, {"serial": m.serial, **data}, request=request,
               resource_type="biometric_device", resource_id=m.id)
    return _machine_view(m)


@router.post("/biometric/import")
async def import_punches(request: Request, file: UploadFile = File(...), machine_id: Optional[int] = Form(None),
                         db: Session = Depends(get_db), current_user: Employee = Depends(require_admin)):
    """A punch export (CSV: user id, date-time, optional direction), e.g. from a USB stick."""
    raw = await file.read()
    if len(raw) > 5 * 1024 * 1024:
        raise HTTPException(400, "The file must be under 5 MB")
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("latin-1")
    rows, problems = device_service.parse_csv(text)
    if not rows and problems:
        raise HTTPException(400, problems[0])
    machine = db.get(BiometricDevice, machine_id) if machine_id else None
    recorded, skipped = 0, []
    for r in sorted(rows, key=lambda r: r["at"]):
        out = device_service.machine_punch(db, machine, r["pin"], r["at"], r["direction"], r["by_code"])
        if out.get("recorded") and not out.get("duplicate"):
            recorded += 1
        elif not out.get("recorded"):
            skipped.append(f"{r['pin']} {r['at']:%Y-%m-%d %H:%M}: {out.get('reason')}")
    log_action(db, "biometric_punches_imported", current_user.id,
               {"file": file.filename, "rows": len(rows), "recorded": recorded, "skipped": len(skipped)},
               request=request, resource_type="biometric_device", resource_id=machine_id)
    return {"rows": len(rows), "recorded": recorded, "skipped": skipped[:50], "problems": problems[:20]}


# ─────────────────────────────────────────────────────────────── not matched

def _unmatched_view(u: UnmatchedFace) -> dict:
    return {"id": u.id, "email": u.email, "name": u.name, "camera": u.camera.name if u.camera else None,
            "seen_at": _iso(u.seen_at), "has_photo": bool(u.photo_path and os.path.exists(u.photo_path)),
            "status": u.status, "linked_employee_id": u.linked_employee_id}


@router.get("/unmatched")
def list_unmatched(status: Literal["open", "linked", "ignored", "all"] = "open", db: Session = Depends(get_db),
                   _: Employee = Depends(require_admin)):
    q = (db.query(UnmatchedFace) if org_scope.current(db) is not None
         else db.query(UnmatchedFace).execution_options(skip_scope=True))
    if status != "all":
        q = q.filter(UnmatchedFace.status == status)
    return [_unmatched_view(u) for u in q.order_by(UnmatchedFace.seen_at.desc()).limit(300)]


def _unmatched(db: Session, uid: int) -> UnmatchedFace:
    u = (db.query(UnmatchedFace).execution_options(skip_scope=org_scope.current(db) is None)
         .filter(UnmatchedFace.id == uid).first())
    if u is None:
        raise HTTPException(404, "Not found")
    return u


class LinkIn(BaseModel):
    employee_id: StrictInt       # true / false are not ids


@router.post("/unmatched/{uid}/link")
def link_unmatched(uid: int, payload: LinkIn, request: Request, db: Session = Depends(get_db),
                   current_user: Employee = Depends(require_admin)):
    """This face e-mail is that employee: from now on, and every open detection of it is recorded."""
    u = _unmatched(db, uid)
    emp = db.query(Employee).filter(Employee.id == payload.employee_id).first()
    if emp is None:
        raise HTTPException(404, "Employee not found")
    if not emp.is_active:
        raise HTTPException(422, [{"loc": ["body", "employee_id"], "msg": f"{emp.name} has left", "type": "value_error"}])
    if not db.query(FaceAlias).execution_options(skip_scope=True).filter(FaceAlias.email == u.email).first():
        db.add(FaceAlias(email=u.email, employee_id=emp.id, created_by=current_user.id))
    from app.services.attendance_punch import PunchExtra, punch_context, record_sighting
    recorded = skipped = 0
    for o in (db.query(UnmatchedFace).execution_options(skip_scope=True)
              .filter(UnmatchedFace.email == u.email, UnmatchedFace.status == "open").order_by(UnmatchedFace.seen_at)):
        cam = o.camera
        when = o.seen_at if o.seen_at.tzinfo else o.seen_at.replace(tzinfo=timezone.utc)   # stored as UTC
        ctx = punch_context(db, emp, when)
        if timesheet_service.is_locked(db, emp.id, ctx.day):
            skipped += 1                  # a signed-off month is not re-judged
            o.status, o.linked_employee_id, o.decided_by = "linked", emp.id, current_user.id
            continue
        try:
            record_sighting(db, emp, when, ctx=ctx, direction=device_service.direction_of(cam.direction) if cam else None,
                            device_id=cam.name if cam else None,
                            extra=PunchExtra(camera_id=cam.id if cam else None, location_id=o.location_id,
                                             photo_path=o.photo_path))
            recorded += 1
        except ValueError:
            pass
        o.status, o.linked_employee_id, o.decided_by = "linked", emp.id, current_user.id
    db.commit()
    log_action(db, "face_linked", current_user.id,
               {"email": u.email, "employee_id": emp.id, "recorded": recorded, "skipped_signed_off": skipped},
               request=request, resource_type="employee", resource_id=emp.id)
    return {"linked": u.email, "employee_id": emp.id, "recorded": recorded, "skipped_signed_off": skipped}


@router.post("/unmatched/{uid}/ignore")
def ignore_unmatched(uid: int, request: Request, db: Session = Depends(get_db),
                     current_user: Employee = Depends(require_admin)):
    u = _unmatched(db, uid)
    u.status, u.decided_by = "ignored", current_user.id
    db.commit()
    log_action(db, "face_ignored", current_user.id, {"email": u.email}, request=request,
               resource_type="unmatched_face", resource_id=u.id)
    return _unmatched_view(u)


@router.get("/unmatched/{uid}/photo")
def unmatched_photo(uid: int, request: Request, db: Session = Depends(get_db),
                    current_user: Employee = Depends(require_admin)):
    u = _unmatched(db, uid)
    if not u.photo_path or not os.path.exists(u.photo_path):
        raise HTTPException(404, "No picture")
    log_view_once(db, "unmatched_face_viewed", current_user.id, f"unmatched:{u.id}", details={"unmatched_id": u.id},
                  request=request, resource_type="unmatched_face", resource_id=u.id)   # §77
    return filestore.send(u.photo_path, media_type="image/jpeg")


# ─────────────────────────────────────────────────────────────── outages and health

def _outage_view(o: DeviceOutage) -> dict:
    dev = o.camera or o.biometric
    return {"id": o.id, "kind": "camera" if o.camera_id else "biometric",
            "name": (dev.name or getattr(dev, "serial", "")) if dev else "removed device",
            "location_id": o.location_id, "started_at": _iso(o.started_at), "ended_at": _iso(o.ended_at),
            "reason": o.reason}


@router.get("/outages")
def list_outages(day: Optional[date] = None, db: Session = Depends(get_db),
                 current_user: Employee = Depends(get_current_user)):
    """A day's outages; staff see their own site's (the Attendance page explains a missing punch)."""
    timesheet_service.ensure_day_in_range(day, "day")
    day = day or location_service.now_in(location_service.timezone_for(db, current_user)).date()
    if current_user.role == "admin":
        rows = device_service.outages_on(db, day)
    else:
        loc = location_service.location_for(db, current_user)
        rows = device_service.outages_on(db, day, [loc.id] if loc else [])
    return [_outage_view(o) for o in rows]


@router.post("/check")
def check_now(db: Session = Depends(get_db), _: Employee = Depends(require_admin)):
    return device_service.check_health(db)


# ─────────────────────────────────────────────────────────────── punch pictures

@photos_router.get("/punches/{punch_id}/photo")
def punch_photo(punch_id: int, request: Request, db: Session = Depends(get_db),
                current_user: Employee = Depends(get_current_user)):
    p = db.query(AttendancePunch).filter(AttendancePunch.id == punch_id).first()
    if p is None:
        raise HTTPException(404, "Punch not found")
    ensure_self_or_admin(p.employee_id, current_user, db, request, "punch_photo", allow_manager=True)  # 46 A: their manager too
    if not p.photo_path or not os.path.exists(p.photo_path):
        raise HTTPException(404, "No picture for this punch (or it was deleted after the retention period)")
    if current_user.id != p.employee_id:                                   # §77: HR's and managers' views
        log_view_once(db, "punch_photo_viewed", current_user.id, f"punch:{p.id}", details={"punch_id": p.id},
                      request=request, resource_type="employee", resource_id=p.employee_id)
    return filestore.send(p.photo_path, media_type="image/jpeg")
