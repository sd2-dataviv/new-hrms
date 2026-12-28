"""§78 B (phase 12): the paying account's bank statements. Each format read (bank CSV / XLSX, MT940, camt.053), the
same file refused, overlapping statements adding nothing twice, another account or currency refused (26); debits
matched to lines (our reference, the UTR, the amount with the name or account end) or a whole batch, a matched line
paid and an approved batch sent (27); a response file sending an approved batch, Mark Sent needing the file, how a
batch was sent (28); returns flagged only (29); matching by hand, unmatching and "not payroll", audited (30);
reconciliation against the file total (31); the column map and the API.

    pytest tests/test_p12_bank_statements.py -q -p no:cacheprovider -W ignore::DeprecationWarning
"""
import csv
import io
from datetime import date, datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient
from starlette.exceptions import HTTPException

import app.models.pay_inputs  # noqa: F401
import app.models.salary  # noqa: F401
from app.core.dependencies import get_current_user
from app.core.errors import AppError
from app.models.audit_log import AuditLog
from app.models.bank_statement import BankStatement, BankStatementEntry
from app.models.payout import CompanyBankAccount, PayoutLine
from app.models.payroll import PayrollRecord
from app.routers import payouts as payout_routes
from app.services import bank_statement_parsers as parsers
from app.services import bank_statements as bs
from app.services import location_service, payouts as svc
from test_bank_controls_p7 import layout
from test_file_links_48 import _api
from test_payouts import approve, team
from test_punches import db, make_employee  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit
ACCOUNT = "30000000001"
PAY_DAY = date(2026, 11, 10)


@pytest.fixture(autouse=True)
def env(monkeypatch, tmp_path):
    now = datetime(2026, 11, 10, 12, tzinfo=ZoneInfo("Asia/Kolkata"))
    monkeypatch.setattr(location_service, "utc_now", lambda: now.astimezone(ZoneInfo("UTC")))
    monkeypatch.setattr(svc, "FILES_DIR", str(tmp_path))


def batch(db, salaries=(20_000.0, 15_000.0), names=("Ravi Kumar", "Asha Devi"), file=True, preset="sbi"):
    maker, checker, secret, people = team(db, salaries)
    for e, n in zip(people, names):
        e.name = n
    db.commit()
    svc.save_account(db, maker, None, {"account_number": ACCOUNT, "ifsc": "SBIN0000001",
                                       "layout_id": layout(db, preset).id})
    b = svc.prepare(db, maker, {"source": "month", "year": 2026, "month": 10})
    approve(db, checker, secret, b)
    if file:
        svc.bank_file(db, maker, b)
    return maker, b


def sbi_csv(rows, account=ACCOUNT, period=("01/11/2026", "30/11/2026")) -> bytes:
    """An SBI-like export: a few lines about the account, then the table. rows: (day, text, ref, debit, credit)."""
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(["State Bank of India", "", "", "", "", "", ""])
    w.writerow([f"Account Number : {account}", "", "", "", "", "", ""])
    w.writerow([f"Statement From : {period[0]} To : {period[1]}", "", "", "", "", "", ""])
    w.writerow([])
    w.writerow(["Txn Date", "Value Date", "Description", "Ref No./Cheque No.", "Debit", "Credit", "Balance"])
    for day, text, ref, dr, cr in rows:
        w.writerow([f"{day:%d %b %Y}", f"{day:%d %b %Y}", text, ref, f"{dr:,.2f}" if dr else "",
                    f"{cr:,.2f}" if cr else "", "1,00,000.00"])
    return out.getvalue().encode()


def read(db, who, rows, name="stmt.csv", **kw):
    return bs.upload(db, who, None, name, sbi_csv(rows, **kw))


def entries_of(db, s):
    return db.query(BankStatementEntry).filter_by(statement_id=s.id).order_by(BankStatementEntry.id).all()


def people_of(b):
    """(Ravi's line, Asha's line): the lines come in name order."""
    lines = {ln.name: ln for ln in b.lines}
    return lines["Ravi Kumar"], lines["Asha Devi"]


def code_of(e) -> str:
    return getattr(e.value, "code", None)


# ─────────────────────────────────────────────────────────────── 26: reading each format, once

def test_each_format_is_read(db):
    from openpyxl import Workbook
    hr = make_employee(db, "Hr", role="admin")
    svc.save_account(db, hr, None, {"account_number": ACCOUNT, "ifsc": "SBIN0000001"})
    s, _ = read(db, hr, [(date(2026, 11, 3), "NEFT DR-HDFC0000123-RAVI KUMAR", "N1", 1000, None),
                         (date(2026, 11, 4), "INTEREST", "", None, 12.5)])
    assert (s.format, s.account_masked, s.added, s.currency) == ("csv", "••••0001", 2, "INR")
    assert (s.period_from, s.period_to) == (date(2026, 11, 1), date(2026, 11, 30))
    assert [(e.direction, e.amount) for e in entries_of(db, s)] == [("debit", Decimal("1000.00")),
                                                                     ("credit", Decimal("12.50"))]
    wb = Workbook()
    ws = wb.active
    ws.append(["ICICI Bank"])
    ws.append(["Account Number", "XXXXXXX0001"])
    ws.append([])
    ws.append(["S No.", "Value Date", "Transaction Date", "Cheque Number", "Transaction Remarks",
               "Withdrawal Amount (INR )", "Deposit Amount (INR )", "Balance (INR )"])
    ws.append([1, datetime(2026, 11, 5), datetime(2026, 11, 5), "", "BIL/ELECTRICITY", 2450.0, None, 90000.0])
    buf = io.BytesIO()
    wb.save(buf)
    s, _ = bs.upload(db, hr, None, "icici.xlsx", buf.getvalue())
    assert (s.format, s.added, entries_of(db, s)[0].amount) == ("xlsx", 1, Decimal("2450.00"))
    mt = (":20:STMT1\n:25:SBIN0000001/30000000001\n:28C:1/1\n:60F:C261031INR100000,00\n"
          ":61:2611061106D500,00NTRFREF1//B77\n:86:ATM CASH\n:62F:C261106INR99500,00\n-").encode()
    s, _ = bs.upload(db, hr, None, "nov.sta", mt)
    assert (s.format, float(s.opening_balance), float(s.closing_balance)) == ("mt940", 100000.0, 99500.0)
    e = entries_of(db, s)[0]
    assert (e.reference, e.narration, e.amount) == ("REF1 B77", "ATM CASH", Decimal("500.00"))
    camt = f"""<?xml version="1.0"?><Document xmlns="urn:iso:std:iso:20022:tech:xsd:camt.053.001.02"><BkToCstmrStmt>
      <Stmt><Acct><Id><Othr><Id>{ACCOUNT}</Id></Othr></Id><Ccy>INR</Ccy></Acct>
      <Ntry><Amt Ccy="INR">750.00</Amt><CdtDbtInd>DBIT</CdtDbtInd><ValDt><Dt>2026-11-07</Dt></ValDt>
      <AcctSvcrRef>C9</AcctSvcrRef><AddtlNtryInf>RENT</AddtlNtryInf></Ntry></Stmt></BkToCstmrStmt></Document>"""
    s, _ = bs.upload(db, hr, None, "nov.xml", camt.encode())
    assert (s.format, entries_of(db, s)[0].narration) == ("camt053", "RENT")


def test_the_same_file_twice_is_refused_and_overlaps_add_nothing_twice(db):
    hr = make_employee(db, "Hr", role="admin")
    svc.save_account(db, hr, None, {"account_number": ACCOUNT, "ifsc": "SBIN0000001"})
    rows = [(date(2026, 11, 3), "BANK CHARGES", "", 11.8, None), (date(2026, 11, 3), "BANK CHARGES", "", 11.8, None),
            (date(2026, 11, 4), "RENT", "R4", 5000, None)]
    first, _ = read(db, hr, rows)
    assert first.added == 3                                              # two equal charges are two entries
    with pytest.raises(AppError) as e:
        read(db, hr, rows)
    assert code_of(e) == "statement_duplicate" and e.value.status_code == 409
    again, _ = read(db, hr, rows + [(date(2026, 11, 9), "INTEREST", "", None, 40)], period=("03/11/2026", "09/11/2026"))
    assert (again.added, again.duplicates) == (1, 3)
    assert db.query(BankStatementEntry).count() == 4


def test_another_account_or_currency_is_refused(db):
    hr = make_employee(db, "Hr", role="admin")
    rows = [(date(2026, 11, 3), "RENT", "R4", 5000, None)]
    with pytest.raises(AppError) as e:
        read(db, hr, rows)                                               # no paying account saved to check it with
    assert code_of(e) == "no_paying_account"
    svc.save_account(db, hr, None, {"account_number": ACCOUNT, "ifsc": "SBIN0000001"})
    with pytest.raises(AppError) as e:
        read(db, hr, rows, account="99999999999")
    assert code_of(e) == "statement_account" and "••••9999" in e.value.detail
    with pytest.raises(AppError) as e:
        read(db, hr, rows, account="XXXXXXX9999")
    assert code_of(e) == "statement_account"
    assert read(db, hr, rows, account="XXXXXXX0001")[0].added == 1        # a masked number: its visible end
    mt = ":20:S\n:25:30000000001\n:60F:C261031AED10,00\n:61:261106D5,00NTRFX\n:62F:C261106AED5,00\n".encode()
    with pytest.raises(AppError) as e:
        bs.upload(db, hr, None, "aed.sta", mt)
    assert code_of(e) == "statement_currency"


# ─────────────────────────────────────────────────────────────── 27: matching debits

def test_our_reference_pays_the_line_and_sends_the_approved_batch_then_the_utr_matches(db):
    maker, b = batch(db)
    ravi, asha = people_of(b)
    s, counts = read(db, maker, [(PAY_DAY, f"NEFT DR-SBIN0000123-RAVI KUMAR-HRMS{ravi.id}", "SBIN52026", ravi.amount,
                                  None)])
    e = entries_of(db, s)[0]
    assert (e.match_kind, e.payout_line_id, e.match_rule, e.matched_by) == ("line", ravi.id, "reference", None)
    assert (b.status, b.sent_how) == ("sent", "statement") and e.changes == ["sent", "paid"]
    assert (ravi.status, ravi.utr, ravi.paid_at) == ("paid", "SBIN52026", datetime(2026, 11, 10))
    assert asha.status == "processing" and db.get(PayrollRecord, ravi.record_id).paid_at == datetime(2026, 11, 10)
    assert counts == {"lines": 1, "batches": 0, "paid": 1, "sent": 1, "returns": 0}
    sent = db.query(AuditLog).filter_by(action="payout_batch_sent").one()
    assert sent.details["how"] == "statement"
    body = f"Reference,Status,UTR,Reason,Amount\nW1,Success,UTR77001,,{asha.amount}\n".encode()
    svc.upload_response(db, maker, b, "resp.csv", body)
    assert (asha.status, b.status) == ("paid", "done")
    s2, _ = read(db, maker, [(date(2026, 11, 11), "NEFT DR TO A/C HOLDER", "UTR77001", asha.amount, None)],
                 period=("11/11/2026", "11/11/2026"))
    e2 = entries_of(db, s2)[0]
    assert (e2.match_kind, e2.payout_line_id, e2.match_rule, e2.changes) == ("line", asha.id, "utr", None)
    assert bs.debited(db, [b.id])[b.id]["amount"] == round(ravi.amount + asha.amount, 2)


def test_one_debit_equal_to_the_file_total_near_the_pay_date_is_the_batch(db):
    maker, b = batch(db)
    late, _ = read(db, maker, [(date(2026, 12, 30), "BULK UPLOAD SALARY", "BLK1", b.file_total, None)],
                   period=("30/12/2026", "30/12/2026"))
    assert entries_of(db, late)[0].match_kind == "none" and b.status == "approved"    # a month later: not it
    s, _ = read(db, maker, [(date(2026, 11, 11), "BULK UPLOAD SALARY", "BLK2", b.file_total, None)])
    e = entries_of(db, s)[0]
    assert (e.match_kind, e.batch_id, e.payout_line_id, e.match_rule) == ("batch", b.id, None, "total")
    assert (b.status, b.sent_how) == ("sent", "statement")
    assert {ln.status for ln in b.lines} == {"processing"}                # a total says sent, not each one paid
    assert bs.rematch(db, maker, None)["batches"] == 0                    # the late one stays: debited once


def test_the_amount_with_the_name_or_account_end_only_when_one_line_fits(db):
    maker, b = batch(db, salaries=(20_000.0, 20_000.0))
    ravi, asha = people_of(b)
    assert ravi.amount == asha.amount
    s, _ = read(db, maker, [(PAY_DAY, "SALARY TRANSFER", "T1", ravi.amount, None),
                            (PAY_DAY, "IMPS/P2A/50100000001/SAL", "T2", ravi.amount, None),
                            (PAY_DAY, "NEFT-RAVI KUMAR-SALARY OCT", "T3", ravi.amount, None)])
    one, two, three = entries_of(db, s)
    assert one.match_kind == "none"                                       # both lines fit the amount: left for HR
    assert (two.payout_line_id, two.match_rule) == (asha.id, "name")      # the account's last 4 digits
    assert (three.payout_line_id, three.match_rule) == (ravi.id, "name")
    assert (ravi.status, asha.status, b.status) == ("paid", "paid", "done")


# ─────────────────────────────────────────────────────────────── 28: how a batch was sent

def test_mark_sent_needs_the_file_and_a_response_sends_an_approved_batch(db):
    maker, b = batch(db, file=False)
    with pytest.raises(AppError) as e:
        svc.mark_sent(db, maker, b)
    assert code_of(e) == "file_not_made"
    body = "Reference,Status,UTR,Reason,Amount\nW0,Success,U1,,\nW1,Success,U2,,\n".encode()
    with pytest.raises(AppError) as e:
        svc.upload_response(db, maker, b, "resp.csv", body)
    assert code_of(e) == "file_not_made" and b.status == "approved"
    svc.bank_file(db, maker, b)
    r = svc.upload_response(db, maker, b, "resp.csv", body)
    assert (r.paid, b.status, b.sent_how) == (2, "done", "response") and b.sent_at is not None
    assert svc.batch_view(db, b, maker)["sent_how"] == "response"
    how = [x.details.get("how") for x in db.query(AuditLog).filter_by(action="payout_batch_sent")]
    assert how == ["response"]


def test_mark_sent_by_hand_once_the_file_is_made(db):
    maker, b = batch(db)
    svc.mark_sent(db, maker, b)
    assert (b.status, b.sent_how) == ("sent", "manual")
    assert svc.batch_view(db, b, maker)["sent_how"] == "manual"


# ─────────────────────────────────────────────────────────────── 29: returns flagged, nothing changed

def test_a_credit_that_fits_a_paid_line_is_flagged_and_changes_nothing(db):
    maker, b = batch(db)
    svc.mark_sent(db, maker, b)
    svc.mark_paid(db, maker, b, None)
    ravi, asha = people_of(b)
    ravi.paid_at = asha.paid_at = datetime(2026, 11, 10, 9)                  # paid on the pay day
    db.commit()
    s, counts = read(db, maker, [(date(2026, 11, 15), "NEFT RETURN RAVI KUMAR A/C CLOSED", "RT1", None, ravi.amount),
                                 (date(2027, 1, 30), "NEFT RETURN ASHA DEVI", "RT2", None, asha.amount)],
                     period=("15/11/2026", "30/01/2027"))
    flagged, old = entries_of(db, s)
    assert (flagged.match_kind, flagged.payout_line_id, counts["returns"]) == ("return", ravi.id, 1)
    assert old.match_kind == "none"                                       # 45 days after it was paid: not flagged
    assert (ravi.status, b.status) == ("paid", "done")                    # nothing changed by itself
    assert bs.debited(db, [b.id])[b.id]["returns"] == 1
    with pytest.raises(HTTPException):
        bs.confirm_return(db, maker, flagged, "")
    bs.confirm_return(db, maker, flagged, "Account closed, asked for a new one")
    assert (ravi.status, b.status, flagged.changes) == ("reversed", "failures", ["returned"])
    assert ravi.failure_reason.startswith("Returned by the bank on 15 Nov 2026")
    assert db.get(PayrollRecord, ravi.record_id).paid_at is None
    again = svc.prepare(db, maker, {"source": "month", "year": 2026, "month": 10})      # paid again in a new batch
    assert [ln.record_id for ln in again.lines] == [ravi.record_id]
    with pytest.raises(HTTPException):
        bs.unmatch(db, maker, flagged, "Changed my mind")                   # a confirmed return stays


# ─────────────────────────────────────────────────────────────── 30: by hand, audited

def test_match_unmatch_and_not_payroll_by_hand_with_a_note(db):
    maker, b = batch(db)
    svc.mark_sent(db, maker, b)
    ravi, asha = people_of(b)
    s, _ = read(db, maker, [(PAY_DAY, "TRF TO SAVINGS", "M1", ravi.amount, None),
                            (PAY_DAY, "BANK CHARGES GST", "M2", 17.7, None)])
    e, charge = entries_of(db, s)
    assert e.match_kind == "none"
    with pytest.raises(HTTPException) as x:
        bs.match(db, maker, e, line_id=asha.id)                          # another amount
    assert x.value.status_code == 409
    bs.match(db, maker, e, line_id=ravi.id, note="Ravi's salary")
    assert (e.match_kind, e.match_rule, e.matched_by, ravi.status) == ("line", "hand", maker.id, "paid")
    with pytest.raises(HTTPException) as x:
        bs.unmatch(db, maker, e, "")
    assert x.value.status_code == 422
    bs.unmatch(db, maker, e, "Not his: a transfer")
    assert (e.match_kind, e.payout_line_id, ravi.status, ravi.paid_at) == ("none", None, "processing", None)
    assert bs.rematch(db, maker, None)["lines"] == 0 and e.match_kind == "none"     # HR's call stands
    bs.ignore(db, maker, charge, "Bank charges")
    assert (charge.match_kind, charge.note) == ("ignored", "Bank charges")
    bs.match(db, maker, e, batch_id=b.id, note="The whole batch, less charges")
    assert (e.match_kind, e.batch_id) == ("batch", b.id)
    acts = {a.action: a for a in db.query(AuditLog).filter(AuditLog.action.like("bank_entry_%"))}
    assert set(acts) == {"bank_entry_matched", "bank_entry_unmatched", "bank_entry_ignored"}
    assert acts["bank_entry_unmatched"].details["line_unpaid"] is True and acts["bank_entry_unmatched"].performed_by == maker.id
    assert acts["bank_entry_ignored"].details["note"] == "Bank charges"


# ─────────────────────────────────────────────────────────────── 31: reconciliation

def test_reconciliation_shows_the_debited_amount_against_the_file_total(db):
    maker, b = batch(db)
    read(db, maker, [(PAY_DAY, "BULK UPLOAD", "B1", b.file_total, None)])
    rec = svc.reconciliation(db, 2026, 10)
    row = next(x for x in rec["batches"] if x["id"] == b.id)
    assert (row["file_total"], row["debited"], row["debited_entries"], row["sent_how"]) == (
        b.file_total, b.file_total, 1, "statement")
    view = svc.batch_view(db, b, maker)
    assert view["statement"]["amount"] == b.file_total and view["statement"]["last"] == "2026-11-10"


# ─────────────────────────────────────────────────────────────── the API, the column map, 3-decimal currencies

def test_the_api_and_a_column_map_for_an_unknown_export(db):
    maker, b = batch(db)
    api = _api(db, payout_routes.router)
    api.dependency_overrides[get_current_user] = lambda: maker
    c = TestClient(api)
    ravi, _ = people_of(b)
    odd = f"Posted|Info|Out|In\n10/11/2026|SAL RAVI KUMAR HRMS{ravi.id}|{ravi.amount}|\n".encode()
    r = c.post("/api/payouts/statements", files={"file": ("odd.csv", odd, "text/csv")})
    assert r.status_code == 422 and r.json()["code"] == "statement_columns"
    assert r.json()["detail"]["headers"] == ["Posted", "Info", "Out", "In"]
    r = c.put("/api/payouts/statements/columns", json={"columns": {"date": "Posted", "narration": "Info"}})
    assert r.status_code == 422                                         # the amounts too
    r = c.put("/api/payouts/statements/columns", json={"columns": {"date": "Posted", "narration": "Info",
                                                                   "debit": "Out", "credit": "In"}})
    assert r.status_code == 200 and c.get("/api/payouts/statements/columns").json()["columns"]["debit"] == "Out"
    r = c.post("/api/payouts/statements", files={"file": ("odd.csv", odd, "text/csv")})
    assert r.status_code == 201 and r.json()["counts"]["lines"] == 1
    sid = r.json()["statement"]["id"]
    assert c.get("/api/payouts/statements").json()[0]["now"]["matched"] == 1
    rows = c.get("/api/payouts/statements/entries", params={"state": "matched"}).json()
    assert rows[0]["line"]["name"] == "Ravi Kumar" and rows[0]["batch"]["sent_how"] == "statement"
    assert c.get(f"/api/payouts/statements/{sid}").json()["added"] == 1
    assert c.get("/api/payouts/statements/entries", params={"state": "unmatched"}).json() == []
    cands = c.get(f"/api/payouts/statements/entries/{rows[0]['id']}/candidates").json()
    assert [x["name"] for x in cands["lines"]] == ["Asha Devi"]           # Ravi's line is taken
    r = c.post(f"/api/payouts/statements/entries/{rows[0]['id']}/unmatch", json={"note": "Wrong one"})
    assert r.status_code == 200 and r.json()["match_kind"] == "none"
    assert c.get("/api/payouts/statements/entries/99999/candidates").status_code == 404


def test_a_gulf_company_reads_three_decimals(db):
    from app.models.org import LegalEntity
    hr = make_employee(db, "Hr", role="admin")
    ent = LegalEntity(name="Kuwait Co", country="KW", currency="KWD", timezone="Asia/Kuwait", weekend_days=[4, 5],
                      payroll_pack="kuwait")
    db.add(ent)
    db.flush()
    db.add(CompanyBankAccount(entity_id=ent.id, account_number="KW81CBKU0000000000001234560101", provider="none"))
    db.commit()
    camt = """<?xml version="1.0"?><Document xmlns="urn:iso:std:iso:20022:tech:xsd:camt.053.001.08"><BkToCstmrStmt>
      <Stmt><Acct><Id><IBAN>KW81CBKU0000000000001234560101</IBAN></Id><Ccy>KWD</Ccy></Acct>
      <Ntry><Amt Ccy="KWD">412.3456</Amt><CdtDbtInd>DBIT</CdtDbtInd><BookgDt><Dt>2026-11-02</Dt></BookgDt></Ntry>
      </Stmt></BkToCstmrStmt></Document>"""
    s, _ = bs.upload(db, hr, ent.id, "kw.xml", camt.encode())
    assert (s.currency, entries_of(db, s)[0].amount) == ("KWD", Decimal("412.346"))


def test_the_parsers_values(db):
    assert parsers.to_amount("1,23,456.78") == (Decimal("123456.78"), None)
    assert parsers.to_amount("(1,234.50)")[0] == Decimal("-1234.50")
    assert parsers.to_amount("1,234.50 Dr") == (Decimal("1234.50"), "dr")
    assert parsers.to_amount("INR 99") == (Decimal("99"), None) and parsers.to_amount("-")[0] is None
    assert parsers.to_date("05-Oct-2026") == date(2026, 10, 5) == parsers.to_date("05/10/26 10:15")
    assert parsers.to_date("2026-10-05T00:00:00") == date(2026, 10, 5) and parsers.to_date("x") is None
    kotak = b"Date;Description;Chq / Ref No.;Amount;Dr / Cr;Balance\n05-11-2026;IMPS OUT;R1;150.00;DR;10.00\n" \
            b"06-11-2026;REFUND;R2;150.00;CR;160.00\n"
    p = parsers.parse("k.csv", kotak)
    assert [(e.direction, e.amount) for e in p.entries] == [("debit", Decimal("150.00")), ("credit", Decimal("150.00"))]
    for name, data in (("s.xls", b"\xd0\xcf\x11\xe0"), ("s.pdf", b"%PDF-1.4"), ("s.xml", b"<x/>")):
        with pytest.raises(parsers.StatementError):
            parsers.parse(name, data)
    with pytest.raises(parsers.StatementError):
        parsers.parse("bomb.xml", b'<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "aaaa">]><BkToCstmrStmt>&a;'
                                  b'</BkToCstmrStmt>')
    assert bs.same_account("SBIN0000001/30000000001", ACCOUNT) and not bs.same_account("31000000001", ACCOUNT)
    assert bs.name_in("Ravi Kumar", "NEFT-RAVI KUMAR-SAL") and not bs.name_in("Ravi Kumar", "NEFT-RAVINDRA KUMAR")
