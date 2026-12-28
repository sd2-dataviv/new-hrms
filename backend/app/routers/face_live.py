"""
§78 L (ADR 0020): live camera video from a site gateway. The HRMS answers only the connection; the video goes from
the gateway to the browser, around the HRMS.

  GET/PUT /face/live                    the mode: relay (through the HRMS) / gateway / off (change: Group HR)
  POST    /face/live/{camera_id}/whep   the browser's WebRTC offer (application/sdp) -> 201, the gateway's answer and
                                        X-Live-Session, the handle to hang up (HR, as for a camera picture)
  DELETE  /face/live/session            hang up (X-Live-Session); the gateway's own failures are ignored
"""
import asyncio
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import require_admin, require_group_hr
from app.models.device import Camera, FaceServer
from app.models.employee import Employee
from app.services import face_live, face_model
from app.services.audit_service import log_action, log_view_once

router = APIRouter(prefix="/face/live", tags=["Face Attendance"])
SESSION_HEADER = "X-Live-Session"


class LiveIn(BaseModel):
    mode: Literal["relay", "gateway", "off"]


@router.get("")
def get_live(db: Session = Depends(get_db), _: Employee = Depends(require_admin)):
    return face_live.view(db)


@router.put("")
def put_live(payload: LiveIn, request: Request, db: Session = Depends(get_db),
             current_user: Employee = Depends(require_group_hr)):
    before = face_live.mode(db)
    face_live.save_mode(db, payload.mode)
    db.commit()
    log_action(db, "face_live_mode_changed", current_user.id, {"from": before, "to": payload.mode},
               request=request, resource_type="settings", resource_id="face_live")
    return face_live.view(db)


def _camera(db: Session, camera_id: int) -> Camera:
    cam = db.query(Camera).filter(Camera.id == camera_id).first()          # a scoped HR Head: their sites only
    if cam is None or not cam.is_active:
        raise HTTPException(404, "Camera not found")
    return cam


@router.post("/{camera_id}/whep", status_code=201)
async def whep(camera_id: int, request: Request, db: Session = Depends(get_db),
               current_user: Employee = Depends(require_admin)):
    """WHEP through the HRMS: the viewer's rights and the view's audit here, the offer and answer passed as they are."""
    if face_live.mode(db) != "gateway":
        raise HTTPException(409, face_live.NOT_GATEWAY)
    cam = _camera(db, camera_id)
    server = cam.server if cam.server is not None else face_model.default_server(db)
    if not cam.live_path:
        raise HTTPException(409, f"{cam.name} has no stream name on the video gateway yet: add it with Edit on "
                                 f"Devices \u2192 Cameras.")
    if server is None or not server.gateway_url:
        raise HTTPException(409, "This camera's face model has no video gateway address yet (Devices \u2192 Face "
                                 "Models).")
    if not (request.headers.get("content-type") or "").lower().startswith("application/sdp"):
        raise HTTPException(415, "Send the WebRTC offer as application/sdp.")
    body = await request.body()
    if len(body) > face_live.MAX_SDP:
        raise HTTPException(413, "The WebRTC offer is too large.")
    sdp = body.decode("utf-8", "replace")
    if not sdp.lstrip().startswith("v=0"):
        raise HTTPException(422, "That is not a WebRTC offer (SDP).")
    try:
        answer, session_url = await asyncio.to_thread(face_live.offer, face_live.target(server, cam), sdp)
    except face_live.GatewayError as err:
        raise HTTPException(err.status_code, err.detail) from None
    log_view_once(db, "camera_live_viewed", current_user.id, f"camera:{cam.id}", details={"camera": cam.name},
                  request=request, resource_type="camera", resource_id=cam.id)
    handle = face_live.sign(server.id, cam.id, current_user.id, session_url)
    return Response(content=answer, status_code=201, media_type="application/sdp",
                    headers={SESSION_HEADER: handle, "Cache-Control": "no-store"})


@router.delete("/session", status_code=204)
def hang_up(request: Request, db: Session = Depends(get_db), current_user: Employee = Depends(require_admin)):
    """The player closed: the gateway's session ends now (it also ends by itself when the browser goes)."""
    data = face_live.unsign(request.headers.get(SESSION_HEADER))
    if data is None or data.get("v") != current_user.id:
        raise HTTPException(400, "Unknown or expired live video session.")
    server = db.get(FaceServer, data.get("s"))
    if server is not None:
        face_live.hang_up(server, data.get("url"))
    return Response(status_code=204)
