"""Roadmap 26 A: payment batches: the sources (held / cash / already in a batch left out), the maker and the checker
(a different person, their 2-step code), limits and the balance; bank files in each preset and a custom layout;
"sent" and "paid" with failures; RazorpayX payouts against the fake (the stub, in-process): contact and fund account
made once and again after a bank change, idempotent keys, a failure and its retry, the signed webhook, the
10-minute check; paid on the payslip; reconciliation; the reopen guard.

    pytest tests/test_payouts.py -v
"""
import hashlib
import hmac
import json
import sys
from datetime import date, datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

import app.models.pay_inputs  # noqa: F401
import app.models.payout  # noqa: F401
import app.models.salary  # noqa: F401
from app.models.attendance import AttendanceLog
from app.models.compliance import EmployeeStatutory
from app.models.payout import BankFileLayout, PayoutLine
from app.models.payroll import PayrollRecord
from app.models.security import AccountSecurity
from app.core.errors import AppError
from app.services import bank_files, location_service, mfa, payroll_service, payouts as svc, secretbox
from test_punches import db, make_employee  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit
OCT = [date(2026, 10, d) for d in range(1, 32)]
WORKDAYS = [d for d in OCT if d.weekday() != 6]
sys.path.insert(0, str(Path(__file__).parent / "face_stub"))
import face_stub  # noqa: E402


@pytest.fixture(autouse=True)
def setup(monkeypatch):
    now = datetime(2026, 11, 10, 12, tzinfo=ZoneInfo("Asia/Kolkata"))
    monkeypatch.setattr(location_service, "utc_now", lambda: now.astimezone(ZoneInfo("UTC")))
    face_stub._rzp.update({"contacts": {}, "fund_accounts": {}, "payouts": {}, "by_key": {}, "seq": 0})
    monkeypatch.setattr(svc, "_client_factory",
                        lambda: TestClient(face_stub.app, base_url="http://testserver/mock/razorpayx"))


@pytest.fixture
def sync_send(monkeypatch, db):
    """Payouts go out at once in the test's session (not a background thread)."""
    monkeypatch.setattr(svc, "start_sending", lambda bid: svc.send(db, db.get(svc.PayoutBatch, bid)))


def work(db, emp, days):
    for d in days:
        db.add(AttendanceLog(employee_id=emp.id, date=d, login_time=datetime.combine(d, time(10)),
                             logout_time=datetime.combine(d, time(19))))
    db.commit()


def with_2step(db, emp) -> str:
    secret = mfa.new_secret()
    db.add(AccountSecurity(employee_id=emp.id, mfa_secret=secretbox.seal(secret), mfa_enabled_at=datetime.utcnow()))
    db.commit()
    return secret


def team(db, salaries=(20_000.0, 15_000.0)):
    maker = make_employee(db, "Maker", role="admin")
    checker = make_employee(db, "Checker", role="admin")
    secret = with_2step(db, checker)
    people = []
    for i, sal in enumerate(salaries):
        e = make_employee(db, f"Worker{i}")
        e.monthly_salary, e.employee_code = sal, f"W{i}"
        db.add(EmployeeStatutory(employee_id=e.id, bank_account=f"5010000000{i}", bank_ifsc="HDFC0000123",
                                 bank_name="HDFC Bank", payment_mode="bank"))
        db.commit()
        work(db, e, WORKDAYS)
        r = payroll_service.compute_payroll(db, e.id, 10, 2026)
        r.status = "final"
        db.commit()
        people.append(e)
    return maker, checker, secret, people


def approve(db, checker, secret, b):
    return svc.approve(db, checker, b, mfa.totp(secret), "app")


def razorpayx(db, maker):
    svc.save_account(db, maker, None, {"account_number": "2323230000000001", "ifsc": "YESB0CMSNOC",
                                       "provider": "razorpayx", "rzp_key_id": "rzp_test_x", "rzp_key_secret": "s3cret",
                                       "rzp_webhook_secret": "whsec", "rzp_account_number": "2323230000000001"})


# ─────────────────────────────────────────────────────────────── sources, maker / checker, bank files

def test_sources_leave_out_held_cash_and_taken(db):
    from app.services import salary_holds
    maker, checker, secret, (a, b) = team(db)
    c = make_employee(db, "Cashy")
    c.monthly_salary = 10_000.0
    db.add(EmployeeStatutory(employee_id=c.id, payment_mode="cash"))
    db.commit()
    work(db, c, WORKDAYS)
    payroll_service.compute_payroll(db, c.id, 10, 2026).status = "final"
    db.commit()
    rec_b = db.query(PayrollRecord).filter_by(employee_id=b.id).one()
    rec_b.payment_status = "held"
    db.commit()
    batch = svc.prepare(db, maker, {"source": "month", "year": 2026, "month": 10})
    assert [ln.name for ln in batch.lines] == ["Worker0"]
    why = {x["name"]: x["why"] for x in batch.left_out}
    assert why == {"Worker1": "Salary on hold", "Cashy": "Paid in cash, or no bank account on file"}
    with pytest.raises(HTTPException) as e:
        svc.prepare(db, maker, {"source": "month", "year": 2026, "month": 10})            # Worker0 is taken now
    assert e.value.status_code == 409


def test_maker_checker_code_limits_and_the_file(db):
    maker, checker, secret, people = team(db)
    b = svc.prepare(db, maker, {"source": "month", "year": 2026, "month": 10})
    with pytest.raises(HTTPException) as e:
        svc.approve(db, maker, b, "123456")
    assert e.value.status_code == 403                                                     # not who prepared it
    other = make_employee(db, "NoTwoStep", role="admin")
    with pytest.raises(HTTPException) as e:
        svc.approve(db, other, b, "123456")
    assert e.value.status_code == 409 and "2-step" in e.value.detail
    with pytest.raises(HTTPException) as e:
        svc.approve(db, checker, b, "000000", "app")
    assert e.value.detail[0]["loc"][-1] == "code"
    acct = svc.account_for(db, None)
    assert acct is None
    svc.save_account(db, maker, None, {"account_number": "50200011112222", "ifsc": "HDFC0000001", "per_person_limit": 1000})
    with pytest.raises(HTTPException) as e:
        approve(db, checker, secret, b)
    assert e.value.status_code == 409 and "per-person limit" in e.value.detail
    svc.save_account(db, maker, None, {"per_person_limit": 500_000})
    approve(db, checker, secret, b)
    assert b.status == "approved" and b.approved_method == "app"
    bank_files.ensure_presets(db)
    hdfc = db.query(BankFileLayout).filter_by(preset="hdfc").one()
    svc.save_account(db, maker, None, {"layout_id": hdfc.id})
    data, name, _ = svc.bank_file(db, maker, b)
    assert "IFT" in {ln.pay_mode for ln in b.lines}                      # the same bank as the company
    text = data.decode()
    assert name.endswith("_hdfc.csv") and "50100000000" in text and text.startswith("I,")    # same bank: I
    svc.mark_sent(db, maker, b)
    failed = b.lines[1]
    svc.mark_paid(db, maker, b, [{"line_id": failed.id, "reason": "Account closed"}])
    assert [ln.status for ln in b.lines] == ["paid", "failed"] and b.status == "failures"
    paid_rec = db.get(PayrollRecord, b.lines[0].record_id)
    assert paid_rec.paid_at is not None
    rec = svc.reconciliation(db, 2026, 10)
    assert rec["paid"]["count"] == 1 and rec["failed"]["count"] == 1 and rec["not_in_batch"]["count"] == 0
    svc.write_off(db, maker, failed, "Cash on 3 Dec")
    assert failed.status == "outside" and b.status == "done"


@pytest.mark.parametrize("preset", ["generic", "hdfc", "icici", "sbi", "axis", "kotak"])
def test_each_preset_renders(db, preset):
    bank_files.ensure_presets(db)
    layout = db.query(BankFileLayout).filter_by(preset=preset).one()
    rows = [{"name": "Ravi Kumar", "account": "123456789012", "ifsc": "ICIC0000001", "amount": 25_000.5,
             "narration": "Salary Oct 2026", "code": "E1", "email": "r@x.in", "phone": "+919800000001",
             "bank_name": "ICICI", "ref": "HRMS1", "bene_code": "E1"},
            {"name": "Asha", "account": "999", "ifsc": "SBIN0000001", "amount": 600_000, "narration": "Salary",
             "code": "E2", "email": "", "phone": "", "bank_name": "", "ref": "HRMS2", "bene_code": "E2"}]
    data, ext = bank_files.render(layout, rows, "50200011112222", "HDFC0000001", date(2026, 11, 1))
    text = data.decode()
    assert ext == "csv" and "123456789012" in text and "25000.50" in text and "600000.00" in text
    if any(c["field"] == "pay_type" for c in layout.columns):
        codes = layout.codes
        assert codes["imps"] in text and codes["rtgs"] in text                # 25,000.50 IMPS; 6 lakh RTGS


def test_custom_layout_checks_and_total_row():
    with pytest.raises(HTTPException) as e:
        bank_files.clean_layout({"name": "Mine", "columns": [{"field": "name"}]})
    assert "account" in e.value.detail[0]["msg"]
    clean = bank_files.clean_layout({"name": "Mine", "separator": "|", "total_row": True, "file_type": "txt",
                                     "columns": [{"field": "account"}, {"field": "ifsc"}, {"field": "amount"},
                                                 {"field": "fixed", "fixed": "SAL"}, {"field": "name"}]})
    layout = BankFileLayout(**clean)
    data, ext = bank_files.render(layout, [{"name": "A", "account": "1", "ifsc": "X", "amount": 10},
                                           {"name": "B", "account": "2", "ifsc": "Y", "amount": 5}], None, None,
                                  date(2026, 11, 1))
    lines = data.decode().strip().split("\r\n")
    assert ext == "txt" and lines[1] == "1|X|10.00|SAL|A" and lines[-1].endswith("|TOTAL (2)") and "15.00" in lines[-1]


# ─────────────────────────────────────────────────────────────── RazorpayX

def test_payouts_paid_with_utr_contacts_kept_and_retry(db, sync_send):
    maker, checker, secret, people = team(db, (20_000.0, 15_000.0))
    db.query(PayrollRecord).filter_by(employee_id=people[1].id).one().net_salary = 12_345.13   # the fake fails .13 once
    db.commit()
    razorpayx(db, maker)
    b = svc.prepare(db, maker, {"source": "month", "year": 2026, "month": 10, "mode": "payout"})
    approve(db, checker, secret, b)
    db.refresh(b)
    ok, bad = b.lines
    assert ok.status == "paid" and ok.utr and ok.pay_mode == "IMPS"
    assert db.get(PayrollRecord, ok.record_id).payment_ref == ok.utr
    assert bad.status == "failed" and "bank is down" in bad.failure_reason and b.status == "failures"
    st = db.query(EmployeeStatutory).filter_by(employee_id=people[0].id).one()
    assert st.rzp_contact_id.startswith("cont_") and st.rzp_fund_account_id.startswith("fa_")
    contacts = len(face_stub._rzp["contacts"])
    with pytest.raises(HTTPException) as e:
        svc.retry_line(db, maker, bad)                                       # the maker: refused
    assert e.value.status_code == 403
    with pytest.raises(HTTPException) as e:
        svc.retry_line(db, checker, bad)                                     # no 2-step code
    assert e.value.status_code == 422
    other = make_employee(db, "Checker2", role="admin")                     # a fresh code (no reuse)
    svc.retry_line(db, other, bad, mfa.totp(with_2step(db, other)), "app")
    assert bad.status == "paid" and bad.attempt == 1 and b.status == "done"
    assert len(face_stub._rzp["contacts"]) == contacts                       # made once a person
    st.bank_account, st.bank_ifsc = "77700000001", "ICIC0000001"            # a new bank account
    db.commit()
    x = svc.provider(svc.account_for(db, None))
    fa1 = st.rzp_fund_account_id
    assert svc._ensure_fund_account(db, x, people[0], st) != fa1


def test_idempotent_key_and_signed_webhook(db, sync_send):
    from app.services.razorpayx import RazorpayX
    maker, checker, secret, people = team(db, (20_000.0,))
    razorpayx(db, maker)
    x = svc.provider(svc.account_for(db, None))
    st = db.query(EmployeeStatutory).filter_by(employee_id=people[0].id).one()
    fa = svc._ensure_fund_account(db, x, people[0], st)
    p1 = x.payout(fa, 100, "IMPS", "ref", "Salary", "hrms-99-0")
    p2 = x.payout(fa, 100, "IMPS", "ref", "Salary", "hrms-99-0")
    assert p1["id"] == p2["id"] and isinstance(x, RazorpayX)
    b = svc.prepare(db, maker, {"source": "month", "year": 2026, "month": 10, "mode": "payout"})
    approve(db, checker, secret, b)
    ln = b.lines[0]
    rec = db.get(PayrollRecord, ln.record_id)
    assert ln.status == "paid" and rec.paid_at is not None
    body = json.dumps({"event": "payout.reversed", "payload": {"payout": {"entity": {
        "id": ln.rzp_payout_id, "status": "reversed", "utr": ln.utr,
        "status_details": {"description": "Beneficiary account is closed"}}}}}).encode()
    with pytest.raises(HTTPException) as e:
        svc.webhook(db, body, "bad")
    assert e.value.status_code == 401
    sig = hmac.new(b"whsec", body, hashlib.sha256).hexdigest()
    assert svc.webhook(db, body, sig)["status"] == "reversed"
    db.refresh(rec)
    assert rec.paid_at is None and ln.failure_reason == "Beneficiary account is closed"
    unknown = json.dumps({"payload": {"payout": {"entity": {"id": "pout_unknown"}}}}).encode()
    with pytest.raises(HTTPException) as e:                                  # not signed for this body: refused
        svc.webhook(db, unknown, sig)
    assert e.value.status_code == 401
    assert svc.webhook(db, unknown, hmac.new(b"whsec", unknown, hashlib.sha256).hexdigest()) == \
        {"ok": True, "matched": False}


def test_poll_and_balance(db, sync_send, monkeypatch):
    from app.services.razorpayx import RazorpayX
    maker, checker, secret, people = team(db, (20_000.0,))
    razorpayx(db, maker)
    monkeypatch.setattr(RazorpayX, "balance", lambda self: 1.0)
    b = svc.prepare(db, maker, {"source": "month", "year": 2026, "month": 10, "mode": "payout"})
    with pytest.raises(HTTPException) as e:
        approve(db, checker, secret, b)
    assert e.value.status_code == 409 and "balance" in e.value.detail
    monkeypatch.setattr(RazorpayX, "balance", lambda self: None)
    approve(db, checker, secret, b)
    ln = b.lines[0]
    ln.status, ln.updated_at = "processing", datetime.utcnow() - timedelta(minutes=11)
    db.commit()
    assert svc.poll(db) == 1 and ln.status == "paid"


def test_reopen_guard(db, sync_send):
    maker, checker, secret, people = team(db, (20_000.0,))
    b = svc.prepare(db, maker, {"source": "month", "year": 2026, "month": 10})
    rec = db.get(PayrollRecord, b.lines[0].record_id)
    svc.reopen_guard(db, rec)                                                  # a draft batch: its line is cancelled
    assert b.lines[0].status == "cancelled"
    b2 = svc.prepare(db, maker, {"source": "month", "year": 2026, "month": 10})
    approve(db, checker, secret, b2)
    with pytest.raises(HTTPException) as e:
        svc.reopen_guard(db, rec)
    assert e.value.status_code == 409


def test_own_salary_needs_another_approver(db):
    maker, checker, secret, people = team(db, (20_000.0,))
    checker.monthly_salary = 30_000.0
    db.add(EmployeeStatutory(employee_id=checker.id, bank_account="11122233344", bank_ifsc="HDFC0000123",
                             payment_mode="bank"))
    db.commit()
    work(db, checker, WORKDAYS)
    payroll_service.compute_payroll(db, checker.id, 10, 2026).status = "final"
    db.commit()
    b = svc.prepare(db, maker, {"source": "month", "year": 2026, "month": 10})
    assert b.count == 2
    view = svc.batch_view(db, b, checker)
    assert view["can_approve"] and "held back" in view["approve_note"]
    approve(db, checker, secret, b)                                  # approved without the checker's own line
    db.refresh(b)
    own = next(ln for ln in b.lines if ln.employee_id == checker.id)
    assert b.status == "approved" and own.status == "cancelled" and b.count == 1
    assert round(b.total, 2) == round(sum(ln.amount for ln in b.lines if ln.status != "cancelled"), 2)
    assert [x["name"] for x in b.left_out if "own salary" in x["why"]] == ["Checker"]
    b2 = svc.prepare(db, maker, {"source": "month", "year": 2026, "month": 10})   # the held payslip, alone
    assert [ln.employee_id for ln in b2.lines] == [checker.id]
    assert not svc.batch_view(db, b2, checker)["can_approve"]
    with pytest.raises(HTTPException) as e:
        approve(db, checker, secret, b2)
    assert e.value.status_code == 403 and "own salary" in e.value.detail
    third = make_employee(db, "Third", role="admin")
    approve(db, third, with_2step(db, third), b2)
    assert b2.status == "approved"


def test_a_failed_bank_file_line_is_paid_again_in_a_new_batch(db):
    maker, checker, secret, people = team(db)
    b = svc.prepare(db, maker, {"source": "month", "year": 2026, "month": 10})
    approve(db, checker, secret, b)
    svc.bank_file(db, maker, b)
    svc.mark_sent(db, maker, b)
    failed = b.lines[1]
    svc.mark_paid(db, maker, b, [{"line_id": failed.id, "reason": "Account closed"}])
    assert b.status == "failures"
    again = svc.prepare(db, maker, {"source": "month", "year": 2026, "month": 10})   # the failed payslip only
    assert [ln.record_id for ln in again.lines] == [failed.record_id]
    db.refresh(b)
    assert failed.status == "moved" and f"batch #{again.id}" in failed.note and b.status == "done"
    with pytest.raises(AppError) as e:
        svc.prepare(db, maker, {"source": "month", "year": 2026, "month": 10})      # now taken by the new batch
    assert e.value.code == "duplicate_batch" and f"#{again.id}" in e.value.detail
