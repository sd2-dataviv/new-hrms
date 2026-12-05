"""Phase 5 B: agencies and contract pay (daily / hourly), the contractor
statement (no PF / ESI / TDS) and the agency's month summary. On the fixtures
of test_payroll_by_day (October 2026, now = 10 Nov, General shift 10-19, Sunday off).

    pytest tests/test_contractors.py -v
"""
from datetime import time
from io import BytesIO

import pytest
from fastapi import HTTPException
from openpyxl import load_workbook

from app.models.agency import Agency
from app.models.attendance import AttendanceLog
from app.models.shift import Shift
from app.routers import agencies as A
from app.routers import employees as E
from app.services import payroll_service
from app.services.shift_service import ShiftResolver
from test_payroll_by_day import WORKDAYS, at, db, emp, make_employee, november, pay, work  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit


@pytest.fixture
def agency(db):
    a = Agency(name="Swift Staffing", gstin="27AAPFU0939F1ZV")
    db.add(a)
    db.commit()
    return a


def contract(db, emp, basis, rate, agency=None):
    emp.pay_basis, emp.pay_rate, emp.agency_id = basis, rate, agency.id if agency else None
    db.commit()
    return emp


def test_daily_pay_is_the_rate_times_days_worked(db, emp, agency):
    contract(db, emp, "daily", 1000, agency)
    for d in WORKDAYS[:10]:
        work(db, emp, d)
    work(db, emp, WORKDAYS[10], end=(12, 0))                     # 2 h: a half day
    r = pay(db, emp)
    assert (r.paid_days, r.basic_salary, r.hra) == (10.5, 10500, 0)      # Sundays and absences unpaid
    assert (r.pay_basis, r.pay_rate, r.is_contractor) == ("daily", 1000, True)
    assert r.employee_pf == r.employer_pf == r.esi == r.tds == 0 and r.net_salary == 10500


def test_hourly_pay_is_the_rate_times_hours_worked(db, emp, agency):
    contract(db, emp, "hourly", 200, agency)
    for d in WORKDAYS[:3]:
        work(db, emp, d, start=(10, 0), end=(17, 30))           # 7.5 h a day
    r = pay(db, emp)
    assert r.active_hours == 22.5 and r.basic_salary == 4500 and r.late_deduction == 0


def test_direct_staff_on_daily_pay_keep_pf(db, emp):
    contract(db, emp, "daily", 1000)                            # no agency
    for d in WORKDAYS[:20]:
        work(db, emp, d)
    r = pay(db, emp)
    assert not r.is_contractor and r.employee_pf == round(20000 * 0.12, 2)


def test_daily_staff_lose_two_hours_from_the_fourth_late_day(db, emp, agency):
    contract(db, emp, "daily", 900, agency)
    for i, d in enumerate(WORKDAYS[:6]):
        work(db, emp, d, start=(10, 45) if i < 4 else (10, 0))   # 4 late days: 3 allowed
    r = pay(db, emp)
    assert r.late_days == 4 and r.late_deduction == round(900 * 2 / 9, 2)
    assert r.basic_salary == round(900 * (6 - 2 / 9), 2)


def test_daily_overtime_is_paid_at_the_day_rate_per_shift_hour(db, emp, agency):
    contract(db, emp, "daily", 900, agency)
    work(db, emp, WORKDAYS[0], end=(20, 0))
    db.query(AttendanceLog).one().overtime_minutes = 60
    db.commit()
    assert pay(db, emp).overtime_pay == round(900 / 9 * 1.5, 2)


def test_the_agencys_default_shift_applies_without_a_roster_entry(db, emp, agency):
    early = Shift(name="Early", start_time=time(7), end_time=time(16), grace_minutes=10, lunch_start=time(11),
                  lunch_end=time(13), checkout_from=time(15), half_day_minutes=240, overtime_after_minutes=540,
                  overtime_multiplier=1.5, holiday_ot_multiplier=2, weekly_offs=[5, 6], is_active=True)
    db.add(early)
    db.commit()
    agency.default_shift_id = early.id
    contract(db, emp, "daily", 900, agency)
    other = make_employee(db, "Direct")
    assert ShiftResolver(db).policy(emp.id, WORKDAYS[0]).name == "Early"
    assert ShiftResolver(db).policy(other.id, WORKDAYS[0]).name == "General"


def test_agency_summary_and_its_excel_file(db, emp, agency):
    contract(db, emp, "daily", 1000, agency)
    for d in WORKDAYS[:5]:
        work(db, emp, d)
    idle = contract(db, make_employee(db, "Idle"), "hourly", 150, agency)
    s = A._summary(db, agency, 2026, 10)
    rows = {r["name"]: r for r in s["rows"]}
    assert rows["Pat"]["days"] == 5 and rows["Pat"]["amount"] == 5000
    assert rows["Idle"]["amount"] == 0 and rows["Idle"]["note"] == "No attendance this month"
    assert s["total"] == 5000 and s["agency"]["staff"] == 2

    resp = A.agency_summary_xlsx(agency.id, request=None, year=2026, month=10, db=db, current_user=emp)
    ws = load_workbook(BytesIO(resp.body))["Summary"]
    assert "Swift Staffing" in ws["A1"].value and ws["A3"].value == "Name"
    assert [ws.cell(row=r, column=1).value for r in range(4, 7)] == ["Idle", "Pat", "Total"]
    assert ws.cell(row=6, column=12).value == 5000
    assert "Swift_Staffing_2026-10.xlsx" in resp.headers["content-disposition"]
    assert idle.pay_basis == "hourly"


def test_agency_validation(db, agency):
    with pytest.raises(Exception):
        A.AgencyIn(name="X Co", gstin="not-a-gstin")
    with pytest.raises(HTTPException) as err:
        A.add_agency(A.AgencyIn(name="swift staffing"), request=None, db=db, current_user=None)
    assert "already exists" in err.value.detail


def test_daily_or_hourly_pay_needs_a_rate(db, agency):
    with pytest.raises(HTTPException) as err:
        E._check_pay(db, agency.id, "hourly", None)
    assert "hourly rate" in err.value.detail
    with pytest.raises(HTTPException):
        E._check_pay(db, 999, "monthly", None)
    E._check_pay(db, agency.id, "daily", 800)
