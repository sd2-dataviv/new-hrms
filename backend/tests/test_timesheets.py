"""Phase 3: correction requests, timesheet sign-off, TimeGuard, payroll warning.

In-process unit tests on a throwaway in-memory SQLite DB with the clock pinned,
like test_shifts.py / test_punches.py. "Today" is Wednesday 18 Nov 2026, so
October 2026 has ended (can be signed off) and the correction window reaches
back to 18 Oct.

    pytest tests/test_timesheets.py -v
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
from app.core.permissions import TEAM_TIMESHEET_APPROVE, TIMESHEET_REOPEN, has_permission
from app.models.attendance import AttendanceLog, AttendancePunch
from app.models.employee import Employee
from app.models.location import Location
from app.models.notification import Notification
from app.models.shift import Shift
from app.models.timesheet import AttendanceCorrection, TimesheetSignoff
from app.routers import attendance as attendance_router
from app.routers import corrections as corr
from app.routers import payroll as payroll_router
from app.routers import timeguard as tg_router
from app.routers import timesheets as ts
from app.schemas.attendance import AttendanceDayEdit, AttendanceLogCreate
from app.schemas.payroll import PayrollComputeRequest
from app.services import location_service, timeguard

pytestmark = pytest.mark.unit

KOLKATA = "Asia/Kolkata"
TODAY = date(2026, 11, 18)            # Wednesday
MON, TUE = date(2026, 11, 16), date(2026, 11, 17)
OCT20 = date(2026, 10, 20)            # Tuesday, in an ended month, inside the 31-day window


@pytest.fixture
def db():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    session.add(Location(name="Head Office", timezone=KOLKATA, is_default=True, is_active=True))
    session.add(Shift(name="General", start_time=time(10), end_time=time(19), grace_minutes=30,
                      lunch_start=time(12), lunch_end=time(15), checkout_from=time(17),
                      half_day_minutes=240, overtime_after_minutes=540, overtime_multiplier=1.5,
                      holiday_ot_multiplier=1.5, weekly_offs=[6], is_default=True, is_active=True))
    session.commit()
    yield session
    session.close()
    engine.dispose()


@pytest.fixture(autouse=True)
def clock(monkeypatch):
    def set_now(local_dt: datetime):
        instant = local_dt.replace(tzinfo=ZoneInfo(KOLKATA)).astimezone(timezone.utc)
        monkeypatch.setattr(location_service, "utc_now", lambda: instant)
    set_now(datetime(2026, 11, 18, 12, 0))
    return set_now


def emp(db, name, role="employee", manager=None, salary=60000.0):
    e = Employee(name=name, email=f"{name.lower()}@example.test", hashed_password="x", role=role,
                 reporting_manager_id=manager.id if manager else None, monthly_salary=salary)
    db.add(e)
    db.commit()
    return e


@pytest.fixture(autouse=True)
def no_llm(monkeypatch):
    """Never call the real AI server from unit tests (backend/.env sets OLLAMA_URL)."""
    from app.core.config import settings
    from app.services import ai_model
    monkeypatch.setattr(settings, "OLLAMA_URL", "")
    ai_model._cache.clear()


@pytest.fixture
def admin(db):
    return emp(db, "Admin", role="admin")


@pytest.fixture
def boss(db, admin):
    return emp(db, "Boss", role="manager")


@pytest.fixture
def alice(db, boss):
    return emp(db, "Alice", manager=boss)


@pytest.fixture
def bob(db, admin):
    return emp(db, "Bob")          # no manager: HR decides


def day_log(db, e, day, login=None, logout=None, lunch=None, active=0):
    at = lambda hm: datetime.combine(day, time.fromisoformat(hm)) if hm else None  # noqa: E731
    log = AttendanceLog(employee_id=e.id, date=day, login_time=at(login), logout_time=at(logout), lunch_time=at(lunch),
                        active_minutes=active, idle_minutes=0)
    db.add(log)
    db.commit()
    return log


def ask(db, e, day=MON, login="09:55", lunch=None, logout="19:05", reason="Forgot to punch out"):
    return corr.request_correction(corr.CorrectionIn(date=day, login_time=login, lunch_time=lunch, logout_time=logout,
                                                     reason=reason), request=None, db=db, current_user=e)


def decide(db, actor, cid, action="approve", note=None):
    fn = {"approve": corr.approve_correction, "reject": corr.reject_correction}[action]
    return fn(cid, corr.DecisionIn(note=note), request=None, db=db, current_user=actor)


# ── Corrections ──────────────────────────────────────────────────────────────

def test_request_goes_to_the_manager_with_the_original_times(db, admin, boss, alice):
    day_log(db, alice, MON, login="10:40")
    c = ask(db, alice)
    assert c["status"] == "pending" and c["original"]["login_time"] == "10:40"
    assert (c["login_time"], c["logout_time"]) == ("09:55", "19:05")
    notes = db.query(Notification).filter_by(employee_id=boss.id, category="attendance").all()
    assert len(notes) == 1 and "Alice" in notes[0].message and notes[0].link == "/timesheets"
    assert db.query(Notification).filter_by(employee_id=admin.id).count() == 0


def test_no_manager_means_hr_is_asked(db, admin, bob):
    ask(db, bob)
    assert db.query(Notification).filter_by(employee_id=admin.id, category="attendance").count() == 1


@pytest.mark.parametrize("kw, code, text", [
    (dict(day=date(2026, 11, 19)), 400, "hasn't happened"),
    (dict(day=date(2026, 10, 10)), 400, "last 31 days"),
    (dict(login="19:00", logout="10:00"), 400, "Check-out must be after check-in"),
    (dict(lunch="20:00"), 400, "Lunch must be between"),
])
def test_request_is_validated(db, alice, kw, code, text):
    with pytest.raises(HTTPException) as err:
        ask(db, alice, **kw)
    assert err.value.status_code == code and text in err.value.detail


def test_one_pending_request_per_day_and_no_noop(db, alice):
    day_log(db, alice, TUE, login="10:00", logout="19:00")
    with pytest.raises(HTTPException) as err:
        ask(db, alice, day=TUE, login="10:00", logout="19:00")
    assert "already the day's times" in err.value.detail
    ask(db, alice, day=TUE, login="09:30", logout="19:00")
    with pytest.raises(HTTPException) as err:
        ask(db, alice, day=TUE, login="09:00", logout="19:00")
    assert err.value.status_code == 409


def test_reason_is_required():
    with pytest.raises(ValidationError):
        corr.CorrectionIn(date=MON, login_time="10:00", reason="  ")
    with pytest.raises(ValidationError):
        corr.CorrectionIn(date=MON, login_time="9am", reason="Forgot it")


def test_manager_approval_applies_the_times(db, boss, alice):
    day_log(db, alice, MON, login="10:40")          # late, no check-out
    c = ask(db, alice, login="10:05", logout="19:00")
    done = decide(db, boss, c["id"], note="Badge reader was down")
    assert done["status"] == "approved" and done["decided_by"] == "Boss"
    log = db.query(AttendanceLog).filter_by(employee_id=alice.id, date=MON).one()
    assert log.login_time.time() == time(10, 5) and log.logout_time.time() == time(19)
    assert not log.is_late and log.worked_minutes is None
    msg = db.query(Notification).filter_by(employee_id=alice.id).one()
    assert msg.title == "Attendance correction approved" and "Badge reader" in msg.message


def test_who_can_decide(db, admin, boss, alice, bob):
    c_bob = ask(db, bob)
    with pytest.raises(HTTPException) as err:
        decide(db, boss, c_bob["id"])                   # not his report
    assert err.value.status_code == 403
    c_boss = ask(db, boss)
    with pytest.raises(HTTPException) as err:
        decide(db, boss, c_boss["id"])                  # his own
    assert err.value.status_code == 403
    assert decide(db, admin, c_bob["id"])["status"] == "approved"    # HR decides anyone's
    assert decide(db, admin, c_boss["id"], "reject")["status"] == "rejected"
    with pytest.raises(HTTPException) as err:
        decide(db, admin, c_boss["id"])                 # already decided
    assert err.value.status_code == 400
    assert not has_permission("employee", TEAM_TIMESHEET_APPROVE)
    assert has_permission("manager", TEAM_TIMESHEET_APPROVE) and not has_permission("manager", TIMESHEET_REOPEN)
    assert has_permission("admin", TIMESHEET_REOPEN)


def test_reject_and_cancel(db, boss, alice, bob):
    c = ask(db, alice)
    assert decide(db, boss, c["id"], "reject", "Clock shows otherwise")["status"] == "rejected"
    assert db.query(AttendanceLog).filter_by(employee_id=alice.id).count() == 0
    c2 = ask(db, alice, day=TUE)
    with pytest.raises(HTTPException):
        corr.cancel_correction(c2["id"], request=None, db=db, current_user=bob)
    assert corr.cancel_correction(c2["id"], request=None, db=db, current_user=alice)["status"] == "cancelled"
    ask(db, alice, day=TUE)                              # a new one is allowed after cancelling


def test_listing_scopes(db, admin, boss, alice, bob):
    ask(db, alice)
    ask(db, bob)
    assert [c["employee_name"] for c in corr.list_corrections("mine", "all", 200, db, alice)] == ["Alice"]
    assert [c["employee_name"] for c in corr.list_corrections("team", "pending", 200, db, boss)] == ["Alice"]
    assert {c["employee_name"] for c in corr.list_corrections("team", "all", 200, db, admin)} == {"Alice", "Bob"}
    with pytest.raises(HTTPException) as err:
        corr.list_corrections("team", "all", 200, db, alice)
    assert err.value.status_code == 403


# ── Sign-off and locks ───────────────────────────────────────────────────────

def sign(db, actor, people, year=2026, month=10, confirm=False):
    return ts.sign_off(ts.SignIn(year=year, month=month, employee_ids=[p.id for p in people], confirm_pending=confirm),
                       request=None, db=db, current_user=actor)


def test_only_an_ended_month_and_only_your_team(db, admin, boss, alice, bob):
    with pytest.raises(HTTPException) as err:
        sign(db, boss, [alice], month=11)
    assert "after it has ended" in err.value.detail
    with pytest.raises(HTTPException) as err:
        sign(db, boss, [bob])
    assert err.value.status_code == 403
    with pytest.raises(HTTPException) as err:
        sign(db, boss, [boss])
    assert err.value.status_code == 403
    assert sign(db, boss, [alice]) == {"signed": 1, "already_signed": 0, "skipped": []}
    assert sign(db, admin, [alice, bob]) == {"signed": 1, "already_signed": 1, "skipped": []}


def test_a_signed_month_refuses_changes_until_hr_reopens(db, admin, boss, alice):
    day_log(db, alice, OCT20, login="10:00", logout="19:00")
    pending = ask(db, alice, day=OCT20, login="09:30")
    sign(db, boss, [alice], confirm=True)            # M5: signed although a correction waits

    edit = AttendanceDayEdit(employee_id=alice.id, date=OCT20, login_time="09:00", lunch_time=None, logout_time="19:00")
    for attempt in (
        lambda: attendance_router.edit_attendance_day(edit, request=None, db=db, current_user=admin),
        lambda: attendance_router.log_attendance(AttendanceLogCreate(employee_id=alice.id, date=OCT20), db=db,
                                                 current_user=admin),
        lambda: decide(db, boss, pending["id"]),
        lambda: ask(db, alice, day=date(2026, 10, 21)),
    ):
        with pytest.raises(HTTPException) as err:
            attempt()
        assert err.value.status_code == 409 and "signed off" in err.value.detail

    row = next(r for r in attendance_router._day_rows(db, [alice], OCT20))
    assert row["locked"]
    assert ts.reopen(ts.ReopenIn(year=2026, month=10, employee_ids=[alice.id], reason="Late correction"), request=None, db=db,
                     current_user=admin) == {"reopened": 1}
    assert decide(db, boss, pending["id"])["status"] == "approved"


def test_month_rows(db, admin, boss, alice, bob):
    day_log(db, alice, date(2026, 10, 14), login="10:00", logout="19:00")
    day_log(db, alice, date(2026, 10, 15), login="10:45", logout="19:00")     # late
    day_log(db, alice, date(2026, 10, 16), login="10:00", logout="21:30")     # 11.5 h: 2.5 h overtime
    ask(db, alice, day=OCT20, login="10:00", logout="19:00")
    sign(db, admin, [bob])
    out = ts.month_timesheets(2026, 10, db=db, current_user=admin)
    assert out["ended"] and out["can_reopen"]
    a = next(r for r in out["rows"] if r["name"] == "Alice")
    assert (a["present"], a["late"], a["overtime_hours"], a["pending_corrections"], a["signed"]) == (3, 1, 2.5, 1, False)
    assert next(r for r in out["rows"] if r["name"] == "Bob")["signed_by"] == "Admin"
    mine = ts.month_timesheets(2026, 10, db=db, current_user=boss)
    assert [r["name"] for r in mine["rows"]] == ["Alice"] and not mine["can_reopen"]



def test_month_rows_for_one_site_or_department(db, admin, boss, alice, bob):
    """Stage 4: HR of a big company looks at one site (or department) at a time. Nobody's site = the default site."""
    plant = Location(name="Plant 2", timezone=KOLKATA, is_default=False, is_active=True)
    db.add(plant)
    db.commit()
    hq = db.query(Location).filter_by(is_default=True).one()
    bob.location_id, bob.department = plant.id, "Welding"
    alice.department = "Assembly"
    db.commit()
    everyone = ts.month_timesheets(2026, 10, db=db, current_user=admin)
    assert {r["name"] for r in everyone["rows"]} == {"Admin", "Boss", "Alice", "Bob"} and everyone["location_id"] is None
    at_plant = ts.month_timesheets(2026, 10, db=db, current_user=admin, location_id=plant.id)
    assert [r["name"] for r in at_plant["rows"]] == ["Bob"] and at_plant["location_id"] == plant.id
    at_hq = ts.month_timesheets(2026, 10, db=db, current_user=admin, location_id=hq.id)
    assert {r["name"] for r in at_hq["rows"]} == {"Admin", "Boss", "Alice"}
    welding = ts.month_timesheets(2026, 10, db=db, current_user=admin, department=" Welding ")
    assert [r["name"] for r in welding["rows"]] == ["Bob"] and welding["department"] == "Welding"
    assert ts.month_timesheets(2026, 10, db=db, current_user=admin, location_id=plant.id, department="Assembly")["rows"] == []
    mine = ts.month_timesheets(2026, 10, db=db, current_user=boss, location_id=plant.id)   # a manager: still only the team
    assert mine["rows"] == []


# ── TimeGuard ────────────────────────────────────────────────────────────────

def punch_row(db, log, hm, kind="in", **kw):
    p = AttendancePunch(employee_id=log.employee_id, punched_at=datetime.combine(log.date, time.fromisoformat(hm)),
                        kind=kind, source="selfie", **kw)
    log.punches.append(p)
    db.commit()
    return p


def rules_of(items, who=None):
    return sorted(e["rule"] for e in items if who is None or e["employee_name"] == who)


def test_each_rule_fires(db, admin, alice, bob):
    d1, d2, d3 = date(2026, 11, 2), date(2026, 11, 3), date(2026, 11, 4)
    l1 = day_log(db, alice, d1, login="06:00", logout="23:30")              # early in, late out, overtime spike
    punch_row(db, l1, "06:00", "in", lat=17.4474, lng=78.3762, flagged=True, flag_reason="1.4 km away", face_score=0.5)
    punch_row(db, l1, "06:01", "break_start", lat=17.4924, lng=78.3762)    # 5 km in 1 min
    day_log(db, alice, d2, login="10:45")                                     # late, no check-out
    day_log(db, alice, d3, login="10:50", logout="19:00")                     # late
    day_log(db, alice, date(2026, 11, 5), login="11:00", logout="19:00")     # late (3rd: still allowed)
    day_log(db, alice, date(2026, 11, 6), login="11:00", logout="19:00")     # late (4th: repeated lateness)
    day_log(db, bob, d1, login="10:00", logout="19:00")                       # clean
    day_log(db, bob, TODAY, login="10:00")                                    # today: not "missing" yet

    items = timeguard.find_exceptions(db, None, date(2026, 11, 1), TODAY, TODAY)
    assert rules_of(items, "Alice") == sorted([
        "outside_geofence", "low_face_score", "impossible_travel", "off_shift", "off_shift",
        "overtime_spike", "missing_checkout", "repeated_lateness"])
    assert rules_of(items, "Bob") == []
    assert items[0]["severity"] == "high"
    travel = next(e for e in items if e["rule"] == "impossible_travel")
    assert "5.0 km" in travel["detail"]


def test_review_hides_an_exception_and_can_be_undone(db, admin, boss, alice):
    log = day_log(db, alice, MON, login="10:00", logout="19:00")
    punch_row(db, log, "10:00", flagged=True, flag_reason="outside")
    key = timeguard.find_exceptions(db, None, MON, MON, TODAY)[0]["key"]
    review = lambda actor, status: tg_router.review_exception(  # noqa: E731
        tg_router.ReviewIn(key=key, employee_id=alice.id, status=status, note="Client site visit"),
        request=None, db=db, current_user=actor)
    review(boss, "ok")
    assert timeguard.find_exceptions(db, None, MON, MON, TODAY) == []
    all_ = timeguard.find_exceptions(db, None, MON, MON, TODAY, "all")
    assert all_[0]["review"]["status"] == "ok" and all_[0]["review"]["by"] == "Boss"
    review(admin, "open")
    assert len(timeguard.find_exceptions(db, None, MON, MON, TODAY)) == 1
    with pytest.raises(HTTPException):
        review(alice, "ok")            # not hers to decide


def test_manager_sees_only_their_team(db, admin, boss, alice, bob):
    for e in (alice, bob):
        day_log(db, e, MON, login="10:00")                 # missing check-out
    out = tg_router.list_exceptions(start=MON, end=TUE, status="open", employee_id=None, db=db, current_user=boss)
    assert {e["employee_name"] for e in out["exceptions"]} == {"Alice"}
    with pytest.raises(HTTPException):
        tg_router.list_exceptions(start=MON, end=TUE, status="open", employee_id=bob.id, db=db, current_user=boss)


def test_summary_falls_back_to_rules_without_an_llm(db, admin, alice):
    day_log(db, alice, MON, login="10:00")
    out = tg_router.summary(tg_router.SummaryIn(start=MON, end=TUE), db=db, current_user=admin)
    assert out["ai"] is False and out["count"] == 1
    assert "1 open exceptions" in out["summary"] and "Missing check-out: 1" in out["summary"]
    empty = timeguard.summarise(db, [], MON, TUE)
    assert empty["ai"] is False and "No open attendance exceptions" in empty["summary"]


# ── Payroll warns about an unsigned month ────────────────────────────────────

def test_payroll_warns_until_signed_off(db, admin, alice):
    for d in (14, 15, 16):
        day_log(db, alice, date(2026, 10, d), login="10:00", logout="19:00", active=480)
    rec = payroll_router.compute_payroll(alice.id, 10, 2026, PayrollComputeRequest(), db=db, current_user=admin)
    assert rec.warnings and "not signed off" in rec.warnings[0]
    sign(db, admin, [alice])
    rec = payroll_router.compute_payroll(alice.id, 10, 2026, PayrollComputeRequest(), db=db, current_user=admin)
    assert rec.warnings == []
