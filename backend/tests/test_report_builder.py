"""Phase 17 D: the report builder: the catalogue and its checks, the compiler (filters, group-by, aggregates,
sort, limit, the row cap), Excel / CSV, field-level security, HR scope, a manager's team run, the auditor,
saved reports re-checked, schedules (SMTP never real) and the run log.

    pytest tests/test_report_builder.py -q
"""
import csv
import io
import sys
from datetime import date, datetime
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from openpyxl import load_workbook
from sqlalchemy import event

import app.models.report_builder  # noqa: F401  (the tables, before the db fixture's create_all)
from app.models.asset import Asset, AssetCategory
from app.models.attendance import AttendanceLog, AttendancePunch
from app.models.audit_log import AuditLog
from app.models.employee import Employee
from app.models.expense import ExpenseClaim
from app.models.helpdesk import HelpCategory, HelpTicket
from app.models.leave import LeaveRequest
from app.models.location import Location
from app.models.org import HRScope, LegalEntity
from app.models.payroll import PayrollRecord
from app.models.performance import ReviewCycle, ReviewForm, ReviewTemplate
from app.models.report_builder import ReportBuilderRun, SavedReport
from app.services import report_builder as rb

from test_punches import db, make_employee  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit
TODAY = date(2026, 11, 16)          # a Monday: "last month" is October 2026


# ─────────────────────────────────────────────────────────────── data

def person(db, name, role="employee", manager=None, **kw):
    e = make_employee(db, name, role=role, manager=manager)
    for k, v in kw.items():
        setattr(e, k, v)
    db.commit()
    return e


def sample(db):
    """HR (Hema), a manager (Bala) with Ravi and Sita, and Amir at Plant 2; a month of records."""
    india = LegalEntity(name="ABC India", country="IN", currency="INR", timezone="Asia/Kolkata", weekend_days=[6],
                        payroll_pack="india", registration={}, is_default=True)
    db.add(india)
    db.flush()
    office = db.query(Location).filter_by(name="Head Office").one()
    office.entity_id = india.id
    plant = Location(name="Plant 2", timezone="Asia/Kolkata", entity_id=india.id, is_active=True)
    db.add(plant)
    db.commit()
    hr = person(db, "Hema", "admin")
    boss = person(db, "Bala", "manager", department="Assembly")
    ravi = person(db, "Ravi", manager=boss, department="Assembly", monthly_salary=20000, employee_code="E001",
                  join_date=datetime(2026, 11, 3), date_of_birth=date(1990, 5, 1), phone="+919800000001")
    sita = person(db, "Sita", manager=boss, department="Stores", monthly_salary=30000, employee_code="E002",
                  join_date=datetime(2020, 1, 1))
    amir = person(db, "Amir", department="Assembly", location_id=plant.id, monthly_salary=25000, employee_code="E003",
                  join_date=datetime(2019, 6, 1), last_working_day=date(2026, 11, 30), employment_status="notice")

    def day(e, d, login=None, logout=None, late=False, half=False, ot=0, worked=None):
        log = AttendanceLog(employee_id=e.id, date=d, login_time=login, logout_time=logout, is_late=late,
                            is_half_day=half, overtime_minutes=ot, worked_minutes=worked, active_minutes=0)
        db.add(log)
        db.flush()
        return log

    at = lambda d, h, m=0: datetime(d.year, d.month, d.day, h, m)  # noqa: E731
    d5, d6, d7 = date(2026, 10, 5), date(2026, 10, 6), date(2026, 10, 7)
    day(ravi, d5, at(d5, 10, 45), at(d5, 20, 0), late=True, ot=60, worked=555)
    day(ravi, d6, at(d6, 9, 55), at(d6, 19, 0), worked=545)
    l7 = day(sita, d5, at(d5, 11, 0), at(d5, 14, 0), late=True, half=True, worked=180)
    day(amir, d7, at(d7, 9, 0), at(d7, 21, 0), ot=120, worked=None)          # worked from check-in / check-out
    day(amir, date(2026, 11, 2), at(date(2026, 11, 2), 9), None)
    day(sita, d6)                                                              # absent
    db.add(AttendancePunch(employee_id=sita.id, log_id=l7.id, punched_at=at(d5, 11), kind="in", source="selfie",
                           flagged=True, flag_reason="outside"))
    db.add_all([
        LeaveRequest(employee_id=ravi.id, leave_type="casual", start_date=date(2026, 3, 2), end_date=date(2026, 3, 3),
                     days_requested=2, status="approved"),
        LeaveRequest(employee_id=sita.id, leave_type="sick", start_date=date(2026, 4, 6), end_date=date(2026, 4, 6),
                     days_requested=1, status="approved"),
        LeaveRequest(employee_id=sita.id, leave_type="casual", start_date=date(2026, 6, 1), end_date=date(2026, 6, 1),
                     days_requested=0.5, half_day="first", status="approved"),
        LeaveRequest(employee_id=amir.id, leave_type="casual", start_date=date(2026, 12, 1), end_date=date(2026, 12, 1),
                     days_requested=1, status="pending"),
    ])
    for e, gross in ((ravi, 20000), (sita, 30000), (amir, 25000)):
        db.add(PayrollRecord(employee_id=e.id, month=10, year=2026, basic_salary=gross * 0.5, gross_salary=gross,
                             net_salary=gross - 1800, currency="INR", status="final"))
    db.add(PayrollRecord(employee_id=ravi.id, month=9, year=2026, gross_salary=19000, net_salary=17000))
    db.add(ExpenseClaim(employee_id=ravi.id, title="Taxi", status="approved", total=500, approved_total=450,
                        currency="INR", submitted_at=datetime(2026, 10, 10)))
    cat = AssetCategory(name="Laptop", prefix="LAP", life_years=3, owners=[])
    db.add(cat)
    db.flush()
    db.add_all([Asset(tag="LAP-0001", category_id=cat.id, name="ThinkPad", status="assigned", holder_id=ravi.id,
                      location_id=office.id, cost=60000),
                Asset(tag="LAP-0002", category_id=cat.id, name="ThinkPad", status="in_stock", location_id=plant.id)])
    hr_cat = HelpCategory(name="Payroll", owners={}, confidential=False)
    grievance = HelpCategory(name="Grievance", owners={}, confidential=True)
    db.add_all([hr_cat, grievance])
    db.flush()
    db.add_all([HelpTicket(number="HD-1", employee_id=ravi.id, category_id=hr_cat.id, subject="Payslip",
                           description="x", status="open"),
                HelpTicket(number="HD-2", employee_id=sita.id, category_id=hr_cat.id, subject="PF",
                           description="x", status="resolved", created_at=datetime(2026, 10, 1, 9),
                           resolved_at=datetime(2026, 10, 1, 15)),
                HelpTicket(number="HD-3", employee_id=sita.id, category_id=grievance.id, subject="Harassment",
                           description="x", status="open")])
    tpl = ReviewTemplate(name="Staff", kind="staff", scale=[{"value": 3, "label": "Meets"}])
    db.add(tpl)
    db.flush()
    cyc = ReviewCycle(name="Annual 2026", period_start=date(2026, 1, 1), period_end=date(2026, 12, 31),
                      template_id=tpl.id, manager_due=date(2026, 12, 15), status="open")
    db.add(cyc)
    db.flush()
    db.add_all([ReviewForm(cycle_id=cyc.id, employee_id=ravi.id, template_id=tpl.id, status="released",
                           final_rating=4, overall_score=3.8),
                ReviewForm(cycle_id=cyc.id, employee_id=sita.id, template_id=tpl.id, status="manager",
                           final_rating=3, overall_score=3.1)])
    db.commit()
    return SimpleNamespace(hr=hr, boss=boss, ravi=ravi, sita=sita, amir=amir, office=office, plant=plant, india=india)


def run(db, viewer, definition, **kw):
    kw.setdefault("today", TODAY)
    return rb.execute(db, viewer, definition, **kw)


def col(res, key):
    i = [c.key for c in res.columns].index(key)
    return [r[i] for r in res.rows]


def as_dicts(res):
    keys = [c.key for c in res.columns]
    return [dict(zip(keys, r)) for r in res.rows]


def errors_of(exc: pytest.ExceptionInfo) -> dict:
    assert exc.value.status_code == 422
    return {".".join(str(p) for p in e["loc"][1:]): e["msg"] for e in exc.value.detail}


@pytest.fixture
def fake_fs(monkeypatch):
    """A field-security module where only Hema (and the person themselves) see sensitive fields."""
    import app.services as services_pkg
    calls = []

    def can_see(db, viewer, key, subject_id=None):
        calls.append((key, subject_id))
        return viewer.name == "Hema" or (subject_id is not None and subject_id == viewer.id)

    fake = SimpleNamespace(can_see=can_see, mask=lambda key, value: None if value is None else "MASKED", calls=calls)
    monkeypatch.setattr(services_pkg, "field_security", fake, raising=False)
    monkeypatch.setitem(sys.modules, "app.services.field_security", fake)
    return fake


# ─────────────────────────────────────────────────────────────── the catalogue's checks

def test_the_catalogue_is_consistent():
    for ds in rb.CATALOGUE.values():
        assert set(ds.default_fields) <= set(ds.by_key), ds.key
        assert all(s["field"] in ds.by_key for s in ds.default_sort), ds.key
        for f in ds.fields:
            assert f.type in rb.TYPES and set(rb.OPS[f.type]) <= set(rb.OP_LABELS)
            assert not (f.options and f.dynamic)
        for common in ("employee_name", "employee_code", "department", "site", "entity", "manager"):
            assert common in ds.by_key, (ds.key, common)
    sensitive = {(d, f.key): f.sensitive for d, ds in rb.CATALOGUE.items() for f in ds.fields if f.sensitive}
    assert sensitive[("employees", "monthly_salary")] == "monthly_salary"
    assert sensitive[("employees", "date_of_birth")] == "date_of_birth"
    assert sensitive[("payroll", "gross")] == "monthly_salary"
    for t in rb.TEMPLATES:
        rb.validate(t["definition"])


def test_unknown_things_are_refused_before_any_sql(db):
    hr = person(db, "Hema", "admin")
    statements = []
    engine = db.get_bind()
    listener = lambda *a, **k: statements.append(a[2])  # noqa: E731
    event.listen(engine, "before_cursor_execute", listener)
    try:
        cases = [
            ({"dataset": "salaries; DROP TABLE employees", "fields": ["employee_name"]}, "definition.dataset"),
            ({"dataset": "employees", "fields": ["employee_name", "hashed_password"]}, "definition.fields.1"),
            ({"dataset": "employees", "fields": ["employee_name"],
              "filters": [{"field": "employee_name", "op": "LIKE '%' OR 1=1", "value": "x"}]}, "definition.filters.0"),
            ({"dataset": "employees", "fields": ["employee_name"],
              "filters": [{"field": "join_date", "op": "relative", "value": "last_century"}]}, "definition.filters.0"),
            ({"dataset": "employees", "fields": ["employee_name"],
              "filters": [{"field": "monthly_salary", "op": "gt", "value": "lots"}]}, "definition.filters.0"),
            ({"dataset": "employees", "fields": ["employee_name"],
              "filters": [{"field": "employment_status", "op": "in", "value": ["retired"]}]}, "definition.filters.0"),
            ({"dataset": "employees", "aggregates": [{"fn": "median", "field": "monthly_salary"}]},
             "definition.aggregates.0"),
            ({"dataset": "employees", "aggregates": [{"fn": "sum", "field": "employee_name"}]},
             "definition.aggregates.0"),
            ({"dataset": "employees", "group_by": [{"field": "monthly_salary"}]}, "definition.group_by.0"),
            ({"dataset": "employees", "group_by": [{"field": "department", "bucket": "month"}]},
             "definition.group_by.0"),
            ({"dataset": "employees", "group_by": [{"field": "department"}, {"field": "site"}, {"field": "entity"}]},
             "definition.group_by"),
            ({"dataset": "employees", "fields": ["employee_name"], "sort": [{"field": "email", "dir": "asc"}]},
             "definition.sort.0"),
            ({"dataset": "employees", "fields": ["employee_name"], "sort": [{"field": "employee_name", "dir": "up"}]},
             "definition.sort.0"),
            ({"dataset": "employees", "fields": ["employee_name"], "limit": rb.ROW_CAP + 1}, "definition.limit"),
            ({"dataset": "employees", "fields": []}, "definition.fields"),
            ("SELECT * FROM employees", "definition"),
        ]
        for definition, loc in cases:
            with pytest.raises(HTTPException) as exc:
                rb.execute(db, hr, definition, today=TODAY)
            assert loc in errors_of(exc), (definition, exc.value.detail)
        assert statements == []
    finally:
        event.remove(engine, "before_cursor_execute", listener)


def test_a_definition_is_normalised():
    d = rb.validate({"dataset": "attendance", "fields": ["employee_name", "employee_name", "date"],
                     "filters": [{"field": "date", "op": "between", "value": ["2026-10-01", "2026-10-31T00:00"]},
                                 {"field": "late", "op": "is", "value": True},
                                 {"field": "check_in", "op": "is_empty", "value": "ignored"}]})
    assert d["fields"] == ["employee_name", "date"] and d["match"] == "all" and d["limit"] is None
    assert d["filters"][0]["value"] == ["2026-10-01", "2026-10-31"]
    assert "value" not in d["filters"][2]
    g = rb.validate({"dataset": "attendance", "fields": ["date"], "group_by": [{"field": "department"}]})
    assert g["fields"] == [] and g["aggregates"] == [{"fn": "count"}]


# ─────────────────────────────────────────────────────────────── filters

def test_each_filter_type(db):
    s = sample(db)
    names = lambda flts, ds="employees", match="all": sorted(  # noqa: E731
        col(run(db, s.hr, {"dataset": ds, "fields": ["employee_name"], "filters": flts, "match": match}),
            "employee_name"))
    # text
    assert names([{"field": "employee_name", "op": "contains", "value": "AV"}]) == ["Ravi"]
    assert names([{"field": "department", "op": "in", "value": ["Stores"]}]) == ["Sita"]
    assert names([{"field": "department", "op": "not_in", "value": ["Assembly"]}]) == ["Hema", "Sita"]
    assert names([{"field": "department", "op": "is_empty"}]) == ["Hema"]
    assert names([{"field": "site", "op": "eq", "value": "Plant 2"}]) == ["Amir"]
    assert names([{"field": "site", "op": "eq", "value": "Head Office"}]) == ["Bala", "Hema", "Ravi", "Sita"]
    assert names([{"field": "manager", "op": "eq", "value": "Bala"}]) == ["Ravi", "Sita"]
    assert names([{"field": "entity", "op": "in", "value": ["ABC India"]}]) == ["Amir", "Bala", "Hema", "Ravi", "Sita"]
    assert names([{"field": "employee_name", "op": "contains", "value": "%"}]) == []        # a wildcard is text
    # number
    assert names([{"field": "monthly_salary", "op": "gt", "value": 20000}]) == ["Amir", "Sita"]
    assert names([{"field": "monthly_salary", "op": "between", "value": [20000, 25000]}]) == ["Amir", "Ravi"]
    # date
    assert names([{"field": "join_date", "op": "relative", "value": "this_month"}]) == ["Ravi"]
    assert names([{"field": "join_date", "op": "before", "value": "2020-01-01"}]) == ["Amir"]
    assert names([{"field": "join_date", "op": "between", "value": ["2019-01-01", "2020-01-01"]}]) == ["Amir", "Sita"]
    assert names([{"field": "join_date", "op": "relative", "value": "this_month"},
                  {"field": "last_working_day", "op": "relative", "value": "this_month"}], match="any") == ["Amir", "Ravi"]
    # bool
    assert names([{"field": "late", "op": "is", "value": True}], "attendance") == ["Ravi", "Sita"]
    assert names([{"field": "flagged", "op": "is", "value": True}], "attendance") == ["Sita"]
    assert names([{"field": "present", "op": "is", "value": False}], "attendance") == ["Sita"]
    # time
    assert names([{"field": "check_out", "op": "is_empty"}, {"field": "present", "op": "is", "value": True}],
                 "attendance") == ["Amir"]


def test_relative_periods():
    assert rb.period("last_month", TODAY) == (date(2026, 10, 1), date(2026, 10, 31))
    assert rb.period("this_week", TODAY) == (date(2026, 11, 16), date(2026, 11, 22))
    assert rb.period("last_week", TODAY) == (date(2026, 11, 9), date(2026, 11, 15))
    assert rb.period("last_quarter", TODAY) == (date(2026, 7, 1), date(2026, 9, 30))
    assert rb.period("last_quarter", date(2026, 2, 3)) == (date(2025, 10, 1), date(2025, 12, 31))
    assert rb.period("this_quarter", TODAY) == (date(2026, 10, 1), date(2026, 12, 31))
    assert rb.period("last_month", date(2026, 1, 9)) == (date(2025, 12, 1), date(2025, 12, 31))
    assert rb.period("last_7_days", TODAY) == (date(2026, 11, 10), TODAY)
    assert rb.period("next_30_days", TODAY) == (TODAY, date(2026, 12, 15))


def test_attendance_rows_and_their_values(db):
    s = sample(db)
    res = run(db, s.hr, {"dataset": "attendance",
                         "fields": ["employee_name", "date", "status", "check_in", "check_out", "worked_hours",
                                    "worked_minutes", "overtime_hours", "late", "half_day", "flagged"],
                         "filters": [{"field": "date", "op": "relative", "value": "last_month"}],
                         "sort": [{"field": "date", "dir": "asc"}, {"field": "employee_name", "dir": "asc"}]})
    rows = as_dicts(res)
    assert res.total == 5
    ravi5 = next(r for r in rows if r["employee_name"] == "Ravi" and r["date"] == date(2026, 10, 5))
    assert ravi5 | {} == {**ravi5, "status": "late", "check_in": "10:45", "check_out": "20:00", "worked_minutes": 555,
                          "worked_hours": 9.25, "overtime_hours": 1.0, "late": True, "half_day": False, "flagged": False}
    sita5 = next(r for r in rows if r["employee_name"] == "Sita" and r["date"] == date(2026, 10, 5))
    assert sita5["status"] == "half_day" and sita5["flagged"] is True
    amir = next(r for r in rows if r["employee_name"] == "Amir")
    assert amir["worked_minutes"] == 720                       # no punch pairs: check-out minus check-in
    assert next(r for r in rows if r["employee_name"] == "Sita" and r["date"] == date(2026, 10, 6))["status"] == "absent"


# ─────────────────────────────────────────────────────────────── group-by and aggregates

def test_group_by_and_aggregates(db):
    s = sample(db)
    res = run(db, s.hr, {"dataset": "attendance",
                         "filters": [{"field": "date", "op": "relative", "value": "last_month"}],
                         "group_by": [{"field": "department"}],
                         "aggregates": [{"fn": "count"}, {"fn": "count_distinct", "field": "employee_id"},
                                        {"fn": "sum", "field": "overtime_hours"}, {"fn": "avg", "field": "worked_hours"},
                                        {"fn": "min", "field": "date"}, {"fn": "max", "field": "worked_minutes"}],
                         "sort": [{"field": "department", "dir": "asc"}]})
    rows = {r["department"]: r for r in as_dicts(res)}
    assert set(rows) == {"Assembly", "Stores"} and res.total == 2 and res.grouped
    a = rows["Assembly"]
    assert a["count"] == 3 and a["count_distinct__employee_id"] == 2
    assert a["sum__overtime_hours"] == 3.0                  # 60 + 120 minutes
    assert a["avg__worked_hours"] == round((555 + 545 + 720) / 3 / 60, 2)
    assert a["min__date"] == date(2026, 10, 5) and a["max__worked_minutes"] == 720
    st = rows["Stores"]
    assert st["count"] == 2 and st["sum__overtime_hours"] == 0.0
    labels = {c.key: c.label for c in res.columns}
    assert labels["sum__overtime_hours"] == "Total Overtime hours"


def test_two_dimensions_a_month_bucket_and_totals_only(db):
    s = sample(db)
    res = run(db, s.hr, {"dataset": "attendance", "group_by": [{"field": "site"}, {"field": "date", "bucket": "month"}],
                         "aggregates": [{"fn": "count"}],
                         "sort": [{"field": "site", "dir": "asc"}, {"field": "date__month", "dir": "asc"}]})
    assert [(r["site"], r["date__month"], r["count"]) for r in as_dicts(res)] == [
        ("Head Office", "2026-10", 4), ("Plant 2", "2026-10", 1), ("Plant 2", "2026-11", 1)]
    totals = run(db, s.hr, {"dataset": "payroll", "aggregates": [{"fn": "sum", "field": "gross"}, {"fn": "count"}],
                            "filters": [{"field": "pay_month", "op": "relative", "value": "last_month"}]})
    assert as_dicts(totals) == [{"sum__gross": 75000.0, "count": 3}]
    by_bool = run(db, s.hr, {"dataset": "attendance", "group_by": [{"field": "late"}], "aggregates": [{"fn": "count"}],
                             "sort": [{"field": "late", "dir": "asc"}]})
    assert [(r["late"], r["count"]) for r in as_dicts(by_bool)] == [(False, 4), (True, 2)]


# ─────────────────────────────────────────────────────────────── sort, limit, the cap, the preview

def test_sort_limit_and_the_cap(db, monkeypatch):
    s = sample(db)
    d = {"dataset": "employees", "fields": ["employee_name", "monthly_salary"],
         "sort": [{"field": "monthly_salary", "dir": "desc"}, {"field": "employee_name", "dir": "asc"}], "limit": 2}
    res = run(db, s.hr, d)
    assert col(res, "employee_name") == ["Sita", "Amir"] and res.total == 5 and res.limit == 2 and not res.capped
    monkeypatch.setattr(rb, "ROW_CAP", 3)
    capped = run(db, s.hr, {**d, "limit": None})
    assert len(capped.rows) == 3 and capped.capped and capped.total == 5
    assert "first 3" in rb.result_view(capped, False)["note"]
    grouped = run(db, s.hr, {"dataset": "employees", "group_by": [{"field": "employee_name"}]})
    assert len(grouped.rows) == 3 and grouped.capped


def test_the_preview_is_50_rows_and_the_total(db):
    hr = person(db, "Hema", "admin")
    for i in range(60):
        db.add(Employee(name=f"Worker {i:02d}", email=f"w{i}@x.test", hashed_password="x", role="employee"))
    db.commit()
    res = run(db, hr, {"dataset": "employees", "fields": ["employee_name"]}, preview=True)
    assert len(res.rows) == 50 and res.total == 61
    view = rb.result_view(res, True)
    assert view["shown"] == 50 and view["total"] == 61 and view["preview"] and not view["capped"]


# ─────────────────────────────────────────────────────────────── files

def test_excel_and_csv(db):
    s = sample(db)
    d = {"dataset": "employees", "fields": ["employee_name", "join_date", "employee_active", "monthly_salary"],
         "filters": [{"field": "employee_code", "op": "not_empty"}], "sort": [{"field": "employee_name", "dir": "asc"}]}
    res = run(db, s.hr, d)
    content, filename, media = rb.to_file(res, "xlsx", "People & pay", d, TODAY)
    assert filename == "People_pay_2026-11-16.xlsx" and media == rb.excel.XLSX
    ws = load_workbook(io.BytesIO(content)).active
    values = [[c.value for c in row] for row in ws.iter_rows()]
    assert "Employees" in values[0][0] and "Employee code is not blank" in values[0][0]
    assert values[2] == ["Name", "Joined on", "Still employed", "Monthly salary"]
    assert values[3][0] == "Amir" and values[3][1].date() == date(2019, 6, 1) and values[3][2] == "Yes"
    assert values[3][3] == 25000
    content, filename, media = rb.to_file(res, "csv", "People", d, TODAY)
    assert filename.endswith(".csv") and media.startswith("text/csv")
    rows = list(csv.reader(io.StringIO(content.decode("utf-8-sig"))))
    assert rows[0] == ["Name", "Joined on", "Still employed", "Monthly salary"]
    assert rows[1] == ["Amir", "2019-06-01", "Yes", "25000.0"] and len(rows) == 4


# ─────────────────────────────────────────────────────────────── field-level security

def test_a_sensitive_field_is_masked_in_every_row(db, fake_fs):
    s = sample(db)
    assistant = person(db, "Asha", "admin", hr_role="assistant")
    d = {"dataset": "employees", "fields": ["employee_name", "monthly_salary", "date_of_birth"],
         "filters": [{"field": "employee_code", "op": "not_empty"}], "sort": [{"field": "employee_name", "dir": "asc"}]}
    full = run(db, s.hr, d)
    assert col(full, "monthly_salary") == [25000, 20000, 30000] and full.masked == []
    hidden = run(db, assistant, d)
    assert col(hidden, "monthly_salary") == ["MASKED"] * 3
    assert col(hidden, "date_of_birth") == [None, "MASKED", None]          # nothing to hide stays blank
    assert hidden.masked == ["date_of_birth", "monthly_salary"]
    assert all(c.masked for c in hidden.columns if c.key != "employee_name")
    assert rb.result_view(hidden, True)["columns"][1]["masked"] is True
    # the file is masked the same way
    content, _, _ = rb.to_file(hidden, "csv", "x", d, TODAY)
    assert "20000" not in content.decode("utf-8-sig") and "MASKED" in content.decode("utf-8-sig")


def test_a_hidden_field_cant_be_summed_grouped_filtered_or_sorted(db, fake_fs):
    s = sample(db)
    assistant = person(db, "Asha", "admin", hr_role="assistant")
    for d, loc in [
        ({"dataset": "employees", "group_by": [{"field": "department"}],
          "aggregates": [{"fn": "sum", "field": "monthly_salary"}]}, "definition.aggregates.0"),
        ({"dataset": "employees", "fields": ["employee_name"],
          "filters": [{"field": "monthly_salary", "op": "gt", "value": 25000}]}, "definition.filters.0"),
        ({"dataset": "employees", "fields": ["employee_name", "monthly_salary"],
          "sort": [{"field": "monthly_salary", "dir": "desc"}]}, "definition.sort.0"),
        ({"dataset": "employees", "group_by": [{"field": "date_of_birth", "bucket": "year"}]}, "definition.group_by.0"),
    ]:
        with pytest.raises(HTTPException) as exc:
            run(db, assistant, d)
        msg = errors_of(exc)[loc]
        assert "can't see" in msg
        assert run(db, s.hr, d) is not None                                   # full HR may
    # a count is not the field: allowed
    assert run(db, assistant, {"dataset": "employees", "aggregates": [{"fn": "count"}]}).rows == [[6]]


def test_field_security_missing_falls_back_to_full_hr_only(db, monkeypatch):
    s = sample(db)
    monkeypatch.setattr(rb, "_fs", lambda: None)
    assistant = person(db, "Asha", "admin", hr_role="assistant")
    d = {"dataset": "employees", "fields": ["employee_name", "monthly_salary"],
         "filters": [{"field": "employee_name", "op": "eq", "value": "Ravi"}]}
    assert col(run(db, s.hr, d), "monthly_salary") == [20000]
    assert col(run(db, assistant, d), "monthly_salary") == ["••••"]


def test_the_real_field_security_rules(db):
    """With 17 C's module: an HR assistant doesn't see pay, the payroll officer does."""
    pytest.importorskip("app.services.field_security")
    s = sample(db)
    assistant = person(db, "Asha", "admin", hr_role="assistant")
    d = {"dataset": "employees", "fields": ["employee_name", "monthly_salary", "date_of_birth"],
         "filters": [{"field": "employee_name", "op": "eq", "value": "Ravi"}]}
    row = as_dicts(run(db, assistant, d))[0]
    assert row["monthly_salary"] != 20000 and row["date_of_birth"] == date(1990, 5, 1)


# ─────────────────────────────────────────────────────────────── HR scope and HR sub-roles

def test_a_scoped_hr_sees_only_their_entity(db):
    s = sample(db)
    uae = LegalEntity(name="ABC FZE", country="AE", currency="AED", timezone="Asia/Dubai", weekend_days=[5, 6],
                      payroll_pack="uae", registration={})
    db.add(uae)
    db.flush()
    dubai = Location(name="Jebel Ali", timezone="Asia/Dubai", entity_id=uae.id, is_active=True)
    db.add(dubai)
    db.flush()
    layla = person(db, "Layla", "admin", location_id=dubai.id)
    omar = person(db, "Omar", location_id=dubai.id, department="Assembly", monthly_salary=4000)
    db.add(HRScope(employee_id=layla.id, entity_id=uae.id))
    db.add(AttendanceLog(employee_id=omar.id, date=date(2026, 10, 5), login_time=datetime(2026, 10, 5, 9),
                         overtime_minutes=30))
    cat = db.query(AssetCategory).one()
    db.add_all([Asset(tag="LAP-0009", category_id=cat.id, name="Dell", status="in_stock", location_id=dubai.id),
                Asset(tag="LAP-0010", category_id=cat.id, name="Dell", status="assigned", holder_id=omar.id)])
    db.commit()
    people = run(db, layla, {"dataset": "employees", "fields": ["employee_name", "entity", "site"]})
    assert sorted(col(people, "employee_name")) == ["Layla", "Omar"]
    assert set(col(people, "entity")) == {"ABC FZE"} and set(col(people, "site")) == {"Jebel Ali"}
    att = run(db, layla, {"dataset": "attendance", "group_by": [{"field": "department"}], "aggregates": [{"fn": "count"}]})
    assert as_dicts(att) == [{"department": "Assembly", "count": 1}]
    assets = run(db, layla, {"dataset": "assets", "fields": ["tag", "employee_name"]})
    assert sorted(col(assets, "tag")) == ["LAP-0009", "LAP-0010"]
    head = run(db, layla, {"dataset": "employees", "aggregates": [{"fn": "count"}]})
    assert head.rows == [[2]]
    # Group HR (no scope rows) sees both entities
    assert run(db, s.hr, {"dataset": "employees", "aggregates": [{"fn": "count"}]}).rows == [[7]]
    assert sorted(col(run(db, s.hr, {"dataset": "assets", "fields": ["tag"]}), "tag")) == [
        "LAP-0001", "LAP-0002", "LAP-0009", "LAP-0010"]


def test_hr_sub_roles_and_datasets(db):
    s = sample(db)
    payroll_officer = person(db, "Pooja", "admin", hr_role="payroll")
    assistant = person(db, "Asha", "admin", hr_role="assistant")
    with pytest.raises(HTTPException) as exc:
        run(db, assistant, {"dataset": "payroll", "fields": ["employee_name"]})
    assert exc.value.status_code == 403
    for ds in ("reviews", "helpdesk"):
        with pytest.raises(HTTPException):
            run(db, payroll_officer, {"dataset": ds, "fields": ["employee_name"]})
    assert run(db, payroll_officer, {"dataset": "payroll", "aggregates": [{"fn": "count"}]}).rows == [[4]]
    cat = rb.catalogue_view(db, assistant)
    assert {d["key"]: d["allowed"] for d in cat["datasets"]}["payroll"] is False
    assert "Assembly" in next(f for f in cat["datasets"][0]["fields"] if f["key"] == "department")["options"]
    del s


def test_grievances_never_reach_a_report(db):
    s = sample(db)
    res = run(db, s.hr, {"dataset": "helpdesk", "fields": ["number", "category", "hours_to_resolve"],
                         "sort": [{"field": "number", "dir": "asc"}]})
    assert col(res, "number") == ["HD-1", "HD-2"] and col(res, "hours_to_resolve") == [None, 6.0]


# ─────────────────────────────────────────────────────────────── saved reports, sharing, managers, auditors

def test_a_manager_runs_a_shared_report_for_their_team_only(db, fake_fs):
    s = sample(db)
    d = {"dataset": "employees", "fields": ["employee_name", "monthly_salary"],
         "sort": [{"field": "employee_name", "dir": "asc"}]}
    r = rb.create_report(db, s.hr, name="Team pay", definition=d)
    with pytest.raises(HTTPException) as exc:                       # not shared yet
        rb.get_report(db, s.boss, r.id)
    assert exc.value.status_code == 404
    with pytest.raises(HTTPException) as exc:
        rb.share_report(db, s.hr, r, [s.ravi.id], False)            # an employee: no
    assert "isn't HR or a manager" in errors_of(exc)["employee_ids.0"]
    rb.share_report(db, s.hr, r, [s.boss.id], False)
    report = rb.get_report(db, s.boss, r.id)
    res = run(db, s.boss, report.definition, report=report)
    assert col(res, "employee_name") == ["Ravi", "Sita"]             # the team, not Amir, not Bala
    assert col(res, "monthly_salary") == ["MASKED", "MASKED"]
    with pytest.raises(HTTPException) as exc:                        # no ad-hoc definition
        run(db, s.boss, d)
    assert exc.value.status_code == 403
    with pytest.raises(HTTPException) as exc:                        # can't change it
        rb.update_report(db, s.boss, report, {"name": "Mine now"})
    assert exc.value.status_code == 403
    with pytest.raises(HTTPException) as exc:                        # can't add up their pay
        run(db, s.boss, {"dataset": "employees", "aggregates": [{"fn": "sum", "field": "monthly_salary"}]},
            report=report)
    assert "can't see" in errors_of(exc)["definition.aggregates.0"]
    pay = rb.create_report(db, s.hr, name="Pay", definition={"dataset": "payroll", "fields": ["employee_name"]})
    rb.share_report(db, s.hr, pay, [s.boss.id], False)
    with pytest.raises(HTTPException) as exc:                        # payroll is HR only
        run(db, s.boss, pay.definition, report=pay)
    assert exc.value.status_code == 403
    assert [x.name for x in rb.visible_reports(db, s.boss)] == ["Pay", "Team pay"]


def test_shared_with_all_hr(db):
    s = sample(db)
    other = person(db, "Hari", "admin")
    r = rb.create_report(db, s.hr, name="Heads", definition=rb.TEMPLATE_BY_KEY["headcount"]["definition"])
    assert rb.visible_reports(db, other) == []
    rb.share_report(db, s.hr, r, [], True)
    assert [x.id for x in rb.visible_reports(db, other)] == [r.id]
    assert rb.visible_reports(db, s.boss) == []                      # all HR, not managers


def test_an_auditor_runs_and_exports_but_does_not_save(db):
    s = sample(db)
    auditor = person(db, "Audrey", "admin", hr_role="auditor")
    d = rb.TEMPLATE_BY_KEY["headcount"]["definition"]
    assert run(db, auditor, d).total == 4
    assert rb.can_run_any(auditor) and not rb.can_build(auditor)
    with pytest.raises(HTTPException) as exc:
        rb.create_report(db, auditor, name="Mine", definition=d)
    assert exc.value.status_code == 403 and "read only" in exc.value.detail
    r = rb.create_report(db, s.hr, name="Heads", definition=d)
    r.share_all_hr = True
    db.commit()
    with pytest.raises(HTTPException):
        rb.schedule_report(db, auditor, r, frequency="daily", at="08:00", recipients=["a@x.test"])


def test_a_saved_definition_is_checked_again_on_every_run(db):
    s = sample(db)
    with pytest.raises(HTTPException):
        rb.create_report(db, s.hr, name="Bad", definition={"dataset": "employees", "fields": ["shoe_size"]})
    r = rb.create_report(db, s.hr, name="Good", definition={"dataset": "employees", "fields": ["employee_name"]})
    r.definition = {**r.definition, "fields": ["employee_name", "blood_group"]}   # a field removed since
    db.commit()
    with pytest.raises(HTTPException) as exc:
        run(db, s.hr, r.definition, report=r)
    assert "Unknown field 'blood_group'" in errors_of(exc)["definition.fields.1"]
    assert "removed" in errors_of(exc)["definition.fields.1"]


# ─────────────────────────────────────────────────────────────── schedules

def ours(db):
    """2026-12-08: scheduled reports go only to employees or the company's domains; x.test is ours here."""
    from app.services import login_security
    login_security.save_policy(db, {"allowed_domains": ["x.test"]})


@pytest.fixture
def mail(db, monkeypatch):
    from app.core.config import settings
    from app.services import alert_service
    ours(db)
    sent = []
    monkeypatch.setattr(settings, "SMTP_USER", "reports@x.test")
    monkeypatch.setattr(settings, "SMTP_PASSWORD", "not-a-real-one")
    monkeypatch.setattr(alert_service, "_send_email",
                        lambda to, subject, body, attachments=None: sent.append((to, subject, attachments)) or True)
    return sent


def test_a_schedule_sends_once_per_period(db, mail):
    s = sample(db)
    r = rb.create_report(db, s.hr, name="Heads", definition=rb.TEMPLATE_BY_KEY["headcount"]["definition"])
    with pytest.raises(HTTPException) as exc:
        rb.schedule_report(db, s.hr, r, frequency="daily", at="25:00", recipients=["nope"])
    assert {"time", "recipients"} <= set(errors_of(exc))
    rb.schedule_report(db, s.hr, r, frequency="daily", at="08:00", recipients=["ops@x.test", "hr@x.test"],
                       now=datetime(2026, 11, 16, 7, 0))
    assert rb.run_due(db, datetime(2026, 11, 16, 7, 30))["due"] == 0          # not yet
    out = rb.run_due(db, datetime(2026, 11, 16, 8, 5))
    assert out == {"due": 1, "emailed": 1, "not_emailed": 0, "failed": 0}
    assert [m[0] for m in mail] == ["ops@x.test", "hr@x.test"]
    assert mail[0][1] == "Report: Heads" and mail[0][2][0][0] == "Heads_2026-11-16.xlsx"
    assert rb.run_due(db, datetime(2026, 11, 16, 9, 0))["due"] == 0           # once a day
    assert rb.run_due(db, datetime(2026, 11, 17, 8, 1))["emailed"] == 1
    runs = db.query(ReportBuilderRun).filter_by(report_id=r.id, scheduled=True).all()
    assert len(runs) == 2 and all(x.status == "emailed" and x.rows == 4 and x.content for x in runs)


def test_weekly_and_monthly_schedules(db, mail):
    s = sample(db)
    d = rb.TEMPLATE_BY_KEY["headcount"]["definition"]
    weekly = rb.create_report(db, s.hr, name="Weekly", definition=d)
    monthly = rb.create_report(db, s.hr, name="Monthly", definition=d)
    wed = datetime(2026, 11, 18, 10, 0)
    rb.schedule_report(db, s.hr, weekly, frequency="weekly", at="07:00", recipients=["a@x.test"], now=wed)
    rb.schedule_report(db, s.hr, monthly, frequency="monthly", at="07:00", recipients=["a@x.test"], fmt="csv", now=wed)
    assert rb.run_due(db, datetime(2026, 11, 20, 9, 0))["due"] == 0          # this week's and month's were before
    assert rb.run_due(db, datetime(2026, 11, 23, 7, 30))["due"] == 1         # Monday: the weekly one
    assert rb.run_due(db, datetime(2026, 11, 26, 7, 30))["due"] == 0
    assert rb.run_due(db, datetime(2026, 11, 30, 7, 30))["due"] == 1         # the next Monday
    out = rb.run_due(db, datetime(2026, 12, 1, 8, 0))                         # the 1st (a Tuesday): the monthly one
    assert out["due"] == 1 and mail[-1][2][0][0].endswith(".csv")
    assert rb.run_due(db, datetime(2026, 12, 2, 8, 0))["due"] == 0


def test_without_smtp_the_file_is_kept_to_download(db, monkeypatch):
    ours(db)
    from app.core.config import settings
    from app.services import alert_service
    monkeypatch.setattr(settings, "SMTP_USER", "")
    monkeypatch.setattr(settings, "SMTP_PASSWORD", "")
    monkeypatch.setattr(alert_service, "_send_email", lambda *a, **k: pytest.fail("no SMTP: no e-mail"))
    s = sample(db)
    r = rb.create_report(db, s.hr, name="Heads", definition=rb.TEMPLATE_BY_KEY["headcount"]["definition"])
    rb.schedule_report(db, s.hr, r, frequency="daily", at="08:00", recipients=["a@x.test"],
                       now=datetime(2026, 11, 15, 9))
    assert rb.run_due(db, datetime(2026, 11, 16, 8, 30))["not_emailed"] == 1
    run_ = db.query(ReportBuilderRun).one()
    assert run_.status == "not_emailed" and "SMTP" in run_.error and run_.content and run_.filename.endswith(".xlsx")
    rb.schedule_report(db, s.hr, r, frequency="none")
    assert rb.run_due(db, datetime(2026, 11, 17, 8, 30))["due"] == 0


def test_a_schedule_whose_report_broke_is_logged_not_fatal(db, mail):
    s = sample(db)
    bad = rb.create_report(db, s.hr, name="Broken", definition={"dataset": "employees", "fields": ["employee_name"]})
    good = rb.create_report(db, s.hr, name="Fine", definition={"dataset": "employees", "fields": ["employee_name"]})
    for r in (bad, good):
        rb.schedule_report(db, s.hr, r, frequency="daily", at="08:00", recipients=["a@x.test"],
                           now=datetime(2026, 11, 15, 9))
    bad.definition = {"dataset": "employees", "fields": ["gone"]}
    db.commit()
    out = rb.run_due(db, datetime(2026, 11, 16, 8, 30))
    assert out["failed"] == 1 and out["emailed"] == 1
    failed = db.query(ReportBuilderRun).filter_by(report_id=bad.id).one()
    assert failed.status == "failed" and "Unknown field 'gone'" in failed.error


# ─────────────────────────────────────────────────────────────── templates

@pytest.mark.parametrize("key", [t["key"] for t in rb.TEMPLATES])
def test_each_template_runs_on_an_empty_database(db, key):
    hr = person(db, "Hema", "admin")
    res = run(db, hr, rb.TEMPLATE_BY_KEY[key]["definition"], preview=True)
    assert res.total >= 0 and [c.key for c in res.columns]


def test_the_templates_on_sample_data(db):
    s = sample(db)
    t = lambda key: as_dicts(run(db, s.hr, rb.TEMPLATE_BY_KEY[key]["definition"]))  # noqa: E731
    assert t("headcount") == [{"department": None, "site": "Head Office", "count": 1},
                              {"department": "Assembly", "site": "Head Office", "count": 2},
                              {"department": "Assembly", "site": "Plant 2", "count": 1},
                              {"department": "Stores", "site": "Head Office", "count": 1}]
    assert [r["employee_name"] for r in t("joiners_leavers")] == ["Amir", "Ravi"]
    assert t("late_by_department") == [{"department": "Assembly", "count": 1, "count_distinct__employee_id": 1},
                                       {"department": "Stores", "count": 1, "count_distinct__employee_id": 1}]
    assert t("overtime_by_site") == [{"site": "Plant 2", "sum__overtime_hours": 2.0, "count": 1},
                                     {"site": "Head Office", "sum__overtime_hours": 1.0, "count": 1}]
    assert t("leave_by_type") == [{"leave_type": "casual", "sum__days": 2.5, "count": 2},
                                  {"leave_type": "sick", "sum__days": 1.0, "count": 1}]
    assert t("payroll_cost") == [
        {"department": "Assembly", "currency": "INR", "sum__gross": 45000.0, "sum__net": 41400.0, "count": 2},
        {"department": "Stores", "currency": "INR", "sum__gross": 30000.0, "sum__net": 28200.0, "count": 1}]
    assert t("open_tickets") == [{"category": "Payroll", "count": 1}]
    reviews = as_dicts(run(db, s.hr, {"dataset": "reviews", "group_by": [{"field": "final_rating"}],
                                      "aggregates": [{"fn": "count"}, {"fn": "avg", "field": "overall_score"}]}))
    assert reviews == [{"final_rating": 3, "count": 1, "avg__overall_score": 3.1},
                       {"final_rating": 4, "count": 1, "avg__overall_score": 3.8}]
    exp = as_dicts(run(db, s.hr, {"dataset": "expenses", "fields": ["title", "approved_total", "submitted_on"]}))
    assert exp == [{"title": "Taxi", "approved_total": 450.0, "submitted_on": date(2026, 10, 10)}]
    views = rb.templates_view(s.hr)
    assert next(v for v in views if v["key"] == "payroll_cost")["sensitive"] is True


# ─────────────────────────────────────────────────────────────── over HTTP

def test_the_endpoints(db, fake_fs):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.core.database import get_db
    from app.core.dependencies import get_current_user
    from app.routers import report_builder as router
    s = sample(db)
    ours(db)
    who = {"user": s.hr}
    api = FastAPI()
    api.include_router(router.router, prefix="/api")
    api.dependency_overrides[get_db] = lambda: db
    api.dependency_overrides[get_current_user] = lambda: who["user"]
    client = TestClient(api)
    as_ = lambda u: who.update(user=u)  # noqa: E731

    cat = client.get("/api/report-builder/catalogue").json()
    assert [d["key"] for d in cat["datasets"]][:2] == ["employees", "attendance"] and cat["can_build"]
    assert len(client.get("/api/report-builder/templates").json()) == 7

    tpl = rb.TEMPLATE_BY_KEY["headcount"]["definition"]
    p = client.post("/api/report-builder/preview", json={"definition": tpl})
    assert p.status_code == 200 and p.json()["total"] == 4 and p.json()["columns"][2]["key"] == "count"
    bad = client.post("/api/report-builder/preview", json={"definition": {"dataset": "employees", "fields": ["x"]}})
    assert bad.status_code == 422 and bad.json()["detail"][0]["loc"] == ["body", "definition", "fields", 0]

    saved = client.post("/api/report-builder/reports", json={"name": "Headcount", "definition": tpl,
                                                              "template_key": "headcount"})
    assert saved.status_code == 201, saved.text
    rid = saved.json()["id"]
    assert client.post("/api/report-builder/reports", json={"name": "", "definition": tpl}).status_code == 422

    x = client.post("/api/report-builder/run", json={"report_id": rid, "format": "xlsx"})
    assert x.status_code == 200 and x.headers["content-type"] == rb.excel.XLSX
    assert 'filename="Headcount_' in x.headers["content-disposition"] and x.headers["x-report-rows"] == "4"
    load_workbook(io.BytesIO(x.content))
    c = client.post("/api/report-builder/run", json={"definition": {"dataset": "employees", "fields": ["employee_name"]},
                                                     "format": "csv", "name": "People"})
    assert c.status_code == 200 and c.text.lstrip("﻿").startswith("Name")
    runs = db.query(ReportBuilderRun).order_by(ReportBuilderRun.id).all()
    assert [(r.format, r.report_id, r.rows) for r in runs] == [("xlsx", rid, 4), ("csv", None, 5)]
    audits = db.query(AuditLog).filter(AuditLog.action == "report_builder_export").all()
    assert len(audits) == 2 and audits[0].details["format"] == "xlsx" and audits[0].resource_id == str(runs[0].id)

    # share with the manager, who runs it: their team only, logged as a view
    targets = client.get("/api/report-builder/share-targets").json()
    assert {t["name"] for t in targets} >= {"Bala"} and "Ravi" not in {t["name"] for t in targets}
    team = client.post("/api/report-builder/reports", json={"name": "Team", "definition": {
        "dataset": "employees", "fields": ["employee_name", "monthly_salary"]}}).json()
    sh = client.put(f"/api/report-builder/reports/{team['id']}/share", json={"employee_ids": [s.boss.id]})
    assert sh.status_code == 200 and sh.json()["shared_with"][0]["name"] == "Bala"
    as_(s.boss)
    assert client.get("/api/report-builder/catalogue").status_code == 403
    mine = client.get("/api/report-builder/reports").json()
    assert [r["name"] for r in mine["shared"]] == ["Team"] and mine["mine"] == [] and not mine["can_build"]
    v = client.post("/api/report-builder/preview", json={"report_id": team["id"]}).json()
    assert sorted(r[0] for r in v["rows"]) == ["Ravi", "Sita"] and v["masked"] == ["monthly_salary"]
    assert db.query(ReportBuilderRun).filter_by(format="view", run_by=s.boss.id).count() == 1
    assert client.post("/api/report-builder/preview", json={"report_id": team["id"], "definition": tpl}).status_code == 403
    assert client.post("/api/report-builder/preview", json={"report_id": rid}).status_code == 404
    assert client.put(f"/api/report-builder/reports/{team['id']}", json={"name": "Nope"}).status_code == 403
    assert client.post("/api/report-builder/run", json={"report_id": team["id"], "format": "csv"}).status_code == 200
    assert client.get("/api/report-builder/runs").status_code == 403

    # schedule, the run log, a scheduled file to download, a report whose field went away
    as_(s.hr)
    sc = client.put(f"/api/report-builder/reports/{rid}/schedule",
                    json={"frequency": "weekly", "time": "07:30", "recipients": ["ops@x.test"]})
    assert sc.status_code == 200 and sc.json()["schedule"]["frequency"] == "weekly"
    bad_sc = client.put(f"/api/report-builder/reports/{rid}/schedule", json={"frequency": "daily", "recipients": []})
    assert bad_sc.status_code == 422
    log = client.get("/api/report-builder/runs").json()
    assert len(log) == 4 and log[0]["run_by"]["name"] == "Bala"
    rep = db.get(SavedReport, rid)
    sched = rb.send_scheduled(db, rep, datetime(2026, 11, 23, 7, 45))
    assert sched.status in ("not_emailed", "emailed")
    dl = client.get(f"/api/report-builder/runs/{sched.id}/download")
    assert dl.status_code == 200 and dl.content == sched.content
    as_(s.boss)
    assert client.get(f"/api/report-builder/runs/{sched.id}/download").status_code == 404
    as_(s.hr)
    rep.definition = {"dataset": "employees", "fields": ["gone"]}
    db.commit()
    one = client.get(f"/api/report-builder/reports/{rid}").json()
    assert "Unknown field 'gone'" in one["problem"]
    assert client.delete(f"/api/report-builder/reports/{rid}").status_code == 204
    assert client.get(f"/api/report-builder/reports/{rid}").status_code == 404
