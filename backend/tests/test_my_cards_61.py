"""Roadmap 61 (47 E): the employee's assistant cards on their Home (unit, in-memory SQLite)."""
from datetime import date, datetime, time, timedelta

import pytest

from app.models.attendance import AttendanceLog, AttendancePunch
from app.models.leave import CompOffCredit, LeaveBalance
from app.models.org import EmployeeIdDocument
from app.models.payroll import PayrollRecord
from app.models.timesheet import AttendanceCorrection, TimesheetSignoff
from app.routers import my_cards as my_cards_router
from app.services import ai_policy, leave_policy, my_cards, org_scope
from test_camera_errors import app_for
from test_punches import clock, db, make_employee  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit
NOW = datetime(2026, 12, 2, 10, 0)            # site time
DAY = date(2026, 12, 1)


def kinds(db, emp):
    return [(c["kind"], c["key"]) for c in my_cards.cards(db, emp)]


def test_a_missing_check_out_comes_with_a_drafted_correction(db, clock):
    clock(NOW)
    pat = make_employee(db, "Pat")
    log = AttendanceLog(employee_id=pat.id, date=DAY, login_time=datetime.combine(DAY, time(9, 58)))
    db.add(log)
    db.commit()
    db.add(AttendancePunch(employee_id=pat.id, log_id=log.id, punched_at=datetime.combine(DAY, time(18, 44)),
                           kind="sighting", source="camera", outcome="present"))
    db.commit()
    [c] = my_cards.cards(db, pat)
    assert c["title"] == "No Check-out on Tue 01 Dec" and c["tone"] == "warning"
    assert c["action"] == {"type": "correction", "date": "2026-12-01", "logout_time": "18:44",
                           "reason": "I forgot to check out; I left at about 18:44."}
    assert "the last camera sighting at 18:44" in c["text"]
    db.add(AttendanceCorrection(employee_id=pat.id, date=DAY, logout_time=time(18, 44), reason="Forgot", status="pending"))
    db.commit()
    assert my_cards.cards(db, pat) == []                         # already asked


def test_not_now_hides_a_card_and_the_api(db, clock):
    clock(NOW)
    pat = make_employee(db, "Pat")
    db.add(AttendanceLog(employee_id=pat.id, date=DAY, login_time=datetime.combine(DAY, time(9, 58))))
    db.commit()
    api = app_for(db, pat, (my_cards_router.router, "/api"))
    [c] = api.get("/api/my-cards").json()["cards"]
    assert c["action"]["logout_time"] == "19:00"                 # the shift's end: no sighting
    assert api.post("/api/my-cards/dismiss", json={"key": c["key"]}).json() == {"ok": True}
    assert api.get("/api/my-cards").json()["cards"] == []
    assert api.post("/api/my-cards/dismiss", json={"key": "<script>"}).status_code == 422


def test_leave_that_will_lapse_and_comp_off(db, clock, monkeypatch):
    clock(NOW)
    pat = make_employee(db, "Pat")
    monkeypatch.setattr(leave_policy, "carry_caps", lambda db=None: {"casual": 3.0})
    db.add(LeaveBalance(employee_id=pat.id, leave_type="casual", year=2026, total_days=12, used_days=2))
    db.commit()
    [c] = my_cards.cards(db, pat)
    assert c["key"] == "leave:casual:2026" and c["title"].startswith("7 ") and "Lapse on 31 Dec" in c["title"]
    assert c["text"] == "Only 3 day(s) carry over to next year, so 7 unused day(s) will lapse. Plan them before the year ends."
    assert c["action"]["to"] == "/leaves"
    clock(datetime(2026, 10, 1, 10))                             # not in the year's last 45 days
    assert my_cards.cards(db, pat) == []


def test_comp_off_expiring_in_30_days_makes_a_card(db, clock):           # from Codex's QA round
    clock(NOW)
    pat = make_employee(db, "Pat")
    db.add(CompOffCredit(employee_id=pat.id, worked_date=date(2026, 11, 15), days=1, used_days=0, status="approved",
                         expires_on=date(2026, 12, 20), reason="Worked weekly off"))
    db.commit()
    [c] = [c for c in my_cards.cards(db, pat) if c["key"].startswith("compoff:")]
    assert c["kind"] == "leave" and c["title"] == "Comp-off Expires on 20 Dec" and "1 comp-off day(s)" in c["text"]
    assert c["action"] == {"type": "link", "to": "/leaves", "label": "Apply for Leave"}


def test_a_signed_off_month_gives_no_check_out_card(db, clock):          # from Codex's QA round
    clock(NOW)
    pat, hr = make_employee(db, "Pat"), make_employee(db, "HR", role="admin")
    db.add(AttendanceLog(employee_id=pat.id, date=DAY, login_time=datetime.combine(DAY, time(10))))
    db.add(TimesheetSignoff(employee_id=pat.id, year=2026, month=12, signed_by=hr.id))
    db.commit()
    assert not any(c["kind"] == "checkout" for c in my_cards.cards(db, pat))


def test_an_id_expiring_and_a_new_payslip(db, clock):
    clock(NOW)
    pat = make_employee(db, "Pat")
    db.add_all([EmployeeIdDocument(employee_id=pat.id, kind="passport", expiry_date=date(2026, 12, 22)),
                EmployeeIdDocument(employee_id=pat.id, kind="visa", expiry_date=date(2026, 12, 5), superseded=True),
                EmployeeIdDocument(employee_id=pat.id, kind="visa", expiry_date=date(2027, 6, 5))])
    db.add(PayrollRecord(employee_id=pat.id, year=2026, month=11, status="final", run_kind="regular",
                         finalized_at=datetime.utcnow() - timedelta(days=2), net_salary=30000))
    db.commit()
    got = my_cards.cards(db, pat)
    assert [c["kind"] for c in got] == ["document", "payslip"]
    doc, slip = got
    assert doc["title"] == "Your Passport Expires on 22 Dec 2026" and "20 day(s) left" in doc["text"]
    assert slip["title"] == "Your November 2026 Payslip Is Ready"
    assert slip["action"]["type"] == "ask" and "Explain my payslip for November 2026" in slip["action"]["question"]
    ent = org_scope.entity_of(db, pat)
    if ent is not None:                                          # a company keeping the assistant away from pay
        ai_policy.save(ent, pay=False)
        db.commit()
        assert my_cards.cards(db, pat)[1]["action"] == {"type": "link", "to": "/payroll", "label": "Open Payslip"}
