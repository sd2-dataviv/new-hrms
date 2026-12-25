"""
An employee's status for a day: the one rule every attendance view uses.

First match wins:

  holiday          company holiday for their office (holidays table), or the
                   attendance row's is_holiday flag
  weekend          a weekly off of the employee's shift that day (default
                   shift: Sunday; Saturday is a working day)
  half_day / late / present
                   they checked in (from the punch times and the shift: less
                   than half_day_minutes worked is a half day, a check-in after
                   start + grace is late). A check-in
                   beats an approved leave; the leave is still reported with
                   leave_conflict=True so HR can cancel it and restore balance.
  sick_leave / casual_leave / paid_leave / unpaid_leave
                   approved leave covering the day ("earned" leave is paid
                   leave; the request's loss-of-pay days are unpaid)
                   A half-day leave (half_leave = "first" / "second") covers half the
                   day: with a check-in the day is present (late only for a
                   second-half leave, whose morning is worked; never a half day),
                   without one it is that leave, for half the day.
                   An approved short leave (hours off) doesn't make a leave day: with a
                   check-in the day is present (not late, not a half day).
                   38: HR's own types are "<code>_leave"; each leave day carries the type
                   and its pay share (tiers per request). A calendar-day type covers its
                   weekly offs and holidays too (it wins over them without a check-in).
  upcoming         a later day
  not_checked_in   the shift's check-out time has not come yet (office local time)
  before_go_live   45 E: no punch before the company started using HR Manager (not absent)
  no_punch         45 E: a fixed-salary company's working day without a punch (paid, not absent)
  present (via office_network) / needs_check
                   47 A (services/missed_day.py): a day that would be absent, when they signed in from the
                   office network, or their site's entry camera was down during the shift
  absent           otherwise

The shift rules come from shift_service (roster, else the default shift).

Nothing here is stored: status is derived on every read from the punch times,
leaves and holidays, so editing any of them changes the status immediately.
"""
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from sqlalchemy.orm import Session, defer

from app.models.attendance import AttendanceLog
from app.models.employee import Employee
from app.models.holiday import Holiday
from app.models.leave import LeaveRequest
from app.services import location_service, missed_day, office_mode
from app.services.shift_service import DEFAULT_POLICY, Policy, ShiftResolver

PUNCH_STATUSES = ("present", "late", "half_day")
LEAVE_STATUS = {"sick": "sick_leave", "casual": "casual_leave", "earned": "paid_leave",
                "comp_off": "comp_off_leave"}
UNPAID_LEAVE = "unpaid_leave"
RESERVED_STATUSES = {"short_leave"}
# An approved short leave (hours off) is not a leave day: it only excuses that
# day's late and half-day marks when the employee came in.
SHORT_LEAVE = "short_leave"
LEAVE_STATUSES = (*LEAVE_STATUS.values(), UNPAID_LEAVE)
# An approved work-from-home day: present for pay, not a leave, reported on its own
WFH = "wfh"
# Not employed that day: before the joining date, or after the last working day (an exit). Never
# absent, never a working day; a punch that day still counts (the punch wins).
NOT_EMPLOYED = ("not_joined", "left")
# 45 E: before the company's go-live date (not counted anywhere); a fixed-salary company's missed punch
BEFORE_GO_LIVE = "before_go_live"
NO_PUNCH = "no_punch"
NEEDS_CHECK = "needs_check"          # 47 A: no punch, but the camera was down (paid by the company's rule)


class LeaveMark(str):
    """A leave status ("casual_leave", "unpaid_leave", ...) that may cover only
    half the day: `half` = "first" / "second", or None for the whole day.
    38 B: `code` the leave type, `share` the day's pay share (None: by status, as
    before), `calendar` (covers weekly offs and holidays), `muster` its register code."""
    half: str | None = None
    code: str | None = None
    share: float | None = None
    calendar: bool = False
    muster: str | None = None
    lop: float = 0.0                 # 0.5: half of this leave day is unpaid (a request's last half LOP day)
    parts: tuple = ()                # 42: (first half, second half) when two half-day leaves make the day


def _mark(status: str, half: str | None = None, code: str | None = None, share: float | None = None,
          calendar: bool = False, muster: str | None = None, lop: float = 0.0) -> LeaveMark:
    m = LeaveMark(status)
    m.half, m.code, m.share, m.calendar, m.muster, m.lop = half, code, share, calendar, muster, lop
    return m


def _both(a: LeaveMark, b: LeaveMark) -> LeaveMark:
    """42: a first-half and a second-half leave on one day: a whole leave day paying both halves' shares."""
    first, second = (a, b) if a.half == "first" else (b, a)
    def paid(m):
        if str(m) == UNPAID_LEAVE:
            return 0.0
        return float(m.share) if m.share is not None else (1.0 if str(m) in (*LEAVE_STATUS.values(), WFH) else 0.0)
    lead = first if str(first) != UNPAID_LEAVE else second
    m = _mark(str(lead), None, lead.code, (paid(first) + paid(second)) / 2, first.calendar and second.calendar,
              lead.muster)
    m.parts = (first, second)
    return m


def leave_parts(st: "DayStatus") -> list[tuple]:
    """[(leave mark, days)]: a day of two half leaves gives both halves."""
    parts = getattr(st.leave, "parts", ())
    if parts:
        return [(p, 0.5) for p in parts]
    return [(st.leave, 0.5 if st.half_leave else 1.0)]


def status_of(code: str) -> str:
    """A leave type's day status: the built-ins' names, else "<code>_leave"."""
    return LEAVE_STATUS.get(code, f"{code}_leave")


def is_leave_status(status) -> bool:
    """A leave day (any type, paid or not): what the on-leave counts and filters take."""
    s = str(status or "")
    return s in LEAVE_STATUSES or (s.endswith("_leave") and s not in RESERVED_STATUSES)


def pay_share(st: "DayStatus") -> float:
    """The paid part of a leave day (1 when the type pays in full, 0 unpaid)."""
    if st.leave == UNPAID_LEAVE:
        return 0.0
    share = getattr(st.leave, "share", None)
    if share is not None:
        return float(share)
    return 1.0 if str(st.leave) in (*LEAVE_STATUS.values(), WFH) else 0.0


@dataclass
class DayStatus:
    status: str
    holiday: str | None = None      # holiday name, when status is holiday
    leave: str | None = None        # leave status covering the day (also on a conflict)
    leave_conflict: bool = False    # checked in on a day of approved leave
    half_leave: str | None = None   # "first" / "second": the leave covers only that half
    via: str | None = None          # 47 A: "office_network" on a present day without a punch
    note: str | None = None         # 47 A: why (office network sign-in, which camera was down)
    paid: bool = True               # 47 A: a needs_check day is paid (the company's needs_check_pay)


def _signal(st: DayStatus, signals, emp_id: int, loc, day: date, policy, paid: bool) -> DayStatus:
    """47 A: an absent day becomes present (office network) or needs_check (camera down)."""
    if st.status != "absent":
        return st
    hit = signals.check(emp_id, loc, day, policy or DEFAULT_POLICY)
    if hit is None:
        return st
    status, via, note = hit
    return DayStatus(status, via=via, note=note, paid=paid if status == NEEDS_CHECK else True)


def _days(start: date, end: date):
    d = start
    while d <= end:
        yield d
        d += timedelta(days=1)


def live_flags(log: AttendanceLog, policy: Policy | None = None) -> tuple[bool, bool, int]:
    """(is_late, is_half_day, overtime_minutes) from the row's punch times, now.

    Not the stored flag columns: rows written before these rules (or by a path
    that never recomputed them) carry stale flags, and status must follow the
    times as they are today. `policy`: the employee's shift that day.
    """
    from app.services.attendance_punch import attendance_flags  # local: attendance_punch imports this module
    is_late, is_half_day, overtime, _ = attendance_flags(
        log.date, log.login_time, log.logout_time, log.active_minutes, bool(log.is_holiday), policy,
        worked_minutes=log.worked_minutes)
    return is_late, is_half_day, overtime


def punch_status(log: AttendanceLog, policy: Policy | None = None) -> str:
    is_late, is_half_day, _ = live_flags(log, policy)
    if is_half_day:
        return "half_day"
    if is_late:
        return "late"
    return "present"


def resolve(day: date, log: AttendanceLog | None, *, holiday: str | None, leave: str | None,
            now_local: datetime, policy: Policy | None = None, joined: date | None = None,
            left: date | None = None, go_live: date | None = None, fixed: bool = False) -> DayStatus:
    """Status for one employee-day. `now_local` is now in their office's
    timezone; `policy` is their shift that day (None = the default rules).
    `joined` / `left`: the joining date and the last working day: a day outside them is
    "not_joined" / "left" (not absent), unless they punched that day.
    `go_live` / `fixed` (45 E): a missed day before go-live is "before_go_live"; in a fixed-salary
    company it is "no_punch" (paid), not "absent"."""
    p = policy or DEFAULT_POLICY
    if not (log is not None and log.login_time):
        if joined and day < joined:
            return DayStatus("not_joined")
        if left and day > left:
            return DayStatus("left")
    # 38 B: a calendar-day leave covers the offs and holidays inside it (unless they came in)
    cal = bool(getattr(leave, "calendar", False)) and not (log is not None and log.login_time)
    if (holiday or (log is not None and log.is_holiday)) and not cal:
        return DayStatus("holiday", holiday=holiday or "Holiday")
    if p.is_off(day) and not cal:
        return DayStatus("weekend")
    half = getattr(leave, "half", None)
    if leave == SHORT_LEAVE:
        if log is not None and log.login_time:
            return DayStatus("present", leave=leave)
        leave = None                       # didn't come in: the short leave changes nothing
    if log is not None and log.login_time:
        if half:
            # Worked the other half: not a half day for working half the shift,
            # and late only when the morning was the half to work.
            is_late = live_flags(log, p)[0] and half == "second"
            return DayStatus("late" if is_late else "present", leave=leave, half_leave=half)
        return DayStatus(punch_status(log, p), leave=leave, leave_conflict=leave is not None and leave != WFH)
    if leave:
        return DayStatus(str(leave), leave=leave, half_leave=half)
    if log is not None and log.active_minutes:
        return DayStatus("present")        # work reported (desktop agent / HR) without a check-in time
    if day > now_local.date():
        return DayStatus("upcoming")
    # Until the shift's check-out time they may still come in (for a night
    # shift that is the next calendar day).
    if now_local < p.at(day, p.checkout_from):
        return DayStatus("not_checked_in")
    if go_live and day < go_live:
        return DayStatus(BEFORE_GO_LIVE)
    if fixed:
        return DayStatus(NO_PUNCH)
    return DayStatus("absent")


def _lop_layout(req: LeaveRequest, weekdays: list[date]) -> dict[int, float]:
    """{day index: unpaid part}: each year's LOP on that year's last days (the ledger's years);
    a last half LOP day makes the day before them half paid."""
    years = (req.ledger or {}).get("years") if isinstance(req.ledger, dict) else None
    groups = ([([i for i, d in enumerate(weekdays) if d.year == int(p["year"])], float(p.get("lop") or 0))
               for p in years] if years else [(list(range(len(weekdays))), float(req.lop_days or 0))])
    out: dict[int, float] = {}
    for idx, lop in groups:
        whole = min(int(lop + 1e-9), len(idx))
        for i in idx[len(idx) - whole:] if whole else []:
            out[i] = 1.0
        if lop - int(lop + 1e-9) >= 0.5 - 1e-9 and len(idx) > whole:
            out[idx[len(idx) - whole - 1]] = 0.5
    return out


def leave_days(requests: list[LeaveRequest], shifts: ShiftResolver | None = None,
               types: dict | None = None, offsets: dict[int, float] | None = None,
               holidays: dict[int, set] | None = None) -> dict[date, str]:
    """Approved leave -> {day: leave status}. Leave covers working days only
    (not the shift's weekly offs, as leaves.py counts them); the request's
    lop_days are its last working days (per year of its ledger; a half LOP day is half paid).
    38 B: `types` (leave_types.catalog): each day carries its type and pay share; a calendar-day
    type covers every day. `offsets` {request id: days of the type taken before it that year}:
    pay steps go on from there."""
    from app.services import leave_types
    types = types if types is not None else leave_types.BUILTINS
    offsets = offsets or {}
    out: dict[date, str] = {}
    for req in requests:
        is_off = (lambda d, e=req.employee_id: shifts.is_off(e, d)) if shifts else DEFAULT_POLICY.is_off
        lt = types.get(req.leave_type)
        cal = lt is not None and lt.calendar
        skip = (holidays or {}).get(req.employee_id, set()) if lt is not None and lt.skips_holidays else set()
        weekdays = [d for d in _days(req.start_date, req.end_date) if cal or not (is_off(d) or d in skip)]
        if req.leave_type == "short":            # hours off on one day; a day leave wins
            if not is_off(req.start_date):
                out.setdefault(req.start_date, _mark(SHORT_LEAVE))
            continue
        kind = WFH if req.leave_type == "wfh" else status_of(req.leave_type)
        muster = lt.muster_code if lt is not None else None
        share = (lambda i: lt.share_at(i)) if lt is not None and lt.kind not in ("wfh",) else (lambda i: None)
        half = getattr(req, "half_day", None)
        if half:                                   # one day, half of it
            for d in weekdays[:1]:
                lop = (req.lop_days or 0) > 0
                m = _mark(UNPAID_LEAVE if lop else kind, half, req.leave_type,
                          0.0 if lop else share(float(offsets.get(req.id, 0.0))), cal, None if lop else muster)
                prev = out.get(d)
                out[d] = _both(prev, m) if prev is not None and prev.half and prev.half != half else m
            continue
        lop_at = _lop_layout(req, weekdays)
        step = float(offsets.get(req.id, 0.0))           # the pay-step ladder: earlier leave of the type first
        for i, d in enumerate(weekdays):
            lop = lop_at.get(i, 0.0)
            if lop >= 1:
                out[d] = _mark(UNPAID_LEAVE, None, req.leave_type, 0.0, cal, None)
                continue
            sh = share(step)
            if lop:
                sh = (1.0 if sh is None else sh) * (1 - lop)
            out[d] = _mark(kind, None, req.leave_type, sh, cal, muster, lop)
            step += 1
    return out


def step_offsets(db: Session, rows: list[LeaveRequest], types: dict) -> dict[int, float]:
    """{request id: days of the same type approved before it in its year}, for types with pay steps."""
    tiered = {c for c, t in types.items() if t.pay_tiers}
    mine = [r for r in rows if r.leave_type in tiered]
    if not mine:
        return {}
    first = min(date(r.start_date.year, 1, 1) for r in mine)
    last = max(r.start_date for r in mine)
    earlier = (db.query(LeaveRequest)
               .filter(LeaveRequest.employee_id.in_({r.employee_id for r in mine}),
                       LeaveRequest.leave_type.in_(tiered), LeaveRequest.status == "approved",
                       LeaveRequest.start_date >= first, LeaveRequest.start_date <= last).all())
    every = {r.id: r for r in [*earlier, *mine]}
    run: dict[tuple, float] = {}
    out: dict[int, float] = {}
    for r in sorted(every.values(), key=lambda r: (r.start_date, r.id)):
        key = (r.employee_id, r.leave_type, r.start_date.year)
        out[r.id] = run.get(key, 0.0)
        run[key] = out[r.id] + max(0.0, float(r.days_requested or 0) - float(r.lop_days or 0))
    return out


def _approved_leaves(db: Session, employee_ids: list[int], start: date, end: date,
                     shifts: ShiftResolver | None = None) -> dict[int, dict[date, str]]:
    from app.services import leave_types
    rows = (
        db.query(LeaveRequest)
        .filter(
            LeaveRequest.employee_id.in_(employee_ids),
            LeaveRequest.status == "approved",
            LeaveRequest.start_date <= end,
            LeaveRequest.end_date >= start,
        )
        .all()
    )
    by_emp: dict[int, list[LeaveRequest]] = {}
    for r in rows:
        by_emp.setdefault(r.employee_id, []).append(r)
    shifts = shifts or ShiftResolver(db)
    types = leave_types.catalog(db) if by_emp else None
    offsets = step_offsets(db, rows, types) if by_emp else {}
    hol = _holiday_sets(db, list(by_emp), min(r.start_date for r in rows), max(r.end_date for r in rows)) if by_emp else {}
    return {emp_id: leave_days(reqs, shifts, types, offsets, hol) for emp_id, reqs in by_emp.items()}


def site_ids(db: Session, employee_ids) -> dict[int, int | None]:
    """{employee id: the site whose holidays they keep}: their active location, else the default one."""
    from app.models.location import Location
    rows = db.query(Employee.id, Employee.location_id).filter(Employee.id.in_(list(employee_ids) or [-1])).all()
    active = {i for (i,) in db.query(Location.id).filter(Location.is_active == True)}  # noqa: E712
    default = location_service.default_location(db)
    return {e: (loc if loc in active else (default.id if default else None)) for e, loc in rows}


def site_of(db: Session, emp: Employee) -> int | None:
    loc = location_service.location_for(db, emp)
    return loc.id if loc else None


def holiday_dates(db: Session, emp: Employee, start: date, end: date) -> set:
    """The holidays at their site (or every site) in the range."""
    site = site_of(db, emp)
    return {h.date for h in _holidays(db, start, end) if h.location_id is None or h.location_id == site}


def _holiday_sets(db: Session, employee_ids: list[int], start: date, end: date) -> dict[int, set]:
    """{employee id: holiday dates at their site} (42: leave that skips holidays isn't laid on them)."""
    sites = site_ids(db, employee_ids)
    hs = _holidays(db, start, end)
    return {e: {h.date for h in hs if h.location_id is None or h.location_id == loc} for e, loc in sites.items()}


def _holidays(db: Session, start: date, end: date) -> list[Holiday]:
    return db.query(Holiday).filter(Holiday.date >= start, Holiday.date <= end).all()


def wfh_on(db: Session, employee_id: int, day: date) -> bool:
    """An approved work-from-home covers the day."""
    return db.query(LeaveRequest.id).filter(LeaveRequest.employee_id == employee_id, LeaveRequest.leave_type == "wfh",
                                            LeaveRequest.status == "approved", LeaveRequest.start_date <= day,
                                            LeaveRequest.end_date >= day).first() is not None


def is_holiday(db: Session, day: date, location_id: int | None) -> bool:
    """A company holiday at this site (or everywhere) on the day."""
    return _holiday_on(_holidays(db, day, day), day, location_id) is not None


def is_off_day(db: Session, day: date, entity_id: int | None, location_id: int | None) -> bool:
    """The company's weekend day or a holiday at the site (hiring due days and offer deadlines count around it)."""
    from app.models.org import LegalEntity
    ent = (db.query(LegalEntity).filter(LegalEntity.id == entity_id).execution_options(skip_scope=True).first()
           if entity_id else None)
    if ent is not None and day.weekday() in [int(x) for x in ent.weekend_days or []]:
        return True
    return is_holiday(db, day, location_id)


def _holiday_on(holidays: list[Holiday], day: date, location_id: int | None) -> str | None:
    for h in holidays:
        if h.date == day and (h.location_id is None or h.location_id == location_id):
            return h.name
    return None


def statuses_for_day(db: Session, employees: list[Employee], day: date,
                     shifts: ShiftResolver | None = None) -> dict[int, DayStatus]:
    """{employee_id: DayStatus} for everyone in `employees` on one day (`shifts`: a resolver to reuse)."""
    ids = [e.id for e in employees]
    if not ids:
        return {}
    logs = {l.employee_id: l for l in db.query(AttendanceLog).options(defer(AttendanceLog.apps_used))
            .filter(AttendanceLog.employee_id.in_(ids), AttendanceLog.date == day).all()}
    shifts = (shifts or ShiftResolver(db)).prefetch(ids)
    leaves = _approved_leaves(db, ids, day, day, shifts)
    holidays = _holidays(db, day, day)
    default = location_service.default_location(db)
    signals = missed_day.Signals(db, ids, day, day)

    out = {}
    for emp in employees:
        loc = location_service.location_for(db, emp, default)
        tz = loc.timezone if loc else location_service.FALLBACK_TIMEZONE
        joined, left = employment_window(emp)
        mode, go_live = office_mode.for_employee(db, emp)
        policy = shifts.policy(emp.id, day)
        st = resolve(
            day, logs.get(emp.id),
            holiday=_holiday_on(holidays, day, loc.id if loc else None),
            leave=leaves.get(emp.id, {}).get(day),
            now_local=location_service.now_in(tz),
            policy=policy, joined=joined, left=left,
            go_live=go_live, fixed=mode == "fixed",
        )
        out[emp.id] = _signal(st, signals, emp.id, loc, day, policy, office_mode.needs_check_paid(db, emp))
    return out


def employment_window(emp: Employee) -> tuple[date | None, date | None]:
    """(joining date, last working day) as dates; None when not known."""
    def _d(v):
        if v is None:
            return None
        return v.date() if isinstance(v, datetime) else v
    return _d(getattr(emp, "join_date", None)), _d(getattr(emp, "last_working_day", None))


def statuses_for_range(db: Session, employee: Employee, start: date, end: date) -> dict[date, tuple[DayStatus, AttendanceLog | None]]:
    """{day: (DayStatus, attendance row or None)} for one employee, start..end inclusive."""
    return statuses_for_range_many(db, [employee], start, end)[employee.id]


def holiday_table(holidays: list[Holiday]):
    """_holiday_on as a lookup: (day, location_id) -> name, worked out once per day and site."""
    by_day: dict[date, list[Holiday]] = {}
    for h in holidays:
        by_day.setdefault(h.date, []).append(h)
    cache: dict[tuple, str | None] = {}

    def on(day: date, location_id: int | None) -> str | None:
        key = (day, location_id)
        if key not in cache:
            cache[key] = _holiday_on(by_day.get(day, ()), day, location_id)
        return cache[key]
    return on


def steady_policy(shifts: ShiftResolver, employee_id: int, start: date) -> Policy | None:
    """The person's shift when it is the same every day (no roster entry, no Ramadan hours), else None."""
    shifts.prefetch([employee_id])
    if shifts._rosters.get(employee_id) or shifts._ramadan.get(employee_id) is not None:
        return None
    return shifts.policy(employee_id, start)


def statuses_for_range_many(db: Session, employees: list[Employee], start: date, end: date,
                            shifts: ShiftResolver | None = None) -> dict[int, dict[date, tuple[DayStatus, AttendanceLog | None]]]:
    """statuses_for_range for many employees with a handful of queries (not ~10 per person):
    {employee_id: {day: (DayStatus, attendance row or None)}}.
    34 S: holidays per day and site, the shift once per person when it doesn't change by day."""
    ids = [e.id for e in employees]
    if not ids:
        return {}
    logs: dict[int, dict[date, AttendanceLog]] = {i: {} for i in ids}
    # load test 34 L: the desktop agent's apps_used JSON is never read here (a month for everyone: 117k parses)
    for l in (db.query(AttendanceLog).options(defer(AttendanceLog.apps_used))
              .filter(AttendanceLog.employee_id.in_(ids), AttendanceLog.date >= start, AttendanceLog.date <= end)):
        logs[l.employee_id][l.date] = l
    shifts = (shifts or ShiftResolver(db)).prefetch(ids)
    leaves = _approved_leaves(db, ids, start, end, shifts)
    holiday = holiday_table(_holidays(db, start, end))
    default = location_service.default_location(db)
    days = list(_days(start, end))
    signals = missed_day.Signals(db, ids, start, end)
    now_by_tz: dict[str, datetime] = {}
    out = {}
    for emp in employees:
        loc = location_service.location_for(db, emp, default)
        tz = loc.timezone if loc else location_service.FALLBACK_TIMEZONE
        if tz not in now_by_tz:
            now_by_tz[tz] = location_service.now_in(tz)
        now_local = now_by_tz[tz]
        loc_id = loc.id if loc else None
        own_logs, own_leaves = logs[emp.id], leaves.get(emp.id, {})
        joined, left = employment_window(emp)
        steady = steady_policy(shifts, emp.id, start)
        mode, go_live = office_mode.for_employee(db, emp)
        fixed = mode == "fixed"
        nc_paid = office_mode.needs_check_paid(db, emp)
        mine = {}
        for d in days:
            log = own_logs.get(d)
            policy = steady or shifts.policy(emp.id, d)
            st = resolve(d, log, holiday=holiday(d, loc_id), leave=own_leaves.get(d), now_local=now_local,
                         policy=policy, joined=joined, left=left, go_live=go_live, fixed=fixed)
            mine[d] = (_signal(st, signals, emp.id, loc, d, policy, nc_paid), log)
        out[emp.id] = mine
    return out
