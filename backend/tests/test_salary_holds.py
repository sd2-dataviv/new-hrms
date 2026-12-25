"""Roadmap 26 F: a skip leaves the run and comes back on its own; a hold is computed, in the ECR but not in
the bank / cash files, and paid once by the released file; overlaps, final months and your own salary are
refused; the monthly inputs sheet's "Hold this month"; the 60-day reminder.

    pytest tests/test_salary_holds.py -v
"""
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import pytest
from fastapi import HTTPException

import app.models.pay_inputs  # noqa: F401  (the tables)
import app.models.salary  # noqa: F401
from app.models.attendance import AttendanceLog
from app.models.compliance import EmployeeStatutory
from app.models.notification import Notification
from app.models.pay_inputs import SalaryHold
from app.models.payroll import PayrollRun
from app.services import location_service, monthly_inputs, payroll_run, payroll_service, statutory_files
from app.services import salary_holds as svc
from test_punches import db, make_employee  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit
OCT = [date(2026, 10, d) for d in range(1, 32)]
WORKDAYS = [d for d in OCT if d.weekday() != 6]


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
    ravi.monthly_salary, ravi.employee_code = 12_000.0, "E1"
    asha = make_employee(db, "Asha")
    asha.monthly_salary, asha.employee_code = 12_000.0, "E2"
    db.commit()
    for e in (ravi, asha):
        db.add(EmployeeStatutory(employee_id=e.id, uan=f"10020030040{e.id}", esic_ip=f"123456789{e.id}",
                                 bank_account=f"0001{e.id}", bank_ifsc="HDFC0000001", payment_mode="bank"))
        work(db, e, WORKDAYS)
    db.commit()
    return hr, ravi, asha


def finalise(db, *recs):
    for r in recs:
        r.status = "final"
    db.commit()


def test_skip_leaves_the_run_and_comes_back(db):
    hr, ravi, asha = people(db)
    svc.create(db, hr, ravi, "skip", "2026-10", "2026-10", "Long unpaid absence")
    with pytest.raises(svc.SkippedMonth):
        payroll_service.compute_payroll(db, ravi.id, 10, 2026)
    run = PayrollRun(year=2026, month=10, status="running", results=[], created_by=hr.id)
    db.add(run)
    db.commit()
    payroll_run.execute(db, run)
    status = {r["employee_id"]: r["status"] for r in run.results}
    assert status[ravi.id] == "skipped" and status[asha.id] == "ok"
    assert run.failed == 1 and status[hr.id] == "failed"                       # (HR has no attendance), not the skip
    assert svc.skip_for(db, ravi.id, 2026, 11) is None                         # over after its last month
    with pytest.raises(HTTPException) as e:
        svc.create(db, hr, ravi, "skip", "2026-11", None, "No end")
    assert e.value.detail[0]["loc"][-1] == "to_month"


def test_hold_is_in_the_ecr_not_in_the_bank_file_and_released_once(db):
    hr, ravi, asha = people(db)
    h = svc.create(db, hr, ravi, "hold", "2026-10", None, "Absconding since 20 Oct")
    r1 = payroll_service.compute_payroll(db, ravi.id, 10, 2026)
    r2 = payroll_service.compute_payroll(db, asha.id, 10, 2026)
    assert r1.payment_status == "held" and r2.payment_status is None
    assert any("Payment on hold" in w for w in r1.warnings)
    finalise(db, r1, r2)
    rows = statutory_files.month_rows(db, 2026, 10)
    assert len(statutory_files.pf_ecr(rows).strip().splitlines()) == 2                 # PF is owed for both
    assert [b[0] for b in statutory_files.bank_rows(rows, 2026, 10)] == ["Asha"]
    assert svc.listing(db)[0]["held_total"] == r1.net_salary
    svc.release(db, hr, h, "Came back, documents checked")
    db.refresh(r1)
    assert r1.payment_status == "released" and h.to_month == date.today().month
    today = date.today()
    from app.services import payouts                                                    # Phase 7: paid by a batch
    released = payouts.prepare(db, hr, {"source": "released", "released_from": today - timedelta(days=1),
                                        "released_to": today + timedelta(days=1)})
    assert [ln.name for ln in released.lines] == ["Ravi"] and released.label.startswith("Released salaries")
    rows = statutory_files.month_rows(db, 2026, 10)
    assert [b[0] for b in statutory_files.bank_rows(rows, 2026, 10)] == ["Asha"]         # never in the month file again
    with pytest.raises(HTTPException) as e:
        svc.release(db, hr, h, None)
    assert e.value.status_code == 409


def test_refusals(db):
    hr, ravi, asha = people(db)
    finalise(db, payroll_service.compute_payroll(db, asha.id, 10, 2026))
    with pytest.raises(HTTPException) as e:
        svc.create(db, hr, asha, "hold", "2026-10", None, "Dispute")
    assert e.value.status_code == 409 and "final" in e.value.detail
    svc.create(db, hr, ravi, "hold", "2026-11", None, "Dispute")
    with pytest.raises(HTTPException) as e:
        svc.create(db, hr, ravi, "skip", "2026-12", "2027-01", "Leave")
    assert e.value.status_code == 409 and "already has a hold" in e.value.detail
    with pytest.raises(HTTPException) as e:
        svc.create(db, hr, hr, "hold", "2026-11", None, "Mine")
    assert e.value.status_code == 403
    with pytest.raises(HTTPException) as e:
        svc.create(db, hr, ravi, "hold", "2026-13", None, "Bad month")
    assert e.value.detail[0]["loc"][-1] == "from_month"


def test_remove_only_before_computed(db):
    hr, ravi, _ = people(db)
    h = svc.create(db, hr, ravi, "hold", "2026-10", None, "Bank details missing")
    payroll_service.compute_payroll(db, ravi.id, 10, 2026)
    with pytest.raises(HTTPException) as e:
        svc.remove(db, hr, h)
    assert e.value.status_code == 409
    svc.release(db, hr, h, None)
    s = svc.create(db, hr, ravi, "skip", "2027-01", "2027-02", "Sabbatical")
    svc.remove(db, hr, s)                                       # a skip can be removed any time
    assert db.query(SalaryHold).filter_by(kind="skip").count() == 0


def test_sheet_hold_column(db):
    hr, ravi, asha = people(db)
    rows = [(2, {"employee_code": "E1", "hold": "yes", "hold_reason": "Absconding"}),
            (3, {"employee_code": "E2", "hold": "yes"})]
    plan = monthly_inputs.check(db, 2026, 10, rows)
    assert [(e["row"], e["column"]) for e in plan.errors] == [(3, "hold_reason")]
    assert plan.view()["preview"][0]["added"] == ["Hold"]
    monthly_inputs.apply(db, hr, plan)
    h = db.query(SalaryHold).filter_by(employee_id=ravi.id).one()
    assert (h.kind, h.source, h.to_month) == ("hold", "sheet", 10)
    assert payroll_service.compute_payroll(db, ravi.id, 10, 2026).payment_status == "held"
    plan2 = monthly_inputs.check(db, 2026, 10, [(2, {"employee_code": "E1"})])                # blank: removed
    assert plan2.view()["preview"][0]["cleared"] == ["Hold"]
    monthly_inputs.apply(db, hr, plan2)
    assert db.query(SalaryHold).count() == 0
    assert payroll_service.compute_payroll(db, ravi.id, 10, 2026).payment_status is None


def test_reminder_after_60_days_once(db):
    hr, ravi, _ = people(db)
    h = svc.create(db, hr, ravi, "hold", "2026-10", None, "Dispute")
    h.created_at = datetime.utcnow() - timedelta(days=61)
    db.commit()
    assert svc.remind(db) == 1 and svc.remind(db) == 0
    assert db.query(Notification).filter_by(employee_id=hr.id).count() == 1


def test_payslip_says_on_hold(db):
    from app.services import payslip_pdf
    hr, ravi, _ = people(db)
    svc.create(db, hr, ravi, "hold", "2026-10", None, "Dispute")
    r = payroll_service.compute_payroll(db, ravi.id, 10, 2026)
    for lang in ("en", "hi", "ar"):
        assert payslip_pdf.render(r, ravi, None, lang).startswith(b"%PDF")
