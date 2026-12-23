"""Roadmap 59 (47 D): Close Month, attendance arrears and the Payroll Agent (unit, in-memory SQLite)."""
from datetime import date, datetime, time
from zoneinfo import ZoneInfo

import pytest
from fastapi import HTTPException

from app.models.agent import AgentItem, AgentRun
from app.models.attendance import AttendanceLog
from app.models.audit_log import AuditLog
from app.models.compliance import EmployeeStatutory
from app.models.pay_inputs import PayInput, SalaryHold
from app.models.payroll import PayrollRecord
from app.models.timesheet import AttendanceCorrection, TimesheetSignoff
from app.routers import corrections, timesheets as timesheets_router
from app.services import agent_runtime as rt
from app.services import attendance_arrears, location_service, monthly_inputs, payroll_run, payroll_service, timeguard
from app.services.day_edit import apply_day_times
from test_camera_errors import app_for
from test_punches import db, make_employee  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit
GAP = date(2026, 10, 20)
WORKDAYS = [date(2026, 10, d) for d in range(1, 32) if date(2026, 10, d).weekday() != 6 and date(2026, 10, d) != GAP]


@pytest.fixture(autouse=True)
def november(monkeypatch):
    now = datetime(2026, 11, 10, 12, tzinfo=ZoneInfo("Asia/Kolkata"))
    monkeypatch.setattr(location_service, "utc_now", lambda: now.astimezone(ZoneInfo("UTC")))
    monkeypatch.setattr(timeguard, "find_exceptions", lambda *a, **k: [])


def person(db, name, salary=31000, days=WORKDAYS):
    e = make_employee(db, name)
    e.monthly_salary = salary
    for d in days:
        db.add(AttendanceLog(employee_id=e.id, date=d, login_time=datetime.combine(d, time(10)),
                             logout_time=datetime.combine(d, time(19)), overtime_minutes=0))
    db.commit()
    return e


def paid_october(db, e, hr):
    rec = payroll_service.compute_payroll(db, e.id, 10, 2026)
    payroll_run.finalise(db, [rec.id], hr)
    return rec


def ask(db, e, d=GAP, login=time(10), logout=time(19)):
    c = AttendanceCorrection(employee_id=e.id, date=d, login_time=login, logout_time=logout, reason="Forgot to punch",
                             original={}, status="pending")
    db.add(c)
    db.commit()
    return c


def arrears_rows(db, e):
    return db.query(PayInput).filter_by(employee_id=e.id, source=attendance_arrears.SOURCE).all()


# ── 59 B: attendance arrears ─────────────────────────────────────────────────

def test_a_correction_in_a_paid_month_goes_into_the_next_month(db):
    hr, asha = make_employee(db, "HR", role="admin"), person(db, "Asha")
    paid_october(db, asha, hr)
    c = corrections.apply_approved(db, ask(db, asha), hr, "Seen on camera")
    assert c.status == "approved" and c.arrears_info["year"] == 2026 and c.arrears_info["month"] == 11
    [row] = arrears_rows(db, asha)
    day_pay = round(31000 / 31 * 1.4, 2)                   # basic + 40 % HRA of one day
    assert (row.year, row.month, row.kind, row.label) == (2026, 11, "other", "Attendance arrears, Oct 2026")
    assert row.amount == pytest.approx(day_pay, abs=0.02) and row.note == "20 Oct corrected"
    assert monthly_inputs.payroll_inputs(db, asha.id, 2026, 11)[1][0]["amount"] == pytest.approx(day_pay, abs=0.02)
    audit = db.query(AuditLog).filter_by(action="attendance_arrears").one()
    assert audit.details["for"] == "2026-10" and audit.details["paid_in"] == "2026-11"
    approved = db.query(AuditLog).filter_by(action="correction_approved").one()
    assert approved.details["arrears"]["month"] == 11
    final = db.query(PayrollRecord).filter_by(employee_id=asha.id, month=10).one()
    assert final.status == "final"                          # the paid month is not reopened


def test_a_second_correction_updates_the_same_line(db):
    hr, asha = make_employee(db, "HR", role="admin"), person(db, "Asha")
    del_day = WORKDAYS[3]
    db.query(AttendanceLog).filter_by(employee_id=asha.id, date=del_day).delete()
    db.commit()
    paid_october(db, asha, hr)
    corrections.apply_approved(db, ask(db, asha), hr, None)
    corrections.apply_approved(db, ask(db, asha, del_day), hr, None)
    [row] = arrears_rows(db, asha)
    assert row.amount == pytest.approx(2 * 31000 / 31 * 1.4, abs=0.03)
    assert row.note == f"20 Oct corrected; {del_day:%d %b} corrected"


def test_arrears_can_be_negative(db):                                    # from Codex's QA round
    hr = make_employee(db, "HR", role="admin")
    e = person(db, "Negative Arrears", days=[*WORKDAYS, GAP])
    paid_october(db, e, hr)
    c = corrections.apply_approved(db, ask(db, e, d=GAP, login=time(10), logout=time(12)), hr, "Short day confirmed")
    [row] = arrears_rows(db, e)
    assert c.arrears_info["amount"] < 0 and row.amount < 0 and row.label == "Attendance arrears, Oct 2026"


def test_reopening_the_month_drops_its_open_arrears(db):
    hr, asha = make_employee(db, "HR", role="admin"), person(db, "Asha")
    rec = paid_october(db, asha, hr)
    corrections.apply_approved(db, ask(db, asha), hr, None)
    payroll_run.reopen(db, db.get(PayrollRecord, rec.id))
    payroll_service.compute_payroll(db, asha.id, 10, 2026)  # October now pays 20 Oct itself
    assert arrears_rows(db, asha) == []


def test_no_arrears_for_a_month_not_paid_yet(db):
    hr, asha = make_employee(db, "HR", role="admin"), person(db, "Asha")
    payroll_service.compute_payroll(db, asha.id, 10, 2026)  # a draft only
    c = corrections.apply_approved(db, ask(db, asha), hr, None)
    assert c.arrears_info is None and arrears_rows(db, asha) == []


def test_only_corrections_may_change_a_paid_month(db):
    hr, asha = make_employee(db, "HR", role="admin"), person(db, "Asha")
    paid_october(db, asha, hr)
    with pytest.raises(HTTPException) as err:              # a hand edit still needs the month reopened
        apply_day_times(db, asha, GAP, time(10), None, time(19))
    assert err.value.status_code == 409 and "payroll is final" in err.value.detail
    log, _ = apply_day_times(db, asha, GAP, time(10), None, time(19), paid_ok=True)
    assert log.logout_time is not None


# ── 59 A: Close Month ────────────────────────────────────────────────────────

def test_close_month_signs_off_only_the_people_ready(db):
    hr = make_employee(db, "HR", role="admin")
    asha, bilal = person(db, "Asha"), person(db, "Bilal")
    ask(db, bilal)
    api = app_for(db, hr, (timesheets_router.router, "/api"))
    view = api.get("/api/timesheets/close", params={"year": 2026, "month": 10}).json()
    assert view["ended"] and {r["name"] for r in view["ready"]} == {"Asha", "HR"}
    [b] = view["blocked"]
    assert b["name"] == "Bilal" and b["reasons"] == ["Correction requests waiting"]
    corr = next(c for c in view["checks"] if c["key"] == "pending_corrections")
    assert (corr["count"], corr["people"], corr["link"]) == (1, 1, "/timesheets?tab=corrections")
    assert view["payroll"] == {"draft": 0, "final": 0, "none": 3}
    r = api.post("/api/timesheets/close", json={"year": 2026, "month": 10})
    assert r.status_code == 200, r.text
    assert r.json()["left"] == 1
    signed = {s.employee_id for s in db.query(TimesheetSignoff).filter_by(year=2026, month=10)}
    assert asha.id in signed and bilal.id not in signed
    assert db.query(AuditLog).filter_by(action="month_closed").one().details["left"] == 1
    again = api.get("/api/timesheets/close", params={"year": 2026, "month": 10}).json()
    assert again["signed"] == 2 and again["ready"] == []


def test_close_month_refuses_a_month_not_over_or_nobody_ready(db):
    hr = make_employee(db, "HR", role="admin")
    api = app_for(db, hr, (timesheets_router.router, "/api"))
    r = api.post("/api/timesheets/close", json={"year": 2026, "month": 11})
    assert r.status_code == 400 and "after it has ended" in r.json()["detail"]
    api.post("/api/timesheets/close", json={"year": 2026, "month": 10})
    r = api.post("/api/timesheets/close", json={"year": 2026, "month": 10})
    assert r.status_code == 409 and "Nobody is ready" in r.json()["detail"]


# ── 59 C: the Payroll Agent ──────────────────────────────────────────────────

def rec(db, e, month, net, status="draft", paid_days=31, **kw):
    r = PayrollRecord(employee_id=e.id, year=2026, month=month, net_salary=net, gross_salary=net, status=status,
                      run_kind="regular", paid_days=paid_days, days_in_month=31, currency="INR", **kw)
    db.add(r)
    db.commit()
    return r


def bank(db, e, **kw):
    db.add(EmployeeStatutory(employee_id=e.id, bank_account="1234567890", bank_ifsc="HDFC0000001", **kw))
    db.commit()


def run_agent(db, level=1):
    rt.save_settings(db, "payroll_agent", enabled=True, level=level)
    return rt.run_agent(db, "payroll_agent", "manual")


def items(db):
    return {i.dedupe_key.split(":")[0]: i for i in db.query(AgentItem).filter_by(agent="payroll_agent")}


def test_the_agent_flags_what_a_checker_would_question(db):
    asha, bilal, chen, dev = (make_employee(db, n) for n in ("Asha", "Bilal", "Chen", "Dev"))
    rec(db, asha, 9, 20000, status="final")
    rec(db, asha, 10, 30000)                                     # +50 %
    bank(db, asha)
    rec(db, bilal, 10, 5000, paid_days=0)                        # paid, no paid day
    bank(db, bilal)
    rec(db, chen, 10, 25000)                                     # no bank account
    dev.join_date = date(2026, 10, 15)
    db.commit()
    rec(db, dev, 10, 25000)                                      # joined 15 Oct, paid 31 days
    bank(db, dev)
    r = run_agent(db)
    assert r.status == "done", r.error
    got = items(db)
    assert set(got) == {"swing", "nodays", "nobank", "prorata", "month"}
    assert got["swing"].title == "Asha, Oct 2026: net pay up 50%" and got["swing"].status == "suggested"
    assert got["nodays"].action == "hold_salary" and got["nodays"].status == "pending_approval"
    assert got["nobank"].employee_id == chen.id
    assert got["prorata"].title == "Dev, Oct 2026: joined 15 Oct, paid 31 days"
    assert got["month"].title == "Payroll check, Oct 2026: 4 draft payslip(s), 4 to look at"


def test_hold_salary_after_approve_and_no_repeats(db):
    hr, bilal = make_employee(db, "HR", role="admin"), make_employee(db, "Bilal")
    r = rec(db, bilal, 10, 5000, paid_days=0)
    bank(db, bilal)
    run_agent(db)
    item = items(db)["nodays"]
    done = rt.decide(db, item.id, True, hr)
    assert done.status == "done" and "on hold" in done.result
    hold = db.query(SalaryHold).filter_by(employee_id=bilal.id).one()
    assert (hold.kind, hold.from_month, hold.to_month, hold.source) == ("hold", 10, 10, "agent")
    db.refresh(r)
    assert r.payment_status == "held"
    run_agent(db)                                                 # the same day: nothing new
    assert db.query(AgentItem).filter_by(agent="payroll_agent").count() == 2


def test_a_second_run_the_same_day_refreshes_the_payroll_check(db):
    asha, bilal = make_employee(db, "Asha"), make_employee(db, "Bilal")
    rec(db, asha, 10, 20000)
    bank(db, asha)
    run_agent(db)
    assert items(db)["month"].title == "Payroll check, Oct 2026: 1 draft payslip(s), 0 to look at"
    rec(db, bilal, 10, 25000)                                    # a payroll run added a draft, no bank
    second = run_agent(db)
    got = items(db)
    assert got["month"].title == "Payroll check, Oct 2026: 2 draft payslip(s), 1 to look at"
    assert got["month"].run_id == second.id
    assert db.query(AgentItem).filter(AgentItem.dedupe_key.like("month:%")).count() == 1


def test_cash_pay_and_long_holds(db):
    hr, eva = make_employee(db, "HR", role="admin"), make_employee(db, "Eva")
    rec(db, eva, 10, 20000)
    bank(db, eva, payment_mode="cash")
    db.query(EmployeeStatutory).filter_by(employee_id=eva.id).update({"bank_account": None})
    db.add(SalaryHold(employee_id=eva.id, kind="hold", from_year=2026, from_month=8, reason="Pending documents",
                      created_by=hr.id))
    db.commit()
    run_agent(db)
    got = items(db)
    assert "nobank" not in got
    assert got["hold"].title == "Eva: salary on hold since Aug 2026"


def test_no_drafts_and_after_a_payroll_run(db):
    hr = make_employee(db, "HR", role="admin")
    assert run_agent(db).summary == "No draft payslips to check"
    payroll_run._check_with_agent(db, hr)                          # on: it runs after a payroll run
    assert db.query(AgentRun).filter_by(agent="payroll_agent", trigger="event").count() == 1
    rt.save_settings(db, "payroll_agent", enabled=False)
    payroll_run._check_with_agent(db, hr)
    assert db.query(AgentRun).filter_by(agent="payroll_agent", trigger="event").count() == 1
