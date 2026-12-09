"""
Roadmap 34 I1: field staff (visits and the GPS trail while the web app is open).

  who        HR turns a person on (field_staff); the person agrees once (CONSENT_VERSION) and may withdraw.
             No point is kept without that consent, and none outside their punch-in -> punch-out (on_duty).
  trail      the app sends a point every few minutes while it is open; points with poor accuracy or an
             impossible speed from the point before are dropped. km_of() skips GPS jitter.
  visits     start / end at a customer place (saved by HR or added on the spot), with location, photo, note
  views      a day map per person, the team's "last seen", a visits report (Excel); each view of
             someone else's trail is audit-logged by the router
  mileage    the day's km offered as a mileage line in Expenses (the person confirms)
  retention  purge(): points older than keep_days deleted daily (legal holds skip); open visits closed after a day
35 C: consent v2 (the Android app keeps tracking while closed, on duty only), points from the phone's
background service (source "background", a tracking key instead of the sign-in), the mock flag, and after
each batch the alerts and the day's km (services/field_live.py).
"""
from __future__ import annotations

import json
import os
import uuid as uuidlib
from collections import Counter
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.models.app_setting import AppSetting
from app.models.attendance import AttendanceLog, AttendancePunch
from app.models.employee import Employee
from app.models.field import FieldPlace, FieldStaff, FieldVisit, LocationPoint
from app.services import location_service
from app.services.attendance_punch import EXPLICIT_KINDS
from app.services.geofence import haversine_m

FILES_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), "stored_documents", "field")
CONSENT_VERSION = 2          # 35 C: v2 covers the Android app tracking while closed
SETTINGS_KEY = "field_settings"
OSM_TILES = "https://tile.openstreetmap.org/{z}/{x}/{y}.png"
DEFAULTS = {"interval_min": 3, "keep_days": 90, "tile_url": OSM_TILES,
            "tile_attribution": "© OpenStreetMap contributors", "max_accuracy_m": 100, "max_speed_kmh": 150,
            "no_location_min": 20, "long_stop_min": 45}
DUTY_WINDOW_H = 16           # a punch-in older than this no longer counts as on duty
MAX_AGE_H = 48               # an offline point older than this is refused
FUTURE_S = 300
BATCH = 500
MIN_STEP_M = 30              # moves smaller than this (or the fixes' accuracy) are jitter
VEHICLES = ("car", "two_wheeler")
DROP_REASONS = ("invalid", "duplicate", "future", "too_old", "no_consent", "accuracy", "off_duty", "speed")


def _err(field: str, msg: str, code: int = 422) -> HTTPException:
    return HTTPException(code, [{"loc": ["body", field], "msg": msg, "type": "value_error"}] if code == 422 else msg)


def _now() -> datetime:
    return location_service.utc_now().astimezone(timezone.utc).replace(tzinfo=None)


def _iso(d: datetime | None) -> str | None:
    return d.isoformat() + "Z" if d else None


def _clean(v, n: int) -> str | None:
    v = " ".join(str(v or "").split())[:n]
    return v or None


# ─────────────────────────────────────────────── settings

def settings(db: Session) -> dict:
    row = db.get(AppSetting, SETTINGS_KEY)
    out = dict(DEFAULTS)
    if row and row.value:
        try:
            out.update({k: v for k, v in json.loads(row.value).items() if k in DEFAULTS})
        except ValueError:
            pass
    return out


def _int(values: dict, key: str, lo: int, hi: int) -> int:
    try:
        v = int(values[key])
    except (TypeError, ValueError):
        raise _err(key, f"A whole number from {lo} to {hi}") from None
    if not lo <= v <= hi:
        raise _err(key, f"A whole number from {lo} to {hi}")
    return v


def save_settings(db: Session, values: dict) -> dict:
    s = settings(db)
    if "interval_min" in values:
        s["interval_min"] = _int(values, "interval_min", 2, 5)
    if "keep_days" in values:
        s["keep_days"] = _int(values, "keep_days", 7, 730)
    if "max_accuracy_m" in values:
        s["max_accuracy_m"] = _int(values, "max_accuracy_m", 20, 500)
    if "max_speed_kmh" in values:
        s["max_speed_kmh"] = _int(values, "max_speed_kmh", 30, 300)
    if "no_location_min" in values:
        s["no_location_min"] = _int(values, "no_location_min", 10, 120)
    if "long_stop_min" in values:
        s["long_stop_min"] = _int(values, "long_stop_min", 15, 240)
    if "tile_url" in values:
        url = str(values["tile_url"] or "").strip() or OSM_TILES
        if not url.startswith("https://") or not all(p in url for p in ("{z}", "{x}", "{y}")) or len(url) > 300:
            raise _err("tile_url", "An https:// address with {z}, {x} and {y}")
        s["tile_url"] = url
    if "tile_attribution" in values:
        s["tile_attribution"] = _clean(values["tile_attribution"], 200) or DEFAULTS["tile_attribution"]
    row = db.get(AppSetting, SETTINGS_KEY)
    if row is None:
        db.add(AppSetting(key=SETTINGS_KEY, value=json.dumps(s)))
    else:
        row.value = json.dumps(s)
    db.commit()
    return s


# ─────────────────────────────────────────────── who is field staff, consent

def staff_row(db: Session, emp: Employee) -> FieldStaff | None:
    return db.query(FieldStaff).filter(FieldStaff.employee_id == emp.id).first()


def consent_ok(row: FieldStaff | None) -> bool:
    return bool(row is not None and row.enabled and row.consent_version == CONSENT_VERSION
                and row.consent_at is not None and row.withdrawn_at is None)


def _tracking(db: Session, emp: Employee) -> FieldStaff:
    row = staff_row(db, emp)
    if row is None or not row.enabled:
        raise HTTPException(403, "Field visits are not on for you. Ask HR.")
    if not consent_ok(row):
        raise HTTPException(403, "Agree to the field tracking notice first")
    return row


def set_staff(db: Session, hr: Employee, emp: Employee, enabled: bool, vehicle: str | None = None) -> FieldStaff:
    from app.services.notification_service import notify
    if vehicle is not None and vehicle not in VEHICLES:
        raise _err("vehicle", "Car or two-wheeler")
    row = staff_row(db, emp)
    first = row is None or not row.enabled
    if row is None:
        row = FieldStaff(employee_id=emp.id)
        db.add(row)
    row.enabled, row.set_by, row.set_at = bool(enabled), hr.id, _now()
    if not row.enabled:
        row.track_key_hash = row.track_key_until = None
    if vehicle is not None:
        row.vehicle = vehicle
    db.commit()
    if enabled and first:
        notify(db, emp.id, "Field visits are on for you",
               "Open Field visits to read what is collected while you are on duty, and agree.",
               category="field", link="/field", created_by=hr.id)
    return row


def give_consent(db: Session, emp: Employee, version: int, lang: str | None, ip: str | None) -> FieldStaff:
    row = staff_row(db, emp)
    if row is None or not row.enabled:
        raise HTTPException(403, "Field visits are not on for you. Ask HR.")
    if int(version or 0) != CONSENT_VERSION:
        raise _err("version", "This notice has changed: read it again")
    row.consent_version, row.consent_at, row.withdrawn_at = CONSENT_VERSION, _now(), None
    row.consent_lang, row.consent_ip = (lang or "en")[:5], (ip or None) and ip[:45]
    db.commit()
    return row


def withdraw(db: Session, emp: Employee) -> FieldStaff:
    row = staff_row(db, emp)
    if row is None or row.consent_at is None or row.withdrawn_at is not None:
        raise HTTPException(409, "You have not agreed to field tracking")
    row.withdrawn_at = _now()
    row.track_key_hash = row.track_key_until = None
    db.commit()
    return row


def staff_view(db: Session, row: FieldStaff, emp: Employee | None = None) -> dict:
    emp = emp or db.get(Employee, row.employee_id)
    return {"employee": _who(emp), "enabled": row.enabled, "vehicle": row.vehicle,
            "consent": consent_ok(row), "consent_at": _iso(row.consent_at), "withdrawn_at": _iso(row.withdrawn_at),
            "set_at": _iso(row.set_at), "zone_id": row.zone_id}


def staff_list(db: Session) -> list[dict]:
    rows = (db.query(FieldStaff, Employee).join(Employee, Employee.id == FieldStaff.employee_id)
            .filter(Employee.is_active == True).order_by(Employee.name).limit(2000).all())  # noqa: E712
    return [staff_view(db, r, e) for r, e in rows]


# ─────────────────────────────────────────────── time and duty

def _tz(db: Session, emp: Employee) -> str:
    return location_service.timezone_for(db, emp)


def to_local(utc: datetime, tz: str) -> datetime:
    return location_service.local_time(utc.replace(tzinfo=timezone.utc), tz)


def day_bounds(day: date, tz: str) -> tuple[datetime, datetime]:
    start = datetime.combine(day, time(0)).replace(tzinfo=ZoneInfo(tz)).astimezone(timezone.utc).replace(tzinfo=None)
    end = datetime.combine(day + timedelta(days=1), time(0)).replace(tzinfo=ZoneInfo(tz)).astimezone(
        timezone.utc).replace(tzinfo=None)
    return start, end


def on_duty(db: Session, emp: Employee, at: datetime | None = None, tz: str | None = None) -> bool:
    """Punched in (a break counts, the user's choice) at `at` (UTC); camera / kiosk days by check-in and check-out."""
    if not emp.is_active:
        return False
    local = to_local(at or _now(), tz or _tz(db, emp))
    since = local - timedelta(hours=DUTY_WINDOW_H)
    last = (db.query(AttendancePunch).filter(AttendancePunch.employee_id == emp.id,
                                             AttendancePunch.kind.in_(EXPLICIT_KINDS),
                                             AttendancePunch.punched_at <= local, AttendancePunch.punched_at >= since)
            .order_by(AttendancePunch.punched_at.desc(), AttendancePunch.id.desc()).first())
    if last is not None:
        return last.kind in ("in", "break_start", "break_end")
    log = (db.query(AttendanceLog).filter(AttendanceLog.employee_id == emp.id, AttendanceLog.login_time.isnot(None),
                                          AttendanceLog.login_time <= local, AttendanceLog.login_time >= since)
           .order_by(AttendanceLog.login_time.desc()).first())
    return log is not None and (log.logout_time is None or log.logout_time > local)


# ─────────────────────────────────────────────── the trail

def _parse_time(v) -> datetime | None:
    if isinstance(v, datetime):
        t = v
    elif isinstance(v, str) and v.strip():
        try:
            t = datetime.fromisoformat(v.strip().replace("Z", "+00:00"))
        except ValueError:
            return None
    else:
        return None
    return t.astimezone(timezone.utc).replace(tzinfo=None) if t.tzinfo else t


def _coords(lat, lng, acc) -> tuple[float, float, float | None] | None:
    try:
        lat, lng = float(lat), float(lng)
        acc = float(acc) if acc not in (None, "") else None
    except (TypeError, ValueError):
        return None
    if not (-90 <= lat <= 90 and -180 <= lng <= 180) or (lat == 0 and lng == 0) or (acc is not None and acc < 0):
        return None
    return lat, lng, acc


def _previous(db: Session, emp_id: int, t: datetime) -> LocationPoint | None:
    return (db.query(LocationPoint).filter(LocationPoint.employee_id == emp_id, LocationPoint.captured_at <= t,
                                           LocationPoint.captured_at >= t - timedelta(hours=12))
            .order_by(LocationPoint.captured_at.desc(), LocationPoint.id.desc()).first())


def _judge(db: Session, emp: Employee, row: FieldStaff, s: dict, t: datetime, lat: float, lng: float,
           acc: float | None, tz: str, now: datetime) -> str | None:
    """Why this point is dropped, or None to keep it."""
    if t > now + timedelta(seconds=FUTURE_S):
        return "future"
    if t < now - timedelta(hours=MAX_AGE_H):
        return "too_old"
    if row.consent_at is None or t < row.consent_at - timedelta(seconds=FUTURE_S):
        return "no_consent"
    if acc is None or acc > s["max_accuracy_m"]:
        return "accuracy"
    if not on_duty(db, emp, t, tz):
        return "off_duty"
    prev = _previous(db, emp.id, t)
    if prev is not None:
        d = haversine_m(prev.lat, prev.lng, lat, lng)
        secs = max((t - prev.captured_at).total_seconds(), 1.0)
        if d / secs * 3.6 > s["max_speed_kmh"] and d > acc + prev.accuracy_m:
            return "speed"
    return None


def _keep(db: Session, emp: Employee, t: datetime, lat: float, lng: float, acc: float, source: str,
          visit_id: int | None = None, client_uuid: str | None = None, mock: bool | None = None,
          provider: str | None = None) -> LocationPoint:
    p = LocationPoint(employee_id=emp.id, captured_at=t, lat=lat, lng=lng, accuracy_m=acc, source=source,
                      visit_id=visit_id, client_uuid=client_uuid, mock=mock, provider=provider)
    db.add(p)
    db.flush()
    return p


PROVIDERS = ("gps", "network", "web")


def add_points(db: Session, emp: Employee, items: list[dict], source: str = "trail") -> dict:
    """A batch from the app (offline ones too): {kept, dropped: {reason: n}}. Nothing kept without consent.
    35 C: a fake-location point is kept (flagged); the batch then feeds the alerts and the day's km."""
    row = _tracking(db, emp)
    s, now, tz = settings(db), _now(), _tz(db, emp)
    dropped: Counter = Counter()
    parsed = []
    for it in (items or [])[:BATCH]:
        c = _coords(it.get("lat"), it.get("lng"), it.get("accuracy"))
        if c is None:
            dropped["invalid"] += 1
            continue
        cu = _clean(it.get("client_uuid"), 64)
        prov = it.get("provider") if it.get("provider") in PROVIDERS else ("web" if source == "trail" else None)
        parsed.append((_parse_time(it.get("captured_at")) or now, c, cu, bool(it.get("mock")), prov))
    parsed.sort(key=lambda x: x[0])
    uuids = {x[2] for x in parsed if x[2]}
    seen = {u for (u,) in db.query(LocationPoint.client_uuid).execution_options(skip_scope=True)
            .filter(LocationPoint.client_uuid.in_(uuids))} if uuids else set()
    kept, new = 0, []
    for t, (lat, lng, acc), cu, mock, prov in parsed:
        if cu and cu in seen:
            dropped["duplicate"] += 1
            continue
        why = _judge(db, emp, row, s, t, lat, lng, acc, tz, now)
        if why:
            dropped[why] += 1
            continue
        new.append(_keep(db, emp, t, lat, lng, acc, source, client_uuid=cu, mock=mock or None, provider=prov))
        if cu:
            seen.add(cu)
        kept += 1
    if source == "trail" and not kept and dropped and set(dropped) <= {"invalid", "future"}:
        raise _err("points", "Latitude -90 to 90, longitude -180 to 180, and a time not in the future")  # 39 BUG-05/06
    db.commit()
    if new:
        from app.services import field_live
        field_live.after_points(db, emp, new)
    return {"kept": kept, "dropped": dict(dropped)}


def km_of(points) -> float:
    """Kilometres along the points in time order; moves inside the fixes' accuracy (jitter) don't count."""
    total, anchor = 0.0, None
    for p in sorted(points, key=lambda x: x.captured_at):
        if anchor is None:
            anchor = p
            continue
        d = haversine_m(anchor.lat, anchor.lng, p.lat, p.lng)
        if d >= max(MIN_STEP_M, (anchor.accuracy_m + p.accuracy_m) / 2):
            total += d
            anchor = p
    return round(total / 1000, 2)


def day_points(db: Session, emp: Employee, day: date, tz: str | None = None) -> list[LocationPoint]:
    start, end = day_bounds(day, tz or _tz(db, emp))
    return (db.query(LocationPoint).filter(LocationPoint.employee_id == emp.id, LocationPoint.captured_at >= start,
                                           LocationPoint.captured_at < end)
            .order_by(LocationPoint.captured_at, LocationPoint.id).all())


def today(db: Session, emp: Employee) -> date:
    return to_local(_now(), _tz(db, emp)).date()


# ─────────────────────────────────────────────── places

def _who(e: Employee | None) -> dict | None:
    return {"id": e.id, "name": e.name, "code": e.employee_code} if e else None


def place_view(p: FieldPlace, lat: float | None = None, lng: float | None = None) -> dict:
    out = {"id": p.id, "name": p.name, "address": p.address, "latitude": p.latitude, "longitude": p.longitude,
           "radius_m": p.radius_m, "source": p.source, "entity_id": p.entity_id, "is_active": p.is_active}
    if lat is not None and lng is not None:
        out["distance_m"] = round(haversine_m(lat, lng, p.latitude, p.longitude))
    return out


def _place_filter(db: Session, user: Employee, q):
    from app.services import org_scope
    if user.role == "admin":
        ents = org_scope.visible_entity_ids(db)
        return q if ents is None else q.filter(or_(FieldPlace.entity_id.is_(None), FieldPlace.entity_id.in_(ents)))
    ent = org_scope.entity_of(db, user)
    return q.filter(or_(FieldPlace.entity_id.is_(None), FieldPlace.entity_id == (ent.id if ent else -1)))


def places(db: Session, user: Employee, text: str = "", lat: float | None = None, lng: float | None = None,
           include_inactive: bool = False, limit: int = 50) -> list[dict]:
    q = _place_filter(db, user, db.query(FieldPlace))
    if not include_inactive:
        q = q.filter(FieldPlace.is_active == True)  # noqa: E712
    if text.strip():
        like = f"%{text.strip()[:60]}%"
        q = q.filter(or_(FieldPlace.name.ilike(like), FieldPlace.address.ilike(like)))
    rows = q.order_by(FieldPlace.name).limit(2000).all()
    out = [place_view(p, lat, lng) for p in rows]
    if lat is not None and lng is not None:
        out.sort(key=lambda x: x["distance_m"])
    return out[:max(1, min(limit, 2000))]


def get_place(db: Session, user: Employee, place_id: int) -> FieldPlace:
    p = _place_filter(db, user, db.query(FieldPlace)).filter(FieldPlace.id == place_id).first()
    if p is None:
        raise HTTPException(404, "No such place")
    return p


def save_place(db: Session, user: Employee, d: dict, place: FieldPlace | None = None, source: str = "hr") -> FieldPlace:
    from app.services import org_scope
    name = _clean(d.get("name", place.name if place else None), 150)
    if not name or len(name) < 2:
        raise _err("name", "The place's name")
    c = _coords(d.get("latitude", place.latitude if place else None),
                d.get("longitude", place.longitude if place else None), None)
    if c is None:
        raise _err("latitude", "The place's location (latitude and longitude)")
    r = d.get("radius_m")
    try:
        radius = int(r if r is not None else (place.radius_m if place else 150))
    except (TypeError, ValueError):
        raise _err("radius_m", "Radius 20 to 5,000 m") from None
    if not 20 <= radius <= 5000:
        raise _err("radius_m", "Radius 20 to 5,000 m")
    if place is None:
        if source == "hr":
            ent = org_scope.ensure_entity(db, d.get("entity_id"))
        else:
            e = org_scope.entity_of(db, user)
            ent = e.id if e else None
        place = FieldPlace(source=source, created_by=user.id, entity_id=ent)
        db.add(place)
    place.name, place.address = name, _clean(d.get("address", place.address), 300)
    place.latitude, place.longitude, place.radius_m = c[0], c[1], radius
    if "is_active" in d and d["is_active"] is not None:
        place.is_active = bool(d["is_active"])
    db.commit()
    return place


# ─────────────────────────────────────────────── visits

def _save_photo(v: FieldVisit, filename: str, data: bytes) -> None:
    from app.services import filestore, wa_media
    if len(data) > 5 * 1024 * 1024:
        raise _err("photo", "The photo is over 5 MB")
    ext = wa_media.sniff(data)
    if ext not in ("jpg", "png", "webp"):
        raise _err("photo", "A JPG, PNG or WebP photo")
    os.makedirs(FILES_DIR, exist_ok=True)
    name = f"fv{v.id}-{uuidlib.uuid4().hex[:12]}.{ext}"
    filestore.write(os.path.join(FILES_DIR, name), data)
    v.photo_stored = name


def photo_path(v: FieldVisit) -> str | None:
    return os.path.join(FILES_DIR, os.path.basename(v.photo_stored)) if v.photo_stored else None


def open_visit(db: Session, emp: Employee) -> FieldVisit | None:
    return (db.query(FieldVisit).filter(FieldVisit.employee_id == emp.id, FieldVisit.status == "open")
            .order_by(FieldVisit.id.desc()).first())


def _visit_point(db: Session, emp: Employee, row: FieldStaff, v: FieldVisit, source: str, lat, lng, acc) -> bool:
    if lat is None or lng is None:
        return False
    s, now, tz = settings(db), _now(), _tz(db, emp)
    if _judge(db, emp, row, s, now, lat, lng, acc, tz, now):
        return False
    _keep(db, emp, now, lat, lng, acc, source, visit_id=v.id)
    return True


def start_visit(db: Session, emp: Employee, d: dict, photo: tuple[str, bytes] | None = None) -> FieldVisit:
    row = _tracking(db, emp)
    cu = _clean(d.get("client_uuid"), 64)
    if cu:
        again = db.query(FieldVisit).filter(FieldVisit.client_uuid == cu).first()
        if again is not None and again.employee_id == emp.id:
            return again
    if not on_duty(db, emp):
        raise HTTPException(409, "Punch in first: visits are recorded only while you are on duty")
    cur = open_visit(db, emp)
    if cur is not None:
        raise HTTPException(409, f"End your visit at {cur.place_name} first")
    c = _coords(d.get("lat"), d.get("lng"), d.get("accuracy"))
    if c is None:
        raise _err("lat", "Your location is needed to start a visit. Allow location access and try again.")
    lat, lng, acc = c
    place = None
    if d.get("place_id"):
        place = get_place(db, emp, int(d["place_id"]))
        if not place.is_active:
            raise _err("place_id", "This place is no longer in use")
    elif d.get("new_place"):
        place = save_place(db, emp, {"name": d.get("place_name"), "address": d.get("address"),
                                     "latitude": lat, "longitude": lng}, source="spot")
    name = place.name if place else _clean(d.get("place_name"), 150)
    if not name:
        raise _err("place_id", "Choose the place, or type its name")
    now, tz = _now(), _tz(db, emp)
    v = FieldVisit(employee_id=emp.id, place_id=place.id if place else None, place_name=name,
                   day=to_local(now, tz).date(), status="open", started_at=now, start_lat=lat, start_lng=lng,
                   start_accuracy=acc, note=_clean(d.get("note"), 500), client_uuid=cu,
                   distance_m=round(haversine_m(lat, lng, place.latitude, place.longitude), 1) if place else None)
    db.add(v)
    db.flush()
    if photo:
        _save_photo(v, *photo)
    _visit_point(db, emp, row, v, "visit_start", lat, lng, acc)
    db.commit()
    return v


def end_visit(db: Session, emp: Employee, v: FieldVisit, d: dict, photo: tuple[str, bytes] | None = None) -> FieldVisit:
    if v.employee_id != emp.id:
        raise HTTPException(403, "Not your visit")
    if v.status != "open":
        raise HTTPException(409, "This visit has already ended")
    row = staff_row(db, emp)
    c = _coords(d.get("lat"), d.get("lng"), d.get("accuracy"))
    v.ended_at, v.status = _now(), "done"
    if c is not None:
        v.end_lat, v.end_lng, v.end_accuracy = c
    note = _clean(d.get("note"), 500)
    if note:
        v.note = f"{v.note} · {note}"[:500] if v.note else note
    if photo and not v.photo_stored:
        _save_photo(v, *photo)
    if c is not None and consent_ok(row):
        _visit_point(db, emp, row, v, "visit_end", *c)
    db.commit()
    return v


def visit_view(db: Session, v: FieldVisit, tz: str | None = None, emp: Employee | None = None) -> dict:
    emp = emp or db.get(Employee, v.employee_id)
    tz = tz or (_tz(db, emp) if emp else location_service.FALLBACK_TIMEZONE)
    place = db.get(FieldPlace, v.place_id) if v.place_id else None
    hm = (lambda x: to_local(x, tz).strftime("%H:%M") if x else None)
    end = v.ended_at
    minutes = round(((end or _now()) - v.started_at).total_seconds() / 60) if v.started_at else None
    at_place = None
    if place is not None and v.distance_m is not None:
        at_place = v.distance_m <= place.radius_m + min(v.start_accuracy or 0, 100)
    return {"id": v.id, "employee": _who(emp), "day": v.day.isoformat(), "status": v.status,
            "place_id": v.place_id, "place": v.place_name, "address": place.address if place else None,
            "place_lat": place.latitude if place else None, "place_lng": place.longitude if place else None,
            "radius_m": place.radius_m if place else None,
            "start": hm(v.started_at), "end": hm(end), "started_at": _iso(v.started_at), "ended_at": _iso(end),
            "minutes": minutes, "lat": v.start_lat, "lng": v.start_lng, "accuracy": v.start_accuracy,
            "end_lat": v.end_lat, "end_lng": v.end_lng, "distance_m": v.distance_m, "at_place": at_place,
            "note": v.note, "photo": f"/api/field/visits/{v.id}/photo" if v.photo_stored else None}


# ─────────────────────────────────────────────── who may see whom

def can_view(db: Session, viewer: Employee, emp: Employee) -> bool:
    from app.services import org_scope
    if viewer.id == emp.id:
        return True
    if viewer.role == "admin":
        scope = org_scope.current(db)
        return scope is None or emp.id in scope.employee_ids
    return emp.reporting_manager_id == viewer.id


def is_lead(db: Session, viewer: Employee) -> bool:
    """HR, or a manager with someone reporting to them."""
    return viewer.role == "admin" or db.query(Employee.id).filter(
        Employee.reporting_manager_id == viewer.id).first() is not None


def _team_query(db: Session, viewer: Employee):
    if not is_lead(db, viewer):
        raise HTTPException(403, "HR and managers only")
    q = (db.query(FieldStaff, Employee).join(Employee, Employee.id == FieldStaff.employee_id)
         .filter(Employee.is_active == True))  # noqa: E712
    if viewer.role != "admin":
        q = q.filter(Employee.reporting_manager_id == viewer.id)
    return q


def day_view(db: Session, emp: Employee, day: date) -> dict:
    tz = _tz(db, emp)
    pts = day_points(db, emp, day, tz)
    visits = (db.query(FieldVisit).filter(FieldVisit.employee_id == emp.id, FieldVisit.day == day)
              .order_by(FieldVisit.started_at).all())
    from app.services import field_live
    return {"employee": _who(emp), "day": day.isoformat(), "timezone": tz, "km": km_of(pts),
            "points": [{"t": to_local(p.captured_at, tz).strftime("%H:%M"), "at": _iso(p.captured_at), "lat": p.lat,
                        "lng": p.lng, "accuracy": p.accuracy_m, "source": p.source, "mock": bool(p.mock)}
                       for p in pts],
            "visits": [visit_view(db, v, tz, emp) for v in visits],
            "stops": field_live.stops_of(pts, tz), "alerts": field_live.alerts_for_day(db, emp, day, tz)}


def last_seen(db: Session, viewer: Employee) -> list[dict]:
    out = []
    now = _now()
    for row, emp in _team_query(db, viewer).order_by(Employee.name).limit(500).all():
        tz = _tz(db, emp)
        last = (db.query(LocationPoint).filter(LocationPoint.employee_id == emp.id)
                .order_by(LocationPoint.captured_at.desc(), LocationPoint.id.desc()).first())
        cur = open_visit(db, emp)
        day = to_local(now, tz).date()
        start, end = day_bounds(day, tz)
        n_visits = db.query(func.count(FieldVisit.id)).filter(FieldVisit.employee_id == emp.id,
                                                             FieldVisit.day == day).scalar() or 0
        out.append({**staff_view(db, row, emp), "on_duty": on_duty(db, emp, now, tz), "today": day.isoformat(),
                    "km_today": km_of(day_points(db, emp, day, tz)), "visits_today": n_visits,
                    "open_visit": {"id": cur.id, "place": cur.place_name,
                                   "since": to_local(cur.started_at, tz).strftime("%H:%M")} if cur else None,
                    "last": {"at": _iso(last.captured_at), "time": to_local(last.captured_at, tz).strftime("%H:%M"),
                             "day": to_local(last.captured_at, tz).date().isoformat(), "lat": last.lat,
                             "lng": last.lng, "accuracy": last.accuracy_m,
                             "minutes_ago": max(0, round((now - last.captured_at).total_seconds() / 60))}
                    if last else None})
    return out


def visits_report(db: Session, viewer: Employee, start: date, end: date, employee_id: int | None = None) -> list[dict]:
    q = db.query(FieldVisit).filter(FieldVisit.day >= start, FieldVisit.day <= end)
    if viewer.role != "admin":
        team = [i for (i,) in db.query(Employee.id).filter(Employee.reporting_manager_id == viewer.id)]
        if not team:
            raise HTTPException(403, "HR and managers only")
        q = q.filter(FieldVisit.employee_id.in_(team))
    if employee_id:
        q = q.filter(FieldVisit.employee_id == employee_id)
    rows = q.order_by(FieldVisit.day.desc(), FieldVisit.started_at.desc()).limit(5000).all()
    people = {e.id: e for e in db.query(Employee).filter(Employee.id.in_({v.employee_id for v in rows} or {-1}))}
    tzs: dict = {}
    out = []
    for v in rows:
        e = people.get(v.employee_id)
        if e is None:
            continue
        tz = tzs.setdefault(e.id, _tz(db, e))
        out.append(visit_view(db, v, tz, e))
    return out


def visits_xlsx(rows: list[dict], start: date, end: date) -> bytes:
    from app.services import excel
    book = excel.Book()
    book.sheet("Visits", ["Date", "Employee", "Code", "Place", "Address", "Start", "End", "Minutes",
                          "Metres from the place", "At the place", "Note", "Status"],
               [[r["day"], r["employee"]["name"], r["employee"]["code"] or "", r["place"], r["address"] or "",
                 r["start"] or "", r["end"] or "", r["minutes"] if r["end"] else "",
                 round(r["distance_m"]) if r["distance_m"] is not None else "",
                 "" if r["at_place"] is None else ("Yes" if r["at_place"] else "No"), r["note"] or "", r["status"]]
                for r in rows],
               note=f"Field visits {start.isoformat()} to {end.isoformat()}")
    return book.bytes()


# ─────────────────────────────────────────────── mileage (Expenses)

def mileage(db: Session, emp: Employee, day: date) -> dict:
    from app.models.expense import ExpenseClaim, ExpenseLine
    from app.services import expenses
    tz = _tz(db, emp)
    km = km_of(day_points(db, emp, day, tz))
    claimed = (db.query(func.coalesce(func.sum(ExpenseLine.km), 0.0))
               .join(ExpenseClaim, ExpenseClaim.id == ExpenseLine.claim_id)
               .filter(ExpenseClaim.employee_id == emp.id, ExpenseClaim.status.notin_(("cancelled", "rejected")),
                       ExpenseLine.category == "mileage", ExpenseLine.date == day).scalar()) or 0.0
    row = staff_row(db, emp)
    p = expenses.policy_for(db, emp)
    names = [n for (n,) in db.query(FieldVisit.place_name).filter(FieldVisit.employee_id == emp.id,
                                                                    FieldVisit.day == day).order_by(FieldVisit.started_at)]
    return {"day": day.isoformat(), "km": round(km, 1), "claimed_km": round(float(claimed), 1),
            "suggest_km": round(max(0.0, km - float(claimed)), 1), "vehicle": (row.vehicle if row else None) or "car",
            "rates": p.get("km_rates") or {}, "currency": expenses.currency_of(db, emp),
            "enabled": p["categories"].get("mileage", {}).get("enabled", True),
            "places": list(dict.fromkeys(names))}


MILEAGE_MARGIN, MILEAGE_MARGIN_KM = 0.10, 2.0     # GPS misses a little: up to 10% + 2 km over the trail


def claim_mileage(db: Session, emp: Employee, day: date, km: float, vehicle: str | None) -> tuple:
    """The person confirms the day's km: a mileage line on their draft "Field travel" claim of that month."""
    from app.models.expense import ExpenseClaim
    from app.services import expenses
    from app.services import timesheet_service
    row = staff_row(db, emp)
    if row is None or not row.enabled:
        raise HTTPException(403, "Field visits are not on for you. Ask HR.")
    timesheet_service.ensure_day_in_range(day, "day", "body")
    if day > today(db, emp):
        raise _err("day", "Claim a day that has passed (or today)")
    s = mileage(db, emp, day)
    if not s["enabled"]:
        raise HTTPException(403, "Mileage claims are off in your expense policy")
    try:
        km = float(km)
    except (TypeError, ValueError):
        raise _err("km", "Kilometres as a number") from None
    cap = round(s["suggest_km"] * (1 + MILEAGE_MARGIN) + MILEAGE_MARGIN_KM, 1)
    if not 0 < km <= cap:
        raise _err("km", f"The GPS trail shows {s['suggest_km']} km not yet claimed that day: claim more than 0 "
                         f"and up to {cap} km")
    title = f"Field travel, {day.strftime('%B %Y')}"
    claim = (db.query(ExpenseClaim).filter(ExpenseClaim.employee_id == emp.id, ExpenseClaim.status == "draft",
                                           ExpenseClaim.title == title).order_by(ExpenseClaim.id.desc()).first()
             or expenses.create_claim(db, emp, title))
    where = ", ".join(s["places"])
    desc = (f"Field visits: {where}" if where else "Field visits") + f" (GPS trail {s['km']} km)"
    if len(desc) > 300:
        desc = desc[:240] + f"… (GPS trail {s['km']} km)"
    vehicle = vehicle or s["vehicle"]
    line = expenses.add_line(db, claim, {"category": "mileage", "date": day, "description": desc, "km": km,
                                         "vehicle": vehicle})
    if vehicle in VEHICLES and row.vehicle != vehicle:
        row.vehicle = vehicle
        db.commit()
    return claim, line


# ─────────────────────────────────────────────── retention

def purge(db: Session) -> dict:
    """Daily: trail points past keep_days deleted (people on a legal hold skipped); visits left open closed."""
    from app.services import privacy
    s, now = settings(db), _now()
    cut = now - timedelta(days=int(s["keep_days"]))
    held = privacy.held_ids(db)
    q = db.query(LocationPoint).execution_options(skip_scope=True).filter(LocationPoint.captured_at < cut)
    if held:
        q = q.filter(LocationPoint.employee_id.notin_(held))
    n = q.delete(synchronize_session=False)
    stale = (db.query(FieldVisit).execution_options(skip_scope=True)
             .filter(FieldVisit.status == "open", FieldVisit.started_at < now - timedelta(hours=24)).all())
    for v in stale:
        v.status = "not_ended"
    db.commit()
    return {"points_deleted": n, "visits_not_ended": len(stale)}
