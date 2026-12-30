"""§83: a Jamaican company that starts payroll in the HRMS part-way through the year imports each month its old
payroll paid (Bulk Import, Year So Far (Jamaica)); the P45, the P24, the S02, the pension notice and the NIS letter
count those months, the S01 of those months stays empty, and India's import works as before.

    pytest tests/test_jamaica_year_so_far.py -v
"""
from datetime import date
from types import SimpleNamespace

import pytest

import app.models.pay_inputs  # noqa: F401
import app.models.salary  # noqa: F401
from app.models.payroll import PayrollRecord, YtdFigure
from app.services import bulk_import, exit_details, exit_extras
from app.services import jamaica_returns as svc
from test_jamaica_returns import jamaica, person
from test_punches import db, make_employee  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit
YEAR = 2026
OLD = {"gross": 300000, "nis_employee": 9000, "nis_employer": 9000, "nht_employee": 6000, "nht_employer": 9000,
       "edtax_employee": 6000, "edtax_employer": 9500, "paye": 30000, "heart": 9000, "pension_employee": 15000,
       "pension_employer": 22500}


def hrms_payslip(db, emp, month, gross=320000.0):
    """A final HRMS payslip with the Jamaican lines (as jamaica_payroll.statutory writes them)."""
    items = [{"code": "pension", "label": "Pension", "employee": 16000.0, "employer": 24000.0, "wage": gross},
             {"code": "nis", "label": "NIS", "employee": 9600.0, "employer": 9600.0, "wage": gross},
             {"code": "nht", "label": "NHT", "employee": 6400.0, "employer": 9600.0, "wage": gross},
             {"code": "edtax", "label": "Education Tax", "employee": 6500.0, "employer": 10000.0, "wage": 294400.0},
             {"code": "paye", "label": "PAYE income tax", "employee": 32000.0, "employer": 0.0, "wage": 294400.0},
             {"code": "heart", "label": "HEART/NSTA Trust", "employee": 0.0, "employer": 9600.0, "wage": gross}]
    db.add(PayrollRecord(employee_id=emp.id, year=YEAR, month=month, gross_salary=gross, net_salary=gross * 0.8,
                         status="final", currency="JMD", run_kind="regular", social_items=items))
    db.commit()


def imported(db, rows, kind="ytd_jm"):
    plan = bulk_import.check(db, kind, [(i + 4, r) for i, r in enumerate(rows)])
    out = bulk_import.apply(db, plan, None) if plan.items else None
    db.commit()
    return plan, out


def mid_year(db):
    """Old payroll January to March, the HRMS from April to June."""
    ent, site = jamaica(db, pension_name="Island Staff Pension", heart_min_monthly_payroll=0)
    emp = person(db, "Marcia Brown", 320000, site, trn="123456789", nis="A123456")
    emp.employee_code = "JM001"
    db.commit()
    plan, out = imported(db, [{"employee_code": "JM001", "month": f"{YEAR}-{m:02d}", **OLD} for m in (1, 2, 3)])
    assert not plan.errors and out["created"] == 3
    for m in (4, 5, 6):
        hrms_payslip(db, emp, m)
    return ent, emp


def test_the_s02_and_the_p24_count_the_old_payrolls_months(db):
    ent, emp = mid_year(db)
    row = next(x for x in svc.s02(db, ent, YEAR)["rows"] if x["employee_id"] == emp.id)
    assert row["gross"] == 3 * 300000 + 3 * 320000
    assert row["nis_employee"] == 3 * 9000 + 3 * 9600 and row["nis_employer"] == 3 * 9000 + 3 * 9600
    assert row["paye"] == 3 * 30000 + 3 * 32000 and row["heart"] == 3 * 9000 + 3 * 9600
    assert row["pension_employee"] == 3 * 15000 + 3 * 16000
    assert row["statutory_income"] == 3 * (300000 - 9000 - 15000) + 3 * 294400      # blank: gross less NIS, pension
    got, months = svc.p24_for(db, ent, emp, YEAR)
    assert months == [1, 2, 3, 4, 5, 6] and got["gross"] == row["gross"]
    html, _ = svc.p24_pdf(ent, emp, got, months, YEAR)
    assert f"01 January {YEAR}" in html and "1,860,000.00" in html


def test_the_s01_of_an_old_payroll_month_stays_empty(db):
    ent, emp = mid_year(db)
    assert svc.s01(db, ent, YEAR, 2)["rows"] == []                                 # the old system filed it
    april = svc.s01(db, ent, YEAR, 4)["rows"]
    assert len(april) == 1 and april[0]["gross"] == 320000 and april[0]["paye"] == 32000


def test_the_p45_lists_the_old_months_marked_with_the_years_totals(db):
    ent, emp = mid_year(db)
    p = exit_extras._p45(db, SimpleNamespace(employee=emp, last_day=date(YEAR, 6, 30)), ent)
    assert [m["month"] for m in p["months"]] == ["January (earlier payroll)", "February (earlier payroll)",
                                                 "March (earlier payroll)", "April", "May", "June"]
    assert p["totals"]["gross"] == "1,860,000.00" and p["totals"]["paye"] == "186,000.00"
    assert p["months"][0]["nis_employee"] == "9,000.00" and p["last_month_open"] == "" and p["earlier"] is True


def test_the_pension_notice_and_the_nis_letter_count_the_old_months(db):
    ent, emp = mid_year(db)
    case = SimpleNamespace(employee=emp, last_day=date(YEAR, 6, 30))
    c = exit_details._contributions(db, case, ent)
    assert c["employee"] == "93,000.00" and c["employer"] == "139,500.00"            # 3 x 15,000 + 3 x 16,000 ...
    nis = exit_extras._nis_years(db, case, ent)
    assert nis["rows"][0]["months"] == 6 and nis["employee"] == "55,800.00"           # 3 x 9,000 + 3 x 9,600


def test_an_hrms_payslip_of_the_same_month_counts_instead(db):
    ent, emp = mid_year(db)
    f = db.query(YtdFigure).filter_by(employee_id=emp.id, month=3).one()
    db.add(PayrollRecord(employee_id=emp.id, year=YEAR, month=3, gross_salary=1.0, net_salary=1.0, status="final",
                         currency="JMD", run_kind="regular", social_items=[]))
    db.commit()
    row = next(x for x in svc.s02(db, ent, YEAR)["rows"] if x["employee_id"] == emp.id)
    assert row["gross"] == 2 * 300000 + 1 + 3 * 320000 and f.id


def test_the_import_checks_its_rows_and_updates_a_month(db):
    ent, emp = mid_year(db)
    india = make_employee(db, "Ravi")
    india.employee_code = "IN001"
    db.commit()
    plan, _ = imported(db, [
        {"employee_code": "IN001", "month": f"{YEAR}-01", **OLD},                   # not at a Jamaican company
        {"employee_code": "JM001", "month": f"{YEAR}-04", **OLD},                   # an HRMS payslip already
        {"employee_code": "JM001", "month": f"{YEAR}-02", **{**OLD, "paye": -1}},   # negative
        {"employee_code": "JM001", "month": f"{YEAR}-02", **{**OLD, "gross": 0}},   # no gross
        {"employee_code": "JM001", "month": f"{YEAR + 1}-01", **OLD},               # not paid yet
    ])
    why = {e["row"]: e["message"] for e in plan.errors}
    assert "not at a Jamaican company" in why[4] and "has a payslip in this HRMS" in why[5]
    assert "0 or more" in why[6] and "Gross: more than 0" in why[7] and "not a later one" in why[8]
    plan, out = imported(db, [{"employee_code": "JM001", "month": f"{YEAR}-01", **{**OLD, "paye": 31000}}])
    assert out == {"created": 0, "updated": 1, "credentials": []}
    f = db.query(YtdFigure).filter_by(employee_id=emp.id, month=1).one()
    assert next(i for i in f.social_items if i["code"] == "paye")["employee"] == 31000


def test_indias_import_works_as_before_and_points_a_jamaican_person_to_their_tab(db):
    ent, emp = mid_year(db)
    india = make_employee(db, "Ravi")
    india.employee_code = "IN001"
    db.commit()
    row = {"month": f"{YEAR}-04", "gross": 30000, "basic": 15000, "hra": 6000, "pf": 1800, "esi": 0, "pt": 200, "tds": 500}
    plan, out = imported(db, [{"employee_code": "IN001", **row}, {"employee_code": "JM001", **row}], kind="ytd")
    assert out["created"] == 1 and "use The year so far, Jamaica" in plan.errors[0]["message"]
    f = db.query(YtdFigure).filter_by(employee_id=india.id).one()
    assert (f.gross, f.hra, f.tds, f.social_items) == (30000, 6000, 500, None)
    assert bulk_import.KINDS["ytd"]["columns"][2]["key"] == "gross" and "ytd_jm" in bulk_import.KINDS
