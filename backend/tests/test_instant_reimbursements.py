"""Roadmap 28 N: instant reimbursements: "pay now" at approval (asked by the person, the company's setting), the
"claims" payment-batch source (what's in, what's left out), paid by bank file and the fake RazorpayX, the claim
paid and never again by the payroll, a stamped claim not picked, a reversal back to "pay now", unticking to the
salary, travel advances paid through a batch, and the journal.

    pytest tests/test_instant_reimbursements.py -v
"""
import sys
from datetime import date, datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

import app.models.advance  # noqa: F401
import app.models.benefits  # noqa: F401
import app.models.payout  # noqa: F401
from app.models.attendance import AttendanceLog
from app.models.compliance import EmployeeStatutory
from app.models.notification import Notification
from app.services import expenses as svc
from app.services import location_service, mfa, payouts, payroll_service
from test_payouts import approve as approve_batch, razorpayx, with_2step
from test_punches import db, make_employee  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit
TODAY = date(2026, 11, 10)
sys.path.insert(0, str(Path(__file__).parent / "face_stub"))
import face_stub  # noqa: E402


@pytest.fixture(autouse=True)
def setup(monkeypatch, tmp_path):
    now = datetime(2026, 11, 10, 12, tzinfo=ZoneInfo("Asia/Kolkata"))
    monkeypatch.setattr(location_service, "utc_now", lambda: now.astimezone(ZoneInfo("UTC")))
    monkeypatch.setattr(svc, "FILES_DIR", str(tmp_path))
    monkeypatch.setattr(svc, "_whatsapp", lambda db, emp, text: None)
    face_stub._rzp.update({"contacts": {}, "fund_accounts": {}, "payouts": {}, "by_key": {}, "seq": 0})
    monkeypatch.setattr(payouts, "_client_factory",
                        lambda: TestClient(face_stub.app, base_url="http://testserver/mock/razorpayx"))


@pytest.fixture
def sync_send(monkeypatch, db):
    monkeypatch.setattr(payouts, "start_sending", lambda bid: payouts.send(db, db.get(payouts.PayoutBatch, bid)))


def team(db, cash=False):
    hr = make_employee(db, "Hr", role="admin")
    checker = make_employee(db, "Checker", role="admin")
    secret = with_2step(db, checker)
    ravi = make_employee(db, "Ravi")
    ravi.monthly_salary = 31_000
    db.add(EmployeeStatutory(employee_id=ravi.id, bank_account=None if cash else "50100000077",
                             bank_ifsc=None if cash else "HDFC0000123", payment_mode="cash" if cash else "bank"))
    db.commit()
    return hr, checker, secret, ravi


def approved(db, hr, ravi, amount=1200, pay_now=True, asked=None, title="Site visit"):
    c = svc.create_claim(db, ravi, title)
    svc.add_line(db, c, {"date": TODAY - timedelta(days=1), "category": "local_conveyance", "description": "Taxi",
                         "amount": amount})
    svc.submit(db, c, ravi, asked)
    svc.hr_decide(db, c, hr, True, None, None, pay_now)
    return c


def test_pay_now_at_approval_asked_and_the_setting(db):
    hr, _, _, ravi = team(db)
    c = approved(db, hr, ravi, pay_now=None, asked=True)
    assert c.pay_now_asked is True and c.pay_now is False                     # the company's setting: off
    assert db.query(Notification).filter(Notification.message.like("%comes with your next salary%")).count() == 1
    svc.save_policy(db, None, {"pay_now_default": True})
    c2 = approved(db, hr, ravi, pay_now=None, title="Tools")
    assert c2.pay_now is True
    assert db.query(Notification).filter(Notification.message.like("%paid to your bank account soon%")).count() == 1
    assert approved(db, hr, ravi, pay_now=False, title="Lunch").pay_now is False   # HR's choice wins
    v = svc.claim_view(db, c2, hr)
    assert v["pay_now"] is True and v["pay_now_asked"] is False


def test_paid_by_bank_file_and_not_by_the_payroll(db):
    hr, checker, secret, ravi = team(db)
    payouts.save_account(db, hr, None, {"account_number": "50200011112222", "ifsc": "HDFC0000001"})
    now = approved(db, hr, ravi, 1200)
    later = approved(db, hr, ravi, 300, pay_now=False, title="Lunch")
    b = payouts.prepare(db, hr, {"source": "claims", "mode": "file"})
    assert b.source == "claims" and b.count == 1 and b.total == 1200 and b.lines[0].claim_id == now.id
    with pytest.raises(HTTPException):                                       # in a live batch
        svc.set_pay_now(db, now, hr, False)
    db.add(AttendanceLog(employee_id=ravi.id, date=date(2026, 11, 2), login_time=datetime(2026, 11, 2, 10),
                         logout_time=datetime(2026, 11, 2, 19)))
    db.commit()
    total, items, ids = svc.payroll_items(db, ravi.id, 2026, 11)
    assert ids == [later.id] and total == 300                                 # the pay-now claim is not in it
    approve_batch(db, checker, secret, b)
    data, _, _ = payouts.bank_file(db, hr, b)
    assert b"50100000077" in data
    payouts.mark_sent(db, hr, b)
    payouts.mark_paid(db, hr, b, None)
    assert (now.status, now.paid_via, now.payment_ref) == ("paid", "now", f"Batch {b.id}")
    assert db.query(Notification).filter_by(employee_id=ravi.id, title="Expense claim paid").count() == 1
    assert db.query(Notification).filter_by(employee_id=ravi.id, title="Salary credited").count() == 0
    rec = payroll_service.compute_payroll(db, ravi.id, 11, 2026)
    assert rec.reimbursement == 300                                            # paid once
    with pytest.raises(HTTPException):
        payouts.prepare(db, hr, {"source": "claims", "mode": "file", "trips": False})   # nothing left to pay now


def test_stamped_claim_not_picked_and_untick_to_salary(db):
    hr, _, _, ravi = team(db)
    c = approved(db, hr, ravi, 500, pay_now=False)
    db.add(AttendanceLog(employee_id=ravi.id, date=date(2026, 11, 2), login_time=datetime(2026, 11, 2, 10),
                         logout_time=datetime(2026, 11, 2, 19)))
    db.commit()
    payroll_service.compute_payroll(db, ravi.id, 11, 2026)
    db.refresh(c)
    assert c.payroll_month == 11
    with pytest.raises(HTTPException) as e:                                   # stamped to a payslip
        svc.set_pay_now(db, c, hr, True)
    assert "computed payslip" in e.value.detail
    d = approved(db, hr, ravi, 800, title="Tools")
    svc.set_pay_now(db, d, hr, False)
    assert d.pay_now is False and svc.payroll_items(db, ravi.id, 2026, 11)[2] == [c.id, d.id]


def test_razorpayx_paid_then_reversed_back_to_pay_now(db, sync_send):
    hr, checker, secret, ravi = team(db)
    razorpayx(db, hr)
    c = approved(db, hr, ravi, 1500)
    b = payouts.prepare(db, hr, {"source": "claims", "mode": "payout"})
    approve_batch(db, checker, secret, b)
    db.refresh(b)
    ln = b.lines[0]
    assert ln.status == "paid" and c.status == "paid" and c.payment_ref == ln.utr
    payouts._apply(db, ln, {"id": ln.rzp_payout_id, "status": "reversed", "utr": ln.utr})
    db.commit()
    assert c.status == "approved" and c.pay_now is True and c.paid_via is None
    assert svc.payroll_items(db, ravi.id, 2026, 11)[2] == []                  # still with its batch, not the payroll
    other = make_employee(db, "Other", role="admin")                       # not who prepared it, with a 2-step code
    payouts.retry_line(db, other, ln, mfa.totp(with_2step(db, other)), "app")  # retried in its batch
    assert ln.status == "paid" and c.status == "paid" and c.paid_via == "now"


def test_cash_people_left_out_and_travel_advances(db):
    hr, checker, secret, ravi = team(db)
    payouts.save_account(db, hr, None, {"account_number": "50200011112222", "ifsc": "HDFC0000001"})
    sita = make_employee(db, "Sita")
    db.add(EmployeeStatutory(employee_id=sita.id, payment_mode="cash"))
    db.commit()
    approved(db, hr, sita, 400, title="Cash person")
    t = svc.create_trip(db, ravi, {"from_place": "Pune", "to_place": "Delhi", "start_date": "2026-11-20",
                                   "end_date": "2026-11-22", "purpose": "Expo", "mode": "train",
                                   "estimated_cost": 9000, "advance_amount": 5000})
    assert t.status == "pending_hr"                                           # no manager: straight to HR
    svc.trip_hr_decide(db, t, hr, True, None, advance=4000)
    b = payouts.prepare(db, hr, {"source": "claims", "mode": "file"})
    assert [l.trip_id for l in b.lines] == [t.id] and b.lines[0].amount == 4000
    assert "cash" in b.left_out[0]["why"].lower()
    approve_batch(db, checker, secret, b)
    payouts.bank_file(db, hr, b)
    payouts.mark_sent(db, hr, b)
    payouts.mark_paid(db, hr, b, None)
    assert t.advance_paid == 4000 and t.advance_payment_ref == f"Batch {b.id}" and t.advance_paid_by == checker.id
    with pytest.raises(HTTPException):
        svc.pay_advance(db, t, hr, 4000)                                       # paid already


def test_journal_has_claims_paid_now(db):
    from app.services import accounting
    from test_statutory_dues import company
    ent = company(db)
    hr, checker, secret, ravi = team(db)
    ravi.department = "Sales"
    db.commit()
    payouts.save_account(db, hr, None, {"account_number": "50200011112222", "ifsc": "HDFC0000001"})
    approved(db, hr, ravi, 1200)
    b = payouts.prepare(db, hr, {"source": "claims", "mode": "file", "trips": False})
    approve_batch(db, checker, secret, b)
    payouts.bank_file(db, hr, b)
    payouts.mark_sent(db, hr, b)
    payouts.mark_paid(db, hr, b, None)
    now = datetime.utcnow()
    j = accounting.journal(db, ent, now.year, now.month)
    by = {(l["ledger_key"], bool(l["debit"])): l for l in j["lines"]}
    assert j["claims_now"] == 1 and j["balanced"]
    assert by[("reimbursements", True)]["debit"] == 1200 and by[("claims_bank", False)]["credit"] == 1200


def test_routes(db):
    from fastapi import FastAPI

    from app.core.database import get_db
    from app.core.dependencies import get_current_user
    from app.routers import expenses as routes
    hr, _, _, ravi = team(db)
    api = FastAPI()
    api.include_router(routes.router, prefix="/api")
    who = {"u": ravi}
    api.dependency_overrides[get_db] = lambda: db
    api.dependency_overrides[get_current_user] = lambda: who["u"]
    c = TestClient(api)
    cid = c.post("/api/expenses/claims", json={"title": "Visit"}).json()["id"]
    c.post(f"/api/expenses/claims/{cid}/lines", json={"date": str(TODAY - timedelta(days=1)), "category": "local_conveyance",
                                                      "description": "Taxi", "amount": 600})
    r = c.post(f"/api/expenses/claims/{cid}/submit", json={"pay_now": True})
    assert r.status_code == 200, r.text
    assert r.json()["pay_now_asked"] is True
    who["u"] = hr
    r = c.post(f"/api/expenses/claims/{cid}/hr/approve", json={"pay_now": True})
    assert r.status_code == 200, r.text
    assert r.json()["pay_now"] is True
    r = c.post(f"/api/expenses/claims/{cid}/pay-now", json={"pay_now": False})
    assert r.json()["pay_now"] is False


def test_policy_route_saves_pay_now_default(db):
    from fastapi import FastAPI

    from app.core.database import get_db
    from app.core.dependencies import get_current_user
    from app.models.org import LegalEntity
    from app.routers import expenses as routes
    hr, _, _, ravi = team(db)
    ent = LegalEntity(name="ABC", country="IN", currency="INR", timezone="Asia/Kolkata", is_default=True,
                      payroll_pack="india")
    db.add(ent)
    db.commit()
    api = FastAPI()
    api.include_router(routes.router, prefix="/api")
    api.dependency_overrides[get_db] = lambda: db
    api.dependency_overrides[get_current_user] = lambda: hr
    c = TestClient(api)
    r = c.put("/api/expenses/policy", json={"pay_now_default": True})
    assert r.status_code == 200, r.text
    assert c.get("/api/expenses/policy").json()["pay_now_default"] is True                   # kept through the route
