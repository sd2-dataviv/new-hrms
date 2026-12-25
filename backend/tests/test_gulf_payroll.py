"""Phase 6 C: Gulf payroll (UAE and Saudi Arabia).

Allowances by day, overtime by country (night, rest day, Saudi formula),
GOSI / GPSSA, Ramadan hours, the midday ban, end-of-service, the air ticket,
annual leave by country, the WPS SIF file and the nationals dashboard.

    pytest tests/test_gulf_payroll.py -v
"""
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import pytest
from fastapi import HTTPException

from app.models.attendance import AttendanceLog
from app.models.compliance import AirTicketPayout, EmployeeAllowance, EmployeeStatutory
from app.models.location import Location
from app.models.org import LegalEntity
from app.models.shift import Shift
from app.routers import org as org_router
from app.routers import shifts as shifts_router
from app.services.gulf_bank_files import sif_text
from app.services import gulf_payroll, india_compliance, location_service, payroll_service, statutory_files, timeguard
from app.services.leave_policy import entitled_days
from app.services.shift_service import ShiftResolver, policy_of
from test_punches import db, make_employee  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit
OCT = [date(2026, 10, d) for d in range(1, 32)]
WORKDAYS = [d for d in OCT if d.weekday() != 6]          # the test shift: Sunday off


@pytest.fixture(autouse=True)
def november(monkeypatch):
    now = datetime(2026, 11, 10, 12, tzinfo=ZoneInfo("Asia/Dubai"))
    monkeypatch.setattr(location_service, "utc_now", lambda: now.astimezone(ZoneInfo("UTC")))


def entity(db, pack="uae", **rules):
    country, cur = {"uae": ("AE", "AED"), "ksa": ("SA", "SAR")}[pack]
    e = LegalEntity(name=f"ABC {country}", country=country, currency=cur, timezone="Asia/Dubai", weekend_days=[6],
                    payroll_pack=pack, registration={}, is_default=True, rules=rules)
    db.add(e)
    db.flush()
    db.query(Location).filter_by(name="Head Office").one().entity_id = e.id
    db.commit()
    return e


def person(db, salary=9000.0, **kw):
    e = make_employee(db, kw.pop("name", "Omar"))
    e.monthly_salary = salary
    for k, v in kw.items():
        setattr(e, k, v)
    db.commit()
    return e


def allow(db, emp, kind, amount, start=date(2026, 1, 1)):
    db.add(EmployeeAllowance(employee_id=emp.id, kind=kind, amount=amount, effective_from=start))
    db.commit()


def work(db, emp, d, start=(10, 0), end=(19, 0), rest=False):
    login, logout = datetime.combine(d, time(*start)), datetime.combine(d, time(*end))
    minutes = int((logout - login).total_seconds() // 60)
    db.add(AttendanceLog(employee_id=emp.id, date=d, login_time=login, logout_time=logout, is_weekend=rest,
                         overtime_minutes=0 if rest else max(0, minutes - 540)))
    db.commit()


def month(db, emp, skip=()):
    for d in WORKDAYS:
        if d not in skip:
            work(db, emp, d)


def pay(db, emp):
    return payroll_service.compute_payroll(db, emp.id, 10, 2026)


# ── allowances, overtime, social insurance ──────────────────────────────────

def test_allowances_are_paid_by_day_and_no_hra(db):
    entity(db)
    emp = person(db)
    allow(db, emp, "housing", 3000)
    allow(db, emp, "transport", 600)
    allow(db, emp, "air_ticket", 2400)
    month(db, emp)
    r = pay(db, emp)
    assert r.currency == "AED" and r.hra == 0 and r.employee_pf == r.tds == 0
    assert r.allowances_total == 3600 and r.gross_salary == 12600 and r.air_ticket_accrual == 200
    assert {i["kind"] for i in r.allowance_items} == {"housing", "transport"}
    absent = WORKDAYS[:3]
    db.query(AttendanceLog).filter(AttendanceLog.date.in_(absent)).delete(synchronize_session=False)
    db.commit()
    r = pay(db, emp)
    assert r.allowances_total == round(3000 * 28 / 31, 2) + round(600 * 28 / 31, 2)


def test_uae_overtime_day_night_and_rest_day(db):
    entity(db)
    emp = person(db)
    basic_h = 9000 * 12 / 365 / 8
    work(db, emp, WORKDAYS[0], end=(21, 0))                 # 2 h overtime, before 22:00
    r = pay(db, emp)
    assert r.overtime_pay == round(basic_h * 2 * 1.25, 2)
    work(db, emp, WORKDAYS[1], end=(23, 30))                # 4.5 h overtime, 1.5 h of it after 22:00
    work(db, emp, date(2026, 10, 4), start=(8, 0), end=(16, 0), rest=True)   # Sunday, the rest day: 8 h
    r = pay(db, emp)
    expected = basic_h * (2 * 1.25) + basic_h * (3 * 1.25 + 1.5 * 1.5) + basic_h * 8 * 1.5
    assert r.overtime_pay == round(expected, 2) and r.overtime_hours == 14.5
    assert any("Overtime over 2 h a day" in w and "02 Oct (4.5 h)" in w for w in r.warnings)


def test_gpssa_for_uae_nationals_only(db):
    entity(db)
    emirati = person(db, name="Ahmed", nationality="AE")
    expat = person(db, name="Ravi", nationality="IN")
    for e in (emirati, expat):
        allow(db, e, "housing", 3000)
        month(db, e)
    r = pay(db, emirati)
    assert (r.social_employee, r.social_employer) == (1320, 1500)            # 11 % / 12.5 % of 12,000
    assert r.net_salary == round(r.gross_salary - 1320, 2)
    r = pay(db, expat)
    assert not r.social_employee and not r.social_employer


def test_gosi_and_the_saudi_overtime_formula(db):
    entity(db, "ksa")
    old = datetime(2020, 1, 1)                     # registered before the 2024 law
    saudi = person(db, salary=8000, name="Faisal", nationality="SA", join_date=old)
    expat = person(db, salary=8000, name="Ali", nationality="PK", join_date=old)
    rich = person(db, salary=50000, name="Big", nationality="SA", join_date=old)
    new = person(db, salary=8000, name="Nawaf", nationality="SA", join_date=datetime(2025, 3, 1))
    for e in (saudi, expat, rich, new):
        allow(db, e, "housing", 2000)
        month(db, e)
    work(db, saudi, date(2026, 10, 4), start=(10, 0), end=(12, 0), rest=True)   # 2 h on the rest day
    r = pay(db, saudi)
    assert (r.social_employee, r.social_employer) == (975, 1175)               # 9.75 % / 11.75 % of 10,000
    basic_h, wage_h = 8000 * 12 / 365 / 8, 10000 * 12 / 365 / 8
    assert r.overtime_pay == round(2 * (wage_h + 0.5 * basic_h), 2)
    r = pay(db, expat)
    assert (r.social_employee, r.social_employer) == (0, 200)                  # occupational hazards only
    r = pay(db, rich)
    assert r.social_employee == round(45000 * 0.0975, 2)                       # the wage cap
    # Phase 9: joined after 3 Jul 2024: the annuity is 10 % each side from July 2026 (+0.75 % SANED, +2 % hazards)
    r = pay(db, new)
    assert (r.social_employee, r.social_employer) == (1075, 1275)


# ── Ramadan and the midday ban ──────────────────────────────────────────────

def test_ramadan_hours(db):
    entity(db, ramadan_periods=[{"start": "2026-10-05", "end": "2026-10-10"}])
    emp = person(db)
    p = ShiftResolver(db).policy(emp.id, date(2026, 10, 6))
    assert (p.end, p.overtime_after_minutes) == (time(17), 420) and "Ramadan" in p.name
    assert ShiftResolver(db).policy(emp.id, date(2026, 10, 12)).end == time(19)


def test_saudi_ramadan_hours_only_for_marked_staff(db):
    entity(db, "ksa", ramadan_periods=[{"start": "2026-10-05", "end": "2026-10-10"}])
    plain = person(db, name="Ali")
    marked = person(db, name="Faisal", ramadan_hours=True)
    day = date(2026, 10, 6)
    assert ShiftResolver(db).policy(plain.id, day).end == time(19)
    p = ShiftResolver(db).policy(marked.id, day)
    assert (p.end, p.overtime_after_minutes) == (time(16), 360)                # 6 h a day


def test_the_midday_ban(db):
    ent = entity(db)
    rules = india_compliance.rules_of(ent)
    general = ShiftResolver(db).default()                                     # lunch 12-15 covers 12:30-15:00
    assert not gulf_payroll.shift_hits_ban(general, date(2026, 7, 1), rules)
    yard = Shift(name="Yard", start_time=time(7), end_time=time(16), grace_minutes=10, lunch_start=time(13),
                 lunch_end=time(14), checkout_from=time(15), half_day_minutes=240, overtime_after_minutes=540,
                 overtime_multiplier=1.25, holiday_ot_multiplier=1.5, weekly_offs=[6], is_active=True)
    db.add(yard)
    db.commit()
    p = policy_of(yard)
    assert gulf_payroll.shift_hits_ban(p, date(2026, 7, 1), rules)
    assert not gulf_payroll.shift_hits_ban(p, date(2026, 10, 1), rules)       # out of season
    outdoor = person(db, name="Sami", outdoor=True)
    indoor = person(db, name="Nadia")
    with pytest.raises(HTTPException) as e:
        shifts_router._midday_ban_check(db, [outdoor, indoor], yard, date(2026, 6, 1), date(2026, 6, 30))
    assert e.value.status_code == 400 and "Sami" in e.value.detail and "Nadia" not in e.value.detail
    assert shifts_router._midday_ban_check(db, [outdoor], yard, date(2026, 10, 1), date(2026, 10, 31)) is None
    ent.rules = {"midday_ban_mode": "warn"}
    db.commit()
    assert "Sami" in shifts_router._midday_ban_check(db, [outdoor], yard, date(2026, 6, 1), None)


def test_timeguard_flags_outdoor_work_in_the_ban(db):
    entity(db)
    outdoor = person(db, name="Sami", outdoor=True)
    work(db, outdoor, date(2026, 7, 1), start=(7, 0), end=(16, 0))
    out = timeguard.find_exceptions(db, None, date(2026, 7, 1), date(2026, 7, 1), date(2026, 11, 10))
    assert any(e["rule"] == "midday_ban" and e["employee_id"] == outdoor.id for e in out)


# ── end of service, air ticket, leave ───────────────────────────────────────

def _lwd(join: date, years: float) -> date:
    return join + timedelta(days=round(365 * years) - 1)


def test_end_of_service_uae():
    rules = india_compliance.rules_of(None) | {}
    j = date(2015, 1, 1)
    daily = 10000 * 12 / 365
    assert gulf_payroll.eosb_uae(10000, j, _lwd(j, 0.5), rules)[0] == 0
    assert gulf_payroll.eosb_uae(10000, j, _lwd(j, 3), rules)[0] == round(daily * 21 * 3, 2)
    assert gulf_payroll.eosb_uae(10000, j, _lwd(j, 10), rules)[0] == round(daily * (105 + 150), 2)
    j = date(1990, 1, 1)
    assert gulf_payroll.eosb_uae(10000, j, _lwd(j, 30), rules)[0] == 240000     # at most 2 years' basic


def test_end_of_service_saudi():
    j = date(2015, 1, 1)
    assert gulf_payroll.eosb_ksa(10000, j, _lwd(j, 7), "termination", {})[0] == 45000
    assert gulf_payroll.eosb_ksa(10000, j, _lwd(j, 7), "resignation", {})[0] == 30000
    assert gulf_payroll.eosb_ksa(10000, j, _lwd(j, 1.5), "resignation", {})[0] == 0
    assert gulf_payroll.eosb_ksa(10000, j, _lwd(j, 3), "termination", {})[0] == 15000
    assert gulf_payroll.eosb_ksa(10000, j, _lwd(j, 3), "resignation", {})[0] == 5000          # one third
    assert gulf_payroll.eosb_ksa(10000, j, _lwd(j, 12), "resignation", {})[0] == 95000


def test_air_ticket_accrues_from_the_last_one(db):
    entity(db)
    emp = person(db)
    allow(db, emp, "air_ticket", 2400)
    assert gulf_payroll.air_ticket_accrued(db, emp.id, date(2026, 10, 31))[0] == 2000      # 10 months
    db.add(AirTicketPayout(employee_id=emp.id, date=date(2026, 7, 1), amount=1200))
    db.commit()
    assert gulf_payroll.air_ticket_accrued(db, emp.id, date(2026, 10, 31))[0] == 800       # Jul..Oct


def test_annual_leave_by_country(db):
    entity(db, "ksa")
    new = person(db, name="New", join_date=datetime(2024, 3, 1))
    old = person(db, name="Old", join_date=datetime(2015, 3, 1))
    assert entitled_days(db, new.id, "earned", 2026) == 21
    assert entitled_days(db, old.id, "earned", 2026) == 30
    from app.models.leave import LEAVE_DEFAULTS
    assert entitled_days(db, new.id, "sick", 2026) == LEAVE_DEFAULTS["sick"]


def test_full_and_final_in_the_uae(db):
    from app.routers.compliance import SettlementIn, _settlement
    entity(db)
    emp = person(db, salary=10000, join_date=datetime(2020, 11, 1))
    allow(db, emp, "air_ticket", 2400, start=date(2026, 1, 1))
    items, warnings, currency = _settlement(db, emp, SettlementIn(employee_id=emp.id, last_working_day=date(2026, 10, 31),
                                                                 reason="resignation"))
    by = {i["code"]: i for i in items}
    assert currency == "AED" and "gratuity" not in by
    years = ((date(2026, 10, 31) - date(2020, 11, 1)).days + 1) / 365
    assert by["eosb"]["amount"] == round(10000 * 12 / 365 * (21 * 5 + 30 * (years - 5)), 2)
    assert by["air_ticket"]["amount"] == 2000
    assert by["leave_encashment"]["amount"] == round(25 * 10000 / 30, 2)        # 304 of 365 days of 30


# ── the WPS file and the nationals dashboard ────────────────────────────────

def test_wps_sif(db):
    ent = entity(db, wps_employer_id="1234567890123", wps_bank_routing_code="123456789")
    emp = person(db)
    allow(db, emp, "housing", 3000)
    month(db, emp)
    db.add(EmployeeStatutory(employee_id=emp.id, wps_person_id="12345678901234", iban="AE070331234567890123456",
                             bank_routing_code="987654321", payment_mode="bank"))
    no_ids = person(db, name="Nobody")
    month(db, no_ids)
    db.commit()
    for e in (emp, no_ids):
        pay(db, e).status = "final"                   # the files use final payroll only
    db.commit()
    rows = statutory_files.month_rows(db, 2026, 10, india_only=False, entity_id=ent.id)
    name, text, missing = sif_text(ent, rows, 2026, 10, datetime(2026, 11, 2, 9, 30))
    lines = text.strip().split("\n")
    assert name == "1234567890123261102093000.SIF"
    assert lines[0] == "EDR,12345678901234,987654321,AE070331234567890123456,2026-10-01,2026-10-31,31,12000.00,0.00,0"
    assert lines[-1].startswith("SCR,1234567890123,123456789,2026-11-02,0930,102026,1,12000.00,AED,")
    assert [m["name"] for m in missing] == ["Nobody"]


def test_nationals_dashboard(db):
    entity(db)
    person(db, name="Ahmed", nationality="AE", skill_grade="skilled")
    for n in ("Ravi", "Jose", "Ali"):
        person(db, name=n, nationality="IN", skill_grade="skilled")
    person(db, name="Helper", nationality="IN", skill_grade="unskilled")      # not a skilled role: not counted
    row = org_router.nationals(db=db, _=None)[0]
    assert (row["staff"], row["nationals"], row["percent"], row["target"], row["ok"]) == (4, 1, 25.0, 10.0, True)
