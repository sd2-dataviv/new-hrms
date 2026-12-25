"""Roadmap 28 H: contractors and freelancers: the seeded rates, thresholds (one bill / the year, with the catch-up),
no PAN, a lower-deduction certificate within its limit, TDS before GST, a hand-set TDS with its reason, the second
person's approval, paying bills in a payment batch (bank file and the fake RazorpayX: vendor contact, "vendor bill"),
a reversal, the tds_ns due, Form 140 field by field, the agency check, payee certificates by link, the journal.

    pytest tests/test_payees.py -v
"""
import io
import sys
import zipfile
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

import app.models.dues  # noqa: F401
import app.models.pay_inputs  # noqa: F401
import app.models.payee  # noqa: F401
import app.models.payout  # noqa: F401
import app.models.salary  # noqa: F401
from app.models.dues import StatutoryDue, TdsCertificate
from app.models.payee import PayeeBill, TdsRate
from app.services import location_service, payee_certificates, payee_tds as svc, payouts, statutory_dues
from test_payouts import approve as approve_batch, razorpayx, with_2step
from test_punches import db, make_employee  # noqa: F401  (fixtures)
from test_statutory_dues import company

pytestmark = pytest.mark.unit
sys.path.insert(0, str(Path(__file__).parent / "face_stub"))
import face_stub  # noqa: E402


@pytest.fixture(autouse=True)
def setup(monkeypatch, tmp_path):
    now = datetime(2026, 11, 10, 12, tzinfo=ZoneInfo("Asia/Kolkata"))
    monkeypatch.setattr(location_service, "utc_now", lambda: now.astimezone(ZoneInfo("UTC")))
    monkeypatch.setattr(statutory_dues, "today", lambda: date(2026, 11, 10))
    face_stub._rzp.update({"contacts": {}, "fund_accounts": {}, "payouts": {}, "by_key": {}, "seq": 0})
    monkeypatch.setattr(payouts, "_client_factory",
                        lambda: TestClient(face_stub.app, base_url="http://testserver/mock/razorpayx"))
    from app.services import tds_certificates
    monkeypatch.setattr(tds_certificates, "store_dir", lambda: str(tmp_path))


@pytest.fixture
def sync_send(monkeypatch, db):
    monkeypatch.setattr(payouts, "start_sending", lambda bid: payouts.send(db, db.get(payouts.PayoutBatch, bid)))


def two(db):
    return make_employee(db, "Maker", role="admin"), make_employee(db, "Checker", role="admin")


def payee(db, hr, **kw):
    data = {"name": "Ravi Sharma", "pan": "ABCPS1234K", "category": "contractor", "email": "ravi@example.test",
            "bank_account": "50100000009", "bank_ifsc": "HDFC0000123", **kw}
    return svc.save_payee(db, hr, data)


def bill(db, maker, checker, p, amount, on=date(2026, 10, 5), number=None, **kw):
    b = svc.save_bill(db, maker, {"payee_id": p.id, "number": number or f"B{amount:.0f}-{on:%m%d}-{kw.get('gst', 0)}",
                                  "bill_date": on, "amount": amount, **kw})
    return svc.approve(db, checker, b) if checker else b


# ─────────────────────────────────────────────────────────────── TDS

def test_rates_are_seeded_and_carried_forward(db):
    svc.ensure_rates(db, 2026)
    rows = db.query(TdsRate).filter_by(tax_year=2026).all()
    assert len(rows) == 7
    assert {(r.category, r.payee_type): (r.rate, r.section_code) for r in rows}[("contractor", "individual")] == (1.0, "1023")
    assert svc.rate_for(db, 2026, "professional", "company").rate == 10.0          # "any" row
    svc.ensure_rates(db, 2027)
    assert db.query(TdsRate).filter_by(tax_year=2027).count() == 7
    assert "Carried from 2026" in db.query(TdsRate).filter_by(tax_year=2027).first().note


def test_thresholds_single_bill_and_the_yearly_catch_up(db):
    maker, checker = two(db)
    p = payee(db, maker)
    b1 = bill(db, maker, checker, p, 25_000.0, date(2026, 5, 1))
    assert b1.tds == 0 and b1.tds_working["remark"] == "Y"
    b2 = bill(db, maker, checker, p, 35_000.0, date(2026, 6, 1))               # one bill over 30,000
    assert b2.tds == 350.0 and b2.tds_rate == 1.0 and b2.tds_working["section_code"] == "1023"
    b3 = bill(db, maker, checker, p, 20_000.0, date(2026, 7, 1))
    assert b3.tds == 0                                                         # the year: 80,000
    b4 = bill(db, maker, checker, p, 25_000.0, date(2026, 8, 1))              # 105,000: the year crossed
    assert b4.tds_working["base"] == 70_000.0 and b4.tds == 700.0              # this bill + the untaxed 45,000
    assert "earlier bills" in b4.tds_working["text"]
    firm = payee(db, maker, name="Acme Works LLP", pan="AAAFA1234B", payee_type="firm")
    assert bill(db, maker, checker, firm, 40_000.0).tds == 800.0              # 2 % and code 1024
    pro = payee(db, maker, name="Dr Mehta", pan="ABCPM1234K", category="professional")
    assert bill(db, maker, checker, pro, 30_000.0, category="professional").tds == 0
    b = bill(db, maker, checker, pro, 30_000.0, date(2026, 10, 6), category="professional")
    assert b.tds == 6_000.0 and b.tds_working["section_code"] == "1027"        # 10 % of 60,000


def test_no_pan_certificate_gst_and_override(db):
    maker, checker = two(db)
    nopan = payee(db, maker, name="Sunil Kumar", pan=None)
    assert "No PAN" in svc.payee_view(nopan, db)["warnings"][0]
    b = bill(db, maker, checker, nopan, 40_000.0)
    assert b.tds_rate == 20.0 and b.tds == 8_000.0 and b.tds_working["remark"] == "C"
    p = payee(db, maker)
    svc.add_certificate(db, maker, p, {"number": "LDC1234567", "rate": 0.5, "limit": 50_000, "valid_from": "2026-04-01",
                                       "valid_to": "2027-03-31"})
    b = bill(db, maker, checker, p, 40_000.0, gst=7_200.0)
    assert (b.tds_rate, b.tds, b.tds_working["remark"], b.tds_working["certificate"]) == (0.5, 200.0, "A", "LDC1234567")
    assert b.net == 40_000.0 + 7_200.0 - 200.0                                # TDS before GST
    b = bill(db, maker, checker, p, 40_000.0, date(2026, 10, 7))              # over the certificate's limit
    assert b.tds_rate == 1.0 and b.tds_working["remark"] == ""
    with pytest.raises(HTTPException) as e:
        bill(db, maker, None, p, 31_000.0, tds_override=0)
    assert e.value.detail[0]["loc"][-1] == "override_reason"
    b = bill(db, maker, None, p, 31_000.0, tds_override=0, override_reason="Paid by the head office")
    assert b.tds == 0 and b.override_reason and "Set by HR" in b.tds_working["text"]
    with pytest.raises(HTTPException) as e:                                   # the same number again
        bill(db, maker, None, p, 31_000.0, number=b.number)
    assert "already entered" in e.value.detail[0]["msg"]
    t = payee(db, maker, name="Wrong Type", pan="AAACW1234B", payee_type="individual")
    assert "company" in svc.payee_view(t, db)["warnings"][0]


def test_approval_by_another_person_and_cancel(db):
    maker, checker = two(db)
    p = payee(db, maker)
    b = bill(db, maker, None, p, 10_000.0)
    with pytest.raises(HTTPException) as e:
        svc.approve(db, maker, b)
    assert e.value.status_code == 403
    svc.approve(db, checker, b)
    with pytest.raises(HTTPException):
        svc.save_bill(db, maker, {"amount": 9_000.0}, b)                     # only a draft changes
    svc.cancel(db, maker, b, "Entered twice")
    assert b.status == "cancelled"


# ─────────────────────────────────────────────────────────────── paying the bills

def test_bills_paid_by_razorpayx_and_reversed(db, sync_send):
    maker, checker = two(db)
    secret = with_2step(db, checker)
    razorpayx(db, maker)
    p = payee(db, maker)
    b = bill(db, maker, checker, p, 40_000.0, gst=7_200.0)
    batch = payouts.prepare(db, maker, {"source": "bills", "mode": "payout"})
    assert batch.source == "bills" and batch.count == 1 and batch.total == b.net
    with pytest.raises(HTTPException):                                        # the bill is in a live batch
        svc.cancel(db, maker, b, "no")
    approve_batch(db, checker, secret, batch)
    db.refresh(batch)
    ln = batch.lines[0]
    assert ln.status == "paid" and ln.utr and b.status == "paid" and b.payment_ref == ln.utr
    contact = next(iter(face_stub._rzp["contacts"].values()))
    assert contact["type"] == "vendor" and contact["reference_id"] == f"hrms-payee-{p.id}"
    assert face_stub._rzp["payouts"][ln.rzp_payout_id]["purpose"] == "vendor bill"
    assert p.rzp_fund_account_id.startswith("fa_")
    payouts._apply(db, ln, {"id": ln.rzp_payout_id, "status": "reversed", "utr": ln.utr})
    db.commit()
    assert ln.status == "reversed" and b.status == "approved" and b.paid_at is None
    with pytest.raises(HTTPException) as e:                                   # nothing left to pay
        payouts.prepare(db, maker, {"source": "bills", "mode": "payout", "bill_ids": [999]})
    assert e.value.status_code == 409


def test_bills_in_a_bank_file_and_left_out(db):
    maker, checker = two(db)
    secret = with_2step(db, checker)
    payouts.save_account(db, maker, None, {"account_number": "50200011112222", "ifsc": "HDFC0000001"})
    p = payee(db, maker)
    nobank = payee(db, maker, name="No Bank", pan="ABCPN1234K", bank_account=None, bank_ifsc=None)
    bill(db, maker, checker, p, 12_000.0)
    bill(db, maker, checker, nobank, 5_000.0)
    batch = payouts.prepare(db, maker, {"source": "bills", "mode": "file"})
    assert batch.count == 1 and batch.left_out[0]["why"] == "No bank account on file"
    approve_batch(db, checker, secret, batch)
    data, name, _ = payouts.bank_file(db, maker, batch)
    assert b"50100000009" in data and b"Ravi Sharma" in data
    ln = batch.lines[0]
    payouts.mark_sent(db, maker, batch)
    payouts.mark_paid(db, maker, batch, [{"line_id": ln.id, "reason": "Account closed"}])
    assert ln.status == "failed" and db.get(PayeeBill, ln.bill_id).status == "approved"
    payouts.write_off(db, maker, ln, "Paid by cheque")
    assert db.get(PayeeBill, ln.bill_id).status == "paid" and db.get(PayeeBill, ln.bill_id).payment_ref == "outside"


# ─────────────────────────────────────────────────────────────── dues, Form 140

def test_tds_ns_due_and_form140_follows_the_format(db):
    from app.services import form138, form140
    ent = company(db)
    maker, checker = two(db)
    a = payee(db, maker)
    nopan = payee(db, maker, name="Sunil Kumar", pan=None)
    pro = payee(db, maker, name="Dr Mehta", pan="ABCPM1234K", category="professional")
    svc.add_certificate(db, maker, a, {"number": "LDC1234567", "rate": 0.5, "limit": 100_000,
                                       "valid_from": "2026-04-01", "valid_to": "2027-03-31"})
    bill(db, maker, checker, a, 40_000.0, date(2026, 10, 5))
    bill(db, maker, checker, nopan, 40_000.0, date(2026, 10, 9))
    bill(db, maker, checker, pro, 60_000.0, date(2026, 10, 12), category="professional")
    statutory_dues.refresh(db, 2026, 10)
    d = db.query(StatutoryDue).filter_by(kind="tds_ns", year=2026, month=10).one()
    assert d.amount == 200.0 + 8_000.0 + 6_000.0 and d.due_date == date(2026, 11, 7)
    from app.models.dues import DUE_LABELS
    assert "contractors" in DUE_LABELS["tds_ns"]
    with pytest.raises(HTTPException) as e:                                   # no challan yet
        form140.build(db, ent, 2026, 3, 1)
    assert "No TDS challan" in e.value.detail
    statutory_dues.add_challan(db, maker, d, {"amount": d.amount, "paid_on": date(2026, 11, 6), "bsr_code": "0510002",
                                              "serial": "21"})
    assert svc.cross_checks(db, 2026, 3)["difference"] == 0
    body, summary = form140.build(db, ent, 2026, 3, 1, created=date(2026, 11, 10))
    assert body.endswith("\r\n") and body.isascii()
    recs = [l.split("^") for l in body.rstrip("\r\n").split("\r\n")]
    assert [r[1] for r in recs] == ["FH", "BH", "CD", "DD", "DD", "DD"]
    fh, bh, cd, *dds = recs
    assert fh[2:5] == ["NS1", "R", "10112026"] and fh[7] == "MUMA12345B"
    assert bh[4] == "140" and bh[15:18] == ["202728", "202627", "Q3"] and bh[46] == "14200.00"
    assert cd[4] == "3" and cd[14] == "0510002" and cd[16] == "21" and cd[18] == "06112026"
    assert float(cd[20]) == 14_200.0 == summary["tds"]
    by_pan = {r[7]: r for r in dds}
    ldc, np_, prof = by_pan["ABCPS1234K"], by_pan["PANNOTAVBL"], by_pan["ABCPM1234K"]
    assert ldc[14] == "1023" and ldc[19] == "40000.00" and ldc[23] == "200.00" and ldc[27] == "0.5000"
    assert ldc[31] == "A" and ldc[32] == "LDC1234567" and ldc[18] == "05102026"
    assert np_[31] == "C" and np_[27] == "20.0000" and np_[23] == "8000.00"
    assert prof[14] == "1027" and prof[27] == "10.0000" and prof[31] == ""
    for r in recs:
        assert len(r) == form138.FIELDS[r[1]]
    with pytest.raises(HTTPException) as e:
        form140.build(db, ent, 2025, 3, 1)
    assert "2026-27" in e.value.detail


def test_agency_bill_checked_against_attendance(db, monkeypatch):
    from app.models.agency import Agency
    from app.routers import agencies
    maker, checker = two(db)
    ag = Agency(name="Shakti Manpower", gstin="27AAAFS1234B1Z5")
    db.add(ag)
    db.commit()
    p = svc.agency_payee(db, maker, ag)
    assert p.kind == "agency" and p.payee_type == "firm" and svc.agency_payee(db, maker, ag).id == p.id
    monkeypatch.setattr(agencies, "_summary", lambda db, a, y, m: {"total": 100_000.0})
    b = svc.save_bill(db, maker, {"payee_id": p.id, "number": "SM-10", "bill_date": date(2026, 11, 2),
                                  "amount": 112_000.0, "check_month": "2026-10"})
    assert b.agency_check["ours"] == 100_000.0 and b.agency_check["difference"] == 12_000.0 and b.agency_check["flag"]


# ─────────────────────────────────────────────────────────────── certificates from TRACES

def _zip(names):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for n in names:
            z.writestr(n, b"%PDF-1.4 " + n.encode())
    return buf.getvalue()


def test_payee_certificates_upload_send_and_link(db, monkeypatch):
    from app.services import alert_service, password_links
    maker, checker = two(db)
    p = payee(db, maker)
    bill(db, maker, checker, p, 40_000.0)
    other = payee(db, maker, name="Second Payee", pan="ABCPT1234K", email=None)
    r = payee_certificates.upload(db, maker, 2026, 3, "q3.zip", _zip(["ABCPS1234K_Q3.pdf", "unknown.pdf"]))
    assert (r["matched"], r["unmatched"], r["form"]) == (1, 1, "131")
    lst = payee_certificates.listing(db, 2026, 3)
    assert lst["counts"] == {"sent": 0, "to_send": 1, "unmatched": 1, "missing": 0}
    from app.services import tds_certificates
    assert tds_certificates.listing(db, 2026)["certificates"] == []           # not mixed with salary ones
    loose = db.query(TdsCertificate).filter_by(payee_id=None).one()
    payee_certificates.match(db, maker, loose, other.id)
    sent = []
    monkeypatch.setattr(password_links, "email_ready", lambda: True)
    monkeypatch.setattr(alert_service, "_send_email", lambda to, s, body: sent.append((to, body)))
    monkeypatch.setattr(payee_certificates.threading, "Thread",
                        lambda target, daemon: type("T", (), {"start": lambda self: target()})())
    r = payee_certificates.send(db, maker, 2026, 3, None, "https://hr.example")
    assert r == {"sent": 1, "no_email": ["Second Payee"]}
    to, body = sent[0]
    token = body.split("/api/public/payee-certificates/")[1].split('"')[0]
    c = payee_certificates.open_link(db, token)
    assert c.payee_id == p.id and not c.downloads                             # 48: the link alone takes nothing
    with pytest.raises(HTTPException) as e:
        payee_certificates.take(db, token, "ABCPS1234X")
    assert e.value.status_code == 403
    assert payee_certificates.take(db, token, " abcps1234k ").downloads == 1
    with pytest.raises(HTTPException):
        payee_certificates.open_link(db, token[:-2] + "xx")
    payee_certificates.upload(db, maker, 2026, 3, "ABCPS1234K_v2.pdf", b"%PDF-1.4 again")   # a newer one
    with pytest.raises(HTTPException) as e:                                   # the old link: replaced
        payee_certificates.open_link(db, token)
    assert "no longer available" in e.value.detail


def test_journal_includes_bills(db):
    from app.services import accounting
    ent = company(db)
    maker, checker = two(db)
    p = payee(db, maker)
    bill(db, maker, checker, p, 40_000.0, gst=7_200.0)
    j = accounting.journal(db, ent, 2026, 10)
    by = {l["ledger_key"]: l for l in j["lines"]}
    assert j["bills"] == 1 and j["balanced"]
    assert by["contractor_charges"]["debit"] == 40_000.0 and by["input_gst"]["debit"] == 7_200.0
    assert by["tds_payable_ns"]["credit"] == 400.0 and by["payee_creditors"]["credit"] == 46_800.0


# ─────────────────────────────────────────────────────────────── the routes

def test_routes(db, monkeypatch, tmp_path):
    from fastapi import FastAPI

    from app.routers import employees
    monkeypatch.setattr(employees, "EMPLOYEE_DOCS_DIR", str(tmp_path))

    from app.core.database import get_db
    from app.core.dependencies import get_current_user
    from app.routers import payees as routes
    maker, checker = two(db)
    api = FastAPI()
    api.include_router(routes.router, prefix="/api")
    api.include_router(routes.public, prefix="/api")
    who = {"u": maker}
    api.dependency_overrides[get_db] = lambda: db
    api.dependency_overrides[get_current_user] = lambda: who["u"]
    c = TestClient(api)
    r = c.post("/api/payees", json={"name": "Asha Rao", "pan": "ABCPR1234K", "category": "technical",
                                    "bank_account": "123456789012", "bank_ifsc": "ICIC0000001"})
    assert r.status_code == 201, r.text
    pid = r.json()["id"]
    assert r.json()["bank_account"] == "••••9012"
    r = c.get("/api/payees/tds-preview", params={"payee_id": pid, "amount": 60_000, "bill_date": "2026-10-01"})
    assert r.json()["tds"] == 1_200.0 and r.json()["section_code"] == "1026"
    r = c.post("/api/payees/bills", json={"payee_id": pid, "number": "AR-1", "bill_date": "2026-10-01",
                                          "amount": 60_000, "gst": 10_800})
    bid = r.json()["id"]
    assert r.status_code == 201 and r.json()["net"] == 69_600.0
    assert c.get("/api/payees/bills").json()[0]["can_approve"] is False
    who["u"] = checker
    assert c.post(f"/api/payees/bills/{bid}/approve").json()["status"] == "approved"
    r = c.post(f"/api/payees/bills/{bid}/file", files={"file": ("bill.pdf", b"%PDF-1.4 bill", "application/pdf")})
    assert r.json()["has_file"] is True
    assert c.post(f"/api/payees/bills/{bid}/file", files={"file": ("x.exe", b"MZ..", "application/octet-stream")}
                  ).status_code == 400
    assert c.get("/api/payees/ledger", params={"tax_year": 2026}).json()["rows"][0]["tds"] == 1_200.0
    rates = c.get("/api/payees/tds-rates", params={"tax_year": 2026}).json()["rates"]
    assert len(rates) == 7
    assert c.get("/api/public/payee-certificates/not-a-token").status_code == 404


def test_first_bank_account_is_not_a_change(db):
    hr, _ = two(db)
    p = payee(db, hr)
    assert p.bank_account == "50100000009" and p.bank_changed_at is None
    q = payee(db, hr, name="No Bank Yet", pan="ABCPN1234K", bank_account=None, bank_ifsc=None)
    svc.save_payee(db, hr, {"bank_account": "50100000010", "bank_ifsc": "HDFC0000123"}, q)
    assert q.bank_changed_at is None
    svc.save_payee(db, hr, {"bank_account": "50100000099"}, p)
    assert p.bank_changed_at is not None and p.rzp_fund_account_id is None
