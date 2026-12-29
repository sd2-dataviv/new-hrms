"""§79 (Phase 13) Jamaica: the F&F under the ETRP Act, the retirement age by gender, the Jamaican exit letters
(labour notice to the Ministry, retirement statement, P45, NIS contribution letter). Criteria 9-12 and 18.

    pytest tests/test_jamaica_exits.py -v
"""
from datetime import date, datetime, time, timedelta

import pytest
from starlette.exceptions import HTTPException

from app.models.attendance import AttendanceLog
from app.models.candidate import Candidate
from app.models.compliance import EmployeeStatutory, FinalSettlement
from app.models.exit import ExitCase
from app.models.payroll import PayrollRecord
from app.models.recruit import JobTemplate
from app.routers import compliance as compliance_routes
from app.routers import documents
from app.services import exit_extras, exits, india_compliance, salary_structure
from test_offboarding_69 import client, quiet, team  # noqa: F401  (quiet: autouse fixture)
from test_punches import db, make_employee, office  # noqa: F401  (fixtures)
from test_sop_leftovers_p11_exits import company, files, letter  # noqa: F401  (files: autouse fixture)

pytestmark = pytest.mark.unit
TODAY = date.today()
LWD = TODAY - timedelta(days=1)
MONTHLY = 346666.67                          # a normal week's wage of 80,000.00 (x 12 / 52)


def jamaica(db, emp, **rules):
    ent = company(db, emp, pack="jamaica", country="JM", currency="JMD")
    ent.registration = {"trn": "123456789", "nis_employer": "E765432"}
    ent.rules = rules
    db.commit()
    return ent


def jm_team(db, years=12.3, **rules):
    t = team(db)
    t.ravi.monthly_salary = MONTHLY
    t.ravi.designation, t.ravi.department = "Line Supervisor", "Bottling"
    t.ravi.join_date = datetime.combine(LWD - timedelta(days=int(years * 365.25)), time())
    db.add(EmployeeStatutory(employee_id=t.ravi.id, trn="987654321", nis_number="A123456"))
    db.commit()
    t.ent = jamaica(db, t.ravi, **rules)
    return t


def by_code(items):
    return {i["code"]: i for i in items}


def fnf(db, emp, **kw):
    p = compliance_routes.SettlementIn(employee_id=emp.id, last_working_day=kw.pop("lwd", LWD), **kw)
    return compliance_routes._settlement(db, emp, p)


# ─────────────────────────────────────────────────────────────── criterion 9 and 10: the F&F

def test_redundancy_after_12_years_pays_the_schedule_and_notice_by_service(db):
    t = jm_team(db)
    api = client(db, {"u": t.hr}, compliance_routes.router)
    r = api.post("/api/compliance/settlements", json={"employee_id": t.ravi.id, "last_working_day": LWD.isoformat(),
                                                      "reason": "redundancy"})
    assert r.status_code == 201, r.text
    body = r.json()
    items = by_code(body["items"])
    assert items["redundancy"]["amount"] == (10 * 2 + 2 * 3) * 80000.0
    assert "10 year(s) x 2 weeks + 2 year(s) x 3 weeks = 26 weeks x 80,000.00 a week" in items["redundancy"]["detail"]
    assert "monthly pay 346,666.67 x 12 / 52" in items["redundancy"]["detail"]
    assert items["notice_pay"]["amount"] == 6 * 80000.0                     # the 10-15 year row: 6 weeks
    assert "6 weeks' notice for 12.3 years' service" in items["notice_pay"]["detail"]
    assert not {"gratuity", "eosb"} & set(items)
    assert not any("not built" in w for w in body["warnings"]) and body["currency"] == "JMD"
    s = db.get(FinalSettlement, body["id"])
    assert next(i for i in s.items if i["code"] == "redundancy")["amount"] == 2080000.0


def test_notice_pay_hr_gives_wins_and_less_than_the_law_is_flagged(db):
    t = jm_team(db)
    items, warnings, _ = fnf(db, t.ravi, reason="redundancy", notice_pay_days=14)
    assert by_code(items)["notice_pay"]["amount"] == 2 * 80000.0
    assert any("6 weeks (42 days)" in w for w in warnings)
    items, warnings, _ = fnf(db, t.ravi, reason="redundancy", notice_pay_days=0)     # notice served
    assert "notice_pay" not in by_code(items) and not any("ETRP" in w for w in warnings)
    items, _, _ = fnf(db, t.ravi, reason="resignation", notice_shortfall_days=7)
    assert by_code(items)["notice"]["amount"] == -80000.0                   # a week's wage over its 7 days


def test_under_104_weeks_there_is_no_redundancy_pay_and_it_says_why(db):
    t = jm_team(db, years=1.5)
    items, warnings, _ = fnf(db, t.ravi, reason="redundancy")
    line = by_code(items)["redundancy"]
    assert line["amount"] == 0.0 and "less than the 104 weeks needed" in line["detail"]
    assert by_code(items)["notice_pay"]["amount"] == 2 * 80000.0            # under 5 years: 2 weeks
    assert not any("not built" in w for w in warnings)


def test_a_misconduct_dismissal_gets_no_redundancy_pay(db):
    t = jm_team(db)
    items, warnings, _ = fnf(db, t.ravi, reason="termination", notes="Dismissed for misconduct")
    codes = by_code(items)
    assert "redundancy" not in codes and "notice_pay" not in codes
    assert not any("redundancy" in w.lower() or "not built" in w for w in warnings)


def test_vacation_pay_is_a_day_per_22_days_worked_at_the_month_over_21_67(db):
    t = jm_team(db, years=0.3)
    join = t.ravi.join_date.date()
    d = join
    while d <= LWD:
        if d.weekday() < 5:
            db.add(AttendanceLog(employee_id=t.ravi.id, date=d, login_time=datetime.combine(d, time(9)),
                                 logout_time=datetime.combine(d, time(18))))
        d += timedelta(days=1)
    db.commit()
    start = max(join, date(LWD.year, 1, 1))
    worked, _ = india_compliance.days_worked(db, t.ravi, start, LWD)
    days = india_compliance.full_days(worked / 22)
    leave = india_compliance.leave_due(db, t.ravi, LWD, india_compliance.rules_of(t.ent))
    assert worked > 0 and leave["days"] == days and "days worked / 22" in leave["detail"]
    assert leave["amount"] == round(days * salary_structure.wages_monthly(db, t.ravi) / 21.67, 2)


# ─────────────────────────────────────────────────────────────── notice and retirement settings

def test_a_jamaican_resignation_gives_two_weeks_notice(db):
    t = jm_team(db)
    assert exits.NOTICE_DEFAULTS["JM"] == 14 and exits.notice_for(db, t.ravi) == 14
    assert exits.save_settings(db, {"notice_days": {"JM": 21}})["notice_days"]["JM"] == 21
    assert exits.notice_for(db, t.ravi) == 21


def test_hr_starting_a_jamaican_redundancy_gets_the_laws_notice_pay_unless_they_say(db):
    t = jm_team(db)
    c = exits.start_by_hr(db, t.hr, t.ravi, "redundancy", "Line closed", TODAY + timedelta(days=30),
                          notice_pay_days=None)
    assert c.notice_pay_days == 42
    other = make_employee(db, "Other", manager=t.boss)
    other.join_date = t.ravi.join_date
    db.commit()
    c2 = exits.start_by_hr(db, t.hr, other, "termination", "Misconduct", TODAY + timedelta(days=5),
                           notice_pay_days=None)
    assert c2.notice_pay_days == 0
    third = make_employee(db, "Third", manager=t.boss)
    r = client(db, {"u": t.hr}).post("/api/exits", json={"employee_id": third.id, "kind": "redundancy",
                                                         "last_day": (TODAY + timedelta(days=20)).isoformat(),
                                                         "notice_pay_days": 10})
    assert r.status_code == 201, r.text
    assert db.get(ExitCase, r.json()["id"]).notice_pay_days == 10 and r.json()["jamaica"] is True


def test_retirement_age_can_differ_by_gender_per_company(db):
    t = jm_team(db)
    ent = t.ent
    t.ravi.gender = "male"
    db.commit()
    assert exits.retirement_age_for(db, t.ravi) == exits.RETIREMENT_AGE
    api = client(db, {"u": t.hr})
    r = api.put("/api/exits/settings", json={"retirement_ages": {str(ent.id): 62},
                                             "retirement_ages_by_gender": {str(ent.id): {"male": 65, "female": 60}}})
    assert r.status_code == 200, r.text
    assert r.json()["retirement_ages_by_gender"] == {str(ent.id): {"male": 65, "female": 60}}
    assert exits.retirement_age_for(db, t.ravi) == 65
    t.ravi.gender = "Female"
    db.commit()
    assert exits.retirement_age_for(db, t.ravi) == 60
    t.ravi.gender = None
    db.commit()
    assert exits.retirement_age_for(db, t.ravi) == 62                       # no gender: the company's age
    exits.save_settings(db, {"retirement_ages_by_gender": {str(ent.id): {"female": None}}})
    assert exits.settings_of(db)["retirement_ages_by_gender"] == {str(ent.id): {"male": 65}}
    exits.save_settings(db, {"retirement_ages_by_gender": {str(ent.id): None}})
    assert exits.settings_of(db)["retirement_ages_by_gender"] == {}
    for bad in ({"99999": {"male": 65}}, {str(ent.id): {"other": 65}}, {str(ent.id): {"male": 30}},
                {str(ent.id): {"female": 81}}, {str(ent.id): {"male": True}}, {str(ent.id): 65}):
        with pytest.raises(HTTPException) as e:
            exits.save_settings(db, {"retirement_ages_by_gender": bad})
        assert e.value.status_code == 422
    r = api.put("/api/exits/settings", json={"retirement_ages_by_gender": {str(ent.id): {"male": 30}}})
    assert r.status_code == 422


# ─────────────────────────────────────────────────────────────── criterion 11: the labour notice

def test_the_jamaican_labour_notice_goes_to_the_ministry_with_the_working_and_the_job(db):
    t = jm_team(db)
    db.add(JobTemplate(name="Line Supervisor JD", designation="line supervisor", entity_id=t.ent.id,
                       description="<p>Runs the bottling line &amp; its crew of twelve.</p> Plans shifts and checks quality."))
    db.add(Candidate(name="Ravi", phone="8760000000", location_id=office(db).id, designation="Line Supervisor",
                     joining_date=t.ravi.join_date.date(), employee_id=t.ravi.id))      # hired, no application kept
    db.commit()
    c = exits.start_by_hr(db, t.hr, t.ravi, "redundancy", "Line closed", LWD, notice_pay_days=None)
    assert exit_extras.carries_pay(db, c, "labour_notice")
    r = client(db, {"u": t.hr}).post(f"/api/exits/{c.id}/letters/labour_notice")
    assert r.status_code == 200, r.text
    doc = letter(db, c.id, "labour_notice")
    h = doc.html_content
    assert doc.status == "draft" and "NOTICE OF REDUNDANCY" in h
    assert "The Permanent Secretary<br>Ministry of Labour and Social Security<br>Kingston" in h
    assert "Labour Commissioner" not in h
    assert "JMD 80,000.00" in h and "26 weeks" in h and "JMD 2,080,000.00" in h and "12 years" in h
    assert "6 weeks" in h and "42 days" in h
    assert "Runs the bottling line &amp; its crew of twelve. Plans shifts and checks quality." in h
    assert "123-456-789" in h and "E765432" in h and "A123456" in h


def test_without_a_job_description_the_notice_names_the_designation_and_department(db):
    t = jm_team(db)
    assert exit_extras.job_synopsis(db, t.ravi) == \
        "Line Supervisor in the Bottling department (no written job description on file)"
    db.add(JobTemplate(name="Other company's JD", designation="Line Supervisor", entity_id=t.ent.id + 1,
                       description="Not ours"))
    db.commit()
    assert "no written job description" in exit_extras.job_synopsis(db, t.ravi)
    db.add(JobTemplate(name="Group JD", designation="Line Supervisor", entity_id=None, description="word " * 400))
    db.commit()
    s = exit_extras.job_synopsis(db, t.ravi)
    assert s.endswith(" …") and len(s) <= exit_extras.SYNOPSIS_CHARS + 2


def test_an_indian_labour_notice_is_unchanged(db):
    t = team(db)
    company(db, t.ravi)
    c = exits.start_by_hr(db, t.hr, t.ravi, "redundancy", "Line closed", TODAY + timedelta(days=30),
                          notice_pay_days=30)
    assert not exit_extras.carries_pay(db, c, "labour_notice")
    assert client(db, {"u": t.hr}).post(f"/api/exits/{c.id}/letters/labour_notice").status_code == 200
    h = letter(db, c.id, "labour_notice").html_content
    assert "NOTICE OF RETRENCHMENT" in h and "The Labour Officer / Labour Commissioner" in h
    assert "Permanent Secretary" not in h and "30 days" in h


# ─────────────────────────────────────────────────────────────── criterion 12: the P45

def payslip(db, emp, year, month, gross, *, status="final", currency="JMD", run_kind="regular", pension=0.0):
    nis = round(gross * 0.03, 2)
    statutory = gross - nis - pension
    items = [{"code": "nis", "label": "NIS", "employee": nis, "employer": nis, "wage": gross},
             {"code": "nht", "label": "NHT", "employee": round(gross * 0.02, 2), "employer": round(gross * 0.03, 2),
              "wage": gross},
             {"code": "edtax", "label": "Education Tax", "employee": round(statutory * 0.0225, 2),
              "employer": round(statutory * 0.035, 2), "wage": statutory},
             {"code": "paye", "label": "PAYE income tax", "employee": 1000.0, "employer": 0.0, "wage": statutory}]
    if pension:
        items.insert(0, {"code": "pension", "label": "Staff Pension", "employee": pension, "employer": pension,
                         "wage": gross})
    db.add(PayrollRecord(employee_id=emp.id, year=year, month=month, gross_salary=gross, net_salary=gross * 0.8,
                         status=status, currency=currency, run_kind=run_kind, social_items=items))


def test_a_jamaican_leaver_gets_the_p45_with_the_years_pay_and_deductions(db):
    t = jm_team(db)
    for m in range(1, LWD.month + 1):
        payslip(db, t.ravi, LWD.year, m, 300000.0, pension=15000.0)
    payslip(db, t.ravi, LWD.year, 1, 50000.0, run_kind="offcycle")          # a bonus run counts
    payslip(db, t.ravi, LWD.year, 1, 999999.0, status="draft")              # not final: left out
    payslip(db, t.ravi, LWD.year, 1, 777777.0, currency="INR")              # another employer's: left out
    payslip(db, t.ravi, LWD.year - 1, 12, 888888.0)                         # last year: left out
    db.commit()
    c = exits.start_by_hr(db, t.hr, t.ravi, "end_of_contract", None, LWD)
    api = client(db, {"u": t.hr})
    view = api.get(f"/api/exits/{c.id}").json()
    assert view["jamaica"] is True and view["india"] is False
    r = api.post(f"/api/exits/{c.id}/letters/leaving_tax")                  # India's statement is not offered
    assert r.status_code == 409 and r.json()["code"] == "not_india"
    r = api.post(f"/api/exits/{c.id}/letters/p45")
    assert r.status_code == 200, r.text
    doc = letter(db, c.id, "p45")
    h = doc.html_content
    n = LWD.month
    gross = 300000.0 * n + 50000.0
    assert doc.document_type == "p45" and doc.status == "published"
    assert "P45 &mdash; EMPLOYER'S CERTIFICATE OF PAY AND TAX DEDUCTED ON LEAVING" in h
    assert f"{gross:,.2f}" in h and f"{15000.0 * n:,.2f}" in h                 # gross and approved pension
    assert f"{300000.0 * 0.03 * n + 1500.0:,.2f}" in h                       # NIS
    assert f"{1000.0 * (n + 1):,.2f}" in h                                   # PAYE
    statutory = (300000.0 - 9000.0 - 15000.0) * n + (50000.0 - 1500.0)
    assert f"{statutory:,.2f}" in h
    assert "999,999.00" not in h and "777,777.00" not in h and "888,888.00" not in h
    assert f"01 January {LWD.year} to {LWD:%d %B %Y}" in h
    assert "123-456-789" in h and "987-654-321" in h and "A123456" in h and "E765432" in h
    assert "TAJ e-Services" in h and "Two copies" in h
    assert {"p45", "nis_contribution_letter"} <= documents.PAY_DOC_TYPES
    assert exit_extras.EXIT_LETTERS["p45"] == "p45" and "p45" in exit_extras.LETTER_TYPES


def test_the_p45_says_when_the_last_month_is_not_final_and_is_for_jamaica_only(db):
    t = jm_team(db)
    c = exits.start_by_hr(db, t.hr, t.ravi, "end_of_contract", None, LWD)
    api = client(db, {"u": t.hr})
    assert api.post(f"/api/exits/{c.id}/letters/p45").status_code == 200
    h = letter(db, c.id, "p45").html_content
    assert f"The payslip for {LWD:%B %Y} is not final yet" in h and "No final payslip" in h
    other = make_employee(db, "Indira", manager=t.boss)
    company(db, other)                                                      # back to India for everyone
    c2 = exits.start_by_hr(db, t.hr, other, "end_of_contract", None, LWD)
    r = api.post(f"/api/exits/{c2.id}/letters/p45")
    assert r.status_code == 409 and r.json()["code"] == "not_jamaica"
    assert api.post(f"/api/exits/{c2.id}/letters/nis_contributions").json()["code"] == "letter_not_for_kind"


# ─────────────────────────────────────────────────────────────── retirement: the statement and the NIS letter

def test_a_jamaican_retiree_gets_nis_and_pension_wording_and_a_nis_contribution_letter(db):
    t = jm_team(db, years=20, pension_name="Acme Staff Pension Plan", pension_employee_percent=5.0)
    payslip(db, t.ravi, LWD.year - 1, 11, 300000.0)
    payslip(db, t.ravi, LWD.year - 1, 12, 300000.0)
    payslip(db, t.ravi, LWD.year, 1, 320000.0)
    db.commit()
    c = exits.start_by_hr(db, t.hr, t.ravi, "retirement", None, LWD)
    made = exits.make_settlement(db, c, t.hr, "Clearance done on paper")
    assert not any("not built" in w for w in made["warnings"])
    assert not {"gratuity", "eosb", "redundancy"} & set(by_code(made["items"]))
    api = client(db, {"u": t.hr})
    assert api.post(f"/api/exits/{c.id}/letters/retirement").status_code == 200
    h = letter(db, c.id, "retirement").html_content
    assert "NIS number A123456" in h and "NIS retirement pension at 65" in h and "Acme Staff Pension Plan" in h
    assert "UAN" not in h and "EPFO" not in h and "gratuity" not in h.lower() and "end-of-service" not in h
    r = api.post(f"/api/exits/{c.id}/letters/nis_contributions")
    assert r.status_code == 200, r.text
    doc = letter(db, c.id, "nis_contributions")
    h = doc.html_content
    assert doc.document_type == "nis_contribution_letter" and doc.status == "published"
    assert "The National Insurance Scheme" in h and "A123456" in h and "E765432" in h
    assert f"<td>{LWD.year - 1}</td>" in h and "18,000.00" in h and "36,000.00" in h       # 2 months x 9,000
    assert "9,600.00" in h and "19,200.00" in h                                           # 3 % of 320,000
    assert "27,600.00" in h and "55,200.00" in h                                          # the totals
    assert "were paid before the company's payroll was kept in this system" in h


# ─────────────────────────────────────────────────────────────── criterion 18: India and the Gulf unchanged

def test_an_indian_fnf_is_unchanged(db):
    t = team(db)
    company(db, t.ravi)
    items, warnings, _ = fnf(db, t.ravi, reason="redundancy", notice_pay_days=30)
    codes = by_code(items)
    assert codes["notice_pay"]["amount"] == 26000.0 and codes["notice_pay"]["detail"] == "30 day(s) × 866.67"
    basic = salary_structure.wages_monthly(db, t.ravi, LWD)
    assert codes["redundancy"]["amount"] == india_compliance.retrenchment(basic, t.ravi.join_date.date(), LWD)[0]
    assert "gratuity" in codes
    items, _, _ = fnf(db, t.ravi, reason="redundancy")                    # no notice pay given: none
    assert "notice_pay" not in by_code(items)
    items, _, _ = fnf(db, t.ravi, reason="resignation", notice_shortfall_days=3)
    assert by_code(items)["notice"]["amount"] == -round(26000 / 30 * 3, 2)
    c = exits.start_by_hr(db, t.hr, t.ravi, "redundancy", None, TODAY + timedelta(days=30), notice_pay_days=None)
    assert c.notice_pay_days == 0


def test_a_gulf_fnf_is_unchanged_and_other_countries_still_warn(db):
    t = team(db)
    ent = company(db, t.ravi, pack="uae", country="AE", currency="AED")
    items, warnings, currency = fnf(db, t.ravi, reason="end_of_contract")
    assert "eosb" in by_code(items) and currency == "AED"
    assert not any("not built" in w for w in warnings)
    items, warnings, _ = fnf(db, t.ravi, reason="redundancy")
    assert "redundancy" not in by_code(items) and "notice_pay" not in by_code(items)
    assert any("end-of-service benefit covers it" in w for w in warnings)
    ent.payroll_pack, ent.country, ent.currency = "other", "GB", "GBP"
    db.commit()
    _, warnings, _ = fnf(db, t.ravi, reason="resignation")
    assert any("rules are not built" in w for w in warnings)
