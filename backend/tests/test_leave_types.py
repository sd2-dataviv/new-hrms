"""Roadmap 38 A-B: custom leave types (table, requests, balances, cancel) and pay / reports following the type.
In-process, on test_timesheets' fixtures (clock at 18 Nov 2026; Boss manages Alice; Bob has no manager).

    pytest tests/test_leave_types.py -v
"""
from datetime import date, datetime, time, timedelta

import pytest
from fastapi import HTTPException

from app.models.holiday import Holiday
from app.models.leave import LeaveBalance, LeaveRequest, LeaveType
from app.models.notification import Notification
from app.models.org import LegalEntity
from app.routers import attendance as attendance_router
from app.routers import leave_types as LT
from app.routers import leaves as L
from app.schemas.leave import DecisionIn, LeaveRequestCreate
from app.services import (attendance_status, bulk_import, inbox, leave_policy, leave_types, payroll_service,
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
    return {".".join(e["loc"][1:]): e["msg"] for e in err.value.detail}


# ── The built-ins ────────────────────────────────────────────────────────────

def test_the_seven_built_ins_work_without_rows(db, alice):
    assert [t.code for t in leave_types.available(db, alice)] == ["casual", "sick", "earned", "comp_off", "short", "wfh", "unpaid"]
    assert leave_types.yearly_codes(db) == ["casual", "sick", "earned"]
    assert {c: leave_types.days_of(db, c) for c in ("sick", "casual", "earned")} == {"sick": 6, "casual": 12, "earned": 15}
    assert leave_types.label(db, "earned") == "Paid Leave" and leave_types.label(db, "marriage") == "marriage"


def test_a_built_in_row_changes_its_days_but_not_its_rules(db, admin, alice):
    leave_types.save(db, admin, {"days": 10, "names": {"hi": "आकस्मिक"}}, "casual")
    assert leave_policy.entitled_days(db, alice.id, "casual", 2026) == 10
    assert leave_types.label(db, "casual", "hi") == "आकस्मिक" and leave_types.label(db, "casual") == "Casual Leave"
    with pytest.raises(HTTPException) as err:
        leave_types.save(db, admin, {"pay": "half", "day_basis": "calendar"}, "casual")
    assert "Fixed for a built-in" in problems(err)["day_basis"]


# ── HR adds a type ───────────────────────────────────────────────────────────

def test_hr_adds_a_type_with_field_checks(db, admin):
    with pytest.raises(HTTPException) as err:
        leave_types.save(db, admin, {"code": "Marriage!", "names": {"en": ""}, "kind": "yearly"})
    p = problems(err)
    assert set(p) == {"code", "names.en", "days"}
    for taken in ("casual", "unpaid", "approve"):
        with pytest.raises(HTTPException) as err:
            add_type(db, admin, code=taken)
        assert "taken by the system" in problems(err)["code"]
    with pytest.raises(HTTPException) as err:
        add_type(db, admin, pay_tiers=[{"days": 0, "share": 2}])
    assert set(problems(err)) == {"pay_tiers.0.days", "pay_tiers.0.share"}
    t = add_type(db, admin, muster_code="ml", carry_cap=2)
    assert (t.code, t.name(), t.kind, t.days, t.muster_code, t.carry_cap, t.active) == \
        ("marriage", "Marriage Leave", "yearly", 3, "ML", 2, True)
    with pytest.raises(HTTPException) as err:
        add_type(db, admin)
    assert "already exists" in problems(err)["code"]
    assert db.query(LeaveType).count() == 1


def test_the_api_lists_switches_off_and_on(db, admin, alice):
    LT.add_type(LT.LeaveTypeIn(code="hajj", names={"en": "Hajj Leave"}, kind="per_event", days=10),
                request=None, db=db, current_user=admin)
    codes = lambda every=False: [t["code"] for t in LT.list_types(employee_id=None, every=every, db=db,  # noqa: E731
                                                                   current_user=alice)]
    assert "hajj" in codes()
    off = LT.switch_off("hajj", request=None, db=db, current_user=admin)
    assert off["active"] is False and "hajj" not in codes() and "hajj" in codes(every=True)
    listed = {t["code"]: t for t in LT.admin_types(db, admin)["types"]}
    assert listed["hajj"]["active"] is False and listed["casual"]["builtin"] and listed["hajj"]["used"] is False
    on = LT.change_type("hajj", LT.LeaveTypeIn(active=True), request=None, db=db, current_user=admin)
    assert on["active"] is True and codes(every=True)[:3] == ["casual", "sick", "earned"]


def test_code_and_kind_are_fixed_once_used(db, admin, bob):
    add_type(db, admin, days=5)
    approve(db, ask(db, bob, "marriage"), admin)
    with pytest.raises(HTTPException) as err:
        leave_types.save(db, admin, {"code": "wedding", "kind": "per_event"}, "marriage")
    p = problems(err)
    assert "can't change" in p["code"] and "can't change" in p["kind"]
    leave_types.save(db, admin, {"names": {"en": "Wedding Leave"}}, "marriage")
    assert leave_types.label(db, "marriage") == "Wedding Leave"


# ── Yearly balance, LOP, cancel ──────────────────────────────────────────────

def test_custom_yearly_type_balance_lop_and_cancel_restores(db, admin, boss, alice):
    add_type(db, admin)                                                         # 3 days a year, over: LOP
    req = ask(db, alice, "marriage", MON, MON + timedelta(days=3))              # Mon-Thu: 4 days
    assert (req.days_requested, req.lop_days, req.is_lop) == (4, 1, True)
    assert req.ledger == {"years": [{"year": 2026, "days": 4.0, "lop": 1.0}]}
    assert approve(db, req, boss).status == "pending_hr"                        # unpaid: HR too
    approve(db, req, admin)
    b = bal(db, alice, "marriage")
    assert (b.total_days, b.used_days, b.lop_days) == (3, 3, 1)
    L.cancel_leave(req.id, request=None, payload=DecisionIn(), db=db, current_user=admin)
    db.refresh(b)
    assert (b.used_days, b.lop_days, req.status) == (0, 0, "cancelled")
    assert "marriage" in [x.leave_type for x in L.get_leave_balance(alice.id, None, db, alice)]


def test_refuse_over_the_balance(db, admin, bob):
    add_type(db, admin, over_balance="refuse")
    with pytest.raises(HTTPException) as err:
        ask(db, bob, "marriage", MON, MON + timedelta(days=3))
    assert err.value.status_code == 400 and "Only 3 day(s) of Marriage Leave left" in err.value.detail
    assert ask(db, bob, "marriage", MON, MON + timedelta(days=2)).lop_days == 0


def test_a_type_can_always_need_hr(db, admin, boss, alice):
    add_type(db, admin, needs_hr=True)
    req = ask(db, alice, "marriage")
    assert approve(db, req, boss).status == "pending_hr"


def test_year_end_carries_a_custom_type_up_to_its_cap(db, admin, alice):
    add_type(db, admin, days=10, carry_cap=4)
    db.add(LeaveBalance(employee_id=alice.id, leave_type="marriage", year=2026, total_days=10, used_days=1,
                        lop_days=0, carried_days=0))
    db.commit()
    out = leave_policy.run_year_end(db, 2027)
    b = bal(db, alice, "marriage", 2027)
    assert (b.total_days, b.carried_days, out["caps"]["marriage"]) == (14, 4, 4)


# ── Per event, no balance ────────────────────────────────────────────────────

def test_per_event_type_has_no_balance_and_a_limit_a_time(db, admin, bob):
    add_type(db, admin, code="bereavement", names={"en": "Bereavement Leave"}, kind="per_event", days=3,
             over_balance="refuse")
    with pytest.raises(HTTPException) as err:
        ask(db, bob, "bereavement", MON, MON + timedelta(days=3))
    assert "up to 3 day(s) at a time" in err.value.detail
    req = approve(db, ask(db, bob, "bereavement", MON, MON + timedelta(days=2)), admin)
    assert (req.status, req.days_requested, req.lop_days, req.ledger) == ("approved", 3, 0, None)
    req2 = approve(db, ask(db, bob, "bereavement", MON + timedelta(days=7), MON + timedelta(days=9)), admin)
    assert req2.status == "approved"                                            # no yearly balance to run out
    assert db.query(LeaveBalance).filter_by(leave_type="bereavement").count() == 0
    leave_types.save(db, admin, {"over_balance": "lop"}, "bereavement")
    over = ask(db, bob, "bereavement", MON + timedelta(days=14), MON + timedelta(days=17))
    assert (over.days_requested, over.lop_days) == (4, 1)


def test_per_event_request_over_the_new_year_is_not_split(db, admin, bob):
    add_type(db, admin, code="bereavement", names={"en": "Bereavement Leave"}, kind="per_event", days=5)
    req = approve(db, ask(db, bob, "bereavement", date(2026, 12, 30), date(2027, 1, 2)), admin)   # Wed-Sat
    assert (req.days_requested, req.ledger) == (4, None)
    assert db.query(LeaveBalance).filter_by(employee_id=bob.id).count() == 0
    L.cancel_leave(req.id, request=None, payload=DecisionIn(), db=db, current_user=admin)
    assert req.status == "cancelled" and db.query(LeaveBalance).count() == 0


# ── Who may use it ───────────────────────────────────────────────────────────

def _entity(db, name, default=False):
    e = LegalEntity(name=name, country="IN", currency="INR", timezone="Asia/Kolkata", weekend_days=[6],
                    payroll_pack="india", registration={}, rules={}, is_default=default)
    db.add(e)
    db.commit()
    return e


def test_switched_off_and_other_company_types_are_refused(db, admin, alice):
    mine, other = _entity(db, "ABC India", default=True), _entity(db, "ABC Gulf")
    add_type(db, admin, code="mine_only", names={"en": "Site Leave"}, entity_id=mine.id)
    add_type(db, admin, code="gulf_only", names={"en": "Hajj Leave"}, entity_id=other.id)
    add_type(db, admin, code="old_type", names={"en": "Old Leave"})
    leave_types.switch(db, admin, "old_type", False)
    codes = [t.code for t in leave_types.available(db, alice)]
    assert "mine_only" in codes and "gulf_only" not in codes and "old_type" not in codes
    for code, why in (("gulf_only", "not a leave type of Alice's company"), ("old_type", "switched off"),
                      ("nonsense", "Unknown leave type")):
        with pytest.raises(HTTPException) as err:
            ask(db, alice, code)
        assert err.value.status_code == 422 and why in problems(err)["leave_type"]
    assert ask(db, alice, "mine_only").status == "pending"


def test_a_whole_day_type_refuses_a_half_day(db, admin, bob):
    add_type(db, admin, half_day_allowed=False)
    with pytest.raises(HTTPException) as err:
        ask(db, bob, "marriage", half_day="first")
    assert "whole days" in problems(err)["half_day"]


# ── Calendar days ────────────────────────────────────────────────────────────

def test_calendar_day_type_counts_offs_and_holidays(db, admin, bob):
    add_type(db, admin, code="maternity", names={"en": "Maternity Leave"}, kind="per_event", days=60,
             day_basis="calendar", muster_code="ML")
    db.add(Holiday(name="Founders' Day", date=MON + timedelta(days=2)))
    db.commit()
    req = approve(db, ask(db, bob, "maternity", MON, MON + timedelta(days=6)), admin)     # Mon-Sun
    assert req.days_requested == 7
    assert approve(db, ask(db, bob, "casual", MON + timedelta(days=7), MON + timedelta(days=13)), admin) \
        .days_requested == 6                                                    # a working-day type: Sunday skipped
    st = attendance_status.statuses_for_range(db, bob, MON, MON + timedelta(days=13))
    assert st[MON + timedelta(days=2)][0].status == "maternity_leave"           # the holiday inside
    assert st[MON + timedelta(days=6)][0].status == "maternity_leave"           # the Sunday inside
    assert st[MON + timedelta(days=13)][0].status == "weekend"                  # casual: Sunday stays off
    assert statutory_files.muster_code(st[MON][0]) == "ML"


# ── Pay follows the type ─────────────────────────────────────────────────────

@pytest.fixture
def pat(db, admin):
    e = emp(db, "Pat", salary=31_000.0)                                         # October: 1,000 a day
    return e


def _october(db, who, kind, days, code="custom"):
    leave_days = WORKDAYS[2:2 + days]                                           # from Sat 3 Oct
    for d in WORKDAYS:
        if d not in leave_days:
            day_log(db, who, d, login="10:00", logout="19:00")
    db.add(LeaveRequest(employee_id=who.id, leave_type=code, start_date=leave_days[0], end_date=leave_days[-1],
                        status="approved", days_requested=len(leave_days)))
    db.commit()
    return payroll_service.compute_payroll(db, who.id, 10, 2026)


@pytest.mark.parametrize("rule, paid", [
    ({"pay": "full"}, 31), ({"pay": "half"}, 30), ({"pay": "unpaid"}, 29),
    ({"pay": "half", "pay_tiers": [{"days": 1, "share": 1}]}, 30.5),
])
def test_payroll_pays_full_half_unpaid_and_tiers(db, admin, pat, rule, paid):
    add_type(db, admin, code="custom", names={"en": "Custom Leave"}, kind="per_event", days=10, **rule)
    r = _october(db, pat, "custom", 2)                                          # Sat 3 and Mon 5 Oct
    assert r.paid_days == paid and r.basic_salary == round(paid * 1000, 2)


def test_tiers_count_per_request_across_months(db, admin, pat):
    add_type(db, admin, code="custom", names={"en": "Custom Leave"}, kind="per_event", days=60, pay="unpaid",
             day_basis="calendar", pay_tiers=[{"days": 30, "share": 1}, {"days": 10, "share": 0.5}])
    db.add(LeaveRequest(employee_id=pat.id, leave_type="custom", start_date=date(2026, 9, 6),
                        end_date=date(2026, 10, 20), status="approved", days_requested=45))
    for d in WORKDAYS:
        if d > date(2026, 10, 20):
            day_log(db, pat, d, login="10:00", logout="19:00")
    db.commit()
    # 6 Sep is day 1: 30 full days to 5 Oct, 10 half to 15 Oct, unpaid 16-20 Oct
    r = payroll_service.compute_payroll(db, pat.id, 10, 2026)
    assert r.paid_days == 31 - 5 - 0.5 * 10


def test_a_half_day_of_a_half_pay_type(db, admin, pat):
    add_type(db, admin, code="custom", names={"en": "Custom Leave"}, kind="per_event", days=10, pay="half")
    for d in WORKDAYS:
        day_log(db, pat, d, login="10:00" if d != WORKDAYS[3] else "15:30", logout="19:00")
    db.add(LeaveRequest(employee_id=pat.id, leave_type="custom", start_date=WORKDAYS[3], end_date=WORKDAYS[3],
                        status="approved", days_requested=0.5, half_day="first"))
    db.commit()
    r = payroll_service.compute_payroll(db, pat.id, 10, 2026)
    assert r.paid_days == 31 - 0.25                                             # half of the leave half


# ── Reports ──────────────────────────────────────────────────────────────────

def test_monthly_report_gives_totals_by_type(db, admin, pat):
    add_type(db, admin, code="custom", names={"en": "Custom Leave"}, kind="per_event", days=10, pay="half")
    for d in WORKDAYS:
        if d not in (date(2026, 10, 3), date(2026, 10, 5), date(2026, 10, 30)):
            day_log(db, pat, d, login="10:00", logout="19:00")
    for code, start, end in (("custom", date(2026, 10, 3), date(2026, 10, 5)),
                             ("sick", date(2026, 10, 30), date(2026, 10, 30))):
        db.add(LeaveRequest(employee_id=pat.id, leave_type=code, start_date=start, end_date=end, status="approved",
                            days_requested=1))
    db.commit()
    rep = attendance_router.get_monthly_report(pat.id, None, 10, 2026, db, admin)
    assert rep.leave_by_type == {"custom": 2, "sick": 1}
    assert (rep.leave_days, rep.sick_leave_days, rep.casual_leave_days) == (3, 1, 0)


def test_on_leave_counts_and_filters_take_every_type():
    assert attendance_status.is_leave_status("marriage_leave") and attendance_status.is_leave_status("unpaid_leave")
    assert not attendance_status.is_leave_status("short_leave") and not attendance_status.is_leave_status("present")
    counts = attendance_router._day_counts([("marriage_leave", False), ("sick_leave", False), ("present", True)])
    assert (counts["on_leave"], counts["present"]) == (2, 1)


def test_muster_code_of_a_type_and_its_half_day(db, admin, bob):
    add_type(db, admin, code="study", names={"en": "Study Leave"}, kind="none", muster_code="STL")
    approve(db, ask(db, bob, "study", MON), admin)
    approve(db, ask(db, bob, "study", MON + timedelta(days=1), half_day="first"), admin)
    leave_types.save(db, admin, {"muster_code": "CAS"}, "casual")
    approve(db, ask(db, bob, "casual", MON + timedelta(days=2)), admin)
    st = attendance_status.statuses_for_range(db, bob, MON, MON + timedelta(days=2))
    assert [statutory_files.muster_code(st[MON + timedelta(days=i)][0]) for i in range(3)] == ["STL", "STL½", "CAS"]


def test_bulk_import_takes_a_custom_yearly_code(db, admin):
    emp(db, "Ravi").employee_code = "E1"
    add_type(db, admin)
    db.commit()
    rows = [{"employee_code": "E1", "leave_type": "marriage", "year": "2026", "total_days": "3"},
            {"employee_code": "E1", "leave_type": "holiday", "year": "2026", "total_days": "3"}]
    keys = [c["key"] for c in bulk_import.KINDS["leave_balances"]["columns"]]
    text = "".join(",".join(r.get(k, "") for k in keys) + "\n" for r in [dict(zip(keys, keys)), *rows])
    plan = bulk_import.check(db, "leave_balances", bulk_import.read_rows("leave_balances", "f.csv", text.encode()))
    v = plan.view()
    assert v["ok_rows"] == 1 and [e["row"] for e in v["errors"]] == [3]


# ── Names and hiding ─────────────────────────────────────────────────────────

def test_notifications_name_the_type(db, admin, boss, alice):
    add_type(db, admin)
    ask(db, alice, "marriage")
    note = db.query(Notification).filter_by(employee_id=boss.id).order_by(Notification.id.desc()).first()
    assert "1 day(s) of Marriage Leave from" in note.message
    assert "Marriage Leave" in [i for i in inbox.items_for(db, boss) if i["kind"] == "leave"][0]["subtitle"]


def test_hide_from_team(db, admin, boss, alice, bob):
    add_type(db, admin, hide_from_team=True)
    cat = leave_types.catalog(db)
    for viewer, seen in ((admin, "Marriage Leave"), (boss, "Marriage Leave"), (alice, "Marriage Leave"),
                         (bob, "Leave")):
        assert leave_types.label_for(db, "marriage", viewer, alice.id, cat=cat) == seen
    assert leave_types.label_for(db, "casual", bob, alice.id) == "Casual Leave"
