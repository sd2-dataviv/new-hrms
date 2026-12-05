"""Phase 14 A: expense claims (policy checks, two-step approval, payroll) and travel advances.

    pytest tests/test_expenses.py -v
"""
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from fastapi import HTTPException

from app.models.attendance import AttendanceLog
from app.models.compliance import EmployeeLoan
from app.models.holiday import Holiday
from app.services import expenses as svc
from app.services import location_service, payroll_service
from test_punches import db, make_employee  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit
TODAY = date(2026, 11, 10)                                      # a Tuesday
JPG = b"\xff\xd8\xff\xe0" + b"0" * 200


@pytest.fixture(autouse=True)
def setup(monkeypatch, tmp_path):
    now = datetime(2026, 11, 10, 12, tzinfo=ZoneInfo("Asia/Kolkata"))
    monkeypatch.setattr(location_service, "utc_now", lambda: now.astimezone(ZoneInfo("UTC")))
    monkeypatch.setattr(svc, "FILES_DIR", str(tmp_path))
    monkeypatch.setattr(svc, "_whatsapp", lambda db, emp, text: None)     # never a real message


def team(db):
    hr = make_employee(db, "Hr", role="admin")
    boss = make_employee(db, "Boss", role="manager")
    ravi = make_employee(db, "Ravi", manager=boss)
    ravi.designation, ravi.monthly_salary = "Sales executive", 31_000
    db.commit()
    return hr, boss, ravi


def line(**kw):
    return {"date": TODAY - timedelta(days=1), "category": "food", "description": "Client lunch", "amount": 400, **kw}


def test_the_policy_and_its_overrides(db):
    hr, boss, ravi = team(db)
    p = svc.policy_for(db, ravi)
    assert p["currency"] == "INR" and p["categories"]["food"]["limit_per_day"] == 1000 and p["receipt_above"] == 500
    assert svc.default_policy("KWD")["categories"]["lodging"]["limit_per_day"] == 50      # a dinar: a tenth
    entity = svc._entity(db, ravi)
    svc.save_policy(db, entity, {"categories": {"food": {"limit_per_day": 800, "mode": "block"}},
                                 "overrides": [{"match": "designation", "value": "sales executive", "category": "food",
                                                "limit_per_day": 1500}]})
    assert svc.policy_for(db, ravi)["categories"]["food"] == {"enabled": True, "limit_per_day": 1500,
                                                              "limit_per_claim": None, "mode": "block"}
    assert svc.policy_for(db, boss)["categories"]["food"]["limit_per_day"] == 800
    with pytest.raises(HTTPException):
        svc.save_policy(db, entity, {"categories": {"food": {"mode": "maybe"}}})


def test_lines_are_checked_and_flagged(db):
    hr, boss, ravi = team(db)
    c = svc.create_claim(db, ravi, "Pune visit")
    for bad, field in ((line(date=TODAY + timedelta(days=1)), "date"), (line(amount=0), "amount"),
                       (line(description=""), "description"), (line(currency="USD"), "rate"),
                       (line(category="mileage", km=0), "km")):
        with pytest.raises(HTTPException) as e:
            svc.add_line(db, c, bad)
        assert e.value.detail[0]["loc"][-1] == field
    a = svc.add_line(db, c, line(amount=700, merchant="Hotel Sai"))           # over ₹500: needs a receipt
    svc.add_line(db, c, line(amount=500, merchant="Cafe"))                   # food that day: 1,200 > 1,000
    svc.add_line(db, c, line(amount=500, merchant="cafe"))                   # the same bill twice
    km = svc.add_line(db, c, line(category="mileage", km=40, vehicle="two_wheeler", description="Site visit"))
    assert km.amount == 240 and km.base_amount == 240                         # 40 km × ₹6
    usd = svc.add_line(db, c, line(category="other", amount=10, currency="usd", rate=83.5, description="Visa fee",
                                   date=TODAY - timedelta(days=70)))
    assert usd.currency == "USD" and usd.base_amount == 835
    assert c.total == 700 + 500 + 500 + 240 + 835
    codes = sorted(f["code"] for f in svc.check(db, c))
    assert codes == ["duplicate", "no_receipt", "no_receipt", "over_limit", "too_old"]
    svc.add_receipt(db, c, a.id, "bill.jpg", JPG)
    assert "no_receipt" not in [f["code"] for f in svc.check(db, c) if f["line_id"] == a.id]
    with pytest.raises(HTTPException) as e:
        svc.add_receipt(db, c, a.id, "virus.exe", b"MZ\x90\x00")
    assert e.value.status_code == 415


def test_a_weekend_or_holiday_is_flagged(db):
    hr, boss, ravi = team(db)
    db.add(Holiday(date=TODAY - timedelta(days=3), name="Founders' day"))
    db.commit()
    c = svc.create_claim(db, ravi, "Weekend work")
    svc.add_line(db, c, line(date=TODAY - timedelta(days=3)))
    assert [f["code"] for f in svc.check(db, c)] == ["holiday"]


def test_a_blocking_rule_stops_the_claim(db):
    hr, boss, ravi = team(db)
    svc.save_policy(db, svc._entity(db, ravi), {"categories": {"food": {"limit_per_day": 300, "mode": "block"}}})
    c = svc.create_claim(db, ravi, "Lunch")
    svc.add_line(db, c, line(amount=400))
    with pytest.raises(HTTPException) as e:
        svc.submit(db, c, ravi)
    assert e.value.status_code == 422 and "over the ₹300.00" in e.value.detail[0]["msg"]
    assert c.status == "draft"


def test_manager_then_hr_then_payroll(db):
    hr, boss, ravi = team(db)
    other = make_employee(db, "Other", role="manager")
    c = svc.create_claim(db, ravi, "Pune visit")
    a = svc.add_line(db, c, line(amount=300))
    svc.add_line(db, c, line(category="local_conveyance", amount=200, description="Auto"))
    with pytest.raises(HTTPException):
        svc.manager_decide(db, c, boss, True, None)                         # not sent yet
    svc.submit(db, c, ravi)
    assert c.status == "submitted" and c.manager_id == boss.id
    with pytest.raises(HTTPException) as e:
        svc.add_line(db, c, line())                                         # locked once sent
    assert e.value.status_code == 409
    with pytest.raises(HTTPException) as e:
        svc.manager_decide(db, c, other, True, None)
    assert e.value.status_code == 403
    with pytest.raises(HTTPException) as e:
        svc.hr_decide(db, c, hr, True, None)                                # the manager first
    assert e.value.status_code == 409
    svc.manager_decide(db, c, boss, True, "OK")
    assert c.status == "pending_hr"
    assert [i["kind"] for i in svc.inbox_items(db, hr, True)] == ["expense"]
    assert svc.inbox_items(db, boss, False) == []
    with pytest.raises(HTTPException) as e:                                 # a cut needs a reason
        svc.hr_decide(db, c, hr, True, None, [{"line_id": a.id, "approved_amount": 250}])
    assert e.value.detail[0]["loc"][-1] == "lines.0.note"
    svc.hr_decide(db, c, hr, True, None, [{"line_id": a.id, "approved_amount": 250, "note": "Limit for lunch"}])
    assert (c.status, c.approved_total, c.payable) == ("approved", 450, 450)
    c.hr_at = datetime(2026, 11, 5, 10)                                     # approved in November, whatever today is
    db.commit()

    # October's payroll (computed in November) pays it, outside gross, inside net
    db.add(AttendanceLog(employee_id=ravi.id, date=date(2026, 10, 6), login_time=datetime(2026, 10, 6, 10),
                         logout_time=datetime(2026, 10, 6, 19)))
    db.commit()
    rec = payroll_service.compute_payroll(db, ravi.id, 10, 2026)
    assert rec.reimbursement == 450 and rec.reimbursement_items[0]["claim_id"] == c.id
    db.refresh(c)
    assert (c.payroll_year, c.payroll_month) == (2026, 10)
    fields, _ = payroll_service.calculate(db, ravi, 10, 2026, 0, 0)
    assert round(fields["net_salary"] - 450, 2) == round(fields["gross_salary"] - fields["employee_pf"] - fields["esi"]
                                                           - fields["tds"] - (fields["professional_tax"] or 0)
                                                           - (fields["lwf_employee"] or 0) - fields["deductions"]
                                                           - (fields["loan_recovery"] or 0), 2)
    assert svc.payroll_items(db, ravi.id, 2026, 11) == (0, [], [])          # not paid twice
    from app.services import payroll_run
    payroll_run.finalise(db, [rec.id], hr)
    db.refresh(c)
    assert c.status == "paid"
    payroll_run.reopen(db, rec)
    db.refresh(c)
    assert c.status == "approved"


def test_sent_back_needs_a_reason_and_can_be_sent_again(db):
    hr, boss, ravi = team(db)
    c = svc.create_claim(db, ravi, "Taxi")
    svc.add_line(db, c, line(category="local_conveyance", amount=150, description="Taxi"))
    svc.submit(db, c, ravi)
    with pytest.raises(HTTPException) as e:
        svc.manager_decide(db, c, boss, False, "")
    assert e.value.detail[0]["loc"][-1] == "note"
    svc.manager_decide(db, c, boss, False, "Attach the taxi bill")
    assert c.status == "rejected"
    svc.reopen(db, c, ravi)
    assert c.status == "draft"
    svc.submit(db, c, ravi)
    assert c.status == "submitted"


def test_no_manager_goes_straight_to_hr_and_hr_never_approves_their_own(db):
    hr = make_employee(db, "Hr", role="admin")
    hr2 = make_employee(db, "Hr2", role="admin")
    c = svc.create_claim(db, hr, "My own")
    svc.add_line(db, c, line(amount=100))
    svc.submit(db, c, hr)
    assert c.status == "pending_hr"
    with pytest.raises(HTTPException) as e:
        svc.hr_decide(db, c, hr, True, None)
    assert e.value.status_code == 403
    svc.hr_decide(db, c, hr2, True, None)
    assert c.status == "approved"


def test_a_travel_advance_is_set_against_claims_then_recovered(db):
    hr, boss, ravi = team(db)
    with pytest.raises(HTTPException) as e:
        svc.create_trip(db, ravi, {"from_place": "Pune", "to_place": "Delhi", "start_date": "2026-11-20",
                                   "end_date": "2026-11-18", "purpose": "Expo", "estimated_cost": 9000})
    assert e.value.detail[0]["loc"][-1] == "end_date"
    with pytest.raises(HTTPException) as e:
        svc.create_trip(db, ravi, {"from_place": "Pune", "to_place": "Delhi", "start_date": "2026-11-20",
                                   "end_date": "2026-11-22", "purpose": "Expo", "estimated_cost": 4000,
                                   "advance_amount": 5000})
    assert e.value.detail[0]["loc"][-1] == "advance_amount"
    t = svc.create_trip(db, ravi, {"from_place": "Pune", "to_place": "Delhi", "start_date": "2026-11-01",
                                   "end_date": "2026-11-03", "purpose": "Expo", "mode": "train",
                                   "estimated_cost": 9000, "advance_amount": 5000})
    assert t.status == "submitted"
    svc.trip_manager_decide(db, t, boss, True, None)
    svc.trip_hr_decide(db, t, hr, True, None, advance=4000)                # Finance gives less
    assert (t.status, t.advance_amount) == ("approved", 4000)
    with pytest.raises(HTTPException):
        svc.pay_advance(db, t, hr, 4500)                                    # more than approved
    svc.pay_advance(db, t, hr, 4000)
    c = svc.create_claim(db, ravi, "Delhi expo", trip_id=t.id)
    svc.add_line(db, c, line(category="lodging", amount=2500, date=date(2026, 11, 2), description="Hotel"))
    svc.submit(db, c, ravi)
    svc.manager_decide(db, c, boss, True, None)
    svc.hr_decide(db, c, hr, True, None)
    assert (c.advance_offset, c.payable, c.status) == (2500, 0, "paid")     # all covered by the advance
    assert (t.advance_settled, t.status) == (2500, "approved")
    assert svc.run_due(db, date(2026, 12, 3)) == 0                          # 30 days after the trip: not yet
    assert svc.run_due(db, date(2026, 12, 4)) == 1
    loan = db.get(EmployeeLoan, t.recovery_loan_id)
    assert (loan.amount, loan.instalment, loan.kind, t.status) == (1500, 1500, "advance", "closed")
    with pytest.raises(HTTPException):
        svc.cancel_trip(db, t, ravi)


def test_returning_cash_closes_the_advance(db):
    hr, boss, ravi = team(db)
    t = svc.create_trip(db, ravi, {"from_place": "Pune", "to_place": "Goa", "start_date": "2026-11-05",
                                   "end_date": "2026-11-06", "purpose": "Audit", "estimated_cost": 3000,
                                   "advance_amount": 2000})
    svc.trip_manager_decide(db, t, boss, True, None)
    svc.trip_hr_decide(db, t, hr, True, None)
    svc.pay_advance(db, t, hr, 2000)
    with pytest.raises(HTTPException):
        svc.advance_returned(db, t, hr, 2500)
    svc.advance_returned(db, t, hr, 2000)
    assert (t.status, t.advance_returned) == ("closed", 2000)


def test_the_report_by_category(db):
    hr, boss, ravi = team(db)
    c = svc.create_claim(db, ravi, "Mixed")
    svc.add_line(db, c, line(amount=300))
    svc.add_line(db, c, line(category="lodging", amount=400, description="Hostel"))
    svc.submit(db, c, ravi)
    svc.manager_decide(db, c, boss, True, None)
    svc.hr_decide(db, c, hr, True, None)
    r = svc.report(db, TODAY - timedelta(days=5), TODAY, "category")
    assert [(g["key"], g["total"]) for g in r["rows"]] == [("lodging", 400), ("food", 300)] and r["totals"] == {"INR": 700}


def test_a_leaver_is_paid_and_recovered_in_the_full_and_final(db):
    from app.models.compliance import FinalSettlement
    hr, boss, ravi = team(db)
    c = svc.create_claim(db, ravi, "Last trip")
    svc.add_line(db, c, line(amount=300))
    svc.submit(db, c, ravi)
    svc.manager_decide(db, c, boss, True, None)
    svc.hr_decide(db, c, hr, True, None)
    t = svc.create_trip(db, ravi, {"from_place": "Pune", "to_place": "Surat", "start_date": "2026-11-04",
                                   "end_date": "2026-11-05", "purpose": "Audit", "estimated_cost": 3000,
                                   "advance_amount": 1000})
    svc.trip_manager_decide(db, t, boss, True, None)
    svc.trip_hr_decide(db, t, hr, True, None)
    svc.pay_advance(db, t, hr, 1000)
    items = svc.settlement_items(db, ravi.id)
    assert [(i["code"], i["amount"]) for i in items] == [(f"expense:{c.id}", 300), (f"advance:{t.id}", -1000)]
    s = FinalSettlement(employee_id=ravi.id, last_working_day=TODAY, items=items, total=-700, status="draft")
    db.add(s)
    db.commit()
    assert svc.payroll_items(db, ravi.id, 2026, 11) == (0, [], [])          # not paid twice
    svc.settle_with_fnf(db, items)
    db.commit()
    assert c.status == "paid" and (t.status, t.advance_settled) == ("closed", 1000)
    assert svc.settlement_items(db, ravi.id) == []


def test_a_hotel_for_several_nights_is_checked_per_night(db):
    hr, boss, ravi = team(db)                       # lodging: 4,000 a day
    c = svc.create_claim(db, ravi, "Dubai trip")
    start = TODAY - timedelta(days=6)
    ln = svc.add_line(db, c, line(category="lodging", amount=14_000, days=4, date=start, description="Hotel"))
    assert ln.days == 4
    assert "over_limit" not in [f["code"] for f in svc.check(db, c)]          # 3,500 a night
    svc.update_line(db, c, ln.id, {"amount": 18_000})
    assert [f["code"] for f in svc.check(db, c)].count("over_limit") == 4     # 4,500 each of the 4 nights
    with pytest.raises(HTTPException) as e:
        svc.add_line(db, c, line(category="lodging", amount=100, days=10, date=start, description="Hotel"))
    assert e.value.detail[0]["loc"][-1] == "days"                             # runs into the future
