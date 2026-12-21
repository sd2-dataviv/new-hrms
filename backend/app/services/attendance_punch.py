"""
Punches -> the day's attendance.

Two kinds of input, both kept as AttendancePunch rows (with GPS and the
geofence result) and both summarised into the day's AttendanceLog:

1. Face sightings (record_sighting): the attendance model's webhook
   (/attendance/detected) and a photo check-in without a punch kind. They
   follow the shift's windows:

     first sighting of the day      -> check-in  (login_time), at any time
     lunch_start .. lunch_end        -> lunch     (lunch_time, first in the window)
     from checkout_from onward       -> check-out (logout_time, latest sighting wins)
     anything else                   -> just confirms presence

   A sighting normally happens now. The model can also report one later, with
   the time the person was seen (a face it could only identify after they had
   walked past), so sightings may arrive out of order: an earlier one moves
   the check-in earlier, and only a later one moves the check-out.

2. Explicit punches (record_punch, from the /punch page): "in",
   "break_start", "break_end", "out", any number of times a day, in that order
   (NEXT_KINDS). The summary follows them: check-in = first in, lunch = first
   break, check-out = last out, and worked_minutes = the in -> out pairs minus
   the breaks inside them (worked_from_punches).

   An offline punch (Phase 4) arrives later with the time it was taken, so it
   may land between punches already recorded: fits() replays the day with it
   in time order and refuses one that would break in -> break -> out.

The windows and the late / half-day / overtime thresholds are the employee's
shift for that day (shift_service.Policy; the default shift when the roster has
nothing). All of it in the employee's location's local time
(location_service), which is also how the punch times are stored. A night
shift's punches after midnight belong to the day the shift started.

attendance_flags() is the one place the day's late / half-day / overtime flags
are derived; /attendance/log uses it too.
"""
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone

from sqlalchemy.orm import Session

from app.models.attendance import AttendanceLog, AttendancePunch
from app.models.employee import Employee
from app.models.location import Location
from app.services import geofence, location_service, notification_service
from app.services.attendance_status import statuses_for_day
from app.services.shift_service import DEFAULT_POLICY, Policy, ShiftResolver

EXPLICIT_KINDS = ("in", "break_start", "break_end", "out")
# What may be punched next, by where the employee is now.
NEXT_KINDS = {"out": ("in",), "in": ("break_start", "out"), "break": ("break_end", "out")}
KIND_LABEL = {"in": "Punch in", "out": "Punch out", "break_start": "Break start",
              "break_end": "Break end", "sighting": "Seen"}


def attendance_flags(
    log_date: date,
    login_time: datetime | None,
    logout_time: datetime | None,
    active_minutes: int | None,
    is_holiday: bool,
    policy: Policy | None = None,
    worked_minutes: int | None = None,
) -> tuple[bool, bool, int, bool]:
    """Return (is_late, is_half_day, overtime_minutes, is_weekend) for a day.

    `policy` is the employee's shift that day (None = the pre-shift default
    rules); is_weekend means a weekly off of that shift.

    Punch times are the employee's location's local wall-clock time (face
    punches, the manual form and the desktop agent all give local time), so
    they are compared as-is: 10:30 means 10:30 at that office.

    Worked time is the desktop agent's active_minutes when it reported any,
    else `worked_minutes` (in/out punch pairs minus breaks) when given,
    otherwise check-out minus check-in. With none, half-day/overtime are not
    judged yet (no check-out so far today).
    """
    p = policy or DEFAULT_POLICY
    is_weekend = p.is_off(log_date)

    is_late = False
    if login_time and not is_weekend and not is_holiday:
        is_late = login_time > p.late_after(log_date)

    if active_minutes:
        worked = active_minutes
    elif worked_minutes is not None:
        worked = worked_minutes
    elif login_time and logout_time:
        worked = max(0, int((logout_time - login_time).total_seconds() // 60))
    else:
        worked = None

    is_half_day = worked is not None and not is_weekend and not is_holiday and worked < p.half_day_minutes
    overtime_minutes = p.overtime(worked - p.overtime_after_minutes) if worked is not None and not is_weekend else 0

    return is_late, is_half_day, overtime_minutes, is_weekend


def _slot_for(now_local: datetime, log: AttendanceLog, policy: Policy | None = None) -> str:
    """Which daily punch does this sighting fill?

    The first sighting of the day is always the check-in, whatever the time:
    with fixed windows only, someone first seen after checkout_from got the
    same time as check-in and check-out. A sighting reported late, from before
    the recorded check-in, is the real check-in.
    """
    p = policy or DEFAULT_POLICY
    if log.login_time is None or now_local < log.login_time:
        return "check_in"
    if p.at(log.date, p.lunch_start) <= now_local < p.at(log.date, p.lunch_end):
        return "lunch"
    if now_local >= p.at(log.date, p.checkout_from):
        return "check_out"
    return "present"


# ─────────────────────────────────────────────────────────────── context

@dataclass
class PunchContext:
    """Who is punching, when (their office's local time), which day and shift
    it belongs to, and where they are supposed to be."""
    employee: Employee
    tz_name: str
    now_local: datetime
    day: date
    policy: Policy
    location: Location | None
    log: AttendanceLog | None
    shifts: ShiftResolver | None = None     # reused by _result (one roster load per punch)

    @property
    def state(self) -> str:
        return day_state(self.log.punches if self.log is not None else [])

    @property
    def allowed(self) -> tuple[str, ...]:
        return NEXT_KINDS[self.state]


def punch_context(db: Session, employee: Employee, seen_at: datetime | None = None) -> PunchContext:
    """`seen_at` (timezone-aware) is when it happened, for one reported late; None = now."""
    loc = location_service.location_for(db, employee)
    tz_name = loc.timezone if loc is not None else location_service.FALLBACK_TIMEZONE
    if seen_at is None:
        now_local = location_service.now_in(tz_name)
    else:
        now_local = location_service.local_time(seen_at, tz_name)
    # The location's calendar day, not the server's: the container clock is
    # UTC, so date.today() filed 00:00-05:30 IST punches under the previous day.
    # A night shift still running from yesterday keeps its punches on yesterday.
    shifts = ShiftResolver(db)
    day = shifts.shift_day(employee.id, now_local)
    policy = shifts.policy(employee.id, day)
    log = (
        db.query(AttendanceLog)
        .filter(AttendanceLog.employee_id == employee.id, AttendanceLog.date == day)
        .first()
    )
    return PunchContext(employee, tz_name, now_local, day, policy, loc, log, shifts)


def _ordered(punches):
    return sorted((p for p in punches if p.kind in EXPLICIT_KINDS), key=lambda p: (p.punched_at, p.id or 0))


AFTER_KIND = {"in": "in", "out": "out", "break_start": "break", "break_end": "in"}


def day_state(punches, before: datetime | None = None) -> str:
    """"out", "in" or "break" after the day's explicit punches (sightings don't
    count); with `before`, only the punches earlier than that time."""
    state = "out"
    for p in _ordered(punches):
        if before is not None and p.punched_at > before:
            break
        state = AFTER_KIND[p.kind]
    return state


def fits(punches, kind: str, at: datetime) -> bool:
    """Would a `kind` punch at `at` keep the day in order (in -> break -> out),
    together with the punches already recorded, earlier and later?"""
    seq = [(p.punched_at, 0, p.kind) for p in punches if p.kind in EXPLICIT_KINDS]
    seq.append((at, 1, kind))
    state = "out"
    for _, _, k in sorted(seq, key=lambda x: (x[0], x[1])):
        if k not in NEXT_KINDS[state]:
            return False
        state = AFTER_KIND[k]
    return True


def worked_from_punches(punches, policy: Policy | None = None) -> int | None:
    """Minutes worked from in -> out pairs, minus the breaks inside them.

    Only closed pairs count (someone still in has not finished that stretch);
    None when there is none. Without any break punched, the shift's
    auto_break_minutes is taken off a day of at least a half day."""
    p_ = policy or DEFAULT_POLICY
    total = breaks = pair_breaks = 0.0
    had_break = closed = False
    opened = brk = None
    for p in _ordered(punches):
        t = p.punched_at
        if p.kind == "in" and opened is None:
            opened, pair_breaks = t, 0.0
        elif p.kind == "break_start" and opened is not None and brk is None:
            brk, had_break = t, True
        elif p.kind == "break_end" and brk is not None:
            pair_breaks += (t - brk).total_seconds()
            brk = None
        elif p.kind == "out" and opened is not None:
            if brk is not None:                       # punched out while on a break
                pair_breaks += (t - brk).total_seconds()
                brk = None
            total += (t - opened).total_seconds()
            breaks += pair_breaks
            opened, closed = None, True
    if not closed:
        return None
    worked = max(0, int((total - breaks) // 60))
    if not had_break and p_.auto_break_minutes and worked >= p_.half_day_minutes:
        worked = max(0, worked - p_.auto_break_minutes)
    return worked


# ─────────────────────────────────────────────────────────────── recording

def _ensure_log(db: Session, ctx: PunchContext) -> AttendanceLog:
    if ctx.log is None:
        from app.services.attendance_status import is_holiday
        ctx.log = AttendanceLog(employee_id=ctx.employee.id, date=ctx.day, is_weekend=ctx.policy.is_off(ctx.day),
                                is_holiday=is_holiday(db, ctx.day, ctx.location.id if ctx.location else None))
        db.add(ctx.log)
    return ctx.log


@dataclass
class PunchExtra:
    """What Phase 4 adds to a punch: offline capture, kiosk, liveness, and
    flags other than the geofence's, as (code, reason) with code in FLAG_CODES."""
    flags: list = field(default_factory=list)
    offline: bool = False
    captured_at: datetime | None = None      # aware, device clock corrected
    clock_skew_s: int | None = None
    liveness_score: float | None = None
    kiosk_id: int | None = None
    location_id: int | None = None           # the kiosk's site (default: the employee's)
    camera_id: int | None = None             # Phase 7 A: the camera / machine that saw them
    biometric_id: int | None = None
    photo_path: str | None = None            # the face picture kept as proof


def induction_pending(db: Session, employee_id: int) -> bool:
    """Phase 11 D: an open safety-induction step (acknowledge, config.induction, or a seeded
    "Safety induction" title) on one of their active journeys, due by today."""
    from app.models.journey import Journey, JourneyTask
    rows = (db.query(JourneyTask).join(Journey, JourneyTask.journey_id == Journey.id)
            .filter(Journey.employee_id == employee_id, Journey.status == "active",
                    JourneyTask.status == "open", JourneyTask.type == "acknowledge").all())
    return any((t.config or {}).get("induction") or (t.title or "").lower().startswith("safety induction")
               for t in rows)


def _with_induction_flag(db: Session, ctx: PunchContext, extra: "PunchExtra | None") -> "PunchExtra | None":
    """The day's first punch while the safety induction is not done: flagged, not refused."""
    if ctx.log is not None and ctx.log.punches:
        return extra
    try:
        pending = induction_pending(db, ctx.employee.id)
        if not pending:
            from app.services import learning                # 34 J: per company, off by default
            pending = learning.induction_due(db, ctx.employee) is not None
            if pending:
                learning.tell_hr_induction(db, ctx.employee)
    except Exception:  # noqa: BLE001  (a punch is never lost over this check)
        return extra
    if not pending:
        return extra
    extra = extra or PunchExtra()
    extra.flags = list(extra.flags) + [("induction", "Safety induction not done before the first shift")]
    return extra


def _new_punch(ctx: PunchContext, log: AttendanceLog, kind: str, source: str,
               geo: geofence.GeoCheck | None, gps: dict | None, face_score: float | None,
               device_id: str | None, client_uuid: str | None,
               extra: PunchExtra | None = None) -> AttendancePunch:
    gps = gps or {}
    extra = extra or PunchExtra()
    flags = ([("geofence", geo.problem)] if geo and geo.flagged else []) + list(extra.flags)
    location_id = extra.location_id or (ctx.location.id if ctx.location is not None else None)
    punch = AttendancePunch(
        employee_id=ctx.employee.id, punched_at=ctx.now_local, kind=kind, source=source,
        location_id=location_id,
        lat=gps.get("lat"), lng=gps.get("lng"), accuracy_m=gps.get("accuracy_m"),
        distance_m=geo.distance_m if geo else None, inside_geofence=geo.inside if geo else None,
        face_score=face_score, flagged=bool(flags),
        flag_reason="; ".join(text for _, text in flags)[:200] if flags else None,
        flag_codes=",".join(dict.fromkeys(code for code, _ in flags)) if flags else None,
        device_id=device_id, client_uuid=client_uuid,
        offline=extra.offline, captured_at=extra.captured_at, clock_skew_s=extra.clock_skew_s,
        liveness_score=extra.liveness_score, kiosk_id=extra.kiosk_id,
        camera_id=extra.camera_id, biometric_id=extra.biometric_id, photo_path=extra.photo_path,
        created_at=location_service.utc_now().astimezone(timezone.utc).replace(tzinfo=None),   # received
    )
    log.punches.append(punch)
    return punch


def _alert_flagged(db: Session, employee: Employee, punch: AttendancePunch) -> None:
    """Tell the reporting manager (or, without one, every HR Head) about a flagged punch."""
    if not punch.flagged:
        return
    if "liveness" in (punch.flag_codes or "").split(","):
        from app.services import liveness   # here: liveness is only needed for this
        liveness.alert_hr(db, employee, f"{KIND_LABEL.get(punch.kind, punch.kind)} at {punch.punched_at:%H:%M} "
                                        f"recorded, flagged: {punch.flag_reason}")
    if employee.reporting_manager_id:
        recipients = [employee.reporting_manager_id]
    else:
        recipients = [row.id for row in db.query(Employee.id).filter(
            Employee.role == "admin", Employee.is_active == True).all()]  # noqa: E712
    title = f"{employee.name}: {KIND_LABEL.get(punch.kind, punch.kind).lower()} at {punch.punched_at:%H:%M} flagged"
    for rid in recipients:
        if rid != employee.id:
            notification_service.notify(db, rid, title, punch.flag_reason, category="attendance",
                                        link="/attendance", commit=False)
    db.commit()


def punch_view(p: AttendancePunch) -> dict:
    return {
        "id": p.id,
        "time": p.punched_at.strftime("%H:%M"),
        "punched_at": p.punched_at.isoformat(),
        "kind": p.kind,
        "label": KIND_LABEL.get(p.kind, p.kind),
        "source": p.source,
        "lat": p.lat,
        "lng": p.lng,
        "accuracy_m": p.accuracy_m,
        "distance_m": p.distance_m,
        "inside_geofence": p.inside_geofence,
        "face_score": p.face_score,
        "flagged": bool(p.flagged),
        "flag_reason": p.flag_reason,
        "flag_codes": p.flag_codes.split(",") if p.flag_codes else (["geofence"] if p.flagged else []),
        "offline": bool(p.offline),
        "liveness_score": p.liveness_score,
        "kiosk_id": p.kiosk_id,
        # Phase 7 A: which camera / machine (device_id holds its name), and a face picture kept as proof
        "camera_id": p.camera_id,
        "biometric_id": p.biometric_id,
        # a camera punch from before its camera was added here still names the model's camera
        "device": p.device_id if (p.camera_id or p.biometric_id or p.source == "camera") else None,
        "has_photo": bool(p.photo_path),
        "outcome": p.outcome,           # check_in / check_out / lunch / present / break_*; null = older punch
    }


def _result(db: Session, ctx: PunchContext, log: AttendanceLog, punch: AttendancePunch, slot: str,
            already: bool, duplicate: bool = False) -> dict:
    day = statuses_for_day(db, [ctx.employee], ctx.day, ctx.shifts)[ctx.employee.id]
    state = day_state(log.punches)
    return {
        "status": day.status,               # present / late / half_day / holiday / weekend
        "leave_conflict": day.leave_conflict,  # checked in on a day of approved leave
        "punch": slot,                       # which punch this filled
        "already_recorded": already,         # was that punch already stamped today?
        "duplicate": duplicate,              # sent before with the same client_uuid: nothing new recorded
        "employee_id": ctx.employee.id,
        "name": ctx.employee.name,
        "email": ctx.employee.email,
        "date": ctx.day.isoformat(),
        "timezone": ctx.tz_name,             # the times below are local to this zone
        "shift": ctx.policy.name,            # the shift whose rules judged the day
        "login_time":  log.login_time.isoformat()  if log.login_time  else None,
        "lunch_time":  log.lunch_time.isoformat()  if log.lunch_time  else None,
        "logout_time": log.logout_time.isoformat() if log.logout_time else None,
        "worked_minutes": log.worked_minutes,
        "state": state,                      # out / in / break after this punch
        "allowed": list(NEXT_KINDS[state]),  # what can be punched next
        "record": punch_view(punch),
    }


def _publish(db: Session, employee: Employee, punch: AttendancePunch) -> None:
    """Phase 8 B: the punch to the client's webhooks (queued; never fails the punch)."""
    from app.services import webhooks
    data = webhooks.punch_data(employee, punch)
    webhooks.emit(db, "punch.created", data)
    if punch.flagged:
        webhooks.emit(db, "punch.flagged", {**data, "reason": punch.flag_reason, "codes": punch.flag_codes})


def record_punch(db: Session, ctx: PunchContext, kind: str, *, source: str = "selfie",
                 geo: geofence.GeoCheck | None = None, gps: dict | None = None,
                 face_score: float | None = None, device_id: str | None = None,
                 client_uuid: str | None = None, extra: PunchExtra | None = None) -> dict:
    """Record an explicit in / break_start / break_end / out punch at
    ctx.now_local (now, or when an offline punch was taken).

    The caller has checked that the geofence does not refuse it (geo.refused);
    a kind that doesn't fit the day there (fits) raises ValueError."""
    if ctx.employee is not None and not ctx.employee.is_active:      # Phase 13: they have left
        raise ValueError(f"{ctx.employee.name} has left: punches are not recorded")
    if ctx.employee is not None:                                     # 43 B: suspended
        from app.services.discipline import suspended_on
        if suspended_on(db, ctx.employee.id, ctx.day):
            raise ValueError(f"{ctx.employee.name} is suspended: punches are not recorded")
    if not fits(ctx.log.punches if ctx.log is not None else [], kind, ctx.now_local):
        raise ValueError(f"'{kind}' at {ctx.now_local:%H:%M} doesn't fit the day's punches")
    extra = _with_induction_flag(db, ctx, extra)
    log = _ensure_log(db, ctx)
    punch = _new_punch(ctx, log, kind, source, geo, gps, face_score, device_id, client_uuid, extra)
    punch.outcome = {"in": "check_in", "out": "check_out"}.get(kind, kind)    # 2026-11-24
    t = ctx.now_local
    already = False
    if kind == "in":
        already = log.login_time is not None
        if log.login_time is None or t < log.login_time:
            log.login_time = t
    elif kind == "out":
        if log.logout_time is None or t > log.logout_time:
            log.logout_time = t
    elif kind == "break_start":
        already = log.lunch_time is not None
        if log.lunch_time is None or t < log.lunch_time:
            log.lunch_time = t
    log.worked_minutes = worked_from_punches(log.punches, ctx.policy)
    log.is_late, log.is_half_day, log.overtime_minutes, log.is_weekend = attendance_flags(
        ctx.day, log.login_time, log.logout_time, log.active_minutes, bool(log.is_holiday), ctx.policy,
        worked_minutes=log.worked_minutes,
    )
    db.commit()
    db.refresh(log)
    _alert_flagged(db, ctx.employee, punch)
    _publish(db, ctx.employee, punch)
    return _result(db, ctx, log, punch, kind, already)


def replay(db: Session, employee: Employee, punch: AttendancePunch) -> dict:
    """The answer to a punch sent again with the same client_uuid (a retry):
    the day as it is now, nothing new recorded."""
    log = punch.log
    ctx = punch_context(db, employee)
    ctx.day, ctx.log = log.date, log
    ctx.policy = ShiftResolver(db).policy(employee.id, log.date)
    slot = punch.kind if punch.kind in EXPLICIT_KINDS else "present"
    return _result(db, ctx, log, punch, slot, True, duplicate=True)


def sighting_slot(ctx: PunchContext) -> str:
    """Which daily punch a sighting now would fill (check_in / lunch / check_out / present)."""
    return "check_in" if ctx.log is None else _slot_for(ctx.now_local, ctx.log, ctx.policy)


def _direction_slot(now_local: datetime, log: AttendanceLog, direction: str) -> str:
    """Phase 7 A: an entry camera / machine checks in (once: the earliest); an exit one
    checks out (the latest). Seen first at an exit, with no check-in yet: the check-in."""
    if log.login_time is None or now_local < log.login_time:
        return "check_in"
    return "present" if direction == "in" else "check_out"


def record_sighting(db: Session, employee: Employee, seen_at: datetime | None = None, *,
                    ctx: PunchContext | None = None, source: str = "camera",
                    geo: geofence.GeoCheck | None = None, gps: dict | None = None,
                    face_score: float | None = None, device_id: str | None = None,
                    client_uuid: str | None = None, extra: PunchExtra | None = None,
                    direction: str | None = None) -> dict:
    """Stamp the punch this sighting fills for `employee` and return what happened.

    `seen_at` (timezone-aware) is when the person was seen, for a sighting
    reported late; None = now. `direction` "in" / "out" (an entry / exit camera
    or machine) decides the punch; None = by the time of day (the shift's windows)."""
    from app.core.config import settings
    if not employee.is_active:                         # Phase 13: they have left
        return {"recorded": False, "reason": f"{employee.name} has left: punches are not recorded"}
    ctx = ctx or punch_context(db, employee, seen_at)
    from app.services.discipline import suspended_on     # 43 B
    if suspended_on(db, employee.id, ctx.day):
        return {"recorded": False, "reason": f"{employee.name} is suspended: punches are not recorded"}
    today, policy, now_local = ctx.day, ctx.policy, ctx.now_local
    log = _ensure_log(db, ctx)
    # Phase 7 A: the same camera / machine again within PUNCH_DEDUPE_MINUTES is one punch
    # (an exit camera right after the entry one is not a repeat)
    cam_id = extra.camera_id if extra else None
    bio_id = extra.biometric_id if extra else None
    if direction and settings.PUNCH_DEDUPE_MINUTES and (cam_id or bio_id):
        window = timedelta(minutes=settings.PUNCH_DEDUPE_MINUTES)
        recent = [p for p in log.punches if p.source == source and p.camera_id == cam_id
                  and p.biometric_id == bio_id and abs(p.punched_at - now_local) <= window]
        if recent:
            db.commit()
            return _result(db, ctx, log, recent[-1], "present", True, duplicate=True)
    slot = _direction_slot(now_local, log, direction) if direction in ("in", "out") else _slot_for(now_local, log, policy)
    extra = _with_induction_flag(db, ctx, extra)
    punch = _new_punch(ctx, log, "sighting", source, geo, gps, face_score, device_id, client_uuid, extra)
    punch.outcome = slot             # 2026-11-24: what it did to the day (live alerts, camera log)
    already = False  # was this punch already recorded earlier today?

    if slot == "check_in":
        log.login_time = now_local
    elif slot == "lunch":
        if log.lunch_time is None or now_local < log.lunch_time:
            already = log.lunch_time is not None
            log.lunch_time = now_local
        else:
            already = True
    elif slot == "check_out":
        already = log.logout_time is not None   # then it moves to this later time
        if log.logout_time is None or now_local > log.logout_time:
            log.logout_time = now_local
    else:
        already = True                          # seen again mid-day: nothing to record

    # active_minutes is left alone: it belongs to the desktop agent and, when
    # present, outranks the check-in -> check-out span.
    log.is_late, log.is_half_day, log.overtime_minutes, log.is_weekend = attendance_flags(
        today, log.login_time, log.logout_time, log.active_minutes, log.is_holiday, policy,
        worked_minutes=log.worked_minutes,
    )

    db.commit()
    db.refresh(log)
    _alert_flagged(db, employee, punch)
    _publish(db, employee, punch)
    return _result(db, ctx, log, punch, slot, already)
