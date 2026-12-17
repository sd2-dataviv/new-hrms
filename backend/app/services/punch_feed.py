"""Who was seen where (2026-11-24): the live punch alerts and the daily camera log.

  live(db, viewer, after)              punches newer than `after` that checked someone in or out
                                       ("Sahil Gupta checked in · Check In · 09:40"), for the toasts
  camera_log(db, viewer, day, ...)     per person for one day: how often each camera / machine /
                                       kiosk / the Punch page saw them, first and last time, every
                                       sighting, and the day's check-in / check-out and where it came from

Who sees whom: HR everyone in their scope (the org scope filter applies to the queries), a manager
their team and themselves, anyone else only themselves.

A camera reports a person at most once every few minutes (the model's cooldown, 5 min by default) and
the same camera within PUNCH_DEDUPE_MINUTES counts once, so "seen N times" is how many times they
passed the camera, not frames.
"""
from __future__ import annotations

from datetime import date

from sqlalchemy.orm import Session

from app.models.attendance import AttendanceLog, AttendancePunch
from app.models.device import BiometricDevice, Camera
from app.models.employee import Employee
from app.models.kiosk import KioskDevice

LIVE_OUTCOMES = ("check_in", "check_out")
LIVE_LIMIT = 50
OUTCOME_LABEL = {"check_in": "checked in", "check_out": "checked out", "lunch": "lunch",
                 "present": "seen again", "break_start": "break started", "break_end": "back from break"}
SOURCE_LABEL = {"camera": "Camera", "biometric": "Machine", "kiosk": "Kiosk", "selfie": "Punch page",
                "manual": "HR edit", "agent": "Desktop agent", "web": "Punch button"}


def visible_ids(db: Session, viewer: Employee) -> list[int] | None:
    """None = everyone the viewer's scope allows (HR); else the employee ids they may see."""
    if viewer.role == "admin":
        return None
    if viewer.role == "manager":
        from app.core.dependencies import team_member_ids
        return list({*team_member_ids(viewer, db), viewer.id})
    return [viewer.id]


def _devices(db: Session, punches: list[AttendancePunch]) -> dict:
    """{(kind, id): current name} for the cameras / machines / kiosks of these punches."""
    out = {}
    for model, attr, kind in ((Camera, "camera_id", "camera"), (BiometricDevice, "biometric_id", "machine"),
                              (KioskDevice, "kiosk_id", "kiosk")):
        ids = {getattr(p, attr) for p in punches if getattr(p, attr)}
        if ids:
            for d in db.query(model).execution_options(skip_scope=True).filter(model.id.in_(ids)):
                out[(kind, d.id)] = d.name or getattr(d, "serial", None) or f"{kind} {d.id}"
    return out


def device_of(p: AttendancePunch, names: dict) -> dict:
    """Where the punch came from: {kind, id, name}."""
    for attr, kind in (("camera_id", "camera"), ("biometric_id", "machine"), ("kiosk_id", "kiosk")):
        ident = getattr(p, attr)
        if ident:
            return {"kind": kind, "id": ident, "name": names.get((kind, ident)) or p.device_id or f"{kind} {ident}"}
    return {"kind": p.source, "id": None, "name": SOURCE_LABEL.get(p.source, p.source)}


def _scoped(db: Session, viewer: Employee, q):
    ids = visible_ids(db, viewer)
    return q if ids is None else q.filter(AttendancePunch.employee_id.in_(ids))


def _employees(db: Session, ids) -> dict:
    """Names, through the scoped query: HR outside a person's scope doesn't get them."""
    return {e.id: e for e in db.query(Employee).filter(Employee.id.in_(set(ids)))} if ids else {}


# ─────────────────────────────────────────────────────────────── live alerts

def live(db: Session, viewer: Employee, after: int | None) -> dict:
    """{"last_id", "punches": [...]}. Without `after` (the page just opened) only the newest id, so an
    open tab doesn't replay the day; then every check-in / check-out after it, oldest first."""
    newest = _scoped(db, viewer, db.query(AttendancePunch.id)).order_by(AttendancePunch.id.desc()).first()
    last_id = newest[0] if newest else 0
    if after is None:
        return {"last_id": last_id, "punches": []}
    rows = (_scoped(db, viewer, db.query(AttendancePunch))
            .filter(AttendancePunch.id > after, AttendancePunch.outcome.in_(LIVE_OUTCOMES))
            .order_by(AttendancePunch.id).limit(LIVE_LIMIT).all())
    people = _employees(db, [p.employee_id for p in rows])
    names = _devices(db, rows)
    out = []
    for p in rows:
        e = people.get(p.employee_id)
        if e is None:                      # out of the viewer's scope
            continue
        out.append({"id": p.id, "employee_id": e.id, "name": e.name, "outcome": p.outcome,
                    "label": OUTCOME_LABEL.get(p.outcome, p.outcome), "time": p.punched_at.strftime("%H:%M"),
                    "date": p.punched_at.date().isoformat(), "source": p.source, "device": device_of(p, names),
                    "flagged": bool(p.flagged), "mine": e.id == viewer.id})
    return {"last_id": max([last_id] + [p.id for p in rows]), "punches": out}


# ─────────────────────────────────────────────────────────────── daily log

def camera_log(db: Session, viewer: Employee, day: date, device: str | None = None,
               employee_id: int | None = None) -> dict:
    """Per person for `day`: every sighting and punch, counts per device, first / last, the day's in / out.
    `device` "camera:3", "machine:2", "kiosk:1" or a source ("selfie") narrows it to one."""
    q = (_scoped(db, viewer, db.query(AttendancePunch).join(AttendanceLog, AttendanceLog.id == AttendancePunch.log_id))
         .filter(AttendanceLog.date == day))
    if employee_id:
        q = q.filter(AttendancePunch.employee_id == employee_id)
    punches = q.order_by(AttendancePunch.punched_at, AttendancePunch.id).all()
    names = _devices(db, punches)
    if device:
        punches = [p for p in punches if _device_key(device_of(p, names)) == device]
    people = _employees(db, [p.employee_id for p in punches])
    logs = {l.employee_id: l for l in db.query(AttendanceLog).filter(
        AttendanceLog.date == day, AttendanceLog.employee_id.in_(list(people) or [0]))}
    by_person: dict[int, list] = {}
    for p in punches:
        if p.employee_id in people:
            by_person.setdefault(p.employee_id, []).append(p)
    rows, devices_seen = [], {}
    for emp_id, items in by_person.items():
        e, log = people[emp_id], logs.get(emp_id)
        per_device: dict[str, dict] = {}
        sightings = []
        for p in items:
            d = device_of(p, names)
            key = _device_key(d)
            devices_seen[key] = d["name"]
            slot = per_device.setdefault(key, {"key": key, "kind": d["kind"], "name": d["name"], "count": 0,
                                               "first": None, "last": None})
            slot["count"] += 1
            t = p.punched_at.strftime("%H:%M:%S")
            slot["first"] = slot["first"] or t
            slot["last"] = t
            sightings.append({"id": p.id, "time": t, "device": d, "outcome": p.outcome,
                              "label": OUTCOME_LABEL.get(p.outcome, p.outcome) if p.outcome else p.kind,
                              "source": p.source, "face_score": p.face_score, "flagged": bool(p.flagged),
                              "flag_reason": p.flag_reason, "has_photo": bool(p.photo_path)})
        check_in = _from(items, log.login_time if log else None, names)
        check_out = _from(items, log.logout_time if log else None, names)
        rows.append({"employee_id": e.id, "name": e.name, "email": e.email, "total": len(items),
                     "first": items[0].punched_at.strftime("%H:%M:%S"), "last": items[-1].punched_at.strftime("%H:%M:%S"),
                     "devices": sorted(per_device.values(), key=lambda x: -x["count"]),
                     "check_in": check_in, "check_out": check_out, "sightings": sightings})
    rows.sort(key=lambda r: r["first"])
    return {"date": day.isoformat(), "people": len(rows), "sightings": sum(r["total"] for r in rows),
            "devices": [{"key": k, "name": v} for k, v in sorted(devices_seen.items(), key=lambda kv: kv[1])],
            "rows": rows}


def _device_key(d: dict) -> str:
    return f"{d['kind']}:{d['id']}" if d["id"] else d["kind"]


def _from(items: list[AttendancePunch], when, names: dict) -> dict | None:
    """The day's check-in / check-out time and the punch (device) it came from, if one matches."""
    if when is None:
        return None
    match = next((p for p in items if p.punched_at == when), None)
    return {"time": when.strftime("%H:%M:%S"), "device": device_of(match, names) if match else None}
