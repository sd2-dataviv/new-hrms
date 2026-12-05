"""
Which attendance rules apply to an employee on a day.

  roster entry covering the day (shift_assignments; latest start wins)
    -> else the default shift (shifts.is_default)
    -> else DEFAULT_POLICY, the rules the HRMS used to hard-code

Everything that judges a day (attendance_punch.attendance_flags, the status
rule in attendance_status, leave day counts, payroll overtime) takes a Policy,
so one shift edit changes all of them together.

Clock times in a Policy are the employee's location's local wall-clock time,
like the punches. Policy.at(day, t) turns one into a datetime on the shift
day `day`; for a night shift (end <= start) a time before the start is on the
next calendar day.
"""
from dataclasses import dataclass, replace
from datetime import date, datetime, time, timedelta

from sqlalchemy.orm import Session, joinedload

from app.models.attendance import (
    CHECKOUT_START_HOUR,
    HALF_DAY_MINUTES,
    LATE_THRESHOLD_HOUR,
    LATE_THRESHOLD_MINUTE,
    LUNCH_END_HOUR,
    LUNCH_START_HOUR,
    OVERTIME_THRESHOLD,
    WEEKEND_DAYS,
)
from app.models.shift import Shift, ShiftAssignment, WeeklyOffOverride

# A punch up to this long after a night shift's end still belongs to that
# shift (a late check-out), not to the next calendar day.
NIGHT_SHIFT_BUFFER = timedelta(hours=4)


@dataclass(frozen=True)
class Policy:
    shift_id: int | None
    name: str
    start: time
    end: time
    grace_minutes: int
    lunch_start: time
    lunch_end: time
    checkout_from: time
    half_day_minutes: int
    overtime_after_minutes: int
    overtime_multiplier: float
    holiday_ot_multiplier: float
    weekly_offs: frozenset[int]
    auto_break_minutes: int = 0
    ot_min_minutes: int = 0             # overtime below this counts as none
    ot_round_minutes: int = 0           # overtime rounded down to this step

    def overtime(self, minutes: int) -> int:
        """The overtime that counts: none below the minimum, then rounded down to the step."""
        if minutes <= 0 or minutes < self.ot_min_minutes:
            return 0
        step = self.ot_round_minutes
        return minutes // step * step if step > 0 else minutes
    # The Roster's weekly-off scheduler, for one employee: dates made off /
    # made working against weekly_offs (WeeklyOffOverride). Empty for a shift.
    off_dates: frozenset = frozenset()
    work_dates: frozenset = frozenset()

    @property
    def is_night(self) -> bool:
        return self.end <= self.start

    def is_off(self, day: date) -> bool:
        """A weekly off for this shift (shown as status "weekend"), or a day
        the Roster made off / working for this employee."""
        if day in self.work_dates:
            return False
        if day in self.off_dates:
            return True
        return day.weekday() in self.weekly_offs

    def at(self, day: date, t: time) -> datetime:
        """Clock time `t` of the shift that starts on `day`."""
        dt = datetime.combine(day, t)
        if self.is_night and t < self.start:
            dt += timedelta(days=1)
        return dt

    def late_after(self, day: date) -> datetime:
        """A check-in later than this is late."""
        return datetime.combine(day, self.start) + timedelta(minutes=self.grace_minutes)

    def ends_at(self, day: date) -> datetime:
        return self.at(day, self.end)

    def summary(self) -> dict:
        hhmm = lambda t: t.strftime("%H:%M")  # noqa: E731
        return {
            "shift_id": self.shift_id,
            "name": self.name,
            "start": hhmm(self.start),
            "end": hhmm(self.end),
            "is_night": self.is_night,
            "grace_minutes": self.grace_minutes,
            "late_after": hhmm((datetime.combine(date.min, self.start) + timedelta(minutes=self.grace_minutes)).time()),
            "lunch_start": hhmm(self.lunch_start),
            "lunch_end": hhmm(self.lunch_end),
            "checkout_from": hhmm(self.checkout_from),
            "half_day_minutes": self.half_day_minutes,
            "overtime_after_minutes": self.overtime_after_minutes,
            "overtime_multiplier": self.overtime_multiplier,
            "holiday_ot_multiplier": self.holiday_ot_multiplier,
            "weekly_offs": sorted(self.weekly_offs),
            "auto_break_minutes": self.auto_break_minutes,
            "ot_min_minutes": self.ot_min_minutes,
            "ot_round_minutes": self.ot_round_minutes,
        }


# The rules before shifts existed (models/attendance.py): office 10:00-19:00,
# late after 10:30, lunch 12-15, check-out from 17:00, < 4 h half day,
# > 9 h overtime at 1.5x, Sunday off. The migration seeds the default shift
# with exactly these, and they apply when no shift row exists at all.
DEFAULT_POLICY = Policy(
    shift_id=None,
    name="General",
    start=time(10, 0),
    end=time(19, 0),
    grace_minutes=(LATE_THRESHOLD_HOUR * 60 + LATE_THRESHOLD_MINUTE) - 10 * 60,
    lunch_start=time(LUNCH_START_HOUR),
    lunch_end=time(LUNCH_END_HOUR),
    checkout_from=time(CHECKOUT_START_HOUR),
    half_day_minutes=HALF_DAY_MINUTES,
    overtime_after_minutes=OVERTIME_THRESHOLD,
    overtime_multiplier=1.5,
    holiday_ot_multiplier=1.5,
    weekly_offs=frozenset(WEEKEND_DAYS),
)


def policy_of(shift: Shift) -> Policy:
    return Policy(
        shift_id=shift.id,
        name=shift.name,
        start=shift.start_time,
        end=shift.end_time,
        grace_minutes=shift.grace_minutes,
        lunch_start=shift.lunch_start,
        lunch_end=shift.lunch_end,
        checkout_from=shift.checkout_from,
        half_day_minutes=shift.half_day_minutes,
        overtime_after_minutes=shift.overtime_after_minutes,
        overtime_multiplier=shift.overtime_multiplier,
        holiday_ot_multiplier=shift.holiday_ot_multiplier,
        weekly_offs=frozenset(int(d) for d in (shift.weekly_offs or [])),
        auto_break_minutes=shift.auto_break_minutes or 0,
        ot_min_minutes=shift.ot_min_minutes or 0,
        ot_round_minutes=shift.ot_round_minutes or 0,
    )


def default_shift(db: Session, entity_id: int | None = None) -> Shift | None:
    """The default shift of an entity (Phase 6 A: e.g. a Friday-Saturday weekend),
    else the company-wide one (entity_id null)."""
    q = db.query(Shift).filter(Shift.is_default == True, Shift.is_active == True)  # noqa: E712
    if entity_id is not None:
        own = q.filter(Shift.entity_id == entity_id).first()
        if own is not None:
            return own
    return q.filter(Shift.entity_id.is_(None)).first()


class ShiftResolver:
    """Policies for many employee-days with a handful of queries (one per
    request: it caches the default shift and each employee's roster)."""

    def __init__(self, db: Session):
        self.db = db
        self._default: Policy | None = None
        self._rosters: dict[int, list[ShiftAssignment]] = {}
        self._policies: dict[int, Policy] = {}
        self._overrides: dict[int, tuple[frozenset, frozenset]] = {}   # employee -> (off, working) dates
        self._agency_shift: dict[int, Shift | None] = {}                # employee -> their agency's default shift
        self._entity_shift: dict[int, Shift | None] = {}                # employee -> their entity's default shift
        self._emp_policies: dict[tuple, Policy] = {}
        self._ramadan: dict[int, dict | None] = {}                      # employee -> their entity's rules, if Ramadan hours apply

    def default(self) -> Policy:
        if self._default is None:
            shift = default_shift(self.db)
            self._default = policy_of(shift) if shift else DEFAULT_POLICY
        return self._default

    def prefetch(self, employee_ids) -> "ShiftResolver":
        ids = [i for i in set(employee_ids) if i not in self._rosters]
        if ids:
            rows = (self.db.query(ShiftAssignment).options(joinedload(ShiftAssignment.shift))
                    .filter(ShiftAssignment.employee_id.in_(ids)).all())
            for i in ids:
                self._rosters[i] = []
            for r in rows:
                self._rosters[r.employee_id].append(r)
            for i in ids:
                self._rosters[i].sort(key=lambda a: (a.start_date, a.id), reverse=True)
            off, work = {i: set() for i in ids}, {i: set() for i in ids}
            for o in self.db.query(WeeklyOffOverride).filter(WeeklyOffOverride.employee_id.in_(ids)).all():
                (off if o.is_off else work)[o.employee_id].add(o.date)
            for i in ids:
                self._overrides[i] = (frozenset(off[i]), frozenset(work[i]))
            from app.models.agency import Agency
            from app.models.employee import Employee
            agency_shift = {}
            for emp_id, shift in (self.db.query(Employee.id, Shift)
                                  .join(Agency, Agency.id == Employee.agency_id)
                                  .join(Shift, Shift.id == Agency.default_shift_id)
                                  .filter(Employee.id.in_(ids)).all()):
                agency_shift[emp_id] = shift
            for i in ids:
                self._agency_shift[i] = agency_shift.get(i)
            # Their entity's default shift (through their site; no site = the default site)
            from app.models.location import Location
            ent_default = {s.entity_id: s for s in self.db.query(Shift).filter(
                Shift.entity_id.isnot(None), Shift.is_default == True, Shift.is_active == True)}  # noqa: E712
            if ent_default:
                loc_entity = dict(self.db.query(Location.id, Location.entity_id).all())
                default_loc = self.db.query(Location.id).filter(Location.is_default == True).scalar()  # noqa: E712
                for emp_id, loc_id in self.db.query(Employee.id, Employee.location_id).filter(Employee.id.in_(ids)):
                    self._entity_shift[emp_id] = ent_default.get(loc_entity.get(loc_id or default_loc))
            # Phase 6 C: Ramadan hours (UAE / Saudi entities with Ramadan dates entered)
            from app.models.org import LegalEntity
            from app.services import gulf_payroll
            ram_ents = [e for e in self.db.query(LegalEntity).filter(LegalEntity.payroll_pack.in_(gulf_payroll.GULF_PACKS))
                        if (e.rules or {}).get("ramadan_periods")]
            ram = {}
            if ram_ents:
                from app.services.india_compliance import rules_of
                by_ent = {e.id: rules_of(e) for e in ram_ents}
                loc_entity = dict(self.db.query(Location.id, Location.entity_id).all())
                default_loc = self.db.query(Location.id).filter(Location.is_default == True).scalar()  # noqa: E712
                for emp_id, loc_id, flag in (self.db.query(Employee.id, Employee.location_id, Employee.ramadan_hours)
                                             .filter(Employee.id.in_(ids))):
                    r = by_ent.get(loc_entity.get(loc_id or default_loc))
                    if r is not None and (r.get("ramadan_applies") == "all" or flag):
                        ram[emp_id] = r
            for i in ids:
                self._ramadan[i] = ram.get(i)
        return self

    def _policy(self, shift: Shift) -> Policy:
        if shift.id not in self._policies:
            self._policies[shift.id] = policy_of(shift)
        return self._policies[shift.id]

    def assignment(self, employee_id: int, day: date) -> ShiftAssignment | None:
        self.prefetch([employee_id])
        for a in self._rosters[employee_id]:
            if a.start_date <= day and (a.end_date is None or a.end_date >= day) and a.shift.is_active:
                return a
        return None

    def policy(self, employee_id: int, day: date) -> Policy:
        a = self.assignment(employee_id, day)
        if a:
            base = self._policy(a.shift)
        else:       # no roster entry: their agency's default shift, their entity's, else the company default
            agency = self._agency_shift.get(employee_id)
            entity = self._entity_shift.get(employee_id)
            base = (self._policy(agency) if agency is not None and agency.is_active
                    else self._policy(entity) if entity is not None else self.default())
        off, work = self._overrides.get(employee_id, (frozenset(), frozenset()))
        p = base
        if off or work:
            key = (employee_id, base.shift_id)
            if key not in self._emp_policies:
                self._emp_policies[key] = replace(base, off_dates=off, work_dates=work)
            p = self._emp_policies[key]
        rules = self._ramadan.get(employee_id)
        if rules is not None:
            p = ramadan_policy(p, day, rules)
        return p

    def is_off(self, employee_id: int, day: date) -> bool:
        return self.policy(employee_id, day).is_off(day)

    def shift_day(self, employee_id: int, local_dt: datetime) -> date:
        """The day whose shift a punch at `local_dt` belongs to: the previous
        calendar day while a night shift that started then is still running
        (or just ended), else the calendar day itself."""
        prev = local_dt.date() - timedelta(days=1)
        p = self.policy(employee_id, prev)
        if local_dt >= p.ends_at(prev) + NIGHT_SHIFT_BUFFER:
            return local_dt.date()
        from app.models.attendance import AttendanceLog
        log = (self.db.query(AttendanceLog)
               .filter(AttendanceLog.employee_id == employee_id, AttendanceLog.date == prev).first())
        if log is not None and log.login_time is not None and log.logout_time is None:
            return prev                    # still in from yesterday's shift: overtime past midnight
        if p.is_night and not p.is_off(prev) and not self._holiday(employee_id, prev):
            return prev                    # a night shift that was worked (its check-in may be missing)
        return local_dt.date()

    def _holiday(self, employee_id: int, day: date) -> bool:
        from app.models.employee import Employee
        from app.services import attendance_status, location_service
        emp = self.db.get(Employee, employee_id)
        loc = location_service.location_for(self.db, emp) if emp is not None else None
        return attendance_status.is_holiday(self.db, day, loc.id if loc else None)


def ramadan_policy(p: Policy, day: date, rules: dict) -> Policy:
    """The shift on a Ramadan day (Phase 6 C): it ends earlier by the entity's
    Ramadan reduction, and overtime starts that much earlier."""
    from app.services import gulf_payroll
    if not gulf_payroll.in_ramadan(day, rules):
        return p
    cut = gulf_payroll.ramadan_minutes(p.overtime_after_minutes, rules)
    if cut <= 0:
        return p
    end = (datetime.combine(day, p.end) - timedelta(minutes=cut)).time()
    return replace(p, name=f"{p.name} (Ramadan)", end=end,
                   overtime_after_minutes=max(0, p.overtime_after_minutes - cut),
                   half_day_minutes=min(p.half_day_minutes, max(0, p.overtime_after_minutes - cut) // 2 or p.half_day_minutes),
                   checkout_from=p.checkout_from if p.is_night or p.checkout_from <= end else end)


def policy_for(db: Session, employee_id: int, day: date) -> Policy:
    return ShiftResolver(db).policy(employee_id, day)


def is_weekly_off(db: Session, employee_id: int, day: date) -> bool:
    return ShiftResolver(db).is_off(employee_id, day)
