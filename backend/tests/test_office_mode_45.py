"""Roadmap 45: office / IT company go-live fixes, unit tests on in-memory SQLite.

  A3  a new weekend moves the company's shifts still on the old one
  A2  a company's own Full HR Admin edits its own settings, not Group HR's
  B   ESI by the full month's wages; once covered, the whole contribution period
  C   button punch (site punch method, office network flag)
  D   built-in Unpaid Leave, HR marks an unpaid absence
  E   go-live and fixed salary: statuses, payroll, TDS gap, regime lock
"""
from datetime import date, datetime, time
from zoneinfo import ZoneInfo

import pytest
from fastapi import HTTPException
from starlette.requests import Request

from app.models.attendance import AttendanceLog
from app.models.leave import LeaveRequest
from app.models.location import Location
from app.models.notification import Notification
from app.models.org import HRScope, LegalEntity
from app.models.payroll import PayrollRecord, YtdFigure
from app.models.shift import Shift
from app.routers import face as face_router
from app.routers import leaves as leaves_router
from app.routers import org as org_router
from app.services import attendance_status, income_tax, location_service, office_mode, payroll_service, tax_declarations
from app.services.attendance_status import resolve
from test_punches import db, make_employee  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit
SALARY = 31_000.0
OCT = [date(2026, 10, d) for d in range(1, 32)]
WORKDAYS = [d for d in OCT if d.weekday() != 6]
EVENING = datetime(2026, 10, 14, 20, 0)


def _now(monkeypatch, *args):
    now = datetime(*args, tzinfo=ZoneInfo("Asia/Kolkata"))
    monkeypatch.setattr(location_service, "utc_now", lambda: now.astimezone(ZoneInfo("UTC")))


@pytest.fixture(autouse=True)
def november(monkeypatch):
    _now(monkeypatch, 2026, 11, 10, 12)


def company(db, **rules) -> LegalEntity:
    e = LegalEntity(name="Nimbus Labs", country="IN", currency="INR", timezone="Asia/Kolkata", weekend_days=[6],
                    payroll_pack="india", registration={}, rules=rules, is_default=True, is_active=True)
    db.add(e)
    db.flush()
    loc = db.query(Location).first()
    loc.entity_id = e.id
    db.commit()
    office_mode.forget(db)
    return e


@pytest.fixture
def emp(db):
    e = make_employee(db, "Pat")
    e.monthly_salary = SALARY
    db.commit()
    return e


def work(db, emp, d, start=(10, 0), end=(19, 0)):
    db.add(AttendanceLog(employee_id=emp.id, date=d, login_time=datetime.combine(d, time(*start)),
                         logout_time=datetime.combine(d, time(*end)) if end else None))
    db.commit()


def pay(db, emp, month=10, year=2026):
    return payroll_service.compute_payroll(db, emp.id, month, year)


def request_from(ip="49.207.1.10"):
    return Request({"type": "http", "method": "POST", "path": "/", "headers": [], "client": (ip, 1234),
                    "query_string": b""})


# ── E: statuses ──────────────────────────────────────────────────────────────

def test_a_missed_day_before_go_live_is_not_absent():
    d = date(2026, 10, 14)
    assert resolve(d, None, holiday=None, leave=None, now_local=EVENING, go_live=date(2026, 10, 15)).status == "before_go_live"
    assert resolve(d, None, holiday=None, leave=None, now_local=EVENING, go_live=d).status == "absent"
    came = AttendanceLog(date=d, login_time=datetime(2026, 10, 14, 10))
    assert resolve(d, came, holiday=None, leave=None, now_local=EVENING, go_live=date(2026, 11, 1)).status == "present"


def test_fixed_salary_missed_day_is_no_punch_and_go_live_comes_first():
    d = date(2026, 10, 14)
    assert resolve(d, None, holiday=None, leave=None, now_local=EVENING, fixed=True).status == "no_punch"
    assert resolve(d, None, holiday=None, leave=None, now_local=EVENING, fixed=True,
                   go_live=date(2026, 10, 20)).status == "before_go_live"
    assert resolve(d, None, holiday="Diwali", leave=None, now_local=EVENING, fixed=True).status == "holiday"


# ── E: payroll ───────────────────────────────────────────────────────────────

def test_fixed_salary_pays_the_month_without_any_punch(db, emp):
    company(db, pay_mode="fixed")
    r = pay(db, emp)                         # attendance mode would refuse: no attendance data
    assert (r.paid_days, r.lop_days) == (31, 0) and r.basic_salary == SALARY


def test_a_zero_salary_is_flagged_not_paid_silently(db, emp):
    company(db, pay_mode="fixed")
    emp.monthly_salary = 0
    db.commit()
    r = pay(db, emp)
    assert r.net_salary == 0 and any("no monthly salary set" in w for w in r.warnings)


def test_fixed_salary_has_no_late_or_half_day_cut(db, emp, monkeypatch):
    monkeypatch.setattr(payroll_service.settings, "LATE_ALLOWED_PER_MONTH", 0)
    company(db, pay_mode="fixed")
    work(db, emp, WORKDAYS[0], start=(11, 30))                    # late
    work(db, emp, WORKDAYS[1], start=(10, 0), end=(12, 0))        # half day
    r = pay(db, emp)
    assert r.paid_days == 31 and r.late_deduction == 0


def test_fixed_salary_unpaid_leave_is_cut(db, emp):
    company(db, pay_mode="fixed")
    db.add(LeaveRequest(employee_id=emp.id, leave_type="unpaid", start_date=WORKDAYS[2], end_date=WORKDAYS[3],
                        status="approved", days_requested=2, is_lop=False, lop_days=0))
    db.commit()
    r = pay(db, emp)
    assert r.paid_days == 29 and r.lop_days == 2


def test_days_before_go_live_are_paid_and_later_misses_are_absent(db, emp):
    company(db, go_live="2026-10-15")
    for d in WORKDAYS:
        if date(2026, 10, 15) <= d and d != date(2026, 10, 20):
            work(db, emp, d)
    r = pay(db, emp)
    assert (r.paid_days, r.lop_days) == (30, 1)


def test_a_company_without_go_live_still_counts_absence(db, emp):
    company(db)
    for d in WORKDAYS[1:]:
        work(db, emp, d)
    assert pay(db, emp).lop_days == 1


# ── E: TDS gap and the regime lock ───────────────────────────────────────────

def test_ytd_missing_lists_old_payroll_months_not_entered(db, emp):
    gl = date(2026, 12, 11)
    assert income_tax.ytd_missing(db, emp, 2026, 12, gl) == [(2026, m) for m in range(4, 12)]
    db.add(YtdFigure(employee_id=emp.id, year=2026, month=4, gross=50_000))
    emp.join_date = datetime(2026, 8, 5)
    db.commit()
    assert income_tax.ytd_missing(db, emp, 2026, 12, gl) == [(2026, m) for m in range(8, 12)]
    assert income_tax.ytd_missing(db, emp, 2026, 12, None) == []
    assert income_tax.ytd_missing(db, emp, 2027, 1, gl) == [(2026, m) for m in range(8, 12)]


def test_regime_lock_is_at_least_30_days_after_go_live(db, emp):
    assert tax_declarations.lock_for(db, "2026-27", emp) == tax_declarations.dates(db, "2026-27")["lock"]
    company(db, go_live="2026-12-11")
    assert tax_declarations.lock_for(db, "2026-27", emp) == date(2027, 1, 10)
    assert tax_declarations.lock_for(db, "2025-26", emp) == tax_declarations.dates(db, "2025-26")["lock"]


# ── B: ESI ───────────────────────────────────────────────────────────────────

def test_esi_period_months():
    assert payroll_service.esi_period_months(2026, 4) == []
    assert payroll_service.esi_period_months(2026, 7) == [(2026, 4), (2026, 5), (2026, 6)]
    assert payroll_service.esi_period_months(2026, 10) == []
    assert payroll_service.esi_period_months(2027, 2) == [(2026, 10), (2026, 11), (2026, 12), (2027, 1)]


def _half_month(db, emp, salary):
    emp.monthly_salary = salary
    db.commit()
    for d in WORKDAYS[:13]:
        work(db, emp, d)


def test_esi_follows_the_full_months_wages_not_a_short_month(db, emp):
    _half_month(db, emp, 30_000)                       # earned ~half: still over the limit
    assert pay(db, emp).esi == 0


def test_esi_applies_under_the_limit(db, emp):
    _half_month(db, emp, 15_000)
    assert pay(db, emp).esi > 0


def test_esi_once_covered_stays_for_the_period(db, emp, monkeypatch):
    _now(monkeypatch, 2027, 1, 10, 12)
    emp.monthly_salary = 30_000
    db.add(PayrollRecord(employee_id=emp.id, year=2026, month=11, run_kind="regular", status="final", esi=150.0))
    db.commit()
    for d in range(1, 32):
        dd = date(2026, 12, d)
        if dd.weekday() != 6:
            work(db, emp, dd)
    assert pay(db, emp, 12, 2026).esi > 0


# ── A3: the weekend moves the shifts ─────────────────────────────────────────

def test_a_new_weekend_moves_the_shifts_still_on_the_old_one(db):
    e = company(db)
    db.add(Shift(name="Night", start_time=time(22), end_time=time(6), lunch_start=time(1), lunch_end=time(2),
                 checkout_from=time(5), weekly_offs=[0], is_active=True))
    db.commit()
    old = list(e.weekend_days)
    e.weekend_days = [5, 6]
    out = office_mode.follow_weekend(db, e, old)
    assert out == {"changed": ["General"], "kept": ["Night"]}
    assert db.query(Shift).filter(Shift.name == "General").one().weekly_offs == [5, 6]


# ── A2: who may change the company ───────────────────────────────────────────

def test_own_full_admin_edits_own_settings_only(db):
    e = company(db)
    other = LegalEntity(name="Other Co", country="IN", currency="INR", timezone="Asia/Kolkata", weekend_days=[6],
                        payroll_pack="india", registration={}, rules={}, is_active=True)
    db.add(other)
    hr = make_employee(db, "Priya", role="admin")
    db.add(HRScope(employee_id=hr.id, entity_id=e.id))
    db.commit()
    ok = org_router.EntityUpdate(weekend_days=[5, 6], pay_mode="fixed", go_live=date(2026, 12, 11))
    org_router._ensure_may_edit(db, hr, e, ok)
    with pytest.raises(HTTPException) as no:
        org_router._ensure_may_edit(db, hr, e, org_router.EntityUpdate(currency="USD"))
    assert no.value.status_code == 403
    with pytest.raises(HTTPException):
        org_router._ensure_may_edit(db, hr, other, ok)
    hr.hr_role = "payroll"
    db.commit()
    with pytest.raises(HTTPException):
        org_router._ensure_may_edit(db, hr, e, ok)


def test_pay_mode_and_go_live_are_kept_in_rules(db):
    e = company(db)
    changes = org_router.change_entity(db, e, org_router.EntityUpdate(pay_mode="fixed", go_live=date(2026, 12, 11)))
    assert changes["pay_mode"] == "fixed" and e.rules["go_live"] == "2026-12-11"
    view = org_router._entity_view(e)
    assert view["pay_mode"] == "fixed" and "pay_mode" not in (view.get("rules") or {})


# ── C: button punch ──────────────────────────────────────────────────────────

def test_office_network_check():
    assert face_router.on_office_network("49.207.1.10", ["49.207.1.10"])
    assert face_router.on_office_network("10.0.0.7", ["10.0.0.0/24"])
    assert not face_router.on_office_network("8.8.8.8", ["10.0.0.0/24", "bad"])
    assert not face_router.on_office_network(None, ["10.0.0.0/24"])


def test_button_punch_needs_the_sites_button_method(db, emp, monkeypatch):
    _now(monkeypatch, 2026, 10, 14, 10)
    body = face_router.ButtonPunchIn(kind="in")
    with pytest.raises(HTTPException) as no:
        face_router.button_punch(body, request_from(), db, emp)
    assert no.value.status_code == 403
    loc = db.query(Location).first()
    loc.punch_method, loc.office_ips = "button", ["49.207.1.0/24"]
    db.commit()
    r = face_router.button_punch(body, request_from(), db, emp)
    assert r["record"]["flagged"] is False
    log = db.query(AttendanceLog).filter(AttendanceLog.employee_id == emp.id).one()
    assert log.login_time is not None and log.punches[-1].source == "web"
    out = face_router.button_punch(face_router.ButtonPunchIn(kind="out"), request_from("8.8.8.8"), db, emp)
    assert out["record"]["flagged"] is True


# ── D: unpaid absence ────────────────────────────────────────────────────────

def test_hr_marks_an_unpaid_absence_and_the_employee_is_told(db, emp):
    company(db, pay_mode="fixed")
    hr = make_employee(db, "Hema", role="admin")
    body = leaves_router.UnpaidAbsenceIn(employee_id=emp.id, start_date=WORKDAYS[-3], end_date=WORKDAYS[-3],
                                         reason="Not at work, no leave applied")
    req = leaves_router.mark_unpaid_absence(body, request_from(), db, hr)
    assert (req.status, req.leave_type, req.days_requested) == ("approved", "unpaid", 1)
    assert db.query(Notification).filter(Notification.employee_id == emp.id,
                                         Notification.title == "Unpaid absence marked").count() == 1
    st = attendance_status.statuses_for_range(db, emp, WORKDAYS[-3], WORKDAYS[-3])[WORKDAYS[-3]][0]
    assert st.status == "unpaid_leave"
    r = pay(db, emp)
    assert (r.paid_days, r.lop_days) == (30, 1)


# ── D: the Monday list; reports and registers follow fixed pay ──────────────

def test_monday_no_punch_list_goes_to_the_manager(db, monkeypatch):
    _now(monkeypatch, 2026, 10, 19, 9)                   # Monday
    company(db, pay_mode="fixed")
    boss = make_employee(db, "Bala", role="manager")
    staff = make_employee(db, "Ravi", manager=boss)
    for d in (date(2026, 10, 12), date(2026, 10, 13), date(2026, 10, 15), date(2026, 10, 16), date(2026, 10, 17)):
        work(db, staff, d)                               # missed Wed 14 Oct
    for d in [date(2026, 10, 12) + __import__("datetime").timedelta(days=i) for i in range(6)]:
        work(db, boss, d)
    out = office_mode.no_punch_week(db, date(2026, 10, 19))
    assert out == {"people": 1, "told": 1}
    n = db.query(Notification).filter(Notification.employee_id == boss.id).one()
    assert "Ravi: Wed 14 Oct" in n.message


def test_monday_list_is_empty_for_attendance_pay(db):
    company(db)
    make_employee(db, "Ravi")
    assert office_mode.no_punch_week(db, date(2026, 10, 19)) == {"people": 0, "told": 0}


def test_reconcile_report_counts_no_punch_as_paid(db, emp):
    from app.services import report_reconcile as rr
    company(db, pay_mode="fixed")
    hr = make_employee(db, "Hema", role="admin")
    emp.employee_code = "NL-0001"
    db.commit()
    r = pay(db, emp)
    db.add(PayrollRecord(employee_id=emp.id, year=2026, month=10, run_kind="regular", status="final",
                         lop_days=r.lop_days, paid_days=r.paid_days))
    db.commit()
    res = rr.run(db, hr, "attendance_vs_paid", {"month": "2026-10"}, today=date(2026, 11, 10))
    cols = [c["key"] if isinstance(c, dict) else c.key for c in res.columns]
    row = dict(zip(cols, (res.rows[0][1] if isinstance(res.rows[0], tuple) else res.rows[0])))
    assert row["expected_lop"] == 0 and row["absent"] == 0 and row["present"] == len(WORKDAYS)


def test_register_codes_and_team_figures_know_the_new_statuses(db, emp):
    from app.services import perf_measures, statutory_files
    assert statutory_files.CODES["no_punch"] == "NP" and statutory_files.CODES["before_go_live"] == "-"
    company(db, pay_mode="fixed", go_live="2026-10-15")
    work(db, emp, date(2026, 10, 1))                     # attendance starts before go-live
    for d in WORKDAYS:
        if d >= date(2026, 10, 20):
            work(db, emp, d)
    a = perf_measures.attendance(db, [emp], date(2026, 10, 1), date(2026, 10, 31), date(2026, 11, 10))[emp.id]
    assert a["absent"] == 0
    assert a["working"] == len([d for d in WORKDAYS if d >= date(2026, 10, 15)]) + 1


def test_esi_mid_month_joiner_above_the_limit_pays_none(db, emp):
    emp.monthly_salary = 25_000
    emp.join_date = datetime(2026, 10, 20)               # earns ~10k this month: still not covered
    db.commit()
    for d in WORKDAYS:
        if d >= date(2026, 10, 20):
            work(db, emp, d)
    assert pay(db, emp).esi == 0
