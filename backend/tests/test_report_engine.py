"""Roadmap 35 A: the QueryBuilder part of the report builder: formulas, a second dataset joined on the groups,
pivot, totals, chart settings, sorting by them, PDF, and saved reports keeping them."""
import io

import pytest
from fastapi import HTTPException
from openpyxl import load_workbook

import app.models.report_builder  # noqa: F401
from app.services import report_builder as rb
from app.services import report_engine as eng

from test_punches import db, make_employee  # noqa: F401  (fixtures)
from test_report_builder import TODAY, as_dicts, errors_of, fake_fs, person, run, sample  # noqa: F401

pytestmark = pytest.mark.unit


def _calc(formula, row, names=None):
    return eng.evaluate(eng.parse(formula, set(names or row)), row)


# ─────────────────────────────────────────────────────────────── formulas

def test_formula_arithmetic_and_functions():
    row = {"a": 10.0, "b": 4.0, "z": 0.0, "n": None}
    assert _calc("a + b * 2", row) == 18
    assert _calc("(a + b) * 2", row) == 28
    assert _calc("-a + 1", row) == -9
    assert _calc("a / z", row) is None                     # no division by zero
    assert _calc("a + n", row) is None
    assert _calc("round(a / 3, 2)", row) == 3.33
    assert _calc("pct(b, a)", row) == 40
    assert _calc("max(a, b) - min(a, b)", row) == 6
    assert _calc("if(a > b, 1, 2)", row) == 1
    assert _calc("coalesce(n, 7)", row) == 7
    assert _calc("abs(b - a)", row) == 6
    from datetime import date
    assert _calc("days(x, y)", {"x": date(2026, 1, 1), "y": date(2026, 1, 31)}) == 30


@pytest.mark.parametrize("text,msg", [
    ("a +", "ends too early"), ("unknown + 1", "Unknown column"), ("drop(a)", "Unknown function"),
    ("round()", "takes"), ("a ; b", "Can't read"), ("", "Write a formula"), ("a" * 301, "At most"),
    ("a b", "Unexpected"),
])
def test_bad_formulas_are_refused(text, msg):
    with pytest.raises(eng.FormulaError) as e:
        eng.parse(text, {"a", "b"})
    assert msg in str(e.value)


# ─────────────────────────────────────────────────────────────── formula columns

def test_a_formula_column_on_grouped_rows_and_the_totals(db):
    s = sample(db)
    res = run(db, s.hr, {"dataset": "payroll", "filters": [{"field": "pay_month", "op": "relative", "value": "last_month"}],
                         "group_by": [{"field": "department"}],
                         "aggregates": [{"fn": "sum", "field": "gross"}, {"fn": "sum", "field": "net"}, {"fn": "count"}],
                         "calc": [{"key": "deduct", "label": "Deducted", "formula": "sum__gross - sum__net"},
                                  {"key": "share", "label": "Net %", "formula": "pct(sum__net, sum__gross)",
                                   "decimals": 1}],
                         "totals": True, "sort": [{"field": "deduct", "dir": "desc"}]})
    rows = as_dicts(res)
    assert {r["department"]: r["deduct"] for r in rows} == {"Assembly": 3600, "Stores": 1800}
    assert rows[0]["department"] == "Assembly"                       # sorted by the formula
    t = dict(zip([c.key for c in res.columns], res.totals))
    assert t["department"] == "Total" and t["sum__gross"] == 75000 and t["count"] == 3
    assert t["deduct"] == 5400                                       # worked out again on the totals
    assert t["share"] == round(69600 * 100 / 75000, 1)
    view = rb.result_view(res, preview=True)
    assert view["totals"][0] == "Total"


def test_a_formula_on_a_masked_amount_is_masked(db, fake_fs):
    s = sample(db)
    hari = person(db, "Hari", "admin")
    d = {"dataset": "employees", "fields": ["employee_name", "monthly_salary"],
         "filters": [{"field": "employee_code", "op": "in", "value": ["E001", "E002"]}],
         "calc": [{"key": "annual", "label": "Yearly", "formula": "monthly_salary * 12", "decimals": 0}]}
    seen = {r["employee_name"]: r["annual"] for r in as_dicts(run(db, s.hr, d))}
    assert seen == {"Ravi": 240000, "Sita": 360000}
    hidden = run(db, hari, d)
    assert {r["annual"] for r in as_dicts(hidden)} == {eng.MASK}
    assert "annual" in hidden.masked


def test_a_formula_must_name_real_columns(db):
    s = sample(db)
    with pytest.raises(HTTPException) as e:
        run(db, s.hr, {"dataset": "employees", "fields": ["employee_name"],
                       "calc": [{"key": "x", "label": "X", "formula": "monthly_salary * 2"}]})
    assert "Unknown column" in errors_of(e)["definition.calc.0.formula"]
    with pytest.raises(HTTPException) as e:
        run(db, s.hr, {"dataset": "employees", "fields": ["employee_name"],
                       "calc": [{"key": "employee_name", "label": "X", "formula": "1"}]})
    assert "already a column" in errors_of(e)["definition.calc.0.key"]


# ─────────────────────────────────────────────────────────────── a second dataset

def _att_vs_pay(how="left"):
    return {"dataset": "attendance",
            "filters": [{"field": "date", "op": "relative", "value": "last_month"},
                        {"field": "present", "op": "is", "value": True}],
            "group_by": [{"field": "employee_code"}, {"field": "date", "bucket": "month"}],
            "aggregates": [{"fn": "count"}],
            "combine": {"how": how, "definition": {
                "dataset": "payroll", "filters": [{"field": "pay_month", "op": "relative", "value": "last_month"}],
                "group_by": [{"field": "employee_code"}, {"field": "pay_month", "bucket": "month"}],
                "aggregates": [{"fn": "sum", "field": "gross"}]}},
            "calc": [{"key": "per_day", "label": "Gross per day present", "formula": "r__sum__gross / count"}],
            "sort": [{"field": "employee_code", "dir": "asc"}]}


def test_two_datasets_joined_on_person_and_month(db):
    s = sample(db)
    res = run(db, s.hr, _att_vs_pay())
    rows = {r["employee_code"]: r for r in as_dicts(res)}
    assert rows["E001"]["count"] == 2 and rows["E001"]["r__sum__gross"] == 20000
    assert rows["E001"]["per_day"] == 10000
    assert rows["E002"]["count"] == 1 and rows["E002"]["r__sum__gross"] == 30000
    labels = {c.key: c.label for c in res.columns}
    assert labels["r__sum__gross"].startswith("Payroll:")
    full = {r["employee_code"] for r in as_dicts(run(db, s.hr, _att_vs_pay("full")))}
    assert {"E001", "E002", "E003"} <= full


def test_the_second_part_must_group_the_same_way(db):
    s = sample(db)
    d = _att_vs_pay()
    d["combine"]["definition"]["group_by"] = [{"field": "employee_code"}]
    with pytest.raises(HTTPException) as e:
        run(db, s.hr, d)
    assert "Group the second part" in errors_of(e)["definition.combine.definition.group_by"]
    d = _att_vs_pay()
    d["group_by"] = []
    d["aggregates"] = [{"fn": "count"}]
    d.pop("calc")
    d["sort"] = []
    with pytest.raises(HTTPException) as e:
        run(db, s.hr, d)
    assert "Group the report first" in errors_of(e)["definition.combine"]


def test_a_manager_cant_join_pay(db):
    s = sample(db)
    saved = rb.create_report(db, s.hr, name="Days and pay", definition=_att_vs_pay())
    rb.share_report(db, s.hr, saved, [s.boss.id], False)
    with pytest.raises(HTTPException) as e:
        rb.execute(db, s.boss, saved.definition, report=saved, today=TODAY)
    assert e.value.status_code == 403


# ─────────────────────────────────────────────────────────────── pivot

def test_a_pivot_with_row_and_column_totals(db):
    s = sample(db)
    res = run(db, s.hr, {"dataset": "attendance", "filters": [{"field": "date", "op": "relative", "value": "last_month"}],
                         "group_by": [{"field": "department"}, {"field": "status"}],
                         "aggregates": [{"fn": "count"}], "pivot": {"column": "status"}, "totals": True})
    labels = [c.label for c in res.columns]
    assert labels[0] == "Department" and "late" in labels and "Total" in labels
    rows = {r[0]: dict(zip(labels, r)) for r in res.rows}
    assert rows["Assembly"]["late"] == 1 and rows["Assembly"]["Total"] == 3
    assert rows["Stores"]["absent"] == 1
    totals = dict(zip(labels, res.totals))
    assert totals["Department"] == "Total" and totals["Total"] == 5


def test_a_pivot_needs_two_groups(db):
    s = sample(db)
    with pytest.raises(HTTPException) as e:
        run(db, s.hr, {"dataset": "attendance", "group_by": [{"field": "status"}], "aggregates": [{"fn": "count"}],
                       "pivot": {"column": "status"}})
    assert "two groups" in errors_of(e)["definition.pivot"]


# ─────────────────────────────────────────────────────────────── totals, chart, files, saving

def test_totals_on_a_plain_list_skip_ids(db):
    s = sample(db)
    res = run(db, s.hr, {"dataset": "payroll", "fields": ["employee_id", "employee_name", "gross"],
                         "filters": [{"field": "pay_month", "op": "relative", "value": "last_month"}], "totals": True})
    t = dict(zip([c.key for c in res.columns], res.totals))
    assert t["gross"] == 75000 and t["employee_id"] is None


def test_chart_settings_are_checked_and_kept(db):
    s = sample(db)
    base = {"dataset": "attendance", "group_by": [{"field": "department"}], "aggregates": [{"fn": "count"}]}
    with pytest.raises(HTTPException) as e:
        run(db, s.hr, {**base, "chart": {"type": "radar"}})
    assert "bar, line, pie" in errors_of(e)["definition.chart"]
    with pytest.raises(HTTPException) as e:
        run(db, s.hr, {**base, "chart": {"type": "bar", "x": "department", "y": ["nope"]}})
    assert "definition.chart.y" in errors_of(e)
    d = rb.validate({**base, "chart": {"type": "bar", "x": "department", "y": ["count"]}})
    assert d["chart"] == {"type": "bar", "x": "department", "y": ["count"]}


def test_files_carry_the_totals_and_pdf_works(db):
    s = sample(db)
    d = {"dataset": "payroll", "fields": ["employee_name", "gross", "net"],
         "filters": [{"field": "pay_month", "op": "relative", "value": "last_month"}], "totals": True}
    res = run(db, s.hr, d)
    content, name, media = rb.to_file(res, "xlsx", "Salary", d, TODAY)
    ws = load_workbook(io.BytesIO(content)).active
    values = [[c.value for c in r] for r in ws.iter_rows()]
    assert any(r[:3] == ["Total", 75000, 69600] for r in values)
    pdf, pname, pmedia = rb.to_file(res, "pdf", "Salary", d, TODAY)
    assert pdf[:4] == b"%PDF" and pname.endswith(".pdf") and pmedia == "application/pdf"


def test_a_saved_report_keeps_its_formulas(db):
    s = sample(db)
    d = _att_vs_pay()
    d["chart"] = {"type": "bar", "x": "employee_code", "y": ["per_day"]}
    r = rb.create_report(db, s.hr, name="Days vs pay", definition=d)
    assert r.definition["calc"][0]["key"] == "per_day"
    assert r.definition["combine"]["definition"]["dataset"] == "payroll"
    assert r.definition["chart"]["y"] == ["per_day"]
    res = rb.execute(db, s.hr, r.definition, report=r, today=TODAY, preview=True)
    assert "per_day" in [c.key for c in res.columns]


def test_a_plain_report_is_unchanged(db):
    s = sample(db)
    res = run(db, s.hr, {"dataset": "employees", "fields": ["employee_name"], "sort": [{"field": "employee_name"}]})
    assert res.totals is None and "Amir" in [r[0] for r in res.rows]
