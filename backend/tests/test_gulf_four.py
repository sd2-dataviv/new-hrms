"""Phase 6 D: Qatar, Kuwait, Oman and Bahrain.

Each country's pack, 3-decimal currencies (KWD, OMR, BHD), social insurance as a
table (nationals, everyone, expats by years of service), end-of-service by tiers
(the Kuwaiti 26-day month, the cap, resignation shares; none for nationals; paid
by the insurer in Bahrain), annual leave, the midday ban, and the files.

    pytest tests/test_gulf_four.py -v
"""
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from app.models.compliance import EmployeeStatutory
from app.models.location import Location
from app.models.org import COUNTRIES, RULES_BY_PACK, LegalEntity
from app.routers import org as org_router
from app.services.gulf_bank_files import oman_sif_text, qatar_sif_text
from app.services import gulf_payroll, india_compliance, location_service, statutory_files
from app.services.leave_policy import entitled_days
from test_gulf_payroll import WORKDAYS, allow, month, pay, person
from test_punches import db, make_employee  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit
PACKS = {"qatar": ("QA", "QAR"), "kuwait": ("KW", "KWD"), "oman": ("OM", "OMR"), "bahrain": ("BH", "BHD")}


@pytest.fixture(autouse=True)
def november(monkeypatch):
    now = datetime(2026, 11, 10, 12, tzinfo=ZoneInfo("Asia/Qatar"))
    monkeypatch.setattr(location_service, "utc_now", lambda: now.astimezone(ZoneInfo("UTC")))


def entity(db, pack="qatar", **rules):
    country, cur = PACKS[pack]
    e = LegalEntity(name=f"ABC {country}", country=country, currency=cur, timezone="Asia/Qatar", weekend_days=[6],
                    payroll_pack=pack, registration={}, is_default=True, rules=rules)
    db.add(e)
    db.flush()
    db.query(Location).filter_by(name="Head Office").one().entity_id = e.id
    db.commit()
    return e


def _lwd(join, years):
    return join + timedelta(days=round(365 * years) - 1)


def test_each_country_has_its_pack():
    for pack, (country, cur) in PACKS.items():
        assert COUNTRIES[country]["pack"] == pack and COUNTRIES[country]["currency"] == cur
        r = RULES_BY_PACK[pack]
        assert r["eosb_formula"] == "tiers" and r["social_insurance"] == "table" and r["si_items"]
    assert RULES_BY_PACK["qatar"]["midday_ban"]["start"] == "10:00"
    assert gulf_payroll.money_dp("KWD") == gulf_payroll.money_dp("OMR") == gulf_payroll.money_dp("BHD") == 3
    assert gulf_payroll.money_dp("QAR") == gulf_payroll.money_dp("AED") == 2


def test_kuwaiti_dinars_are_paid_to_the_fils(db):
    entity(db, "kuwait")
    emp = person(db, salary=650.125)
    allow(db, emp, "housing", 100.333)
    month(db, emp, skip=WORKDAYS[:3])                         # 3 days absent: paid by day
    r = pay(db, emp)
    assert r.currency == "KWD" and r.hra == 0 and not r.employee_pf
    assert r.basic_salary == round(650.125 / 31 * 28, 3)
    assert r.allowances_total == round(100.333 * 28 / 31, 3)
    assert r.allowances_total == 90.623 != round(r.allowances_total, 2)   # really 3 decimals, not cents


def test_social_insurance_table_by_nationality_and_service(db):
    ent = entity(db, "qatar")
    qatari = person(db, salary=20000, name="Hamad", nationality="QA")
    expat = person(db, salary=20000, name="Ravi", nationality="IN")
    for e in (qatari, expat):
        allow(db, e, "housing", 5000)
        month(db, e)
    r = pay(db, qatari)
    assert (r.social_employee, r.social_employer) == (1750, 3500)            # 7 % / 14 % of 25,000
    assert r.net_salary == round(r.gross_salary - 1750, 2)
    assert not pay(db, expat).social_employer
    # Bahrain: everyone has injury + unemployment; expats the end-of-service share by years
    rules = RULES_BY_PACK["bahrain"]
    bahraini = make_employee(db, "Ali")
    bahraini.nationality = "BH"
    ravi = make_employee(db, "Ravi B")
    ravi.nationality = "IN"
    emp_share, er_share, items = gulf_payroll.social_insurance(bahraini, rules, 900, 100, country="BH", years=1, dp=3)
    assert {i["label"] for i in items} == {"SIO pension", "SIO occupational injury", "SIO unemployment"}
    assert (emp_share, er_share) == (80.0, 180.0)                            # 8 % / 18 % of 1,000 (2026)
    _, er_new, items = gulf_payroll.social_insurance(ravi, rules, 900, 100, country="BH", years=1, dp=3)
    assert er_new == 30 + 10 + 42 and "SIO end-of-service (first 3 years)" in {i["label"] for i in items}
    _, er_old, _ = gulf_payroll.social_insurance(ravi, rules, 900, 100, country="BH", years=4, dp=3)
    assert er_old == 30 + 10 + 84
    _, er_cap, _ = gulf_payroll.social_insurance(ravi, rules, 9000, 0, country="BH", years=1, dp=3)
    assert er_cap == round(4000 * 0.082, 3)                                  # capped at BHD 4,000
    assert ent.country == "QA"


def test_end_of_service_by_tiers():
    j = date(2015, 1, 1)
    qa, kw, om, bh = (RULES_BY_PACK[p] for p in ("qatar", "kuwait", "oman", "bahrain"))
    # Qatar: 21 days' basic a year (a day = basic / 30), after a year; not for Qataris
    assert gulf_payroll.eosb_tiers(9000, j, _lwd(j, 5), "termination", qa)[0] == 31500
    assert gulf_payroll.eosb_tiers(9000, j, _lwd(j, 0.5), "termination", qa)[0] == 0
    assert gulf_payroll.eosb_tiers(9000, j, _lwd(j, 5), "termination", qa, national=True)[0] == 0
    # Kuwait: 15 days a year for 5 years, then 26 (a month); a day = wage / 26; at most 18 months
    assert gulf_payroll.eosb_tiers(1000, j, _lwd(j, 7), "termination", kw, dp=3)[0] == round(1000 / 26 * 127, 3)
    assert gulf_payroll.eosb_tiers(1000, j, _lwd(j, 4), "resignation", kw, dp=3)[0] == round(1000 / 26 * 60 * 0.5, 3)
    assert gulf_payroll.eosb_tiers(1000, j, _lwd(j, 2), "resignation", kw, dp=3)[0] == 0
    assert gulf_payroll.eosb_tiers(1000, j, _lwd(j, 12), "resignation", kw, dp=3)[0] == round(1000 / 26 * 257, 3)
    big, why = gulf_payroll.eosb_tiers(1000, date(1990, 1, 1), _lwd(date(1990, 1, 1), 30), "termination", kw, dp=3)
    assert big == 18000 and "capped at 18 months" in why
    # Oman: a month's basic a year
    assert gulf_payroll.eosb_tiers(600, j, _lwd(j, 3), "termination", om, dp=3)[0] == 1800
    # Bahrain: the insurer pays it
    amount, why = gulf_payroll.eosb_tiers(800, j, _lwd(j, 6), "termination", bh, dp=3)
    assert amount == 0 and "social insurer" in why
    assert gulf_payroll.eosb_tiers(800, j, _lwd(j, 6), "termination", {**bh, "eosb_via_insurance": False},
                                   dp=3)[0] == round(800 / 30 * (15 * 3 + 30 * 3), 3)


def test_full_and_final_in_kuwait(db):
    from app.routers.compliance import SettlementIn, _settlement
    entity(db, "kuwait")
    emp = person(db, salary=800, join_date=datetime(2019, 11, 1), nationality="EG")
    allow(db, emp, "housing", 150, start=date(2019, 11, 1))
    items, warnings, currency = _settlement(db, emp, SettlementIn(employee_id=emp.id, last_working_day=date(2026, 10, 31),
                                                                 reason="termination"))
    by = {i["code"]: i for i in items}
    assert currency == "KWD" and "gratuity" not in by
    years = ((date(2026, 10, 31) - date(2019, 11, 1)).days + 1) / 365
    assert by["eosb"]["amount"] == round(950 / 26 * (15 * 5 + 26 * (years - 5)), 3)    # basic + housing
    assert not any("not built yet" in w for w in warnings)


def test_annual_leave_and_the_midday_ban(db):
    entity(db, "qatar")
    new = person(db, name="New", join_date=datetime(2024, 3, 1))
    old = person(db, name="Old", join_date=datetime(2015, 3, 1))
    assert entitled_days(db, new.id, "earned", 2026) == 21
    assert entitled_days(db, old.id, "earned", 2026) == 28
    qa = RULES_BY_PACK["qatar"]
    s, e = gulf_payroll.ban_window(qa, date(2026, 6, 5))
    assert (s.time().isoformat(), e.time().isoformat()) == ("10:00:00", "15:30:00")
    assert gulf_payroll.ban_window(RULES_BY_PACK["uae"], date(2026, 6, 5)) is None      # UAE starts 15 June
    assert gulf_payroll.ramadan_minutes(540, qa) == 180                                   # 6 h days


def test_payroll_no_longer_says_not_built(db):
    for pack in PACKS:
        assert india_compliance.rules_of(LegalEntity(payroll_pack=pack, rules={}))["eosb_formula"] == "tiers"
    entity(db, "oman")
    emp = person(db, salary=400, nationality="OM")
    allow(db, emp, "housing", 100)
    month(db, emp)
    r = pay(db, emp)
    assert not any("not built yet" in w for w in r.warnings)
    assert (r.social_employee, r.social_employer) == (40, 72.5)          # 8 % / 14.5 % of OMR 500 (RD 52/2023)


def test_qatar_and_oman_wps_files(db):
    ent = entity(db, "qatar", wps_payer_id="12345", wps_payer_bank="QNB", wps_payer_iban="QA58DOHB00001234567890ABCDEFG")
    emp = person(db, salary=6000)
    month(db, emp)
    db.add(EmployeeStatutory(employee_id=emp.id, wps_person_id="28435600001", iban="QA30QNBA000000000123456789012",
                             bank_routing_code="QNB", payment_mode="bank"))
    nobody = person(db, name="Nobody")
    month(db, nobody)
    db.commit()
    for e in (emp, nobody):
        pay(db, e).status = "final"
    db.commit()
    rows = statutory_files.month_rows(db, 2026, 10, india_only=False, entity_id=ent.id)
    name, text, missing = qatar_sif_text(ent, rows, 2026, 10, datetime(2026, 11, 2, 9, 30))
    lines = text.strip().split("\n")
    assert name == "SIF_12345_QNB_20261102_0930.csv"
    assert lines[1].startswith("12345,20261102,0930,12345,,QNB,QA58DOHB00001234567890ABCDEFG,202610,6000.00,1,")
    assert lines[3].startswith("000001,28435600001,,Omar,QNB,QA30QNBA000000000123456789012,M,31,6000.00,6000.00,")
    assert [m["name"] for m in missing] == ["Nobody"]
    # Oman: 3 decimals, the civil id type for Omanis
    ent.payroll_pack, ent.country, ent.currency = "oman", "OM", "OMR"
    ent.rules = {"wps_payer_id": "1234567", "wps_payer_bank": "BMUS", "wps_payer_iban": "OM810180000001299123456"}
    emp.nationality = "OM"
    db.commit()
    name, text, _ = oman_sif_text(ent, rows, 2026, 10, datetime(2026, 11, 2, 9, 30))
    lines = text.strip().split("\n")
    assert name == "SIF_1234567_BMUS_20261102_001.csv"
    assert lines[1].startswith("1234567,1234567,BMUS,OM810180000001299123456,2026,10,")
    assert lines[3].startswith("C,28435600001,")


def test_the_new_rules_are_checked():
    ok = org_router.EntityFields(rules={"eosb_tiers": [{"years": 3, "days": 15}, {"years": None, "days": 30}],
                                        "eosb_resignation": [{"under_years": 5, "share": 0.5}],
                                        "si_items": [{"label": "X", "applies": "nationals", "employee_percent": 5}]})
    assert ok.rules["si_items"][0]["employer_percent"] == 0
    for bad in ({"eosb_tiers": [{"years": 3, "days": 15}]}, {"eosb_tiers": [{"years": 5, "days": 15},
                                                                           {"years": 3, "days": 20},
                                                                           {"years": None, "days": 30}]},
                {"eosb_resignation": [{"under_years": 3, "share": 2}]},
                {"si_items": [{"label": "X", "applies": "everyone"}]},
                {"si_items": [{"label": "X", "applies": "all", "employee_percent": 120}]},
                {"wps_payer_iban": "12-34"}, {"eosb_formula": "magic"}):
        with pytest.raises(ValueError):
            org_router.EntityFields(rules=bad)
