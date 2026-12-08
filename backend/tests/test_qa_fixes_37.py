"""Roadmap 37: fixes from the QA functional gap report (8 Dec 2026).

    pytest tests/test_qa_fixes_37.py -v
"""
from datetime import date, datetime, timedelta
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from pydantic import ValidationError

from app.core.errors import AppError
from app.models.audit_log import AuditLog
from app.models.department import Department
from app.models.employee import Employee
from app.models.leave import CompOffCredit, LeaveBalance, LeaveRequest
from app.models.payroll import PayrollRecord
from app.routers import attendance as A
from app.routers import employees as E
from app.routers import leaves as L
from app.schemas.attendance import AttendanceLogCreate
from app.schemas.employee import EmployeeUpdate
from app.schemas.leave import DecisionIn, LeaveRequestCreate
from app.services import bulk_import, exits, face_model, leave_policy, payroll_run
from test_timesheets import admin, alice, bob, boss, db, emp, no_llm  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit
TODAY = date.today()


def next_weekday(n: int, weekday: int = 0) -> date:
    d = TODAY + timedelta(days=1)
    while d.weekday() != weekday:
        d += timedelta(days=1)
    return d + timedelta(weeks=n)


def ask(db, who, kind="casual", start=None, end=None, **kw):
    start = start or next_weekday(1)
    return L.request_leave(LeaveRequestCreate(leave_type=kind, start_date=start, end_date=end or start, **kw),
                           request=None, db=db, current_user=who)


def approve(db, req, by):
    return L.approve_leave(req.id, request=None, db=db, current_user=by)


def cancel(db, req, by):
    return L.cancel_leave(req.id, request=None, payload=DecisionIn(), db=db, current_user=by)


def bal(db, who, kind="casual", year=None):
    return db.query(LeaveBalance).filter_by(employee_id=who.id, leave_type=kind, year=year or next_weekday(1).year).one()


def actions(db, name):
    return db.query(AuditLog).filter(AuditLog.action == name).all()


# ── A1 leave cancel / withdraw ───────────────────────────────────────────────

def test_the_owner_withdraws_a_pending_leave(db, admin, alice):
    req = ask(db, admin)                                     # HR's own pending leave (the tester's #90)
    assert cancel(db, req, admin).status == "cancelled"
    assert req.cancelled_by == admin.id and actions(db, "leave_withdrawn")
    with pytest.raises(HTTPException) as e:
        cancel(db, req, admin)
    assert e.value.status_code == 409


def test_cancelling_an_approved_leave_gives_the_days_back(db, admin, boss, alice):
    req = approve(db, ask(db, alice, start=next_weekday(1), end=next_weekday(1) + timedelta(days=1)), boss)
    assert bal(db, alice).used_days == 2
    assert cancel(db, req, alice).status == "cancelled"
    assert bal(db, alice).used_days == 0 and actions(db, "leave_cancelled")


def test_a_started_leave_is_cancelled_only_by_hr(db, admin, boss, alice):
    req = approve(db, ask(db, alice, start=TODAY - timedelta(days=2), end=TODAY + timedelta(days=5)), admin)
    with pytest.raises(HTTPException) as e:
        cancel(db, req, alice)
    assert e.value.status_code == 409 and "HR" in e.value.detail
    with pytest.raises(HTTPException) as e:
        cancel(db, req, boss)                                 # the manager can't
    assert e.value.status_code == 403
    assert cancel(db, req, admin).status == "cancelled"


def test_comp_off_goes_back_to_the_same_credit(db, admin, alice):
    early = CompOffCredit(employee_id=alice.id, worked_date=TODAY - timedelta(days=5), days=1, status="approved",
                          expires_on=TODAY + timedelta(days=40))
    late = CompOffCredit(employee_id=alice.id, worked_date=TODAY - timedelta(days=1), days=1, status="approved",
                         expires_on=TODAY + timedelta(days=60))
    db.add_all([early, late])
    db.commit()
    req = approve(db, ask(db, alice, kind="comp_off"), admin)
    assert (early.used_days, late.used_days) == (1, 0) and req.ledger["comp_off"] == [{"id": early.id, "days": 1}]
    early.used_days, late.used_days = 1, 1                    # later used elsewhere: only this leave's day comes back
    db.commit()
    cancel(db, req, alice)
    assert (early.used_days, late.used_days) == (0, 1)


# ── B2 leave policy ─────────────────────────────────────────────────────────

def test_booking_horizon_is_the_end_of_next_year(db, alice):
    with pytest.raises(HTTPException) as e:
        ask(db, alice, start=date(TODAY.year + 2, 1, 5))
    assert e.value.status_code == 400 and f"31 Dec {TODAY.year + 1}" in e.value.detail


def test_leave_across_the_new_year_uses_each_years_balance(db, admin, alice):
    start, end = date(TODAY.year, 12, 30), date(TODAY.year + 1, 1, 2)
    if start <= TODAY:
        pytest.skip("needs the end of the year ahead")
    req = ask(db, alice, start=start, end=end)
    years = {p["year"]: p for p in req.ledger["years"]}
    assert set(years) == {TODAY.year, TODAY.year + 1} and not req.is_lop
    approve(db, req, admin)
    assert bal(db, alice, year=TODAY.year).used_days == years[TODAY.year]["days"]
    assert bal(db, alice, year=TODAY.year + 1).used_days == years[TODAY.year + 1]["days"]


def test_a_joiner_gets_a_prorated_year(db, alice):
    alice.join_date = datetime(2026, 12, 8)
    db.commit()
    assert leave_policy.entitled_days(db, alice.id, "casual", 2026) == 1.0     # 12 x 1/12
    assert leave_policy.entitled_days(db, alice.id, "earned", 2026) == 1.5     # 15 x 1/12 = 1.25 -> 1.5
    assert leave_policy.entitled_days(db, alice.id, "casual", 2027) == 12
    assert leave_policy.entitled_days(db, alice.id, "casual", 2025) == 0
    alice.join_date = datetime(2026, 7, 1)
    db.commit()
    assert leave_policy.entitled_days(db, alice.id, "sick", 2026) == 3.0        # 6 x 6/12


# ── A2 HR "Log attendance" ───────────────────────────────────────────────────

def log(db, by, who, day, login=None, logout=None, active=0, **kw):
    at = lambda d, hm: datetime.combine(d, datetime.strptime(hm, "%H:%M").time()) if hm else None  # noqa: E731
    lo = at(day, login)
    out = at(kw.pop("logout_day", day), logout)
    return A.log_attendance(AttendanceLogCreate(employee_id=who.id, date=day, login_time=lo, logout_time=out,
                                                active_minutes=active, **kw),
                            request=None, db=db, current_user=by)


def code(fn):
    try:
        fn()
    except (HTTPException, AppError) as e:
        return e.status_code
    return 200


def test_hr_log_refuses_bad_days(db, admin, alice):
    day = TODAY - timedelta(days=3)
    assert code(lambda: log(db, admin, alice, day, "18:00", "09:00")) == 422           # out before in
    assert code(lambda: log(db, admin, alice, TODAY + timedelta(days=2), "09:00", "18:00")) == 422   # future
    assert code(lambda: log(db, admin, alice, day, "09:00", "18:00",
                            logout_day=day + timedelta(days=8))) == 422                 # 1 Dec to 9 Dec
    assert code(lambda: log(db, admin, alice, day, "09:00", "10:00", active=600)) == 422    # more than the day
    with pytest.raises(ValidationError):
        AttendanceLogCreate(employee_id=alice.id, date=day, active_minutes=-5)
    alice.join_date = datetime.combine(TODAY - timedelta(days=1), datetime.min.time())
    db.commit()
    assert code(lambda: log(db, admin, alice, day, "09:00", "18:00")) == 422           # before joining


def test_hr_log_night_shift_and_relog_needs_replace(db, admin, alice):
    day = TODAY - timedelta(days=4)
    assert code(lambda: log(db, admin, alice, day, "22:00", "06:00", logout_day=day + timedelta(days=1))) == 200
    assert code(lambda: log(db, admin, alice, day, "09:00", "18:00")) == 409
    assert code(lambda: log(db, admin, alice, day, "09:00", "18:00", replace=True)) == 200
    entries = actions(db, "attendance_logged")
    assert len(entries) == 2 and entries[-1].details["before"]["login_time"].endswith("22:00:00")


def test_hr_log_on_an_approved_leave_day(db, admin, boss, alice):
    day = next_weekday(1)
    approve(db, ask(db, alice, start=day), boss)
    for lr in db.query(LeaveRequest).all():                  # move it into the past to log against it
        lr.start_date = lr.end_date = TODAY - timedelta(days=1)
    db.commit()
    assert code(lambda: log(db, admin, alice, TODAY - timedelta(days=1), "09:00", "18:00")) == 409


# ── A3 / A4 / A5 / B3 employees ─────────────────────────────────────────────

def put(db, by, who, **fields):
    return E.update_employee(who.id, EmployeeUpdate(**fields), db=db, current_user=by, if_match=None)


def test_reporting_loops_are_refused(db, admin, boss, alice):
    with pytest.raises(HTTPException) as e:
        put(db, admin, boss, reporting_manager_id=alice.id)   # alice reports to boss
    assert e.value.status_code == 422 and "loop" in str(e.value.detail)
    carol = emp(db, "Carol", manager=alice)
    with pytest.raises(HTTPException):
        put(db, admin, boss, reporting_manager_id=carol.id)   # boss -> carol -> alice -> boss
    carol.is_active = False
    db.commit()
    with pytest.raises(HTTPException) as e:
        put(db, admin, admin, reporting_manager_id=carol.id)
    assert "not active" in str(e.value.detail)


def test_edits_are_audited_with_old_and_new(db, admin, alice):
    db.add(Department(name="Production", is_active=True))
    db.commit()
    put(db, admin, alice, monthly_salary=45000, department="production", designation="Fitter")
    row = actions(db, "employee_updated")[-1]
    ch = row.details["changes"]
    assert ch["monthly_salary"] == {"from": 60000.0, "to": 45000.0} and ch["designation"]["to"] == "Fitter"
    assert alice.department == "Production"                     # matched in any case
    put(db, admin, alice, is_active=False)
    assert actions(db, "employee_deactivated")


def test_stale_version_in_the_body_is_refused(db, admin, alice):
    v = E.with_entity(db, alice)["version"]
    put(db, admin, alice, designation="Welder", version=v)
    with pytest.raises(AppError) as e:
        put(db, admin, alice, designation="Fitter", version=v)    # the old copy
    assert e.value.status_code == 412
    with pytest.raises(AppError):
        put(db, admin, alice, designation="Fitter", version="0")


def test_master_data_limits(db, admin, alice):
    for bad in ({"name": "x" * 600}, {"name": "<script>x</script>"}, {"monthly_salary": 1e15},
                {"join_date": date(2099, 1, 1)}):
        with pytest.raises(ValidationError):
            EmployeeUpdate(**bad)
    with pytest.raises(HTTPException) as e:
        put(db, admin, alice, department="NoSuchDept999")
    assert e.value.status_code == 422 and not db.query(Department).filter_by(name="NoSuchDept999").first()
    with pytest.raises(HTTPException) as e:
        put(db, admin, alice, email="new@example.test")
    assert e.value.status_code == 422 and "Change email" in str(e.value.detail)
    put(db, admin, alice, email=alice.email.upper(), designation="Fitter")   # unchanged email: fine


def test_import_refuses_a_loop_and_unknown_departments(db, admin):
    a = emp(db, "Anil")
    a.employee_code = "E1"
    b = emp(db, "Bina", manager=a)
    b.employee_code = "E2"
    db.commit()
    rows = [(2, {"employee_code": "E1", "manager_code": "E2"}),
            (3, {"employee_code": "E9", "name": "New", "email": "new9@example.test", "department": "Nope"})]
    plan = bulk_import.check(db, "employees", rows)
    msgs = {(e["row"], e["column"]): e["message"] for e in plan.errors}
    assert "loop" in msgs[(2, "manager_code")] and "Nope" in msgs[(3, "department")] and not plan.items


# ── A6 payroll ───────────────────────────────────────────────────────────────

def test_finalise_refuses_negative_net(db, admin, alice):
    r = PayrollRecord(employee_id=alice.id, month=12, year=2026, gross_salary=0, net_salary=-25, status="draft")
    db.add(r)
    db.commit()
    with pytest.raises(payroll_run.NegativeNet):
        payroll_run.finalise(db, [r.id], admin)
    assert r.status == "draft"


# ── B4 exits ─────────────────────────────────────────────────────────────────

@pytest.fixture
def no_face(monkeypatch):
    monkeypatch.setattr(face_model, "delete", lambda db, label: {"deleted": label})


def test_exit_last_day_not_before_joining(db, admin, alice):
    alice.join_date = datetime.combine(TODAY - timedelta(days=10), datetime.min.time())
    db.commit()
    with pytest.raises(HTTPException) as e:
        exits.start_by_hr(db, admin, alice, "termination", None, TODAY - timedelta(days=20))
    assert e.value.status_code == 422


def test_exit_hands_over_reportees_and_cancels_later_leave(db, admin, boss, alice, no_face):
    carol = emp(db, "Carol", role="manager")
    later = ask(db, boss, start=next_weekday(3))
    c = exits.start_by_hr(db, admin, boss, "termination", None, TODAY + timedelta(days=1), reports_to_id=carol.id)
    assert c.reports_to_id == carol.id
    assert {t.title for t in c.journey.tasks} >= {"Reassign direct reports", "Close open leave requests"}
    exits.end_access(db, c, admin)
    db.refresh(alice)
    db.refresh(later)
    assert alice.reporting_manager_id == carol.id and later.status == "cancelled"
    assert actions(db, "exit_handover")
