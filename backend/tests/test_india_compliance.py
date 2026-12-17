"""Phase 6 B: India factory compliance in payroll and TimeGuard.

Factory overtime at 2x and only when approved before, the Factories Act hour
limits, Professional Tax and LWF by state, the minimum wage, fines and
deductions within the Payment of Wages Act limits, loan instalments, gratuity,
and the PF ECR line.

    pytest tests/test_india_compliance.py -v
"""
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import pytest

from app.core.config import settings
from app.models.attendance import AttendanceLog
from app.models.compliance import EmployeeLoan, EmployeeStatutory, PayDeduction, StatutoryRate
from app.models.leave import LeaveBalance
from app.models.location import Location
from app.models.org import LegalEntity, MinimumWage, OvertimeApproval
from app.services import india_compliance, location_service, payroll_service, statutory_files, timeguard
from test_punches import db, make_employee  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit
SALARY = 31_000.0
OCT = [date(2026, 10, d) for d in range(1, 32)]
WORKDAYS = [d for d in OCT if d.weekday() != 6]
HOURLY = SALARY / float(settings.EXPECTED_MONTHLY_HOURS)


@pytest.fixture(autouse=True)
def november(monkeypatch):
    now = datetime(2026, 11, 10, 12, tzinfo=ZoneInfo("Asia/Kolkata"))
    monkeypatch.setattr(location_service, "utc_now", lambda: now.astimezone(ZoneInfo("UTC")))


def entity(db, **rules):
    e = LegalEntity(name="ABC India", country="IN", currency="INR", timezone="Asia/Kolkata", weekend_days=[6],
                    payroll_pack="india", registration={}, is_default=True, rules=rules)
    db.add(e)
    db.flush()
    loc = db.query(Location).filter_by(name="Head Office").one()
    loc.entity_id = e.id
    loc.state = "Maharashtra"
    loc.is_factory = bool(rules.get("factory"))
    db.commit()
    return e


@pytest.fixture
def emp(db):
    e = make_employee(db, "Pat")
    e.monthly_salary = SALARY
    db.commit()
    return e


def at(d, hh, mm=0):
    return datetime.combine(d, time(hh, mm)) + (timedelta(days=1) if hh >= 24 else timedelta())


def work(db, emp, d, start=(10, 0), end=(19, 0)):
    """A day's attendance with the flags the punch code would set (overtime after 9 h)."""
    login, logout = datetime.combine(d, time(*start)), datetime.combine(d, time(*end))
    minutes = int((logout - login).total_seconds() // 60)
    db.add(AttendanceLog(employee_id=emp.id, date=d, login_time=login, logout_time=logout,
                         overtime_minutes=max(0, minutes - 540)))
    db.commit()


def month(db, emp, long_days=(), end=(21, 0)):
    for d in WORKDAYS:
        work(db, emp, d, end=end if d in long_days else (19, 0))


def pay(db, emp, **kw):
    return payroll_service.compute_payroll(db, emp.id, 10, 2026, **kw)


# ── overtime ────────────────────────────────────────────────────────────────

def test_not_a_factory_keeps_the_shift_rate_and_needs_no_approval(db, emp):
    entity(db)                                         # factory: False (the default)
    month(db, emp, long_days=WORKDAYS[:2])             # 2 h overtime on two days
    r = pay(db, emp)
    assert r.overtime_hours == 4 and r.unapproved_ot_hours is None
    assert r.overtime_pay == round(4 * HOURLY * 1.5, 2)


def test_factory_overtime_is_paid_at_twice_the_rate_when_approved(db, emp):
    entity(db, factory=True, ot_requires_approval=False)
    month(db, emp, long_days=WORKDAYS[:2])
    r = pay(db, emp)
    assert r.overtime_pay == round(4 * HOURLY * 2.0, 2)


def test_factory_overtime_not_approved_before_is_not_paid(db, emp):
    entity(db, factory=True)                           # ot_requires_approval: True by default
    month(db, emp, long_days=WORKDAYS[:2])
    db.add(OvertimeApproval(employee_id=emp.id, date=WORKDAYS[0], hours=1.0, status="approved"))
    db.add(OvertimeApproval(employee_id=emp.id, date=WORKDAYS[1], hours=2.0, status="rejected"))
    db.commit()
    r = pay(db, emp)
    assert (r.overtime_hours, r.unapproved_ot_hours) == (1.0, 3.0)
    assert r.overtime_pay == round(1 * HOURLY * 2.0, 2)
    assert any("not approved before" in w and "01 Oct (1 h 00 m)" in w and "02 Oct (2 h 00 m)" in w
               for w in r.warnings)


def test_factory_hour_limits(db, emp):
    rules = india_compliance.rules_of(entity(db, factory=True, ot_requires_approval=False))
    for d in [date(2026, 10, x) for x in range(5, 11)]:   # Mon 5 .. Sat 10 Oct: 11.5 h days
        work(db, emp, d, start=(9, 0), end=(20, 30))
    b = india_compliance.factory_breaches(db, emp.id, date(2026, 10, 1), date(2026, 10, 31), rules)
    kinds = {x["rule"] for x in b}
    assert {"daily_hours", "spread_over", "weekly_hours"} <= kinds
    week = next(x for x in b if x["rule"] == "weekly_hours")
    assert (week["date"], week["value"]) == (date(2026, 10, 5), 69.0)
    assert "quarter_ot" not in kinds                          # 15 h overtime, under 75
    # a lower weekly limit and a small quarterly cap catch it too
    b = india_compliance.factory_breaches(db, emp.id, date(2026, 10, 1), date(2026, 10, 31),
                                          {**rules, "max_weekly_hours": 30, "quarter_ot_cap_hours": 5})
    assert {"weekly_hours", "quarter_ot"} <= {x["rule"] for x in b}
    r = pay(db, emp)
    assert any("Factories Act limits broken" in w for w in r.warnings)


def test_timeguard_flags_factory_limits_and_unapproved_overtime(db, emp):
    entity(db, factory=True)
    work(db, emp, WORKDAYS[0], start=(9, 0), end=(21, 0))      # 12 h, spread 12 h, 3 h overtime
    out = timeguard.find_exceptions(db, None, date(2026, 10, 1), date(2026, 10, 31), date(2026, 11, 10))
    rules = {e["rule"] for e in out}
    assert {"factory_limit", "unapproved_ot"} <= rules
    db.add(OvertimeApproval(employee_id=emp.id, date=WORKDAYS[0], hours=3, status="approved"))
    db.commit()
    out = timeguard.find_exceptions(db, None, date(2026, 10, 1), date(2026, 10, 31), date(2026, 11, 10))
    assert "unapproved_ot" not in {e["rule"] for e in out}


# ── PT, LWF, minimum wage ────────────────────────────────────────────────────

def _rates(db):
    db.add(StatutoryRate(kind="pt", state="Maharashtra", effective_from=date(2024, 4, 1),
                         data={"slabs": [{"upto": 7500, "amount": 0}, {"upto": 10000, "amount": 175},
                                         {"upto": None, "amount": 200, "february": 300}]}))
    db.add(StatutoryRate(kind="lwf", state="Maharashtra", effective_from=date(2024, 4, 1),
                         data={"employee": 25, "employer": 75, "months": [6, 12]}))
    db.commit()


def test_professional_tax_and_lwf_by_state(db, emp):
    entity(db)
    _rates(db)
    assert india_compliance.professional_tax(db, "Maharashtra", 9000, 10, date(2026, 10, 31)) == 175
    assert india_compliance.professional_tax(db, "maharashtra", 50000, 2, date(2027, 2, 28)) == 300
    assert india_compliance.professional_tax(db, "Goa", 50000, 10, date(2026, 10, 31)) == 0
    assert india_compliance.lwf(db, "Maharashtra", 12, date(2026, 12, 31)) == (25, 75)
    assert india_compliance.lwf(db, "Maharashtra", 10, date(2026, 10, 31)) == (0, 0)
    month(db, emp)
    r = pay(db, emp)
    assert r.professional_tax == 200 and r.lwf_employee == 0
    assert r.net_salary == round(r.gross_salary - r.employee_pf - r.esi - r.tds - 200, 2)


def test_below_the_minimum_wage_is_flagged(db, emp):
    entity(db)
    emp.skill_grade = "skilled"
    db.add(MinimumWage(state="Maharashtra", skill_grade="skilled", monthly=35000, effective_from=date(2026, 4, 1)))
    db.add(MinimumWage(state="Maharashtra", skill_grade="skilled", monthly=20000, effective_from=date(2025, 4, 1)))
    db.commit()
    month(db, emp)
    r = pay(db, emp)
    assert (r.min_wage, r.below_min_wage) == (35000, True)
    assert any("Below the minimum wage" in w for w in r.warnings)
    emp.monthly_salary = 36000
    db.commit()
    assert pay(db, emp).below_min_wage is False


# ── deductions and loans ─────────────────────────────────────────────────────

def test_fines_and_deductions_stay_within_the_legal_limits(db, emp):
    entity(db)
    month(db, emp)
    db.add(PayDeduction(employee_id=emp.id, year=2026, month=10, kind="fine", amount=5000, note="late again"))
    db.add(PayDeduction(employee_id=emp.id, year=2026, month=10, kind="canteen", amount=800))
    db.commit()
    r = pay(db, emp)
    fine = next(i for i in r.deduction_items if i["kind"] == "fine")
    assert fine["amount"] == round(r.gross_salary * 0.03, 2)              # fines: at most 3 % of wages
    assert any("Fines are limited" in w for w in r.warnings)
    db.add(PayDeduction(employee_id=emp.id, year=2026, month=10, kind="damage", amount=40000, note="machine"))
    db.commit()
    r = pay(db, emp)
    statutory = r.employee_pf + r.esi + r.tds + (r.professional_tax or 0) + (r.lwf_employee or 0)
    assert round(statutory + r.deductions + (r.loan_recovery or 0), 2) <= round(r.gross_salary * 0.5, 2) + 0.01
    assert any("may not pass 50%" in w for w in r.warnings)


def test_a_loan_is_recovered_in_instalments_and_closes(db, emp):
    entity(db)
    month(db, emp)
    loan = EmployeeLoan(employee_id=emp.id, kind="advance", amount=3000, instalment=2000, start_year=2026,
                        start_month=10, status="active")
    db.add(loan)
    db.commit()
    r = pay(db, emp)
    assert r.loan_recovery == 2000
    assert pay(db, emp).loan_recovery == 2000                                # computing again: same
    db.refresh(loan)
    assert india_compliance.loan_balance(loan) == 1000 and loan.status == "active"
    for d in [date(2026, 11, x) for x in (2, 3)]:
        work(db, emp, d)
    r = payroll_service.compute_payroll(db, emp.id, 11, 2026)
    assert r.loan_recovery == 1000                                           # the rest, not 2,000
    db.refresh(loan)
    assert india_compliance.loan_balance(loan) == 0 and loan.status == "closed"


def test_a_loan_that_starts_later_is_not_taken_yet(db, emp):
    entity(db)
    month(db, emp)
    db.add(EmployeeLoan(employee_id=emp.id, kind="loan", amount=5000, instalment=1000, start_year=2026,
                        start_month=12, status="active"))
    db.commit()
    assert not pay(db, emp).loan_recovery


# ── exit and files ───────────────────────────────────────────────────────────

def test_gratuity():
    rules = india_compliance.rules_of(None)
    assert india_compliance.gratuity(26000, date(2021, 12, 1), date(2026, 10, 31), "resignation", rules)[0] == 0
    amount, detail = india_compliance.gratuity(26000, date(2021, 3, 1), date(2026, 10, 31), "resignation", rules)
    assert amount == 15000 * 6 and "6 year" in detail              # 5 y 8 m: counts as 6
    assert india_compliance.gratuity(26000, date(2021, 6, 1), date(2026, 10, 31), "resignation", rules)[0] == 15000 * 5
    assert india_compliance.gratuity(26000, date(2024, 1, 1), date(2026, 10, 31), "death", rules)[0] == 15000 * 3
    assert india_compliance.gratuity(500000, date(1990, 1, 1), date(2026, 10, 31), "retirement", rules)[0] == 2000000


def test_pf_ecr_line(db, emp):
    entity(db)
    month(db, emp)
    db.add(EmployeeStatutory(employee_id=emp.id, uan="100200300400", payment_mode="bank"))
    db.commit()
    pay(db, emp).status = "final"                     # the files use final payroll only
    db.commit()
    rows = statutory_files.month_rows(db, 2026, 10)
    line = statutory_files.pf_ecr(rows).strip().split("#~#")
    assert line[0] == "100200300400" and line[1] == "PAT"
    epf = int(line[3])                     # 26 B: the wages PF was deducted on (the 25,000 ceiling), not 31,000
    assert epf == 25000 and line[4] == "25000" and line[5] == "25000"     # S.O. 5109(E): EPS / EDLI at 25,000 too
    assert int(line[6]) == 3000 and int(line[7]) == 2083 and int(line[8]) == 917
    ok, missing = statutory_files.pf_rows(rows)
    assert len(ok) == 1 and not missing


def test_the_ceiling_by_month():
    rules = india_compliance.rules_of(None)
    cap = india_compliance.capped_wage
    assert cap(rules, 31_000, 2026, 8) == 15_000 and cap(rules, 31_000, 2026, 10) == 25_000
    assert cap(rules, 31_000, 2026, 9) == round(15_000 * 16 / 30 + 25_000 * 14 / 30, 2)    # 19,666.67
    assert cap(rules, 20_000, 2026, 9) == round(15_000 * 16 / 30 + 20_000 * 14 / 30, 2)
    assert cap(rules, 12_000, 2026, 9) == 12_000
    assert cap({**rules, "pf_on_full_basic": True}, 31_000, 2026, 8) == 31_000
    assert cap({**rules, "pf_on_full_basic": True}, 31_000, 2026, 8, "eps_wage_ceiling") == 15_000
    assert cap({**rules, "pf_wage_ceiling": 18_000}, 31_000, 2026, 8) == 18_000              # a company's own
    assert cap({**rules, "pf_wage_ceiling": 0}, 31_000, 2026, 10) == 31_000


def earned_leave(db, emp, year=2026, **kw):
    from app.models.leave import LeaveBalance
    db.add(LeaveBalance(employee_id=emp.id, leave_type="earned", year=year, **{"used_days": 0, **kw}))
    db.commit()


def leave_due(db, emp, last_day):
    return india_compliance.leave_due(db, emp, last_day, india_compliance.rules_of(None))


def test_leave_encashment(db, emp):
    due = leave_due(db, emp, date(2026, 12, 31))
    assert due["days"] == 15 and due["amount"] == round(15 * SALARY / 26, 2)   # no balance row yet: the entitlement
    earned_leave(db, emp, total_days=18, used_days=5)
    due = leave_due(db, emp, date(2026, 12, 31))
    assert due["days"] == 13 and due["amount"] == round(13 * SALARY / 26, 2)


@pytest.mark.parametrize("join, last, days", [
    (date(2020, 1, 1), date(2026, 11, 20), 13),        # 324 of 365 days: 13.3
    (date(2020, 1, 1), date(2026, 11, 14), 13),        # no 15-day rule: 13.07
    (date(2020, 1, 1), date(2026, 6, 30), 7),          # 7.44
    (date(2020, 1, 1), date(2026, 1, 10), 0),          # 0.41
    (date(2020, 1, 1), date(2026, 1, 13), 1),          # 0.53: half a day or more is one day
    (date(2020, 1, 1), date(2026, 12, 31), 15),
    (date(2026, 7, 10), date(2026, 12, 31), 7.5),      # a joiner who stays: never more than the year's days
    (date(2026, 7, 10), date(2026, 9, 30), 4),         # 83 of 175 days of 7.5: 3.56
])
def test_leave_is_earned_up_to_the_last_day(db, emp, join, last, days):
    emp.join_date = join
    db.commit()
    assert leave_due(db, emp, last)["days"] == days


def test_leave_taken_carried_and_over_taken(db, emp):
    emp.join_date = date(2020, 1, 1)
    earned_leave(db, emp, total_days=20, carried_days=5, used_days=4)
    due = leave_due(db, emp, date(2026, 6, 30))                              # 5 carried + 7 earned - 4
    assert due["days"] == 8 and due["over_days"] == 0 and not due["warnings"]
    assert "7 earned: 181 of 365 days of 15 a year + 5 carried - 4 taken" in due["detail"]
    db.query(LeaveBalance).update({"used_days": 14})
    db.commit()
    due = leave_due(db, emp, date(2026, 6, 30))
    assert due["days"] == 0 and due["amount"] == 0 and due["over_days"] == 2    # never a negative encashment
    assert due["over_amount"] == round(2 * SALARY / 26, 2) and "2 day(s) more taken" in due["warnings"][0]


def test_leave_that_starts_when_confirmed(db, emp, monkeypatch):
    from types import SimpleNamespace

    from app.services import probation
    monkeypatch.setattr(probation, "policy_for", lambda *a, **k: SimpleNamespace(leave_after_confirmation=True))
    emp.join_date, emp.confirmed_on = date(2026, 1, 5), date(2026, 7, 6)
    earned_leave(db, emp, total_days=7.5)                                    # July to December
    assert leave_due(db, emp, date(2026, 9, 30))["days"] == 4                # 92 of 184 days: 3.75


# ── 48 A4: Karnataka, days worked / 20 ───────────────────────────────────────

def punches(db, emp, n, start=date(2026, 7, 1), half=0):
    """n whole days (and `half` half days) on working days from start; the last day punched."""
    d, left = start, n + half
    while left:
        if d.weekday() != 6:
            out = time(10 + 3) if left <= half else time(19)
            db.add(AttendanceLog(employee_id=emp.id, date=d, login_time=datetime.combine(d, time(10)),
                                 logout_time=datetime.combine(d, out)))
            left -= 1
            last = d
        d += timedelta(days=1)
    db.commit()
    return last


def in_karnataka(db, emp):
    from app.models.location import Location
    db.query(Location).update({"state": "Karnataka"})
    emp.join_date = date(2026, 7, 1)
    db.commit()


@pytest.mark.parametrize("whole, half, days", [(9, 0, 0), (10, 0, 1), (29, 0, 1), (30, 0, 2), (29, 1, 1), (29, 2, 2)])
def test_karnataka_earned_leave_by_days_worked(db, emp, whole, half, days):
    in_karnataka(db, emp)
    last = punches(db, emp, whole, half=half)
    due = leave_due(db, emp, last)
    assert due["days"] == days and f"{whole + half * 0.5:g} days worked / 20" in due["detail"]


def test_a_more_generous_company_policy(db, emp):
    in_karnataka(db, emp)
    earned_leave(db, emp, total_days=24)
    last = punches(db, emp, 30)
    rules = india_compliance.rules_of(None)
    assert india_compliance.leave_due(db, emp, last, rules)["days"] == 2
    assert india_compliance.leave_due(db, emp, last, {**rules, "leaver_leave": "policy"})["days"] > 2
    db.query(LeaveBalance).update({"total_days": 0})                         # a poorer policy never wins
    db.commit()
    assert india_compliance.leave_due(db, emp, last, {**rules, "leaver_leave": "policy"})["days"] == 2


def test_more_leave_than_earned_waits_for_hr(db, emp):
    from fastapi import HTTPException

    from app.models.compliance import FinalSettlement
    from app.routers import compliance as C
    hr = make_employee(db, "Hr", role="admin")
    emp.join_date = date(2020, 1, 1)
    earned_leave(db, emp, total_days=15, used_days=10)
    lwd = date(2026, 6, 30)
    due = leave_due(db, emp, lwd)                                            # 7 earned, 10 taken
    items = [{"code": "leave_encashment", "label": "Leave", "amount": 0.0},
             {"code": "leave_over", "label": "Over", "amount": 0.0, "pending_decision": True, "days": due["over_days"],
              "worth": due["over_amount"], "detail": ""}]
    s = FinalSettlement(employee_id=emp.id, status="draft", last_working_day=lwd, reason="resignation", currency="INR",
                        total=0, items=items)
    db.add(s)
    db.commit()
    with pytest.raises(Exception) as e:
        C.approve_settlement(s.id, request=None, db=db, current_user=hr)
    assert e.value.status_code == 409 and e.value.code == "leave_decision_needed"
    decide = lambda **kw: C.decide_leave(s.id, C.LeaveDecisionIn(**kw), None, db, hr)  # noqa: E731
    with pytest.raises(HTTPException) as e:
        decide(choice="recover", reason="As per the contract")
    assert e.value.status_code == 422
    out = decide(choice="recover", reason="Clause 9 of the contract", permitted=True)
    assert out["total"] == -due["over_amount"] and out["leave_decision"]["by_name"] == hr.name
    out = decide(choice="waive", reason="Medical leave agreed")
    assert out["total"] == 0 and "Waived" in out["items"][1]["detail"]
    C._keep_decision(s, items)                                               # saved again, the same days
    assert s.leave_decision["choice"] == "waive"
    C._keep_decision(s, [items[0], {**items[1], "days": 5, "worth": 1.0}])   # other days: asked again
    assert s.leave_decision is None
    C._keep_decision(s, items)
    db.commit()
    decide(choice="advance", reason="Agreed with the manager")
    assert C.approve_settlement(s.id, request=None, db=db, current_user=hr)["status"] == "approved"


def test_leaving_just_after_the_year_end(db, emp):
    from app.services import leave_policy
    emp.join_date = date(2020, 1, 1)
    earned_leave(db, emp, total_days=15, used_days=5)
    due = leave_due(db, emp, date(2027, 1, 10))
    cap = leave_policy.carry_caps(db)["earned"]
    assert due["days"] == 0 and bool(cap) == bool(due["warnings"])           # the year end is not run yet
    if cap:
        leave_policy.run_year_end(db, 2027)
        due = leave_due(db, emp, date(2027, 1, 10))
        assert due["days"] == min(10, cap) and not due["warnings"]


def test_a_saved_fnf_with_old_leave_is_not_approved(db, emp):
    from fastapi import HTTPException
    from app.models.compliance import FinalSettlement
    from app.routers.compliance import approve_settlement
    hr = make_employee(db, "Hr", role="admin")
    emp.join_date = date(2020, 1, 1)
    s = FinalSettlement(employee_id=emp.id, status="draft", last_working_day=date(2026, 11, 20), reason="resignation",
                        currency="INR", total=1, items=[{"code": "leave_encashment", "label": "Leave", "amount": 1.0}])
    db.add(s)
    db.commit()
    with pytest.raises(HTTPException) as e:
        approve_settlement(s.id, request=None, db=db, current_user=hr)
    assert e.value.status_code == 409 and "Save this F&F again" in e.value.detail
    s.items = [{"code": "leave_encashment", "label": "Leave", "amount": leave_due(db, emp, s.last_working_day)["amount"]}]
    db.commit()
    assert approve_settlement(s.id, request=None, db=db, current_user=hr)["status"] == "approved"


def test_pf_ecr_is_one_company_at_a_time(db, emp):
    from fastapi import HTTPException
    from app.routers.compliance import _one_company
    a = entity(db)
    b = LegalEntity(name="ABC Two", country="IN", currency="INR", timezone="Asia/Kolkata", weekend_days=[6],
                    payroll_pack="india", registration={}, rules={})
    db.add(b)
    db.flush()
    site = Location(name="Plant Two", timezone="Asia/Kolkata", entity_id=b.id, state="Maharashtra")
    db.add(site)
    db.flush()
    other = make_employee(db, "Ravi")
    other.monthly_salary, other.location_id = SALARY, site.id
    db.commit()
    for e in (emp, other):
        month(db, e)
        pay(db, e).status = "final"
    db.commit()
    with pytest.raises(HTTPException) as err:
        _one_company(db, 2026, 10, None, "PF ECR")
    assert err.value.status_code == 409 and "Choose the company" in err.value.detail
    assert [r.employee.id for r in _one_company(db, 2026, 10, a.id, "PF ECR")] == [emp.id]
    assert [r.employee.id for r in _one_company(db, 2026, 10, b.id, "PF ECR")] == [other.id]


def test_factory_rules_leave_out_an_office_site(db, emp):
    entity(db, factory=True)
    site = db.query(Location).filter_by(name="Head Office").one()
    assert india_compliance.factory_for(db, emp)
    site.is_factory = False                              # e.g. the Hyderabad office of a factory company
    db.commit()
    assert not india_compliance.factory_for(db, emp)
    month(db, emp, long_days=WORKDAYS[:2])
    rec = pay(db, emp)
    assert not any("Factories Act" in w or "not approved" in w for w in (rec.warnings or []))


def test_bonus_register_month_by_month_and_no_trainees(db, emp):
    from app.routers.compliance import _bonus_rows
    entity(db)
    emp.monthly_salary = 15_000                                       # under 21,000 in October
    db.commit()
    month(db, emp)
    pay(db, emp).status = "final"
    emp.monthly_salary = 30_000                                       # a raise later: October stays in the bonus
    intern = make_employee(db, "Iris")
    intern.pay_basis, intern.monthly_salary, intern.employment_type = "stipend", 10_000, "intern"
    db.commit()
    month(db, intern)
    pay(db, intern).status = "final"
    db.commit()
    rows = {r["name"]: r for r in _bonus_rows(db, 2026)[0]}
    assert rows["Pat"]["eligible"] and rows["Pat"]["bonus"] > 0
    assert not rows["Iris"]["eligible"] and "apprentice" in rows["Iris"]["why_not"] and rows["Iris"]["monthly_salary"] == 10_000


def test_nothing_earned_nothing_deducted(db, emp):
    # 37 A6: a joiner with no paid days in an LWF month: no LWF / PT, net not below 0
    entity(db)
    _rates(db)
    emp.join_date = datetime(2026, 12, 31)
    db.commit()
    work(db, emp, date(2026, 12, 1))                   # a day before joining: not paid
    r = payroll_service.compute_payroll(db, emp.id, 12, 2026)
    assert r.gross_salary == 0 and (r.lwf_employee, r.professional_tax, r.tds) == (0, 0, 0)
    assert r.net_salary >= 0
