"""Phase 10 B: the inbox, global search and custom fields.

    pytest tests/test_inbox_custom_fields.py -v
"""
from datetime import date, datetime, timedelta

import pytest
from fastapi import HTTPException

from app.models.custom_field import CustomField
from app.models.leave import LeaveRequest
from app.models.timesheet import AttendanceCorrection
from app.services import bulk_import, custom_fields, inbox
from test_bulk_import import apply as bulk_apply, as_csv
from test_punches import db, make_employee  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit


def fields(db):
    db.add_all([CustomField(key="blood_group", label="Blood group", type="select", options=["A+", "B+", "O+"]),
                CustomField(key="uniform_size", label="Uniform size", type="number", required=True),
                CustomField(key="gate_pass_until", label="Gate pass valid until", type="date"),
                CustomField(key="night_shift_ok", label="Night shift OK", type="boolean", employee_editable=True)])
    db.commit()


def test_custom_values_are_checked_by_type(db):
    fields(db)
    out = custom_fields.clean(db, {"blood_group": "b+", "uniform_size": "42", "gate_pass_until": "2027-03-31",
                                   "night_shift_ok": "yes"}, {}, creating=True)
    assert out == {"blood_group": "B+", "uniform_size": 42, "gate_pass_until": "2027-03-31", "night_shift_ok": True}
    with pytest.raises(HTTPException) as e:
        custom_fields.clean(db, {"blood_group": "Z", "uniform_size": "big", "nope": 1}, {}, creating=True)
    errs = {tuple(x["loc"]): x["msg"] for x in e.value.detail}
    assert errs[("body", "custom", "blood_group")].startswith("One of") and errs[("body", "custom", "nope")] == "Unknown field"
    assert ("body", "custom", "uniform_size") in errs
    with pytest.raises(HTTPException):                                    # required on create
        custom_fields.clean(db, {"blood_group": "A+"}, {}, creating=True)
    # an update changes only what is sent; "" removes
    assert custom_fields.clean(db, {"blood_group": ""}, out) == {k: v for k, v in out.items() if k != "blood_group"}
    # an employee may change only the fields marked for them
    assert custom_fields.clean(db, {"night_shift_ok": "no"}, out, self_service=True)["night_shift_ok"] is False
    with pytest.raises(HTTPException):
        custom_fields.clean(db, {"uniform_size": 40}, out, self_service=True)


def test_bulk_import_fills_custom_fields(db):
    fields(db)
    extra = bulk_import.custom_columns(db, "employees")
    assert [c["key"] for c in extra] == ["custom.blood_group", "custom.gate_pass_until", "custom.night_shift_ok",
                                         "custom.uniform_size"]
    keys = [c["key"] for c in bulk_import.KINDS["employees"]["columns"]] + [c["key"] for c in extra]

    def rows(*data):
        import csv
        import io
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(keys)
        for d in data:
            w.writerow([d.get(k, "") for k in keys])
        return bulk_import.read_rows("employees", "f.csv", buf.getvalue().encode(), extra=extra)
    plan = bulk_import.check(db, "employees", rows(
        {"employee_code": "C1", "name": "Ravi", "custom.blood_group": "o+", "custom.uniform_size": "40"},
        {"employee_code": "C2", "name": "Asha", "custom.uniform_size": "x"},
        {"employee_code": "C3", "name": "Gopal"}))                         # the required field is missing
    v = plan.view()
    assert v["ok_rows"] == 1 and {(e["row"], e["column"]) for e in v["errors"]} == {(3, "Uniform size"), (4, "Uniform size")}
    bulk_apply(db, plan)
    from app.models.employee import Employee
    assert db.query(Employee).filter_by(employee_code="C1").one().custom == {"blood_group": "O+", "uniform_size": 40}
    import io

    from openpyxl import load_workbook
    header = [c.value for c in load_workbook(io.BytesIO(bulk_import.template("employees", extra))).active[3]]
    assert "Blood group" in header and "Uniform size" in header             # the template has the columns


def test_the_inbox_for_a_manager_and_for_hr(db):
    hr = make_employee(db, "Hr", role="admin")
    boss = make_employee(db, "Boss", role="manager")
    mine, other = make_employee(db, "Mine", manager=boss), make_employee(db, "Other")
    day = date(2026, 12, 1)
    for e in (mine, other):
        db.add(LeaveRequest(employee_id=e.id, leave_type="casual", start_date=day, end_date=day, days_requested=1,
                            status="pending", reason="x"))
    db.add(LeaveRequest(employee_id=boss.id, leave_type="casual", start_date=day, end_date=day, days_requested=1,
                        status="pending", reason="own"))                    # never their own
    db.add(AttendanceCorrection(employee_id=mine.id, date=day - timedelta(days=20), reason="Forgot to punch",
                                status="pending", created_at=datetime.utcnow() - timedelta(days=3)))
    db.commit()
    items = inbox.items_for(db, boss)
    assert sorted((i["kind"], i["employee"]["name"]) for i in items) == [("correction", "Mine"), ("leave", "Mine")]
    corr = next(i for i in items if i["kind"] == "correction")
    assert corr["overdue"] is True and items[0] is corr                    # overdue first
    assert [a["path"] for a in corr["actions"]] == [f"/api/attendance/corrections/{corr['id']}/approve",
                                                    f"/api/attendance/corrections/{corr['id']}/reject"]
    # every button the Inbox shows must hit a real route (a wrong path was a 404 in the Chrome round)
    import re
    from app.main import app
    routes = [(m, re.compile("^" + re.sub(r"\{[^}]+\}", r"[^/]+", p) + "$"))
              for p, ops in app.openapi()["paths"].items() for m in ops]
    for i in items:
        for a in i["actions"]:
            assert any(m == a["method"].lower() and rx.match(a["path"]) for m, rx in routes), a
    hr_kinds = [i["employee"]["name"] for i in inbox.items_for(db, hr) if i["kind"] == "leave"]
    assert sorted(hr_kinds) == ["Boss", "Mine", "Other"]
    assert inbox.items_for(db, mine) == []                                 # an employee has nothing to approve


def test_search_shows_people_by_role(db):
    hr = make_employee(db, "Hr", role="admin")
    boss = make_employee(db, "Boss", role="manager")
    ravi = make_employee(db, "Ravikumar", manager=boss)
    ravi.employee_code, ravi.designation = "E77", "Welder"
    stranger = make_employee(db, "Ravindra")
    stranger.employee_code = "E78"
    db.commit()
    by_hr = inbox.search(db, hr, "ravi")
    assert {e["name"] for e in by_hr["employees"]} == {"Ravikumar", "Ravindra"} and all(e["link"] for e in by_hr["employees"])
    by_boss = {e["name"]: e for e in inbox.search(db, boss, "ravi")["employees"]}
    assert by_boss["Ravikumar"]["employee_code"] == "E77" and by_boss["Ravindra"]["employee_code"] is None   # directory only
    assert inbox.search(db, boss, "E77")["employees"][0]["name"] == "Ravikumar"
    assert inbox.search(db, hr, "r") == {"employees": [], "places": []}                                    # 2+ letters
    assert any(p["kind"] == "site" for p in inbox.search(db, hr, "head")["places"])
