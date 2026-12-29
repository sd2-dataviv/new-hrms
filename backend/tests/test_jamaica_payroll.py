"""§79 (Phase 13): the Jamaica country pack's core: the entity, the payroll lines (NIS, NHT, Education Tax, PAYE,
HEART, pension), the minimum wage, leave, holidays, TRN / NIS masking, the join link, bank batches and the breach clock.

    pytest tests/test_jamaica_payroll.py -v
"""
from datetime import date, datetime, time
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest
from fastapi import HTTPException
from pydantic import ValidationError

from app.models.attendance import AttendanceLog
from app.models.holiday import Holiday
from app.models.location import Location
from app.models.org import JAMAICA_RULES, LegalEntity
from app.models.privacy import DataBreach
from app.routers import holidays as holidays_router
from app.routers import org as org_router
from app.routers.compliance import StatutoryIn
from app.services import (field_security, jamaica_payroll, leave_presets, location_service, payouts, payroll_service,
                          preboarding, privacy)
from app.services.leave_policy import entitled_days
from test_punches import db, make_employee  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit
MAY = [date(2027, 5, d) for d in range(1, 32)]
WORKDAYS = [d for d in MAY if d.weekday() != 6]          # the test shift: Sunday off


@pytest.fixture(autouse=True)
def june(monkeypatch):
    now = datetime(2027, 6, 10, 12, tzinfo=ZoneInfo("America/Jamaica"))
    monkeypatch.setattr(location_service, "utc_now", lambda: now.astimezone(ZoneInfo("UTC")))


def entity(db, country="JM", **rules):
    pack = {"JM": ("JMD", "jamaica", "America/Jamaica"), "IN": ("INR", "india", "Asia/Kolkata")}[country]
    e = LegalEntity(name=f"ABC {country}", country=country, currency=pack[0], timezone=pack[2], weekend_days=[5, 6],
                    payroll_pack=pack[1], registration={}, is_default=True, rules=rules)
    db.add(e)
    db.flush()
    db.query(Location).filter_by(name="Head Office").one().entity_id = e.id
    db.commit()
    return e


def person(db, salary=300000.0, **kw):
    e = make_employee(db, kw.pop("name", "Marcia"))
    e.monthly_salary = salary
    e.join_date = kw.pop("join_date", date(2015, 1, 5))
    for k, v in kw.items():
        setattr(e, k, v)
    db.commit()
    return e


def month(db, emp):
    for d in WORKDAYS:
        db.add(AttendanceLog(employee_id=emp.id, date=d, login_time=datetime.combine(d, time(10)),
                             logout_time=datetime.combine(d, time(19)), overtime_minutes=0))
    db.commit()


def pay(db, emp):
    return payroll_service.compute_payroll(db, emp.id, 5, 2027)


def lines(r):
    return {i["code"]: i for i in r.social_items or []}


# ── the entity ──────────────────────────────────────────────────────────────

def test_jamaica_is_a_country_with_its_rules():
    assert org_router.COUNTRIES["JM"] == {"name": "Jamaica", "currency": "JMD", "timezone": "America/Jamaica",
                                          "weekend": [5, 6], "pack": "jamaica"}
    org_router.EntityIn(name="ABC Jamaica", country="jm", currency="JMD", registration={"trn": "123-456-789"})
    with pytest.raises(ValidationError, match="TRN: 9 digits"):
        org_router.EntityIn(name="ABC Jamaica", country="JM", registration={"trn": "12345"})
    ok = org_router.EntityUpdate(rules={"paye_threshold_schedule": [{"from": "2028-04-01", "yearly": 2100000}],
                                        "pension_name": "Sagicor Pension", "pension_from": "confirmation",
                                        "nis_employee_percent": 3.5})
    assert ok.rules["paye_threshold_schedule"] == [{"from": "2028-04-01", "yearly": 2100000.0}]
    for bad in ({"paye_threshold_schedule": [{"from": "soon", "yearly": 1}]}, {"pension_from": "later"},
                {"notice_tiers": [{"under_years": None, "weeks": 2}, {"under_years": 5, "weeks": 4}]},
                {"nht_employee_percent": 120}):
        with pytest.raises(ValidationError):
            org_router.EntityUpdate(rules=bad)


# ── payroll lines ───────────────────────────────────────────────────────────

def test_a_month_of_jamaican_pay(db):                                    # criterion 2
    entity(db)
    emp = person(db)
    month(db, emp)
    r = pay(db, emp)
    assert r.currency == "JMD" and r.hra == 0 and r.gross_salary == 300000 and r.tds == r.employee_pf == 0
    by = lines(r)
    assert (by["nis"]["employee"], by["nis"]["employer"]) == (9000, 9000)
    assert (by["nht"]["employee"], by["nht"]["employer"]) == (6000, 9000)
    assert by["edtax"]["wage"] == 291000 and by["edtax"]["employee"] == 6547.5 and by["edtax"]["employer"] == 10185
    threshold = round(2003496 / 12, 2)                                   # in force from 1 Apr 2027
    assert by["paye"]["threshold"] == threshold
    assert by["paye"]["employee"] == round((291000 - 2003496 / 12) * 0.25, 2)
    assert by["heart"]["employer"] == 9000 and by["heart"]["employee"] == 0
    assert r.social_employee == round(9000 + 6000 + 6547.5 + by["paye"]["employee"], 2)
    assert r.net_salary == round(300000 - r.social_employee, 2)
    assert {i["code"] for i in r.employer_items} == {"nis", "nht", "edtax", "heart"}
    assert not any("rules not built" in w for w in r.warnings)
    assert any("TRN and NIS number not entered" in w for w in r.warnings)


def test_nis_stops_at_the_months_share_of_the_ceiling(db):              # criterion 3
    entity(db)
    emp = person(db, salary=600000)
    month(db, emp)
    by = lines(pay(db, emp))
    assert by["nis"]["wage"] == round(5000000 / 12, 2) and by["nis"]["employee"] == round(5000000 / 12 * 0.03, 2)
    assert by["nht"]["wage"] == 600000                                    # NHT and Education Tax carry on
    higher_from = 6000000 / 12                                            # above it: 30 %
    si = 600000 - by["nis"]["employee"]
    assert by["paye"]["employee"] == round((higher_from - 2003496 / 12) * 0.25 + (si - higher_from) * 0.30, 2)


def test_the_pension_plan_lowers_statutory_income(db):                  # criterion 4
    entity(db, pension_name="Sagicor Pension", pension_employee_percent=5.0, pension_employer_percent=5.0,
           pension_from="confirmation")
    emp = person(db)
    month(db, emp)
    by = lines(pay(db, emp))
    assert by["pension"]["label"] == "Sagicor Pension" and by["pension"]["employee"] == 15000
    assert by["paye"]["wage"] == 300000 - 9000 - 15000 and by["edtax"]["wage"] == 276000
    emp.employment_status = "probation"                                   # not confirmed: no plan yet
    db.commit()
    assert "pension" not in lines(pay(db, emp))


def test_each_month_uses_the_threshold_in_force():                       # criterion 5
    march = jamaica_payroll.statutory(JAMAICA_RULES, 300000, date(2027, 3, 31))[2]
    april = jamaica_payroll.statutory(JAMAICA_RULES, 300000, date(2027, 4, 30))[2]
    pm, pa = (next(i for i in x if i["code"] == "paye") for x in (march, april))
    assert pm["threshold"] == round(1902360 / 12, 2) and pa["threshold"] == round(2003496 / 12, 2)
    assert pm["employee"] > pa["employee"]
    assert jamaica_payroll.statutory(JAMAICA_RULES, 0, date(2027, 4, 30)) == (0.0, 0.0, [])


def test_pay_below_the_minimum_wage_is_flagged(db):                     # criterion 6
    entity(db)
    emp = person(db, salary=70000)
    month(db, emp)
    r = pay(db, emp)
    assert r.min_wage == round(17000 * 52 / 12, 2) and r.below_min_wage
    assert any("below Jamaica's minimum wage" in w for w in r.warnings)
    check = jamaica_payroll.minimum_wage_check(JAMAICA_RULES, "hourly", 420, None, date(2026, 6, 30))
    assert check.amount == 400 and not check.below                       # J$16,000 / 40 h before 1 Jul 2026
    assert jamaica_payroll.minimum_wage_check(JAMAICA_RULES, "hourly", 420, None, date(2026, 7, 31)).below


def test_an_indian_payslip_is_unchanged(db):                            # criterion 18
    entity(db, country="IN")
    emp = person(db, salary=30000)
    month(db, emp)
    r = pay(db, emp)
    assert r.hra == 12000 and r.employee_pf > 0 and not r.social_items and not r.social_employee


# ── holidays and leave ──────────────────────────────────────────────────────

def test_the_public_holidays_load_once(db):                             # criterion 7
    entity(db)
    admin = make_employee(db, "Admin", role="admin")
    loc = db.query(Location).filter_by(name="Head Office").one()
    body = holidays_router.LoadCountryIn(year=2027, location_id=loc.id)
    first = holidays_router.load_country(body, None, db, admin)
    assert first["added"] == 10 and first["skipped"] == 0
    names = {h.name for h in db.query(Holiday)}
    assert {"Ash Wednesday", "Emancipation Day (observed)", "Boxing Day (observed)", "National Heroes Day"} <= names
    assert db.query(Holiday).filter_by(date=date(2027, 8, 2)).one().location_id == loc.id
    again = holidays_router.load_country(body, None, db, admin)
    assert again["added"] == 0 and again["skipped"] == 10


def test_holidays_only_for_a_jamaican_site(db):
    entity(db, country="IN")
    admin = make_employee(db, "Admin", role="admin")
    loc = db.query(Location).filter_by(name="Head Office").one()
    with pytest.raises(HTTPException) as e:
        holidays_router.load_country(holidays_router.LoadCountryIn(year=2027, location_id=loc.id), None, db, admin)
    assert e.value.status_code == 409


def test_the_holiday_dates():
    days = dict((n, d) for d, n in jamaica_payroll.holidays(2026))
    assert days["Ash Wednesday"] == date(2026, 2, 18) and days["Good Friday"] == date(2026, 4, 3)
    assert days["Labour Day (observed)"] == date(2026, 5, 25) and days["National Heroes Day"] == date(2026, 10, 19)
    assert dict((n, d) for d, n in jamaica_payroll.holidays(2027, sunday_to_monday=False))["Boxing Day"] == date(2027, 12, 26)


def test_vacation_and_sick_days_follow_the_entity(db):                  # criterion 8
    entity(db, annual_leave_days_after_10y=15.0)
    newer = person(db, name="Andre", join_date=date(2020, 1, 6))
    older = person(db, name="Beverley", join_date=date(2015, 1, 5))
    assert entitled_days(db, newer.id, "sick", 2027) == 10
    assert entitled_days(db, newer.id, "earned", 2027) == 10
    assert entitled_days(db, older.id, "earned", 2027) == 15             # 10 years by 1 Jan 2027
    preset = leave_presets.BY_KEY["maternity_jm"]
    assert preset["country"] == "JM" and preset["rules"]["days"] == 84
    assert preset["rules"]["pay_tiers"] == [{"days": 56, "share": 1}] and preset["rules"]["pay"] == "unpaid"


# ── exits arithmetic (the F&F itself: test_jamaica_exits.py) ──────────────────

def test_notice_and_redundancy_by_service():
    assert jamaica_payroll.notice_weeks(JAMAICA_RULES, 0.05) == 0          # under 4 weeks
    assert [jamaica_payroll.notice_weeks(JAMAICA_RULES, y) for y in (1, 6, 12, 17, 25)] == [2, 4, 6, 8, 12]
    amount, detail = jamaica_payroll.redundancy(JAMAICA_RULES, 80000, date(2014, 1, 1), date(2025, 12, 31))
    assert amount == (10 * 2 + 2 * 3) * 80000 and "26 weeks" in detail
    assert jamaica_payroll.redundancy(JAMAICA_RULES, 80000, date(2024, 6, 1), date(2025, 12, 31))[0] == 0


# ── IDs, the join link, bank batches, breaches ──────────────────────────────

def test_trn_and_nis_are_checked_and_masked():                           # criterion 16
    s = StatutoryIn(trn="123-456-789", nis_number="a 123456")
    assert (s.trn, s.nis_number) == ("123456789", "A123456")
    with pytest.raises(ValidationError, match="TRN: 9 digits"):
        StatutoryIn(trn="1234")
    viewer = SimpleNamespace(id=1, role="admin")
    masked = field_security.mask_ids(viewer, 2, {"trn": "123456789", "nis_number": "A123456"})
    assert masked["trn"].endswith("6789") and "123456789" not in masked.values() and masked["nis_number"] != "A123456"
    assert {"trn", "nis_number"} <= field_security.ID_FIELDS


def test_the_join_link_asks_a_jamaican_hire_for_trn_and_nis(db, monkeypatch):
    monkeypatch.setattr(preboarding, "country_of", lambda db_, c: "JM")
    c = SimpleNamespace(joining_date=date(2027, 6, 1))
    assert preboarding.region("JM") == "JM"
    ids = preboarding.check_section(db, c, "ids", {"trn": "123 456 789", "nis_number": ""})
    assert ids == {"trn": "123456789", "nis_number": None}
    bank = preboarding.check_section(db, c, "bank", {"holder": "Marcia Brown", "account_number": "354-123456",
                                                     "account_number_again": "354123456", "bank_name": "NCB",
                                                     "branch_code": "077|035"})
    assert bank["account_number"] == "354123456" and bank["branch_code"] == "077035"
    with pytest.raises(HTTPException) as e:
        preboarding.check_section(db, c, "ids", {"trn": "12"})
    assert e.value.status_code == 422


def test_a_jamaican_company_pays_by_bank_file(db):
    ent = entity(db)
    hr = make_employee(db, "Payroll", role="admin")
    out = payouts.save_account(db, hr, ent.id, {"account_number": "354000111", "ifsc": "077 035",
                                                "bank_name": "NCB"})
    assert out is not None and payouts.account_for(db, ent.id).ifsc == "077035"
    with pytest.raises(HTTPException):
        payouts.save_account(db, hr, ent.id, {"provider": "razorpayx", "rzp_key_id": "k", "rzp_key_secret": "s",
                                              "rzp_account_number": "1"})
    assert payouts.default_limits("JMD") == (5_000_000.0, 500_000_000.0)
    from app.services import bank_files
    assert {"jm_ncb", "jm_jn", "jm_scotia", "jm_ach"} <= {p["preset"] for p in bank_files.PRESETS}


def test_a_breach_at_a_jamaican_company_is_due_in_72_hours(db):         # criterion 17
    entity(db)
    emp = person(db)
    found = datetime.utcnow().replace(microsecond=0)
    b = DataBreach(found_at=found, title="Laptop lost", description="A laptop with payslips", people_ids=[emp.id],
                   people_count=1)
    db.add(b)
    db.commit()
    v = privacy.breach_view(b, db)
    assert v["regulator"] == "Information Commissioner (Jamaica)"
    assert v["report_due_at"].startswith((found + privacy.timedelta(hours=72)).date().isoformat())
    assert v["report_overdue"] is False
    b.found_at = datetime.utcnow() - privacy.timedelta(hours=73)
    db.commit()
    assert privacy.breach_view(b, db)["report_overdue"] is True
