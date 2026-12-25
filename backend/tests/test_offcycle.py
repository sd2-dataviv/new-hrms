"""Roadmap 26 E: off-cycle payslips besides the regular one: lump-sum TDS (with minus without) and the regular
month counting it, PF only on arrears of PF wages within the ceiling, no PT / deductions; expense claims and
arrears paid once (record stamps, removal releases them); final / reopen; the month's ECR / ESIC / journal add
it, the month's bank file doesn't; the statement sums the month.

    pytest tests/test_offcycle.py -v
"""
from datetime import date, datetime, time
from zoneinfo import ZoneInfo

import pytest
from fastapi import HTTPException

import app.models.pay_inputs  # noqa: F401
import app.models.salary  # noqa: F401
from app.models.attendance import AttendanceLog
from app.models.compliance import EmployeeStatutory
from app.models.expense import ExpenseClaim
from app.models.payroll import PayrollRecord
from app.services import job_changes, location_service, offcycle, payroll_service, statutory_files
from test_punches import db, make_employee  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit
OCT = [date(2026, 10, d) for d in range(1, 32)]
WORKDAYS = [d for d in OCT if d.weekday() != 6]


@pytest.fixture(autouse=True)
def november(monkeypatch, tmp_path):
    now = datetime(2026, 11, 10, 12, tzinfo=ZoneInfo("Asia/Kolkata"))
    monkeypatch.setattr(location_service, "utc_now", lambda: now.astimezone(ZoneInfo("UTC")))
    monkeypatch.setattr(job_changes, "today", lambda: date(2026, 11, 10))
    monkeypatch.setattr(job_changes, "_send", lambda db, emp, text: None)
    monkeypatch.setattr(job_changes, "make_letter", lambda db, emp, jc, hr, request=None: None)


def work(db, emp, days):
    for d in days:
        db.add(AttendanceLog(employee_id=emp.id, date=d, login_time=datetime.combine(d, time(10)),
                             logout_time=datetime.combine(d, time(19))))
    db.commit()


def people(db, salary=60_000.0):
    hr = make_employee(db, "Hr", role="admin")
    ravi = make_employee(db, "Ravi")
    ravi.monthly_salary, ravi.employee_code = salary, "E1"
    db.add(EmployeeStatutory(employee_id=ravi.id, uan="100200300401", bank_account="00011", bank_ifsc="HDFC0000001",
                             payment_mode="bank"))
    db.commit()
    work(db, ravi, WORKDAYS)
    return hr, ravi


def run_of(db, hr, kind, label="Diwali bonus 2026", day=date(2026, 10, 20)):
    return offcycle.create_run(db, hr, {"kind": kind, "label": label, "pay_date": day})


def test_bonus_offcycle_and_the_regular_month(db):
    hr, ravi = people(db, 100_000)                                   # 16.8 L a year: over the 12 L rebate
    regular_before = payroll_service.calculate(db, ravi, 10, 2026)[0]["tds"]
    run = run_of(db, hr, "bonus")
    out = offcycle.add_people(db, hr, run, [{"employee_id": ravi.id, "amount": 500_000}])
    assert out["added"] == 1 and not out["errors"]
    rec = db.query(PayrollRecord).filter_by(offcycle_id=run.id).one()
    assert rec.run_kind == "off_cycle" and rec.gross_salary == 500_000 and rec.label == "Diwali bonus 2026"
    assert rec.employee_pf == 0 and rec.professional_tax == 0 and rec.esi == 0          # not PF wages; over ESI limit
    assert rec.tds > 0 and rec.net_salary == round(500_000 - rec.tds, 2)   # (Oct-Mar here: no Apr-Sep payslips)
    reg = payroll_service.compute_payroll(db, ravi.id, 10, 2026)                        # the regular one still exists
    assert reg.run_kind == "regular" and reg.bonus == 0
    assert db.query(PayrollRecord).filter_by(employee_id=ravi.id, month=10).count() == 2
    assert reg.tds <= regular_before + 0.01                                             # counts the bonus TDS taken


def test_percent_bonus_and_checks(db):
    hr, ravi = people(db)
    run = run_of(db, hr, "bonus")
    out = offcycle.add_people(db, hr, run, [{"employee_id": ravi.id, "percent": 50}, {"employee_id": ravi.id, "amount": 1},
                                            {"employee_id": hr.id, "amount": 10}])
    assert out["added"] == 1 and len(out["errors"]) == 2
    assert db.query(PayrollRecord).filter_by(offcycle_id=run.id).one().gross_salary == 60_000 * 1.4 * 0.5
    corr = run_of(db, hr, "correction", "Missed night shifts Sep")
    out = offcycle.add_people(db, hr, corr, [{"employee_id": ravi.id, "amount": 900}])
    assert out["errors"][0]["message"] == "What the correction is for"
    with pytest.raises(HTTPException) as e:
        offcycle.create_run(db, hr, {"kind": "bonus", "label": "x", "pay_date": date(2026, 10, 1)})
    assert e.value.detail[0]["loc"][-1] == "label"


def test_expense_claims_now_paid_once(db):
    hr, ravi = people(db)
    c = ExpenseClaim(employee_id=ravi.id, title="Site visit", currency="INR", status="approved", total=2_400,
                     payable=2_400, hr_at=datetime(2026, 10, 15))
    db.add(c)
    db.commit()
    run = run_of(db, hr, "reimbursement", "Claims Oct (now)")
    offcycle.add_people(db, hr, run, [{"employee_id": ravi.id}])
    rec = db.query(PayrollRecord).filter_by(offcycle_id=run.id).one()
    assert rec.reimbursement == 2_400 and rec.gross_salary == 0 and rec.net_salary == 2_400
    db.refresh(c)
    assert c.offcycle_record_id == rec.id
    reg = payroll_service.compute_payroll(db, ravi.id, 10, 2026)
    assert not reg.reimbursement                                                        # never twice
    offcycle.finalise_run(db, hr, run)
    db.refresh(c)
    assert c.status == "paid"
    offcycle.reopen_run(db, hr, run)
    db.refresh(c)
    assert c.status == "approved"
    offcycle.remove_person(db, hr, run, rec)
    db.refresh(c)
    assert c.offcycle_record_id is None
    assert payroll_service.compute_payroll(db, ravi.id, 10, 2026).reimbursement == 2_400   # back in the month


def test_arrears_now_pf_within_the_ceiling(db):
    hr, ravi = people(db, 20_000)
    oct_rec = payroll_service.compute_payroll(db, ravi.id, 10, 2026)
    oct_rec.status = "final"
    db.commit()
    jc = job_changes.propose(db, hr, ravi, "pay_change", date(2026, 10, 1), {"monthly_salary": 30_000})
    job_changes.approve(db, hr, jc)
    assert jc.arrears_total == 14_000                                                   # 10,000 basic + 4,000 HRA
    run = run_of(db, hr, "arrears", "Arrears Oct now", date(2026, 11, 15))
    offcycle.add_people(db, hr, run, [{"employee_id": ravi.id}])
    rec = db.query(PayrollRecord).filter_by(offcycle_id=run.id).one()
    assert rec.arrears == 14_000 and rec.employee_pf == round(10_000 * 0.12, 2)
    work(db, ravi, [date(2026, 11, d) for d in range(2, 10) if date(2026, 11, d).weekday() != 6])
    nov = payroll_service.compute_payroll(db, ravi.id, 11, 2026)
    assert not nov.arrears                                                              # paid off-cycle, not again


def test_final_lock_and_month_files(db):
    hr, ravi = people(db)
    reg = payroll_service.compute_payroll(db, ravi.id, 10, 2026)
    run = run_of(db, hr, "bonus")
    offcycle.add_people(db, hr, run, [{"employee_id": ravi.id, "amount": 10_000}])
    offcycle.finalise_run(db, hr, run)
    with pytest.raises(HTTPException) as e:
        offcycle.add_people(db, hr, run, [{"employee_id": ravi.id, "amount": 5}])
    assert e.value.status_code == 409
    reg.status = "final"
    db.commit()
    rows = statutory_files.month_rows(db, 2026, 10)
    assert len(rows) == 1 and len(rows[0].extra) == 1
    ecr = statutory_files.pf_ecr(rows).strip().split("#~#")
    assert int(ecr[2]) == round(reg.gross_salary + 10_000)                              # the month's gross with the bonus
    assert [b[3] for b in statutory_files.bank_rows(rows, 2026, 10)] == [f"{reg.net_salary:.2f}"]
    from app.services import payouts                                                   # Phase 7: paid by a batch
    batch = payouts.prepare(db, hr, {"source": "offcycle", "offcycle_id": run.id})
    assert [ln.amount for ln in batch.lines] == [db.query(PayrollRecord).filter_by(offcycle_id=run.id).one().net_salary]
    assert batch.pay_date == date(2026, 11, 10)                                         # its pay date has passed: today
    from app.services import tax_declarations
    st = tax_declarations.statement(db, ravi, "2026-27")
    assert next(m for m in st["months"] if m["month"] == "2026-10")["gross"] == round(reg.gross_salary + 10_000, 2)


def test_payslip_pdf_off_cycle(db):
    from app.services import payslip_pdf
    hr, ravi = people(db)
    run = run_of(db, hr, "bonus")
    offcycle.add_people(db, hr, run, [{"employee_id": ravi.id, "amount": 5_000}])
    rec = db.query(PayrollRecord).filter_by(offcycle_id=run.id).one()
    for lang in ("en", "hi", "ar"):
        assert payslip_pdf.render(rec, ravi, None, lang).startswith(b"%PDF")


def test_a_bonus_run_charges_no_esi(db):
    hr, ravi = people(db, 15_000)                                    # under the ESI limit: the month pays ESI
    assert payroll_service.compute_payroll(db, ravi.id, 10, 2026).esi > 0
    run = run_of(db, hr, "bonus", label="Statutory bonus")
    offcycle.add_people(db, hr, run, [{"employee_id": ravi.id, "amount": 3_000}])
    rec = db.query(PayrollRecord).filter_by(offcycle_id=run.id).one()
    assert rec.esi == 0 and not rec.employer_esi
    assert any("not ESI wages" in w for w in offcycle.compute_line(db, run, rec))
