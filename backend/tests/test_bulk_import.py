"""Phase 8 A: bulk registration and opening data.

Reading the template (xlsx and csv), the row checks (by row and column), creating
and updating employees (no email -> an internal id, a temporary password that
must be changed, managers from the same file, departments, shifts, statutory
IDs), opening leave / loan / allowance balances, the face-photo ZIP, the login
by employee code, and 2,000 rows at once.

    pytest tests/test_bulk_import.py -v
"""
import csv
import io
import time
import zipfile
from datetime import date

import pytest
from openpyxl import load_workbook

from app.core.security import verify_password
from app.models.department import Department
from app.models.compliance import EmployeeAllowance, EmployeeLoan, EmployeeStatutory
from app.models.employee import NO_EMAIL_DOMAIN, Employee
from app.models.leave import LeaveBalance
from app.models.shift import ShiftAssignment
from app.schemas.auth import LoginRequest
from app.services import bulk_import
from test_punches import db, make_employee  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit


def as_csv(kind, rows):
    keys = [c["key"] for c in bulk_import.KINDS[kind]["columns"]]
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(keys)
    for r in rows:
        w.writerow([r.get(k, "") for k in keys])
    return buf.getvalue().encode()


def run(db, kind, rows, admin_id=None):
    plan = bulk_import.check(db, kind, bulk_import.read_rows(kind, "f.csv", as_csv(kind, rows)))
    return plan


def apply(db, plan):
    out = bulk_import.apply(db, plan, None)
    db.commit()
    return out


def test_the_template_reads_back_with_no_rows():
    for kind in bulk_import.KINDS:
        data = bulk_import.template(kind)
        wb = load_workbook(io.BytesIO(data))
        assert wb.sheetnames[1] == "Help"
        assert bulk_import.read_rows(kind, "t.xlsx", data) == []          # only the example row: skipped
    with pytest.raises(bulk_import.ImportError_, match="Missing column"):
        bulk_import.read_rows("loans", "x.csv", b"employee_code,kind\nE1,loan\n")
    # a file of changes to employees needs only the code column
    assert bulk_import.read_rows("employees", "x.csv", b"employee_code,phone\nE1,123\n") == \
        [(2, {"employee_code": "E1", "phone": "123"})]
    with pytest.raises(bulk_import.ImportError_, match="xlsx or .csv"):
        bulk_import.read_rows("employees", "x.pdf", b"%PDF")


def test_rows_are_checked_by_row_and_column(db):
    make_employee(db, "Asha").employee_code = "E9"
    db.commit()
    plan = run(db, "employees", [
        {"employee_code": "E1", "name": "Ravi", "site": "Head Office"},
        {"employee_code": "E1", "name": "Dup"},                                        # row 3: duplicate code
        {"employee_code": "E3", "name": "Bad", "email": "not-an-email", "site": "Plant 9"},
        {"employee_code": "E4", "pay_basis": "daily"},                                 # no name, no rate
        {"employee_code": "E5", "name": "Pan", "pan": "12345"},
        {"employee_code": "E6", "name": "Mgr", "manager_code": "E77"},
        {"employee_code": "E7", "name": "Ok", "manager_code": "E1", "join_date": "01-04-2025", "outdoor": "yes"},
        {"employee_code": "E@8", "name": "Bad code"},
        {"employee_code": "E9X", "name": "Three bad", "uan": "12345", "bank_ifsc": "HDFC123", "bank_account": "12AB"},
    ])
    v = plan.view()
    by = {(e["row"], e["column"]) for e in v["errors"]}
    assert (3, "Employee code") in by and (4, "Email") in by and (4, "Site") in by
    assert (5, "Name") in by and (5, "Daily / hourly rate") in by and (6, "PAN") in by
    assert (7, "Manager's employee code") in by and (9, "Employee code") in by
    assert {(10, "UAN (PF)"), (10, "IFSC"), (10, "Bank account")} <= by          # every bad field of a row at once
    assert v["ok_rows"] == 2 and v["creates"] == 2 and v["error_rows"] == 7
    assert [p["row"] for p in v["preview"]] == [2, 8]


def test_new_employees_get_a_temporary_password_and_an_internal_id(db):
    db.add(Department(name="Production", is_active=True))      # 37 B3: an import uses the department list
    plan = run(db, "employees", [
        {"employee_code": "e1023", "name": "Ravi Kumar", "site": "Head Office", "department": "Production",
         "shift": "General", "join_date": "2025-04-01", "pay_basis": "daily", "pay_rate": "650",
         "uan": "100200300400", "pan": "ABCDE1234F", "payment_mode": "Bank", "language": "hi"},
        {"employee_code": "E1024", "name": "Sita", "email": "Sita@Factory.com", "manager_code": "E1023",
         "role": "manager"},
    ])
    assert not plan.errors
    out = apply(db, plan)
    assert out["created"] == 2 and len(out["credentials"]) == 2
    ravi = db.query(Employee).filter_by(employee_code="E1023").one()
    sita = db.query(Employee).filter_by(employee_code="E1024").one()
    assert ravi.email == f"e1023@{NO_EMAIL_DOMAIN}" and not ravi.has_email and sita.has_email
    assert sita.email == "sita@factory.com" and sita.role == "manager"
    assert ravi.must_change_password and ravi.pay_basis == "daily" and ravi.pay_rate == 650 and ravi.language == "hi"
    assert ravi.department == "Production" and ravi.join_date.date() == date(2025, 4, 1)
    assert sita.reporting_manager_id == ravi.id
    cred = {c["code"]: c for c in out["credentials"]}
    assert cred["E1023"]["login"] == "E1023" and cred["E1024"]["login"] == "sita@factory.com"
    assert verify_password(cred["E1023"]["password"], ravi.hashed_password)
    assert len(cred["E1023"]["password"]) == 12
    st = db.query(EmployeeStatutory).filter_by(employee_id=ravi.id).one()
    assert (st.uan, st.pan, st.payment_mode) == ("100200300400", "ABCDE1234F", "bank")
    sa = db.query(ShiftAssignment).filter_by(employee_id=ravi.id).one()
    assert sa.start_date == date(2025, 4, 1)
    sheet = load_workbook(io.BytesIO(bulk_import.credentials_sheet(out["credentials"]))).active
    assert [c.value for c in sheet[3]] == ["Employee code", "Name", "Sign in with", "Temporary password"]


def test_a_re_upload_updates_and_blank_cells_keep_the_value(db):
    apply(db, run(db, "employees", [{"employee_code": "E1", "name": "Ravi", "designation": "Operator",
                                     "monthly_salary": "18000", "phone": "+919812345678"}]))
    old = db.query(Employee).filter_by(employee_code="E1").one()
    hashed = old.hashed_password
    plan = run(db, "employees", [{"employee_code": "E1", "designation": "Senior operator"}])
    v = plan.view()
    assert v["updates"] == 1 and v["creates"] == 0
    out = apply(db, plan)
    assert (out["created"], out["updated"], out["credentials"]) == (0, 1, [])
    db.refresh(old)
    assert old.designation == "Senior operator" and old.name == "Ravi" and old.monthly_salary == 18000
    assert old.phone == "+919812345678" and old.hashed_password == hashed           # the password is not touched
    # someone added by hand (email, no code) is matched by email and gets the code
    asha = make_employee(db, "Asha")
    asha.email = "asha@factory.com"
    db.commit()
    out = apply(db, run(db, "employees", [{"employee_code": "E2", "email": "Asha@factory.com"}]))
    db.refresh(asha)
    assert out["updated"] == 1 and asha.employee_code == "E2" and not asha.must_change_password


def test_opening_leave_loans_and_allowances(db):
    apply(db, run(db, "employees", [{"employee_code": "E1", "name": "Ravi"}]))
    ravi = db.query(Employee).filter_by(employee_code="E1").one()
    plan = run(db, "leave_balances", [{"employee_code": "E1", "leave_type": "earned", "year": "2026",
                                       "total_days": "18", "used_days": "3", "carried_days": "3"},
                                      {"employee_code": "E404", "leave_type": "sick", "year": "2026", "total_days": "6"},
                                      {"employee_code": "E1", "leave_type": "holiday", "year": "2026", "total_days": "6"}])
    v = plan.view()
    assert v["ok_rows"] == 1 and {e["row"] for e in v["errors"]} == {3, 4}
    apply(db, plan)
    lb = db.query(LeaveBalance).filter_by(employee_id=ravi.id, leave_type="earned", year=2026).one()
    assert (lb.total_days, lb.used_days, lb.carried_days) == (18, 3, 3)
    again = run(db, "leave_balances", [{"employee_code": "E1", "leave_type": "earned", "year": "2026",
                                        "total_days": "20", "used_days": "4"}])
    assert again.view()["updates"] == 1
    apply(db, again)
    assert db.query(LeaveBalance).filter_by(employee_id=ravi.id).count() == 1
    db.refresh(lb)
    assert lb.total_days == 20
    loans = run(db, "loans", [{"employee_code": "E1", "kind": "loan", "balance": "12000", "instalment": "2000",
                               "start": "2026-12", "reason": "Medical"},
                              {"employee_code": "E1", "balance": "500", "instalment": "900", "start": "2026-12"}])
    assert loans.view()["ok_rows"] == 1 and loans.errors[0]["column"] == "instalment"
    apply(db, loans)
    loan = db.query(EmployeeLoan).filter_by(employee_id=ravi.id).one()
    assert (loan.kind, loan.amount, loan.instalment, loan.start_year, loan.start_month) == ("loan", 12000, 2000, 2026, 12)
    al = run(db, "allowances", [{"employee_code": "E1", "kind": "housing", "amount": "1500",
                                 "effective_from": "2026-01-01"}])
    apply(db, al)
    assert db.query(EmployeeAllowance).filter_by(employee_id=ravi.id, kind="housing").one().amount == 1500


def test_face_photos_are_grouped_by_code():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name in ("E1023.jpg", "E1023_2.jpg", "photos/E1023 (3).JPG", "E-77.png", "__MACOSX/._E1023.jpg",
                     "notes.txt"):
            z.writestr(name, b"\xff\xd8fake")
    groups = bulk_import.zip_photos(buf.getvalue())
    assert sorted(groups) == ["E-77", "E1023"]
    assert len(groups["E1023"]) == 3 and groups["E-77"][0][2] == "image/png"
    with pytest.raises(bulk_import.ImportError_):
        bulk_import.zip_photos(b"not a zip")


def test_login_takes_an_email_or_an_employee_code():
    assert LoginRequest(email=" e1023 ", password="x").email == "E1023"
    assert LoginRequest(email="Ravi@Factory.COM", password="x").email == "ravi@factory.com"
    with pytest.raises(ValueError):
        LoginRequest(email="  ", password="x")


def test_two_thousand_rows(db):
    db.add_all([Department(name=f"Line {i}", is_active=True) for i in range(7)])
    rows = [{"employee_code": f"W{i:05d}", "name": f"Worker {i}", "site": "Head Office", "department": f"Line {i % 7}",
             "monthly_salary": "15000", "manager_code": "W00000" if i else ""} for i in range(2000)]
    t = time.time()
    plan = run(db, "employees", rows)
    assert not plan.errors and plan.view()["creates"] == 2000
    out = apply(db, plan)
    took = time.time() - t
    assert out["created"] == 2000 and len({c["password"] for c in out["credentials"]}) == 2000
    assert db.query(Employee).filter(Employee.reporting_manager_id.isnot(None)).count() == 1999
    assert took < 240, f"{took:.0f} s for 2,000 rows"   # ~15 s alone; much slower on a busy machine
