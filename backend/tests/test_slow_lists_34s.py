"""34 S: slow lists. The faster statuses_for_range_many / find_exceptions give exactly what the
old ones gave (copied below as the reference), and the paged employee list, the picker, the paged
day view and the paged timesheets answer as before without a page.

    pytest tests/test_slow_lists_34s.py -v
"""
import os

os.environ.setdefault("DATABASE_URL", "sqlite://")
os.environ.setdefault("SECRET_KEY", "unit-test")

import json
import random
from collections import defaultdict
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest
from fastapi import HTTPException
from sqlalchemy import and_, create_engine, or_
from sqlalchemy.orm import defer, sessionmaker
from sqlalchemy.pool import StaticPool

import app.models  # noqa: F401
from app.core.config import settings
from app.core.database import Base
from app.models.attendance import AttendanceLog, AttendancePunch
from app.models.employee import Employee
from app.models.holiday import Holiday
from app.models.leave import LeaveRequest
from app.models.location import Location
from app.models.org import HRScope, LegalEntity
from app.models.shift import Shift, ShiftAssignment, WeeklyOffOverride
from app.models.timesheet import TimeguardReview
from app.routers import attendance as att
from app.routers import employees as emps
from app.routers import timesheets as ts
from app.services import attendance_status, geofence, location_service, org_scope, timeguard
from app.services.attendance_status import (_approved_leaves, _days, _holiday_on, _holidays, employment_window,
                                            live_flags, resolve)
from app.services.shift_service import ShiftResolver

pytestmark = pytest.mark.unit

TODAY = date(2026, 7, 20)
FIRST, LAST = date(2026, 7, 1), date(2026, 7, 31)


def _pin(monkeypatch, local=datetime(2026, 7, 20, 13, 0), tz="Asia/Kolkata"):
    instant = local.replace(tzinfo=ZoneInfo(tz)).astimezone(timezone.utc)
    monkeypatch.setattr(location_service, "utc_now", lambda: instant)


def _shift(name, start, end, **kw):
    base = dict(grace_minutes=15, lunch_start=time(13), lunch_end=time(14), checkout_from=time(17),
                half_day_minutes=240, overtime_after_minutes=540, weekly_offs=[6])
    base.update(kw)
    if end <= start:                       # a night shift: its lunch and check-out after midnight
        base.update(lunch_start=time(2), lunch_end=time(2, 30), checkout_from=time(5))
    return Shift(name=name, start_time=start, end_time=end, **base)


@pytest.fixture
def org(monkeypatch):
    """Three sites in two entities, shifts, a roster, weekly-off swaps, leaves, holidays, a month of
    varied attendance and punches; "today" is Mon 20 Jul 2026 13:00."""
    _pin(monkeypatch)
    rnd = random.Random(34)
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine)()
    india = LegalEntity(name="ABC India", country="IN", currency="INR", timezone="Asia/Kolkata", weekend_days=[6],
                        payroll_pack="india", registration={}, is_default=True,
                        rules={"factory": True, "ot_requires_approval": True})
    uae = LegalEntity(name="ABC FZE", country="AE", currency="AED", timezone="Asia/Dubai", weekend_days=[4],
                      payroll_pack="uae", registration={},
                      rules={"ramadan_periods": [{"start": "2026-07-08", "end": "2026-07-15"}],
                             "midday_ban_mode": "refuse"})
    db.add_all([india, uae])
    db.flush()
    pune = Location(name="Pune plant", timezone="Asia/Kolkata", is_default=True, is_active=True, entity_id=india.id,
                    is_factory=True)
    chennai = Location(name="Chennai", timezone="Asia/Kolkata", is_active=True, entity_id=india.id)
    dubai = Location(name="Jebel Ali", timezone="Asia/Dubai", is_active=True, entity_id=uae.id)
    db.add_all([pune, chennai, dubai])
    db.flush()
    general = _shift("General", time(9), time(18), is_default=True)
    early = _shift("Early", time(6), time(15), grace_minutes=5)
    night = _shift("Night", time(22), time(6))
    gulf = _shift("Gulf day", time(7), time(16), entity_id=uae.id, is_default=True, weekly_offs=[4])
    db.add_all([general, early, night, gulf])
    db.flush()
    sites = [pune, chennai, dubai, None]
    people = []
    hr = Employee(name="Group HR", email="hr@x.test", hashed_password="x", role="admin", location_id=pune.id)
    boss = Employee(name="Boss Mehta", email="boss@x.test", hashed_password="x", role="manager",
                    location_id=pune.id, phone="+919800000001")
    uae_hr = Employee(name="Layla HR", email="layla@x.test", hashed_password="x", role="admin", location_id=dubai.id)
    db.add_all([hr, boss, uae_hr])
    db.flush()
    db.add(HRScope(employee_id=uae_hr.id, entity_id=uae.id))
    for i in range(36):
        loc = sites[i % 4]
        e = Employee(name=f"Worker {i:02d}", email=f"w{i}@x.test", hashed_password="x", role="employee",
                     location_id=loc.id if loc else None, employee_code=f"E{i:03d}", department=["Assembly", "Paint"][i % 2],
                     outdoor=(loc is dubai and i % 3 == 0), ramadan_hours=(i % 5 == 0),
                     reporting_manager_id=boss.id if i < 6 else None, is_active=(i != 35),
                     phone=f"+9198{i:08d}" if i % 2 else None,
                     join_date=datetime(2026, 7, 10) if i == 7 else datetime(2025, 1, 1))
        if i == 9:
            e.last_working_day = date(2026, 7, 12)
        people.append(e)
    db.add_all(people)
    db.flush()
    db.add_all([ShiftAssignment(employee_id=people[1].id, shift_id=early.id, start_date=date(2026, 7, 6),
                                end_date=date(2026, 7, 19)),
                ShiftAssignment(employee_id=people[5].id, shift_id=night.id, start_date=date(2026, 6, 1)),
                ShiftAssignment(employee_id=people[13].id, shift_id=early.id, start_date=date(2026, 7, 15))])
    db.add_all([WeeklyOffOverride(employee_id=people[2].id, date=date(2026, 7, 5), is_off=False),
                WeeklyOffOverride(employee_id=people[2].id, date=date(2026, 7, 8), is_off=True),
                WeeklyOffOverride(employee_id=people[6].id, date=date(2026, 7, 22), is_off=True)])
    db.add_all([Holiday(date=date(2026, 7, 3), name="Founders' day"),
                Holiday(date=date(2026, 7, 3), name="Second name, same day"),
                Holiday(date=date(2026, 7, 17), name="Chennai only", location_id=chennai.id),
                Holiday(date=date(2026, 7, 17), name="Pune only", location_id=pune.id)])

    def leave(e, kind, s, en, lop=0, half=None, status="approved"):
        db.add(LeaveRequest(employee_id=e.id, leave_type=kind, start_date=s, end_date=en, days_requested=1,
                            is_lop=lop > 0, lop_days=lop, status=status, half_day=half))
    leave(people[3], "casual", date(2026, 7, 6), date(2026, 7, 8))
    leave(people[4], "sick", date(2026, 7, 13), date(2026, 7, 17), lop=2)
    leave(people[8], "earned", date(2026, 7, 21), date(2026, 7, 24))
    leave(people[10], "casual", date(2026, 7, 9), date(2026, 7, 9), half="first")
    leave(people[11], "sick", date(2026, 7, 14), date(2026, 7, 14), half="second")
    leave(people[12], "short", date(2026, 7, 15), date(2026, 7, 15))
    leave(people[14], "wfh", date(2026, 7, 1), date(2026, 7, 3))
    leave(people[15], "casual", date(2026, 7, 2), date(2026, 7, 2), status="pending")
    leave(people[16], "comp_off", date(2026, 7, 10), date(2026, 7, 10))
    db.flush()

    uid = 0
    for e in people:
        for d in _days(FIRST, TODAY):
            if rnd.random() < 0.18:
                continue                                   # absent (or a weekly off)
            if (e is people[4] and d >= date(2026, 7, 13)) or (e is people[14] and d <= date(2026, 7, 3)):
                continue                                   # away on their leave
            tz_day = datetime.combine(d, time(rnd.choice([5, 6, 8, 9, 9, 10, 11, 14, 22]), rnd.randint(0, 59)))
            out = tz_day + timedelta(minutes=rnd.choice([120, 300, 480, 540, 600, 720, 840]))
            log = AttendanceLog(employee_id=e.id, date=d, login_time=tz_day,
                                logout_time=None if (rnd.random() < 0.1 or d == TODAY) else out,
                                active_minutes=rnd.choice([0, 0, 0, 200, 600]),
                                worked_minutes=rnd.choice([None, None, 300, 560]),
                                is_holiday=rnd.random() < 0.03, is_late=rnd.random() < 0.5)
            db.add(log)
            db.flush()
            for k in range(rnd.randint(0, 4)):
                uid += 1
                when = tz_day + timedelta(minutes=k * rnd.choice([1, 30, 200]))
                lat = 18.5 + rnd.random() * (2 if rnd.random() < 0.3 else 0.001)
                db.add(AttendancePunch(
                    employee_id=e.id, log_id=log.id, punched_at=when,
                    kind=rnd.choice(["in", "out", "break_start", "break_end"]), source="phone",
                    lat=lat if rnd.random() < 0.5 else None, lng=73.8 if rnd.random() < 0.5 else None,
                    face_score=rnd.choice([None, 0.4, 0.9]), flagged=rnd.random() < 0.2,
                    flag_codes=rnd.choice([None, "geofence", "liveness,clock", "other_site", "induction"]),
                    flag_reason=rnd.choice([None, "outside"]), offline=rnd.random() < 0.2,
                    captured_at=(when - timedelta(hours=rnd.choice([1, 20]))).replace(tzinfo=timezone.utc),
                    client_uuid=f"u{uid}", created_at=when))
    db.flush()
    some = db.query(AttendanceLog).filter(AttendanceLog.logout_time.is_(None), AttendanceLog.date < TODAY).first()
    db.add(TimeguardReview(key=f"noout:{some.id}", employee_id=some.employee_id, status="ok", reviewed_by=hr.id))
    db.commit()
    ns = dict(db=db, hr=hr, boss=boss, uae_hr=uae_hr, people=people, pune=pune, chennai=chennai, dubai=dubai)
    yield type("Org", (), ns)
    db.close()
    engine.dispose()


# ── the reference: the code before 34 S, as it was ───────────────────────────

def old_statuses_for_range_many(db, employees, start, end):
    ids = [e.id for e in employees]
    if not ids:
        return {}
    logs = {i: {} for i in ids}
    for l in (db.query(AttendanceLog).options(defer(AttendanceLog.apps_used))
              .filter(AttendanceLog.employee_id.in_(ids), AttendanceLog.date >= start, AttendanceLog.date <= end)):
        logs[l.employee_id][l.date] = l
    shifts = ShiftResolver(db).prefetch(ids)
    leaves = _approved_leaves(db, ids, start, end, shifts)
    holidays = _holidays(db, start, end)
    default = location_service.default_location(db)
    days = list(_days(start, end))
    now_by_tz = {}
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
        out[emp.id] = {
            d: (resolve(d, own_logs.get(d), holiday=_holiday_on(holidays, d, loc_id),
                        leave=own_leaves.get(d), now_local=now_local,
                        policy=shifts.policy(emp.id, d), joined=joined, left=left), own_logs.get(d))
            for d in days
        }
    return out


def old_find_exceptions(db, employee_ids, start, end, today, status="open"):
    from app.services import gulf_payroll, india_compliance
    _exc, _hm = timeguard._exc, timeguard._hm
    q = (db.query(AttendanceLog).options(defer(AttendanceLog.apps_used))
         .filter(AttendanceLog.date >= start, AttendanceLog.date <= end))
    if employee_ids is not None:
        q = q.filter(AttendanceLog.employee_id.in_(employee_ids or [-1]))
    logs = q.order_by(AttendanceLog.employee_id, AttendanceLog.date).all()
    if not logs:
        return []
    emp_ids = sorted({l.employee_id for l in logs})
    employees = {e.id: e for e in db.query(Employee).filter(Employee.id.in_(emp_ids)).all()}
    punches = defaultdict(list)
    pq = (db.query(AttendancePunch).join(AttendanceLog, AttendanceLog.id == AttendancePunch.log_id)
          .filter(AttendanceLog.date >= start, AttendanceLog.date <= end)
          .filter(or_(AttendancePunch.flagged == True, AttendancePunch.offline == True,  # noqa: E712
                      AttendancePunch.face_score < timeguard.LOW_FACE,
                      and_(AttendancePunch.lat.isnot(None), AttendancePunch.lng.isnot(None)),
                      AttendancePunch.kind.in_(("break_start", "break_end")))))
    if employee_ids is not None:
        pq = pq.filter(AttendanceLog.employee_id.in_(employee_ids or [-1]))
    for p in pq.order_by(AttendancePunch.punched_at, AttendancePunch.id):
        punches[p.log_id].append(p)
    shifts = ShiftResolver(db).prefetch(emp_ids)
    out = []
    late_days = defaultdict(list)
    factory_rules, approved, ban_rules = {}, {}, {}
    factory_ids = []
    ent_by_site = {}
    for emp_id in emp_ids:
        emp = employees.get(emp_id)
        if emp is not None and emp.location_id not in ent_by_site:
            ent_by_site[emp.location_id] = org_scope.entity_of(db, emp)
        ent = ent_by_site[emp.location_id] if emp is not None else None
        if emp is not None and emp.outdoor and gulf_payroll.is_gulf(ent):
            r = india_compliance.rules_of(ent)
            if r.get("midday_ban_mode", "off") != "off":
                ban_rules[emp_id] = r
        if emp is not None and india_compliance.factory_for(db, emp, ent):
            factory_rules[emp_id] = india_compliance.rules_of(ent)
            if factory_rules[emp_id].get("ot_requires_approval"):
                factory_ids.append(emp_id)
    if factory_ids:
        approved = india_compliance.approved_ot_hours_many(db, factory_ids, start, end)
    for log in logs:
        emp = employees.get(log.employee_id)
        if emp is None:
            continue
        day = log.date
        policy = shifts.policy(emp.id, day)
        day_punches = punches.get(log.id, [])
        for p in day_punches:
            what = f"{_hm(p.punched_at)} {p.kind.replace('_', ' ')}"
            if p.flagged:
                codes = p.flag_codes.split(",") if p.flag_codes else ["geofence"]
                for code in codes:
                    rule = timeguard.FLAG_RULES.get(code)
                    if rule:
                        out.append(_exc(rule, f"{timeguard.KEY_PREFIX[rule]}:{p.id}", emp, day,
                                        f"{what}: {p.flag_reason or 'outside the site'}"))
            if p.offline and p.captured_at is not None and p.created_at is not None:
                taken = p.captured_at.replace(tzinfo=None) if p.captured_at.tzinfo is None \
                    else p.captured_at.astimezone(timezone.utc).replace(tzinfo=None)
                hours = (p.created_at - taken).total_seconds() / 3600
                if hours > timeguard.LATE_SYNC_HOURS:
                    out.append(_exc("late_sync", f"sync:{p.id}", emp, day,
                                    f"{what} taken offline, sent {hours:.0f} h later"))
            if p.face_score is not None and p.face_score < timeguard.LOW_FACE:
                out.append(_exc("low_face_score", f"face:{p.id}", emp, day,
                                f"{_hm(p.punched_at)} {p.kind.replace('_', ' ')} accepted with a face match of {p.face_score:.2f}"))
        gps = [p for p in day_punches if p.lat is not None and p.lng is not None]
        for a, b in zip(gps, gps[1:]):
            metres = geofence.haversine_m(a.lat, a.lng, b.lat, b.lng)
            seconds = max(60.0, (b.punched_at - a.punched_at).total_seconds())
            kmh = metres / 1000 / (seconds / 3600)
            if metres > timeguard.TRAVEL_MIN_M and kmh > timeguard.TRAVEL_MAX_KMH:
                out.append(_exc("impossible_travel", f"travel:{b.id}", emp, day,
                                f"{geofence.fmt_distance(metres)} between {_hm(a.punched_at)} and {_hm(b.punched_at)} "
                                f"(about {kmh:.0f} km/h)"))
        start_at = policy.at(day, policy.start)
        if log.login_time and log.login_time < start_at - timedelta(hours=timeguard.EARLY_HOURS):
            out.append(_exc("off_shift", f"early:{log.id}", emp, day,
                            f"Checked in at {_hm(log.login_time)}; the {policy.name} shift starts at {_hm(start_at)}"))
        ends = policy.ends_at(day)
        if log.logout_time and log.logout_time > ends + timedelta(hours=timeguard.LATE_HOURS):
            out.append(_exc("off_shift", f"lateout:{log.id}", emp, day,
                            f"Checked out at {_hm(log.logout_time)}; the {policy.name} shift ends at {_hm(ends)}"))
        is_late, _, overtime = live_flags(log, policy) if log.login_time else (False, False, 0)
        if overtime >= timeguard.OVERTIME_SPIKE_MIN:
            out.append(_exc("overtime_spike", f"ot:{log.id}", emp, day,
                            f"{overtime // 60} h {overtime % 60:02d} m overtime"))
        rules = factory_rules.get(emp.id)
        if rules is not None:
            for b in india_compliance.day_breaches(log, rules):
                out.append(_exc("factory_limit", f"factory:{b['rule']}:{log.id}", emp, day, b["text"].capitalize()))
            if emp.id in approved and overtime > 0:
                extra = overtime - int(round(approved[emp.id].get(day, 0.0) * 60))
                if extra > 0:
                    out.append(_exc("unapproved_ot", f"unapproved_ot:{log.id}", emp, day,
                                    f"{extra // 60} h {extra % 60:02d} m overtime not approved before; not paid"))
        if emp.id in ban_rules and log.login_time:
            w = gulf_payroll.ban_window(ban_rules[emp.id], day)
            if w is not None:
                ws, we = w
                out_at = log.logout_time or (log.login_time if day < today else None)
                worked_through = log.login_time < we and (out_at is None or out_at > ws)
                breaks = [p for p in day_punches if p.kind in ("break_start", "break_end")]
                covered = any(a.kind == "break_start" and b.kind == "break_end" and a.punched_at <= ws
                              and b.punched_at >= we for a, b in zip(breaks, breaks[1:]))
                if worked_through and not covered:
                    out.append(_exc("midday_ban", f"ban:{log.id}", emp, day,
                                    f"Outdoor worker on duty {ws:%H:%M}–{we:%H:%M} (midday ban), "
                                    f"checked in {_hm(log.login_time)}"))
        if is_late:
            late_days[(emp.id, day.year, day.month)].append(day)
        if log.login_time and not log.logout_time and day < today:
            out.append(_exc("missing_checkout", f"noout:{log.id}", emp, day,
                            f"Checked in at {_hm(log.login_time)} and never checked out"))
    for (emp_id, y, m), days in late_days.items():
        if len(days) >= timeguard.lateness_days():
            out.append(_exc("repeated_lateness", f"lateness:{emp_id}:{y}-{m:02d}", employees[emp_id], max(days),
                            f"Late on {len(days)} days in {date(y, m, 1):%B %Y} "
                            f"({settings.LATE_ALLOWED_PER_MONTH} allowed): "
                            + ", ".join(f"{d:%d %b}" for d in sorted(days))))
    out.extend(timeguard.camera_down_exceptions(db, employee_ids, start, end, {l.employee_id: l for l in logs}, logs))
    reviews = {r.key: r for r in db.query(TimeguardReview)
               .filter(TimeguardReview.key.in_([e["key"] for e in out])).all()} if out else {}
    for e in out:
        r = reviews.get(e["key"])
        e["review"] = ({"status": r.status, "note": r.note, "by": r.reviewer.name if r.reviewer else None,
                        "at": r.reviewed_at.isoformat()} if r else None)
    if status == "open":
        out = [e for e in out if e["review"] is None]
    out.sort(key=lambda e: (timeguard.SEVERITY_ORDER[e["severity"]], e["date"], e["employee_name"] or ""))
    return out


def _flat(by_person):
    return {(emp, d): (vars(st), getattr(st.leave, "half", None), log.id if log else None)
            for emp, days in by_person.items() for d, (st, log) in days.items()}


# ── the same answers ─────────────────────────────────────────────────────────

def test_statuses_for_range_many_is_unchanged(org):
    db = org.db
    everyone = db.query(Employee).order_by(Employee.id).all()
    old = old_statuses_for_range_many(db, everyone, FIRST, LAST)
    db.expire_all()
    new = attendance_status.statuses_for_range_many(db, everyone, FIRST, LAST)
    assert _flat(new) == _flat(old)
    seen = {v[0]["status"] for v in _flat(old).values()}
    # the data reaches the rules that matter (so the comparison means something)
    assert {"present", "late", "half_day", "absent", "weekend", "holiday", "upcoming", "casual_leave",
            "unpaid_leave", "wfh", "not_joined", "left"} <= seen
    # one person and a part of the month too
    one = everyone[5]
    assert _flat(attendance_status.statuses_for_range_many(db, [one], date(2026, 7, 4), date(2026, 7, 9))) == \
        _flat(old_statuses_for_range_many(db, [one], date(2026, 7, 4), date(2026, 7, 9)))
    assert attendance_status.statuses_for_range_many(db, [], FIRST, LAST) == {}


def _without_58(rows):
    """58 added the overtime minutes and the late days for the Attendance Agent; the rest must not change."""
    return [{k: v for k, v in e.items() if k not in ("minutes", "days")} for e in rows]


@pytest.mark.parametrize("status", ["open", "all"])
def test_find_exceptions_is_unchanged(org, status):
    db = org.db
    old = old_find_exceptions(db, None, FIRST, TODAY, TODAY, status)
    db.expire_all()
    new = _without_58(timeguard.find_exceptions(db, None, FIRST, TODAY, TODAY, status))
    assert json.dumps(new, sort_keys=True, default=str) == json.dumps(old, sort_keys=True, default=str)
    rules = {e["rule"] for e in old}
    assert {"outside_geofence", "impossible_travel", "off_shift", "overtime_spike", "missing_checkout",
            "low_face_score", "spoof_suspected", "late_sync", "factory_limit", "midday_ban"} <= rules
    ids = [p.id for p in org.people[:9]]
    assert _without_58(timeguard.find_exceptions(db, ids, FIRST, TODAY, TODAY, status)) == \
        old_find_exceptions(db, ids, FIRST, TODAY, TODAY, status)
    assert timeguard.find_exceptions(db, [], FIRST, TODAY, TODAY, status) == []


# ── the employee list and the picker ─────────────────────────────────────────

def _body(resp):
    return json.loads(resp.body)


def test_employee_list_without_a_page_is_as_before(org):
    db = org.db
    out = json.loads(emps.list_employees(db=db, current_user=org.hr).body)
    assert isinstance(out, list) and len(out) == 38               # 39 people, one inactive
    assert len(json.loads(emps.list_employees(include_inactive=True, db=db, current_user=org.hr).body)) == 39


def test_employee_list_pages_searches_and_filters(org):
    db = org.db
    p1 = _body(emps.list_employees(page=1, size=10, db=db, current_user=org.hr))
    assert p1["total"] == 38 and len(p1["items"]) == 10 and p1["page"] == 1
    assert p1["role_counts"] == {"admin": 2, "manager": 1, "employee": 35}
    p4 = _body(emps.list_employees(page=4, size=10, db=db, current_user=org.hr))
    assert len(p4["items"]) == 8
    names = [e["name"] for p in range(1, 5) for e in _body(emps.list_employees(page=p, size=10, db=db,
                                                                                current_user=org.hr))["items"]]
    assert names == sorted(names) and len(set(names)) == 38
    found = _body(emps.list_employees(page=1, q="e01", db=db, current_user=org.hr))
    assert [e["employee_code"] for e in found["items"]] == [f"E{i:03d}" for i in range(10, 20)]
    assert _body(emps.list_employees(page=1, q="100%", db=db, current_user=org.hr))["total"] == 0
    at_pune = _body(emps.list_employees(page=1, size=200, location_id=org.pune.id, db=db, current_user=org.hr))
    assert {e["location_id"] for e in at_pune["items"]} == {org.pune.id, None}    # no site = the default site
    gone = _body(emps.list_employees(page=1, status_filter="inactive", db=db, current_user=org.hr))
    assert [e["name"] for e in gone["items"]] == ["Worker 35"]
    assert _body(emps.list_employees(page=1, include_inactive=True, db=db, current_user=org.hr))["total"] == 39


def test_scoped_hr_pages_only_their_entity(org):
    db = org.db
    org_scope.apply(db, org.uae_hr)
    out = _body(emps.list_employees(page=1, size=200, db=db, current_user=org.uae_hr))
    assert out["total"] == len(out["items"]) == 10                  # 9 at Jebel Ali + Layla herself
    assert {e["location_id"] for e in out["items"]} == {org.dubai.id}
    assert sum(out["role_counts"].values()) == 10
    picked = emps.pick_employees(q="worker", limit=50, db=db, current_user=org.uae_hr)
    assert {p["location_id"] for p in picked} == {org.dubai.id} and all(p["currency"] == "AED" for p in picked)


def test_pick_is_light_and_searches(org):
    db = org.db
    newest = emps.pick_employees(db=db, current_user=org.hr)
    names = [p["name"] for p in newest]
    assert len(newest) == 38 and names == sorted(names)   # nothing typed: up to 200 by name, active only
    assert set(newest[0]) == {"id", "name", "employee_code", "department", "designation", "role", "is_active",
                              "email", "location_id", "entity_id", "currency", "join_date"}
    everyone = emps.pick_employees(everyone=True, db=db, current_user=org.hr)
    assert len(everyone) == 38 and [p["name"] for p in everyone] == sorted(p["name"] for p in everyone)
    with pytest.raises(HTTPException):
        emps.pick_employees(everyone=True, db=db, current_user=org.boss)
    assert [p["name"] for p in emps.pick_employees(q="worker 0", db=db, current_user=org.hr)] == \
        [f"Worker {i:02d}" for i in range(10)]
    assert [p["name"] for p in emps.pick_employees(q="E012", db=db, current_user=org.hr)] == ["Worker 12"]
    mgrs = emps.pick_employees(roles="admin,manager", db=db, current_user=org.hr)
    assert {p["name"] for p in mgrs} == {"Group HR", "Boss Mehta", "Layla HR"}
    gone = org.people[35]
    assert emps.pick_employees(q="Worker 35", db=db, current_user=org.hr) == []
    assert [p["name"] for p in emps.pick_employees(q="Worker 35", include_inactive=True, db=db,
                                                   current_user=org.hr)] == ["Worker 35"]
    chosen = emps.pick_employees(ids=f"{gone.id},{org.people[0].id},x", db=db, current_user=org.hr)
    assert {p["id"] for p in chosen} == {gone.id, org.people[0].id}
    phones = emps.pick_employees(with_phone=True, limit=50, db=db, current_user=org.hr)
    assert phones and all(p["phone"] for p in phones)


def test_pick_for_a_manager_is_their_team_and_refused_to_staff(org):
    db = org.db
    team = emps.pick_employees(limit=50, db=db, current_user=org.boss)
    assert {p["name"] for p in team} == {f"Worker {i:02d}" for i in range(6)}
    assert emps.pick_employees(ids=str(org.people[20].id), db=db, current_user=org.boss) == []
    with pytest.raises(HTTPException) as err:
        emps.pick_employees(db=db, current_user=org.people[20])
    assert err.value.status_code == 403


# ── the day view and the timesheets, paged ───────────────────────────────────

def _counts_of(rows):
    return att._day_counts(rows)


def test_daily_punches_page_counts_match_the_full_day(org):
    db = org.db
    day = date(2026, 7, 14)
    full = att.get_daily_punches(day=day, db=db, current_user=org.hr)
    assert "total" not in full                                      # without a page: as before
    paged = att.get_daily_punches(day=day, db=db, current_user=org.hr, page=1, size=7)
    assert paged["total"] == len(full["punches"]) and paged["count"] == 7
    assert paged["counts"] == _counts_of(full["punches"])
    rows = [r for p in range(1, 7) for r in att.get_daily_punches(day=day, db=db, current_user=org.hr,
                                                                    page=p, size=7)["punches"]]
    assert rows == full["punches"]                                  # the same rows, in the same order
    late = att.get_daily_punches(day=day, db=db, current_user=org.hr, page=1, size=100, status="late")
    assert late["total"] == paged["counts"]["late"] and all(r["is_late"] for r in late["punches"])
    absent = att.get_daily_punches(day=day, db=db, current_user=org.hr, page=1, size=100, status="absent")
    assert {r["status"] for r in absent["punches"]} <= {"absent"} and absent["total"] == paged["counts"]["absent"]
    dubai = att.get_daily_punches(day=day, db=db, current_user=org.hr, page=1, location_id=org.dubai.id)
    assert {r["location"] for r in dubai["punches"]} == {"Jebel Ali"}
    found = att.get_daily_punches(day=day, db=db, current_user=org.hr, page=1, q="e00")
    assert {r["name"] for r in found["punches"]} == {f"Worker {i:02d}" for i in range(10)} - {"Worker 07"} | \
        ({"Worker 07"} if any(r["name"] == "Worker 07" for r in full["punches"]) else set())
    mine = att.get_daily_punches(day=day, db=db, current_user=org.people[3], page=1)
    assert [r["employee_id"] for r in mine["punches"]] == [org.people[3].id] and mine["total"] == 1


def test_big_day_is_kept_until_something_changes(org, monkeypatch):
    db = org.db
    day = date(2026, 7, 14)
    monkeypatch.setattr(att, "DAY_CACHE_MIN", 1)
    att._DAY_CACHE.clear()
    worked = []
    real = att._day_pairs
    monkeypatch.setattr(att, "_day_pairs", lambda *a: worked.append(1) or real(*a))
    first = att.get_daily_punches(day=day, db=db, current_user=org.hr, page=1, size=5)
    again = att.get_daily_punches(day=day, db=db, current_user=org.hr, page=2, size=5)
    assert len(worked) == 1 and again["counts"] == first["counts"]
    absent = att.get_daily_punches(day=day, db=db, current_user=org.hr, page=1, size=100, status="absent")
    who = absent["punches"][0]["employee_id"]
    db.add(AttendanceLog(employee_id=who, date=day, login_time=datetime.combine(day, time(9, 0))))
    db.commit()
    after = att.get_daily_punches(day=day, db=db, current_user=org.hr, page=1, size=5)
    assert len(worked) == 2 and after["counts"]["absent"] == first["counts"]["absent"] - 1
    monkeypatch.setattr(att, "DAY_CACHE_MIN", 10_000)
    assert att.get_daily_punches(day=day, db=db, current_user=org.hr, page=1, size=5)["counts"] == after["counts"]
    monkeypatch.setattr(att, "DAY_CACHE_MIN", 1)
    org_scope.apply(db, org.uae_hr)                                 # a scoped HR has a day of their own
    theirs = att.get_daily_punches(day=day, db=db, current_user=org.uae_hr, page=1, size=5)
    assert len(worked) == 4 and theirs["total"] == 10
    att._DAY_CACHE.clear()


def test_today_paged(org):
    db = org.db
    every = att.get_today_attendance(db=db, current_user=org.hr)
    out = json.loads(att.get_today_attendance(db=db, current_user=org.hr, page=1, size=5).body)
    assert out["total"] == len(every) and len(out["items"]) == 5
    assert out["counts"]["checked_in"] == sum(1 for l in every if l.login_time)
    at_dubai = json.loads(att.get_today_attendance(db=db, current_user=org.hr, location_id=org.dubai.id,
                                                   page=1, size=100).body)
    ids = {p.id for p in org.people if p.location_id == org.dubai.id}
    assert {i["employee_id"] for i in at_dubai["items"]} <= ids and at_dubai["total"] == len(at_dubai["items"])


def test_timesheets_page_is_the_same_rows(org, monkeypatch):
    db = org.db
    full = ts.month_timesheets(2026, 6, db=db, current_user=org.hr)
    assert "total" not in full
    pages = [ts.month_timesheets(2026, 6, db=db, current_user=org.hr, page=p, size=10) for p in range(1, 5)]
    assert pages[0]["total"] == len(full["rows"]) == 38
    assert [r for p in pages for r in p["rows"]] == full["rows"]
    found = ts.month_timesheets(2026, 7, db=db, current_user=org.hr, page=1, q="E00")
    assert {r["name"] for r in found["rows"]} == {f"Worker {i:02d}" for i in range(10)}
    july = ts.month_timesheets(2026, 7, db=db, current_user=org.hr)
    first = ts.month_timesheets(2026, 7, db=db, current_user=org.hr, page=1, size=50)
    assert first["rows"] == july["rows"]
