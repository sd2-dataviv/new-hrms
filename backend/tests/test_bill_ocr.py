"""Roadmap 34 A: bill photo OCR for expenses, with the vision and text models mocked.

    pytest tests/test_bill_ocr.py -v
"""
import asyncio
import io
import json
from datetime import date, datetime, timedelta
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest
from fastapi import HTTPException

from app.core.langs import LANGS
from app.models.expense import ExpenseClaim, ExpenseLine
from app.models.messaging import MessageLog
from app.services import ai_ocr, bill_ocr, expenses, location_service, wa_media
from app.services import wa_selfservice as wa
from test_punches import db, make_employee  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit
TODAY = date(2026, 11, 10)
JPG = b"\xff\xd8\xff\xe0" + b"0" * 200
PHONE = "+919876543210"
BILL = ("SHELL PETROL PUMP\nKothrud, Pune\nGSTIN: 27AAACS1234F1Z5\nBill No: 4411   Date: 09/11/2026\n"
        "Petrol 12.5 L x 99.20\nSub Total 1,050.85\nCGST 9% 94.58\nSGST 9% 94.57\nGrand Total Rs. 1,240.00\nThank you")
GULF = "ADNOC Distribution\nTRN: 100234567890003\nDate 2026-11-08\nTotal AED 85.50\nVAT 5% 4.07"
AI = {"merchant": "Shell Petrol Pump", "total": None, "currency": "INR", "date": "2026-11-09",
      "tax_id": "27AAACS1234F1Z5", "tax_amount": 189.15, "category": "other"}


@pytest.fixture
def models(monkeypatch, tmp_path):
    """The vision and text models mocked; no background threads."""
    now = datetime(2026, 11, 10, 12, tzinfo=ZoneInfo("Asia/Kolkata"))
    monkeypatch.setattr(location_service, "utc_now", lambda: now.astimezone(ZoneInfo("UTC")))
    monkeypatch.setattr(expenses, "FILES_DIR", str(tmp_path / "expenses"))
    monkeypatch.setattr(wa_media, "INBOX", str(tmp_path / "inbox"))
    state = {"text": BILL, "error": None, "ocr_calls": 0, "ai": dict(AI), "prompts": [], "queued": []}

    def read(db, data, filename):
        state["ocr_calls"] += 1
        if state["error"]:
            raise state["error"]
        return ai_ocr.Ocr(state["text"], "gemma4:26b", 1, 2.5)

    def chat(db, **kw):
        state["prompts"].append(kw["messages"])
        if state["ai"] is None:
            raise RuntimeError("down")
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps(state["ai"])))])
    from app.services import ai_model
    monkeypatch.setattr(ai_ocr, "read", read)
    monkeypatch.setattr(ai_model, "chat", chat)
    monkeypatch.setattr(bill_ocr, "queue", lambda db, line_id: state["queued"].append(line_id))
    return state


def person(db, name="Ravi"):
    e = make_employee(db, name)
    e.phone, e.whatsapp_opt_in = "98765 43210", True
    db.commit()
    return e


def run(db, ln):
    """What the background thread does."""
    status = bill_ocr.read_line(db, ln)
    db.commit()
    bill_ocr._after(db, ln, status)
    return status


def view_of(db, c, who, ln):
    return next(x for x in expenses.claim_view(db, c, who)["lines"] if x["id"] == ln.id)


# ─────────────────────────────────────────────── reading the text

def test_rules_find_total_date_tax_currency_and_category():
    r = bill_ocr.rule_fields(BILL)
    assert r["total"] == 1240.0 and r["date"] == "2026-11-09" and r["currency"] == "INR"
    assert r["tax_id"] == "27AAACS1234F1Z5" and r["merchant"] == "SHELL PETROL PUMP"
    g = bill_ocr.rule_fields(GULF)
    assert (g["total"], g["currency"], g["date"], g["tax_id"]) == (85.5, "AED", "2026-11-08", "100234567890003")
    assert bill_ocr.rule_total("Sub total 900\nTotal tax 90\nTotal items 3") is None
    assert bill_ocr.rule_total("TOTAL\nRs.1,180.50") == 1180.5                   # the amount on the next line
    assert bill_ocr._day("Dated 3 Dec 2026") == date(2026, 12, 3) and bill_ocr._day("١٥-٠٣-٢٠٢٦") == date(2026, 3, 15)
    assert [bill_ocr.guess_category(m) for m in ("Indian Oil Petrol Pump", "Hotel Saravana Bhavan", "IndiGo Airlines",
                                                 "Hotel Taj, room charges 2 nights", "Apollo Pharmacy", "Jio recharge",
                                                 "Gupta Stores")] == \
        ["local_conveyance", "food", "travel", "lodging", "medical", "mobile_internet", None]


def test_the_text_model_reads_the_fields_and_the_rule_finds_a_missing_total(db, models):
    fields, method = bill_ocr.fields_of(db, BILL)
    assert method == "ai" and fields["total"] == 1240.0 and fields["merchant"] == "Shell Petrol Pump"
    assert fields["category"] == "local_conveyance"                        # from the merchant, not the model's "other"
    system, user = models["prompts"][0]
    assert "DATA" in system["content"] and "GSTIN" in user["content"]
    models["ai"] = {"merchant": "X", "total": "AED 85.50", "currency": "dirham", "date": "soon", "category": "mileage"}
    fields, _ = bill_ocr.fields_of(db, GULF)
    assert (fields["total"], fields["currency"], fields["date"]) == (85.5, "AED", "2026-11-08")   # bad values: the rules
    models["ai"] = None                                                     # the text model down: the rules alone
    fields, method = bill_ocr.fields_of(db, BILL)
    assert method == "rule" and fields["total"] == 1240.0 and fields["category"] == "local_conveyance"


# ─────────────────────────────────────────────── scan a bill

def test_scan_makes_a_pending_line_then_the_read_fills_it(db, models):
    ravi = person(db)
    c, ln = bill_ocr.scan(db, ravi, "IMG_1.jpg", JPG)
    assert c.title == "Bills, November 2026" and c.status == "draft" and models["queued"] == [ln.id]
    assert (ln.ocr_status, ln.amount, ln.category, ln.description, ln.date) == ("pending", 0, "other", "Bill", TODAY)
    assert ln.receipt_stored and view_of(db, c, ravi, ln)["ocr"]["status"] == "pending"
    with pytest.raises(HTTPException) as e:                                 # not read yet: the amount is missing
        expenses.submit(db, c, ravi)
    assert "type the amount" in e.value.detail[0]["msg"]
    assert run(db, ln) == "read" and models["ocr_calls"] == 1
    db.refresh(ln)
    assert (ln.amount, ln.base_amount, ln.merchant, ln.date, ln.category) == \
        (1240.0, 1240.0, "Shell Petrol Pump", date(2026, 11, 9), "local_conveyance")
    assert ln.description == "Bill: Shell Petrol Pump" and c.total == 1240.0
    v = view_of(db, c, ravi, ln)["ocr"]
    assert v["status"] == "read" and set(v["check"]) == {"amount", "merchant", "date", "category", "description"}
    assert v["read"]["tax_id"] == "27AAACS1234F1Z5" and "Grand Total" in v["text"]
    expenses.update_line(db, c, ln.id, {"description": "Fuel for the site visit"})     # saved: no more "check it"
    assert view_of(db, c, ravi, ln)["ocr"]["check"] == [] and view_of(db, c, ravi, ln)["bill_checks"] == []
    c2, ln2 = bill_ocr.scan(db, ravi, "IMG_2.jpg", JPG + b"1")               # the latest draft is used again
    assert c2.id == c.id and len(c.lines) == 2
    with pytest.raises(HTTPException):
        bill_ocr.scan(db, ravi, "virus.exe", b"MZ\x90\x00")
    assert len(c.lines) == 2


def test_a_receipt_added_the_old_way_is_read_and_checked_for_the_approvers(db, models):
    ravi = person(db)
    c = expenses.create_claim(db, ravi, "Pune visit")
    ln = expenses.add_line(db, c, {"date": TODAY - timedelta(days=1), "category": "food",
                                   "description": "Team lunch", "amount": 1500})
    expenses.add_receipt(db, c, ln.id, "bill.jpg", JPG)
    assert ln.ocr_status == "pending" and models["queued"] == [ln.id]
    models["ai"] = {"merchant": "Cafe Coffee Day", "total": 1240, "currency": "INR", "date": "2026-11-05"}
    run(db, ln)
    db.refresh(ln)
    assert (ln.amount, ln.category, ln.date, ln.merchant) == (1500, "food", TODAY - timedelta(days=1), "Cafe Coffee Day")
    v = view_of(db, c, ravi, ln)
    assert v["ocr"]["check"] == ["merchant"]                                 # only the empty field was filled
    assert [b["code"] for b in v["bill_checks"]] == ["over_bill", "date_outside"]
    assert v["bill_checks"][0]["label"] == "Claimed more than the bill" and "₹1,240.00" in v["bill_checks"][0]["detail"]
    assert v["bill_checks"][1]["label"] == "Bill date outside the claim's days"
    expenses.update_line(db, c, ln.id, {"amount": 1240, "date": date(2026, 11, 5)})
    assert view_of(db, c, ravi, ln)["bill_checks"] == []
    expenses.update_line(db, c, ln.id, {"amount": 1500})
    assert [b["code"] for b in view_of(db, c, ravi, ln)["bill_checks"]] == ["over_bill"]
    expenses.submit(db, c, ravi)                                             # badges never block
    assert c.status in ("submitted", "pending_hr")
    c.status = "draft"
    expenses.remove_receipt(db, c, ln.id)
    assert ln.ocr_status is None and view_of(db, c, ravi, ln)["bill_checks"] == []


def test_possible_duplicates_same_file_or_same_shop_date_amount(db, models):
    ravi, asha = person(db), make_employee(db, "Asha")
    a = expenses.create_claim(db, ravi, "Mine")
    b = expenses.create_claim(db, asha, "Hers")
    la = expenses.add_line(db, a, {"date": TODAY, "category": "food", "description": "Lunch", "amount": 300,
                                   "merchant": "Hotel Sai"})
    lb = expenses.add_line(db, b, {"date": TODAY, "category": "food", "description": "Lunch", "amount": 250})
    expenses.add_receipt(db, a, la.id, "a.jpg", JPG)
    expenses.add_receipt(db, b, lb.id, "b.jpg", JPG)                         # the same file, someone else
    assert [x["code"] for x in view_of(db, a, ravi, la)["bill_checks"]] == ["duplicate"]
    assert f"claim #{a.id}" in view_of(db, b, asha, lb)["bill_checks"][0]["detail"]
    b.status = "cancelled"
    db.commit()
    assert view_of(db, a, ravi, la)["bill_checks"] == []
    c = expenses.create_claim(db, ravi, "Again")
    lc = expenses.add_line(db, c, {"date": TODAY, "category": "food", "description": "Lunch", "amount": 300,
                                   "merchant": "hotel sai "})
    d = view_of(db, c, ravi, lc)["bill_checks"]
    assert d[0]["label"] == "Possible duplicate" and f"claim #{a.id}" in d[0]["detail"]


def test_model_down_retries_then_fails_and_no_vision_model_fails_at_once(db, models):
    ravi = person(db)
    c, ln = bill_ocr.scan(db, ravi, "IMG_1.jpg", JPG)
    models["error"] = ai_ocr.OcrUnavailable("The AI server did not answer (ConnectError).")
    assert run(db, ln) == "pending" and ln.ocr_tries == 1 and "try again" in ln.ocr_fields["note"]
    assert bill_ocr.retry_pending(db) == 0                                   # tried just now: not yet
    for _ in range(5):
        ln.ocr_at = datetime.utcnow() - timedelta(minutes=20)
        db.commit()
        assert bill_ocr.retry_pending(db) == 1
    db.refresh(ln)
    assert ln.ocr_status == "failed" and ln.ocr_tries == 6 and models["ocr_calls"] == 6
    assert ln.ocr_fields["note"].startswith("Could not read: fill it by hand") and ln.amount == 0
    models["error"] = ai_ocr.OcrNoModel("No model on the AI server can read images.")
    _, ln2 = bill_ocr.scan(db, ravi, "IMG_2.jpg", JPG + b"2")
    assert run(db, ln2) == "failed" and "No model" in ln2.ocr_fields["note"] and ln2.ocr_tries == 1


def test_a_line_saved_while_the_ai_reads_is_kept(db, models, monkeypatch):
    ravi = person(db)
    c, ln = bill_ocr.scan(db, ravi, "IMG_1.jpg", JPG)

    def slow(db_, data, filename):                                          # the person saves it meanwhile
        expenses.update_line(db_, c, ln.id, {"category": "food", "description": "Lunch", "amount": 99})
        expenses.remove_receipt(db_, c, ln.id)
        return ai_ocr.Ocr(BILL, "gemma4:26b", 1, 2.5)
    monkeypatch.setattr(ai_ocr, "read", slow)
    assert run(db, ln) == "stale"
    assert (ln.amount, ln.merchant, ln.ocr_status) == (99, None, None)


def test_a_pdf_with_text_needs_no_vision_model(db, models):
    from fpdf import FPDF
    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("Helvetica", size=12)
    for row in BILL.replace("Rs.", "INR").splitlines():
        pdf.cell(0, 8, row, new_x="LMARGIN", new_y="NEXT")
    ravi = person(db)
    c, ln = bill_ocr.scan(db, ravi, "invoice.pdf", bytes(pdf.output()))
    assert run(db, ln) == "read" and models["ocr_calls"] == 0
    assert ln.amount == 1240.0 and ln.receipt_type == "application/pdf"


def test_the_scan_route(db, models):
    from starlette.datastructures import UploadFile

    from app.routers import expenses as route
    ravi = person(db)
    up = UploadFile(file=io.BytesIO(JPG), filename="IMG_9.jpg")
    out = asyncio.run(route.scan_bill(file=up, claim_id=None, db=db, current_user=ravi))
    assert out["line"]["ocr"]["status"] == "pending" and out["claim"]["lines_count"] == 1
    other = make_employee(db, "Other")
    with pytest.raises(HTTPException) as e:                                  # someone else's claim
        asyncio.run(route.scan_bill(file=UploadFile(file=io.BytesIO(JPG), filename="x.jpg"), claim_id=out["claim_id"],
                                    db=db, current_user=other))
    assert e.value.status_code in (403, 404)


# ─────────────────────────────────────────────── WhatsApp

def test_whatsapp_new_bill_read_for_me_and_the_answer_in_the_chat(db, models):
    ravi = person(db)
    wa.save_settings(db, {"enabled": True})
    c = expenses.create_claim(db, ravi, "Site visit")
    old = expenses.add_line(db, c, {"date": TODAY, "category": "travel", "description": "Bus", "amount": 240})
    say = lambda option=None, media=None: wa.handle(db, PHONE, None, option, None, provider="test", media=media)  # noqa: E731
    say(media={"provider": "inline", "data": JPG, "filename": "IMG_1.jpg"})
    pick = say("f:bill")[0]
    assert [o[0] for o in pick["options"]] == ["bl:new", f"bl:{old.id}"]
    assert pick["options"][0][1] == "New bill: read it for me"
    for lang in LANGS:
        assert len(wa._t(lang, "bl:new")) <= 24 and len(wa._t(lang, "bd:new")) <= 72
    assert "Reading the bill" in say("bl:new")[0]["text"]
    ln = db.query(ExpenseLine).filter(ExpenseLine.id != old.id).one()
    assert ln.claim_id == c.id and ln.ocr_fields["via"] == "wa:" + PHONE and old.receipt_stored is None
    run(db, ln)
    out = db.query(MessageLog).filter(MessageLog.direction == "out").order_by(MessageLog.id.desc()).first()
    assert "₹1,240.00 · Shell Petrol Pump · 9 Nov: added to your draft claim \"Site visit\"" in out.body
    assert ln.ocr_fields["told"] is True
    n = db.query(MessageLog).count()
    bill_ocr._after(db, ln, "read")                                          # told once
    assert db.query(MessageLog).count() == n
    ravi.language = "hi"
    db.commit()
    say(media={"provider": "inline", "data": JPG + b"x", "filename": "IMG_2.jpg"})
    say("f:bill")
    say("bl:new")
    models["error"] = ai_ocr.OcrNoModel("No model")
    ln3 = db.query(ExpenseLine).order_by(ExpenseLine.id.desc()).first()
    run(db, ln3)
    out = db.query(MessageLog).filter(MessageLog.direction == "out").order_by(MessageLog.id.desc()).first()
    assert "बिल पढ़ा नहीं जा सका" in out.body and db.query(ExpenseClaim).count() == 1
