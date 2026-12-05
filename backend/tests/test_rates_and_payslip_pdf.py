"""Phase 9: the 2026 statutory figures (public sources, Nov 2026) and the Hindi /
Arabic payslip PDF.

  - EPF on the basic up to the Rs 25,000 wage ceiling (or the whole basic, if chosen)
  - GPSSA: from AED 20,000 the employer pays the government's 2.5 % too
  - Oman SPF and Bahrain SIO 2026 shares; Qatar's QAR 100,000 cap
  - the PDF: Noto fonts embedded, HarfBuzz shaping (a Devanagari conjunct is one glyph,
    Arabic letters take their joined forms), Latin falls back to Vera

    pytest tests/test_rates_and_payslip_pdf.py -v
"""
from datetime import datetime
from types import SimpleNamespace as N

import pytest

from app.models.org import RULES_BY_PACK
from app.services import gulf_payroll, payslip_pdf
from test_gulf_payroll import allow, entity as gulf_entity, month, pay, person
from test_punches import db, make_employee  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit


def test_pf_stops_at_the_wage_ceiling(db):
    from app.models.location import Location
    from app.models.org import LegalEntity
    ent = LegalEntity(name="ABC IN", country="IN", currency="INR", timezone="Asia/Kolkata", weekend_days=[6],
                      payroll_pack="india", registration={}, is_default=True, rules={})
    db.add(ent)
    db.flush()
    db.query(Location).filter_by(name="Head Office").one().entity_id = ent.id
    db.commit()
    big = person(db, salary=40000, name="Big")
    small = person(db, salary=20000, name="Small")
    for e in (big, small):
        month(db, e)
    r = pay(db, big)
    assert r.employee_pf == r.employer_pf == round(25000 * 0.12, 2)        # capped at Rs 25,000
    assert pay(db, small).employee_pf == round(20000 * 0.12, 2)
    ent.rules = {"pf_on_full_basic": True}                                  # the company's choice
    db.commit()
    assert pay(db, big).employee_pf == round(40000 * 0.12, 2)


def test_gpssa_employer_pays_the_government_share_from_20000(db):
    gulf_entity(db)
    low = person(db, salary=12000, name="Ahmed", nationality="AE")
    high = person(db, salary=25000, name="Saeed", nationality="AE")
    for e in (low, high):
        month(db, e)
    assert (pay(db, low).social_employee, pay(db, low).social_employer) == (1320, 1500)        # 11 / 12.5 %
    r = pay(db, high)
    assert (r.social_employee, r.social_employer) == (2750, 3750)          # 11 / 15 % of 25,000


def test_the_2026_gulf_figures():
    om = {i["label"]: i for i in RULES_BY_PACK["oman"]["si_items"]}
    nat = sum(i["employer_percent"] for i in om.values())
    assert (om["SPF old age, disability and death"]["employee_percent"], nat) == (7.5, 14.5)
    assert om["SPF work injury"]["applies"] == "nationals" and om["SPF maternity"]["applies"] == "all"
    bh = RULES_BY_PACK["bahrain"]
    bahraini = sum(i["employer_percent"] for i in bh["si_items"] if i["applies"] in ("nationals", "all"))
    assert bahraini == 18.0 and bh["midday_ban"]["from"] == "06-15"
    assert RULES_BY_PACK["qatar"]["si_items"][0]["cap"] == 100000.0
    ksa = RULES_BY_PACK["ksa"]
    old = N(join_date=datetime(2020, 1, 1))
    new = N(join_date=datetime(2025, 1, 10))
    from datetime import date
    assert gulf_payroll.gosi_annuity_percent(old, ksa, date(2026, 10, 31)) == (9.0, 9.0)
    assert gulf_payroll.gosi_annuity_percent(new, ksa, date(2025, 6, 30)) == (9.0, 9.0)
    assert gulf_payroll.gosi_annuity_percent(new, ksa, date(2026, 10, 31)) == (10.0, 10.0)
    assert gulf_payroll.gosi_annuity_percent(new, ksa, date(2029, 1, 31)) == (11.0, 11.0)


def _slip(**kw):
    base = dict(currency="INR", month=10, year=2026, is_contractor=False, paid_days=26, days_in_month=31,
                basic_salary=18000.0, allowance_items=None, hra=7200.0, overtime_pay=1500.0, overtime_hours=10,
                production_pay=0, pay_basis="monthly", bonus=0, employee_pf=2160.0, esi=0, tds=0,
                professional_tax=200.0, lwf_employee=25.0, social_items=None, deductions=0, loan_recovery=0,
                deduction_items=None, gross_salary=26700.0, net_salary=24315.0, late_days=0, lop_days=0)
    return N(**{**base, **kw})


EMP = N(name="Ravi Kumar", employee_code="E1023", id=7, designation="Operator", department="Production")
ENT = N(legal_name="ABC Industries", name="ABC", currency="INR")


@pytest.mark.parametrize("lang,font", [("hi", b"NotoSansDevanagari"), ("ar", b"NotoNaskhArabic"), ("en", b"Vera")])
def test_payslip_pdf_in_each_language(lang, font):
    pdf = payslip_pdf.render(_slip(), EMP, ENT, lang)
    assert pdf[:5] == b"%PDF-" and font in pdf and len(pdf) > 3000
    if lang != "en":
        assert b"Vera" in pdf                                               # Latin (names, codes) falls back


def test_text_is_shaped_by_harfbuzz():
    """The shaping the PDF relies on: क्ष is one conjunct glyph; Arabic letters take joined forms."""
    import os

    import uharfbuzz as hb

    def glyphs(font_file, text, script, direction):
        blob = hb.Blob.from_file_path(os.path.join(payslip_pdf.FONT_DIR, font_file))
        font = hb.Font(hb.Face(blob))
        buf = hb.Buffer()
        buf.add_str(text)
        buf.guess_segment_properties()
        buf.script, buf.direction = script, direction
        hb.shape(font, buf, {})
        return [g.codepoint for g in buf.glyph_infos]
    assert len(glyphs("NotoSansDevanagari-Regular.ttf", "क्ष", "Deva", "ltr")) == 1
    isolated = [glyphs("NotoNaskhArabic-Regular.ttf", c, "Arab", "rtl")[0] for c in "راتب"]
    joined = glyphs("NotoNaskhArabic-Regular.ttf", "راتب", "Arab", "rtl")
    assert sorted(joined) != sorted(isolated)                               # contextual (joined) forms
