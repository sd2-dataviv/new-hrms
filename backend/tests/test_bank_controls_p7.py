"""§66 phase 7: payroll-to-bank controls. The file made once with its hash (B2), the batch against the payroll
register (B3), the pay date as the value date (B4), duplicates (B5), the bank's response file and a rejected file
(B6), reconciliation per currency with off-cycle and Gulf pay (B7), masking and who downloads (B8), and the old
direct salary files answering 410 (B1).

    pytest tests/test_bank_controls_p7.py -v
"""
import hashlib
import os
from datetime import date, datetime
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient
from starlette.exceptions import HTTPException

import app.models.pay_inputs  # noqa: F401
import app.models.salary  # noqa: F401
from app.core import access_areas
from app.core.dependencies import get_current_user
from app.core.errors import AppError
from app.models.audit_log import AuditLog
from app.models.compliance import EmployeeStatutory
from app.models.hr_access_role import HRAccessRole
from app.models.payout import BankFileLayout, PayoutResponse
from app.models.payroll import PayrollRecord
from app.routers import compliance as compliance_routes
from app.routers import gulf as gulf_routes
from app.routers import offcycle as offcycle_routes
from app.routers import payouts as payout_routes
from app.routers import salary_holds as holds_routes
from app.services import bank_files, location_service, mfa, payouts as svc
from test_file_links_48 import _api
from test_payouts import approve, team, with_2step
from test_punches import db, make_employee  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def clock(monkeypatch):
    def at(day: date, hour: int = 12):
        now = datetime(day.year, day.month, day.day, hour, tzinfo=ZoneInfo("Asia/Kolkata"))
        monkeypatch.setattr(location_service, "utc_now", lambda: now.astimezone(ZoneInfo("UTC")))
    at(date(2026, 11, 10))
    return at


def layout(db, preset):
    bank_files.ensure_presets(db)
    return db.query(BankFileLayout).filter_by(preset=preset).one()


def ready(db, preset="sbi", **batch):
    maker, checker, secret, people = team(db)
    svc.save_account(db, maker, None, {"account_number": "30000000001", "ifsc": "SBIN0000001",
                                       "layout_id": layout(db, preset).id})
    b = svc.prepare(db, maker, {"source": "month", "year": 2026, "month": 10, **batch})
    return maker, checker, secret, people, b


def code_of(e) -> str:
    return getattr(e.value, "code", None)


# ─────────────────────────────────────────────────────────────── B2 the file and its evidence

def test_the_file_is_made_once_and_every_download_gives_the_same_bytes(db):
    maker, checker, secret, people, b = ready(db)
    approve(db, checker, secret, b)
    data, name, sha = svc.bank_file(db, maker, b)
    assert sha == hashlib.sha256(data).hexdigest() == b.file_sha256 and b.file_size == len(data)
    assert (b.file_rows, b.file_total, b.file_generated_by) == (2, round(sum(ln.amount for ln in b.lines), 3), maker.id)
    again, name2, sha2 = svc.bank_file(db, maker, b)
    assert (again, name2, sha2) == (data, name, sha)
    acts = [(a.action, (a.details or {}).get("sha256")) for a in db.query(AuditLog).filter(
        AuditLog.action.in_(("payout_file_generated", "payout_file_downloaded"))).order_by(AuditLog.id)]
    assert acts == [("payout_file_generated", sha), ("payout_file_downloaded", sha)]
    view = svc.batch_view(db, b, maker)
    assert view["file"]["sha256"] == sha and view["file"]["generated_by"] == "Maker"
    os.remove(b.file_path)
    with pytest.raises(AppError) as e:
        svc.bank_file(db, maker, b)
    assert code_of(e) == "file_missing"                                    # never made again


def test_the_api_sends_the_hash_and_an_auditor_never_gets_the_file(db):
    maker, checker, secret, people, b = ready(db)
    approve(db, checker, secret, b)
    who = {"u": maker}
    api = _api(db, payout_routes.router)
    api.dependency_overrides[get_current_user] = lambda: who["u"]
    c = TestClient(api)
    r = c.get(f"/api/payouts/batches/{b.id}/file")
    assert r.status_code == 200 and r.headers["x-file-sha256"] == hashlib.sha256(r.content).hexdigest()
    auditor = make_employee(db, "Audrey", role="admin")
    auditor.hr_role = "auditor"
    db.commit()
    who["u"] = auditor
    assert c.get(f"/api/payouts/batches/{b.id}/file").status_code == 403
    got = c.get(f"/api/payouts/batches/{b.id}").json()
    assert got["file"]["sha256"] == r.headers["x-file-sha256"]            # the hash, not the accounts
    assert access_areas.need("GET", "/api/payouts/batches/5/file") == ("payroll", "change", "approve")


# ─────────────────────────────────────────────────────────────── B3 against the payroll register

def test_approval_is_refused_while_the_batch_differs_from_the_register(db):
    maker, checker, secret, people, b = ready(db)
    view = svc.batch_view(db, b, checker)["register"]
    assert view["ok"] and view["difference"] == 0 and view["register_total"] == b.total
    rec = db.get(PayrollRecord, b.lines[0].record_id)
    rec.net_salary = rec.net_salary + 100                                  # changed outside the app's guards
    db.commit()
    reg = svc.batch_view(db, b, checker)["register"]
    assert not reg["ok"] and reg["difference"] == -100 and reg["lines"][0]["why"].startswith("The payslip's net")
    with pytest.raises(AppError) as e:
        approve(db, checker, secret, b)
    assert code_of(e) == "control_total_mismatch" and "difference -100.00" in e.value.detail
    rec.net_salary -= 100
    rec.currency = "AED"
    db.commit()
    assert svc.batch_view(db, b, checker)["register"]["lines"][0]["why"] == "Paid in AED"
    rec.currency = "INR"
    db.commit()
    other = db.get(PayrollRecord, b.lines[1].record_id)
    svc.reopen_guard(db, other)                                            # reopened: its draft line goes
    db.commit()
    assert (b.count, b.total) == (1, b.lines[0].amount)                    # and the batch is recounted
    approve(db, checker, secret, b)
    assert b.status == "approved"


# ─────────────────────────────────────────────────────────────── B4 the pay date

def test_the_pay_date_is_the_value_date_and_a_past_one_is_refused(db, clock):
    maker, checker, secret, people, b = ready(db)
    assert b.pay_date == date(2026, 11, 10)                                # the usual pay day (31 Oct) has passed
    with pytest.raises(HTTPException) as e:
        svc.update_batch(db, maker, b, {"pay_date": date(2026, 11, 9)})
    assert e.value.status_code == 422
    with pytest.raises(HTTPException) as e:
        svc.update_batch(db, checker, b, {"pay_date": date(2026, 11, 15)})
    assert e.value.status_code == 403                                      # only who prepared it
    svc.update_batch(db, maker, b, {"pay_date": date(2026, 11, 15)})
    approve(db, checker, secret, b)
    with pytest.raises(HTTPException):
        svc.update_batch(db, maker, b, {"pay_date": date(2026, 11, 16)})   # approved: no change
    data, _, _ = svc.bank_file(db, maker, b)
    assert "15/11/2026" in data.decode()                                   # SBI's value date column


def test_the_first_file_after_the_pay_date_is_refused(db, clock):
    maker, checker, secret, people, b = ready(db, pay_date="2026-11-12")
    approve(db, checker, secret, b)
    clock(date(2026, 11, 13))
    with pytest.raises(AppError) as e:
        svc.bank_file(db, maker, b)
    assert code_of(e) == "pay_date_passed"
    with pytest.raises(HTTPException) as e:
        svc.prepare(db, maker, {"source": "month", "year": 2026, "month": 10, "pay_date": "2026-11-12"})
    assert e.value.status_code in (409, 422)


# ─────────────────────────────────────────────────────────────── B6 the bank's answer

def test_the_banks_response_marks_lines_paid_or_failed_and_lists_the_rest(db):
    maker, checker, secret, people, b = ready(db)
    approve(db, checker, secret, b)
    with pytest.raises(HTTPException):
        svc.upload_response(db, maker, b, "r.csv", b"Reference,Status\nW0,Success\n")   # §78 B: no file made yet
    svc.bank_file(db, maker, b)
    svc.mark_sent(db, maker, b)
    assert svc.response_spec_of(db, b)["match"] == "code"                  # SBI echoes the employee code
    body = (f"Reference,Status,UTR,Reason,Amount\nW0,Success,UTR123,,{b.lines[0].amount}\n"
            f"W1,Rejected,,Account closed,{b.lines[1].amount}\nZZ9,Success,UTR9,,10\n").encode()
    r = svc.upload_response(db, maker, b, "resp.csv", body)
    first, second = b.lines
    assert (first.status, first.utr) == ("paid", "UTR123") and db.get(PayrollRecord, first.record_id).paid_at
    assert (second.status, second.failure_reason) == ("failed", "Account closed") and b.status == "failures"
    assert (r.paid, r.failed, r.settled) == (1, 1, 0) and r.unmatched[0]["ref"] == "ZZ9"
    assert r.file_sha256 == hashlib.sha256(body).hexdigest() and os.path.isfile(r.file_path)
    again = svc.upload_response(db, maker, b, "resp.csv", body)            # the same file again: nothing changes
    assert (again.paid, again.failed, again.settled) == (0, 0, 2)
    with pytest.raises(AppError) as e:
        svc.upload_response(db, maker, b, "x.csv", b"Name,Amount\nW0,1\n")
    assert code_of(e) == "response_unreadable"
    new = svc.prepare(db, maker, {"source": "month", "year": 2026, "month": 10})       # the failed one, again
    assert [ln.record_id for ln in new.lines] == [second.record_id]


def test_a_layout_with_our_reference_and_a_rejected_file(db):
    maker, checker, secret, people, b = ready(db, preset="hdfc")
    approve(db, checker, secret, b)
    svc.bank_file(db, maker, b)
    svc.mark_sent(db, maker, b)
    assert svc.response_spec_of(db, b)["match"] == "ref"                   # HDFC echoes HRMS<line>
    svc.upload_response(db, maker, b, "r.csv", f"Reference,Status\nHRMS{b.lines[0].id},Paid\n".encode())
    assert [ln.status for ln in b.lines] == ["paid", "processing"]
    with pytest.raises(HTTPException) as e:
        svc.reject(db, maker, b, "")
    assert e.value.status_code == 422
    svc.reject(db, maker, b, "Wrong debit account")
    assert b.status == "rejected" and b.lines[1].failure_reason == "Rejected by the bank: Wrong debit account"
    assert b.lines[0].status == "paid"                                     # a line paid before stays paid
    new = svc.prepare(db, maker, {"source": "month", "year": 2026, "month": 10})
    db.refresh(b)
    assert [ln.record_id for ln in new.lines] == [b.lines[1].record_id] and b.status == "rejected"


def test_a_layouts_response_columns_are_saved_even_on_a_preset(db):
    hr = make_employee(db, "Hr", role="admin")
    api = _api(db, payout_routes.router)
    api.dependency_overrides[get_current_user] = lambda: hr
    c = TestClient(api)
    sbi = layout(db, "sbi")
    r = c.put(f"/api/payouts/layouts/{sbi.id}", json={"response": {"match": "code", "columns": {"status": "Txn Status"},
                                                                   "paid": ["Settled"]}})
    assert r.status_code == 200 and r.json()["response"]["columns"]["status"] == "Txn Status"
    assert r.json()["response"]["paid"] == ["settled"]
    assert c.put(f"/api/payouts/layouts/{sbi.id}", json={"response": {"match": "account"}}).status_code == 422
    assert c.put(f"/api/payouts/layouts/{sbi.id}", json={"name": "Mine"}).status_code == 409    # a preset stays


# ─────────────────────────────────────────────────────────────── B7 reconciliation, B8 masking

def test_reconciliation_per_currency_with_off_cycle_pay(db):
    from app.services import offcycle
    maker, checker, secret, people, b = ready(db)
    run = offcycle.create_run(db, maker, {"kind": "bonus", "label": "Diwali", "pay_date": date(2026, 10, 20)})
    offcycle.add_people(db, maker, run, [{"employee_id": people[0].id, "amount": 5000}])
    offcycle.finalise_run(db, checker, run)
    ob = svc.prepare(db, maker, {"source": "offcycle", "offcycle_id": run.id})
    rec = svc.reconciliation(db, 2026, 10)
    inr = next(c for c in rec["currencies"] if c["currency"] == "INR")
    assert inr["computed"]["count"] == 3 and inr["processing"]["count"] == 3 and rec["computed"] == inr["computed"]
    assert {x["id"] for x in rec["batches"]} == {b.id, ob.id} and all(x["currency"] == "INR" for x in rec["batches"])


def test_the_companys_account_is_masked_without_the_bank_switch(db):
    hr = make_employee(db, "Hr", role="admin")
    svc.save_account(db, hr, None, {"account_number": "30000000009876", "ifsc": "SBIN0000001"})
    role = HRAccessRole(name="Clerk", areas={"payroll": "change"}, switches={})
    db.add(role)
    db.commit()
    clerk = make_employee(db, "Clerk", role="admin")
    clerk.hr_role, clerk.hr_access_role_id = "custom", role.id
    db.commit()
    db.refresh(clerk)
    acct = svc.account_for(db, None)
    assert svc.account_view(acct, None)["account_number"] == "••••9876"       # §72: masked for all; Show is audited
    from app.services import field_security
    assert field_security.may_reveal(db, hr, "bank_account") and not field_security.may_reveal(db, clerk, "bank_account")
    svc.save_account(db, hr, None, {"account_number": "••••9876", "bank_name": "SBI"})    # a masked value is kept
    assert svc.account_for(db, None).account_number == "30000000009876"


def test_the_old_direct_salary_files_are_gone(db):
    hr = make_employee(db, "Hr", role="admin")
    api = _api(db, gulf_routes.router, compliance_routes.router, offcycle_routes.router, holds_routes.router)
    api.dependency_overrides[get_current_user] = lambda: hr
    c = TestClient(api)
    for path in ("/api/gulf/wps-sif?entity_id=1&year=2026&month=10", "/api/gulf/qatar-sif?entity_id=1&year=2026&month=10",
                 "/api/gulf/oman-sif?entity_id=1&year=2026&month=10",
                 "/api/gulf/bank-salary.csv?entity_id=1&year=2026&month=10",
                 "/api/gulf/bank-file?entity_id=1&year=2026&month=10", "/api/compliance/bank-file.csv?year=2026&month=10",
                 "/api/payroll/off-cycle/1/bank.csv", "/api/payroll/holds/released.csv?start=2026-10-01&end=2026-10-31"):
        r = c.get(path)
        assert r.status_code == 410 and r.json()["code"] == "moved_to_batches", path
