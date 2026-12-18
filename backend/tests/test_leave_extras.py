"""Phase 5 A: short leave, comp-off, carry-forward, HR's second approval and
the weekly-off scheduler. In-process, on test_timesheets' fixtures (clock at
18 Nov 2026; Boss manages Alice; Bob has no manager).

    pytest tests/test_leave_extras.py -v
"""
from datetime import date, datetime, time, timedelta

import pytest
from fastapi import HTTPException

from app.core.config import settings
from app.models.holiday import Holiday
from app.models.leave import CompOffCredit, LeaveBalance, LeaveRequest
from app.models.shift import WeeklyOffOverride
from app.routers import leaves as L
from app.routers import shifts as S
from app.schemas.leave import CompOffClaimIn, DecisionIn, LeaveRequestCreate
from app.services import attendance_status, leave_policy, payroll_service
from app.services.shift_service import ShiftResolver
from test_timesheets import admin, alice, bob, boss, clock, day_log, db, emp, no_llm  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit


def next_weekday(n: int, weekday: int = 0) -> date:
    """The n-th coming `weekday` (Mon=0) after today (requests must be in the future)."""
    d = date.today() + timedelta(days=1)
    while d.weekday() != weekday:
        d += timedelta(days=1)
    return d + timedelta(weeks=n)


def ask(db, who, kind="casual", start=None, end=None, **kw):
    start = start or next_weekday(0)
    return L.request_leave(LeaveRequestCreate(leave_type=kind, start_date=start, end_date=end or start, **kw),
                           request=None, db=db, current_user=who)


def approve(db, req, by):
    return L.approve_leave(req.id, request=None, db=db, current_user=by)


def balance(db, who, kind="casual"):
    return db.query(LeaveBalance).filter_by(employee_id=who.id, leave_type=kind).one()


# ── Two-level approval ───────────────────────────────────────────────────────

def test_long_leave_needs_hr_after_the_manager(db, admin, boss, alice):
    mon = next_weekday(0)
    req = ask(db, alice, start=mon, end=mon + timedelta(days=3))           # Mon-Thu: 4 days > 3
    assert req.days_requested == 4
    approve(db, req, boss)
    assert req.status == "pending_hr" and req.manager_approved_by == boss.id
    assert balance(db, alice).used_days == 0                                # nothing used yet
    with pytest.raises(HTTPException) as err:
        approve(db, req, boss)
    assert err.value.status_code == 403 and "waiting for HR" in err.value.detail
    approve(db, req, admin)
    assert req.status == "approved" and balance(db, alice).used_days == 4


def test_short_leave_of_three_days_needs_only_the_manager(db, boss, alice):
    mon = next_weekday(0)
    req = approve(db, ask(db, alice, start=mon, end=mon + timedelta(days=2)), boss)
    assert req.status == "approved"


def test_unpaid_leave_needs_hr_too(db, admin, boss, alice):
    ask(db, alice, kind="sick", start=next_weekday(1), end=next_weekday(1) + timedelta(days=1))
    day = next_weekday(2)
    b = leave_policy.balance_for(db, alice.id, "sick", day.year)            # in late December: next year's
    b.used_days = b.total_days                                              # nothing left: LOP
    db.commit()
    req = ask(db, alice, kind="sick", start=day)
    assert req.is_lop and approve(db, req, boss).status == "pending_hr"


def test_hr_can_reject_at_either_level(db, admin, boss, alice):
    mon = next_weekday(0)
    req = ask(db, alice, start=mon, end=mon + timedelta(days=4))
    approve(db, req, boss)
    L.reject_leave(req.id, request=None, db=db, current_user=admin)
    assert req.status == "rejected"


def test_hr_deciding_first_approves_at_once(db, admin, bob):
    mon = next_weekday(0)
    req = approve(db, ask(db, bob, start=mon, end=mon + timedelta(days=4)), admin)
    assert req.status == "approved"


# ── Short leave ──────────────────────────────────────────────────────────────

def test_short_leave_uses_the_monthly_allowance(db, alice):
    mon = next_weekday(0)
    req = ask(db, alice, kind="short", start=mon, start_time=time(10), end_time=time(12, 30))
    assert (req.hours, req.days_requested, req.is_lop) == (2.5, 0, False)
    allowance = leave_policy.short_allowance(db, alice.id, mon.year, mon.month)
    assert allowance["remaining_hours"] == 1.5
    with pytest.raises(HTTPException) as err:
        ask(db, alice, kind="short", start=next_weekday(1) if next_weekday(1).month == mon.month else mon,
            start_time=time(17), end_time=time(19))
    assert err.value.status_code == 400 and "left in" in err.value.detail


@pytest.mark.parametrize("start, end", [(time(10), time(10, 15)), (time(10), time(15))])
def test_short_leave_is_half_an_hour_to_four_hours(db, alice, start, end):
    with pytest.raises(HTTPException) as err:
        ask(db, alice, kind="short", start_time=start, end_time=end)
    assert "0.5 to 4 hours" in err.value.detail


def test_an_approved_short_leave_excuses_coming_late(db, boss, alice):
    day = date(2026, 11, 16)                                                # a past Monday (clock: 18 Nov)
    db.add(LeaveRequest(employee_id=alice.id, leave_type="short", start_date=day, end_date=day, days_requested=0,
                        hours=2, start_time=time(10), end_time=time(12), status="approved"))
    db.commit()
    day_log(db, alice, day, login="11:45", logout="19:00")
    st = attendance_status.statuses_for_range(db, alice, day, day)[day][0]
    assert st.status == "present"
    other = date(2026, 11, 17)
    day_log(db, alice, other, login="11:45", logout="19:00")              # no short leave: late
    assert attendance_status.statuses_for_range(db, alice, other, other)[other][0].status == "late"


# ── Comp-off ─────────────────────────────────────────────────────────────────

def test_worked_weekly_offs_and_holidays_can_be_claimed(db, alice):
    day_log(db, alice, date(2026, 11, 15), login="10:00", logout="19:00")   # Sunday, 9 h: 1 day
    db.add(Holiday(name="Diwali", date=date(2026, 11, 10)))
    db.commit()
    day_log(db, alice, date(2026, 11, 10), login="10:00", logout="15:00")   # holiday, 5 h: 0.5 day
    day_log(db, alice, date(2026, 11, 8), login="10:00", logout="12:00")    # Sunday, 2 h: too short
    day_log(db, alice, date(2026, 11, 9), login="10:00", logout="19:00")    # an ordinary Monday
    got = {e["date"]: (e["days"], e["reason"]) for e in leave_policy.comp_off_eligible(db, alice)}
    assert got == {"2026-11-15": (1.0, "Weekly off"), "2026-11-10": (0.5, "Holiday: Diwali")}


def test_claim_approve_and_use_comp_off(db, boss, alice):
    day_log(db, alice, date(2026, 11, 15), login="10:00", logout="19:00")
    claim = L.claim_comp_off(CompOffClaimIn(worked_date=date(2026, 11, 15)), request=None, db=db, current_user=alice)
    assert claim["status"] == "pending" and claim["days"] == 1 and claim["expires_on"] == "2027-01-14"
    with pytest.raises(HTTPException):                                     # claimed already
        L.claim_comp_off(CompOffClaimIn(worked_date=date(2026, 11, 15)), request=None, db=db, current_user=alice)
    with pytest.raises(HTTPException):                                     # not one's own
        L.approve_comp_off(claim["id"], request=None, payload=DecisionIn(), db=db, current_user=alice)
    L.approve_comp_off(claim["id"], request=None, payload=DecisionIn(note="Thanks"), db=db, current_user=boss)

    use_on = next_weekday(0)
    assert leave_policy.comp_off_available(db, alice.id, use_on) == 1
    req = approve(db, ask(db, alice, kind="comp_off", start=use_on), boss)
    assert req.status == "approved"
    assert leave_policy.comp_off_available(db, alice.id, use_on) == 0
    with pytest.raises(HTTPException) as err:
        ask(db, alice, kind="comp_off", start=next_weekday(1))
    assert "Not enough comp-off" in err.value.detail


def test_comp_off_expires(db, alice):
    db.add(CompOffCredit(employee_id=alice.id, worked_date=date(2026, 9, 1), days=1, status="approved",
                         expires_on=date(2026, 10, 31)))
    db.commit()
    assert leave_policy.comp_off_available(db, alice.id, date(2026, 11, 18)) == 0
    assert leave_policy.comp_off_available(db, alice.id, date(2026, 10, 30)) == 1


def test_a_comp_off_day_is_a_paid_leave_day(db, alice):
    day = date(2026, 11, 16)
    db.add(LeaveRequest(employee_id=alice.id, leave_type="comp_off", start_date=day, end_date=day,
                        days_requested=1, status="approved"))
    db.commit()
    st = attendance_status.statuses_for_range(db, alice, day, day)[day][0]
    assert st.status == "comp_off_leave"
    assert payroll_service.day_value(st, ShiftResolver(db).policy(alice.id, day), day) == (1.0, 0.0)


# ── Carry-forward ────────────────────────────────────────────────────────────

def test_year_end_carries_unused_days_up_to_the_cap(db, alice, bob):
    db.add_all([LeaveBalance(employee_id=alice.id, leave_type="earned", year=2026, total_days=15, used_days=5),
                LeaveBalance(employee_id=alice.id, leave_type="casual", year=2026, total_days=12, used_days=2),
                LeaveBalance(employee_id=bob.id, leave_type="earned", year=2026, total_days=45, used_days=0)])
    db.commit()
    out = leave_policy.run_year_end(db, 2027)
    get = lambda who, kind: db.query(LeaveBalance).filter_by(employee_id=who.id, leave_type=kind, year=2027).one()  # noqa: E731
    assert (get(alice, "earned").total_days, get(alice, "earned").carried_days) == (25, 10)
    assert (get(alice, "casual").total_days, get(alice, "casual").carried_days) == (12, 0)    # casual: cap 0
    assert get(bob, "earned").carried_days == 30                                               # capped at 30
    assert out["days_carried"] == 40
    leave_policy.run_year_end(db, 2027)                                                        # again: no double
    assert get(alice, "earned").total_days == 25


def test_year_end_carries_for_someone_who_never_opened_leaves(db, alice, bob):
    """Their balance row is made when first looked at: without one they took nothing, and keep the days."""
    from datetime import datetime
    from app.models.org import LegalEntity
    from app.services import india_compliance
    ent = LegalEntity(name="Works", country="IN", currency="INR", timezone="Asia/Kolkata", payroll_pack="india",
                      is_default=True, created_at=datetime(2026, 3, 1))
    db.add(ent)
    alice.join_date, bob.join_date = date(2020, 1, 1), date(2026, 7, 10)
    db.commit()
    due = india_compliance.leave_due(db, alice, date(2027, 1, 8), india_compliance.rules_of(ent))
    assert any("year end of 2026 has not been run" in w for w in due["warnings"])
    leave_policy.run_year_end(db, 2027)
    get = lambda who: db.query(LeaveBalance).filter_by(employee_id=who.id, leave_type="earned", year=2027).one()  # noqa: E731
    assert get(alice).carried_days == 15 and get(bob).carried_days == 7.5                      # bob: joined in July
    leave_policy.run_year_end(db, 2026)                                                        # 2025: not on HR Manager yet
    assert not db.query(LeaveBalance).filter(LeaveBalance.year == 2026, LeaveBalance.carried_days > 0).count()


def test_carry_caps_follow_the_setting(monkeypatch):
    monkeypatch.setattr(settings, "LEAVE_CARRY_FORWARD", "earned:10, casual:2, sick:bad")
    assert leave_policy.carry_caps() == {"sick": 0.0, "casual": 2.0, "earned": 10.0}


# ── Weekly-off scheduler ─────────────────────────────────────────────────────

def test_a_day_can_be_made_off_or_working_for_one_person(db, admin, boss, alice, bob):
    sunday, saturday = date(2026, 11, 22), date(2026, 11, 21)
    off = lambda who, d: ShiftResolver(db).is_off(who.id, d)  # noqa: E731
    assert off(alice, sunday) and not off(alice, saturday)
    S.set_weekly_off(S.WeeklyOffIn(employee_id=alice.id, date=sunday, is_off=False), request=None, db=db,
                     current_user=boss)                                    # her manager
    S.set_weekly_off(S.WeeklyOffIn(employee_id=alice.id, date=saturday, is_off=True), request=None, db=db,
                     current_user=admin)
    assert not off(alice, sunday) and off(alice, saturday)
    assert off(bob, sunday)                                                # nobody else changes
    with pytest.raises(HTTPException) as err:                              # Boss isn't Bob's manager
        S.set_weekly_off(S.WeeklyOffIn(employee_id=bob.id, date=sunday, is_off=False), request=None, db=db,
                         current_user=boss)
    assert err.value.status_code == 403
    S.set_weekly_off(S.WeeklyOffIn(employee_id=alice.id, date=sunday, is_off=None), request=None, db=db,
                     current_user=admin)                                   # back to the shift's rule
    assert off(alice, sunday) and db.query(WeeklyOffOverride).count() == 1


def test_a_moved_weekly_off_changes_status_and_leave_days(db, admin, alice):
    sunday, wednesday = date(2026, 11, 15), date(2026, 11, 11)
    db.add_all([WeeklyOffOverride(employee_id=alice.id, date=sunday, is_off=False),
                WeeklyOffOverride(employee_id=alice.id, date=wednesday, is_off=True)])
    db.commit()
    day_log(db, alice, sunday, login="10:00", logout="19:00")
    days = attendance_status.statuses_for_range(db, alice, wednesday, sunday)
    assert days[wednesday][0].status == "weekend" and days[sunday][0].status == "present"
    assert L._count_working_days(db, alice.id, wednesday, sunday) == 4      # Thu-Sun, not Wed


def test_leave_for_a_past_absence_and_filed_for_someone(db, admin, alice, bob, boss, clock):
    from app.models.payroll import PayrollRecord
    sick = ask(db, alice, "sick", date(2026, 11, 10), date(2026, 11, 11), reason="Dengue")   # 18 Nov today
    assert sick.status == "pending" and sick.employee_id == alice.id
    with pytest.raises(HTTPException) as e:
        ask(db, alice, "sick", date(2026, 10, 1))                          # more than 31 days back
    assert e.value.status_code == 400
    filed = ask(db, boss, "casual", date(2026, 11, 13), employee_id=alice.id)
    assert filed.employee_id == alice.id and filed.status == "pending"     # her manager filed it
    with pytest.raises(HTTPException) as e:
        ask(db, alice, "casual", date(2026, 11, 13), employee_id=bob.id)   # not hers to file
    assert e.value.status_code == 403
    db.add(PayrollRecord(employee_id=bob.id, year=2026, month=10, status="final"))
    db.commit()
    with pytest.raises(HTTPException) as e:
        ask(db, admin, "sick", date(2026, 10, 29), employee_id=bob.id)     # October's payroll is final
    assert e.value.status_code == 409 and "final" in e.value.detail
    assert ask(db, admin, "sick", date(2026, 11, 2), employee_id=bob.id).employee_id == bob.id


def test_work_from_home_is_a_paid_day_not_a_leave(db, admin, alice, boss, clock):
    from app.services.attendance_status import statuses_for_day, wfh_on
    day = next_weekday(0)
    req = ask(db, alice, "wfh", day)
    assert req.is_lop is False and req.days_requested == 1
    approve(db, req, boss)
    db.refresh(req)
    assert req.status == "approved"                                   # the manager's approval is enough
    assert wfh_on(db, alice.id, day)
    clock(datetime.combine(day, time(20, 0)))
    st = statuses_for_day(db, [alice], day)[alice.id]
    assert st.status == "wfh" and st.status in payroll_service.FULL_PAY
    assert all(b.used_days == 0 for b in db.query(LeaveBalance).filter_by(employee_id=alice.id))
