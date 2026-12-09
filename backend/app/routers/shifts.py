"""
Shifts (attendance policies) and the roster. HR Head only (shift.manage),
except reading one employee's own shift.

  GET    /shifts                        all shifts, with today's headcount
  POST   /shifts                        add one
  PUT    /shifts/{id}                   edit rules / make default / (de)activate
  DELETE /shifts/{id}                   remove a shift nobody was ever rostered on
  POST   /shifts/assign                 roster: employees -> shift for a date range
  DELETE /shifts/assignments/{id}       remove one roster entry
  GET    /shifts/roster?start=&days=    the roster grid (default: this week)
  GET    /shifts/employee/{id}?date=    the shift (rules) an employee works that day

Exactly one active shift is the default; it applies to every employee-day the
roster does not cover. Editing a shift re-judges every day it covers (status is
derived on read), including past days; the stored flag columns of past rows
follow the next time those rows are written.
"""
from datetime import date, datetime, time, timedelta
from typing import Annotated, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, status
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import ensure_self_or_admin, get_current_user, is_manager_of, require_permission
from app.core.permissions import SHIFT_MANAGE
from app.core.versioning import check_version, version_of
from app.models.employee import Employee
from app.models.shift import Shift, ShiftAssignment, WeeklyOffOverride
from app.schemas.employee import check_person_name
from app.services import location_service, org_scope, timesheet_service
from app.services.audit_service import log_action
from app.services.shift_service import ShiftResolver, policy_of
from app.services.timesheet_service import ensure_day_in_range, ensure_unlocked

router = APIRouter(prefix="/shifts", tags=["Shifts"])

TIME_FIELDS = ("start_time", "end_time", "lunch_start", "lunch_end", "checkout_from")
MAX_ROSTER_DAYS = 62
WEEKLY_OFF_PAST_DAYS = 31        # how far back HR may move an off day (a manager: from today on)
WEEKLY_OFF_AHEAD_DAYS = 366


def _field_error(field: str, msg: str, where: str = "body") -> HTTPException:
    return HTTPException(422, [{"loc": [where, field], "msg": msg, "type": "value_error"}])


def _hhmm(t: time) -> str:
    return t.strftime("%H:%M")


class ShiftFields(BaseModel):
    """Times are 24-hour "HH:MM", the office's local time."""
    name: str | None = Field(default=None, min_length=1, max_length=100)
    start_time: time | None = None
    end_time: time | None = None
    grace_minutes: int | None = Field(default=None, ge=0, le=240)
    lunch_start: time | None = None
    lunch_end: time | None = None
    checkout_from: time | None = None
    half_day_minutes: int | None = Field(default=None, ge=0, le=1440)
    overtime_after_minutes: int | None = Field(default=None, ge=0, le=1440)
    overtime_multiplier: float | None = Field(default=None, ge=1, le=5)
    holiday_ot_multiplier: float | None = Field(default=None, ge=1, le=5)
    auto_break_minutes: int | None = Field(default=None, ge=0, le=240)
    ot_min_minutes: int | None = Field(default=None, ge=0, le=240)
    ot_round_minutes: int | None = Field(default=None, ge=0, le=120)
    weekly_offs: list[int] | None = None

    @field_validator("weekly_offs")
    @classmethod
    def _offs(cls, v):
        if v is None:
            return v
        if any(d < 0 or d > 6 for d in v):
            raise ValueError("Weekly offs are weekday numbers: 0 = Monday ... 6 = Sunday")
        v = sorted(set(v))
        if len(v) == 7:
            raise ValueError("A shift needs at least one working day")
        return v

    @field_validator(*TIME_FIELDS)
    @classmethod
    def _minute_precision(cls, v):
        return v.replace(second=0, microsecond=0) if v else v

    @field_validator("name")
    @classmethod
    def _name(cls, v):
        return check_person_name(v)


class ShiftIn(ShiftFields):
    name: str = Field(min_length=1, max_length=100)
    entity_id: int | None = None      # a shift of one entity; null = every entity
    start_time: time
    end_time: time
    grace_minutes: int = Field(default=15, ge=0, le=240)
    lunch_start: time
    lunch_end: time
    checkout_from: time
    half_day_minutes: int = Field(default=240, ge=0, le=1440)
    overtime_after_minutes: int = Field(default=540, ge=0, le=1440)
    overtime_multiplier: float = Field(default=1.5, ge=1, le=5)
    holiday_ot_multiplier: float = Field(default=2.0, ge=1, le=5)
    auto_break_minutes: int = Field(default=0, ge=0, le=240)
    ot_min_minutes: int = Field(default=0, ge=0, le=240)
    ot_round_minutes: int = Field(default=0, ge=0, le=120)
    weekly_offs: list[int] = Field(default_factory=lambda: [6])
    is_default: bool = False


class ShiftUpdate(ShiftFields):
    is_default: bool | None = None
    is_active: bool | None = None


class AssignIn(BaseModel):
    employee_ids: list[int] = Field(min_length=1, max_length=500)
    shift_id: int
    start_date: date
    end_date: date | None = None   # None = until further notice

    @model_validator(mode="after")
    def _range(self):
        if self.end_date and self.end_date < self.start_date:
            raise ValueError("The end date is before the start date")
        return self

    @field_validator("start_date", "end_date")
    @classmethod
    def _bounds(cls, v):
        if v is not None and not (timesheet_service.MIN_DAY <= v <= timesheet_service.MAX_DAY):
            raise ValueError(timesheet_service.DAY_RANGE_TEXT)
        return v


def _check_windows(s: Shift) -> None:
    """Lunch and check-out must fall inside the shift (a night shift's clock
    times before its start are the next morning)."""
    p = policy_of(s)
    d = date(2000, 1, 3)
    start, end = p.at(d, p.start), p.ends_at(d)
    if end == start:
        raise HTTPException(400, "Start and end can't be the same time")
    ls, le, co = p.at(d, p.lunch_start), p.at(d, p.lunch_end), p.at(d, p.checkout_from)
    if not (start <= ls < le <= end):
        raise HTTPException(400, f"Lunch ({_hhmm(p.lunch_start)}-{_hhmm(p.lunch_end)}) must be within the shift "
                                 f"({_hhmm(p.start)}-{_hhmm(p.end)}) and end after it starts")
    if not (start < co <= end):
        raise HTTPException(400, f"Check-out from ({_hhmm(p.checkout_from)}) must be after the shift starts "
                                 f"and no later than it ends ({_hhmm(p.end)})")
    length = int((end - start).total_seconds() // 60)
    if p.half_day_minutes > length:
        raise HTTPException(400, f"The half-day threshold ({p.half_day_minutes} min) is longer than the shift ({length} min)")
    if p.auto_break_minutes >= length:
        raise HTTPException(400, f"The unpaid break ({p.auto_break_minutes} min) must be shorter than the shift ({length} min)")
    if p.overtime_after_minutes <= 0 or p.overtime_after_minutes < p.half_day_minutes:
        raise _field_error("overtime_after_minutes",
                           f"Overtime after must be more than 0 and at least the half-day threshold ({p.half_day_minutes} min)")


def _today(db: Session, viewer: Employee) -> date:
    return location_service.now_in(location_service.timezone_for(db, viewer)).date()


def _serialise(s: Shift, headcount: int | None = None) -> dict:
    out = {
        "id": s.id,
        **policy_of(s).summary(),
        "is_default": s.is_default,
        "is_active": s.is_active,
        "entity_id": s.entity_id,         # null = every entity
        "version": version_of(s),
    }
    out.pop("shift_id", None)
    if headcount is not None:
        out["employee_count"] = headcount
    return out


def _headcounts(db: Session, day: date) -> dict[int | None, int]:
    """{shift_id: active employees on it today}: roster, agency, entity or company default."""
    ids = [r[0] for r in db.query(Employee.id).filter(Employee.is_active == True).all()]  # noqa: E712
    shifts = ShiftResolver(db).prefetch(ids)
    counts: dict[int | None, int] = {}
    for i in ids:
        key = shifts.policy(i, day).shift_id
        counts[key] = counts.get(key, 0) + 1
    return counts


OT_FIELDS = ("overtime_after_minutes", "ot_min_minutes", "ot_round_minutes", "weekly_offs", "start_time", "end_time")


def refresh_overtime(db: Session, s: Shift, since: date | None = None) -> int:
    """Re-count the stored overtime of this shift's days from last month on (payroll reads it),
    except months whose payroll is final. Returns the rows changed."""
    from app.models.attendance import AttendanceLog
    from app.models.payroll import PayrollRecord
    from app.services.attendance_status import live_flags
    today = location_service.utc_now().date()
    since = since or (today.replace(day=1) - timedelta(days=1)).replace(day=1)
    logs = (db.query(AttendanceLog).filter(AttendanceLog.date >= since, AttendanceLog.login_time.isnot(None))
            .all())
    if not logs:
        return 0
    final = set(db.query(PayrollRecord.employee_id, PayrollRecord.year, PayrollRecord.month)
                .filter(PayrollRecord.status == "final", PayrollRecord.run_kind == "regular",
                        PayrollRecord.employee_id.in_({l.employee_id for l in logs})))
    shifts = ShiftResolver(db).prefetch({l.employee_id for l in logs})
    changed = 0
    for log in logs:
        p = shifts.policy(log.employee_id, log.date)
        if p.shift_id != s.id or (log.employee_id, log.date.year, log.date.month) in final:
            continue
        is_late, is_half_day, ot = live_flags(log, p)
        if (log.overtime_minutes or 0) != ot:
            log.overtime_minutes, changed = ot, changed + 1
        log.is_late, log.is_half_day = is_late, is_half_day
    db.commit()
    return changed


def _get(db: Session, shift_id: int) -> Shift:
    s = db.query(Shift).filter(Shift.id == shift_id).first()
    if not s:
        raise HTTPException(404, "Shift not found")
    return s


def _name_taken(db: Session, name: str, exclude_id: int | None = None) -> bool:
    q = db.query(Shift).filter(func.lower(Shift.name) == name.strip().lower())
    if exclude_id is not None:
        q = q.filter(Shift.id != exclude_id)
    return db.query(q.exists()).scalar()


def _same_entity(entity_id):
    return Shift.entity_id.is_(None) if entity_id is None else Shift.entity_id == entity_id


def _ensure_may_edit(db: Session, s: Shift) -> None:
    """A scoped HR Head changes only their own entities' shifts; company-wide ones are Group HR's."""
    scope = org_scope.current(db)
    if scope is None:
        return
    if s.entity_id is None:
        raise HTTPException(403, "Only Group HR can change a company-wide shift")
    if s.entity_id not in scope.entity_ids:
        raise HTTPException(403, "That shift belongs to a company outside the ones you manage")


def _name_error() -> HTTPException:
    return _field_error("name", "A shift with this name already exists")


def _ensure_open_months(db: Session, employees: list, start: date, end: date | None) -> None:
    """No roster change may re-judge a signed-off month."""
    names = {e.id: e.name for e in employees}
    lo, hi = (start.year, start.month), ((end.year, end.month) if end else (9999, 12))
    for emp_id, y, m in sorted(timesheet_service.locked_months(db, list(names))):
        if lo <= (y, m) <= hi:
            raise HTTPException(409, f"{date(y, m, 1):%B %Y} is signed off for {names[emp_id]}. "
                                     "Ask HR to reopen it first, or start the change after it.")


def _make_default(db: Session, s: Shift) -> None:
    """The default of its entity (or the company-wide default when entity_id is null)."""
    db.query(Shift).filter(Shift.id != s.id, Shift.is_default == True, _same_entity(s.entity_id)).update(  # noqa: E712
        {Shift.is_default: False}, synchronize_session=False)
    s.is_default = True


def _snapshot(s: Shift) -> dict:
    return {k: (_hhmm(v) if isinstance(v, time) else v) for k, v in _serialise(s).items()}


# ───────────────────────────────────────────────────────────────── shifts

@router.get("")
def list_shifts(db: Session = Depends(get_db), current_user: Employee = Depends(require_permission(SHIFT_MANAGE))):
    rows = db.query(Shift).order_by(Shift.is_default.desc(), Shift.is_active.desc(), Shift.start_time, Shift.name).all()
    counts = _headcounts(db, _today(db, current_user))
    return [_serialise(s, counts.get(s.id, 0)) for s in rows]


@router.post("", status_code=status.HTTP_201_CREATED)
def create_shift(payload: ShiftIn, request: Request, db: Session = Depends(get_db),
                 current_user: Employee = Depends(require_permission(SHIFT_MANAGE))):
    if _name_taken(db, payload.name):
        raise _name_error()
    payload.entity_id = org_scope.ensure_entity(db, payload.entity_id)
    data = payload.model_dump(exclude={"is_default"})
    data["name"] = data["name"].strip()
    s = Shift(**data, is_active=True, is_default=False)
    _check_windows(s)
    db.add(s)
    db.flush()
    def has_default(entity_id):
        return db.query(Shift).filter(Shift.is_default == True, Shift.is_active == True,  # noqa: E712
                                      _same_entity(entity_id)).count() > 0
    # only the very first shift becomes a default by itself: an entity falls back to the company-wide one
    if payload.is_default or not (has_default(s.entity_id) or (s.entity_id is not None and has_default(None))):
        _make_default(db, s)
    db.commit()
    db.refresh(s)
    log_action(db, "shift_created", current_user.id, _snapshot(s),
               request=request, resource_type="shift", resource_id=s.id)
    return _serialise(s)


@router.put("/{shift_id}")
def update_shift(shift_id: int, payload: ShiftUpdate, request: Request, db: Session = Depends(get_db),
                 current_user: Employee = Depends(require_permission(SHIFT_MANAGE)), if_match: Optional[str] = Header(None, alias="If-Match")):
    s = _get(db, shift_id)
    _ensure_may_edit(db, s)
    check_version(s, if_match, f"The shift {s.name}")
    before = _snapshot(s)
    data = payload.model_dump(exclude_unset=True)

    if data.get("name") is not None:
        if _name_taken(db, data["name"], exclude_id=s.id):
            raise _name_error()
        s.name = data["name"].strip()
    for field in (*TIME_FIELDS, "grace_minutes", "half_day_minutes", "overtime_after_minutes",
                  "overtime_multiplier", "holiday_ot_multiplier", "auto_break_minutes", "ot_min_minutes",
                  "ot_round_minutes", "weekly_offs"):
        if data.get(field) is not None:
            setattr(s, field, data[field])
    _check_windows(s)

    if data.get("is_active") is False and s.is_active:
        if s.is_default:
            raise HTTPException(400, "Make another shift the default before deactivating this one")
        s.is_active = False      # its roster entries fall back to the default shift
    elif data.get("is_active") is True:
        s.is_active = True

    if data.get("is_default") is True:
        if not s.is_active:
            raise HTTPException(400, "An inactive shift cannot be the default")
        _make_default(db, s)
    elif data.get("is_default") is False and s.is_default:
        if s.entity_id is None:
            raise HTTPException(400, "Make another shift the default instead")
        s.is_default = False                 # the entity's people fall back to the company-wide default

    db.commit()
    db.refresh(s)
    if any(k in data for k in OT_FIELDS):
        refresh_overtime(db, s)
    log_action(db, "shift_updated", current_user.id, {"before": before, "after": _snapshot(s)},
               request=request, resource_type="shift", resource_id=s.id)
    return _serialise(s)


@router.delete("/{shift_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_shift(shift_id: int, request: Request, db: Session = Depends(get_db),
                 current_user: Employee = Depends(require_permission(SHIFT_MANAGE))):
    s = _get(db, shift_id)
    _ensure_may_edit(db, s)
    if s.is_default:
        raise HTTPException(400, "The default shift can't be deleted")
    used = db.query(func.count(ShiftAssignment.id)).filter(ShiftAssignment.shift_id == s.id).scalar()
    if used:
        raise HTTPException(409, f"{used} roster entr{'y' if used == 1 else 'ies'} use this shift, so past days "
                                 "are judged by it. Deactivate it instead.")
    from app.models.agency import Agency
    agencies = [n for (n,) in db.query(Agency.name).filter(Agency.default_shift_id == s.id)]
    if agencies:
        raise HTTPException(409, f"This shift is the default shift of {', '.join(agencies)}. "
                                 "Choose another shift for the agency first.")
    snapshot = _snapshot(s)
    db.delete(s)
    db.commit()
    log_action(db, "shift_deleted", current_user.id, snapshot,
               request=request, resource_type="shift", resource_id=shift_id)


# ───────────────────────────────────────────────────────────────── roster

@router.post("/assign", status_code=status.HTTP_201_CREATED)
def assign_shift(payload: AssignIn, request: Request, db: Session = Depends(get_db),
                 current_user: Employee = Depends(require_permission(SHIFT_MANAGE))):
    """Put employees on a shift from start_date (to end_date, or until further
    notice). Overlapping entries: the one starting latest wins, so this
    overrides an open-ended entry from start_date and, if it has an end date,
    the earlier entry applies again afterwards. An entry for the same employee
    and start date is replaced."""
    s = _get(db, payload.shift_id)
    if not s.is_active:
        raise HTTPException(400, "That shift is inactive")
    ids = sorted(set(payload.employee_ids))
    found = {e.id: e for e in db.query(Employee).filter(Employee.id.in_(ids)).all()}
    missing = [i for i in ids if i not in found]
    if missing:
        raise HTTPException(404, f"Employee(s) not found: {', '.join(map(str, missing))}")
    gone = [found[i].name for i in ids if not found[i].is_active]
    if gone:
        raise _field_error("employee_ids", f"Not active: {', '.join(gone)}")
    _ensure_open_months(db, list(found.values()), payload.start_date, payload.end_date)

    ban_warning = _midday_ban_check(db, [found[i] for i in ids], s, payload.start_date, payload.end_date)
    created = []
    for emp_id in ids:
        db.query(ShiftAssignment).filter(ShiftAssignment.employee_id == emp_id,
                                         ShiftAssignment.start_date == payload.start_date).delete()
        a = ShiftAssignment(employee_id=emp_id, shift_id=s.id, start_date=payload.start_date,
                            end_date=payload.end_date, created_by=current_user.id)
        db.add(a)
        created.append(a)
    db.commit()
    log_action(db, "shift_assigned", current_user.id,
               {"shift": s.name, "employee_ids": ids, "start_date": payload.start_date.isoformat(),
                "end_date": payload.end_date.isoformat() if payload.end_date else None},
               request=request, resource_type="shift", resource_id=s.id)
    from app.services import messaging     # Phase 7 B: tell each person (WhatsApp / SMS)
    from app.services.notification_service import notify
    for emp_id in ids:
        notify(db, emp_id, title="Shift changed", category="attendance", link="/attendance",
               message=f"From {payload.start_date:%d %b %Y} your shift is {s.name} ({s.start_time:%H:%M}–{s.end_time:%H:%M}).",
               created_by=current_user.id, event="shift_changed",
               params={"shift": f"{s.name} {s.start_time:%H:%M}–{s.end_time:%H:%M}", "from": f"{payload.start_date:%d %b %Y}"})
        messaging.notify_employee(db, found[emp_id], "shift_changed",
                                  shift=f"{s.name} {s.start_time:%H:%M}–{s.end_time:%H:%M}",
                                  **{"from": f"{payload.start_date:%d %b %Y}"})
    return {"assigned": len(created), "shift": s.name,
            "assignment_ids": [a.id for a in created], "warnings": [ban_warning] if ban_warning else []}


def _ban_rules(db: Session, employee: Employee) -> dict | None:
    """An outdoor worker's entity rules, when it has a midday ban (Phase 6 C)."""
    if not employee.outdoor:
        return None
    from app.services import gulf_payroll, india_compliance, org_scope
    ent = org_scope.entity_of(db, employee)
    if not gulf_payroll.is_gulf(ent):
        return None
    rules = india_compliance.rules_of(ent)
    return rules if rules.get("midday_ban_mode", "off") != "off" and rules.get("midday_ban") else None


def _midday_ban_check(db: Session, employees: list, s: Shift, start: date, end: date | None) -> str | None:
    """Outdoor staff on a shift that works through the summer midday ban: refused
    (or a warning, when the entity's midday_ban_mode is "warn")."""
    from app.services import gulf_payroll
    p = policy_of(s)
    hit, warn_only, window = [], True, None
    for e in employees:
        rules = _ban_rules(db, e)
        if rules is None:
            continue
        for d in gulf_payroll.ban_dates(rules, start, end):
            if gulf_payroll.shift_hits_ban(p, d, rules):
                hit.append(e.name)
                warn_only = warn_only and rules["midday_ban_mode"] == "warn"
                b = rules["midday_ban"]
                window = f"{b['start']}–{b['end']}, {b['from']} to {b['to']} (MM-DD)"
                break
    if not hit:
        return None
    msg = (f"Midday ban: {', '.join(hit)} work outdoors, and the {s.name} shift works through the banned hours "
           f"({window}). Use a shift with a break over those hours.")
    if not warn_only:
        raise HTTPException(400, msg)
    return msg


@router.delete("/assignments/{assignment_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_assignment(assignment_id: int, request: Request, db: Session = Depends(get_db),
                      current_user: Employee = Depends(require_permission(SHIFT_MANAGE))):
    a = db.query(ShiftAssignment).filter(ShiftAssignment.id == assignment_id).first()
    if not a:
        raise HTTPException(404, "Roster entry not found")
    emp = db.query(Employee).filter(Employee.id == a.employee_id).first()
    if emp is not None:
        _ensure_open_months(db, [emp], a.start_date, a.end_date)
    details = {"employee_id": a.employee_id, "shift_id": a.shift_id, "start_date": a.start_date.isoformat(),
               "end_date": a.end_date.isoformat() if a.end_date else None}
    db.delete(a)
    db.commit()
    log_action(db, "shift_assignment_removed", current_user.id, details,
               request=request, resource_type="shift", resource_id=details["shift_id"])


@router.get("/roster")
def roster(start: date | None = Query(None, description="First day (default: this week's Monday)"),
           days: int = Query(7, ge=1, le=MAX_ROSTER_DAYS),
           search: Annotated[Optional[str], Query(max_length=100, description="Name, department or code")] = None,
           db: Session = Depends(get_db), current_user: Employee = Depends(require_permission(SHIFT_MANAGE))):
    """Who works which shift on each day of the range (active employees)."""
    if start is None:
        today = _today(db, current_user)
        start = today - timedelta(days=today.weekday())
    ensure_day_in_range(start, "start")
    dates = [start + timedelta(days=i) for i in range(days)]
    if dates[-1] > timesheet_service.MAX_DAY:
        raise _field_error("start", timesheet_service.DAY_RANGE_TEXT, "query")
    q = db.query(Employee).filter(Employee.is_active == True)  # noqa: E712
    if search and search.strip():
        like = f"%{search.strip()}%"
        q = q.filter(Employee.name.ilike(like) | Employee.department.ilike(like) | Employee.employee_code.ilike(like))
    employees = q.order_by(Employee.department, Employee.name).all()
    shifts = ShiftResolver(db).prefetch([e.id for e in employees])
    # Phase 6 A: the earliest expired / expiring work authorisation (visa, residence ID,
    # work permit, labour card) per person: a day after it is flagged on the Roster.
    from app.models.org import ID_DOCUMENT_LABELS, WORK_AUTH_KINDS, EmployeeIdDocument
    work_auth = {}
    for d in (db.query(EmployeeIdDocument)
              .filter(EmployeeIdDocument.employee_id.in_([e.id for e in employees] or [-1]),
                      EmployeeIdDocument.kind.in_(WORK_AUTH_KINDS), EmployeeIdDocument.expiry_date.isnot(None),
                      EmployeeIdDocument.expiry_date < dates[-1])
              .order_by(EmployeeIdDocument.expiry_date)):
        work_auth.setdefault(d.employee_id, d)
    from app.services import gulf_payroll
    ban_rules, by_site = {}, {}
    for e in employees:
        if e.outdoor:       # one entity lookup per site, not per person
            if e.location_id not in by_site:
                by_site[e.location_id] = _ban_rules(db, e)
            ban_rules[e.id] = by_site[e.location_id]
    rows = []
    for e in employees:
        cells = []
        auth = work_auth.get(e.id)
        for d in dates:
            a = shifts.assignment(e.id, d)
            p = shifts.policy(e.id, d)
            cells.append({"date": d.isoformat(), "shift_id": p.shift_id, "shift": p.name,
                          "hours": f"{_hhmm(p.start)}-{_hhmm(p.end)}", "is_off": p.is_off(d),
                          "assignment_id": a.id if a else None, "rostered": a is not None,
                          # the weekly-off scheduler: "off" / "working" for this date, else None
                          "override": "off" if d in p.off_dates else "working" if d in p.work_dates else None,
                          "work_block": (f"{ID_DOCUMENT_LABELS[auth.kind]} expired {auth.expiry_date:%d %b %Y}"
                                         if auth is not None and auth.expiry_date < d and not p.is_off(d) else None),
                          "midday_ban": (f"Outdoor: works through the midday ban "
                                         f"{ban_rules[e.id]['midday_ban']['start']}–{ban_rules[e.id]['midday_ban']['end']}"
                                         if ban_rules.get(e.id) and gulf_payroll.shift_hits_ban(p, d, ban_rules[e.id])
                                         else None)})
        rows.append({"employee_id": e.id, "name": e.name, "department": e.department,
                     "designation": e.designation, "cells": cells})
    active = db.query(Shift).filter(Shift.is_active == True).order_by(Shift.start_time).all()  # noqa: E712
    return {"start": start.isoformat(), "days": [d.isoformat() for d in dates],
            "shifts": [_serialise(s) for s in active], "rows": rows}


class WeeklyOffIn(BaseModel):
    employee_id: int
    date: date
    is_off: Optional[bool] = None      # True: an off day; False: a working day; None: back to the shift's rule


@router.put("/roster/weekly-off")
def set_weekly_off(payload: WeeklyOffIn, request: Request, db: Session = Depends(get_db),
                   current_user: Employee = Depends(get_current_user)):
    """Make one person's day an off day or a working day (the Roster's
    weekly-off scheduler): HR for anyone, a manager for their direct reports."""
    emp = db.query(Employee).filter(Employee.id == payload.employee_id).first()
    if emp is None:
        raise HTTPException(404, "Employee not found")
    if current_user.role != "admin" and not is_manager_of(current_user, emp.id, db):
        raise HTTPException(403, "Only HR, or the employee's manager, can change their weekly offs")
    today = _today(db, emp)
    earliest = today if current_user.role != "admin" else today - timedelta(days=WEEKLY_OFF_PAST_DAYS)
    if not (earliest <= payload.date <= today + timedelta(days=WEEKLY_OFF_AHEAD_DAYS)):
        raise _field_error("date", f"Pick a date from {earliest:%d %b %Y} to {today + timedelta(days=WEEKLY_OFF_AHEAD_DAYS):%d %b %Y}"
                           + ("" if current_user.role == "admin" else " (HR changes past days)"))
    ensure_unlocked(db, emp.id, payload.date)
    row = (db.query(WeeklyOffOverride)
           .filter(WeeklyOffOverride.employee_id == emp.id, WeeklyOffOverride.date == payload.date).first())
    base_off = ShiftResolver(db).policy(emp.id, payload.date)
    shift_says_off = payload.date.weekday() in base_off.weekly_offs
    if payload.is_off is None or payload.is_off == shift_says_off:
        if row is not None:                          # the same as the shift: no override needed
            db.delete(row)
    elif row is None:
        db.add(WeeklyOffOverride(employee_id=emp.id, date=payload.date, is_off=payload.is_off, set_by=current_user.id))
    else:
        row.is_off, row.set_by = payload.is_off, current_user.id
    db.flush()
    if payload.is_off:
        monday = payload.date - timedelta(days=payload.date.weekday())
        check = ShiftResolver(db)
        if all(check.policy(emp.id, monday + timedelta(days=i)).is_off(monday + timedelta(days=i)) for i in range(7)):
            db.rollback()
            raise _field_error("date", "That week would have no working day: keep at least one")
    db.commit()
    p = ShiftResolver(db).policy(emp.id, payload.date)
    log_action(db, "weekly_off_changed", current_user.id,
               {"employee_id": emp.id, "date": payload.date.isoformat(), "is_off": p.is_off(payload.date)},
               request=request, resource_type="employee", resource_id=emp.id)
    return {"employee_id": emp.id, "date": payload.date.isoformat(), "is_off": p.is_off(payload.date),
            "override": "off" if payload.date in p.off_dates else "working" if payload.date in p.work_dates else None}


@router.get("/employee/{employee_id}")
def employee_shift(employee_id: int, request: Request, day: date | None = Query(None, alias="date"),
                   db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    """The rules an employee is judged by on a day (default: today in their
    office). Yourself, your direct reports, or anyone for the HR Head."""
    ensure_self_or_admin(employee_id, current_user, db, request, "shift", allow_manager=True)
    emp = db.query(Employee).filter(Employee.id == employee_id).first()
    if not emp:
        raise HTTPException(404, "Employee not found")
    day = day or _today(db, emp)
    ensure_day_in_range(day, "date")
    shifts = ShiftResolver(db)
    a = shifts.assignment(emp.id, day)
    p = shifts.policy(emp.id, day)
    upcoming = []
    for i in range(7):
        d = day + timedelta(days=i)
        q = shifts.policy(emp.id, d)
        upcoming.append({"date": d.isoformat(), "shift": q.name, "hours": f"{_hhmm(q.start)}-{_hhmm(q.end)}",
                         "is_off": q.is_off(d)})
    return {"employee_id": emp.id, "date": day.isoformat(), **p.summary(),
            "is_off": p.is_off(day), "rostered": a is not None,
            "assignment": ({"id": a.id, "start_date": a.start_date.isoformat(),
                            "end_date": a.end_date.isoformat() if a.end_date else None} if a else None),
            "next_7_days": upcoming}
