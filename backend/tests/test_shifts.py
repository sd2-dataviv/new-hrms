"""Shifts, the roster and the per-shift attendance policy (Phase 1).

In-process unit tests on a throwaway in-memory SQLite DB, with the clock pinned
through location_service.utc_now(), like test_attendance_timing.py.

    pytest tests/test_shifts.py -v
"""

import os

os.environ.setdefault("DATABASE_URL", "sqlite://")
os.environ.setdefault("SECRET_KEY", "unit-test")

from datetime import date, datetime, time, timezone
from zoneinfo import ZoneInfo

import pytest
from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import app.models  # noqa: F401
from app.core.database import Base
from app.models.attendance import AttendanceLog
from app.models.employee import Employee
from app.models.leave import LeaveRequest
from app.models.location import Location
from app.models.shift import Shift
from app.routers import attendance as attendance_router
from app.routers import leaves as leaves_router
from app.routers import shifts as shifts_router
from app.schemas.attendance import AttendanceDayEdit, AttendanceLogCreate
from app.services import location_service, payroll_service
from app.services.attendance_punch import attendance_flags, record_sighting
from app.services.attendance_status import statuses_for_day, statuses_for_range
from app.services.shift_service import DEFAULT_POLICY, ShiftResolver, policy_for

pytestmark = pytest.mark.unit

KOLKATA = "Asia/Kolkata"
MONDAY = date(2026, 10, 12)
WEDNESDAY = date(2026, 10, 14)
THURSDAY = date(2026, 10, 15)
SATURDAY = date(2026, 10, 17)


def at(hh, mm=0, day=WEDNESDAY):
    return datetime(day.year, day.month, day.day, hh, mm)


def hm(s: str) -> time:
    return time.fromisoformat(s)


@pytest.fixture
def db():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    session.add(Location(name="Head Office", timezone=KOLKATA, is_default=True, is_active=True))
    session.commit()
    yield session
    session.close()
    engine.dispose()


def general(db) -> Shift:
    """The migration's seed: the old hard-coded rules as the default shift."""
    s = Shift(name="General", start_time=hm("10:00"), end_time=hm("19:00"), grace_minutes=30,
              lunch_start=hm("12:00"), lunch_end=hm("15:00"), checkout_from=hm("17:00"),
              half_day_minutes=240, overtime_after_minutes=540, overtime_multiplier=1.5,
              holiday_ot_multiplier=1.5, weekly_offs=[6], is_default=True, is_active=True)
    db.add(s)
    db.commit()
    return s


def shift_in(**kw) -> shifts_router.ShiftIn:
    base = dict(name="Early", start_time="07:00", end_time="16:00", grace_minutes=10,
                lunch_start="11:00", lunch_end="13:00", checkout_from="14:00",
                half_day_minutes=240, overtime_after_minutes=480, overtime_multiplier=2.0,
                weekly_offs=[5, 6])
    base.update(kw)
    return shifts_router.ShiftIn(**base)


NIGHT = dict(name="Night", start_time="22:00", end_time="06:00", grace_minutes=15,
             lunch_start="01:00", lunch_end="02:00", checkout_from="04:00",
             half_day_minutes=240, overtime_after_minutes=480, weekly_offs=[6])


def make_employee(db, name, role="employee", salary=0.0):
    emp = Employee(name=name, email=f"{name.lower()}@example.test", hashed_password="x", role=role,
                   monthly_salary=salary)
    db.add(emp)
    db.commit()
    return emp


@pytest.fixture
def admin(db):
    return make_employee(db, "Admin", role="admin")


@pytest.fixture
def alice(db):
    return make_employee(db, "Alice")


@pytest.fixture
def bob(db):
    return make_employee(db, "Bob")


@pytest.fixture
def clock(monkeypatch):
    def set_now(local_dt: datetime, tz: str = KOLKATA):
        instant = local_dt.replace(tzinfo=ZoneInfo(tz)).astimezone(timezone.utc)
        monkeypatch.setattr(location_service, "utc_now", lambda: instant)
    return set_now


def create(db, admin, **kw):
    return shifts_router.create_shift(shift_in(**kw), request=None, db=db, current_user=admin)


def assign(db, admin, shift_id, emps, start, end=None):
    return shifts_router.assign_shift(
        shifts_router.AssignIn(employee_ids=[e.id for e in emps], shift_id=shift_id, start_date=start, end_date=end),
        request=None, db=db, current_user=admin)


def log_for(db, emp, day=WEDNESDAY):
    return db.query(AttendanceLog).filter_by(employee_id=emp.id, date=day).one()


# ── The default shift keeps the old behaviour ────────────────────────────────

def test_without_any_shift_row_the_old_rules_apply(db, alice):
    p = policy_for(db, alice.id, WEDNESDAY)
    assert p == DEFAULT_POLICY
    assert (p.start, p.grace_minutes, p.late_after(WEDNESDAY)) == (hm("10:00"), 30, at(10, 30))


def test_seeded_general_shift_judges_exactly_like_the_constants(db, alice):
    general(db)
    p = policy_for(db, alice.id, WEDNESDAY)
    assert p.shift_id is not None and p.name == "General"
    for login, logout in [(at(10, 30), at(19, 0)), (at(10, 31), at(14, 0)), (at(9, 0), at(20, 30))]:
        assert attendance_flags(WEDNESDAY, login, logout, 0, False, p) == attendance_flags(WEDNESDAY, login, logout, 0, False)
    assert p.is_off(date(2026, 10, 18)) and not p.is_off(SATURDAY)


def test_editing_the_default_shift_grace_changes_the_late_mark(db, admin, alice, clock):
    g = general(db)
    clock(at(10, 40))
    assert record_sighting(db, alice)["status"] == "late"
    shifts_router.update_shift(g.id, shifts_router.ShiftUpdate(grace_minutes=45), request=None, db=db, current_user=admin)
    # status is derived on read, so the same punch is now on time
    assert statuses_for_day(db, [alice], WEDNESDAY)[alice.id].status == "present"


# ── Roster ───────────────────────────────────────────────────────────────────

def test_rostered_shift_sets_windows_late_mark_and_weekly_offs(db, admin, alice, bob, clock):
    general(db)
    early = create(db, admin)
    assign(db, admin, early["id"], [alice], MONDAY)

    clock(at(7, 11))
    r = record_sighting(db, alice)
    assert (r["punch"], r["status"], r["shift"]) == ("check_in", "late", "Early")   # 07:00 + 10 min grace
    clock(at(11, 30))
    assert record_sighting(db, alice)["punch"] == "lunch"
    clock(at(14, 5))
    assert record_sighting(db, alice)["punch"] == "check_out"

    clock(at(12, 0, day=SATURDAY))
    st = statuses_for_day(db, [alice, bob], SATURDAY)
    assert st[alice.id].status == "weekend"            # Early: Saturday off
    assert st[bob.id].status == "not_checked_in"       # General: Saturday is a working day


def test_roster_takes_effect_from_its_start_date_and_latest_start_wins(db, admin, alice):
    general(db)
    early = create(db, admin)
    night = create(db, admin, **NIGHT)
    assign(db, admin, early["id"], [alice], date(2026, 10, 13))                       # open-ended
    assign(db, admin, night["id"], [alice], date(2026, 10, 15), date(2026, 10, 16))   # two nights

    names = {d: policy_for(db, alice.id, d).name for d in
             [date(2026, 10, 12), date(2026, 10, 13), date(2026, 10, 15), date(2026, 10, 16), date(2026, 10, 17)]}
    assert names == {date(2026, 10, 12): "General", date(2026, 10, 13): "Early", date(2026, 10, 15): "Night",
                     date(2026, 10, 16): "Night", date(2026, 10, 17): "Early"}


def test_same_start_date_replaces_the_entry(db, admin, alice):
    general(db)
    early = create(db, admin)
    night = create(db, admin, **NIGHT)
    assign(db, admin, early["id"], [alice], MONDAY)
    assign(db, admin, night["id"], [alice], MONDAY)
    assert policy_for(db, alice.id, WEDNESDAY).name == "Night"
    assert len(ShiftResolver(db).prefetch([alice.id])._rosters[alice.id]) == 1


def test_deactivated_shift_falls_back_to_default(db, admin, alice):
    general(db)
    early = create(db, admin)
    assign(db, admin, early["id"], [alice], MONDAY)
    shifts_router.update_shift(early["id"], shifts_router.ShiftUpdate(is_active=False), request=None, db=db, current_user=admin)
    assert policy_for(db, alice.id, WEDNESDAY).name == "General"


def test_roster_grid(db, admin, alice, bob, clock):
    general(db)
    early = create(db, admin)
    assign(db, admin, early["id"], [alice], WEDNESDAY)
    clock(at(9, 0))
    grid = shifts_router.roster(start=MONDAY, days=7, db=db, current_user=admin)
    assert grid["days"][0] == "2026-10-12" and len(grid["days"]) == 7
    row = {r["name"]: r for r in grid["rows"]}["Alice"]
    assert [c["shift"] for c in row["cells"][:3]] == ["General", "General", "Early"]
    assert row["cells"][5]["is_off"] is True and row["cells"][2]["rostered"] is True
    bob_row = {r["name"]: r for r in grid["rows"]}["Bob"]
    assert bob_row["cells"][5]["is_off"] is False


# ── Night shift ──────────────────────────────────────────────────────────────

def test_night_shift_punches_after_midnight_belong_to_the_start_day(db, admin, alice, clock):
    general(db)
    night = create(db, admin, **NIGHT)
    assign(db, admin, night["id"], [alice], MONDAY)

    clock(at(22, 5))
    r = record_sighting(db, alice)
    assert (r["date"], r["punch"], r["status"]) == ("2026-10-14", "check_in", "present")
    clock(at(1, 30, day=THURSDAY))
    r = record_sighting(db, alice)
    assert (r["date"], r["punch"]) == ("2026-10-14", "lunch")
    clock(at(6, 40, day=THURSDAY))
    r = record_sighting(db, alice)
    assert (r["date"], r["punch"]) == ("2026-10-14", "check_out")

    log = log_for(db, alice)
    assert log.logout_time == at(6, 40, day=THURSDAY)
    assert log.overtime_minutes == 515 - 480 and log.is_half_day is False

    clock(at(21, 55, day=THURSDAY))                # tonight's shift: a new day
    assert record_sighting(db, alice)["date"] == "2026-10-15"


def test_night_shift_is_not_absent_while_it_is_still_running(db, admin, alice, clock):
    general(db)
    night = create(db, admin, **NIGHT)
    assign(db, admin, night["id"], [alice], MONDAY)
    clock(at(1, 0, day=THURSDAY))
    assert statuses_for_day(db, [alice], WEDNESDAY)[alice.id].status == "not_checked_in"
    clock(at(5, 0, day=THURSDAY))
    assert statuses_for_day(db, [alice], WEDNESDAY)[alice.id].status == "absent"


def test_hr_edit_of_a_night_shift_day_puts_check_out_on_the_next_morning(db, admin, alice, clock):
    general(db)
    night = create(db, admin, **NIGHT)
    assign(db, admin, night["id"], [alice], MONDAY)
    clock(at(12, 0, day=THURSDAY))
    row = attendance_router.edit_attendance_day(
        AttendanceDayEdit(employee_id=alice.id, date=WEDNESDAY, login_time="22:20", lunch_time="01:15", logout_time="06:00"),
        request=None, db=db, current_user=admin)
    assert row["status"] == "late" and row["shift"] == "Night"
    assert log_for(db, alice).logout_time == at(6, 0, day=THURSDAY)


# ── Payroll, leave, monthly report ───────────────────────────────────────────

def test_overtime_pay_uses_the_shift_multiplier(db, admin, clock):
    general(db)
    double = create(db, admin, name="Double OT", overtime_multiplier=2.0, holiday_ot_multiplier=3.0)
    carol = make_employee(db, "Carol", salary=16000.0)            # 160 h/month -> 100/h
    dave = make_employee(db, "Dave", salary=16000.0)
    assign(db, admin, double["id"], [carol], date(2026, 10, 1))
    for emp in (carol, dave):
        db.add(AttendanceLog(employee_id=emp.id, date=WEDNESDAY, active_minutes=600, overtime_minutes=60))
        db.add(AttendanceLog(employee_id=emp.id, date=THURSDAY, active_minutes=600, overtime_minutes=60, is_holiday=True))
    db.commit()
    assert payroll_service.compute_payroll(db, carol.id, 10, 2026).overtime_pay == 200.0 + 300.0
    assert payroll_service.compute_payroll(db, dave.id, 10, 2026).overtime_pay == 150.0 + 150.0


def test_leave_days_skip_the_shift_weekly_offs(db, admin, alice, bob):
    general(db)
    early = create(db, admin)                                     # Sat + Sun off
    assign(db, admin, early["id"], [alice], date(2026, 10, 1))
    # Thu 15 .. Tue 20
    assert leaves_router._count_working_days(db, alice.id, THURSDAY, date(2026, 10, 20)) == 4
    assert leaves_router._count_working_days(db, bob.id, THURSDAY, date(2026, 10, 20)) == 5


def test_approved_leave_does_not_cover_the_shift_weekly_offs(db, admin, alice, clock):
    general(db)
    early = create(db, admin)
    assign(db, admin, early["id"], [alice], date(2026, 10, 1))
    db.add(LeaveRequest(employee_id=alice.id, leave_type="casual", start_date=THURSDAY, end_date=date(2026, 10, 20),
                        days_requested=4, status="approved"))
    db.commit()
    clock(at(9, 0, day=date(2026, 10, 25)))
    days = statuses_for_range(db, alice, THURSDAY, date(2026, 10, 20))
    assert [days[d][0].status for d in sorted(days)] == \
        ["casual_leave", "casual_leave", "weekend", "weekend", "casual_leave", "casual_leave"]


def test_monthly_report_counts_the_shift_working_days(db, admin, alice, bob, clock):
    general(db)
    early = create(db, admin)
    assign(db, admin, early["id"], [alice], date(2026, 10, 1))
    clock(at(9, 0, day=date(2026, 11, 5)))
    rep_alice = attendance_router.get_monthly_report(alice.id, request=None, month=10, year=2026, db=db, current_user=admin)
    rep_bob = attendance_router.get_monthly_report(bob.id, request=None, month=10, year=2026, db=db, current_user=admin)
    assert (rep_alice.working_days, rep_alice.weekend_days) == (22, 9)    # Oct 2026: 9 Sat/Sun
    assert (rep_bob.working_days, rep_bob.weekend_days) == (27, 4)        # 4 Sundays


def test_manual_log_is_judged_by_the_days_shift(db, admin, alice):
    general(db)
    early = create(db, admin)
    assign(db, admin, early["id"], [alice], MONDAY)
    out = attendance_router.log_attendance(
        AttendanceLogCreate(employee_id=alice.id, date=WEDNESDAY, login_time=at(7, 5), logout_time=at(16, 30)),
        db=db, current_user=admin)
    assert out.is_late is False and out.overtime_minutes == 565 - 480


# ── Shift admin rules ────────────────────────────────────────────────────────

@pytest.mark.parametrize("bad, message", [
    (dict(lunch_start="06:00", lunch_end="07:30"), "Lunch"),
    (dict(lunch_start="13:00", lunch_end="12:00"), "Lunch"),
    (dict(checkout_from="17:00"), "Check-out"),
    (dict(half_day_minutes=600), "half-day"),
])
def test_windows_must_fit_inside_the_shift(db, admin, bad, message):
    with pytest.raises(HTTPException) as err:
        create(db, admin, **bad)
    assert err.value.status_code == 400 and message in err.value.detail


def test_night_shift_windows_after_midnight_are_valid(db, admin):
    assert create(db, admin, **NIGHT)["is_night"] is True


def test_invalid_weekly_offs_rejected():
    with pytest.raises(ValidationError):
        shift_in(weekly_offs=[0, 1, 2, 3, 4, 5, 6])
    with pytest.raises(ValidationError):
        shift_in(weekly_offs=[7])


def test_default_shift_rules(db, admin, alice):
    g = general(db)
    early = create(db, admin)
    with pytest.raises(HTTPException):
        shifts_router.update_shift(g.id, shifts_router.ShiftUpdate(is_active=False), request=None, db=db, current_user=admin)
    with pytest.raises(HTTPException):
        shifts_router.delete_shift(g.id, request=None, db=db, current_user=admin)
    shifts_router.update_shift(early["id"], shifts_router.ShiftUpdate(is_default=True), request=None, db=db, current_user=admin)
    db.refresh(g)
    assert g.is_default is False
    assert policy_for(db, alice.id, WEDNESDAY).name == "Early"


def test_shift_in_use_cannot_be_deleted(db, admin, alice):
    general(db)
    early = create(db, admin)
    spare = create(db, admin, name="Spare")
    assign(db, admin, early["id"], [alice], MONDAY)
    with pytest.raises(HTTPException) as err:
        shifts_router.delete_shift(early["id"], request=None, db=db, current_user=admin)
    assert err.value.status_code == 409
    shifts_router.delete_shift(spare["id"], request=None, db=db, current_user=admin)
    assert db.query(Shift).filter_by(name="Spare").count() == 0


def test_duplicate_name_and_inactive_assignment_rejected(db, admin, alice):
    general(db)
    early = create(db, admin)
    with pytest.raises(HTTPException):
        create(db, admin, name="early")
    shifts_router.update_shift(early["id"], shifts_router.ShiftUpdate(is_active=False), request=None, db=db, current_user=admin)
    with pytest.raises(HTTPException):
        assign(db, admin, early["id"], [alice], MONDAY)


def test_employee_shift_view(db, admin, alice, bob, clock):
    general(db)
    early = create(db, admin)
    assign(db, admin, early["id"], [alice], MONDAY)
    clock(at(9, 0))
    me = shifts_router.employee_shift(alice.id, request=None, day=None, db=db, current_user=alice)
    assert (me["name"], me["late_after"], me["rostered"], me["date"]) == ("Early", "07:10", True, "2026-10-14")
    assert [d["is_off"] for d in me["next_7_days"]][3:5] == [True, True]
    with pytest.raises(HTTPException) as err:
        shifts_router.employee_shift(alice.id, request=None, day=None, db=db, current_user=bob)
    assert err.value.status_code == 403


def test_a_new_entity_shift_is_not_made_the_default(db, admin):
    from app.models.org import LegalEntity
    general(db)
    ent = LegalEntity(name="India", country="IN", currency="INR", timezone=KOLKATA, weekend_days=[6],
                      payroll_pack="india", registration={}, rules={})
    db.add(ent)
    db.commit()
    a = create(db, admin, name="A shift", entity_id=ent.id)
    assert a["is_default"] is False                          # the company-wide General stays in charge
    own = create(db, admin, name="India General", entity_id=ent.id, is_default=True)
    assert own["is_default"] is True
    off = shifts_router.update_shift(own["id"], shifts_router.ShiftUpdate(is_default=False), request=None, db=db,
                                     current_user=admin)
    assert off["is_default"] is False                        # an entity's default can be taken back


def test_a_punched_holiday_is_stored_and_paid_as_one(db, admin, alice, clock):
    from app.models.holiday import Holiday
    general(db)
    db.add(Holiday(name="Diwali", date=THURSDAY, location_id=None))
    db.commit()
    clock(at(10, 0, day=THURSDAY))
    record_sighting(db, alice)
    assert log_for(db, alice, THURSDAY).is_holiday is True       # the punch stores the holiday
    bob = make_employee(db, "Bob2", salary=16000.0)
    double = create(db, admin, name="Double OT", overtime_multiplier=2.0, holiday_ot_multiplier=3.0)
    assign(db, admin, double["id"], [bob], date(2026, 10, 1))
    db.add(AttendanceLog(employee_id=bob.id, date=WEDNESDAY, active_minutes=600, overtime_minutes=60))
    db.add(AttendanceLog(employee_id=bob.id, date=THURSDAY, active_minutes=600, overtime_minutes=60))
    db.commit()                                                  # the flag is missing: the holiday list decides
    assert payroll_service.compute_payroll(db, bob.id, 10, 2026).overtime_pay == 200.0 + 300.0


def test_overtime_past_midnight_stays_on_the_shift_day(db, admin, alice, clock):
    general(db)
    b = create(db, admin, name="B shift", start_time="14:00", end_time="22:00", lunch_start="17:00",
               lunch_end="19:00", checkout_from="20:00", weekly_offs=[6])
    assign(db, admin, b["id"], [alice], MONDAY)
    clock(at(13, 55))
    assert record_sighting(db, alice)["date"] == "2026-10-14"
    clock(at(0, 30, day=THURSDAY))                 # 2.5 h overtime: still Wednesday's shift
    r = record_sighting(db, alice)
    assert (r["date"], r["punch"]) == ("2026-10-14", "check_out")
    assert log_for(db, alice).overtime_minutes > 0


def test_a_morning_after_a_night_shift_week_off_is_its_own_day(db, admin, alice, clock):
    general(db)
    night = create(db, admin, **{**NIGHT, "weekly_offs": [6]})    # Sunday off
    assign(db, admin, night["id"], [alice], MONDAY)
    monday = date(2026, 10, 19)
    clock(at(5, 50, day=monday))                   # Sunday was off: nothing to finish from it
    assert record_sighting(db, alice)["date"] == "2026-10-19"


def test_overtime_minimum_and_rounding(db, admin, alice, clock):
    general(db)
    a = create(db, admin, name="A shift", start_time="06:00", end_time="14:00", lunch_start="10:00",
               lunch_end="11:00", checkout_from="12:00", overtime_after_minutes=480, weekly_offs=[6])
    assign(db, admin, a["id"], [alice], MONDAY)
    p = policy_for(db, alice.id, WEDNESDAY)
    assert attendance_flags(WEDNESDAY, at(5, 54), at(14, 5), None, False, p)[2] == 11      # every minute, as before
    db.add(AttendanceLog(employee_id=alice.id, date=WEDNESDAY, login_time=at(5, 54), logout_time=at(14, 5),
                         overtime_minutes=11))
    db.add(AttendanceLog(employee_id=alice.id, date=THURSDAY, login_time=at(6, 0, day=THURSDAY),
                         logout_time=at(14, 47, day=THURSDAY), overtime_minutes=47))
    db.commit()
    clock(at(12, 0, day=date(2026, 10, 20)))
    shifts_router.update_shift(a["id"], shifts_router.ShiftUpdate(ot_min_minutes=30, ot_round_minutes=15),
                               request=None, db=db, current_user=admin)
    p = policy_for(db, alice.id, WEDNESDAY)
    assert p.overtime(11) == 0 and p.overtime(47) == 45 and p.overtime(30) == 30
    assert log_for(db, alice).overtime_minutes == 0                      # 11 min early arrival: not overtime
    assert log_for(db, alice, THURSDAY).overtime_minutes == 45           # stored rows re-counted
