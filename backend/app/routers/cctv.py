"""
Roadmap §68: CCTV alerts for cash-handling and vault areas. The rules are in services/cctv_alerts.py.

  POST   /cctv/events                       a detection source (signed: X-Cctv-Source, X-Timestamp, X-Signature)
  POST   /cctv/heartbeat                    the same source: its cameras' states
  GET    /cctv/alerts                       CCTV staff: the queue of their sites
  GET    /cctv/alerts/{id}                  one alert: details, events, pictures, actions
  POST   /cctv/alerts/{id}/{action}         acknowledge / assign / note / escalate / resolve / false-positive;
                                            a supervisor: reopen / hold / release
  GET    /cctv/evidence/{id}.jpg            a picture, watermarked, every view logged
  POST   /cctv/alerts/{id}/export           a supervisor: ZIP of the pictures, the alert and a hash manifest
  GET    /cctv/dashboard                    counts, response times, false positives, camera uptime
  GET    /cctv/setup                        HR (area "cctv"): zones, cameras, rules, sources, staff
  POST/PUT/DELETE /cctv/setup/{zones|cameras|rules|sources|staff}[/{id}]
  POST   /cctv/setup/sources/{id}/rotate    a new secret, shown once
"""
from datetime import date, timedelta
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field, ValidationError, field_validator
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import get_current_user, require_admin
from app.core.errors import AppError
from app.models.cctv import LEVELS, SEVERITIES, WHEN, ZONE_KINDS
from app.models.employee import Employee
from app.services import cctv_alerts as svc

router = APIRouter(prefix="/cctv", tags=["CCTV alerts"])


# ─────────────────────────────────────────────────────────────── the detection source

class ModelIn(BaseModel):
    name: Optional[str] = Field(None, max_length=60)
    version: Optional[str] = Field(None, max_length=40)


class EventIn(BaseModel):
    v: Literal[1] = 1
    event_id: str = Field(..., min_length=1, max_length=100)
    camera: str = Field(..., min_length=1, max_length=100)
    type: str = Field(..., min_length=1, max_length=40, pattern=r"^[a-z0-9_.\-]+$")
    confidence: float = Field(..., ge=0, le=1)
    occurred_at: str = Field(..., max_length=40)
    model: ModelIn = ModelIn()
    snapshots: list[str] = Field(default_factory=list, max_length=svc.MAX_PICTURES)
    clip_url: Optional[str] = Field(None, max_length=500)

    @field_validator("clip_url")
    @classmethod
    def _url(cls, v):
        if v and not v.startswith(("https://", "http://")):
            raise ValueError("A link starting with https://")
        return v


class CameraState(BaseModel):
    camera: str = Field(..., min_length=1, max_length=100)
    state: Literal["online", "offline", "error"]
    error: Optional[str] = Field(None, max_length=300)


class HeartbeatIn(BaseModel):
    v: Literal[1] = 1
    cameras: list[CameraState] = Field(default_factory=list, max_length=1000)


async def raw_body(request: Request) -> bytes:
    """The body as sent (the signature is over these bytes), refused early when too big."""
    try:
        size = int(request.headers.get("content-length") or 0)
    except ValueError:
        size = 0
    if size > svc.MAX_BODY:
        raise AppError(413, "The request is too big (1.5 MB at most)", code="too_big")
    raw = await request.body()
    if len(raw) > svc.MAX_BODY:
        raise AppError(413, "The request is too big (1.5 MB at most)", code="too_big")
    return raw


def _parse(model, raw: bytes):
    try:
        return model.model_validate_json(raw)
    except ValidationError as e:
        raise HTTPException(422, [{"loc": ["body", *map(str, x["loc"])], "type": x["type"], "msg": x["msg"]}
                                  for x in e.errors()]) from None


@router.post("/events", status_code=202)
def event(request: Request, raw: bytes = Depends(raw_body), db: Session = Depends(get_db)):
    src = svc.verify(db, request.headers.get("x-cctv-source"), request.headers.get("x-timestamp"),
                     request.headers.get("x-signature"), raw)
    body = _parse(EventIn, raw)
    data = {**body.model_dump(), "occurred_at": svc.utc_of(body.occurred_at)}
    return svc.ingest(db, src, data, svc.pictures_of(body.snapshots))


@router.post("/heartbeat")
def heartbeat(request: Request, raw: bytes = Depends(raw_body), db: Session = Depends(get_db)):
    src = svc.verify(db, request.headers.get("x-cctv-source"), request.headers.get("x-timestamp"),
                     request.headers.get("x-signature"), raw)
    body = _parse(HeartbeatIn, raw)
    return svc.heartbeat(db, src, [c.model_dump() for c in body.cameras])


# ─────────────────────────────────────────────────────────────── CCTV staff

class ActIn(BaseModel):
    note: Optional[str] = Field(None, max_length=500)
    assignee_id: Optional[int] = None


class ExportIn(BaseModel):
    reason: str = Field(..., min_length=3, max_length=500)


@router.get("/alerts")
def alerts(status: Optional[str] = None, severity: Optional[str] = None, site: Optional[int] = None,
           zone: Optional[int] = None, day_from: Optional[date] = None, day_to: Optional[date] = None,
           page: int = 1, size: int = 50, db: Session = Depends(get_db), user: Employee = Depends(get_current_user)):
    return svc.alerts(db, user, status, severity, site, zone, day_from, day_to, page, size)


@router.get("/alerts/{alert_id}")
def alert(alert_id: int, db: Session = Depends(get_db), user: Employee = Depends(get_current_user)):
    return svc.alert_view(db, user, alert_id)


@router.post("/alerts/{alert_id}/export")
def export(alert_id: int, body: ExportIn, request: Request, db: Session = Depends(get_db),
           user: Employee = Depends(get_current_user)):
    data, name = svc.export_zip(db, user, alert_id, body.reason, request)
    return Response(data, media_type="application/zip", headers={"Content-Disposition": f'attachment; filename="{name}"',
                                                                 "Cache-Control": "no-store"})


@router.post("/alerts/{alert_id}/{action}")
def act(alert_id: int, action: str, request: Request, body: ActIn = ActIn(), db: Session = Depends(get_db),
        user: Employee = Depends(get_current_user)):
    return svc.act(db, user, alert_id, action, body.note, body.assignee_id, request)


@router.get("/evidence/{evidence_id}.jpg")
def evidence(evidence_id: int, request: Request, db: Session = Depends(get_db),
             user: Employee = Depends(get_current_user)):
    return Response(svc.evidence_jpeg(db, user, evidence_id, request), media_type="image/jpeg",
                    headers={"Cache-Control": "no-store"})


@router.get("/dashboard")
def dashboard(day_from: Optional[date] = None, day_to: Optional[date] = None, site: Optional[int] = None,
              db: Session = Depends(get_db), user: Employee = Depends(get_current_user)):
    to = day_to or date.today()
    return svc.dashboard(db, user, day_from or to - timedelta(days=6), to, site)


# ─────────────────────────────────────────────────────────────── setup (HR)

class ZoneIn(BaseModel):
    location_id: Optional[int] = None
    code: Optional[str] = Field(None, min_length=1, max_length=30, pattern=r"^[A-Za-z0-9_\-]+$")
    name: Optional[str] = Field(None, min_length=1, max_length=100)
    kind: Optional[Literal[ZONE_KINDS]] = None
    purpose: Optional[str] = Field(None, min_length=5, max_length=300)
    owner_id: Optional[int] = None
    retention_days: Optional[int] = Field(None, ge=1, le=365)
    hours: Optional[dict] = None
    is_active: Optional[bool] = None


class SourceIn(BaseModel):
    entity_id: Optional[int] = None
    name: Optional[str] = Field(None, min_length=1, max_length=100)
    approved_versions: Optional[list[str]] = Field(None, max_length=50)
    is_active: Optional[bool] = None


class CameraIn(BaseModel):
    source_id: Optional[int] = None
    source_ref: Optional[str] = Field(None, min_length=1, max_length=100)
    zone_id: Optional[int] = None
    name: Optional[str] = Field(None, min_length=1, max_length=100)
    vms_channel: Optional[str] = Field(None, max_length=100)
    is_active: Optional[bool] = None


class RuleIn(BaseModel):
    zone_id: Optional[int] = None
    event_type: Optional[str] = Field(None, min_length=1, max_length=40, pattern=r"^[a-z0-9_.\-]+$")
    label: Optional[str] = Field(None, min_length=1, max_length=100)
    min_confidence: Optional[float] = Field(None, ge=0, le=1)
    severity: Optional[Literal[SEVERITIES]] = None
    when: Optional[Literal[WHEN]] = None
    dedupe_minutes: Optional[int] = Field(None, ge=1, le=240)
    is_active: Optional[bool] = None


class StaffIn(BaseModel):
    employee_id: int
    location_id: int
    level: Literal[LEVELS] = "operator"


_NEW = {"zones": ("location_id", "code", "name", "purpose"), "sources": ("entity_id", "name"),
        "cameras": ("source_id", "source_ref", "zone_id", "name"), "rules": ("zone_id", "event_type", "label")}


def _data(kind: str, body: BaseModel, new: bool) -> dict:
    data = body.model_dump(exclude_unset=True)
    if new:
        missing = [k for k in _NEW[kind] if data.get(k) in (None, "")]
        if missing:
            raise HTTPException(422, [{"loc": ["body", k], "type": "missing", "msg": "Field required"} for k in missing])
    return data


@router.get("/setup")
def setup(db: Session = Depends(get_db), hr: Employee = Depends(require_admin)):
    from app.models.location import Location
    from app.models.org import LegalEntity
    out = svc.setup_list(db)
    out["sites"] = [{"id": s.id, "name": s.name, "entity_id": s.entity_id}
                    for s in db.query(Location).filter(Location.is_active == True).order_by(Location.name)]  # noqa: E712
    out["companies"] = [{"id": e.id, "name": e.name} for e in db.query(LegalEntity).filter(LegalEntity.is_active == True)  # noqa: E712
                        .order_by(LegalEntity.name)]
    return out


@router.post("/setup/zones", status_code=201)
def new_zone(body: ZoneIn, request: Request, db: Session = Depends(get_db), hr: Employee = Depends(require_admin)):
    return svc.save_zone(db, hr, None, _data("zones", body, True), request)


@router.put("/setup/zones/{zid}")
def edit_zone(zid: int, body: ZoneIn, request: Request, db: Session = Depends(get_db),
              hr: Employee = Depends(require_admin)):
    return svc.save_zone(db, hr, zid, _data("zones", body, False), request)


@router.delete("/setup/zones/{zid}", status_code=204)
def remove_zone(zid: int, request: Request, db: Session = Depends(get_db), hr: Employee = Depends(require_admin)):
    svc.delete_zone(db, hr, zid, request)
    return Response(status_code=204)


@router.post("/setup/sources", status_code=201)
def new_source(body: SourceIn, request: Request, db: Session = Depends(get_db), hr: Employee = Depends(require_admin)):
    return svc.save_source(db, hr, None, _data("sources", body, True), request)


@router.put("/setup/sources/{sid}")
def edit_source(sid: int, body: SourceIn, request: Request, db: Session = Depends(get_db),
                hr: Employee = Depends(require_admin)):
    return svc.save_source(db, hr, sid, _data("sources", body, False), request)


@router.post("/setup/sources/{sid}/rotate")
def rotate_source(sid: int, request: Request, db: Session = Depends(get_db), hr: Employee = Depends(require_admin)):
    return svc.rotate_source(db, hr, sid, request)


@router.delete("/setup/sources/{sid}", status_code=204)
def remove_source(sid: int, request: Request, db: Session = Depends(get_db), hr: Employee = Depends(require_admin)):
    svc.delete_source(db, hr, sid, request)
    return Response(status_code=204)


@router.post("/setup/cameras", status_code=201)
def new_camera(body: CameraIn, request: Request, db: Session = Depends(get_db), hr: Employee = Depends(require_admin)):
    return svc.save_camera(db, hr, None, _data("cameras", body, True), request)


@router.put("/setup/cameras/{cid}")
def edit_camera(cid: int, body: CameraIn, request: Request, db: Session = Depends(get_db),
                hr: Employee = Depends(require_admin)):
    return svc.save_camera(db, hr, cid, _data("cameras", body, False), request)


@router.delete("/setup/cameras/{cid}", status_code=204)
def remove_camera(cid: int, request: Request, db: Session = Depends(get_db), hr: Employee = Depends(require_admin)):
    svc.delete_camera(db, hr, cid, request)
    return Response(status_code=204)


@router.post("/setup/rules", status_code=201)
def new_rule(body: RuleIn, request: Request, db: Session = Depends(get_db), hr: Employee = Depends(require_admin)):
    return svc.save_rule(db, hr, None, _data("rules", body, True), request)


@router.put("/setup/rules/{rid}")
def edit_rule(rid: int, body: RuleIn, request: Request, db: Session = Depends(get_db),
              hr: Employee = Depends(require_admin)):
    return svc.save_rule(db, hr, rid, _data("rules", body, False), request)


@router.delete("/setup/rules/{rid}", status_code=204)
def remove_rule(rid: int, request: Request, db: Session = Depends(get_db), hr: Employee = Depends(require_admin)):
    svc.delete_rule(db, hr, rid, request)
    return Response(status_code=204)


@router.post("/setup/staff", status_code=201)
def grant(body: StaffIn, request: Request, db: Session = Depends(get_db), hr: Employee = Depends(require_admin)):
    return svc.save_staff(db, hr, body.model_dump(), request)


@router.delete("/setup/staff/{staff_id}", status_code=204)
def revoke(staff_id: int, request: Request, db: Session = Depends(get_db), hr: Employee = Depends(require_admin)):
    svc.delete_staff(db, hr, staff_id, request)
    return Response(status_code=204)
