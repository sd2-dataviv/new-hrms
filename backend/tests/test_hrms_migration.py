"""Roadmap 28 P, part 5: moving from another HRMS: an export with its own column names (Keka, greytHR, Zoho People,
RazorpayX Payroll) maps to ours; the year so far from the old payroll (checked, not over a payslip here, updated on a
re-upload), counted in the TDS projection, the 80C / PT figures and Form 130.

    pytest tests/test_hrms_migration.py -v
"""
import io
from datetime import date

import pytest
from openpyxl import Workbook

from app.models.department import Department
from app.models.compliance import EmployeeStatutory
from app.models.payroll import PayrollRecord, YtdFigure
from app.services import bulk_import, income_tax
from test_punches import db, make_employee  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit


def xlsx(headers, rows):
    wb = Workbook()
    ws = wb.active
    ws.append(headers)
    for r in rows:
        ws.append(r)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def test_a_greythr_style_export_maps_itself(db):
    db.add(Department(name="Production", is_active=True))      # 37 B3
    data = xlsx(["Employee No", "Employee Name", "Work Email", "Mobile Number", "Date of Joining", "Job Title",
                 "Department Name", "PAN Number", "UAN Number", "Bank Account Number", "IFSC Code"],
                [["GT-101", "Asha Rao", "asha@example.com", "9800000001", "2025-06-01", "Welder", "Production",
                  "ABCPR1234K", "100200300400", "50100012345678", "HDFC0000123"]])
    rows = bulk_import.read_rows("employees", "greythr.xlsx", data)
    assert rows[0][1]["employee_code"] == "GT-101" and rows[0][1]["name"] == "Asha Rao"
    assert rows[0][1]["pan"] == "ABCPR1234K" and rows[0][1]["bank_ifsc"] == "HDFC0000123"
    plan = bulk_import.check(db, "employees", rows)
    assert not plan.errors, plan.errors
    bulk_import.apply(db, plan, None)
    db.commit()
    e = db.query(__import__("app.models.employee", fromlist=["Employee"]).Employee).filter_by(employee_code="GT-101").one()
    st = db.query(EmployeeStatutory).filter_by(employee_id=e.id).one()
    assert e.designation == "Welder" and e.join_date.date() == date(2025, 6, 1) and st.bank_account == "50100012345678"


def test_keka_style_names_and_ours_win():
    data = xlsx(["Employee Number", "Display Name", "Reporting Manager Employee Number", "Location", "Employee Code"],
                [["K-9", "Ravi", "K-1", "Pune", "OURS-9"]])
    row = bulk_import.read_rows("employees", "keka.xlsx", data)[0][1]
    assert row["employee_code"] == "OURS-9"                                   # our own column name wins
    assert row["manager_code"] == "K-1" and row["site"] == "Pune" and row["name"] == "Ravi"


def ytd_file(rows):
    return xlsx(["Employee code", "Month", "Gross", "Basic + DA", "HRA", "PF (employee)", "ESI (employee)",
                 "Professional tax", "TDS"], rows)


def test_year_so_far_checked_and_counted(db):
    e = make_employee(db, "Ravi")
    e.employee_code, e.monthly_salary = "E1", 120_000
    db.add(PayrollRecord(employee_id=e.id, year=2026, month=7, basic_salary=60000, gross_salary=120000,
                         net_salary=100000, tds=9000, status="final"))
    db.commit()
    rows = bulk_import.read_rows("ytd", "old.xlsx", ytd_file([
        ["E1", "2026-04", 120000, 60000, 24000, 1800, 0, 200, 8000],
        ["E1", "2026-05", 120000, 60000, 24000, 1800, 0, 200, 8000],
        ["E1", "2026-06", 120000, 60000, 24000, 1800, 0, 200, 8000],
        ["E1", "2026-07", 120000, 60000, 24000, 1800, 0, 200, 8000],       # has a payslip here: refused
        ["E9", "2026-04", 1000, 0, 0, 0, 0, 0, 0],                         # no such person
        ["E1", "2026-13", 1000, 0, 0, 0, 0, 0, 0],
    ]))
    plan = bulk_import.check(db, "ytd", rows)
    bad = {(err["row"], err["column"]) for err in plan.errors}
    assert (5, "month") in bad and (6, "employee_code") in bad and (7, "month") in bad
    assert len(plan.items) == 3
    bulk_import.apply(db, plan, None)
    db.commit()
    assert db.query(YtdFigure).filter_by(employee_id=e.id).count() == 3
    again = bulk_import.check(db, "ytd", bulk_import.read_rows("ytd", "old.xlsx", ytd_file([
        ["E1", "2026-04", 125000, 60000, 24000, 1800, 0, 200, 8500]])))
    assert again.items[0][1] == "update"                                      # a re-upload updates the month
    bulk_import.apply(db, again, None)
    db.commit()
    tds, how = income_tax.monthly_tds(db, e, 2026, 8, 120_000)
    assert how["tds_so_far"] == 8500 + 8000 + 8000 + 9000                     # the old payroll's months + July here
    assert how["annual_gross"] == 125000 + 120000 * 3 + 120000 * 8
    from app.services import tax_declarations
    ann = tax_declarations.annual(db, e, 2026, 8, {"gross": 120000, "basic": 60000, "hra": 24000, "pf": 1800, "pt": 200})
    assert ann["pt"] >= 200 * 3 + 200 and ann["pf"] >= 1800 * 3
    from app.services import tds_certificates
    fig = tds_certificates.our_figures(db, 2026)[e.id]
    assert fig["tds"] == 8500 + 8000 + 8000 + 9000 and fig["quarters"][1] == 24500 and fig["from_old_payroll"]
