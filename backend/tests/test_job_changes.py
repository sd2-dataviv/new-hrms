"""Phase 15 D: job changes (who proposes and approves, applying now or on the day, HR's direct edits kept,
the timeline and who sees it, band warnings, letters) and payroll from the effective date (a pay change
within the month priced by day, no change = exactly as before, arrears for months already paid, once).

    pytest tests/test_job_changes.py -v
"""
from datetime import date, datetime, time
from zoneinfo import ZoneInfo

import pytest

from app.models.department import Department
from app.models.payroll import PayrollRecord
from fastapi import HTTPException

import app.models.job  # noqa: F401  (the tables, until models/__init__ lists them)
from app.models.attendance import AttendanceLog
from app.models.audit_log import AuditLog
from app.models.document import Document
from app.models.job import JobChange, PayGrade
from app.models.notification import Notification
from app.routers import employees as employees_router
from app.schemas.employee import EmployeeUpdate
from app.services import job_changes as svc
from app.services import location_service, payroll_service
from test_punches import db, make_employee  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit
TODAY = date(2026, 11, 10)
OCT = [date(2026, 10, d) for d in range(1, 32)]
WORKDAYS = [d for d in OCT if d.weekday() != 6]          # the General shift: Sunday off


@pytest.fixture(autouse=True)
def november(monkeypatch, tmp_path):
    """Now = 10 Nov 2026 (October is over); letters into a temp folder; no real messages."""
    now = datetime(2026, 11, 10, 12, tzinfo=ZoneInfo("Asia/Kolkata"))
    monkeypatch.setattr(location_service, "utc_now", lambda: now.astimezone(ZoneInfo("UTC")))
    monkeypatch.setattr(svc, "today", lambda: TODAY)
    from app.routers import documents
    monkeypatch.setattr(documents, "DOCS_DIR", str(tmp_path))
    sent = []
    monkeypatch.setattr(svc, "_send", lambda db, emp, text: sent.append((emp.id, text)))
    return sent


@pytest.fixture
def no_letters(monkeypatch):
    made = []
    monkeypatch.setattr(svc, "make_letter", lambda db, emp, jc, hr, request=None: made.append((emp.id, jc.kind)) or None)
    return made


def team(db):
    hr = make_employee(db, "Hr", role="admin")
    boss = make_employee(db, "Boss", role="manager")
    ravi = make_employee(db, "Ravi", manager=boss)
    ravi.designation, ravi.monthly_salary = "Operator", 31_000.0
    other = make_employee(db, "Other")
    db.commit()
    return hr, boss, ravi, other


def err_field(e):
    return e.value.detail[0]["loc"][-1]


def work(db, emp, days):
    for d in days:
        db.add(AttendanceLog(employee_id=emp.id, date=d, login_time=datetime.combine(d, time(10)),
                             logout_time=datetime.combine(d, time(19))))
    db.commit()


# ─────────────────────────────────────────────────────────────── who proposes and decides

def test_who_may_propose(db, no_letters):
    hr, boss, ravi, other = team(db)
    jc = svc.propose(db, boss, ravi, "promotion", TODAY, {"designation": "Senior Operator"}, "Good year")
    assert jc.status == "pending" and jc.before == {"designation": "Operator"} and jc.after == {"designation": "Senior Operator"}
    assert db.query(Notification).filter(Notification.employee_id == hr.id).count() == 1     # HR is told
    for who, target in ((boss, other), (ravi, ravi), (other, ravi), (boss, boss)):
        with pytest.raises(HTTPException) as e:
            svc.propose(db, who, target, "pay_change", TODAY, {"monthly_salary": 40_000})
        assert e.value.status_code == 403
    svc.propose(db, hr, other, "role_change", TODAY, {"designation": "Fitter"})              # HR: anyone
    with pytest.raises(HTTPException) as e:                                                  # a manager can't set pay blind
        svc.propose(db, boss, ravi, "promotion", TODAY, {"designation": "Lead", "monthly_salary": 50_000})
    assert e.value.status_code == 422 and err_field(e) == "monthly_salary" and "pay HR" in e.value.detail[0]["msg"]


def test_checks_name_the_field(db, no_letters):
    hr, boss, ravi, other = team(db)
    cases = [("promotion", {"monthly_salary": 40_000}, "designation"),        # a promotion needs a role or grade
             ("pay_change", {"monthly_salary": 31_000}, "monthly_salary"),    # the same pay
             ("manager_change", {"reporting_manager_id": ravi.id}, "reporting_manager_id"),
             ("grade_change", {"grade_id": 999}, "grade_id"),
             ("transfer", {"location_id": 999}, "location_id"),
             ("pay_change", {"monthly_salary": -5}, "monthly_salary"),
             ("pay_change", {"pay_basis": "daily"}, "pay_rate"),               # daily pay needs a rate
             ("spaceship", {"designation": "X"}, "kind")]
    for kind, after, field in cases:
        with pytest.raises(HTTPException) as e:
            svc.propose(db, hr, ravi, kind, TODAY, after)
        assert err_field(e) == field, (kind, after)
    with pytest.raises(HTTPException) as e:
        svc.propose(db, hr, ravi, "pay_change", None, {"monthly_salary": 40_000})
    assert err_field(e) == "effective_date"
    with pytest.raises(HTTPException) as e:                  # the manager's manager can't report to them
        boss.reporting_manager_id = hr.id
        db.commit()
        svc.propose(db, hr, hr, "manager_change", TODAY, {"reporting_manager_id": ravi.id})
    assert err_field(e) == "reporting_manager_id"
    assert db.query(JobChange).count() == 0


def test_approve_reject_cancel_rules(db, no_letters):
    hr, boss, ravi, other = team(db)
    jc = svc.propose(db, boss, ravi, "role_change", TODAY, {"designation": "Line Lead"})   # managers never set pay
    with pytest.raises(HTTPException) as e:
        svc.approve(db, boss, jc)                             # managers propose, HR approves
    assert e.value.status_code == 403
    with pytest.raises(HTTPException) as e:
        svc.reject(db, hr, jc, "no")
    assert err_field(e) == "reason"
    svc.reject(db, hr, jc, "Not in this year's budget")
    assert jc.status == "rejected" and jc.reject_reason.startswith("Not in")
    with pytest.raises(HTTPException) as e:
        svc.approve(db, hr, jc)
    assert e.value.status_code == 409
    mine = svc.propose(db, hr, hr, "role_change", TODAY, {"designation": "HR Head"})
    with pytest.raises(HTTPException) as e:
        svc.approve(db, hr, mine)                            # nobody approves their own
    assert e.value.status_code == 403
    assert [i["id"] for i in svc.inbox_items(db, hr) if i["kind"] == "job_change"] == []     # not in their own inbox
    hr2 = make_employee(db, "Hrtwo", role="admin")
    items = [i for i in svc.inbox_items(db, hr2) if i["kind"] == "job_change"]
    assert [i["id"] for i in items] == [mine.id] and items[0]["actions"][1]["note_required"] is True
    svc.cancel(db, hr, mine)
    assert mine.status == "cancelled"
    third = svc.propose(db, boss, ravi, "role_change", TODAY, {"designation": "Lead"})
    with pytest.raises(HTTPException):
        svc.cancel(db, other, third)                         # only the proposer or HR
    svc.cancel(db, boss, third)


# ─────────────────────────────────────────────────────────────── applying

def test_approve_today_applies_now_like_the_employee_form(db, no_letters, november):
    hr, boss, ravi, other = team(db)
    g = PayGrade(name="G3", currency="INR", min_pay=25_000, mid_pay=32_000, max_pay=40_000)
    db.add(g)
    from app.models.department import Department
    db.add(Department(name="Assembly", is_active=True))      # sweep: a transfer goes to an existing department
    db.commit()
    jc = svc.propose(db, boss, ravi, "promotion", TODAY,
                     {"designation": "Line Lead", "department": "Assembly", "grade_id": g.id, "reporting_manager_id": hr.id})
    svc.approve(db, hr, jc)
    db.refresh(ravi)
    assert jc.status == "applied" and jc.applied_at is not None
    assert (ravi.designation, ravi.department, ravi.grade_id, ravi.reporting_manager_id) == ("Line Lead", "Assembly", g.id, hr.id)
    assert ravi.department_id is not None and ravi.department_ref.name == "Assembly"     # through department_service
    a = db.query(AuditLog).filter(AuditLog.action == "job_change_applied").one()
    assert a.details["before"]["designation"] == "Operator" and a.details["after"]["designation"] == "Line Lead"
    assert db.query(Notification).filter(Notification.employee_id == ravi.id).count() >= 1
    assert november and november[-1][0] == ravi.id                                     # WhatsApp (if opted in)
    assert no_letters == [(ravi.id, "promotion")]


def test_a_later_date_is_applied_by_the_daily_job_once(db, no_letters):
    hr, boss, ravi, other = team(db)
    jc = svc.propose(db, hr, ravi, "pay_change", date(2026, 12, 1), {"monthly_salary": 36_000})
    svc.approve(db, hr, jc)
    db.refresh(ravi)
    assert jc.status == "approved" and ravi.monthly_salary == 31_000
    assert svc.run_daily(db, today=date(2026, 11, 30))["applied"] == 0
    assert svc.run_daily(db, today=date(2026, 12, 1))["applied"] == 1
    db.refresh(ravi)
    assert jc.status == "applied" and ravi.monthly_salary == 36_000
    assert svc.run_daily(db, today=date(2026, 12, 2))["applied"] == 0


def test_an_earlier_date_than_a_change_in_effect_is_refused(db, no_letters):
    hr, boss, ravi, other = team(db)
    svc.approve(db, hr, svc.propose(db, hr, ravi, "pay_change", date(2026, 11, 1), {"monthly_salary": 33_000}))
    with pytest.raises(HTTPException) as e:
        svc.propose(db, hr, ravi, "pay_change", date(2026, 10, 1), {"monthly_salary": 32_000})
    assert err_field(e) == "effective_date"
    svc.propose(db, hr, ravi, "role_change", date(2026, 10, 1), {"designation": "Fitter"})   # other fields: fine


def test_hr_direct_edit_is_kept_in_the_history(db):
    hr, boss, ravi, other = team(db)
    employees_router.update_employee(ravi.id, EmployeeUpdate(designation="Welder", monthly_salary=32_500, phone="+919800000001"),
                                     db=db, current_user=hr)
    row = db.query(JobChange).one()
    assert (row.kind, row.status, row.effective_date, row.source) == ("edit", "applied", TODAY, "edit")
    assert row.before == {"designation": "Operator", "monthly_salary": 31_000} and row.after["monthly_salary"] == 32_500
    employees_router.update_employee(ravi.id, EmployeeUpdate(phone="+919800000002"), db=db, current_user=hr)
    employees_router.update_employee(ravi.id, EmployeeUpdate(language="hi"), db=db, current_user=ravi)
    assert db.query(JobChange).count() == 1                  # no job field changed: nothing more
    assert svc.listing(db, hr, "all") == []                  # edits are history, not requests


def test_timeline_and_who_sees_it(db, no_letters):
    hr, boss, ravi, other = team(db)
    ravi.join_date = datetime(2025, 4, 1)
    db.commit()
    svc.approve(db, hr, svc.propose(db, hr, ravi, "role_change", date(2026, 6, 1), {"designation": "Fitter"}))
    svc.approve(db, hr, svc.propose(db, hr, ravi, "pay_change", date(2026, 12, 1), {"monthly_salary": 35_000}))
    svc.propose(db, boss, ravi, "promotion", date(2027, 1, 1), {"designation": "Lead"})       # pending
    mine = svc.timeline(db, ravi, ravi)
    assert [e["kind"] for e in mine["events"]] == ["pay_change", "role_change", "hire"]       # newest first, no proposal
    assert mine["events"][0]["status"] == "approved" and mine["events"][-1]["effective_date"] == "2025-04-01"
    seen = svc.timeline(db, boss, ravi)
    assert [e["kind"] for e in seen["events"]][0] == "promotion"                             # the manager sees it
    assert len(svc.timeline(db, hr, ravi)["events"]) == 4
    with pytest.raises(HTTPException) as e:
        svc.timeline(db, other, ravi)
    assert e.value.status_code == 403
    assert {c["employee"]["id"] for c in svc.listing(db, boss, "all")} == {ravi.id}


def test_band_warning_and_compa_ratio(db, no_letters):
    hr, boss, ravi, other = team(db)
    g = PayGrade(name="G2", currency="INR", min_pay=20_000, mid_pay=25_000, max_pay=30_000)
    db.add(g)
    db.commit()
    jc = svc.propose(db, hr, ravi, "grade_change", TODAY, {"grade_id": g.id})              # 31,000 is over G2's max
    v = svc.change_view(db, jc, hr)
    assert v["warnings"] and "Above the G2 band" in v["warnings"][0]                          # a warning, not a block
    svc.approve(db, hr, jc)
    t = svc.timeline(db, hr, ravi)
    assert t["compa_ratio"] == pytest.approx(1.24) and "Above" in t["band_warning"]
    b = svc.band_check(g, 22_000)
    assert (b["position"], b["outside"]) == ("below_mid", None)


def test_letters_made_signed_and_released(db):
    hr, boss, ravi, other = team(db)
    p = svc.propose(db, hr, ravi, "promotion", TODAY, {"designation": "Supervisor", "monthly_salary": 36_000})
    svc.approve(db, hr, p)
    doc = db.get(Document, p.letter_document_id)
    assert doc.document_type == "promotion_letter" and doc.status == "published" and doc.signed_by == hr.id
    assert "Supervisor" in doc.html_content and "36,000.00" in doc.html_content          # the old role was on it
    assert "Operator" in doc.html_content
    assert "communicated to you separately" not in doc.html_content                       # the pay is in it
    assert "<b>Hr</b>" in doc.html_content and "<b>Boss</b>" not in doc.html_content      # signed by HR, not the manager
    q = svc.propose(db, hr, ravi, "pay_change", date(2026, 12, 1), {"monthly_salary": 38_000})
    svc.approve(db, hr, q)
    doc = db.get(Document, q.letter_document_id)
    assert doc.document_type == "salary_revision_letter" and doc.is_confidential and doc.status == "published"
    assert "36,000.00" in doc.html_content and "38,000.00" in doc.html_content
    r = svc.propose(db, hr, ravi, "role_change", TODAY, {"designation": "Planner"})
    svc.approve(db, hr, r)
    assert r.letter_document_id is None                                                     # no letter for this kind


# ─────────────────────────────────────────────────────────────── payroll from the effective date

def oct_pay(db, emp):
    return payroll_service.compute_payroll(db, emp.id, 10, 2026)


def test_no_change_pays_exactly_as_before(db, no_letters):
    hr, boss, ravi, other = team(db)
    db.add(Department(name="Paint", is_active=True))           # 37 B3
    twin = make_employee(db, "Twin")
    twin.monthly_salary = 31_000.0
    db.commit()
    work(db, ravi, WORKDAYS[2:])
    work(db, twin, WORKDAYS[2:])
    svc.approve(db, hr, svc.propose(db, hr, ravi, "role_change", date(2026, 10, 15), {"designation": "Fitter"}))
    employees_router.update_employee(ravi.id, EmployeeUpdate(department="Paint"), db=db, current_user=hr)   # an edit
    assert svc.pay_in_month(db, ravi, date(2026, 10, 1), date(2026, 10, 31)) is None
    a, b = oct_pay(db, ravi), oct_pay(db, twin)
    for k in ("basic_salary", "hra", "gross_salary", "employee_pf", "esi", "tds", "net_salary", "paid_days"):
        assert getattr(a, k) == getattr(b, k), k
    assert a.arrears is None and a.bonus == 0
    assert not any("Pay changed" in w for w in a.warnings)


def test_mid_month_pay_change_is_priced_by_day(db, no_letters):
    hr, boss, ravi, other = team(db)
    work(db, ravi, WORKDAYS)
    svc.approve(db, hr, svc.propose(db, hr, ravi, "pay_change", date(2026, 10, 16), {"monthly_salary": 37_200}))
    r = oct_pay(db, ravi)
    assert r.basic_salary == 15 * 1_000 + 16 * 1_200 == 34_200                 # 1-15 Oct old pay, 16-31 new
    assert r.hra == round(34_200 * 0.4, 2)
    assert any("Pay changed within the month" in w and "16 Oct" in w for w in r.warnings)
    # a month wholly before a change is paid at the old pay, though the record now says the new
    other.monthly_salary = 31_000.0
    db.commit()
    work(db, other, WORKDAYS)
    svc.approve(db, hr, svc.propose(db, hr, other, "pay_change", date(2026, 11, 1), {"monthly_salary": 40_000}))
    db.refresh(other)
    assert other.monthly_salary == 40_000
    o = oct_pay(db, other)
    assert o.basic_salary == 31_000 and o.hra == 12_400
    assert not any("Pay changed" in w for w in o.warnings)


def test_daily_rate_change_within_the_month(db, no_letters):
    hr, boss, ravi, other = team(db)
    ravi.pay_basis, ravi.pay_rate = "daily", 1_000.0
    db.commit()
    work(db, ravi, WORKDAYS)
    svc.approve(db, hr, svc.propose(db, hr, ravi, "pay_change", date(2026, 10, 16), {"pay_rate": 1_200}))
    r = oct_pay(db, ravi)
    before = [d for d in WORKDAYS if d.day < 16]
    after = [d for d in WORKDAYS if d.day >= 16]
    assert r.basic_salary == len(before) * 1_000 + len(after) * 1_200 == 13 * 1_000 + 14 * 1_200


def test_arrears_for_a_month_already_paid_go_into_the_next_payroll_once(db, no_letters):
    hr, boss, ravi, other = team(db)
    work(db, ravi, WORKDAYS)
    oct_rec = oct_pay(db, ravi)
    assert oct_rec.basic_salary == 31_000
    oct_rec.status = "final"
    db.commit()
    jc = svc.propose(db, hr, ravi, "pay_change", date(2026, 10, 16), {"monthly_salary": 37_200})
    svc.approve(db, hr, jc)
    assert jc.arrears_total == 4_480 and jc.arrears[0] == {"year": 2026, "month": 10, "share": pytest.approx(16 / 31, abs=1e-4),
                                                          "basic": 3_200.0, "hra": 1_280.0, "amount": 4_480.0}
    work(db, ravi, [date(2026, 11, d) for d in range(2, 10) if date(2026, 11, d).weekday() != 6])
    nov = payroll_service.compute_payroll(db, ravi.id, 11, 2026)
    assert nov.arrears == 4_480 and nov.arrears_items[0]["label"] == "Salary arrears (Oct 2026)"
    assert nov.gross_salary == round(nov.basic_salary + nov.hra + nov.overtime_pay + 4_480, 2)
    assert any("Salary arrears INR 4,480.00" in w for w in nov.warnings)
    db.refresh(jc)
    assert (jc.arrears_year, jc.arrears_month) == (2026, 11)
    again = payroll_service.compute_payroll(db, ravi.id, 11, 2026)                    # the same month again: still once
    assert again.arrears == 4_480
    assert svc.arrears_for(db, ravi.id, 2026, 12)[0] == 0                             # never a second time
    view = svc.change_view(db, jc, hr)
    assert view["arrears_paid"] == "2026-11" and view["arrears_total"] == 4_480
    # October reopened and computed again after November paid its arrears: still the old pay (never twice)
    oct_rec = db.query(PayrollRecord).filter_by(employee_id=ravi.id, year=2026, month=10).one()
    oct_rec.status = "draft"
    db.commit()
    oct_again = payroll_service.compute_payroll(db, ravi.id, 10, 2026)
    assert oct_again.basic_salary == 31_000
    db.refresh(jc)
    assert jc.arrears_total == 4_480 and (jc.arrears_year, jc.arrears_month) == (2026, 11)


def test_a_pay_cut_dated_back_is_not_recovered(db, no_letters):
    hr, boss, ravi, other = team(db)
    work(db, ravi, WORKDAYS)
    rec = oct_pay(db, ravi)
    rec.status = "final"
    db.commit()
    jc = svc.propose(db, hr, ravi, "pay_change", date(2026, 10, 1), {"monthly_salary": 30_000})
    svc.approve(db, hr, jc)
    assert jc.arrears is None and jc.arrears_total is None


def test_a_transfer_ends_the_old_sites_roster(db, no_letters):
    from datetime import time as t
    from app.models.location import Location
    from app.models.shift import Shift, ShiftAssignment
    hr, boss, ravi, other = team(db)
    office = Location(name="Office Two", timezone="Asia/Kolkata")
    a_shift = Shift(name="A shift", start_time=t(6), end_time=t(14), grace_minutes=10, lunch_start=t(10), lunch_end=t(11),
                    checkout_from=t(12), half_day_minutes=240, overtime_after_minutes=480, overtime_multiplier=2.0,
                    holiday_ot_multiplier=2.0, weekly_offs=[6], is_default=False, is_active=True)
    db.add_all([office, a_shift])
    db.flush()
    old = ShiftAssignment(employee_id=ravi.id, shift_id=a_shift.id, start_date=date(2025, 1, 1))
    later = ShiftAssignment(employee_id=ravi.id, shift_id=a_shift.id, start_date=date(2026, 12, 7))
    db.add_all([old, later])
    db.commit()
    jc = svc.propose(db, hr, ravi, "transfer", TODAY, {"location_id": office.id})
    svc.approve(db, hr, jc)
    db.refresh(old)
    assert ravi.location_id == office.id and old.end_date == date(2026, 11, 9)     # ends the day before the move
    assert db.get(ShiftAssignment, later.id) is None                                # a roster ahead of it goes
    a = db.query(AuditLog).filter(AuditLog.action == "job_change_applied").one()
    assert a.details["roster_ended"] == ["A shift"]
