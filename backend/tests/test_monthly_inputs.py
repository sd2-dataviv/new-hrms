"""Roadmap 26 G: a month's stored inputs (paid on compute and on every run), the paid-days correction (monthly,
structure, daily; hourly refused; kept within the month; attendance untouched), final months locked, the
compute form saving its bonus, and the sheet (prefill round trip, errors per cell, replace vs screen inputs,
the preview, drafts recomputed through a run of just those people).

    pytest tests/test_monthly_inputs.py -v
"""
from datetime import date, datetime, time
from zoneinfo import ZoneInfo

import pytest
from fastapi import HTTPException

import app.models.pay_inputs  # noqa: F401  (the tables)
import app.models.salary  # noqa: F401
from app.core.langs import LANGS
from app.models.attendance import AttendanceLog
from app.models.compliance import PayDeduction
from app.models.pay_inputs import PayDayAdjustment, PayInput
from app.models.payroll import PayrollRecord, PayrollRun
from app.services import location_service, monthly_inputs as svc, payroll_run, payroll_service
from test_punches import db, make_employee  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit
OCT = [date(2026, 10, d) for d in range(1, 32)]
WORKDAYS = [d for d in OCT if d.weekday() != 6]          # the General shift: Sunday off


@pytest.fixture(autouse=True)
def november(monkeypatch):
    now = datetime(2026, 11, 10, 12, tzinfo=ZoneInfo("Asia/Kolkata"))
    monkeypatch.setattr(location_service, "utc_now", lambda: now.astimezone(ZoneInfo("UTC")))


def work(db, emp, days):
    for d in days:
        db.add(AttendanceLog(employee_id=emp.id, date=d, login_time=datetime.combine(d, time(10)),
                             logout_time=datetime.combine(d, time(19))))
    db.commit()


def people(db):
    hr = make_employee(db, "Hr", role="admin")
    ravi = make_employee(db, "Ravi")
    ravi.monthly_salary, ravi.employee_code = 31_000.0, "E1"
    asha = make_employee(db, "Asha")
    asha.monthly_salary, asha.employee_code = 20_000.0, "E2"
    db.commit()
    return hr, ravi, asha


def oct_pay(db, emp):
    return payroll_service.compute_payroll(db, emp.id, 10, 2026)


# ─────────────────────────────────────────────────────────────── stored inputs in payroll

def test_inputs_are_paid_on_compute_and_on_every_run(db):
    hr, ravi, _ = people(db)
    work(db, ravi, WORKDAYS)
    svc.add_input(db, hr, ravi, 2026, 10, "bonus", 2_000)
    with pytest.raises(HTTPException):
        svc.add_input(db, hr, ravi, 2026, 10, "incentive", 750)        # Phase 7: only from incentive runs
    db.add(PayInput(employee_id=ravi.id, year=2026, month=10, kind="incentive", amount=750, source="screen"))
    db.commit()                                                      # one entered before Phase 7 is still paid
    svc.add_input(db, hr, ravi, 2026, 10, "other", 300, label="Night allowance Oct")
    r = oct_pay(db, ravi)
    assert r.bonus == 2_000 and [i["label"] for i in r.input_items] == ["Incentive", "Night allowance Oct"]
    assert r.gross_salary == 31_000 + 12_400 + 2_000 + 750 + 300
    again = oct_pay(db, ravi)                                        # a Run payroll recomputes with no arguments
    assert again.bonus == 2_000 and again.gross_salary == r.gross_salary


def test_compute_form_bonus_is_kept_for_the_run(db):
    hr, ravi, _ = people(db)
    work(db, ravi, WORKDAYS)
    svc.save_compute_form(db, hr, ravi, 2026, 10, 1_500, 200)
    svc.save_compute_form(db, hr, ravi, 2026, 10, 1_800, 0)          # replaces the form's bonus, keeps the deduction
    assert db.query(PayInput).filter_by(employee_id=ravi.id).one().amount == 1_800
    r = oct_pay(db, ravi)
    assert r.bonus == 1_800 and any(i["label"].startswith("Other") for i in r.deduction_items)
    assert oct_pay(db, ravi).bonus == 1_800


# ─────────────────────────────────────────────────────────────── paid days

def test_paid_days_plus_and_minus_monthly(db):
    hr, ravi, _ = people(db)
    work(db, ravi, WORKDAYS[1:])                                     # 1 Oct missed by the camera
    before = oct_pay(db, ravi)
    assert before.paid_days == 30
    logs = db.query(AttendanceLog).filter_by(employee_id=ravi.id).count()
    svc.set_days(db, hr, ravi, 2026, 10, 1, "Camera missed 1 Oct")
    r = oct_pay(db, ravi)
    assert r.paid_days == 31 and r.basic_salary == 31_000 and r.lop_days == 0
    assert r.paid_days_adjustment == 1 and "Camera missed 1 Oct" in r.paid_days_note
    assert db.query(AttendanceLog).filter_by(employee_id=ravi.id).count() == logs      # attendance untouched
    svc.set_days(db, hr, ravi, 2026, 10, -0.5, "Left early, not punched")
    assert oct_pay(db, ravi).paid_days == 29.5


def test_paid_days_kept_within_the_month(db):
    hr, ravi, _ = people(db)
    work(db, ravi, WORKDAYS)
    svc.set_days(db, hr, ravi, 2026, 10, 3, "Typo")
    r = oct_pay(db, ravi)
    assert r.paid_days == 31 and r.paid_days_adjustment is None and "kept within the month" in r.paid_days_note


def test_paid_days_daily_and_structure(db):
    from app.services import salary_structure
    hr, ravi, asha = people(db)
    ravi.pay_basis, ravi.pay_rate = "daily", 1_000
    db.commit()
    work(db, ravi, WORKDAYS[:-1])
    base = oct_pay(db, ravi).basic_salary
    svc.set_days(db, hr, ravi, 2026, 10, 1, "Worked 31 Oct, not punched")
    assert oct_pay(db, ravi).basic_salary == base + 1_000
    work(db, asha, WORKDAYS[1:])
    salary_structure.ensure_starters(db)
    staff = next(s for s in db.query(salary_structure.SalaryStructure) if s.name.startswith("Staff"))
    salary_structure.assign(db, hr, asha, staff.id, 2026, 10, ctc_annual=300_000)
    svc.set_days(db, hr, asha, 2026, 10, 1, "Camera missed 1 Oct")
    r = oct_pay(db, asha)
    assert r.paid_days == 31 and r.gross_salary == pytest.approx(asha.monthly_salary, abs=0.05)


def test_hourly_refused_and_finals_locked(db):
    hr, ravi, asha = people(db)
    ravi.pay_basis, ravi.pay_rate = "hourly", 150
    db.commit()
    with pytest.raises(HTTPException) as e:
        svc.set_days(db, hr, ravi, 2026, 10, 1, "x camera")
    assert e.value.detail[0]["loc"][-1] == "days"
    work(db, asha, WORKDAYS)
    oct_pay(db, asha).status = "final"
    db.commit()
    for call in (lambda: svc.add_input(db, hr, asha, 2026, 10, "bonus", 100),
                 lambda: svc.set_days(db, hr, asha, 2026, 10, 1, "Camera"),
                 lambda: svc.save_compute_form(db, hr, asha, 2026, 10, 100, 0)):
        with pytest.raises(HTTPException) as e:
            call()
        assert e.value.status_code == 409


def test_add_input_checks(db):
    hr, ravi, _ = people(db)
    with pytest.raises(HTTPException) as e:
        svc.add_input(db, hr, ravi, 2026, 10, "other", 100)
    assert e.value.detail[0]["loc"][-1] == "label"
    with pytest.raises(HTTPException) as e:
        svc.add_input(db, hr, ravi, 2026, 10, "bonus", -5)
    assert e.value.detail[0]["loc"][-1] == "amount"
    with pytest.raises(HTTPException) as e:
        svc.set_days(db, hr, ravi, 2026, 10, 0.3, "Camera")
    assert e.value.detail[0]["loc"][-1] == "days"


# ─────────────────────────────────────────────────────────────── the sheet

def rows(*dicts):
    return [(n + 2, d) for n, d in enumerate(dicts)]


def test_sheet_check_errors_per_cell(db):
    hr, ravi, asha = people(db)
    work(db, ravi, WORKDAYS)
    work(db, asha, WORKDAYS)
    plan = svc.check(db, 2026, 10, rows(
        {"employee_code": "E9", "bonus": 100},
        {"employee_code": "E1", "bonus": "abc"},
        {"employee_code": "E2", "other_earning": 200},
        {"employee_code": "E2", "bonus": 100},
    ))
    cols = {(e["row"], e["column"]) for e in plan.errors}
    assert cols == {(2, "employee_code"), (3, "bonus"), (4, "other_label"), (5, "employee_code")}
    plan = svc.check(db, 2026, 10, rows({"employee_code": "E1", "days": 1}, {"employee_code": "E2", "days": 0.25,
                                                                              "days_reason": "Camera"}))
    assert {(e["row"], e["column"]) for e in plan.errors} == {(2, "days_reason"), (3, "days")}


def test_sheet_apply_replaces_its_own_inputs_and_keeps_screen_ones(db):
    hr, ravi, asha = people(db)
    work(db, ravi, WORKDAYS)
    work(db, asha, WORKDAYS)
    db.add(PayInput(employee_id=ravi.id, year=2026, month=10, kind="incentive", amount=400, source="screen"))
    db.add(PayInput(employee_id=ravi.id, year=2026, month=10, kind="incentive", amount=90, source="sheet"))
    db.commit()                                                      # on screen, and an older sheet's: kept
    plan = svc.check(db, 2026, 10, rows({"employee_code": "E1", "bonus": 1_000, "fine": 50, "days": 1,
                                         "days_reason": "Camera missed 2 Oct"},
                                        {"employee_code": "E2", "other_earning": 300, "other_label": "Night allowance"}))
    assert not plan.errors and plan.view()["preview"][0]["added"] == ["Bonus 1000", "-Fine 50", "Paid days +1"]
    assert set(svc.apply(db, hr, plan)) == {ravi.id, asha.id}
    assert db.query(PayDeduction).filter_by(employee_id=ravi.id, source="sheet").one().amount == 50
    plan2 = svc.check(db, 2026, 10, rows({"employee_code": "E1", "bonus": 1_200}))  # blank fine and days: cleared
    s = plan2.view()["preview"][0]
    assert s["changed"] == ["Bonus 1000 → 1200"] and set(s["cleared"]) == {"Fine", "Paid days"}
    svc.apply(db, hr, plan2)
    kinds = sorted((r.kind, r.source, r.amount) for r in db.query(PayInput).filter_by(employee_id=ravi.id))
    assert kinds == [("bonus", "sheet", 1_200), ("incentive", "screen", 400), ("incentive", "sheet", 90)]
    old = svc.check(db, 2026, 10, rows({"employee_code": "E1", "incentive": 100}))   # an older sheet's column
    assert [e["message"] for e in old.errors] == [svc.INCENTIVE_FROM_RUNS]
    assert db.query(PayDeduction).filter_by(employee_id=ravi.id).count() == 0
    assert db.query(PayDayAdjustment).filter_by(employee_id=ravi.id).count() == 0


def test_template_round_trip_and_register(db):
    hr, ravi, asha = people(db)
    work(db, ravi, WORKDAYS)
    work(db, asha, WORKDAYS)
    svc.apply(db, hr, svc.check(db, 2026, 10, rows({"employee_code": "E1", "bonus": 900, "damage": 120,
                                                    "deduction_note": "Broken tool"})))
    data = svc.template(db, 2026, 10)
    back = {r["employee_code"]: r for _, r in svc.read("inputs.xlsx", data)}
    assert back["E1"]["bonus"] == 900 and back["E1"]["damage"] == 120 and back["E2"]["bonus"] in (None, "")
    again = svc.check(db, 2026, 10, list(svc.read("inputs.xlsx", data)))
    assert not again.errors and all(not (p["_summary"]["added"] or p["_summary"]["changed"] or p["_summary"]["cleared"])
                                    for _, _, p in again.items)
    assert svc.register(db, 2026, 10).startswith(b"PK")


def test_final_rows_refused_and_drafts_recomputed_by_a_run_of_just_them(db):
    hr, ravi, asha = people(db)
    work(db, ravi, WORKDAYS)
    work(db, asha, WORKDAYS)
    oct_pay(db, ravi)
    oct_pay(db, asha).status = "final"
    db.commit()
    plan = svc.check(db, 2026, 10, rows({"employee_code": "E1", "bonus": 700}, {"employee_code": "E2", "bonus": 700}))
    assert [e["row"] for e in plan.errors] == [3]
    changed = svc.apply(db, hr, plan)
    drafts = svc.drafts_to_recompute(db, changed, 2026, 10)
    assert drafts == [ravi.id]
    run = PayrollRun(year=2026, month=10, trigger="inputs", status="running", results=[], only_ids=drafts,
                     created_by=hr.id)
    db.add(run)
    db.commit()
    payroll_run.execute(db, run)
    assert [r["employee_id"] for r in run.results] == [ravi.id]
    assert db.query(PayrollRecord).filter_by(employee_id=ravi.id, month=10).one().bonus == 700


def test_payslip_pdf_shows_inputs(db):
    from app.services import payslip_pdf
    hr, ravi, _ = people(db)
    work(db, ravi, WORKDAYS[1:])
    db.add(PayInput(employee_id=ravi.id, year=2026, month=10, kind="incentive", amount=500, source="screen"))
    db.commit()
    svc.set_days(db, hr, ravi, 2026, 10, 1, "Camera missed 1 Oct")
    r = oct_pay(db, ravi)
    for lang in LANGS:
        assert payslip_pdf.render(r, ravi, None, lang).startswith(b"%PDF")
