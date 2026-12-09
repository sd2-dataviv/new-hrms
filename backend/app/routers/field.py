"""Roadmap 34 I1: field staff (visits, the GPS trail while the app is open). Logic in services/field.py.
35 C: the live map, alerts, work areas and the phone's background points (services/field_live.py)."""
from datetime import date, timedelta
from typing import Optional

from fastapi import APIRouter, Depends, File, Form, Header, HTTPException, Request, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import get_current_user, require_admin, require_hr_area
from app.models.employee import Employee
from app.models.field import FieldVisit
from app.services import field as svc
from app.services import field_live as live_svc
from app.services import timesheet_service
from app.services.audit_service import log_action

router = APIRouter(prefix="/field", tags=["Field staff"])


class ConsentIn(BaseModel):
    version: int
    lang: Optional[str] = Field(None, max_length=5)


class PointIn(BaseModel):
    lat: float
    lng: float
    accuracy: Optional[float] = None
    captured_at: Optional[str] = Field(None, max_length=40)
    client_uuid: Optional[str] = Field(None, max_length=64)
    mock: Optional[bool] = None
    provider: Optional[str] = Field(None, max_length=8)


class PointsIn(BaseModel):
    points: list[PointIn] = Field(default_factory=list, max_length=svc.BATCH)


class BackgroundIn(PointsIn):
    stopped: bool = False


class ZoneIn(BaseModel):
    name: Optional[str] = Field(None, max_length=120)
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    radius_m: Optional[int] = None
    entity_id: Optional[int] = None
    is_active: Optional[bool] = None


class StaffZoneIn(BaseModel):
    employee_ids: list[int] = Field(default_factory=list, max_length=2000)
    zone_id: Optional[int] = None


class PlaceIn(BaseModel):
    name: Optional[str] = Field(None, max_length=150)
    address: Optional[str] = Field(None, max_length=300)
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    radius_m: Optional[int] = None
    entity_id: Optional[int] = None
    is_active: Optional[bool] = None


class StaffIn(BaseModel):
    enabled: bool = True
    vehicle: Optional[str] = None


class SettingsIn(BaseModel):
    interval_min: Optional[int] = None
    keep_days: Optional[int] = None
    max_accuracy_m: Optional[int] = None
    max_speed_kmh: Optional[int] = None
    tile_url: Optional[str] = Field(None, max_length=300)
    tile_attribution: Optional[str] = Field(None, max_length=200)
    no_location_min: Optional[int] = None
    long_stop_min: Optional[int] = None


class MileageIn(BaseModel):
    day: date
    km: float
    vehicle: Optional[str] = None


def _ip(request: Request) -> Optional[str]:
    from app.core.rate_limit import client_ip
    return client_ip(request)


def _emp(db: Session, employee_id: int) -> Employee:
    e = db.get(Employee, employee_id)
    if e is None:
        raise HTTPException(404, "Not found")
    return e


def _visit(db: Session, visit_id: int) -> FieldVisit:
    v = db.get(FieldVisit, visit_id)
    if v is None:
        raise HTTPException(404, "Not found")
    return v


async def _photo(photo: Optional[UploadFile]):
    if photo is not None and photo.filename:
        return photo.filename, await photo.read(5 * 1024 * 1024 + 1)
    return None


def _public_settings(s: dict) -> dict:
    return {k: s[k] for k in ("interval_min", "tile_url", "tile_attribution", "max_accuracy_m", "no_location_min",
                              "long_stop_min")}


# ─────────────────────────────────────────────── the field person

@router.get("/me")
def me(db: Session = Depends(get_db), user: Employee = Depends(get_current_user)):
    row = svc.staff_row(db, user)
    s = svc.settings(db)
    out = {"enabled": bool(row and row.enabled), "consent": svc.consent_ok(row),
           "consent_version": svc.CONSENT_VERSION, "consent_at": svc._iso(row.consent_at) if row else None,
           "withdrawn_at": svc._iso(row.withdrawn_at) if row else None, "vehicle": row.vehicle if row else None,
           "settings": {**_public_settings(s), "keep_days": s["keep_days"], "max_speed_kmh": s["max_speed_kmh"]},
           "is_lead": svc.is_lead(db, user), "is_hr": user.role == "admin",
           "background": bool(row and row.track_key_hash and row.track_key_until and row.track_key_until > svc._now())}
    if out["enabled"]:
        day = svc.today(db, user)
        cur = svc.open_visit(db, user)
        visits = (db.query(FieldVisit).filter(FieldVisit.employee_id == user.id, FieldVisit.day == day)
                  .order_by(FieldVisit.started_at).all())
        out.update(today=day.isoformat(), on_duty=svc.on_duty(db, user),
                   open_visit=svc.visit_view(db, cur, emp=user) if cur else None,
                   km_today=svc.km_of(svc.day_points(db, user, day)),
                   visits_today=[svc.visit_view(db, v, emp=user) for v in visits])
    return out


@router.post("/consent")
def consent(body: ConsentIn, request: Request, db: Session = Depends(get_db),
            user: Employee = Depends(get_current_user)):
    row = svc.give_consent(db, user, body.version, body.lang, _ip(request))
    log_action(db, "field_consent_given", user.id, {"version": row.consent_version, "lang": row.consent_lang},
               request=request, resource_type="employee", resource_id=user.id)
    return {"consent": True, "consent_at": svc._iso(row.consent_at)}


@router.post("/consent/withdraw")
def withdraw(request: Request, db: Session = Depends(get_db), user: Employee = Depends(get_current_user)):
    svc.withdraw(db, user)
    log_action(db, "field_consent_withdrawn", user.id, {}, request=request, resource_type="employee",
               resource_id=user.id)
    return {"consent": False}


@router.post("/points")
def points(body: PointsIn, db: Session = Depends(get_db), user: Employee = Depends(get_current_user)):
    return svc.add_points(db, user, [p.model_dump() for p in body.points])


# 35 C: the Android app's background service (a tracking key, not the sign-in)

@router.post("/tracking/start")
def tracking_start(request: Request, db: Session = Depends(get_db), user: Employee = Depends(get_current_user)):
    out = live_svc.start_tracking(db, user)
    log_action(db, "field_background_started", user.id, {"until": out["until"]}, request=request,
               resource_type="employee", resource_id=user.id)
    return out


@router.post("/tracking/stop")
def tracking_stop(request: Request, db: Session = Depends(get_db), user: Employee = Depends(get_current_user)):
    live_svc.stop_tracking(db, user)
    return {"stopped": True}


@router.post("/points/bg")
def background_points(body: BackgroundIn, db: Session = Depends(get_db),
                      x_track_key: Optional[str] = Header(None)):
    return live_svc.background_points(db, x_track_key, [p.model_dump() for p in body.points], body.stopped)


@router.get("/places")
def list_places(q: str = "", lat: Optional[float] = None, lng: Optional[float] = None, all: bool = False,
                db: Session = Depends(get_db), user: Employee = Depends(get_current_user)):
    row = svc.staff_row(db, user)
    if not (row and row.enabled) and not svc.is_lead(db, user):
        raise HTTPException(403, "Field visits are not on for you. Ask HR.")
    return svc.places(db, user, q, lat, lng, include_inactive=all and user.role == "admin",
                      limit=2000 if user.role == "admin" else 50)


@router.post("/places", status_code=201)
def add_place(body: PlaceIn, request: Request, db: Session = Depends(get_db),
              user: Employee = Depends(require_admin)):
    p = svc.save_place(db, user, body.model_dump(exclude_unset=True))
    log_action(db, "field_place_added", user.id, {"name": p.name}, request=request, resource_type="field_place",
               resource_id=p.id)
    return svc.place_view(p)


@router.put("/places/{place_id}")
def edit_place(place_id: int, body: PlaceIn, request: Request, db: Session = Depends(get_db),
               user: Employee = Depends(require_admin)):
    p = svc.save_place(db, user, body.model_dump(exclude_unset=True), svc.get_place(db, user, place_id))
    log_action(db, "field_place_changed", user.id, {"name": p.name, "active": p.is_active}, request=request,
               resource_type="field_place", resource_id=p.id)
    return svc.place_view(p)


@router.post("/visits/start", status_code=201)
async def start_visit(request: Request, lat: Optional[float] = Form(None), lng: Optional[float] = Form(None),
                      accuracy: Optional[float] = Form(None), place_id: Optional[int] = Form(None),
                      place_name: str = Form(""), address: str = Form(""), new_place: bool = Form(False),
                      note: str = Form(""), client_uuid: str = Form(""), photo: Optional[UploadFile] = File(None),
                      db: Session = Depends(get_db), user: Employee = Depends(get_current_user)):
    v = svc.start_visit(db, user, {"lat": lat, "lng": lng, "accuracy": accuracy, "place_id": place_id,
                                   "place_name": place_name, "address": address, "new_place": new_place,
                                   "note": note, "client_uuid": client_uuid}, await _photo(photo))
    return svc.visit_view(db, v, emp=user)


@router.post("/visits/{visit_id}/end")
async def end_visit(visit_id: int, lat: Optional[float] = Form(None), lng: Optional[float] = Form(None),
                    accuracy: Optional[float] = Form(None), note: str = Form(""),
                    photo: Optional[UploadFile] = File(None), db: Session = Depends(get_db),
                    user: Employee = Depends(get_current_user)):
    v = svc.end_visit(db, user, _visit(db, visit_id), {"lat": lat, "lng": lng, "accuracy": accuracy, "note": note},
                      await _photo(photo))
    return svc.visit_view(db, v, emp=user)


@router.get("/visits/{visit_id}/photo")
def visit_photo(visit_id: int, request: Request, db: Session = Depends(get_db),
                user: Employee = Depends(get_current_user)):
    from app.services import filestore
    v = _visit(db, visit_id)
    emp = _emp(db, v.employee_id)
    if not svc.can_view(db, user, emp):
        raise HTTPException(403, "Not your team")
    path = svc.photo_path(v)
    if not path:
        raise HTTPException(404, "No photo")
    if user.id != emp.id:
        log_action(db, "field_visit_photo_viewed", user.id, {"employee_id": emp.id, "visit_id": v.id},
                   request=request, resource_type="employee", resource_id=emp.id)
    return filestore.send(path, headers={"Cache-Control": "private, no-store"})


@router.get("/day")
def day(request: Request, employee_id: Optional[int] = None, day: Optional[date] = None,
        db: Session = Depends(get_db), user: Employee = Depends(get_current_user)):
    """One person's day: the route, the visits, the km. Someone else's is audit-logged."""
    timesheet_service.ensure_day_in_range(day, "day")
    emp = _emp(db, employee_id) if employee_id else user
    if not svc.can_view(db, user, emp):
        raise HTTPException(403, "Not your team")
    d = day or svc.today(db, emp)
    out = svc.day_view(db, emp, d)
    if user.id != emp.id:
        log_action(db, "field_trail_viewed", user.id, {"employee_id": emp.id, "day": d.isoformat(),
                                                       "points": len(out["points"])},
                   request=request, resource_type="employee", resource_id=emp.id)
    return out


@router.get("/mileage")
def get_mileage(day: Optional[date] = None, db: Session = Depends(get_db),
                user: Employee = Depends(get_current_user)):
    timesheet_service.ensure_day_in_range(day, "day")
    return svc.mileage(db, user, day or svc.today(db, user))


@router.post("/mileage", status_code=201)
def post_mileage(body: MileageIn, request: Request, db: Session = Depends(get_db),
                 user: Employee = Depends(get_current_user)):
    claim, line = svc.claim_mileage(db, user, body.day, body.km, body.vehicle)
    log_action(db, "field_mileage_claimed", user.id, {"day": body.day.isoformat(), "km": body.km},
               request=request, resource_type="expense_claim", resource_id=claim.id)
    return {"claim_id": claim.id, "line_id": line.id, "title": claim.title}


# ─────────────────────────────────────────────── managers and HR

@router.get("/team")
def team(request: Request, db: Session = Depends(get_db), user: Employee = Depends(get_current_user)):
    """The team's "last seen" (each person's latest point): audit-logged."""
    rows = svc.last_seen(db, user)
    seen = [r["employee"]["id"] for r in rows if r["last"]]
    if seen:
        log_action(db, "field_last_seen_viewed", user.id, {"employee_ids": seen[:200], "count": len(seen)},
                   request=request, resource_type="field_team")
    return {"people": rows, "settings": _public_settings(svc.settings(db)), "is_hr": user.role == "admin"}


def _period(db: Session, user: Employee, start: Optional[date], end: Optional[date]) -> tuple[date, date]:
    timesheet_service.ensure_day_in_range(start, "start")
    timesheet_service.ensure_day_in_range(end, "end")
    end = end or svc.today(db, user)
    start = start or end - timedelta(days=30)
    if start > end or (end - start).days > 366:
        raise HTTPException(422, "Choose up to a year, start before end")
    return start, end


@router.get("/visits")
def visits(request: Request, start: Optional[date] = None, end: Optional[date] = None,
           employee_id: Optional[int] = None, db: Session = Depends(get_db),
           user: Employee = Depends(get_current_user)):
    start, end = _period(db, user, start, end)
    rows = svc.visits_report(db, user, start, end, employee_id)
    log_action(db, "field_visits_viewed", user.id, {"start": start.isoformat(), "end": end.isoformat(),
                                                    "employee_id": employee_id, "rows": len(rows)},
               request=request, resource_type="field_visits")
    return rows


@router.get("/visits.xlsx")
def visits_xlsx(request: Request, start: Optional[date] = None, end: Optional[date] = None,
                employee_id: Optional[int] = None, db: Session = Depends(get_db),
                user: Employee = Depends(get_current_user)):
    from app.services import excel
    start, end = _period(db, user, start, end)
    rows = svc.visits_report(db, user, start, end, employee_id)
    log_action(db, "field_visits_downloaded", user.id, {"start": start.isoformat(), "end": end.isoformat(),
                                                        "employee_id": employee_id, "rows": len(rows)},
               request=request, resource_type="field_visits")
    return Response(svc.visits_xlsx(rows, start, end), media_type=excel.XLSX,
                    headers={"Content-Disposition": f'attachment; filename="field_visits_{start}_{end}.xlsx"'})


@router.get("/live")
def live_map(request: Request, refresh: bool = False, db: Session = Depends(get_db),
             user: Employee = Depends(get_current_user)):
    out = live_svc.live(db, user)
    seen = [p["id"] for p in out["people"]]
    # the page's own 30 s refresh is not logged again
    if not refresh:
        log_action(db, "field_live_viewed", user.id, {"employee_ids": seen[:200], "count": len(seen)},
                   request=request)
    return out


@router.get("/alerts")
def list_alerts(day: Optional[date] = None, employee_id: Optional[int] = None, kind: Optional[str] = None,
                unseen: bool = False, db: Session = Depends(get_db), user: Employee = Depends(get_current_user)):
    timesheet_service.ensure_day_in_range(day, "day")
    return live_svc.alerts(db, user, day=day, employee_id=employee_id, kind=kind, unseen=unseen)


@router.post("/alerts/{alert_id}/seen")
def alert_seen(alert_id: int, db: Session = Depends(get_db), user: Employee = Depends(get_current_user)):
    return live_svc.alert_view(db, live_svc.mark_seen(db, user, alert_id))


@router.get("/zones")
def list_zones(db: Session = Depends(get_db), user: Employee = Depends(get_current_user)):
    if not svc.is_lead(db, user):
        raise HTTPException(403, "HR and managers only")
    return live_svc.zones(db)


@router.post("/zones", status_code=201)
def add_zone(body: ZoneIn, request: Request, db: Session = Depends(get_db), user: Employee = Depends(require_admin)):
    z = live_svc.save_zone(db, user, body.model_dump(exclude_unset=True))
    log_action(db, "field_zone_added", user.id, {"name": z.name, "radius_m": z.radius_m}, request=request,
               resource_type="field_zone", resource_id=z.id)
    return live_svc.zone_view(z)


@router.put("/zones/{zone_id}")
def edit_zone(zone_id: int, body: ZoneIn, request: Request, db: Session = Depends(get_db),
              user: Employee = Depends(require_admin)):
    from app.models.field import FieldZone
    z = live_svc._zone_query(db).filter(FieldZone.id == zone_id).first()
    if z is None:
        raise HTTPException(404, "Not found")
    z = live_svc.save_zone(db, user, body.model_dump(exclude_unset=True), z)
    log_action(db, "field_zone_changed", user.id, {"name": z.name, "active": z.is_active}, request=request,
               resource_type="field_zone", resource_id=z.id)
    return live_svc.zone_view(z)


@router.put("/staff-zone")
def staff_zone(body: StaffZoneIn, request: Request, db: Session = Depends(get_db),
               user: Employee = Depends(require_admin)):
    n = live_svc.set_zone(db, body.employee_ids, body.zone_id)
    log_action(db, "field_zone_assigned", user.id, {"zone_id": body.zone_id, "people": n}, request=request)
    return {"changed": n}


@router.get("/staff")
def staff(db: Session = Depends(get_db), user: Employee = Depends(require_admin)):
    return svc.staff_list(db)


@router.put("/staff/{employee_id}")
def set_staff(employee_id: int, body: StaffIn, request: Request, db: Session = Depends(get_db),
              user: Employee = Depends(require_admin)):
    emp = _emp(db, employee_id)
    row = svc.set_staff(db, user, emp, body.enabled, body.vehicle)
    log_action(db, "field_staff_set", user.id, {"employee_id": emp.id, "enabled": row.enabled,
                                                "vehicle": row.vehicle}, request=request,
               resource_type="employee", resource_id=emp.id)
    return svc.staff_view(db, row, emp)


@router.get("/settings")
def get_settings(db: Session = Depends(get_db), user: Employee = Depends(get_current_user)):
    s = svc.settings(db)
    return s if user.role == "admin" else _public_settings(s)


@router.put("/settings")
def put_settings(body: SettingsIn, request: Request, db: Session = Depends(get_db),
                 user: Employee = Depends(require_hr_area("privacy"))):
    s = svc.save_settings(db, body.model_dump(exclude_none=True))
    log_action(db, "field_settings_changed", user.id, body.model_dump(exclude_none=True), request=request,
               resource_type="field_settings")
    return s
