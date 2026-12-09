import calendar
import threading
from typing import Annotated
from collections import Counter
from time import monotonic
from datetime import date, datetime, time, timedelta

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request
from pydantic import TypeAdapter
from sqlalchemy.orm import Session, defer, joinedload

from app.core.config import settings
from app.core.database import get_db
from app.core.dependencies import ensure_self_or_admin, get_current_user, require_admin
from app.core.fast_json import fast_get, fast_json
from app.models.attendance import AttendanceLog, AttendancePunch
from app.models.employee import Employee
from app.routers.employees import at_site
from app.schemas.attendance import (
    AttendanceDayEdit,
    AttendanceLogCreate,
    AttendanceLogResponse,
    AttendanceSummary,
    MonthlyAttendanceReport,
)
from app.services import attendance_status, geofence, location_service, timesheet_service
from app.services.day_edit import DayEditError, apply_day_times
from app.services.attendance_punch import attendance_flags, day_state, NEXT_KINDS, punch_context, punch_view
from app.services.audit_service import log_action
from app.services.shift_service import ShiftResolver, policy_for

router = APIRouter(prefix="/attendance", tags=["Attendance"])


def _viewer_today(db: Session, viewer: Employee) -> date:
    """Today in the viewer's location: the container clock is UTC."""
    return location_service.now_in(location_service.timezone_for(db, viewer)).date()




SELF_LOGIN_LEEWAY = timedelta(minutes=30)     # how far before the first sync a self-reported login may be
SELF_FUTURE_LEEWAY = timedelta(minutes=5)     # clock drift between the PC and the server


def _self_reported(db: Session, emp: Employee, payload: AttendanceLogCreate) -> AttendanceLogCreate:
    """Go-live Stage 3: what an employee (their desktop agent) may report about themselves.

    Payroll pays from these rows, so a person can't rewrite their own days: only today (the site's local
    date; just after midnight, yesterday too, for night shifts), never a holiday, a login no earlier than
    shortly before the server first heard of the day (and never moved earlier), no future times, and a
    day that has camera / kiosk punches keeps them (the agent then adds activity minutes and apps only).
    Anything else goes through an attendance correction, which a manager approves."""
    now = location_service.now_in(location_service.timezone_for(db, emp))
    allowed = {now.date()} | ({now.date() - timedelta(days=1)} if now.hour < 6 else set())
    if payload.date not in allowed:
        raise HTTPException(status_code=403, detail="You can only send today's attendance. For another day, "
                                                    "ask for a correction (Attendance → Request correction).")
    existing = (db.query(AttendanceLog)
                .filter(AttendanceLog.employee_id == emp.id, AttendanceLog.date == payload.date).first())
    data = payload.model_dump()
    data["is_holiday"] = bool(existing.is_holiday) if existing else False
    if existing is not None and existing.worked_minutes is not None:      # punches decide this day
        data["login_time"], data["lunch_time"], data["logout_time"] = None, None, None
        return AttendanceLogCreate(**data)
    floor = (existing.login_time if existing and existing.login_time else now - SELF_LOGIN_LEEWAY)
    for key in ("login_time", "lunch_time", "logout_time"):
        t = data.get(key)
        if t is None:
            continue
        t = t.replace(tzinfo=None) if getattr(t, "tzinfo", None) else t
        if t > now + SELF_FUTURE_LEEWAY:
            raise HTTPException(status_code=422, detail=f"{key.replace('_', ' ')} is in the future")
        data[key] = t
    if data.get("login_time") is not None and data["login_time"] < floor:
        data["login_time"] = floor                       # never earlier than the server can vouch for
    return AttendanceLogCreate(**data)


MAX_ID = 2_147_483_647          # an id column's largest value
MAX_PAGE = 100_000


def _bad(msg: str, field: str = "date"):
    return HTTPException(422, [{"loc": ["body", field], "type": "value_error", "msg": msg}])


def _type_name(db: Session, code: str) -> str:
    from app.services import leave_types
    name = leave_types.label(db, code)
    return name if name.lower().endswith("leave") else f"{name} leave"


def _full_day_leave(db: Session, employee_id: int, day: date):
    """An approved whole-day leave (not work from home, not short leave) covering the day."""
    from app.models.leave import LeaveRequest
    return (db.query(LeaveRequest)
            .filter(LeaveRequest.employee_id == employee_id, LeaveRequest.status == "approved",
                    LeaveRequest.leave_type.notin_(("wfh", "short")), LeaveRequest.half_day.is_(None),
                    LeaveRequest.start_date <= day, LeaveRequest.end_date >= day).first())


def _hr_logged(db: Session, payload: AttendanceLogCreate, existing: AttendanceLog | None) -> None:
    """37 A2: HR's typed day follows the day editor's rules (one day, in order, not ahead, in employment)."""
    emp = db.get(Employee, payload.employee_id)
    if emp is None:
        raise HTTPException(status_code=404, detail="Employee not found")
    day = payload.date
    now = location_service.now_in(location_service.timezone_for(db, emp)).replace(tzinfo=None)
    if day > now.date():
        raise _bad("The date is in the future")
    join = emp.join_date.date() if isinstance(emp.join_date, datetime) else emp.join_date
    if join and day < join:
        raise _bad(f"{emp.name} joined on {join}: no attendance before that")
    if emp.last_working_day and day > emp.last_working_day:
        raise _bad(f"{emp.name}'s last working day was {emp.last_working_day}")
    times = {}
    for key in ("login_time", "lunch_time", "logout_time"):
        t = getattr(payload, key) or (getattr(existing, key) if existing is not None else None)
        if t is not None:
            t = t.replace(tzinfo=None) if t.tzinfo else t
            if t.date() not in (day, day + timedelta(days=1)) or (key == "login_time" and t.date() != day):
                raise _bad("Times must be on that day (a night shift may end the next morning)", key)
            if t > now + SELF_FUTURE_LEEWAY:
                raise _bad(f"{key.replace('_', ' ')} is in the future", key)
        times[key] = t
    login, lunch, logout = times["login_time"], times["lunch_time"], times["logout_time"]
    if login and logout:
        if logout <= login:
            raise _bad("Check-out must be after check-in", "logout_time")
        if logout - login > timedelta(hours=24):
            raise _bad("A day can't be longer than 24 hours", "logout_time")
    if lunch and ((login and lunch <= login) or (logout and lunch >= logout)):
        raise _bad("Lunch must be between check-in and check-out", "lunch_time")
    span = int((logout - login).total_seconds() // 60) if login and logout else 1440
    if (payload.active_minutes or 0) + (payload.idle_minutes or 0) > span:
        raise _bad(f"Active and idle minutes add up to more than the day ({span} min)", "active_minutes")
    leave = _full_day_leave(db, emp.id, day)
    if leave is not None and (payload.login_time or payload.logout_time):
        raise HTTPException(409, f"{emp.name} is on approved {_type_name(db, leave.leave_type)} that day: "
                                 "cancel the leave first")
    changes = existing is not None and any(
        getattr(payload, k) is not None and getattr(existing, k) is not None
        and getattr(payload, k).replace(tzinfo=None) != getattr(existing, k)
        for k in ("login_time", "lunch_time", "logout_time"))
    if changes and not payload.replace:                   # adding a missing time is fine; changing one asks
        from app.core.errors import AppError
        raise AppError(409, f"{emp.name} already has times on {day}. Replace them?", code="day_has_times")


@router.post("/log", response_model=AttendanceLogResponse)
def log_attendance(
    payload: AttendanceLogCreate,
    db: Session = Depends(get_db),
    current_user: Employee = Depends(get_current_user),
    request: Request = None,
):
    if current_user.role != "admin" and current_user.id != payload.employee_id:
        raise HTTPException(status_code=403, detail="Access denied")
    if current_user.role != "admin":
        payload = _self_reported(db, current_user, payload)
    timesheet_service.ensure_unlocked(db, payload.employee_id, payload.date)
    policy = policy_for(db, payload.employee_id, payload.date)   # their shift that day

    # Upsert: same employee + date → update existing record
    existing = (
        db.query(AttendanceLog)
        .filter(
            AttendanceLog.employee_id == payload.employee_id,
            AttendanceLog.date == payload.date,
        )
        .first()
    )
    before = None
    if current_user.role == "admin":
        _hr_logged(db, payload, existing)
        before = ({k: str(getattr(existing, k)) if getattr(existing, k) is not None else None
                   for k in ("login_time", "lunch_time", "logout_time", "active_minutes", "idle_minutes")}
                  if existing else None)

    if existing:
        existing.login_time       = payload.login_time or existing.login_time
        existing.lunch_time       = payload.lunch_time or existing.lunch_time
        existing.logout_time      = payload.logout_time or existing.logout_time
        existing.active_minutes   = payload.active_minutes
        existing.idle_minutes     = payload.idle_minutes
        existing.apps_used        = payload.apps_used
        existing.is_holiday       = payload.is_holiday
        if payload.login_time or payload.logout_time:
            existing.worked_minutes = None   # typed times replace the punch pairs
        # Judge the merged day: a save without a check-in keeps the stored one.
        is_late, is_half_day, overtime_minutes, is_weekend = attendance_flags(
            payload.date, existing.login_time, existing.logout_time,
            existing.active_minutes, existing.is_holiday, policy,
            worked_minutes=existing.worked_minutes,
        )
        existing.is_late          = is_late
        existing.is_half_day      = is_half_day
        existing.overtime_minutes = overtime_minutes
        existing.is_weekend       = is_weekend
        db.commit()
        db.refresh(existing)
        if current_user.role == "admin":
            _audit_log_day(db, request, current_user, existing, before)
        return existing

    is_late, is_half_day, overtime_minutes, is_weekend = attendance_flags(
        payload.date, payload.login_time, payload.logout_time,
        payload.active_minutes, payload.is_holiday, policy,
    )
    log = AttendanceLog(
        employee_id      = payload.employee_id,
        date             = payload.date,
        login_time       = payload.login_time,
        lunch_time       = payload.lunch_time,
        logout_time      = payload.logout_time,
        active_minutes   = payload.active_minutes,
        idle_minutes     = payload.idle_minutes,
        apps_used        = payload.apps_used,
        is_holiday       = payload.is_holiday,
        is_late          = is_late,
        is_half_day      = is_half_day,
        overtime_minutes = overtime_minutes,
        is_weekend       = is_weekend,
    )
    db.add(log)
    db.commit()
    db.refresh(log)
    if current_user.role == "admin":
        _audit_log_day(db, request, current_user, log, None)
    return log


def _audit_log_day(db: Session, request: Request, user: Employee, log: AttendanceLog, before: dict | None) -> None:
    after = {k: str(getattr(log, k)) if getattr(log, k) is not None else None
             for k in ("login_time", "lunch_time", "logout_time", "active_minutes", "idle_minutes")}
    log_action(db, "attendance_logged", user.id,
               {"employee_id": log.employee_id, "date": str(log.date), "before": before, "after": after},
               request=request, resource_type="attendance_log", resource_id=log.id)


@router.get("/live")
def live_punches(after: int | None = Query(None, ge=0, le=MAX_ID, description="the last_id from the previous call"),
                 db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    """2026-11-24: check-ins / check-outs since `after`, for the "Sahil Gupta checked in" alerts. Without
    `after` only the newest id (an opened tab doesn't replay the day). HR: their scope; a manager: their
    team and themselves; anyone else: themselves. The app asks every 10 s while it is open."""
    from app.services import punch_feed
    return punch_feed.live(db, current_user, after)


@router.get("/camera-log")
def camera_log(day: date | None = Query(None, alias="date"),
               device: str | None = Query(None, max_length=40, description='e.g. "camera:3", "machine:2", "selfie"'),
               employee_id: int | None = Query(None, ge=1, le=MAX_ID),
               db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    """2026-11-24: who was seen where on a day (default today): per person, how often each camera /
    machine / kiosk / the Punch page saw them, first and last time, every sighting, and where the day's
    check-in / check-out came from. Same visibility as /live."""
    from app.services import punch_feed
    return punch_feed.camera_log(db, current_user, day or _viewer_today(db, current_user), device, employee_id)


_TODAY_LIST = TypeAdapter(list[AttendanceLogResponse])


@router.get("/today", response_model=list[AttendanceLogResponse])
def get_today_attendance(
    db: Session = Depends(get_db),
    current_user: Employee = Depends(get_current_user),
    location_id: Annotated[int | None, Query(ge=1, le=MAX_ID)] = None,
    page: Annotated[int | None, Query(ge=1, le=MAX_PAGE, description="34 S: with a page, {items, total, counts, ...}")] = None,
    size: Annotated[int, Query(ge=1, le=500)] = 100,
):
    today = _viewer_today(db, current_user)
    where = [AttendanceLog.date == today]
    if current_user.role != "admin":
        where.append(AttendanceLog.employee_id == current_user.id)
    if location_id:
        where.append(AttendanceLog.employee_id.in_(at_site(db.query(Employee.id), db, location_id).scalar_subquery()))
    query = (
        db.query(AttendanceLog)
        .options(joinedload(AttendanceLog.employee).load_only(Employee.id, Employee.name, Employee.email))
        .filter(*where)
    )
    if page is None:
        return query.all()
    from sqlalchemy import func
    n_in, n_out, n_late, total = (db.query(
        func.count(AttendanceLog.login_time), func.count(AttendanceLog.logout_time),
        func.count(AttendanceLog.id).filter(AttendanceLog.is_late == True), func.count(AttendanceLog.id))  # noqa: E712
        .filter(*where).one())
    rows = query.order_by(AttendanceLog.employee_id).offset((page - 1) * size).limit(size).all()
    return fast_json({"date": today.isoformat(), "total": total, "page": page, "size": size,
                      "counts": {"checked_in": n_in, "checked_out": n_out, "late": n_late},
                      "items": _TODAY_LIST.dump_python(_TODAY_LIST.validate_python(rows, from_attributes=True),
                                                       mode="json")})


DAY_FILTERS = {"present": attendance_status.PUNCH_STATUSES, "on_leave": tuple(attendance_status.LEAVE_STATUSES),
               "absent": ("absent",), "not_checked_in": ("not_checked_in",)}


@fast_get(router, "/daily-punches")
def get_daily_punches(
    day: date | None = Query(None, alias="date"),
    db: Session = Depends(get_db),
    current_user: Employee = Depends(get_current_user),
    location_id: Annotated[int | None, Query(ge=1, le=MAX_ID)] = None,
    page: Annotated[int | None, Query(ge=1, le=MAX_PAGE, description="34 S: with a page, that page and the day's counts")] = None,
    size: Annotated[int, Query(ge=1, le=500)] = 100,
    q: Annotated[str | None, Query(max_length=100)] = None,
    status: Annotated[str | None, Query(pattern="^(present|late|on_leave|absent|not_checked_in)$")] = None,
):
    """Every employee's check-in / lunch / check-out and status for a day
    (defaults to today), including those who did not punch (absent, on leave,
    holiday...). Admins see everyone; employees see only their own row. Times
    are 24-hour local time of each employee's office (named per row).
    34 S: `location_id` (one site) and `page` / `size` / `q` / `status`; with a page the
    answer adds `total`, `page`, `size` and `counts` (present / late / on leave / absent / not in)."""
    day = day or _viewer_today(db, current_user)
    if current_user.role == "admin":
        # Active staff, plus anyone (e.g. since deactivated) with a row that day.
        logged_ids = db.query(AttendanceLog.employee_id).filter(AttendanceLog.date == day)
        # load test 34 L: sites come from the identity map (a handful), JSON columns not read
        eq = (
            db.query(Employee)
            .options(defer(Employee.custom), defer(Employee.address), defer(Employee.emergency_contact))
            .filter((Employee.is_active == True) | (Employee.id.in_(logged_ids)))  # noqa: E712
        )
        eq = at_site(eq, db, location_id)
        if q and q.strip():
            from app.routers.employees import _search
            eq = _search(eq, q, Employee.name, Employee.email, Employee.employee_code)
        if page is not None:
            from app.services import org_scope
            scope = org_scope.current(db)       # HR who see the same people share the day
            seen = None if scope is None else (frozenset(scope.employee_ids), frozenset(scope.location_ids))
            return _day_page(db, eq, day, page, size, status, key=(seen, day, location_id, (q or "").strip().lower()))
        employees = eq.order_by(Employee.id).all()
    else:
        employees = [current_user]
        if page is not None:
            rows = _day_rows(db, employees, day)
            return {"date": day.isoformat(), "count": len(rows), "total": len(rows), "page": page, "size": size,
                    "counts": _day_counts(rows), "punches": rows}
    rows = _day_rows(db, employees, day)
    return {"date": day.isoformat(), "count": len(rows), "punches": rows}


def _day_counts(rows) -> dict:
    """The day's counts from (status, is_late) pairs or day rows."""
    pairs = [(r["status"], r["is_late"]) if isinstance(r, dict) else r for r in rows]
    c = Counter(s for s, _ in pairs)
    return {"present": sum(c[s] for s in attendance_status.PUNCH_STATUSES),
            "late": sum(1 for s, late in pairs if late and s in attendance_status.PUNCH_STATUSES),
            "on_leave": sum(n for s, n in c.items() if attendance_status.is_leave_status(s)),   # 38: every type
            "absent": c["absent"], "not_checked_in": c["not_checked_in"], "total": len(pairs)}


# 34 S: a big day's statuses, kept per process while nothing they depend on has changed (at most 20 s)
_DAY_CACHE: dict = {}
_DAY_LOCKS = [threading.Lock() for _ in range(16)]
DAY_CACHE_MIN, DAY_CACHE_TTL = 500, 20.0


def _day_mark(db: Session, day: date, people: int) -> tuple:
    """What the day's statuses depend on, cheaply: its rows, leaves, holidays, rosters and staff."""
    from sqlalchemy import func, select
    from app.models.holiday import Holiday
    from app.models.leave import LeaveRequest
    from app.models.shift import Shift, ShiftAssignment, WeeklyOffOverride
    L = AttendanceLog
    parts = [
        select(func.count(L.id), func.max(L.id), func.count(L.login_time), func.count(L.logout_time),
               func.max(L.login_time), func.max(L.logout_time), func.sum(L.worked_minutes),
               func.count(L.id).filter(L.is_holiday == True)).where(L.date == day),  # noqa: E712
        select(func.count(LeaveRequest.id), func.max(LeaveRequest.id)).where(
            LeaveRequest.status == "approved", LeaveRequest.start_date <= day, LeaveRequest.end_date >= day),
        select(func.count(Holiday.id), func.max(Holiday.id)).where(Holiday.date == day),
        select(func.count(ShiftAssignment.id), func.max(ShiftAssignment.id)),
        select(func.count(WeeklyOffOverride.id), func.max(WeeklyOffOverride.id)),
        select(func.count(Shift.id), func.max(Shift.id)),
        select(func.count(Employee.id), func.max(Employee.id)).where(Employee.is_active == True),  # noqa: E712
    ]
    return (people,) + tuple(tuple(db.execute(p.execution_options(skip_scope=True)).one()) for p in parts)


def _day_pairs(db: Session, eq, day: date, shifts: ShiftResolver) -> dict:
    """{employee id: (status, late)} for everyone in the filter, by id (light rows, no punches)."""
    from sqlalchemy.orm import load_only
    light = (eq.options(load_only(Employee.id, Employee.location_id, Employee.join_date,
                                  Employee.last_working_day))
             .order_by(Employee.id).all())
    statuses = attendance_status.statuses_for_day(db, light, day, shifts)
    late = {}
    in_ids = [e.id for e in light if statuses[e.id].status in attendance_status.PUNCH_STATUSES]
    if in_ids:
        for log in (db.query(AttendanceLog).options(load_only(
                AttendanceLog.id, AttendanceLog.employee_id, AttendanceLog.date, AttendanceLog.login_time,
                AttendanceLog.logout_time, AttendanceLog.active_minutes, AttendanceLog.is_holiday,
                AttendanceLog.worked_minutes))
                .filter(AttendanceLog.employee_id.in_(in_ids), AttendanceLog.date == day)):
            late[log.employee_id] = bool(log.login_time and attendance_status.live_flags(
                log, shifts.policy(log.employee_id, day))[0])
    return {e.id: (statuses[e.id].status, late.get(e.id, False)) for e in light}


def _day_page(db: Session, eq, day: date, page: int, size: int, status: str | None, key=None) -> dict:
    """One page of the day view; the counts cover everyone in the filter."""
    shifts = ShiftResolver(db)
    people = eq.order_by(None).count()
    if key is not None and people >= DAY_CACHE_MIN:
        mark = _day_mark(db, day, people)
        with _DAY_LOCKS[hash(key) % len(_DAY_LOCKS)]:            # one request works a day out, the others at once wait for it
            hit = _DAY_CACHE.get(key)
            if hit and hit[0] > monotonic() and hit[1] == mark:
                pairs = hit[2]
            else:
                pairs = _day_pairs(db, eq, day, shifts)
                if len(_DAY_CACHE) >= 64:
                    _DAY_CACHE.pop(next(iter(_DAY_CACHE)), None)
                _DAY_CACHE[key] = (monotonic() + DAY_CACHE_TTL, mark, pairs)
    else:
        pairs = _day_pairs(db, eq, day, shifts)
    counts = _day_counts(list(pairs.values()))
    ids = list(pairs)
    if status == "late":
        ids = [i for i in ids if pairs[i][1] and pairs[i][0] in attendance_status.PUNCH_STATUSES]
    elif status == "on_leave":
        ids = [i for i in ids if attendance_status.is_leave_status(pairs[i][0])]
    elif status:
        ids = [i for i in ids if pairs[i][0] in DAY_FILTERS[status]]
    chosen = ids[(page - 1) * size: page * size]
    if not chosen:
        return {"date": day.isoformat(), "count": 0, "total": len(ids), "page": page, "size": size,
                "counts": counts, "punches": []}
    # the page's people in full (fills in the light rows already in the session)
    by_id = {e.id: e for e in db.query(Employee).options(defer(Employee.custom), defer(Employee.address),
                                                         defer(Employee.emergency_contact))
             .filter(Employee.id.in_(chosen))}
    rows = _day_rows(db, [by_id[i] for i in chosen], day, shifts)
    return {"date": day.isoformat(), "count": len(rows), "total": len(ids), "page": page, "size": size,
            "counts": counts, "punches": rows}


@router.get("/punch-state")
def get_punch_state(db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    """The /punch page: where you are in today's punches (out / in / on a
    break), what you can punch next, today's punches, your shift and your
    site's geofence, all in your office's local time."""
    ctx = punch_context(db, current_user)
    log = ctx.log
    status = attendance_status.statuses_for_day(db, [current_user], ctx.day)[current_user.id]
    return {
        "date": ctx.day.isoformat(),
        "timezone": ctx.tz_name,
        "now": ctx.now_local.isoformat(timespec="seconds"),
        "state": ctx.state,
        "allowed": list(NEXT_KINDS[ctx.state]),
        "offline_hours": settings.OFFLINE_PUNCH_HOURS,   # how long a punch may wait on the phone
        "status": status.status,
        "check_in": _hhmm(log.login_time) if log else None,
        "check_out": _hhmm(log.logout_time) if log else None,
        "worked_minutes": log.worked_minutes if log else None,
        "punches": [punch_view(p) for p in (log.punches if log else [])],
        "shift": {**ctx.policy.summary(), "is_off": ctx.policy.is_off(ctx.day)},
        "site": geofence.fence_view(ctx.location),
        "max_accuracy_m": geofence.MAX_ACCURACY_M,
    }


def _hhmm(dt):
    return dt.strftime("%H:%M") if dt else None


def _day_rows(db: Session, employees: list[Employee], day: date, shifts: ShiftResolver | None = None) -> list[dict]:
    shifts = (shifts or ShiftResolver(db)).prefetch([e.id for e in employees])
    statuses = attendance_status.statuses_for_day(db, employees, day, shifts)
    logs = {l.employee_id: l for l in db.query(AttendanceLog)
            .filter(AttendanceLog.employee_id.in_([e.id for e in employees]), AttendanceLog.date == day).all()}
    default = location_service.default_location(db)
    locked = timesheet_service.locked_months(db, [e.id for e in employees])
    punches: dict[int, list] = {}
    if logs:
        for p in (db.query(AttendancePunch)
                  .filter(AttendancePunch.log_id.in_([l.id for l in logs.values()]))
                  .order_by(AttendancePunch.punched_at, AttendancePunch.id)):
            punches.setdefault(p.employee_id, []).append(p)
    out = []
    for emp in employees:
        log, st = logs.get(emp.id), statuses[emp.id]
        loc = location_service.location_for(db, emp, default)
        policy = shifts.policy(emp.id, day)
        out.append({
            "employee_id": emp.id,
            "name": emp.name,
            "email": emp.email,
            "check_in": _hhmm(log.login_time) if log else None,
            "lunch": _hhmm(log.lunch_time) if log else None,
            "check_out": _hhmm(log.logout_time) if log else None,
            "is_late": bool(log and log.login_time and attendance_status.live_flags(log, policy)[0]),
            "shift": policy.name,
            "shift_hours": f"{policy.start:%H:%M}-{policy.end:%H:%M}",
            "status": st.status,
            "holiday": st.holiday,
            "leave": st.leave,                    # approved leave covering the day, if any
            "leave_conflict": st.leave_conflict,  # checked in on a day of approved leave
            "half_leave": st.half_leave,          # "first" / "second": a half-day leave
            "location": loc.name if loc else None,
            "timezone": loc.timezone if loc else location_service.FALLBACK_TIMEZONE,
            "worked_minutes": log.worked_minutes if log else None,
            "punches": [punch_view(p) for p in punches.get(emp.id, [])],
            "flagged": any(p.flagged for p in punches.get(emp.id, [])),
            "state": day_state(punches.get(emp.id, [])),   # out / in / break
            "locked": (emp.id, day.year, day.month) in locked,   # month signed off: no edits
        })
    return out


@router.put("/day")
def edit_attendance_day(
    payload: AttendanceDayEdit,
    request: Request,
    db: Session = Depends(get_db),
    current_user: Employee = Depends(require_admin),
):
    """HR correction of one employee-day: sets all three punch times exactly as
    given (null clears one) and re-derives late / half-day / overtime, so the
    status follows. Active/idle minutes from the desktop agent are kept.
    Audited with the before and after times."""
    employee = db.query(Employee).filter(Employee.id == payload.employee_id).first()
    if not employee:
        raise HTTPException(status_code=404, detail="Employee not found")
    if payload.date > location_service.now_in(location_service.timezone_for(db, employee)).date():
        raise HTTPException(status_code=400, detail="Cannot edit attendance for a future day")

    join = employee.join_date.date() if isinstance(employee.join_date, datetime) else employee.join_date
    if join and payload.date < join:
        raise _bad(f"{employee.name} joined on {join}: no attendance before that")
    if employee.last_working_day and payload.date > employee.last_working_day:
        raise _bad(f"{employee.name}'s last working day was {employee.last_working_day}")
    from app.routers.leaves import _ensure_open_months       # payroll final or month signed off: no edits
    _ensure_open_months(db, employee.id, payload.date, payload.date)
    leave = _full_day_leave(db, employee.id, payload.date)
    if leave is not None and (payload.login_time or payload.logout_time):
        raise HTTPException(409, f"{employee.name} is on approved {_type_name(db, leave.leave_type)} that day: "
                                 "cancel the leave first")
    try:
        log, before = apply_day_times(db, employee, payload.date,
                                      payload.login_time, payload.lunch_time, payload.logout_time)
    except DayEditError as err:
        raise HTTPException(status_code=400, detail=str(err))

    after = {"login_time": payload.login_time, "lunch_time": payload.lunch_time, "logout_time": payload.logout_time}
    log_action(db, "attendance_edited", current_user.id,
               {"employee_id": employee.id, "date": payload.date.isoformat(), "before": before, "after": after},
               request=request, resource_type="attendance", resource_id=log.id)

    return _day_rows(db, [employee], payload.date)[0]




@router.get("/summary/{employee_id}", response_model=AttendanceSummary)
def get_attendance_summary(
    employee_id: Annotated[int, Path(ge=1, le=MAX_ID)],
    request: Request,
    db: Session = Depends(get_db),
    current_user: Employee = Depends(get_current_user),
):
    # Managers may see attendance for their direct reports.
    ensure_self_or_admin(employee_id, current_user, db, request, "attendance", allow_manager=True)

    employee = db.query(Employee).filter(Employee.id == employee_id).first()
    if not employee:
        raise HTTPException(status_code=404, detail="Employee not found")

    logs = (
        db.query(AttendanceLog)
        .filter(
            AttendanceLog.employee_id == employee_id,
            AttendanceLog.is_weekend == False,
        )
        .all()
    )

    total_active = sum(l.active_minutes for l in logs)
    total_idle   = sum(l.idle_minutes   for l in logs)
    total_tracked = total_active + total_idle
    productivity  = (total_active / total_tracked * 100) if total_tracked > 0 else 0.0

    return AttendanceSummary(
        employee_id=employee_id,
        employee_name=employee.name,
        employee_email=employee.email,
        total_days=len(logs),
        total_active_minutes=total_active,
        total_idle_minutes=total_idle,
        productivity_score=round(productivity, 2),
    )


# ── Monthly Report ────────────────────────────────────────────────────────────

@router.get("/monthly-report/{employee_id}", response_model=MonthlyAttendanceReport)
def get_monthly_report(
    employee_id: Annotated[int, Path(ge=1, le=MAX_ID)],
    request: Request,
    month: int = Query(..., ge=1, le=12),
    year:  int = Query(..., ge=2020, le=2100),
    db: Session = Depends(get_db),
    current_user: Employee = Depends(get_current_user),
):
    ensure_self_or_admin(employee_id, current_user, db, request, "attendance", allow_manager=True)

    employee = db.query(Employee).filter(Employee.id == employee_id).first()
    if not employee:
        raise HTTPException(status_code=404, detail="Employee not found")

    # Every day of the month through the shared status rule; days still ahead
    # (and today before check-out time) are not counted yet.
    first, last = date(year, month, 1), date(year, month, calendar.monthrange(year, month)[1])
    days = attendance_status.statuses_for_range(db, employee, first, last)
    # Days before joining / after the last working day are not part of the month for them
    days = {d: v for d, v in days.items() if v[0].status not in attendance_status.NOT_EMPLOYED}
    shifts = ShiftResolver(db)
    weekday = {d: v for d, v in days.items() if not shifts.is_off(employee.id, d)}   # the shift's working days
    count = lambda *statuses: sum(1 for st, _ in weekday.values() if st.status in statuses)  # noqa: E731

    weekend_days   = len(days) - len(weekday)
    holiday_count  = count("holiday")
    working_days   = len(weekday) - holiday_count
    present_st     = [(st, log) for st, log in weekday.values() if st.status in attendance_status.PUNCH_STATUSES]
    present        = [log for _, log in present_st]
    present_days   = len(present)
    flags          = [attendance_status.live_flags(log, shifts.policy(employee.id, log.date))
                      for log in present]   # from times and the day's shift, not stored flags
    # A day with a half-day leave: late only as its status says, never a half day
    flags          = [(st.status == "late", False, ot) if st.half_leave else (late, half, ot)
                      for (st, _), (late, half, ot) in zip(present_st, flags)]
    late_count     = sum(1 for late, _, _ in flags if late)
    half_days      = sum(1 for _, half, _ in flags if half)
    overtime_mins  = sum(ot for _, _, ot in flags)
    absent_days    = count("absent")
    # Leave days, a half-day leave counting 0.5 (also when the other half was worked)
    leave = {s: 0.0 for s in attendance_status.LEAVE_STATUSES}
    by_type: dict[str, float] = {}           # 38 B: every type's days (its unpaid days too), calendar-day ones on offs
    for st, _ in days.values():
        if not st.leave or st.leave == attendance_status.WFH or not (st.status == st.leave or st.half_leave):
            continue
        code = getattr(st.leave, "code", None) or str(st.leave).removesuffix("_leave")
        by_type[code] = by_type.get(code, 0.0) + (0.5 if st.half_leave else 1)
    for st, _ in weekday.values():
        if not (st.leave and (st.status == st.leave or st.half_leave)):
            continue
        n = 0.5 if st.half_leave else 1
        part = float(getattr(st.leave, "lop", 0) or 0) * n          # a half-paid last LOP day
        if st.leave in leave:
            leave[st.leave] += n - part
        leave["unpaid_leave"] += part
    wfh_days       = count(attendance_status.WFH)
    elapsed        = working_days - count("upcoming", "not_checked_in")
    attendance_pct = round((present_days + wfh_days) / elapsed * 100, 1) if elapsed > 0 else 0.0

    return MonthlyAttendanceReport(
        employee_id=employee_id,
        employee_name=employee.name,
        employee_email=employee.email,
        month=month,
        year=year,
        working_days=working_days,
        present_days=present_days,
        absent_days=absent_days,
        late_count=late_count,
        half_days=half_days,
        overtime_hours=round(overtime_mins / 60, 2),
        holiday_count=holiday_count,
        weekend_days=weekend_days,
        attendance_percentage=attendance_pct,
        sick_leave_days=leave["sick_leave"],
        casual_leave_days=leave["casual_leave"],
        paid_leave_days=leave["paid_leave"],
        unpaid_leave_days=leave["unpaid_leave"],
        leave_days=sum(by_type.values()),
        leave_by_type=by_type,
        wfh_days=wfh_days,
    )
