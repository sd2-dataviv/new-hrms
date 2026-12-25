"""§66 phase 7: incentive plans: versions by period, eligibility with reasons, exceptions and notes, maker and
approver, approved lines as pay inputs (next open month, outside payroll, corrections), the shop floor's incentive
only from runs, the payslip's explanation, reproducible amounts, the measures sheet.

    pytest tests/test_incentives_p7.py -v
"""
from datetime import date, datetime, time
from decimal import Decimal
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient
from starlette.exceptions import HTTPException

import app.models.salary  # noqa: F401
from app.core import access_areas
from app.core.dependencies import get_current_user
from app.core.errors import AppError
from app.models.attendance import AttendanceLog
from app.models.audit_log import AuditLog
from app.models.department import Department
from app.models.incentive import IncentiveMeasure, IncentiveRun
from app.models.job import PayGrade
from app.models.pay_inputs import PayInput
from app.models.payroll import PayrollRecord, PayrollRun
from app.models.shopfloor import PieceRate, ProductionEntry
from app.routers import incentives as incentive_routes
from app.routers import payroll as payroll_routes
from app.services import incentives as svc
from app.services import location_service, monthly_inputs, payroll_run, payroll_service
from test_file_links_48 import _api
from test_punches import db, make_employee  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit
SEP, OCT, NOV = date(2026, 9, 1), date(2026, 10, 1), date(2026, 11, 1)


@pytest.fixture(autouse=True)
def setup(monkeypatch):
    now = datetime(2026, 11, 10, 12, tzinfo=ZoneInfo("Asia/Kolkata"))
    monkeypatch.setattr(location_service, "utc_now", lambda: now.astimezone(ZoneInfo("UTC")))
    started = []
    monkeypatch.setattr(payroll_run, "start_in_background", lambda run_id, user_id: started.append(run_id))
    return started


def person(db, name, salary=30_000.0, joined=date(2025, 1, 1), dept=None, grade=None):
    e = make_employee(db, name)
    e.monthly_salary, e.employee_code = salary, f"E{name}"
    e.join_date = datetime.combine(joined, time())
    e.department_id = dept.id if dept else None
    e.grade_id = grade.id if grade else None
    db.commit()
    return e


def team(db):
    sales = Department(name="Sales")
    db.add(sales)
    db.commit()
    hr = make_employee(db, "Maker", role="admin")
    hr2 = make_employee(db, "Checker", role="admin")
    hr3 = make_employee(db, "Third", role="admin")
    asha = person(db, "Asha", dept=sales)
    ravi = person(db, "Ravi", dept=sales)
    return SimpleNamespace(hr=hr, hr2=hr2, hr3=hr3, asha=asha, ravi=ravi, sales=sales)


def sales_plan(db, hr, dept, **kw):
    """Everyone in Sales has a 0 measure for September and October unless the test sets one."""
    data = {"name": "Sales Incentive", "code": "SALES", "cadence": "monthly", "effective_from": "2026-07-01",
            "eligibility": {"department_ids": [dept.id]},
            "measures": [{"key": "sales", "name": "Sales", "source": "sheet", "unit": "INR"}],
            "formula": {"parts": [{"kind": "percent", "measure": "sales", "percent": 2}]}, **kw}
    plan = svc.save_plan(db, hr, data)
    for e in db.query(svc.Employee).filter(svc.Employee.department_id == dept.id):
        for start in (SEP, OCT):
            for m in plan.versions[0].measures:
                if m["source"] == "sheet":
                    measure(db, plan, e, start, 0, m["key"])
    return plan


def measure(db, plan, emp, start, value, key="sales"):
    row = db.query(IncentiveMeasure).filter_by(plan_id=plan.id, period_start=start, employee_id=emp.id,
                                               measure_key=key).first()
    if row is None:
        db.add(IncentiveMeasure(plan_id=plan.id, period_start=start, employee_id=emp.id, measure_key=key,
                                value=Decimal(str(value))))
    else:
        row.value = Decimal(str(value))
    db.commit()


def line_of(run, emp):
    return next(ln for ln in run.lines if ln.employee_id == emp.id)


def approved(db, run, maker, checker):
    svc.submit(db, maker, run)
    return svc.approve(db, checker, run)


def code_of(e) -> str:
    return getattr(e.value, "code", None)


# ─────────────────────────────────────────────────────────────── I1 versions

def test_the_version_in_force_on_the_period_start_is_used_and_locked_when_approved(db):
    t = team(db)
    plan = sales_plan(db, t.hr, t.sales)
    svc.add_version(db, t.hr, plan, {"effective_from": "2026-10-01",
                                     "formula": {"parts": [{"kind": "percent", "measure": "sales", "percent": 5}]}})
    for start in (SEP, OCT):
        measure(db, plan, t.asha, start, 100_000)
    sep = svc.create_run(db, t.hr, plan, {"period_start": SEP})
    octo = svc.create_run(db, t.hr, plan, {"period_start": OCT})
    assert sep.version.version == 1 and Decimal(line_of(sep, t.asha).amount) == Decimal("2000")
    assert octo.version.version == 2 and Decimal(line_of(octo, t.asha).amount) == Decimal("5000")
    assert (sep.pay_year, sep.pay_month) == (2026, 10)
    for when in ("2026-10-01", "2026-09-01"):
        with pytest.raises(AppError) as e:
            svc.add_version(db, t.hr, plan, {"effective_from": when})
        assert code_of(e) == "version_overlaps"
    with pytest.raises(HTTPException) as e:
        svc.add_version(db, t.hr, plan, {"effective_from": "2026-11-15"})
    assert e.value.status_code == 422                                     # not a period's first day
    with pytest.raises(AppError) as e:
        svc.create_run(db, t.hr, plan, {"period_start": SEP})
    assert code_of(e) == "run_exists"
    approved(db, sep, t.hr, t.hr2)
    v1 = plan.versions[0]
    assert v1.locked_at is not None
    with pytest.raises(AppError) as e:
        svc.save_version(db, t.hr, v1, {"budget": 5000})
    assert code_of(e) == "version_locked"
    svc.save_version(db, t.hr, plan.versions[1],
                     {"formula": {"parts": [{"kind": "percent", "measure": "sales", "percent": 4}]}})
    with pytest.raises(AppError) as e:
        svc.submit(db, t.hr, octo)
    assert code_of(e) == "recalculate_first"
    svc.calculate(db, t.hr, octo)
    assert Decimal(line_of(octo, t.asha).amount) == Decimal("4000")
    assert svc.submit(db, t.hr, octo).status == "submitted"


# ─────────────────────────────────────────────────────────────── I2 eligibility

def test_people_outside_the_rules_get_no_amount_and_the_reason(db):
    t = team(db)
    g1, g2 = PayGrade(name="G1", currency="INR"), PayGrade(name="G2", currency="INR")
    ops = Department(name="Operations")
    db.add_all([g1, g2, ops])
    db.commit()
    for e in (t.asha, t.ravi):
        e.grade_id = g1.id
    t.ravi.employment_status = "notice"
    meena = person(db, "Meena", dept=ops, grade=g1)
    neha = person(db, "Neha", dept=t.sales, grade=g1, joined=date(2026, 8, 1))
    om = person(db, "Om", dept=t.sales, grade=g2)
    db.commit()
    plan = sales_plan(db, t.hr, t.sales, eligibility={"grade_ids": [g1.id], "department_ids": [t.sales.id],
                                                      "min_service_months": 6})
    for e in (t.asha, t.ravi, meena, neha, om):
        measure(db, plan, e, SEP, 50_000)
    run = svc.create_run(db, t.hr, plan, {"period_start": SEP})
    why = {ln.employee_id: (ln.eligible, ln.why_not, Decimal(ln.amount)) for ln in run.lines}
    assert why[t.asha.id] == (True, None, Decimal("1000"))
    assert why[t.ravi.id] == (False, "On notice", Decimal("0"))
    assert why[meena.id] == (False, "Not in Sales", Decimal("0"))
    assert why[neha.id][:2] == (False, "1 months' service on 30 Sep 2026, needs 6")
    assert why[om.id][:2] == (False, "Not in grade G1")
    assert why[t.hr.id][0] is False                                       # HR outside the department
    assert run.count == 1 and Decimal(run.total) == Decimal("1000")


# ─────────────────────────────────────────────────────────────── I3 exceptions

def test_exceptions_are_flagged_and_need_a_note_before_approval(db):
    t = team(db)
    kiran = person(db, "Kiran", dept=t.sales, joined=date(2026, 9, 16))
    plan = sales_plan(db, t.hr, t.sales, budget=1500,
                      formula={"parts": [{"kind": "percent", "measure": "sales", "percent": 2}], "cap": 1500})
    vikram = person(db, "Vikram", dept=t.sales)                           # no sales figure
    measure(db, plan, t.asha, SEP, 100_000)
    measure(db, plan, t.ravi, SEP, 10_000)
    measure(db, plan, kiran, SEP, 60_000)
    run = svc.create_run(db, t.hr, plan, {"period_start": SEP})
    a, k, v = line_of(run, t.asha), line_of(run, kiran), line_of(run, vikram)
    assert (Decimal(a.raw_amount), Decimal(a.amount), a.flags) == (Decimal("2000"), Decimal("1500"), ["above_cap"])
    assert Decimal(k.amount) == Decimal("600") and k.flags == ["joiner"] and k.base["days"] == 15
    assert v.flags == ["no_data"] and Decimal(v.amount) == 0
    assert run.exceptions == 3 and run.over_budget
    with pytest.raises(AppError) as e:
        svc.submit(db, t.hr, run)
    assert code_of(e) == "exceptions_need_note" and "Asha" in e.value.detail
    for ln in (a, k, v):
        svc.change_line(db, t.hr, ln, {"note": "Checked with the sales head"})
    with pytest.raises(AppError) as e:
        svc.submit(db, t.hr, run)
    assert "budget" in e.value.detail
    with pytest.raises(HTTPException) as e:
        svc.change_line(db, t.hr, a, {"amount": 1800})
    assert e.value.status_code == 422                                     # a new amount needs its reason
    svc.change_line(db, t.hr, a, {"amount": 1800, "note": "Cap waived by the CFO"})
    assert "changed" in a.flags and a.changed_by == t.hr.id
    svc.calculate(db, t.hr, run)                                          # kept on recalculation
    a = line_of(run, t.asha)
    assert Decimal(a.amount) == Decimal("1800") and a.note == "Cap waived by the CFO"
    assert svc.submit(db, t.hr, run, note="Over budget: approved by the CFO").status == "submitted"


def test_a_maker_cannot_change_their_own_line(db):
    t = team(db)
    t.hr.department_id = t.sales.id
    db.commit()
    plan = sales_plan(db, t.hr, t.sales)
    measure(db, plan, t.hr, SEP, 10_000)
    run = svc.create_run(db, t.hr, plan, {"period_start": SEP})
    with pytest.raises(HTTPException) as e:
        svc.change_line(db, t.hr, line_of(run, t.hr), {"amount": 9999, "note": "for me"})
    assert e.value.status_code == 403


# ─────────────────────────────────────────────────────────────── I4 maker and approver

def test_the_maker_cannot_approve_and_the_approvers_own_line_waits(db):
    t = team(db)
    t.hr2.department_id = t.sales.id
    auditor = make_employee(db, "Audrey", role="admin")
    auditor.hr_role = "auditor"
    db.commit()
    plan = sales_plan(db, t.hr, t.sales)
    measure(db, plan, t.asha, SEP, 100_000)
    measure(db, plan, t.hr2, SEP, 50_000)
    run = svc.create_run(db, t.hr, plan, {"period_start": SEP})
    svc.submit(db, t.hr, run)
    assert [i["kind"] for i in svc.inbox_items(db, t.hr2)] == ["incentive_run"] and svc.inbox_items(db, t.hr) == []
    with pytest.raises(AppError) as e:
        svc.approve(db, t.hr, run)
    assert code_of(e) == "maker_cannot_approve" and e.value.status_code == 403
    with pytest.raises(HTTPException) as e:
        svc.approve(db, auditor, run)
    assert e.value.status_code == 403
    svc.approve(db, t.hr2, run)
    mine, asha = line_of(run, t.hr2), line_of(run, t.asha)
    assert run.status == "approved" and mine.status == "held_back" and mine.pay_input_id is None
    assert asha.status == "approved" and db.get(PayInput, asha.pay_input_id).amount == 2000.0
    for who in (t.hr2, t.hr):
        with pytest.raises(HTTPException) as e:
            svc.approve_line(db, who, mine)
        assert e.value.status_code == 403
    assert [i["kind"] for i in svc.inbox_items(db, t.hr3)] == ["incentive_line"]
    svc.approve_line(db, t.hr3, mine)
    assert mine.status == "approved" and db.get(PayInput, mine.pay_input_id).amount == 1000.0
    assert {a.action for a in db.query(AuditLog)} >= {"incentive_run_approved", "incentive_line_approved"}


def test_a_returned_run_goes_back_to_the_maker(db):
    t = team(db)
    plan = sales_plan(db, t.hr, t.sales)
    measure(db, plan, t.asha, SEP, 100_000)
    run = svc.create_run(db, t.hr, plan, {"period_start": SEP})
    svc.submit(db, t.hr, run)
    with pytest.raises(HTTPException):
        svc.return_run(db, t.hr2, run, "")
    svc.return_run(db, t.hr2, run, "Use the corrected sales file")
    assert run.status == "returned" and run.return_note == "Use the corrected sales file"
    measure(db, plan, t.asha, SEP, 120_000)
    svc.calculate(db, t.hr, run)
    assert Decimal(line_of(run, t.asha).amount) == Decimal("2400")
    assert svc.submit(db, t.hr, run).status == "submitted" and run.return_note is None


# ─────────────────────────────────────────────────────────────── I5 to payroll

def work(db, emp, month: date):
    d = month
    while d.month == month.month:
        if d.weekday() != 6:
            db.add(AttendanceLog(employee_id=emp.id, date=d, login_time=datetime.combine(d, time(10)),
                                 logout_time=datetime.combine(d, time(19))))
        d = date.fromordinal(d.toordinal() + 1)
    db.commit()


def test_approved_lines_become_pay_inputs_and_drafts_are_computed_again(db, setup):
    t = team(db)
    om = person(db, "Om", dept=t.sales)
    om.last_working_day, om.is_active = date(2026, 9, 20), False
    db.commit()
    plan = sales_plan(db, t.hr, t.sales)
    for e, v in ((t.asha, 100_000), (t.ravi, 100_000), (om, 50_000)):
        measure(db, plan, e, SEP, v)
    for e in (t.asha, t.ravi):
        work(db, e, OCT)
    payroll_service.compute_payroll(db, t.asha.id, 10, 2026, computed_by=t.hr.id)
    ravi_oct = payroll_service.compute_payroll(db, t.ravi.id, 10, 2026, computed_by=t.hr.id)
    ravi_oct.status = "final"
    db.commit()
    run = svc.create_run(db, t.hr, plan, {"period_start": SEP})
    assert line_of(run, om).flags == ["leaver", "no_open_month"]
    assert db.query(PayInput).filter_by(source="incentive").count() == 0         # nothing before approval
    for ln in run.lines:
        if ln.flags:
            svc.change_line(db, t.hr, ln, {"note": "Left in September: pay with the F&F"})
    approved(db, run, t.hr, t.hr2)
    pi = {p.employee_id: p for p in db.query(PayInput).filter_by(source="incentive")}
    assert (pi[t.asha.id].year, pi[t.asha.id].month, pi[t.asha.id].kind) == (2026, 10, "incentive")
    assert pi[t.asha.id].label == "Sales Incentive Sep 2026" and pi[t.asha.id].amount == 2000.0
    assert (pi[t.ravi.id].year, pi[t.ravi.id].month) == (2026, 11)              # October already final
    assert om.id not in pi and line_of(run, om).status == "outside_payroll"
    recompute = db.get(PayrollRun, setup[-1])
    assert recompute.trigger == "inputs" and recompute.only_ids == [t.asha.id]
    rec = payroll_service.compute_payroll(db, t.asha.id, 10, 2026, computed_by=t.hr.id)
    item = next(i for i in rec.input_items if i["kind"] == "incentive")
    assert item["source"] == "incentive" and item["amount"] == 2000.0
    with pytest.raises(HTTPException) as e:
        monthly_inputs.add_input(db, t.hr, t.asha, 2026, 10, "incentive", 500)
    assert e.value.status_code == 422
    for call in (lambda: monthly_inputs.update_input(db, t.hr, pi[t.asha.id], {"amount": 1}),
                 lambda: monthly_inputs.delete_input(db, t.hr, pi[t.asha.id])):
        with pytest.raises(HTTPException) as e:
            call()
        assert e.value.status_code == 409


def test_a_correction_run_pays_the_difference_and_takes_back_with_a_negative_input(db):
    t = team(db)
    plan = sales_plan(db, t.hr, t.sales)
    measure(db, plan, t.asha, SEP, 100_000)
    measure(db, plan, t.ravi, SEP, 100_000)
    approved(db, svc.create_run(db, t.hr, plan, {"period_start": SEP}), t.hr, t.hr2)
    measure(db, plan, t.asha, SEP, 150_000)
    measure(db, plan, t.ravi, SEP, 50_000)
    fix = svc.create_run(db, t.hr, plan, {"period_start": SEP, "kind": "correction"})
    a, r = line_of(fix, t.asha), line_of(fix, t.ravi)
    assert (Decimal(a.amount), a.base["before"]) == (Decimal("1000"), "2000")
    assert Decimal(r.amount) == Decimal("-1000") and "negative" in r.flags
    svc.change_line(db, t.hr, r, {"note": "Sales returned in October"})
    approved(db, fix, t.hr, t.hr2)
    amounts = sorted(p.amount for p in db.query(PayInput).filter_by(employee_id=t.ravi.id, source="incentive"))
    assert amounts == [-1000.0, 2000.0]
    assert "(correction)" in db.get(PayInput, r.pay_input_id).label


# ─────────────────────────────────────────────────────────────── the shop floor

def test_the_production_incentive_is_paid_only_from_an_approved_run(db):
    t = team(db)
    worker = person(db, "Worker")
    piece = person(db, "Piecer")
    piece.pay_basis = "piece"
    op = PieceRate(code="CUT", name="Cutting", rate=2.0, target_per_day=100, incentive_rate=2.0)
    db.add(op)
    db.commit()
    for e in (worker, piece):
        work(db, e, OCT)
        db.add(ProductionEntry(employee_id=e.id, date=date(2026, 10, 5), piece_rate_id=op.id, quantity=150,
                               rate=2.0, target_per_day=100, incentive_rate=2.0))
    db.commit()
    rec = payroll_service.compute_payroll(db, worker.id, 10, 2026, computed_by=t.hr.id)
    assert not rec.production_pay and any("Production Incentive run" in w for w in rec.warnings)
    assert payroll_service.compute_payroll(db, piece.id, 10, 2026).production_pay == 300.0   # piece pay stays
    plan = svc.save_plan(db, t.hr, {"name": "Production Incentive", "code": "PROD", "kind": "production",
                                    "effective_from": "2026-07-01"})
    run = svc.create_run(db, t.hr, plan, {"period_start": OCT, "pay_year": 2026, "pay_month": 10})
    ln = line_of(run, worker)
    assert Decimal(ln.amount) == Decimal("100") and ln.measures["_above"] == "50"
    assert not line_of(run, piece).eligible
    rec.production_pay = 100.0                                            # computed before the switch
    db.commit()
    with pytest.raises(AppError) as e:
        payroll_run.finalise(db, [rec.id], t.hr2, early=True)
    assert code_of(e) == "production_moved"
    approved(db, run, t.hr, t.hr2)
    rec = payroll_service.compute_payroll(db, worker.id, 10, 2026, computed_by=t.hr.id)
    assert not any("Production Incentive run" in w for w in rec.warnings)
    assert next(i for i in rec.input_items if i["kind"] == "incentive")["amount"] == 100.0


# ─────────────────────────────────────────────────────────────── I7 the payslip, reproducible amounts

def test_the_payslip_explains_the_incentive_to_its_employee_only(db):
    t = team(db)
    plan = sales_plan(db, t.hr, t.sales)
    measure(db, plan, t.asha, SEP, 100_000)
    run = svc.create_run(db, t.hr, plan, {"period_start": SEP})
    assert svc.reproduce(db, run) == []
    sha = run.inputs_sha256
    svc.calculate(db, t.hr, run)
    assert run.inputs_sha256 == sha                                       # the same inputs, the same hash
    approved(db, run, t.hr, t.hr2)
    work(db, t.asha, OCT)
    rec = payroll_service.compute_payroll(db, t.asha.id, 10, 2026, computed_by=t.hr.id)
    rec.status = "final"
    db.commit()
    who = {"u": t.asha}
    api = _api(db, payroll_routes.router)
    api.dependency_overrides[get_current_user] = lambda: who["u"]
    c = TestClient(api)
    got = c.get(f"/api/payroll/record/{rec.id}/incentives").json()["incentives"]
    assert len(got) == 1 and got[0]["plan"] == "Sales Incentive" and got[0]["period"] == "Sep 2026"
    assert got[0]["measures"] == [{"key": "sales", "name": "Sales", "unit": "INR", "source": "sheet",
                                   "value": "100000"}]
    assert got[0]["parts"][0]["kind"] == "percent" and got[0]["parts"][0]["amount"] == "2000"
    who["u"] = t.ravi
    assert c.get(f"/api/payroll/record/{rec.id}/incentives").status_code in (403, 404)


# ─────────────────────────────────────────────────────────────── slabs, ratings and the multiplier

def test_slabs_ratings_and_the_multiplier(db):
    from app.models.performance import ReviewCycle, ReviewForm, ReviewTemplate
    t = team(db)
    tpl = ReviewTemplate(name="Annual", scale=[{"value": i, "label": str(i)} for i in range(1, 6)])
    db.add(tpl)
    db.commit()
    cyc = ReviewCycle(name="FY26", period_start=date(2025, 4, 1), period_end=date(2026, 3, 31), template_id=tpl.id,
                      manager_due=date(2026, 4, 30), status="released")
    db.add(cyc)
    db.commit()
    db.add(ReviewForm(cycle_id=cyc.id, employee_id=t.asha.id, template_id=tpl.id, final_rating=4,
                      released_at=datetime(2026, 5, 1)))
    db.commit()
    plan = sales_plan(db, t.hr, t.sales, code="SLAB", measures=[
        {"key": "sales", "name": "Sales", "source": "sheet"}, {"key": "rating", "name": "Rating", "source": "review"}],
        formula={"parts": [{"kind": "slabs", "measure": "sales", "target": 100_000, "base": "fixed", "amount": 10_000,
                            "slabs": [{"from": 80, "pay": 50}, {"from": 100, "pay": 100}, {"from": 120, "pay": 150}]},
                           {"kind": "rating", "measure": "rating", "base": "salary",
                            "table": {"1": 0, "2": 0, "3": 5, "4": 10, "5": 15}}],
                 "multiplier": {"measure": "rating", "table": {"1": 0, "2": 0.5, "3": 1, "4": 1.2, "5": 1.5}}})
    measure(db, plan, t.asha, SEP, 110_000)
    measure(db, plan, t.ravi, SEP, 130_000)
    run = svc.create_run(db, t.hr, plan, {"period_start": SEP})
    a, r = line_of(run, t.asha), line_of(run, t.ravi)
    # Asha: 110 % -> 100 % of 10,000; rating 4 -> 10 % of 30,000; (10,000 + 3,000) x 1.2
    assert Decimal(a.amount) == Decimal("15600") and a.base["parts"][0]["achieved"] == "110"
    assert Decimal(r.amount) == 0 and r.flags == ["no_data"]               # no released rating
    with pytest.raises(HTTPException):
        sales_plan(db, t.hr, t.sales, code="BAD", formula={"parts": [{"kind": "rating", "measure": "sales"}]})


# ─────────────────────────────────────────────────────────────── the sheet, the API, the access rules

def test_the_measures_sheet_is_checked_before_anything_is_saved(db):
    t = team(db)
    plan = sales_plan(db, t.hr, t.sales)
    data, name = svc.template(db, plan, SEP)
    assert data[:2] == b"PK" and name == "Incentive_SALES_2026_09.xlsx"
    bad = b"Employee code,Name,Sales\nEAsha,Asha,1200\nNOPE,,5\nERavi,Ravi,lots\n"
    res = svc.check(db, plan, SEP, "m.csv", bad)
    assert res["ok_rows"] == 1 and {e["row"] for e in res["errors"]} == {3, 4}

    def sep():
        return {m.employee_id: Decimal(m.value) for m in db.query(IncentiveMeasure).filter_by(period_start=SEP)}
    with pytest.raises(HTTPException) as e:
        svc.apply(db, t.hr, plan, SEP, "m.csv", bad)
    assert e.value.status_code == 422 and sep() == {t.asha.id: 0, t.ravi.id: 0}
    svc.apply(db, t.hr, plan, SEP, "m.csv", b"Employee code,Name,Sales\nEAsha,Asha,1200\nERavi,Ravi,800\n")
    assert sep() == {t.asha.id: 1200, t.ravi.id: 800}
    svc.apply(db, t.hr, plan, SEP, "m.csv", b"Employee code,Name,Sales\nERavi,Ravi,\n")    # blank clears
    assert sep() == {t.asha.id: 1200}


def test_the_api_and_the_approve_switch(db):
    t = team(db)
    who = {"u": t.hr}
    api = _api(db, incentive_routes.router)
    api.dependency_overrides[get_current_user] = lambda: who["u"]
    c = TestClient(api)
    r = c.post("/api/incentives/plans", json={
        "name": "Sales Incentive", "code": "sales", "effective_from": "2026-07-01",
        "eligibility": {"department_ids": [t.sales.id]},
        "measures": [{"key": "sales", "name": "Sales", "source": "sheet"}],
        "formula": {"parts": [{"kind": "per_unit", "measure": "sales", "threshold": 1000, "rate": 0.5}]}})
    assert r.status_code == 201, r.text
    plan = r.json()
    assert plan["code"] == "SALES" and plan["versions"][0]["formula"]["parts"][0]["rate"] == "0.5"
    measure(db, db.get(svc.IncentivePlan, plan["id"]), t.asha, SEP, 5000)
    measure(db, db.get(svc.IncentivePlan, plan["id"]), t.ravi, SEP, 0)
    run = c.post("/api/incentives/runs", json={"plan_id": plan["id"], "period_start": "2026-09-01"}).json()
    asha = next(x for x in run["lines"] if x["employee_id"] == t.asha.id)
    assert asha["amount"] == "2000" and run["status"] == "draft"
    assert c.post(f"/api/incentives/runs/{run['id']}/submit", json={}).json()["status"] == "submitted"
    r = c.post(f"/api/incentives/runs/{run['id']}/approve")
    assert r.status_code == 403 and r.json()["code"] == "maker_cannot_approve"
    who["u"] = t.hr2
    got = c.get(f"/api/incentives/runs/{run['id']}").json()
    assert got["can_approve"] and c.post(f"/api/incentives/runs/{run['id']}/approve").json()["status"] == "approved"
    assert access_areas.need("POST", "/api/incentives/runs/5/approve") == ("payroll", "change", "approve")
    assert access_areas.need("GET", "/api/incentives/plans") == ("payroll", "view", None)
    assert db.query(IncentiveRun).count() == 1
