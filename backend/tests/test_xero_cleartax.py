"""34 H: Xero (a fake of it: no real calls) and the ClearTax TDS files. Xero: the sign-in with granular scopes, the
organisation from /connections, the chart of accounts, the monthly ManualJournal (balanced, voided when replaced),
approved claims as ACCPAY bills (once, with the advance taken off) and the journal leaving them out, Xero's errors.
ClearTax: the 24Q workbook (deductor, challans, deductees on their challan) and Form 16 Part B.

    pytest tests/test_xero_cleartax.py -v
"""
import io
import json
from datetime import date, datetime, timedelta
from urllib.parse import parse_qs, urlparse

import pytest
from fastapi import HTTPException
from openpyxl import load_workbook

import app.models.payee  # noqa: F401
from app.models.integrations import ConnectorRun
from app.services import accounting_apps as svc
from app.services import secretbox
from test_accounting_apps import Resp, mapped, month_with_a_bill
from test_punches import db, make_employee  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit


class Xero:
    calls: list = []
    fail_invoice_after = None
    status = None

    def __init__(self, *a, **k):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def post(self, url, **k):
        return self.request("POST", url, **k)

    def request(self, method, url, params=None, json=None, data=None, headers=None, **k):
        Xero.calls.append({"method": method, "url": url, "params": params or {}, "json": json, "data": data,
                           "headers": headers or {}})
        n = len(Xero.calls)
        assert "xero.com" in url
        if url == svc.XERO_TOKEN:
            return Resp(200, {"access_token": "xero-at", "refresh_token": f"xero-rt-{n}", "expires_in": 1800,
                              "token_type": "Bearer"})
        if url == svc.XERO_REVOKE:
            return Resp(200, {})
        if url == svc.XERO_CONNECTIONS:
            return Resp(200, [
                {"id": "conn-1", "tenantId": "t-old", "tenantType": "ORGANISATION", "tenantName": "Old Co",
                 "updatedDateUtc": "2025-01-01T00:00:00"},
                {"id": "conn-2", "tenantId": "t-new", "tenantType": "ORGANISATION", "tenantName": "ABC Industries",
                 "updatedDateUtc": "2026-11-01T00:00:00"},
                {"id": "conn-3", "tenantId": "p-1", "tenantType": "PRACTICEMANAGER", "tenantName": "Practice"}])
        if Xero.status:
            return Resp(Xero.status, {"Detail": "nope"})
        if url.endswith("/Accounts"):
            return Resp(200, {"Accounts": [
                {"AccountID": "a-1", "Code": "477", "Name": "Wages and Salaries", "Type": "EXPENSE", "Status": "ACTIVE"},
                {"AccountID": "a-2", "Code": "999", "Name": "Old", "Type": "EXPENSE", "Status": "ARCHIVED"}]})
        if url.endswith("/ManualJournals") and method == "POST":
            return Resp(200, {"ManualJournals": [{"ManualJournalID": f"MJ-{n}", "Status": "POSTED"}]})
        if "/ManualJournals/" in url and method == "POST":
            return Resp(200, {"ManualJournals": [{"ManualJournalID": url.rsplit("/", 1)[1], "Status": "VOIDED"}]})
        if url.endswith("/Invoices") and method == "POST":
            if Xero.fail_invoice_after is not None and sum(c["url"].endswith("/Invoices") for c in Xero.calls) > Xero.fail_invoice_after:
                return Resp(400, {"Elements": [{"ValidationErrors": [{"Message": "Account code is not valid"}]}]})
            return Resp(200, {"Invoices": [{"InvoiceID": f"INV-{n}", "Type": "ACCPAY", "Status": "AUTHORISED"}]})
        return Resp(404, {})


@pytest.fixture(autouse=True)
def fake_xero(monkeypatch):
    from zoneinfo import ZoneInfo

    from app.core.config import settings
    from app.services import location_service
    Xero.calls, Xero.fail_invoice_after, Xero.status = [], None, None
    monkeypatch.setattr(svc, "client_factory", Xero)
    monkeypatch.setattr(settings, "PUBLIC_APP_URL", "https://hr.example", raising=False)
    now = datetime(2026, 11, 10, 12, tzinfo=ZoneInfo("Asia/Kolkata"))
    monkeypatch.setattr(location_service, "utc_now", lambda: now.astimezone(ZoneInfo("UTC")))


def connected(db, ent, hr):
    c = svc.save(db, hr, {"kind": "xero", "client_id": "XERO-CLIENT", "client_secret": "xs3", "entity_id": ent.id})
    q = parse_qs(urlparse(svc.authorize_url(c)).query)
    svc.finish(db, q["state"][0], "the-code")
    return c


def test_sign_in_with_granular_scopes_and_the_organisation(db):
    ent, hr = month_with_a_bill(db)
    with pytest.raises(HTTPException):
        svc.save(db, hr, {"kind": "xero"})                                          # no client id / secret
    c = svc.save(db, hr, {"kind": "xero", "client_id": "XERO-CLIENT", "client_secret": "xs3"})
    url = svc.authorize_url(c)
    q = parse_qs(urlparse(url).query)
    scopes = q["scope"][0].split()
    assert url.startswith("https://login.xero.com/identity/connect/authorize") and q["response_type"] == ["code"]
    assert {"offline_access", "accounting.manualjournals", "accounting.invoices", "accounting.contacts",
            "accounting.settings.read"} == set(scopes) and "accounting.transactions" not in scopes
    svc.finish(db, q["state"][0], "the-code")
    tok = Xero.calls[0]
    assert tok["url"] == svc.XERO_TOKEN and tok["data"]["grant_type"] == "authorization_code"
    assert tok["headers"]["Authorization"].startswith("Basic ") and "xs3" not in json.dumps(tok["data"])
    s = c.settings
    assert c.status == "connected" and secretbox.open_(c.refresh_token_sealed).startswith("xero-rt-")
    assert s["tenant_id"] == "t-new" and s["tenant_name"] == "ABC Industries"      # the latest organisation
    assert [t["id"] for t in s["tenants"]] == ["t-new", "t-old"]                   # practice manager left out
    assert 59 <= (c.refresh_expires_at - datetime.utcnow()).days <= 60
    accts = svc.accounts(db, c)
    assert accts == [{"id": "a-1", "name": "Wages and Salaries", "type": "EXPENSE", "code": "477"}]
    got = Xero.calls[-1]
    assert got["headers"]["xero-tenant-id"] == "t-new" and got["headers"]["Authorization"] == "Bearer xero-at"
    svc.save(db, hr, {"tenant_id": "t-old"}, c)
    assert c.settings["tenant_name"] == "Old Co"
    with pytest.raises(HTTPException):
        svc.save(db, hr, {"tenant_id": "someone-else"}, c)
    c.access_expires_at = datetime.utcnow() - timedelta(minutes=1)                # old: refreshed first
    svc.accounts(db, c)
    assert any(x["data"] and x["data"].get("grant_type") == "refresh_token" for x in Xero.calls)
    svc.disconnect(db, c)
    assert Xero.calls[-1]["url"] == svc.XERO_REVOKE and c.refresh_token_sealed is None and c.status == "draft"


def test_manual_journal_posted_and_voided_when_replaced(db):
    ent, hr = month_with_a_bill(db)
    c = connected(db, ent, hr)
    with pytest.raises(HTTPException) as e:
        svc.post_month(db, hr, c, ent, 2026, 10)
    assert "Map these ledgers" in e.value.detail
    mapped(db, c)
    run = svc.post_month(db, hr, c, ent, 2026, 10)
    body = next(x for x in Xero.calls if x["url"].endswith("/ManualJournals"))["json"]["ManualJournals"][0]
    lines = body["JournalLines"]
    assert body["Status"] == "POSTED" and body["Date"] == "2026-10-31" and body["LineAmountTypes"] == "NoTax"
    assert round(sum(l["LineAmount"] for l in lines), 2) == 0                     # debit +, credit -
    assert round(sum(l["LineAmount"] for l in lines if l["LineAmount"] > 0), 2) == 40_000
    assert all(l["AccountID"].startswith("ACC-") for l in lines) and f"PAY-2026-10-{ent.id}" in body["Narration"]
    assert run.status == "posted" and run.their_ref.startswith("MJ-") and run.totals["debit"] == 40_000
    with pytest.raises(HTTPException) as e:
        svc.post_month(db, hr, c, ent, 2026, 10)
    assert "posted already" in e.value.detail
    month_with_a_bill(db, 10_000.0, "B2")
    first = run.their_ref
    run2 = svc.post_month(db, hr, c, ent, 2026, 10)
    void = next(x for x in Xero.calls if x["url"].endswith(f"/ManualJournals/{first}"))
    assert void["json"] == {"ManualJournals": [{"ManualJournalID": first, "Status": "VOIDED"}]}
    db.refresh(run)
    assert run.status == "replaced" and run2.status == "posted" and run2.totals["debit"] == 50_000


def test_xero_errors(db):
    ent, hr = month_with_a_bill(db)
    c = connected(db, ent, hr)
    Xero.status = 401
    with pytest.raises(HTTPException) as e:
        svc.accounts(db, c)
    assert "sign in again" in e.value.detail
    Xero.status = 429
    with pytest.raises(HTTPException) as e:
        svc.accounts(db, c)
    assert e.value.status_code == 429 and "busy" in e.value.detail
    Xero.status = 400
    with pytest.raises(HTTPException) as e:
        svc.accounts(db, c)
    assert e.value.detail == "Xero: nope"


def claim(db, emp, amount, offset=0.0, paid_via="now", status="paid", when=datetime(2026, 10, 20, 10), title="Site"):
    from app.models.expense import ExpenseClaim, ExpenseLine
    c = ExpenseClaim(employee_id=emp.id, title=title, currency="INR", status=status, total=amount,
                     approved_total=amount, advance_offset=offset, payable=amount - offset, hr_at=when,
                     paid_at=when if status == "paid" else None, pay_now=paid_via == "now", paid_via=paid_via)
    db.add(c)
    db.flush()
    db.add(ExpenseLine(claim_id=c.id, date=date(2026, 10, 18), category="travel", description="Train to Pune",
                       merchant="IRCTC", amount=amount - 100, currency="INR", base_amount=amount - 100))
    db.add(ExpenseLine(claim_id=c.id, date=date(2026, 10, 18), category="meals", description="Lunch",
                       amount=100, currency="INR", base_amount=100))
    db.commit()
    return c


def test_claims_as_bills_once_and_left_out_of_the_journal(db):
    ent, hr = month_with_a_bill(db)
    ravi = make_employee(db, "Ravi")
    ravi.employee_code = "E7"
    db.commit()
    c = connected(db, ent, hr)
    a = claim(db, ravi, 1_200.0)
    b = claim(db, ravi, 2_000.0, offset=500.0, paid_via="outside", title="Trip")
    claim(db, ravi, 300.0, paid_via="payroll", title="With the salary")            # paid with the salary: no bill
    claim(db, ravi, 400.0, when=datetime(2026, 9, 30, 10), title="September")
    assert [x.id for x in svc.claims_to_bill(db, c, ent, 2026, 10)] == [a.id, b.id]
    with pytest.raises(HTTPException) as e:
        svc.post_claims(db, hr, c, ent, 2026, 10)
    assert "Map these ledgers" in e.value.detail
    mapped(db, c)
    run = svc.post_claims(db, hr, c, ent, 2026, 10)
    bills = [x["json"]["Invoices"][0] for x in Xero.calls if x["url"].endswith("/Invoices")]
    first, second = bills
    assert first["Type"] == "ACCPAY" and first["Status"] == "AUTHORISED" and first["InvoiceNumber"] == f"CLAIM-{a.id}"
    assert first["Contact"] == {"Name": "Ravi (E7)"} and first["Date"] == "2026-10-20" and first["CurrencyCode"] == "INR"
    assert sum(i["UnitAmount"] for i in first["LineItems"]) == 1_200
    assert {i["AccountID"] for i in first["LineItems"]} == {"ACC-reimbursements"}
    assert "IRCTC" in first["LineItems"][0]["Description"]
    assert second["LineItems"][-1] == {"Description": "Taken from the travel advance", "Quantity": 1,
                                       "UnitAmount": -500.0, "AccountID": "ACC-loans"}
    assert sum(i["UnitAmount"] for i in second["LineItems"]) == 1_500
    assert run.their_ref == "2 bills" and run.totals["kind"] == "claim_bills" and run.totals["debit"] == 2_700
    assert svc.billed_claims(db, c) == {a.id, b.id}
    with pytest.raises(HTTPException) as e:                                         # never twice
        svc.post_claims(db, hr, c, ent, 2026, 10)
    assert "No approved claims" in e.value.detail
    jr = svc.post_month(db, hr, c, ent, 2026, 10)                                   # the bill counted once
    body = next(x for x in Xero.calls if x["url"].endswith("/ManualJournals"))["json"]["ManualJournals"][0]
    assert not any(l["AccountID"] in ("ACC-reimbursements", "ACC-claims_bank") for l in body["JournalLines"])
    assert jr.totals["debit"] == 40_000                                             # a and b paid in October: out
    assert db.query(ConnectorRun).filter_by(connector_id=c.id, status="posted").count() == 2


def test_a_refused_bill_keeps_the_ones_sent(db):
    ent, hr = month_with_a_bill(db)
    ravi = make_employee(db, "Ravi")
    c = connected(db, ent, hr)
    mapped(db, c)
    a = claim(db, ravi, 1_000.0)
    b = claim(db, ravi, 800.0, title="Second")
    Xero.fail_invoice_after = 1
    with pytest.raises(HTTPException) as e:
        svc.post_claims(db, hr, c, ent, 2026, 10)
    assert "1 sent" in e.value.detail and "Account code is not valid" in e.value.detail
    assert svc.billed_claims(db, c) == {a.id}
    Xero.fail_invoice_after = None
    assert [x.id for x in svc.claims_to_bill(db, c, ent, 2026, 10)] == [b.id]
    with pytest.raises(HTTPException):                                              # Xero only
        svc.post_claims(db, hr, svc.save(db, hr, {"kind": "tally", "tally_url": "http://10.0.0.5:9000",
                                                  "tally_company": "ABC"}), ent, 2026, 10)


# ── ClearTax ─────────────────────────────────────────────────────────────────

def _sheet(data: bytes, name: str) -> list[list]:
    wb = load_workbook(io.BytesIO(data))
    return [list(r) for r in wb[name].iter_rows(values_only=True)]


def test_cleartax_24q_workbook(db, monkeypatch):
    from zoneinfo import ZoneInfo

    from app.services import cleartax, location_service, statutory_dues
    from test_statutory_dues import company, due, people
    now = datetime(2026, 11, 10, 12, tzinfo=ZoneInfo("Asia/Kolkata"))
    monkeypatch.setattr(location_service, "utc_now", lambda: now.astimezone(ZoneInfo("UTC")))
    monkeypatch.setattr(statutory_dues, "today", lambda: date(2026, 11, 10))
    ent = company(db)
    hr, (a, b) = people(db, (300_000.0, 290_000.0))
    statutory_dues.refresh(db, 2026, 10)
    tds = due(db, "tds")
    statutory_dues.add_challan(db, hr, tds, {"amount": tds.amount, "paid_on": date(2026, 11, 6), "bsr_code": "0510002",
                                             "serial": "17"})
    data, info = cleartax.tds_24q(db, ent, 2026, 3)
    assert info["challans"] == 1 and info["deductees"] == 2 and info["unmapped"] == 0
    ded = _sheet(data, "Deductor")
    assert ded[1][:6] == ["MUMA12345B", "AABCA1234B", "ABC Industries Pvt Ltd", "138 (24Q)", "2026-27", "Q3"]
    ch = _sheet(data, "Challans")
    assert ch[0][:4] == ["Challan Sr. No.", "Month", "Section code", "TDS"]
    assert ch[1][0] == 1 and ch[1][2] == "1002" and ch[1][10] == "0510002" and ch[1][11] == "06/11/2026"
    assert ch[1][12] == "00017" and ch[1][14] == "200" and ch[1][3] == info["tds"]
    dd = _sheet(data, "Deductees")
    assert len(dd) == 3 and {r[1] for r in dd[1:]} == {1}
    by_pan = {r[3]: r for r in dd[1:]}
    assert set(by_pan) == {"ABCDE1234F", "PANNOTAVBL"} and by_pan["PANNOTAVBL"][15] == "Y"
    assert by_pan["ABCDE1234F"][5] == "1002" and by_pan["ABCDE1234F"][8] == by_pan["ABCDE1234F"][12] > 0
    assert round(sum(r[8] for r in dd[1:]), 2) == info["tds"] and "not public" in _sheet(data, "Read me")[1][0]
    _, early = cleartax.tds_24q(db, ent, 2025, 3)                                  # nothing: an empty quarter
    assert early["deductees"] == 0


def test_cleartax_form16_part_b(db):
    from app.models.compliance import EmployeeStatutory
    from app.models.payroll import PayrollRecord
    from app.services import cleartax, income_tax
    ravi = make_employee(db, "Ravi")
    ravi.employee_code = "E1"
    db.add(EmployeeStatutory(employee_id=ravi.id, pan="ABCDE1234F", payment_mode="bank"))
    base = dict(active_hours=0, expected_hours=0, overtime_pay=0, bonus=0, employer_pf=0, esi=0, deductions=0, tax=0,
                leave_deduction=0, lop_days=0, net_salary=0)
    for m in range(4, 13):
        db.add(PayrollRecord(employee_id=ravi.id, year=2026, month=m, gross_salary=200_000, basic_salary=100_000,
                             hra=40_000, employee_pf=1_800, professional_tax=200, tds=20_000, status="final",
                             finalized_at=datetime(2026, m, 28), **base))
    db.commit()
    data, info = cleartax.form16_b(db, "2026-27")
    assert info["people"] == 1
    rows = _sheet(data, "Form 16 Part B")
    h, r = rows[0], dict(zip(rows[0], rows[1]))
    assert h[0] == "Employee ref. no." and r["PAN"] == "ABCDE1234F" and r["Tax regime"] == "New (115BAC)"
    assert r["Gross salary"] == 1_800_000 and r["TDS by this employer"] == 180_000
    assert r["Total taxable income"] == 1_800_000 - r["Standard deduction u/s 16(ia)"]
    assert r["Income chargeable under Salaries"] == r["Total taxable income"]           # new regime: no VI-A
    tax = r["Tax on total income"] - r["Rebate u/s 87A"] + r["Surcharge"] + r["Health & education cess"]
    assert abs(tax - r["Tax payable"]) < 0.02 and r["Health & education cess"] > 0
    assert r["Tax payable"] == income_tax.annual_tax(r["Total taxable income"], income_tax.rules_for(db, "2026-27"))
    assert r["Balance (payable / refundable)"] == round(r["Tax payable"] - 180_000, 2)
    assert _sheet(data, "Chapter VI-A")[1:] == []
    _, none = cleartax.form16_b(db, "2025-26")
    assert none["people"] == 0
