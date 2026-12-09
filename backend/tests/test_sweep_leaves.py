"""Leave / leave-type / attendance / payroll sweep (QA findings L1-L36): one test or more per backend fix.
In-process, on test_timesheets' fixtures (clock at 18 Nov 2026; Boss manages Alice; Bob has no manager).

    pytest tests/test_sweep_leaves.py -v
"""
from datetime import date, datetime, timedelta

import pytest
from fastapi import HTTPException
from pydantic import ValidationError

from app.core.errors import AppError
from app.models.audit_log import AuditLog
from app.models.leave import CompOffCredit, LeaveBalance, LeaveRequest
from app.models.notification import Notification
from app.models.org import HRScope, LegalEntity
from app.models.payroll import PayrollRecord
from app.routers import attendance as attendance_router
from app.routers import leave_types as LT
from app.routers import leaves as L
from app.routers import payroll as payroll_router
from app.routers import team as team_router
from app.schemas.attendance import AttendanceDayEdit, AttendanceLogCreate
from app.schemas.leave import LeaveRequestCreate
from app.services import (attendance_status, inbox, leave_policy, leave_types, payroll_run, payroll_service,
                          statutory_files)
from test_timesheets import admin, alice, bob, boss, clock, day_log, db, emp, no_llm  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit

MON = date(2026, 12, 14)                 # a Monday ahead of the pinned clock (18 Nov 2026)
OCT = [date(2026, 10, d) for d in range(1, 32)]
WORKDAYS = [d for d in OCT if d.weekday() != 6]


def add_type(db, admin, **kw):
    data = {"code": "marriage", "names": {"en": "Marriage Leave"}, "kind": "yearly", "days": 3, **kw}
    return leave_types.save(db, admin, data)


def ask(db, who, kind, start=MON, end=None, **kw):
    return L.request_leave(LeaveRequestCreate(leave_type=kind, start_date=start, end_date=end or start, **kw),
                           request=None, db=db, current_user=who)


def approve(db, req, by):
    return L.approve_leave(req.id, request=None, db=db, current_user=by)


def bal(db, who, kind, year=2026):
    return db.query(LeaveBalance).filter_by(employee_id=who.id, leave_type=kind, year=year).one()


def problems(err) -> dict:
    return {".".join(str(x) for x in e["loc"][1:]): e["msg"] for e in err.value.detail}


@pytest.fixture
def pat(db, admin):
    return emp(db, "Pat", salary=31_000.0)                                      # 31-day month: 1,000 a day


def _hr(db, name, role):
    h = emp(db, name, role="admin")
    h.hr_role = role
    db.commit()
    return h


# ── L1 / L25: waiting requests hold the balance; LOP again at approval ──────────

def test_l1_pending_days_count_against_the_balance(db, admin, bob):
    add_type(db, admin)                                                         # 3 a year, over: LOP
    first = ask(db, bob, "marriage", MON, MON + timedelta(days=1))              # 2 days, waiting
    second = ask(db, bob, "marriage", MON + timedelta(days=2), MON + timedelta(days=3))
    assert (first.lop_days, second.lop_days, second.is_lop) == (0, 1, True)
    assert second.ledger == {"years": [{"year": 2026, "days": 2.0, "lop": 1.0}]}
    approve(db, first, admin)
    approve(db, second, admin)
    b = bal(db, bob, "marriage")
    assert (b.total_days, b.used_days, b.lop_days) == (3, 3, 1)


def test_l1_refuse_type_names_the_waiting_days(db, admin, bob):
    add_type(db, admin, over_balance="refuse")
    ask(db, bob, "marriage", MON, MON + timedelta(days=1))
    with pytest.raises(HTTPException) as err:
        ask(db, bob, "marriage", MON + timedelta(days=2), MON + timedelta(days=3))
    assert err.value.status_code == 400
    assert "Only 1 day(s) of Marriage Leave left" in err.value.detail and "2 more are in requests waiting" in err.value.detail


def test_l1_lop_is_worked_out_again_at_approval(db, admin, bob):
    add_type(db, admin)
    req = ask(db, bob, "marriage", MON, MON + timedelta(days=3))                # 4 days on 3: 1 LOP
    assert req.lop_days == 1
    leave_types.save(db, admin, {"days": 5}, "marriage")                        # HR raises the days
    done = approve(db, req, admin)
    assert (done.lop_days, done.is_lop, done.ledger["years"][0]["lop"]) == (0, False, 0)
    assert (bal(db, bob, "marriage").used_days, bal(db, bob, "marriage").lop_days) == (4, 0)


def test_l1_refuse_type_answers_409_when_short_at_approval(db, admin, bob):
    add_type(db, admin, over_balance="refuse")
    req = ask(db, bob, "marriage", MON, MON + timedelta(days=2))                # all 3
    leave_types.save(db, admin, {"days": 2}, "marriage")
    with pytest.raises(HTTPException) as err:
        approve(db, req, admin)
    assert err.value.status_code == 409 and "Only 2 day(s) of Marriage Leave left in 2026" in err.value.detail
    db.refresh(req)
    assert req.status == "pending" and bal(db, bob, "marriage").used_days == 0


def test_l25_a_decided_request_is_not_decided_again(db, admin, bob):
    req = ask(db, bob, "casual")
    approve(db, req, admin)
    with pytest.raises(HTTPException) as err:
        approve(db, req, admin)
    assert err.value.status_code == 400 and bal(db, bob, "casual").used_days == 1


# ── L2: pay steps across the year ────────────────────────────────────────────

def test_l2_pay_steps_count_earlier_leave_of_the_type_that_year(db, admin, pat):
    add_type(db, admin, code="custom", names={"en": "Custom Leave"}, kind="per_event", days=60, pay="unpaid",
             pay_tiers=[{"days": 2, "share": 1}])
    db.add(LeaveRequest(employee_id=pat.id, leave_type="custom", start_date=date(2026, 9, 1),
                        end_date=date(2026, 9, 2), status="approved", days_requested=2))   # the 2 full-pay days
    leave = [date(2026, 10, 3), date(2026, 10, 5)]                              # Sat, Mon
    db.add(LeaveRequest(employee_id=pat.id, leave_type="custom", start_date=leave[0], end_date=leave[1],
                        status="approved", days_requested=2))
    for d in WORKDAYS:
        if d not in leave:
            day_log(db, pat, d, login="10:00", logout="19:00")
    db.commit()
    r = payroll_service.compute_payroll(db, pat.id, 10, 2026)
    assert (r.paid_days, r.lop_days, r.basic_salary) == (29, 2, 29_000)


def test_l2_a_new_year_starts_the_steps_again(db, admin, pat):
    add_type(db, admin, code="custom", names={"en": "Custom Leave"}, kind="per_event", days=60, pay="unpaid",
             pay_tiers=[{"days": 2, "share": 1}])
    db.add(LeaveRequest(employee_id=pat.id, leave_type="custom", start_date=date(2025, 12, 1),
                        end_date=date(2025, 12, 2), status="approved", days_requested=2))
    leave = [date(2026, 10, 3), date(2026, 10, 5)]
    db.add(LeaveRequest(employee_id=pat.id, leave_type="custom", start_date=leave[0], end_date=leave[1],
                        status="approved", days_requested=2))
    for d in WORKDAYS:
        if d not in leave:
            day_log(db, pat, d, login="10:00", logout="19:00")
    db.commit()
    assert payroll_service.compute_payroll(db, pat.id, 10, 2026).paid_days == 31


# ── L3 / L4: a half LOP day; LOP in the year whose balance ran out ───────────

def test_l3_the_last_half_lop_day_is_half_paid(db, admin, pat):
    add_type(db, admin, code="custom", names={"en": "Custom Leave"}, days=1.5)
    leave = [date(2026, 10, 3), date(2026, 10, 5)]
    db.add(LeaveRequest(employee_id=pat.id, leave_type="custom", start_date=leave[0], end_date=leave[1],
                        status="approved", days_requested=2, lop_days=0.5, is_lop=True,
                        ledger={"years": [{"year": 2026, "days": 2.0, "lop": 0.5}]}))
    for d in WORKDAYS:
        if d not in leave:
            day_log(db, pat, d, login="10:00", logout="19:00")
    db.commit()
    r = payroll_service.compute_payroll(db, pat.id, 10, 2026)
    assert (r.paid_days, r.lop_days, r.basic_salary) == (30.5, 0.5, 30_500)
    st = attendance_status.statuses_for_range(db, pat, leave[0], leave[1])
    assert st[leave[1]][0].status == "custom_leave" and st[leave[1]][0].leave.lop == 0.5
    assert statutory_files.muster_code(st[leave[1]][0]) == "LV½/LOP½"
    rep = attendance_router.get_monthly_report(pat.id, None, 10, 2026, db, admin)
    assert (rep.unpaid_leave_days, rep.leave_by_type) == (0.5, {"custom": 2})


def test_l4_unpaid_days_fall_in_the_year_whose_balance_ran_out(db, admin, pat, clock):
    clock(datetime(2027, 1, 20, 12, 0))
    add_type(db, admin, code="custom", names={"en": "Custom Leave"}, days=3)
    db.add(LeaveRequest(employee_id=pat.id, leave_type="custom", start_date=date(2026, 12, 30),
                        end_date=date(2027, 1, 2), status="approved", days_requested=4, lop_days=1, is_lop=True,
                        ledger={"years": [{"year": 2026, "days": 2.0, "lop": 1.0},
                                          {"year": 2027, "days": 2.0, "lop": 0.0}]}))
    for d in (date(2026, 12, 1) + timedelta(days=i) for i in range(29)):
        if d.weekday() != 6:
            day_log(db, pat, d, login="10:00", logout="19:00")
    db.commit()
    st = attendance_status.statuses_for_range(db, pat, date(2026, 12, 30), date(2027, 1, 2))
    assert [st[d][0].status for d in sorted(st)] == ["custom_leave", "unpaid_leave", "custom_leave", "custom_leave"]
    r = payroll_service.compute_payroll(db, pat.id, 12, 2026)
    assert (r.paid_days, r.lop_days, r.basic_salary) == (30, 1, 30_000)


# ── L5 / L20 / L22: rules fixed once leave was taken ─────────────────────────

def test_l5_pay_steps_basis_and_company_lock_once_requested(db, admin, bob):
    ent = LegalEntity(name="ABC", country="IN", currency="INR", timezone="Asia/Kolkata", weekend_days=[6],
                      payroll_pack="india", registration={}, rules={}, is_default=True)
    db.add(ent)
    db.commit()
    add_type(db, admin)
    leave_types.save(db, admin, {"pay": "half"}, "marriage")                    # nobody asked yet: fine
    ask(db, bob, "marriage")
    with pytest.raises(HTTPException) as err:
        leave_types.save(db, admin, {"pay": "full", "day_basis": "calendar", "entity_id": ent.id,
                                     "pay_tiers": [{"days": 1, "share": 1}]}, "marriage")
    p = problems(err)
    assert set(p) == {"pay", "day_basis", "entity_id", "pay_tiers"}
    assert p["pay"] == "Leave was taken with this type: switch it off and add a new type for new rules"
    leave_types.save(db, admin, {"pay": "half", "day_basis": "working", "pay_tiers": [], "days": 4}, "marriage")
    row = LT.admin_types(db, admin)["types"]
    assert next(t for t in row if t["code"] == "marriage")["locked_rules"] == ["day_basis", "pay", "pay_tiers",
                                                                               "entity_id"]


def test_l22_a_balance_merely_made_does_not_fix_the_code(db, admin, bob):
    add_type(db, admin)
    L.get_leave_balance(bob.id, None, db, bob)                                  # makes the 0-used row
    assert leave_types.used(db, "marriage") is False
    leave_types.save(db, admin, {"code": "wedding", "kind": "per_event", "days": 3}, "marriage")
    assert db.query(LeaveBalance).filter_by(leave_type="marriage").count() == 0
    b = db.query(LeaveBalance).filter_by(employee_id=bob.id, leave_type="wedding").one()
    b.used_days = 1
    db.commit()
    assert leave_types.used(db, "wedding") is True


# ── L6: pay fields need the pay area ─────────────────────────────────────────

def test_l6_assistant_hr_cannot_change_pay_fields(db, admin):
    asst = _hr(db, "Asst", "assistant")
    with pytest.raises(HTTPException) as err:
        add_type(db, asst, pay="half")
    assert err.value.status_code == 403
    add_type(db, asst)                                                          # default pay: fine
    for change in ({"over_balance": "refuse"}, {"encashable": True}, {"pay_tiers": [{"days": 1, "share": 0.5}]}):
        with pytest.raises(HTTPException) as err:
            leave_types.save(db, asst, change, "marriage")
        assert err.value.status_code == 403
    leave_types.save(db, asst, {"names": {"en": "Wedding Leave"}, "over_balance": "lop"}, "marriage")  # unchanged
    assert LT.admin_types(db, asst)["can_change_pay"] is False and LT.admin_types(db, admin)["can_change_pay"] is True


# ── L7: within employment ────────────────────────────────────────────────────

def test_l7_no_leave_before_joining_or_after_the_last_day(db, admin, bob):
    bob.join_date = datetime(2026, 12, 15)
    bob.last_working_day = date(2026, 12, 17)
    db.commit()
    with pytest.raises(HTTPException) as err:
        ask(db, bob, "casual", MON)
    assert err.value.status_code == 422 and "joins on 15 Dec 2026" in problems(err)["start_date"]
    with pytest.raises(HTTPException) as err:
        ask(db, bob, "casual", MON + timedelta(days=2), MON + timedelta(days=4))
    assert "last working day is 17 Dec 2026" in problems(err)["end_date"]
    with pytest.raises(HTTPException) as err:
        ask(db, bob, "casual", MON + timedelta(days=4))
    assert "start_date" in problems(err)
    assert ask(db, bob, "casual", MON + timedelta(days=1), MON + timedelta(days=3)).days_requested == 3


# ── L8: next to each other: one event ────────────────────────────────────────

def test_l8_adjacent_per_event_requests_are_one_event(db, admin, bob):
    add_type(db, admin, code="bereavement", names={"en": "Bereavement Leave"}, kind="per_event", days=3,
             over_balance="refuse")
    approve(db, ask(db, bob, "bereavement", MON + timedelta(days=3), MON + timedelta(days=5)), admin)  # Thu-Sat
    with pytest.raises(HTTPException) as err:
        ask(db, bob, "bereavement", MON + timedelta(days=7))                    # Monday: only Sunday between
    assert err.value.status_code == 400 and "3 already asked for right next to these dates" in err.value.detail
    assert ask(db, bob, "bereavement", MON + timedelta(days=9)).lop_days == 0   # Wednesday: a working day between
    with pytest.raises(HTTPException):
        ask(db, bob, "bereavement", MON + timedelta(days=2))                    # the Wednesday before


def test_l8_with_lop_the_rest_of_the_event_is_unpaid(db, admin, bob):
    add_type(db, admin, code="bereavement", names={"en": "Bereavement Leave"}, kind="per_event", days=3)
    ask(db, bob, "bereavement", MON, MON + timedelta(days=1))                   # Mon-Tue, waiting
    nxt = ask(db, bob, "bereavement", MON + timedelta(days=2), MON + timedelta(days=3))     # Wed-Thu
    assert (nxt.days_requested, nxt.lop_days, nxt.is_lop) == (2, 1, True)


# ── L9: a month is finalised once it is over ─────────────────────────────────

def test_l9_finalising_before_the_month_ends_needs_early_and_a_reason(db, admin, pat):
    day_log(db, pat, date(2026, 11, 2), login="10:00", logout="19:00")
    day_log(db, pat, date(2026, 10, 5), login="10:00", logout="19:00")
    nov = payroll_service.compute_payroll(db, pat.id, 11, 2026)                 # clock: 18 Nov
    oct_ = payroll_service.compute_payroll(db, pat.id, 10, 2026)
    with pytest.raises(payroll_run.MonthNotOver) as err:
        payroll_run.finalise(db, [nov.id], admin)
    assert "November 2026 has not ended yet" in str(err.value)
    assert [r.id for r in payroll_run.finalise(db, [oct_.id], admin)] == [oct_.id]
    with pytest.raises(AppError) as err:
        payroll_router.finalise(payroll_router.FinaliseIn(record_ids=[nov.id]), request=None, db=db,
                                current_user=admin)
    assert (err.value.status_code, err.value.code) == (409, "month_not_over")
    with pytest.raises(HTTPException) as err:
        payroll_router.finalise(payroll_router.FinaliseIn(record_ids=[nov.id], early=True), request=None, db=db,
                                current_user=admin)
    assert err.value.status_code == 422 and "reason" in problems(err)
    out = payroll_router.finalise(payroll_router.FinaliseIn(record_ids=[nov.id], early=True,
                                                            reason="Pat leaves on 20 Nov"),
                                  request=None, db=db, current_user=admin)
    assert out["finalised"] == 1 and db.get(PayrollRecord, nov.id).status == "final"
    log = db.query(AuditLog).filter_by(action="payroll_finalised").order_by(AuditLog.id.desc()).first()
    assert log.details["early"] is True and log.details["reason"] == "Pat leaves on 20 Nov"


def test_l9_off_cycle_payslips_are_not_held_to_the_month(db, admin, pat):
    day_log(db, pat, date(2026, 11, 2), login="10:00", logout="19:00")
    nov = payroll_service.compute_payroll(db, pat.id, 11, 2026)
    nov.run_kind = "off_cycle"
    db.commit()
    assert len(payroll_run.finalise(db, [nov.id], admin)) == 1


# ── L10 / L36: HR's day edit follows the leave rules ─────────────────────────

def _edit(db, admin, who, day, **times):
    return attendance_router.edit_attendance_day(AttendanceDayEdit(employee_id=who.id, date=day, **times),
                                                 request=None, db=db, current_user=admin)


def test_l10_day_edit_refuses_final_payroll_leave_and_outside_employment(db, admin, bob, pat):
    day = date(2026, 11, 10)
    add_type(db, admin)
    db.add(LeaveRequest(employee_id=bob.id, leave_type="marriage", start_date=day, end_date=day, status="approved",
                        days_requested=1))
    db.commit()
    with pytest.raises(HTTPException) as err:
        _edit(db, admin, bob, day, login_time="09:00", logout_time="18:00")
    assert err.value.status_code == 409 and "approved Marriage Leave that day" in err.value.detail
    pat.join_date = datetime(2026, 11, 12)
    db.commit()
    with pytest.raises(HTTPException) as err:
        _edit(db, admin, pat, day, login_time="09:00", logout_time="18:00")
    assert err.value.status_code == 422 and "joined on 2026-11-12" in problems(err)["date"]
    day_log(db, bob, date(2026, 10, 5), login="10:00", logout="19:00")
    rec = payroll_service.compute_payroll(db, bob.id, 10, 2026)
    rec.status = "final"
    db.commit()
    with pytest.raises(HTTPException) as err:
        _edit(db, admin, bob, date(2026, 10, 12), login_time="09:00", logout_time="18:00")
    assert err.value.status_code == 409 and "payroll is final" in err.value.detail
    assert _edit(db, admin, bob, date(2026, 11, 11), login_time="09:00", logout_time="18:00")["status"] == "present"


def test_l36_hr_log_names_the_leave_type(db, admin, bob):
    add_type(db, admin)
    day = date(2026, 11, 10)
    db.add(LeaveRequest(employee_id=bob.id, leave_type="marriage", start_date=day, end_date=day, status="approved",
                        days_requested=1))
    db.commit()
    with pytest.raises(HTTPException) as err:
        attendance_router._hr_logged(db, AttendanceLogCreate(employee_id=bob.id, date=day,
                                                             login_time=datetime(2026, 11, 10, 9, 0)), None)
    assert "on approved Marriage Leave that day" in err.value.detail


# ── L11: the muster counts presence from the status ──────────────────────────

def test_l11_system_muster_codes_are_refused(db, admin):
    for code in ("P", "pl", "A", "WO", "LOP", "HD", "LV", "P(X)"):
        with pytest.raises(HTTPException) as err:
            add_type(db, admin, muster_code=code)
        assert "the muster's own" in problems(err)["muster_code"]
    assert add_type(db, admin, muster_code="ML").muster_code == "ML"
    assert leave_types.save(db, admin, {"muster_code": "P(HOME)"}, "wfh").muster_code == "P(HOME)"   # WFH is present


def test_l11_days_present_follow_the_status(db, admin):
    DS = attendance_status.DayStatus
    half = attendance_status._mark("casual_leave", "first", "casual", 1.0)
    cases = [(DS("present"), 1), (DS("late"), 1), (DS("wfh"), 1), (DS("half_day"), 0.5),
             (DS("present", leave=half, half_leave="first"), 0.5), (DS("casual_leave", leave=half), 0),
             (DS("absent"), 0), (DS("weekend"), 0)]
    assert [statutory_files.muster_present(st) for st, _ in cases] == [n for _, n in cases]


# ── L12 / L16: who has to approve ────────────────────────────────────────────

def test_l12_half_pay_and_unpaid_types_need_hr_and_say_so(db, admin, boss, alice, monkeypatch):
    sent = []
    from app.services import webhooks
    monkeypatch.setattr(webhooks, "emit", lambda db, event, data: sent.append((event, data)) or 0)
    add_type(db, admin, code="halfpay", names={"en": "Half Pay Leave"}, kind="per_event", days=10, pay="half")
    add_type(db, admin, code="nopay", names={"en": "No Pay Leave"}, kind="per_event", days=10, pay="unpaid")
    a = ask(db, alice, "halfpay")
    b = ask(db, alice, "nopay", MON + timedelta(days=1))
    assert [d["unpaid"] for e, d in sent if e == "leave.requested"] == [True, True]
    subs = {i["id"]: i["subtitle"] for i in inbox.items_for(db, boss) if i["kind"] == "leave"}
    assert subs[a.id].endswith(" · part paid") and subs[b.id].endswith(" · unpaid")
    assert approve(db, a, boss).status == "pending_hr" and approve(db, b, boss).status == "pending_hr"


def test_l16_needs_hr_holds_for_work_from_home(db, admin, boss, alice):
    assert approve(db, ask(db, alice, "wfh"), boss).status == "approved"
    leave_types.save(db, admin, {"needs_hr": True}, "wfh")
    assert approve(db, ask(db, alice, "wfh", MON + timedelta(days=1)), boss).status == "pending_hr"


# ── L13: a yearly type's new days reach this year's balances ─────────────────

def test_l13_changing_days_updates_balances_never_below_used(db, admin, alice, bob):
    add_type(db, admin, days=3)
    approve(db, ask(db, bob, "marriage", MON, MON + timedelta(days=2)), admin)  # Bob used all 3
    L.get_leave_balance(alice.id, None, db, alice)
    out = LT.change_type("marriage", LT.LeaveTypeIn(days=5), request=None, db=db, current_user=admin)
    assert out["balances_changed"] == 2
    assert (bal(db, alice, "marriage").total_days, bal(db, bob, "marriage").total_days) == (5, 5)
    out = LT.change_type("marriage", LT.LeaveTypeIn(days=1), request=None, db=db, current_user=admin)
    assert (bal(db, alice, "marriage").total_days, bal(db, bob, "marriage").total_days) == (1, 3)
    assert out["balances_changed"] == 2


# ── L14: switching off a type in use ─────────────────────────────────────────

def test_l14_switched_off_type_keeps_waiting_requests_balances_and_carry(db, admin, bob):
    add_type(db, admin, days=5, carry_cap=5)
    done = approve(db, ask(db, bob, "marriage", MON), admin)
    waiting = ask(db, bob, "marriage", MON + timedelta(days=1))
    row = next(t for t in LT.admin_types(db, admin)["types"] if t["code"] == "marriage")
    assert (row["pending"], row["approved_this_year"]) == (1, 1)
    LT.switch_off("marriage", request=None, db=db, current_user=admin)
    shown = {b.leave_type: b for b in L.get_leave_balance(bob.id, None, db, bob)}
    assert shown["marriage"].active is False and shown["marriage"].pending_days == 1
    assert shown["marriage"].remaining_days == 4 and shown["casual"].active is True
    assert approve(db, waiting, admin).status == "approved"                    # still approvable
    leave_policy.run_year_end(db, 2027)
    assert bal(db, bob, "marriage", 2027).carried_days == 3 and done.status == "approved"


def test_l14_switched_off_type_with_nothing_left_is_not_shown(db, admin, bob):
    add_type(db, admin, days=5)
    leave_types.switch(db, admin, "marriage", False)
    db.add(LeaveBalance(employee_id=bob.id, leave_type="marriage", year=2026, total_days=0, used_days=0,
                        lop_days=0, carried_days=0))
    db.commit()
    assert "marriage" not in [b.leave_type for b in L.get_leave_balance(bob.id, None, db, bob)]
    leave_policy.run_year_end(db, 2027)
    assert db.query(LeaveBalance).filter_by(leave_type="marriage", year=2027).count() == 0


# ── L17: only HR who cover the person and may approve hear of it ─────────────

def test_l17_notifies_only_covering_hr_who_can_approve(db, admin, bob):
    home = LegalEntity(name="Home", country="IN", currency="INR", timezone="Asia/Kolkata", weekend_days=[6],
                       payroll_pack="india", registration={}, rules={}, is_default=True)
    other = LegalEntity(name="Other", country="IN", currency="INR", timezone="Asia/Kolkata", weekend_days=[6],
                        payroll_pack="india", registration={}, rules={})
    db.add_all([home, other])
    db.commit()
    far = _hr(db, "Far", "full")
    db.add(HRScope(employee_id=far.id, entity_id=other.id))
    auditor = _hr(db, "Audit", "auditor")
    db.commit()
    ask(db, bob, "casual")
    told = {n.employee_id for n in db.query(Notification).filter_by(category="leave")}
    assert admin.id in told and far.id not in told and auditor.id not in told


# ── L23: one name per type ───────────────────────────────────────────────────

def test_l23_duplicate_names_are_refused(db, admin):
    with pytest.raises(HTTPException) as err:
        add_type(db, admin, names={"en": "  casual   LEAVE "})
    assert "Casual Leave already has this name" in problems(err)["names.en"]
    add_type(db, admin)
    with pytest.raises(HTTPException) as err:
        add_type(db, admin, code="wedding", names={"en": "marriage leave", "hi": "शादी"})
    assert set(problems(err)) == {"names.en"}
    with pytest.raises(HTTPException) as err:
        leave_types.save(db, admin, {"names": {"en": "Marriage Leave"}}, "sick")
    assert "names.en" in problems(err)
    leave_types.save(db, admin, {"names": {"en": "Marriage Leave", "hi": "विवाह"}}, "marriage")   # its own name
    leave_types.switch(db, admin, "marriage", False)                            # switched off: the name is free
    add_type(db, admin, code="wedding", names={"en": "Marriage Leave"})
    with pytest.raises(HTTPException) as err:
        leave_types.switch(db, admin, "marriage", True)                         # two of one name: not again
    assert "names.en" in problems(err)


# ── L24: paging ──────────────────────────────────────────────────────────────

def test_l24_pending_lists_page_with_totals(db, admin, boss, alice, bob):
    for i in range(3):
        ask(db, bob, "casual", MON + timedelta(days=i))
        ask(db, alice, "casual", MON + timedelta(days=i))
    page = L.get_pending_leaves(page=2, size=4, db=db, current_user=admin)
    assert (page["total"], page["page"], len(page["items"])) == (6, 2, 2)
    assert len(L.get_pending_leaves(db=db, current_user=admin)) == 6           # no page: the whole list
    team = team_router.team_pending_leaves(page=1, size=2, db=db, current_user=boss)
    assert (team["total"], len(team["pending"])) == (3, 2)
    for i in range(3):
        db.add(CompOffCredit(employee_id=alice.id, worked_date=date(2026, 11, 1 + i), days=1, status="pending",
                             expires_on=date(2027, 1, 1)))
    db.commit()
    co = L.list_comp_off(scope="team", status="pending", page=1, size=2, db=db, current_user=boss)
    assert (co["total"], len(co["items"])) == (3, 2)


# ── L27: the person's own today ──────────────────────────────────────────────

def test_l27_balance_year_is_the_persons_local_year(db, bob, clock):
    clock(datetime(2027, 1, 1, 1, 30))                                          # 31 Dec 20:00 UTC
    assert {b.year for b in L.get_leave_balance(bob.id, None, db, bob)} == {2027}
    assert L.get_leave_extras(bob.id, None, db, bob)["short"]["year"] == 2027


# ── L30 / L31 / L32 / L33: the type form's checks ────────────────────────────

def test_l30_half_day_steps_and_days_on_a_kind_change(db, admin):
    with pytest.raises(HTTPException) as err:
        add_type(db, admin, days=1.3, carry_cap=0.2, pay_tiers=[{"days": 1.25, "share": 1}])
    assert set(problems(err)) == {"days", "carry_cap", "pay_tiers.0.days"}
    add_type(db, admin, code="study", names={"en": "Study Leave"}, kind="none")
    with pytest.raises(HTTPException) as err:
        leave_types.save(db, admin, {"kind": "yearly"}, "study")
    assert problems(err) == {"days": "Required"}


def test_l31_employees_get_names_only(db, admin, alice):
    add_type(db, admin, pay="half")
    rows = LT.list_types(employee_id=None, every=True, db=db, current_user=alice)
    assert set(rows[0]) == {"code", "name", "names", "builtin", "active", "kind", "event"}      # 38 D: the date it names
    assert "pay" in LT.list_types(employee_id=None, every=True, db=db, current_user=admin)[0]


def test_l32_unknown_fields_are_refused():
    with pytest.raises(ValidationError):
        LT.LeaveTypeIn(code="x1", paid=True)
    with pytest.raises(ValidationError):
        LT.TierIn(days=1, share=1, extra=2)


def test_l33_a_stale_edit_gets_412(db, admin):
    add_type(db, admin)
    seen = next(t for t in LT.admin_types(db, admin)["types"] if t["code"] == "marriage")["version"]
    LT.change_type("marriage", LT.LeaveTypeIn(days=4), request=None, db=db, if_match=f'"{seen}"', current_user=admin)
    with pytest.raises(AppError) as err:
        LT.change_type("marriage", LT.LeaveTypeIn(days=5), request=None, db=db, if_match=f'"{seen}"',
                       current_user=admin)
    assert (err.value.status_code, err.value.code) == (412, "edit_conflict")
    built = next(t for t in LT.admin_types(db, admin)["types"] if t["code"] == "sick")["version"]
    assert built == "0"
    LT.change_type("sick", LT.LeaveTypeIn(days=7), request=None, db=db, if_match='"0"', current_user=admin)


# ── API fuzz: bounds on attendance and payroll inputs ────────────────────────

@pytest.fixture
def api_as(db, admin):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.core.database import get_db
    from app.core.dependencies import get_current_user
    api = FastAPI()
    for r in (attendance_router.router, payroll_router.router):
        api.include_router(r, prefix="/api")
    api.dependency_overrides[get_db] = lambda: db
    who = {"user": admin}
    api.dependency_overrides[get_current_user] = lambda: who["user"]

    def as_(user):
        who["user"] = user
        return TestClient(api)
    return as_


def test_fuzz_attendance_years_months_pages_and_ids_are_bounded(api_as, admin, bob):
    c = api_as(admin)
    for path in (f"/api/attendance/monthly-report/{bob.id}?year=10000&month=1",
                 f"/api/attendance/monthly-report/{bob.id}?year=2026&month=13",
                 f"/api/attendance/monthly-report/{bob.id}?year=2026&month=0",
                 "/api/attendance/monthly-report/99999999999?year=2026&month=1",
                 "/api/attendance/summary/99999999999",
                 "/api/attendance/today?page=100001", "/api/attendance/today?location_id=99999999999",
                 "/api/attendance/daily-punches?page=100001",
                 "/api/attendance/live?after=99999999999", "/api/attendance/camera-log?employee_id=99999999999"):
        assert c.get(path).status_code == 422, path
    assert c.get(f"/api/attendance/monthly-report/{bob.id}?year=2026&month=10").status_code == 200
    assert api_as(bob).get("/api/attendance/today?page=1&size=10").status_code == 200    # an employee: own rows


def test_fuzz_payroll_ids_are_real_integers_in_range(api_as, admin):
    c = api_as(admin)
    for body in ({"record_ids": [False]}, {"record_ids": [True]}, {"record_ids": ["3"]}, {"record_ids": [0]},
                 {"record_ids": [2_147_483_648]}):
        assert c.post("/api/payroll/finalise", json=body).status_code == 422, body
    for extra in ({"location_id": 2_147_483_648}, {"entity_id": 0}, {"location_id": True}):
        assert c.post("/api/payroll/run", json={"year": 2026, "month": 10, **extra}).status_code == 422, extra
    assert payroll_router.FinaliseIn(record_ids=[5]).record_ids == [5]
