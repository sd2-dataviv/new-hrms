"""Roadmap 28 I: salary advance on request: off at first, the earned-so-far limit (share, cap, minimum, rounding,
taken this month, its own advances not counted twice), who can't ask, the open days, 2 a month, approve (checked
again, not your own, a smaller amount), reject with a reason, cancel; paid in a batch (bank file and the fake
RazorpayX) makes the loan recovered in that month's payroll; a reversal; paid outside for cash; the journal.

    pytest tests/test_salary_advances.py -v
"""
import math
import sys
from datetime import date, datetime, time
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

import app.models.advance  # noqa: F401
import app.models.dues  # noqa: F401
import app.models.pay_inputs  # noqa: F401
import app.models.payee  # noqa: F401
import app.models.payout  # noqa: F401
import app.models.salary  # noqa: F401
from app.models.attendance import AttendanceLog
from app.models.compliance import EmployeeLoan, EmployeeStatutory
from app.models.notification import Notification
from app.services import location_service, payroll_service, payouts, salary_advances as svc
from test_payouts import approve as approve_batch, razorpayx, with_2step
from test_punches import db, make_employee  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit
sys.path.insert(0, str(Path(__file__).parent / "face_stub"))
import face_stub  # noqa: E402

NOW = {"t": datetime(2026, 11, 10, 12, tzinfo=ZoneInfo("Asia/Kolkata"))}


@pytest.fixture(autouse=True)
def setup(monkeypatch):
    monkeypatch.setattr(location_service, "utc_now", lambda: NOW["t"].astimezone(ZoneInfo("UTC")))
    NOW["t"] = datetime(2026, 11, 10, 12, tzinfo=ZoneInfo("Asia/Kolkata"))
    face_stub._rzp.update({"contacts": {}, "fund_accounts": {}, "payouts": {}, "by_key": {}, "seq": 0})
    monkeypatch.setattr(payouts, "_client_factory",
                        lambda: TestClient(face_stub.app, base_url="http://testserver/mock/razorpayx"))


@pytest.fixture
def sync_send(monkeypatch, db):
    monkeypatch.setattr(payouts, "start_sending", lambda bid: payouts.send(db, db.get(payouts.PayoutBatch, bid)))


def worker(db, name="Ravi", salary=30_000.0, cash=False):
    e = make_employee(db, name)
    e.monthly_salary, e.employee_code = salary, f"C{name}"
    db.add(EmployeeStatutory(employee_id=e.id, bank_account=None if cash else "50100000001",
                             bank_ifsc=None if cash else "HDFC0000123", payment_mode="cash" if cash else "bank"))
    db.commit()
    for d in range(1, 10):
        day = date(2026, 11, d)
        if day.weekday() != 6:
            db.add(AttendanceLog(employee_id=e.id, date=day, login_time=datetime.combine(day, time(10)),
                                 logout_time=datetime.combine(day, time(19))))
    db.commit()
    return e


def hr_team(db):
    maker = make_employee(db, "Maker", role="admin")
    checker = make_employee(db, "Checker", role="admin")
    return maker, checker, with_2step(db, checker)


def turn_on(db, hr, **kw):
    return svc.save_settings(db, hr, None, {"enabled": True, **kw})


def expected(e_net, share=50.0, cap=10_000.0, taken=0.0):
    return max(0.0, math.floor((min(e_net * share / 100, cap) - taken) / 100) * 100)


# ─────────────────────────────────────────────────────────────── the limit, who can ask

def test_off_at_first_then_the_limit(db):
    maker, _, _ = hr_team(db)
    e = worker(db)
    av = svc.available(db, e)
    assert not av["can_ask"] and "not turned on" in av["why_not"]
    assert av["settings"]["share"] == 50.0 and av["settings"]["cap"] == 10_000.0 and av["settings"]["minimum"] == 500.0
    turn_on(db, maker)
    av = svc.available(db, e)
    net = av["earned"]["net"]
    assert 0 < net < 30_000 and av["earned"]["paid_days"] < 30                # only the days reached so far
    assert av["can_ask"] and av["available"] == expected(net) and av["available"] % 100 == 0
    turn_on(db, maker, share=100, cap=1_000)
    assert svc.available(db, e)["available"] == 1_000.0                       # the cap
    with pytest.raises(HTTPException) as x:
        svc.save_settings(db, maker, None, {"open_from": 20, "open_to": 10})
    assert x.value.detail[0]["loc"][-1] == "open_to"


def test_who_cant_ask_and_the_open_days(db):
    from app.models.agency import Agency
    from app.models.pay_inputs import SalaryHold
    maker, _, _ = hr_team(db)
    turn_on(db, maker)
    e = worker(db)
    NOW["t"] = datetime(2026, 11, 3, 12, tzinfo=ZoneInfo("Asia/Kolkata"))
    assert "from the 5th" in svc.available(db, e)["why_not"]
    NOW["t"] = datetime(2026, 11, 10, 12, tzinfo=ZoneInfo("Asia/Kolkata"))
    e.last_working_day = date(2026, 12, 31)
    db.commit()
    assert "last working day" in svc.available(db, e)["why_not"]
    e.last_working_day = None
    e.employment_type = "intern"
    db.commit()
    assert "Interns" in svc.available(db, e)["why_not"]
    turn_on(db, maker, interns=True)
    assert svc.available(db, e)["can_ask"]
    ag = Agency(name="Shakti")
    db.add(ag)
    db.commit()
    e.agency_id = ag.id
    db.commit()
    assert "agency" in svc.available(db, e)["why_not"]
    e.agency_id = None
    db.add(SalaryHold(employee_id=e.id, kind="hold", from_year=2026, from_month=11, reason="Absconding check",
                      created_by=maker.id))
    db.commit()
    assert "on hold" in svc.available(db, e)["why_not"]


def test_ask_limits_twice_a_month_cancel(db):
    maker, _, _ = hr_team(db)
    turn_on(db, maker)
    e = worker(db)
    can = svc.available(db, e)["available"]
    with pytest.raises(HTTPException) as x:
        svc.ask(db, e, can + 100, None)
    assert x.value.detail[0]["loc"][-1] == "amount"
    with pytest.raises(HTTPException):
        svc.ask(db, e, 400, None)                                             # the minimum
    a1 = svc.ask(db, e, 1_000, "School fees")
    assert a1.status == "requested" and a1.working["limit"] == can
    assert svc.available(db, e)["available"] == can - 1_000
    assert db.query(Notification).filter_by(employee_id=maker.id, title="Salary advance asked").count() == 1
    svc.cancel(db, e, a1)
    a2 = svc.ask(db, e, 600, None)
    svc.ask(db, e, 500, None)
    with pytest.raises(HTTPException) as x:                                   # 2 a month (a cancelled one not counted)
        svc.ask(db, e, 500, None)
    assert x.value.status_code == 409 and "limit" in x.value.detail
    with pytest.raises(HTTPException):
        svc.cancel(db, make_employee(db, "Other"), a2)


def test_approve_reject(db):
    maker, checker, _ = hr_team(db)
    turn_on(db, maker)
    e = worker(db)
    a = svc.ask(db, e, 2_000, None)
    with pytest.raises(HTTPException) as x:
        svc.approve(db, maker, a, 3_000)                                      # more than asked
    assert x.value.status_code == 422
    turn_on(db, maker, cap=1_500)                                             # the limit checked again
    with pytest.raises(HTTPException) as x:
        svc.approve(db, maker, a)
    assert x.value.status_code == 409 and "smaller amount" in x.value.detail
    svc.approve(db, maker, a, 1_500)
    assert a.status == "approved" and a.approved_amount == 1_500 and "at_approval" in a.working
    assert db.query(Notification).filter_by(employee_id=e.id, title="Salary advance approved").count() == 1
    b = svc.ask(db, e, 500, None) if svc.available(db, e)["can_ask"] else None
    assert b is None                                                          # 1,500 of the 1,500 cap taken
    turn_on(db, maker, cap=10_000)
    hr_own = worker(db, "Payhr")
    hr_own.role = "admin"
    own = svc.ask(db, hr_own, 500, None)
    with pytest.raises(HTTPException) as x:                                   # not your own
        svc.approve(db, hr_own, own)
    assert x.value.status_code == 403
    with pytest.raises(HTTPException):
        svc.reject(db, checker, a, "")
    svc.reject(db, checker, a, "Budget closed")
    assert a.status == "rejected" and a.reject_reason == "Budget closed"


# ─────────────────────────────────────────────────────────────── paying and recovering

def test_paid_in_a_file_batch_and_recovered_in_payroll(db):
    maker, checker, secret = hr_team(db)
    payouts.save_account(db, maker, None, {"account_number": "50200011112222", "ifsc": "HDFC0000001"})
    turn_on(db, maker)
    e = worker(db)
    cash = worker(db, "Sita", cash=True)
    a = svc.approve(db, maker, svc.ask(db, e, 2_000, None))
    c = svc.approve(db, maker, svc.ask(db, cash, 500, None))
    before = svc.available(db, e)
    b = payouts.prepare(db, maker, {"source": "advances", "mode": "file"})
    assert b.source == "advances" and b.count == 1 and b.total == 2_000.0
    assert "cash" in b.left_out[0]["why"]
    with pytest.raises(HTTPException):                                        # in a live batch
        svc.reject(db, checker, a, "No longer")
    approve_batch(db, checker, secret, b)
    data, _, _ = payouts.bank_file(db, maker, b)
    assert b"50100000001" in data
    payouts.mark_sent(db, maker, b)
    payouts.mark_paid(db, maker, b, None)
    assert a.status == "paid" and a.payment_ref == f"Batch {b.id}" and a.loan_id
    loan = db.get(EmployeeLoan, a.loan_id)
    assert (loan.kind, loan.amount, loan.instalment, loan.start_year, loan.start_month) == ("advance", 2_000, 2_000, 2026, 11)
    assert db.query(Notification).filter_by(employee_id=e.id, title="Salary advance paid").count() == 1
    assert db.query(Notification).filter_by(employee_id=e.id, title="Salary credited").count() == 0
    after = svc.available(db, e)                                              # its own loan not counted twice
    assert after["earned"]["net"] == before["earned"]["net"] and after["available"] == before["available"]
    assert svc.not_computed(db, 2026, 11)[0]["employee_id"] == e.id
    assert svc.outstanding(db)[0]["balance"] == 2_000.0
    r = payroll_service.compute_payroll(db, e.id, 11, 2026)
    assert r.loan_recovery == 2_000.0
    assert svc.outstanding(db) == [] and svc.not_computed(db, 2026, 11) == []
    svc.paid_outside(db, maker, c, "Cash on 10 Nov")                          # the cash-paid worker
    other = svc.approve(db, maker, svc.ask(db, worker(db, "Gita"), 500, None))
    third = svc.approve(db, maker, svc.ask(db, worker(db, "Hari"), 500, None))
    third.entity_id = 999
    db.commit()
    with pytest.raises(HTTPException) as x:                                   # one batch, one company
        payouts.prepare(db, maker, {"source": "advances", "mode": "file"})
    assert x.value.detail[0]["loc"][-1] == "entity_id"
    assert payouts.prepare(db, maker, {"source": "advances", "mode": "file", "entity_id": 999}).count == 1
    assert other.status == "approved"
    assert c.status == "paid" and c.payment_ref == "outside" and c.loan_id


def test_razorpayx_paid_then_reversed(db, sync_send):
    maker, checker, secret = hr_team(db)
    razorpayx(db, maker)
    turn_on(db, maker)
    e = worker(db)
    a = svc.approve(db, maker, svc.ask(db, e, 1_000, None))
    b = payouts.prepare(db, maker, {"source": "advances", "mode": "payout"})
    approve_batch(db, checker, secret, b)
    db.refresh(b)
    ln = b.lines[0]
    assert ln.status == "paid" and a.status == "paid" and a.payment_ref == ln.utr
    assert face_stub._rzp["payouts"][ln.rzp_payout_id]["purpose"] == "salary"
    loan_id = a.loan_id
    payouts._apply(db, ln, {"id": ln.rzp_payout_id, "status": "reversed", "utr": ln.utr})
    db.commit()
    assert a.status == "approved" and a.loan_id is None and db.get(EmployeeLoan, loan_id).status == "cancelled"
    assert payroll_service.compute_payroll(db, e.id, 11, 2026).loan_recovery == 0


def test_journal_has_the_advance(db):
    from test_statutory_dues import company
    from app.services import accounting
    ent = company(db)
    maker, _, _ = hr_team(db)
    svc.save_settings(db, maker, ent, {"enabled": True})
    e = worker(db)
    a = svc.approve(db, maker, svc.ask(db, e, 1_000, None))
    a.entity_id = ent.id
    svc.paid_outside(db, maker, a, "Cash on 10 Nov")
    a.paid_at = datetime(2026, 11, 10, 9)                                   # paid in November, whatever today is
    db.commit()
    j = accounting.journal(db, ent, 2026, 11)
    by = {(l["ledger_key"], bool(l["debit"])): l for l in j["lines"]}
    assert j["advances"] == 1 and j["balanced"]
    assert by[("loans", True)]["debit"] == 1_000.0 and by[("advance_bank", False)]["credit"] == 1_000.0


def test_routes(db):
    from fastapi import FastAPI

    from app.core.database import get_db
    from app.core.dependencies import get_current_user
    from app.routers import advances as routes
    maker, _, _ = hr_team(db)
    e = worker(db)
    api = FastAPI()
    api.include_router(routes.router, prefix="/api")
    who = {"u": maker}
    api.dependency_overrides[get_db] = lambda: db
    api.dependency_overrides[get_current_user] = lambda: who["u"]
    c = TestClient(api)
    assert c.put("/api/advances/settings", json={"enabled": True}).json()["enabled"] is True
    who["u"] = e
    me = c.get("/api/advances/me").json()
    assert me["can_ask"] and me["requests"] == []
    r = c.post("/api/advances/me", json={"amount": 1_000, "reason": "Rent"})
    assert r.status_code == 201, r.text
    aid = r.json()["id"]
    assert c.get("/api/advances").status_code == 403                          # not pay HR
    who["u"] = maker
    assert c.get("/api/advances", params={"status": "requested"}).json()[0]["id"] == aid
    assert c.post(f"/api/advances/{aid}/approve", json={}).json()["status"] == "approved"


def test_asked_at_month_end_is_approved_the_next_day(db):
    maker, _, _ = hr_team(db)
    turn_on(db, maker, open_to=31)
    e = worker(db)
    NOW["t"] = datetime(2026, 11, 28, 12, tzinfo=ZoneInfo("Asia/Kolkata"))
    a = svc.ask(db, e, 1_000, "Rent")
    NOW["t"] = datetime(2026, 12, 1, 10, tzinfo=ZoneInfo("Asia/Kolkata"))      # no December attendance yet
    assert svc.approve(db, maker, a).status == "approved"                    # November's limit, not December's
