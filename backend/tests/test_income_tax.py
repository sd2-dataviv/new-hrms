"""Phase 14 E-0: income tax on salary by financial year and regime, and annualised TDS.

    pytest tests/test_income_tax.py -v
"""
import pytest

from app.models.payroll import PayrollRecord
from app.services import income_tax as it
from test_punches import db, make_employee  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit


def rules(db, fy="2025-26", regime="new"):
    return it.rules_for(db, fy, regime)


def test_the_new_regime_with_the_87a_rebate_and_marginal_relief(db):
    r = rules(db)
    assert it.annual_tax(1_200_000, r) == 0                      # up to ₹12 L taxable: no tax
    assert it.annual_tax(1_210_000, r) == round(10_000 * 1.04, 2)  # just above: never more than the ₹10,000 above
    assert it.annual_tax(1_925_000, r) == round((20_000 + 40_000 + 60_000 + 65_000) * 1.04, 2)
    r60 = it.annual_tax(6_000_000, r)                             # surcharge 10 % above ₹50 L
    base = 20_000 + 40_000 + 60_000 + 80_000 + 100_000 + (6_000_000 - 2_400_000) * 0.30
    assert r60 == round(base * 1.10 * 1.04, 2)


def test_the_old_regime_and_an_older_year(db):
    assert it.annual_tax(500_000, rules(db, regime="old")) == 0    # 87A up to ₹5 L
    assert it.annual_tax(750_000, rules(db, regime="old")) == round((12_500 + 50_000) * 1.04, 2)
    assert it.annual_tax(700_000, rules(db, "2024-25")) == 0       # FY 2024-25: 87A up to ₹7 L
    assert rules(db, "2026-27")["to_confirm"] is True              # carried forward: an advisor confirms
    it.save_year(db, "2026-27", {"new": it.NEW_2025})
    assert rules(db, "2026-27")["to_confirm"] is False
    assert it.fy_of(2027, 3) == "2026-27" and it.fy_of(2026, 4) == "2026-27"


def test_someone_on_50000_a_month_pays_no_tds(db):
    ravi = make_employee(db, "Ravi")
    tds, info = it.monthly_tds(db, ravi, 2026, 4, 50_000, 50_000)
    assert tds == 0 and info["taxable"] == 600_000 - 75_000 and info["months_left"] == 12


def test_tds_is_annualised_with_what_was_paid_this_year(db):
    asha = make_employee(db, "Asha")
    base = dict(active_hours=0, expected_hours=0, basic_salary=0, hra=0, overtime_pay=0, bonus=0, employee_pf=0,
                employer_pf=0, esi=0, deductions=0, tax=0, leave_deduction=0, lop_days=0, net_salary=0, status="final")
    for m in (4, 5, 6, 7, 8, 9):                                  # Apr-Sep 2026: ₹2 L a month, ₹10,000 TDS each
        db.add(PayrollRecord(employee_id=asha.id, year=2026, month=m, gross_salary=200_000, tds=10_000, **base))
    db.add(PayrollRecord(employee_id=asha.id, year=2026, month=3, gross_salary=999_999, tds=99_999, **base))  # last FY
    db.commit()
    tds, info = it.monthly_tds(db, asha, 2026, 10, 200_000, 200_000)
    assert info["annual_gross"] == 2_400_000 and info["tds_so_far"] == 60_000 and info["months_left"] == 6
    tax = it.annual_tax(2_400_000 - 75_000, it.rules_for(db, "2026-27"))
    assert tds == round((tax - 60_000) / 6, 2)
