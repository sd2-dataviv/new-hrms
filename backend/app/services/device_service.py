"""
Attendance devices (Phase 7 A): CCTV cameras first, then biometric machines.

  server_for_secret      which face-model server a detection came from (its own webhook secret)
  camera_for             the HRMS camera behind the model's camera id
  direction_of           a camera / machine's direction as a punch direction ("in" / "out" / None)
  save_photo / photo     the face picture kept with a punch; purge_photos deletes old ones
  check_health           every minute: each server's cameras (state, last frame), each machine's
                         heartbeat; opens / closes outages and tells HR
  outages_on             the outages of a day (Attendance banner, TimeGuard)
  parse_attlog           ZKTeco / eSSL ADMS "ATTLOG" lines
  parse_csv              a punch export (eTimeTrack / USB) with a user id and a time
"""
import base64
import binascii
import csv
import io
import os
import secrets
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.device import BiometricDevice, Camera, DeviceOutage, FaceAlias, FaceServer
from app.models.employee import Employee
from app.services import location_service, secretbox

MAX_PHOTO_BYTES = 300 * 1024


def _utcnow() -> datetime:
    return location_service.utc_now().astimezone(timezone.utc).replace(tzinfo=None)


# ─────────────────────────────────────────────────────────────── servers and cameras

def new_secret() -> str:
    return secrets.token_urlsafe(24)


def server_for_secret(db: Session, secret: str | None, default_secret: str | None = None) -> tuple[bool, FaceServer | None]:
    """(known, model): a model's own secret, or ATTENDANCE_WEBHOOK_SECRET for the default model."""
    if not secret:
        return False, None
    from app.services import face_model
    default_secret = settings.ATTENDANCE_WEBHOOK_SECRET if default_secret is None else default_secret
    if default_secret and secrets.compare_digest(secret.encode(), default_secret.encode()):
        return True, face_model.default_server(db)
    for srv in db.query(FaceServer).execution_options(skip_scope=True).filter(FaceServer.is_active == True):  # noqa: E712
        value = secretbox.open_(srv.secret_enc)
        if value and secrets.compare_digest(secret.encode(), value.encode()):     # bytes: a non-ASCII header can't 500
            return True, srv
    return False, None


def camera_for(db: Session, server: FaceServer | None, model_camera_id: str | None) -> Camera | None:
    """The HRMS camera for a model's camera id (server None: cameras kept from before any model was set)."""
    if not model_camera_id:
        return None
    q = (db.query(Camera).execution_options(skip_scope=True)
         .filter(Camera.model_camera_id == str(model_camera_id), Camera.is_active == True))  # noqa: E712
    return q.filter(Camera.server_id == server.id if server is not None else Camera.server_id.is_(None)).first()


_LINKED: set = set()          # (camera id, model name) linked by check_health since this process started
_READDED: dict = {}           # camera id -> when check_health last added it to its server again
READD_EVERY = timedelta(minutes=10)


def link_earlier_punches(db: Session, camera: Camera, model_name: str | None) -> int:
    """Punches the model sent under its own camera name (e.g. "Platform camera 1") before this HRMS
    had the camera: now under this camera. Only with one face model, where that name is unambiguous."""
    from app.models.attendance import AttendancePunch
    name = (model_name or "").strip()
    if not name or not camera.id or db.query(FaceServer).execution_options(skip_scope=True).count() != 1:
        return 0
    return (db.query(AttendancePunch)
            .filter(AttendancePunch.source == "camera", AttendancePunch.camera_id.is_(None),
                    AttendancePunch.device_id == name)
            .update({AttendancePunch.camera_id: camera.id, AttendancePunch.device_id: camera.name},
                    synchronize_session=False))


def direction_of(direction: str | None) -> str | None:
    return {"entry": "in", "exit": "out"}.get(direction or "")


def employee_for_email(db: Session, email: str) -> Employee | None:
    e = db.query(Employee).execution_options(skip_scope=True).filter(Employee.email == email.lower()).first()
    if e is None:
        alias = db.query(FaceAlias).execution_options(skip_scope=True).filter(FaceAlias.email == email.lower()).first()
        if alias is not None:
            e = db.query(Employee).execution_options(skip_scope=True).filter(Employee.id == alias.employee_id).first()
    return e


# ─────────────────────────────────────────────────────────────── face pictures

def photo_dir() -> str:
    from app.routers.employees import EMPLOYEE_DOCS_DIR
    d = os.path.join(EMPLOYEE_DOCS_DIR, "_punch_photos")
    os.makedirs(d, exist_ok=True)
    return d


def save_photo(b64: str | None, prefix: str) -> str | None:
    """A base64 JPEG (the face at the punch) to disk; None if absent or not a usable JPEG."""
    if not b64:
        return None
    try:
        data = base64.b64decode(b64.split(",", 1)[-1], validate=False)
    except (binascii.Error, ValueError):
        return None
    return save_photo_bytes(data, prefix)


def save_photo_bytes(data: bytes | None, prefix: str) -> str | None:
    """A JPEG to the punch-photo folder (encrypted at rest); None if it is not a usable JPEG."""
    if not data or not data.startswith(b"\xff\xd8") or len(data) > MAX_PHOTO_BYTES:
        return None
    now = _utcnow()
    folder = os.path.join(photo_dir(), f"{now:%Y%m}")
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, f"{prefix}_{now:%d%H%M%S}_{secrets.token_hex(4)}.jpg")
    from app.services import filestore            # 28 O: encrypted at rest
    filestore.write(path, data)
    return path


def purge_photos(db: Session, today: date | None = None) -> int:
    """Delete face pictures older than the days HR set (Face Attendance page; punches and unmatched faces)."""
    from app.models.attendance import AttendancePunch
    from app.models.device import UnmatchedFace
    from app.services import face_options
    days = face_options.photo_days(db)
    if days <= 0:
        return 0
    cutoff = datetime.combine((today or date.today()) - timedelta(days=days), datetime.min.time())
    n = 0
    for p in (db.query(AttendancePunch).execution_options(skip_scope=True)
              .filter(AttendancePunch.photo_path.isnot(None), AttendancePunch.created_at < cutoff)):
        if p.photo_path and os.path.exists(p.photo_path):
            os.remove(p.photo_path)
        p.photo_path = None
        n += 1
    for u in (db.query(UnmatchedFace).execution_options(skip_scope=True)
              .filter(UnmatchedFace.photo_path.isnot(None), UnmatchedFace.created_at < cutoff)):
        if u.photo_path and os.path.exists(u.photo_path):
            os.remove(u.photo_path)
        u.photo_path = None
        n += 1
    db.commit()
    return n


# ─────────────────────────────────────────────────────────────── health and outages

def _parse_time(v) -> datetime | None:
    if not v:
        return None
    try:
        t = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
    except ValueError:
        return None
    return t.astimezone(timezone.utc).replace(tzinfo=None) if t.tzinfo else t


def _hr_heads_for(db: Session, location_id: int | None) -> list[Employee]:
    """Group HR, and HR Heads limited to the entity of this site."""
    from app.models.location import Location
    from app.models.org import HRScope
    from app.services import org_scope
    loc = db.query(Location).execution_options(skip_scope=True).filter(Location.id == location_id).first() \
        if location_id else None
    ent = org_scope.entity_of_location(db, loc)
    scopes: dict[int, set] = {}
    for r in db.query(HRScope).execution_options(skip_scope=True):
        scopes.setdefault(r.employee_id, set()).add(r.entity_id)
    out = []
    for hr in (db.query(Employee).execution_options(skip_scope=True)
               .filter(Employee.role == "admin", Employee.is_active == True)):  # noqa: E712
        if hr.id not in scopes or (ent is not None and ent.id in scopes[hr.id]):
            out.append(hr)
    return out


def hr_heads_for_employee(db: Session, emp: Employee, exclude_id: int | None = None) -> list[Employee]:
    """The HR Heads who look after this person's entity (Group HR too), never `exclude_id` or the person."""
    loc = location_service.location_for(db, emp)
    return [hr for hr in _hr_heads_for(db, loc.id if loc is not None else None)
            if hr.id not in (emp.id, exclude_id) and getattr(hr, "hr_role", None) != "auditor"]


def _tell_hr(db: Session, location_id: int | None, title: str, message: str) -> None:
    from app.services.notification_service import notify
    for hr in _hr_heads_for(db, location_id):
        notify(db, hr.id, title=title, message=message, category="attendance", link="/devices", commit=False)


def _open_outage(db: Session, *, camera: Camera | None = None, machine: BiometricDevice | None = None,
                 since: datetime, reason: str) -> None:
    dev = camera or machine
    dev.offline_since = since
    db.add(DeviceOutage(camera_id=camera.id if camera else None, biometric_id=machine.id if machine else None,
                        location_id=dev.location_id, started_at=since, reason=reason[:300]))
    kind = "Camera" if camera else "Biometric machine"
    name = dev.name or getattr(dev, "serial", "")
    from app.services import webhooks          # Phase 8 D: sent once this commits
    webhooks.queue(db, "device.offline", {"kind": "camera" if camera else "machine", "id": dev.id, "name": name,
                                          "location_id": dev.location_id, "since": since.isoformat() + "Z",
                                          "reason": reason})
    _tell_hr(db, dev.location_id, f"{kind} offline: {name}",
             f"No {'picture' if camera else 'heartbeat'} since {since:%H:%M} UTC ({reason}). "
             "Attendance at its gate is not being recorded.")


def _close_outage(db: Session, *, camera: Camera | None = None, machine: BiometricDevice | None = None,
                  now: datetime) -> None:
    dev = camera or machine
    q = db.query(DeviceOutage).execution_options(skip_scope=True).filter(DeviceOutage.ended_at.is_(None))
    q = q.filter(DeviceOutage.camera_id == camera.id) if camera else q.filter(DeviceOutage.biometric_id == machine.id)
    for o in q:
        o.ended_at = now
    since = dev.offline_since
    dev.offline_since = None
    kind = "Camera" if camera else "Biometric machine"
    name = dev.name or getattr(dev, "serial", "")
    from app.services import webhooks          # Phase 8 D: sent once this commits
    webhooks.queue(db, "device.online", {"kind": "camera" if camera else "machine", "id": dev.id, "name": name,
                                         "location_id": dev.location_id,
                                         "offline_since": since.isoformat() + "Z" if since else None,
                                         "back_at": now.isoformat() + "Z"})
    _tell_hr(db, dev.location_id, f"{kind} back online: {name}",
             f"Offline from {since:%H:%M} to {now:%H:%M} UTC. Check the attendance of that time." if since else "")


def _judge(db: Session, dev, last: datetime | None, now: datetime, reason: str, camera: bool) -> None:
    limit = timedelta(minutes=settings.DEVICE_OFFLINE_MINUTES)
    silent = last is None or now - last > limit
    if silent and dev.offline_since is None:
        _open_outage(db, camera=dev if camera else None, machine=None if camera else dev,
                     since=last or now - limit, reason=reason)
    elif not silent and dev.offline_since is not None:
        _close_outage(db, camera=dev if camera else None, machine=None if camera else dev, now=now)


def _relink(db: Session, c: Camera, listed: dict) -> dict | None:
    """The camera's server was changed or reset and runs the same address under a new id: that one is this camera."""
    from app.services import camera_status
    from app.services.audit_service import log_action
    url = secretbox.open_(c.url_enc) if c.url_enc else None
    if not url:
        return None
    key = camera_status.camera_key(url)
    taken = {i for (i,) in db.query(Camera.model_camera_id).execution_options(skip_scope=True)
             .filter(Camera.server_id == c.server_id, Camera.id != c.id, Camera.is_active == True)}  # noqa: E712
    m = next((m for mid, m in listed.items() if mid not in taken and camera_status.camera_key(m.get("url")) == key), None)
    if m is None:
        return None
    old, c.model_camera_id = c.model_camera_id, str(m.get("id"))
    log_action(db, "camera_relinked", None, {"camera": c.name, "from": old, "to": c.model_camera_id,
                                             "why": "the same address on its face-model server"},
               resource_type="camera", resource_id=c.id)
    return m


def _readd(db: Session, c: Camera, srv, add, now: datetime) -> dict | None:
    """Its server has no camera at this address (a new or emptied server): add it there again, at most every 10 min."""
    from app.services.audit_service import log_action
    last = _READDED.get(c.id)
    url = secretbox.open_(c.url_enc) if c.url_enc else None
    if not url or (last is not None and now - last < READD_EVERY):
        return None
    _READDED[c.id] = now
    try:
        made = add(srv, c.name, url) or {}
    except Exception as err:          # noqa: BLE001 - it stays "missing"; tried again later
        c.last_error = f"Could not add it to its face-model server: {getattr(err, 'detail', err)}"[:300]
        return None
    if not made.get("id"):
        return None
    old, c.model_camera_id = c.model_camera_id, str(made["id"])
    log_action(db, "camera_readded", None, {"camera": c.name, "from": old, "to": c.model_camera_id,
                                            "why": "its face-model server did not have it"},
               resource_type="camera", resource_id=c.id)
    return {**made, "state": made.get("state") or "connecting", "error": None, "last_frame_at": None}


def check_health(db: Session, now: datetime | None = None, fetch=None, add=None) -> dict:
    """Every minute (scheduler). `fetch(server)` returns the server's /api/v1/cameras
    answer and `add(server, name, url)` adds a camera there (tests pass their own); default: face_model."""
    from app.services import face_model
    now = now or _utcnow()
    fetch = fetch or (lambda srv: face_model.cameras(db, server=srv))
    add = add or (lambda srv, name, url: face_model.add_camera(db, name, url, server=srv))
    cams = db.query(Camera).execution_options(skip_scope=True).filter(Camera.is_active == True).all()  # noqa: E712
    servers = {c.server_id for c in cams}
    by_server: dict = {}
    for sid in servers:
        srv = db.get(FaceServer, sid) if sid else None
        try:
            body = fetch(srv)
            by_server[sid] = {str(c.get("id")): c for c in (body.get("cameras") or [])}
            if srv is not None:
                srv.online, srv.last_error, srv.last_check_at = True, None, now
        except Exception as err:          # noqa: BLE001 - a dead server makes its cameras offline
            by_server[sid] = None
            if srv is not None:
                srv.online, srv.last_error, srv.last_check_at = False, str(getattr(err, "detail", err))[:300], now
    for c in cams:
        listed = by_server.get(c.server_id)
        if listed is None:
            c.state, c.last_error = "server_down", "The face-model server is not answering"
            c.last_error_code, c.next_try_at = None, None
            _judge(db, c, c.last_frame_at, now, "the face-model server is not answering", True)
            continue
        info = listed.get(str(c.model_camera_id)) if c.model_camera_id else None
        if info is None:
            info = _relink(db, c, listed)
        if info is None:
            info = _readd(db, c, db.get(FaceServer, c.server_id) if c.server_id else None, add, now)
        if info is None:
            c.state, c.last_error = "missing", c.last_error if (c.last_error or "").startswith("Could not add") \
                else "Not on its face-model server"
            c.last_error_code, c.next_try_at = None, None
            _judge(db, c, c.last_frame_at, now, "not on its face-model server", True)
            continue
        c.state, c.last_error = info.get("state"), (info.get("error") or None) and str(info.get("error"))[:300]
        c.last_error_code = (info.get("error_code") or None) and str(info.get("error_code"))[:20]   # roadmap 25
        c.next_try_at = _parse_time(info.get("next_try_at"))
        c.people_now = info.get("people_now") or []
        model_name = str(info.get("name") or "")
        if model_name and model_name != c.name and (c.id, model_name) not in _LINKED:
            link_earlier_punches(db, c, model_name)          # once per run: punches sent before it was added
            _LINKED.add((c.id, model_name))
        last = _parse_time(info.get("last_frame_at"))
        if last:
            c.last_frame_at = last
        _judge(db, c, c.last_frame_at, now,
               info.get("reason") or info.get("error") or f"camera {info.get('state') or 'silent'}", True)
    for m in (db.query(BiometricDevice).execution_options(skip_scope=True)
              .filter(BiometricDevice.is_active == True)):  # noqa: E712
        _judge(db, m, m.last_seen_at, now, "no heartbeat from the machine", False)
    db.commit()
    return {"cameras": len(cams), "offline": sum(1 for c in cams if c.offline_since is not None)}


def outages_on(db: Session, day: date, location_ids: list[int] | None = None) -> list[DeviceOutage]:
    start = datetime.combine(day, datetime.min.time()) - timedelta(hours=14)     # timezones either way
    end = datetime.combine(day, datetime.max.time()) + timedelta(hours=14)
    q = db.query(DeviceOutage).filter(DeviceOutage.started_at <= end,
                                      or_(DeviceOutage.ended_at.is_(None), DeviceOutage.ended_at >= start))
    if location_ids is not None:
        q = q.filter(DeviceOutage.location_id.in_(location_ids or [-1]))
    return q.order_by(DeviceOutage.started_at).all()


# ─────────────────────────────────────────────────────────────── biometric machines

ZK_STATUS = {"0": "in", "1": "out", "2": None, "3": None, "4": "in", "5": "out"}   # check-in/out, break, OT in/out


def parse_attlog(body: str) -> list[dict]:
    """ADMS ATTLOG lines: PIN<TAB>YYYY-MM-DD HH:MM:SS<TAB>status<TAB>verify<TAB>workcode..."""
    out = []
    for line in (body or "").splitlines():
        parts = [p.strip() for p in line.split("\t")]
        if len(parts) < 2 or not parts[0]:
            continue
        try:
            at = datetime.strptime(parts[1], "%Y-%m-%d %H:%M:%S")
        except ValueError:
            continue
        status = parts[2] if len(parts) > 2 else ""
        out.append({"pin": parts[0], "at": at, "status": status, "verify": parts[3] if len(parts) > 3 else ""})
    return out


# Header names as exports write them; compared lower-case with "_" read as a space
CSV_USER = ("device user id", "user id", "userid", "pin", "employee code", "employeecode", "emp code", "empcode",
            "employee id", "emp id", "enroll no", "enrollno", "enroll number", "ac-no.", "ac no", "id")
CSV_TIME = ("datetime", "date time", "logdate", "log date", "punch time", "check time", "time", "timestamp")
CSV_DIR = ("direction", "status", "in/out", "inout", "state")
CSV_CODE = ("employee code", "employeecode", "emp code", "empcode")         # the HR employee code, not the machine's


def parse_csv(text: str) -> tuple[list[dict], list[str]]:
    """(rows, problems): a user id and a date-time per row, an optional direction (in / out / 0 / 1)."""
    reader = csv.DictReader(io.StringIO(text))
    heads = {" ".join(h.strip().lower().replace("_", " ").split()): h for h in (reader.fieldnames or [])}
    user_h = next((heads[h] for h in CSV_USER if h in heads), None)
    time_h = next((heads[h] for h in CSV_TIME if h in heads), None)
    dir_h = next((heads[h] for h in CSV_DIR if h in heads), None)
    by_code = any(heads.get(h) == user_h for h in CSV_CODE)
    if not user_h or not time_h:
        return [], ["The file needs a user id column (e.g. 'User ID' or 'Employee Code') and a time column "
                    "(e.g. 'DateTime' or 'LogDate')."]
    rows, problems = [], []
    for n, r in enumerate(reader, 2):
        pin, raw = (r.get(user_h) or "").strip(), (r.get(time_h) or "").strip()
        at = None
        for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%d-%m-%Y %H:%M:%S", "%d-%m-%Y %H:%M", "%d/%m/%Y %H:%M:%S",
                    "%d/%m/%Y %H:%M", "%Y/%m/%d %H:%M:%S"):
            try:
                at = datetime.strptime(raw, fmt)
                break
            except ValueError:
                continue
        if not pin or at is None:
            problems.append(f"Row {n}: needs a user id and a time like 2026-11-12 09:05:00")
            continue
        d = (r.get(dir_h) or "").strip().lower() if dir_h else ""
        rows.append({"pin": pin, "at": at, "by_code": by_code,
                     "direction": "in" if d in ("in", "0", "check in", "checkin") else
                                  "out" if d in ("out", "1", "check out", "checkout") else None})
    return rows, problems


MACHINE_MAX_AGE_DAYS = 62      # a machine resending old memory: older punches are left out


def machine_punch(db: Session, machine: BiometricDevice | None, pin: str, at_local: datetime,
                  status_dir: str | None, by_code: bool | None = None) -> dict:
    """One punch from a machine (or an imported file): `at_local` is the machine's site time.
    by_code: an imported file's id is an employee code (True) or a device user id (False): the other is tried next."""
    from zoneinfo import ZoneInfo

    from app.services import org_scope, timesheet_service
    from app.services.attendance_punch import PunchExtra, punch_context, record_sighting
    q = db.query(Employee).execution_options(skip_scope=True)
    if by_code is None:                                      # a machine sends its own user ids
        order = [Employee.device_user_id]
    elif by_code:
        order = [Employee.employee_code, Employee.device_user_id]
    else:
        order = [Employee.device_user_id, Employee.employee_code]
    emp = next((e for e in (q.filter(col == pin).first() for col in order) if e is not None), None)
    if emp is None:
        return {"recorded": False, "reason": f"No employee has employee code or device user ID {pin}" if by_code
                else f"No employee has device user ID {pin}"}
    if not emp.is_active:                              # Phase 13: they have left (remove them from the machine)
        return {"recorded": False, "reason": f"{emp.name} (user ID {pin}) has left: remove them from the machine"}
    scope = org_scope.current(db)
    if scope is not None and emp.id not in scope.employee_ids:
        return {"recorded": False, "reason": f"User ID {pin}: {org_scope.OUTSIDE}"}
    tz = (machine.location.timezone if machine is not None and machine.location is not None
          else location_service.timezone_for(db, emp))
    seen = at_local.replace(tzinfo=ZoneInfo(tz))
    now = location_service.utc_now()
    if seen > now + timedelta(minutes=5):
        return {"recorded": False, "reason": "The time is in the future (check the machine's clock)"}
    if machine is not None and seen < now - timedelta(days=MACHINE_MAX_AGE_DAYS):
        return {"recorded": False, "reason": f"Older than {MACHINE_MAX_AGE_DAYS} days: import it from a file if it is needed"}
    if at_local.year < timesheet_service.MIN_DAY.year:
        return {"recorded": False, "reason": timesheet_service.DAY_RANGE_TEXT}
    ctx = punch_context(db, emp, seen)
    if timesheet_service.is_locked(db, emp.id, ctx.day):
        return {"recorded": False, "reason": f"{ctx.day:%B %Y} is signed off for {emp.name}: not recorded"}
    direction = direction_of(machine.direction) if machine is not None else None
    if direction is None and (machine is None or machine.direction == "both"):
        direction = status_dir
    flags = []
    if machine is not None and machine.location_id and emp.location_id and machine.location_id != emp.location_id \
            and not emp.multi_site:
        flags.append(("other_site", f"Punched on {machine.name or machine.serial}, another site's machine"))
    try:
        result = record_sighting(db, emp, seen, ctx=ctx, source="biometric", device_id=machine.serial if machine else "import",
                                 direction=direction,
                                 extra=PunchExtra(flags=flags, biometric_id=machine.id if machine else None,
                                                  location_id=machine.location_id if machine else None))
    except ValueError as err:
        return {"recorded": False, "reason": str(err)}
    return {"recorded": True, "employee_id": emp.id, "punch": result.get("punch"),
            "already_recorded": result.get("already_recorded"), "duplicate": result.get("duplicate")}
