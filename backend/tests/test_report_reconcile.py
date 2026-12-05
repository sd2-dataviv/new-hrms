"""Roadmap 35 A: the ready-made pay checks and the payroll statement."""
from datetime import date

import pytest
from fastapi import HTTPException

import app.models.report_builder  # noqa: F401
from app.models.compliance import FinalSettlement
from app.models.exit import ExitCase
from app.models.payout import PayoutBatch, PayoutLine
from app.models.payroll import PayrollRecord
from app.services import report_builder as rb
from app.services import report_reconcile as rr
from app.services.report_engine import MASK

from test_punches import db, make_employee  # noqa: F401  (fixtures)
from test_report_builder import TODAY, as_dicts, fake_fs, person, sample  # noqa: F401

pytestmark = pytest.mark.unit


def go(db, viewer, key, **params):
    return rr.run(db, viewer, key, params, today=TODAY)


def by_code(res):
    return {r["employee_code"]: r for r in as_dicts(res)}


def test_salary_variance_explains_the_change(db):
    s = sample(db)
    rows = by_code(go(db, s.hr, "salary_variance", month="2026-10"))
    ravi = next(e for e in rows.values() if e["employee_name"] == "Ravi")
    assert ravi["prev_net"] == 17000 and ravi["net"] == 18200 and ravi["change"] == 1200
    assert ravi["change_pct"] == round(1200 * 100 / 17000, 1)
    assert rows["E002"]["reasons"] == "New on payroll this month" and rows["E002"]["prev_net"] is None
    big = by_code(go(db, s.hr, "salary_variance", month="2026-10", min_pct=50))
    assert "E001" not in big and "E002" in big                 # 7% is under 50%; new people have no %


def test_bank_against_net(db):
    s = sample(db)
    sita_rec = db.query(PayrollRecord).filter_by(month=10, employee_id=db.query(rb.Employee).filter_by(
        name="Sita").one().id).one()
    amir_rec = db.query(PayrollRecord).filter_by(month=10, employee_id=db.query(rb.Employee).filter_by(
        name="Amir").one().id).one()
    b = PayoutBatch(source="payroll", year=2026, month=10, status="sent", mode="file")
    db.add(b)
    db.flush()
    db.add_all([PayoutLine(batch_id=b.id, record_id=sita_rec.id, employee_id=sita_rec.employee_id, name="Sita",
                           amount=28200, status="paid"),
                PayoutLine(batch_id=b.id, record_id=amir_rec.id, employee_id=amir_rec.employee_id, name="Amir",
                           amount=23200, status="failed")])
    db.commit()
    rows = by_code(go(db, s.hr, "bank_vs_net", month="2026-10"))
    assert rows["E002"]["state"] == "Paid" and rows["E002"]["difference"] == 0
    assert rows["E003"]["state"] == "Failed: pay again" and rows["E003"]["paid"] == 0
    assert rows["E001"]["state"] == "Not in a batch"
    only = by_code(go(db, s.hr, "bank_vs_net", month="2026-10", only_differences=True))
    assert "E002" not in only and "E003" in only


def test_pf_esi_check(db):
    s = sample(db)
    rec = db.query(PayrollRecord).filter_by(month=10, year=2026).all()
    for r in rec:
        r.employee_pf = round(r.basic_salary * 0.12, 2)
        r.esi = 0.0
    rec[0].employee_pf = 5.0
    db.commit()
    res = go(db, s.hr, "pf_esi_wages", month="2026-10")
    rows = by_code(res)
    first = next(r for r in rows.values() if r["employee_pf"] == 5.0)
    assert "PF isn't 12%" in first["check"]
    assert "No ESI under the limit" in rows["E001"]["check"] or rows["E001"]["employee_pf"] == 5.0


def test_headcount_against_payslips(db):
    s = sample(db)
    res = go(db, s.hr, "headcount_vs_payslips", month="2026-10")
    issues = {r["employee_name"]: r["issue"] for r in as_dicts(res)}
    assert issues.get("Hema") == "Employed, no payslip"           # HR herself has none
    assert "Sita" not in issues                                    # employed, final payslip
    assert res.summary["payslips"] == 3


def test_pending_fnf(db):
    s = sample(db)
    amir = db.query(rb.Employee).filter_by(name="Amir").one()
    ravi = db.query(rb.Employee).filter_by(name="Ravi").one()
    fs = FinalSettlement(employee_id=ravi.id, last_working_day=date(2026, 10, 31), total=5000, status="approved")
    db.add(fs)
    db.flush()
    db.add_all([ExitCase(employee_id=amir.id, status="approved", last_day=date(2026, 11, 10)),
                ExitCase(employee_id=ravi.id, status="completed", last_day=date(2026, 10, 31), settlement_id=fs.id)])
    db.commit()
    rows = by_code(go(db, s.hr, "pending_fnf"))
    assert set(rows) == {"E003"} and rows["E003"]["settlement"] == "Not started" and rows["E003"]["days_since"] == 6


def test_payroll_statement_wide_long_and_totals(db):
    s = sample(db)
    res = go(db, s.hr, "payroll_statement", **{"from": "2026-09", "to": "2026-10", "components": ["gross", "net"],
                                               "include_drafts": True})
    rows = by_code(res)
    assert rows["E001"]["m202609__gross"] == 19000 and rows["E001"]["m202610__gross"] == 20000
    assert rows["E001"]["total__gross"] == 39000
    t = dict(zip([c.key for c in res.columns], res.totals))
    assert t["total__gross"] == 19000 + 75000
    finals = by_code(go(db, s.hr, "payroll_statement", **{"from": "2026-09", "to": "2026-10"}))
    assert finals["E001"]["m202609__gross"] is None               # the September draft is left out
    long = go(db, s.hr, "payroll_statement", **{"from": "2026-10", "layout": "long", "components": ["basic"]})
    assert [c.key for c in long.columns][-2:] == ["month", "basic"]
    with pytest.raises(HTTPException) as e:
        go(db, s.hr, "payroll_statement", **{"from": "2025-01", "to": "2026-10"})
    assert e.value.status_code == 422
    with pytest.raises(HTTPException):
        go(db, s.hr, "payroll_statement", components=["nope"])


def test_items_of_the_structure_are_lines(db):
    s = sample(db)
    r = db.query(PayrollRecord).filter_by(month=10, year=2026).first()
    r.earning_items = [{"code": "SPL", "label": "Special allowance", "amount": 1234}]
    db.commit()
    comps = {c["key"]: c["label"] for c in rr.components(db, s.hr, {"from": "2026-10"}, today=TODAY)}
    assert comps["e:SPL"] == "Special allowance"
    res = go(db, s.hr, "payroll_statement", **{"from": "2026-10", "components": ["e:SPL"]})
    assert sorted(v for v in [row[-1] for row in res.rows] if v) == [1234]


def test_hidden_pay_is_masked_and_managers_are_refused(db, fake_fs):
    s = sample(db)
    hari = person(db, "Hari", "admin")
    res = go(db, hari, "salary_variance", month="2026-10")
    assert {r["net"] for r in as_dicts(res)} == {MASK} and "net" in res.masked
    assert res.totals is None or MASK in res.totals
    with pytest.raises(HTTPException) as e:
        go(db, s.boss, "salary_variance")
    assert e.value.status_code == 403


def test_files_for_a_builtin(db):
    s = sample(db)
    res = go(db, s.hr, "payroll_statement", **{"from": "2026-10"})
    for fmt in ("xlsx", "csv", "pdf"):
        content, name, _ = rb.to_file(res, fmt, "Statement", None, TODAY,
                                      about=rr.describe("payroll_statement", {"from": "2026-10"}))
        assert content and name.endswith("." + fmt)
