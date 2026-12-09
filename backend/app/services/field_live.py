"""
Roadmap 35 C: GPS live tracking on top of the field trail (services/field.py).

  live       everyone on duty on one map: the last point, "now" / "10–30 min" / "no location" / "off duty"
  alerts     raised from each batch of points: arrived at / left a saved place (two points inside / outside),
             out of the work area, stopped long (not at a place), fake location; by the 5-minute job: no location
             for N minutes on duty; by the phone: tracking stopped. One alert per stretch (ended_at closes it).
             The exceptions (not arrived / left) are sent to the person's manager.
  key        the Android service sends points with a tracking key (only that person's points, until punch-out
             or 16 h), not the sign-in token; only its sha256 is kept
  days       km, points, no-location minutes per person per day (field_days), for reports and mileage
  zones      work areas (circles) HR gives a person or a team
"""
from __future__ import annotations

import hashlib
import secrets
from datetime import date, datetime, timedelta

from fastapi import HTTPException
from sqlalchemy import and_, func
from sqlalchemy.orm import Session

from app.models.attendance import AttendancePunch
from app.models.employee import Employee
from app.models.field import FieldAlert, FieldDay, FieldPlace, FieldStaff, FieldVisit, FieldZone, LocationPoint
from app.services import field as fs
from app.services.geofence import haversine_m

KINDS = ("arrived", "left", "out_of_area", "no_location", "long_stop", "mock", "stopped")
NOTIFY = ("out_of_area", "no_location", "long_stop", "mock", "stopped")
LABELS = {"arrived": "Arrived at a place", "left": "Left a place", "out_of_area": "Out of the work area",
          "no_location": "No location", "long_stop": "Stopped long", "mock": "Fake location",
          "stopped": "Tracking stopped on the phone"}
STOP_RADIUS_M = 150
REPLAY_STOP_MIN = 10
KEY_HOURS = 16
FRESH_MIN, STALE_MIN = 10, 30
LOOKBACK_H = 3
MAX_ZONE_M = 200_000


def _now() -> datetime:
    return fs._now()


def _hash(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()


# ─────────────────────────────────────────────── alerts

def _open(db: Session, emp_id: int, kind: str, place_id: int | None = None) -> FieldAlert | None:
    q = db.query(FieldAlert).filter(FieldAlert.employee_id == emp_id, FieldAlert.kind == kind,
                                    FieldAlert.ended_at.is_(None), FieldAlert.at >= _now() - timedelta(hours=26))
    if place_id is not None:
        q = q.filter(FieldAlert.place_id == place_id)
    return q.order_by(FieldAlert.at.desc(), FieldAlert.id.desc()).first()


def _end(a: FieldAlert, at: datetime) -> None:
    a.ended_at = max(at, a.at)
    a.minutes = int((a.ended_at - a.at).total_seconds() // 60)


def _text(emp: Employee, a: FieldAlert, tz: str) -> tuple[str, str]:
    when = fs.to_local(a.at, tz).strftime("%H:%M")
    title = f"{emp.name}: {LABELS[a.kind].lower()}"
    msg = {"no_location": f"No location since {when} while on duty (GPS off, no signal or the phone off).",
           "out_of_area": f"Outside their work area at {when}.",
           "long_stop": f"In one spot (not a saved place) since {when}.",
           "mock": f"The phone sent a fake location at {when}.",
           "stopped": f"They stopped duty location on the phone at {when} while on duty."}.get(a.kind, when)
    return title, msg


def _raise(db: Session, emp: Employee, kind: str, at: datetime, tz: str | None = None, **kw) -> FieldAlert:
    a = FieldAlert(employee_id=emp.id, kind=kind, at=at, **kw)
    db.add(a)
    db.flush()
    if kind in NOTIFY and emp.reporting_manager_id:
        from app.services.notification_service import notify
        title, msg = _text(emp, a, tz or fs._tz(db, emp))
        notify(db, emp.reporting_manager_id, title, msg, category="field", link="/field/team?tab=alerts",
               commit=False)
    return a


def _inside(p, lat: float, lng: float, radius: float) -> bool:
    return haversine_m(p.lat, p.lng, lat, lng) <= radius


def _nearby_places(db: Session, pts: list) -> list[FieldPlace]:
    lats, lngs = [p.lat for p in pts], [p.lng for p in pts]
    m = 0.05
    return (db.query(FieldPlace).filter(FieldPlace.is_active == True,  # noqa: E712
                                        FieldPlace.latitude.between(min(lats) - m, max(lats) + m),
                                        FieldPlace.longitude.between(min(lngs) - m, max(lngs) + m)).limit(500).all())


def after_points(db: Session, emp: Employee, new: list[LocationPoint]) -> None:
    """The alerts a batch of kept points raises or ends, then the day's row. Never fails the batch."""
    try:
        _after_points(db, emp, new)
        db.commit()
    except Exception:  # noqa: BLE001  alerts must not lose the points
        db.rollback()
        return
    try:
        tz = fs._tz(db, emp)
        for d in sorted({fs.to_local(p.captured_at, tz).date() for p in new}):
            compute_day(db, emp, d, tz)
        db.commit()
    except Exception:  # noqa: BLE001
        db.rollback()


def _after_points(db: Session, emp: Employee, new: list[LocationPoint]) -> None:
    new = sorted(new, key=lambda p: p.captured_at)
    s, tz = fs.settings(db), fs._tz(db, emp)
    row = fs.staff_row(db, emp)
    gap = _open(db, emp.id, "no_location")
    if gap is not None:
        _end(gap, new[0].captured_at)
    for p in new:
        cur = _open(db, emp.id, "mock")
        if p.mock and cur is None:
            _raise(db, emp, "mock", p.captured_at, tz, lat=p.lat, lng=p.lng, detail=p.provider)
        elif not p.mock and cur is not None:
            _end(cur, p.captured_at)
    recent = (db.query(LocationPoint).filter(LocationPoint.employee_id == emp.id,
                                             LocationPoint.captured_at >= new[0].captured_at - timedelta(hours=LOOKBACK_H),
                                             LocationPoint.captured_at <= new[-1].captured_at)
              .order_by(LocationPoint.captured_at, LocationPoint.id).all())
    places = _nearby_places(db, recent)
    zone = db.get(FieldZone, row.zone_id) if row is not None and row.zone_id else None
    if zone is not None and not zone.is_active:
        zone = None
    visit = fs.open_visit(db, emp)
    new_ids = {p.id for p in new}
    for i, p in enumerate(recent):
        if p.id not in new_ids:
            continue
        prev1 = recent[i - 1] if i >= 1 else None
        prev2 = recent[i - 2] if i >= 2 else None
        at_place = False
        for pl in places:
            here = _inside(p, pl.latitude, pl.longitude, pl.radius_m)
            at_place = at_place or here
            if prev1 is None:
                continue
            was = _inside(prev1, pl.latitude, pl.longitude, pl.radius_m)
            opened = _open(db, emp.id, "arrived", pl.id)
            if here and was and opened is None and (prev2 is None or not _inside(prev2, pl.latitude, pl.longitude,
                                                                                   pl.radius_m)):
                if visit is None or visit.place_id != pl.id:
                    _raise(db, emp, "arrived", prev1.captured_at, tz, place_id=pl.id, place_name=pl.name,
                           lat=pl.latitude, lng=pl.longitude)
            elif not here and not was and opened is not None:
                _end(opened, prev1.captured_at)
                _raise(db, emp, "left", prev1.captured_at, tz, place_id=pl.id, place_name=pl.name,
                       lat=pl.latitude, lng=pl.longitude, minutes=opened.minutes)
        if zone is not None:
            out = haversine_m(p.lat, p.lng, zone.latitude, zone.longitude) > zone.radius_m + (p.accuracy_m or 0)
            cur = _open(db, emp.id, "out_of_area")
            if out and cur is None:
                _raise(db, emp, "out_of_area", p.captured_at, tz, lat=p.lat, lng=p.lng, detail=zone.name)
            elif not out and cur is not None:
                _end(cur, p.captured_at)
        stop = _open(db, emp.id, "long_stop")
        if stop is not None and haversine_m(stop.lat, stop.lng, p.lat, p.lng) > STOP_RADIUS_M:
            _end(stop, p.captured_at)
            stop = None
        if stop is None and not at_place and visit is None:
            j = i
            while j > 0 and haversine_m(recent[j - 1].lat, recent[j - 1].lng, p.lat, p.lng) <= STOP_RADIUS_M:
                j -= 1
            first = recent[j]
            if (p.captured_at - first.captured_at).total_seconds() >= s["long_stop_min"] * 60:
                _raise(db, emp, "long_stop", first.captured_at, tz, lat=p.lat, lng=p.lng)


def check_no_location(db: Session) -> dict:
    """Every 5 minutes: on duty with no point for N minutes raises "no location"; off duty ends it.
    Also refreshes today's row for people with fresh points."""
    s, now = fs.settings(db), _now()
    limit = timedelta(minutes=int(s["no_location_min"]))
    raised = ended = days = 0
    rows = (db.query(FieldStaff, Employee).execution_options(skip_scope=True)
            .join(Employee, Employee.id == FieldStaff.employee_id)
            .filter(Employee.is_active == True, FieldStaff.enabled == True).all())  # noqa: E712
    ids = [e.id for _, e in rows]
    last = dict(db.query(LocationPoint.employee_id, func.max(LocationPoint.captured_at))
                .execution_options(skip_scope=True)
                .filter(LocationPoint.employee_id.in_(ids or [-1]),
                        LocationPoint.captured_at >= now - timedelta(hours=fs.DUTY_WINDOW_H))
                .group_by(LocationPoint.employee_id).all())
    for row, emp in rows:
        if not fs.consent_ok(row):
            continue
        tz = fs._tz(db, emp)
        cur = _open(db, emp.id, "no_location")
        if not fs.on_duty(db, emp, now, tz):
            if cur is not None:
                _end(cur, now)
                ended += 1
            continue
        ref = last.get(emp.id) or _duty_start(db, emp, tz, now)
        if ref is not None and cur is None and now - ref >= limit:
            _raise(db, emp, "no_location", ref, tz)
            raised += 1
        if last.get(emp.id) and now - last[emp.id] <= timedelta(minutes=10):
            compute_day(db, emp, fs.to_local(now, tz).date(), tz)
            days += 1
    db.commit()
    return {"no_location": raised, "ended": ended, "days": days}


def _duty_start(db: Session, emp: Employee, tz: str, now: datetime) -> datetime | None:
    local = fs.to_local(now, tz)
    p = (db.query(AttendancePunch).filter(AttendancePunch.employee_id == emp.id, AttendancePunch.kind == "in",
                                          AttendancePunch.punched_at <= local,
                                          AttendancePunch.punched_at >= local - timedelta(hours=fs.DUTY_WINDOW_H))
         .order_by(AttendancePunch.punched_at.desc()).first())
    if p is None:
        return None
    offset = local - now
    return p.punched_at - offset


def alert_view(db: Session, a: FieldAlert, emp: Employee | None = None, tz: str | None = None) -> dict:
    emp = emp or db.get(Employee, a.employee_id)
    tz = tz or fs._tz(db, emp)
    t = fs.to_local(a.at, tz)
    return {"id": a.id, "kind": a.kind, "label": LABELS.get(a.kind, a.kind), "employee": fs._who(emp),
            "at": fs._iso(a.at), "day": t.date().isoformat(), "time": t.strftime("%H:%M"),
            "ended": fs.to_local(a.ended_at, tz).strftime("%H:%M") if a.ended_at else None,
            "open": a.ended_at is None and a.kind in ("out_of_area", "no_location", "long_stop", "mock", "arrived"),
            "minutes": a.minutes if a.ended_at else int((_now() - a.at).total_seconds() // 60),
            "place": a.place_name, "lat": a.lat, "lng": a.lng, "detail": a.detail,
            "seen": a.seen_at is not None, "seen_at": fs._iso(a.seen_at)}


def alerts_for_day(db: Session, emp: Employee, day: date, tz: str) -> list[dict]:
    start, end = fs.day_bounds(day, tz)
    rows = (db.query(FieldAlert).filter(FieldAlert.employee_id == emp.id, FieldAlert.at >= start, FieldAlert.at < end)
            .order_by(FieldAlert.at).all())
    return [alert_view(db, a, emp, tz) for a in rows]


def alerts(db: Session, viewer: Employee, *, day: date | None = None, employee_id: int | None = None,
           kind: str | None = None, unseen: bool = False, limit: int = 300) -> list[dict]:
    team = {e.id: e for _, e in fs._team_query(db, viewer).all()}
    if employee_id is not None:
        team = {k: v for k, v in team.items() if k == employee_id}
    q = db.query(FieldAlert).filter(FieldAlert.employee_id.in_(list(team) or [-1]))
    if kind:
        if kind not in KINDS:
            raise fs._err("kind", "Unknown alert")
        q = q.filter(FieldAlert.kind == kind)
    if unseen:
        q = q.filter(FieldAlert.seen_at.is_(None), FieldAlert.kind.in_(NOTIFY))
    if day is not None:
        q = q.filter(FieldAlert.at >= datetime.combine(day, datetime.min.time()) - timedelta(hours=14),
                     FieldAlert.at < datetime.combine(day + timedelta(days=1), datetime.min.time()) + timedelta(hours=14))
    rows = q.order_by(FieldAlert.at.desc(), FieldAlert.id.desc()).limit(limit * 2 if day else limit).all()
    out = [alert_view(db, a, team[a.employee_id]) for a in rows]
    if day is not None:
        out = [a for a in out if a["day"] == day.isoformat()][:limit]
    return out


def mark_seen(db: Session, viewer: Employee, alert_id: int) -> FieldAlert:
    a = db.get(FieldAlert, alert_id)
    emp = db.get(Employee, a.employee_id) if a is not None else None
    if a is None or emp is None or viewer.id == emp.id or not fs.can_view(db, viewer, emp):
        raise HTTPException(404, "Not found")
    if a.seen_at is None:
        a.seen_by, a.seen_at = viewer.id, _now()
        db.commit()
    return a


# ─────────────────────────────────────────────── replay: where they stopped

def stops_of(points: list, tz: str, min_minutes: int = REPLAY_STOP_MIN) -> list[dict]:
    out, i, pts = [], 0, sorted(points, key=lambda p: p.captured_at)
    while i < len(pts):
        j = i
        while j + 1 < len(pts) and haversine_m(pts[i].lat, pts[i].lng, pts[j + 1].lat, pts[j + 1].lng) <= STOP_RADIUS_M:
            j += 1
        mins = int((pts[j].captured_at - pts[i].captured_at).total_seconds() // 60)
        if j > i and mins >= min_minutes:
            out.append({"start": fs.to_local(pts[i].captured_at, tz).strftime("%H:%M"),
                        "end": fs.to_local(pts[j].captured_at, tz).strftime("%H:%M"), "minutes": mins,
                        "lat": pts[i].lat, "lng": pts[i].lng, "from": fs._iso(pts[i].captured_at),
                        "to": fs._iso(pts[j].captured_at)})
            i = j + 1
        else:
            i += 1
    return out


# ─────────────────────────────────────────────── km per day

def compute_day(db: Session, emp: Employee, day: date, tz: str | None = None) -> FieldDay:
    tz = tz or fs._tz(db, emp)
    start, end = fs.day_bounds(day, tz)
    pts = fs.day_points(db, emp, day, tz)
    now = _now()
    gaps = (db.query(FieldAlert).filter(FieldAlert.employee_id == emp.id, FieldAlert.kind == "no_location",
                                        FieldAlert.at < end, func.coalesce(FieldAlert.ended_at, now) > start).all())
    gap_min = sum(max(0, int((min(a.ended_at or now, end) - max(a.at, start)).total_seconds() // 60)) for a in gaps)
    n_alerts = (db.query(func.count(FieldAlert.id)).filter(FieldAlert.employee_id == emp.id, FieldAlert.at >= start,
                                                          FieldAlert.at < end, FieldAlert.kind.in_(NOTIFY)).scalar() or 0)
    n_visits = (db.query(func.count(FieldVisit.id)).filter(FieldVisit.employee_id == emp.id, FieldVisit.day == day)
                .scalar() or 0)
    row = db.query(FieldDay).filter(FieldDay.employee_id == emp.id, FieldDay.day == day).first()
    if row is None:
        row = FieldDay(employee_id=emp.id, day=day)
        db.add(row)
    row.km, row.points = fs.km_of(pts), len(pts)
    row.first_at = pts[0].captured_at if pts else None
    row.last_at = pts[-1].captured_at if pts else None
    row.no_location_min, row.visits, row.alerts = gap_min, n_visits, n_alerts
    row.mock_points = sum(1 for p in pts if p.mock)
    row.updated_at = now
    db.flush()
    return row


def nightly_days(db: Session) -> int:
    """Yesterday's (and the day before's) rows for everyone with points then."""
    now = _now()
    ids = [i for (i,) in db.query(LocationPoint.employee_id).execution_options(skip_scope=True)
           .filter(LocationPoint.captured_at >= now - timedelta(hours=60)).distinct()]
    n = 0
    for emp in db.query(Employee).execution_options(skip_scope=True).filter(Employee.id.in_(ids or [-1])):
        tz = fs._tz(db, emp)
        today = fs.to_local(now, tz).date()
        for d in (today - timedelta(days=2), today - timedelta(days=1)):
            compute_day(db, emp, d, tz)
            n += 1
    db.commit()
    return n


# ─────────────────────────────────────────────── the phone's tracking key

def start_tracking(db: Session, emp: Employee) -> dict:
    row = fs._tracking(db, emp)
    if not fs.on_duty(db, emp):
        raise HTTPException(409, "Punch in first: location is only on while you are on duty")
    key = secrets.token_urlsafe(32)
    now = _now()
    row.track_key_hash, row.track_key_until = _hash(key), now + timedelta(hours=KEY_HOURS)
    db.commit()
    return {"key": key, "until": fs._iso(row.track_key_until), "interval_min": fs.settings(db)["interval_min"]}


def stop_tracking(db: Session, emp: Employee, row: FieldStaff | None = None, by_person: bool = False) -> None:
    row = row or fs.staff_row(db, emp)
    if row is None:
        return
    had = row.track_key_hash is not None
    row.track_key_hash = row.track_key_until = None
    if had and by_person and fs.on_duty(db, emp):
        _raise(db, emp, "stopped", _now())
    db.commit()


def by_key(db: Session, key: str | None) -> tuple[FieldStaff, Employee]:
    if not key or len(key) > 200:
        raise HTTPException(401, "Tracking key missing")
    row = (db.query(FieldStaff).execution_options(skip_scope=True)
           .filter(FieldStaff.track_key_hash == _hash(key)).first())
    emp = db.get(Employee, row.employee_id) if row is not None else None
    if (row is None or emp is None or not emp.is_active or not row.enabled or not fs.consent_ok(row)
            or row.track_key_until is None or row.track_key_until < _now()):
        if row is not None:
            row.track_key_hash = row.track_key_until = None
            db.commit()
        raise HTTPException(401, "Tracking key no longer valid")
    return row, emp


def background_points(db: Session, key: str | None, items: list[dict], stopped: bool = False) -> dict:
    row, emp = by_key(db, key)
    res = fs.add_points(db, emp, items, source="background")
    on = fs.on_duty(db, emp)
    if stopped:
        stop_tracking(db, emp, row, by_person=True)
    elif not on:
        stop_tracking(db, emp, row)
    return {**res, "on_duty": on and not stopped,
            "until": fs._iso(row.track_key_until) if row.track_key_until else None}


# ─────────────────────────────────────────────── the live map

def live(db: Session, viewer: Employee) -> dict:
    now = _now()
    rows = fs._team_query(db, viewer).order_by(Employee.name).limit(1000).all()
    ids = [e.id for _, e in rows]
    sub = (db.query(LocationPoint.employee_id.label("eid"), func.max(LocationPoint.captured_at).label("m"))
           .filter(LocationPoint.employee_id.in_(ids or [-1]), LocationPoint.captured_at >= now - timedelta(hours=48))
           .group_by(LocationPoint.employee_id).subquery())
    last = {p.employee_id: p for p in db.query(LocationPoint).join(
        sub, and_(LocationPoint.employee_id == sub.c.eid, LocationPoint.captured_at == sub.c.m))}
    visits = {v.employee_id: v for v in db.query(FieldVisit).filter(FieldVisit.employee_id.in_(ids or [-1]),
                                                                    FieldVisit.status == "open")}
    latest: dict = {}
    for a in (db.query(FieldAlert).filter(FieldAlert.employee_id.in_(ids or [-1]), FieldAlert.kind.in_(NOTIFY),
                                          FieldAlert.at >= now - timedelta(hours=24))
              .order_by(FieldAlert.at.desc())):
        latest.setdefault(a.employee_id, a)
    people, counts = [], {"now": 0, "recent": 0, "stale": 0, "off": 0}
    days = {fs.to_local(now, fs._tz(db, emp)).date() for _, emp in rows}
    km = {(d.employee_id, d.day): d for d in db.query(FieldDay).filter(FieldDay.employee_id.in_(ids or [-1]),
                                                                       FieldDay.day.in_(list(days) or [date.min]))}
    for row, emp in rows:
        tz = fs._tz(db, emp)
        duty = fs.on_duty(db, emp, now, tz)
        p = last.get(emp.id)
        ago = int((now - p.captured_at).total_seconds() // 60) if p is not None else None
        state = ("off" if not duty else "now" if ago is not None and ago <= FRESH_MIN
                 else "recent" if ago is not None and ago <= STALE_MIN else "stale")
        counts[state] += 1
        v, a = visits.get(emp.id), latest.get(emp.id)
        d = km.get((emp.id, fs.to_local(now, tz).date()))
        people.append({**fs._who(emp), "consent": fs.consent_ok(row), "on_duty": duty, "state": state,
                       "minutes_ago": ago, "background": bool(row.track_key_hash),
                       "last": {"lat": p.lat, "lng": p.lng, "accuracy": p.accuracy_m, "at": fs._iso(p.captured_at),
                                "time": fs.to_local(p.captured_at, tz).strftime("%H:%M"), "mock": bool(p.mock),
                                "source": p.source} if p is not None else None,
                       "open_visit": {"place": v.place_name,
                                      "since": fs.to_local(v.started_at, tz).strftime("%H:%M")} if v else None,
                       "km_today": d.km if d else 0.0,
                       "alert": alert_view(db, a, emp, tz) if a is not None else None})
    st = fs.settings(db)
    return {"people": people, "counts": counts, "refresh_s": 30,
            "settings": {k: st[k] for k in ("tile_url", "tile_attribution", "interval_min", "no_location_min")}}


# ─────────────────────────────────────────────── work areas

def zone_view(z: FieldZone, n: int | None = None) -> dict:
    return {"id": z.id, "name": z.name, "latitude": z.latitude, "longitude": z.longitude, "radius_m": z.radius_m,
            "entity_id": z.entity_id, "is_active": z.is_active, **({"people": n} if n is not None else {})}


def _zone_query(db: Session):
    """Company-wide areas and a scoped HR Head's own entities' ones."""
    from app.services import org_scope
    q = db.query(FieldZone)
    scope = org_scope.current(db)
    if scope is not None:
        q = q.filter(FieldZone.entity_id.is_(None) | FieldZone.entity_id.in_(scope.entity_ids or [-1]))
    return q


def ensure_zone_editable(db: Session, z: FieldZone) -> None:
    from app.services import org_scope
    scope = org_scope.current(db)
    if scope is not None and (z.entity_id is None or z.entity_id not in scope.entity_ids):
        raise HTTPException(403, "Only Group HR can change a company-wide area" if z.entity_id is None
                            else "That area belongs to a company outside the ones you manage")


def zones(db: Session) -> list[dict]:
    counts = dict(db.query(FieldStaff.zone_id, func.count(FieldStaff.id)).filter(FieldStaff.zone_id.isnot(None))
                  .group_by(FieldStaff.zone_id).all())
    return [zone_view(z, counts.get(z.id, 0)) for z in _zone_query(db).order_by(FieldZone.name)]


def save_zone(db: Session, hr: Employee, d: dict, z: FieldZone | None = None) -> FieldZone:
    from app.services import org_scope
    if z is not None:
        ensure_zone_editable(db, z)
    errors = []
    name = fs._clean(d.get("name"), 120) if "name" in d or z is None else z.name
    if not name:
        errors.append(("name", "Name the area"))
    lat = d.get("latitude", z.latitude if z else None)
    lng = d.get("longitude", z.longitude if z else None)
    if fs._coords(lat, lng, None) is None:
        errors.append(("latitude", "Pick the centre on the map"))
    r = d.get("radius_m", z.radius_m if z else None)
    if not isinstance(r, int) or isinstance(r, bool) or not 100 <= r <= MAX_ZONE_M:
        errors.append(("radius_m", f"A radius from 100 m to {MAX_ZONE_M // 1000} km"))
    if errors:
        raise HTTPException(422, [{"loc": ["body", k], "msg": m, "type": "value_error"} for k, m in errors])
    entity_id = org_scope.ensure_entity(db, d.get("entity_id")) if z is None or "entity_id" in d else z.entity_id
    if z is None:
        z = FieldZone(created_by=hr.id)
        db.add(z)
    z.name, z.latitude, z.longitude, z.radius_m = name, float(lat), float(lng), r
    z.entity_id = entity_id
    if "is_active" in d and d["is_active"] is not None:
        z.is_active = bool(d["is_active"])
    db.commit()
    return z


def set_zone(db: Session, employee_ids: list[int], zone_id: int | None) -> int:
    z = _zone_query(db).filter(FieldZone.id == zone_id).first() if zone_id is not None else None
    if zone_id is not None and z is None:
        raise fs._err("zone_id", "No such work area")
    rows = db.query(FieldStaff).filter(FieldStaff.employee_id.in_(employee_ids or [-1])).all()
    for r in rows:
        r.zone_id = zone_id
    db.commit()
    return len(rows)
