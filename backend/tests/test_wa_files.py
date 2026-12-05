"""Roadmap 32: photos and files on WhatsApp: the media of Meta's and Twilio's messages, the download (size, type,
the provider's credentials), an employee's ID into the vault, a bill on a draft claim, a file to HR, a resume to Meera,
and HR's test chat with a file.

    pytest tests/test_wa_files.py -v
"""
import io
from datetime import date

import httpx
import pytest

from app.models.expense import ExpenseClaim, ExpenseLine
from app.models.helpdesk import HelpMessage, HelpTicket
from app.models.messaging import MessageLog, WaSession
from app.models.org import EmployeeIdDocument
from app.services import expenses, helpdesk, messaging, vault, wa_media
from app.services import wa_selfservice as svc
from test_punches import db, make_employee  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit
PHONE = "+919876543210"
JPG = b"\xff\xd8\xff\xe0" + b"\x00" * 200
PDF = b"%PDF-1.4 a bill"


@pytest.fixture
def ravi(db, tmp_path, monkeypatch):
    for mod, sub in ((wa_media, "INBOX"), (vault, "FILES_DIR"), (expenses, "FILES_DIR"), (helpdesk, "FILES_DIR")):
        monkeypatch.setattr(mod, sub, str(tmp_path / f"{mod.__name__.rsplit('.', 1)[-1]}"))
    e = make_employee(db, "Ravi Kumar")
    e.phone, e.whatsapp_opt_in = "98765 43210", True
    svc.save_settings(db, {"enabled": True})
    db.commit()
    return e


def inline(data=JPG, name="IMG_1.jpg"):
    return {"provider": "inline", "data": data, "filename": name}


def say(db, text=None, option=None, media=None):
    return svc.handle(db, PHONE, text, option, None, provider="test", media=media)


def ids(reply):
    return [o[0] for o in reply["options"]]


def inbox():
    import os
    return os.listdir(wa_media.INBOX) if os.path.isdir(wa_media.INBOX) else []


def mock(monkeypatch, handler):
    monkeypatch.setattr(wa_media, "httpx", httpx.Client(transport=httpx.MockTransport(handler)))


def test_media_of_messages_and_the_type_from_the_bytes():
    assert wa_media.from_meta({"type": "image", "image": {"id": "M1", "caption": "my visa"}}) == \
        {"provider": "meta", "id": "M1", "filename": None, "caption": "my visa"}
    assert wa_media.from_meta({"type": "document", "document": {"id": "M2", "filename": "cv.pdf"}})["filename"] == "cv.pdf"
    assert wa_media.from_meta({"type": "audio", "audio": {"id": "M3"}}) == {"unsupported": "audio"}
    assert wa_media.from_meta({"type": "text", "text": {"body": "hi"}}) is None
    assert wa_media.from_twilio({"NumMedia": "0", "Body": "hi"}) is None
    tw = wa_media.from_twilio({"NumMedia": "1", "MediaUrl0": "https://api.twilio.com/x", "MediaContentType0": "image/jpeg",
                               "Body": "bill"})
    assert tw["provider"] == "twilio" and tw["caption"] == "bill"
    assert wa_media.from_twilio({"NumMedia": "1", "MediaContentType0": "audio/ogg"}) == {"unsupported": "audio"}
    assert [wa_media.sniff(b) for b in (PDF, JPG, b"\x89PNG\r\n\x1a\nxx", b"RIFF\x00\x00\x00\x00WEBPVP8",
                                        b"PK\x03\x04....word/document.xml", b"MZ\x90\x00", b"PK\x03\x04 xl/")] == \
        ["pdf", "jpg", "png", "webp", "docx", None, None]
    msgs, _ = svc.parse_meta({"entry": [{"changes": [{"value": {"messages": [
        {"from": "919876543210", "id": "wamid.P", "type": "image", "image": {"id": "M1", "caption": "visa"}}]}}]}]})
    assert msgs[0]["text"] == "visa" and msgs[0]["media"]["id"] == "M1"


def test_download_from_meta_and_twilio_with_their_credentials(db, ravi, monkeypatch):
    messaging.save_settings(db, {"twilio": {"account_sid": "AC1"}}, meta_token="mtok", twilio_token="ttok")
    seen = []

    def handler(req):
        seen.append((str(req.url), req.headers.get("authorization")))
        if req.url.path.endswith("/M1"):
            return httpx.Response(200, json={"url": "https://lookaside.example/f/1", "file_size": len(JPG)})
        if req.url.path.endswith("/BIG"):
            return httpx.Response(200, json={"url": "https://lookaside.example/f/2", "file_size": 11 * 1024 * 1024})
        if req.url.host == "lookaside.example" or req.url.host == "api.twilio.com":
            return httpx.Response(200, content=JPG)
        return httpx.Response(404)
    mock(monkeypatch, handler)
    got = wa_media.fetch(db, {"provider": "meta", "id": "M1", "filename": None})
    assert got.ext == "jpg" and got.name == "photo.jpg" and got.data == JPG
    assert seen[0][1] == "Bearer mtok" and seen[1] == ("https://lookaside.example/f/1", "Bearer mtok")
    with pytest.raises(wa_media.MediaError) as e:
        wa_media.fetch(db, {"provider": "meta", "id": "BIG"})
    assert e.value.key == "file_big"
    got = wa_media.fetch(db, {"provider": "twilio", "url": "https://api.twilio.com/2010-04-01/Accounts/AC1/Media/ME1"})
    assert got.ext == "jpg" and seen[-1][1].startswith("Basic ")
    for bad in ({"provider": "twilio", "url": "https://evil.example/x"}, {"provider": "meta", "id": "NOPE"},
                {"provider": "other"}):
        with pytest.raises(wa_media.MediaError) as e:
            wa_media.fetch(db, bad)
        assert e.value.key == "file_failed"
    assert not any("evil" in u for u, _ in seen)
    mock(monkeypatch, lambda req: (_ for _ in ()).throw(httpx.ConnectError("down")))
    with pytest.raises(wa_media.MediaError):
        wa_media.fetch(db, {"provider": "meta", "id": "M1"})
    for data, key in ((b"MZ\x90", "file_kind"), (b"", "file_failed"), (JPG + b"\x00" * wa_media.MAX_BYTES, "file_big")):
        with pytest.raises(wa_media.MediaError) as e:
            wa_media.fetch(db, inline(data))
        assert e.value.key == key


def test_id_document_into_the_vault_with_number_and_expiry(db, ravi):
    q = say(db, "my passport", media=inline())[0]
    assert "Got your photo" in q["text"] and ids(q) == ["f:doc", "f:bill", "f:hr", "f:cancel"]
    assert len(inbox()) == 1
    log = db.query(MessageLog).filter_by(direction="in").order_by(MessageLog.id.desc()).first()
    assert log.body == "[file] my passport"
    kinds = say(db, option="f:doc")[0]
    assert ids(kinds)[:2] == ["dk:national_id", "dk:passport"] and len(ids(kinds)) == 10
    assert all(len(o[1]) <= 24 for o in kinds["options"])
    assert "Skip" in str(say(db, "2")[0])                              # numbered reply: passport
    assert "expiry" in say(db, "P 123 4567")[0]["text"]
    assert "couldn't read" in say(db, "next year")[0]["text"]
    out = say(db, "15-03-2030")[0]["text"]
    assert "Saved" in out and "Passport" in out
    d = db.query(EmployeeIdDocument).filter_by(employee_id=ravi.id).one()
    assert d.kind == "passport" and d.number == "P 123 4567" and d.expiry_date == date(2030, 3, 15)
    assert inbox() == []
    say(db, media=inline(PDF, "aadhaar.pdf"))
    say(db, option="f:doc")
    say(db, option="dk:national_id")
    assert "Saved" in say(db, option="dn:skip")[0]["text"]             # no expiry asked for a national ID
    assert db.query(EmployeeIdDocument).filter_by(kind="national_id").one().file_name.endswith(".pdf")
    assert svc.parse_day("١٥-٠٣-٢٠٣٠") == date(2030, 3, 15) and svc.parse_day("१५/०३/२०३०") == date(2030, 3, 15)
    assert svc.parse_day("15 Mar 2030") == date(2030, 3, 15) and svc.parse_day("soon") is None


def test_bill_on_a_draft_claim_line(db, ravi, monkeypatch):
    from app.services import bill_ocr
    queued = []
    monkeypatch.setattr(bill_ocr, "queue", lambda db, line_id: queued.append(line_id))
    say(db, media=inline())
    assert "Reading the bill" in say(db, option="f:bill")[0]["text"] and inbox() == []   # 34 A: no line: a new bill
    scanned = db.query(ExpenseLine).one()
    assert scanned.ocr_status == "pending" and queued == [scanned.id] and scanned.receipt_stored
    other = make_employee(db, "Other")
    mine = ExpenseClaim(employee_id=ravi.id, title="Site visit", status="draft")
    theirs = ExpenseClaim(employee_id=other.id, title="Theirs", status="draft")
    sent = ExpenseClaim(employee_id=ravi.id, title="Sent", status="submitted")
    db.add_all([mine, theirs, sent])
    db.flush()
    line = lambda c, cat="travel": ExpenseLine(claim_id=c.id, date=date(2026, 11, 20), category=cat,  # noqa: E731
                                               description="Bus to site", amount=240, base_amount=240)
    a, b, c = line(mine), line(theirs), line(sent)
    db.add_all([a, b, c, line(mine, "mileage")])
    db.commit()
    say(db, media=inline())
    pick = say(db, option="f:bill")[0]
    assert ids(pick) == ["bl:new", f"bl:{a.id}"] and "INR 240.00" in pick["options"][1][2]
    assert "Attached" in say(db, option=f"bl:{a.id}")[0]["text"]
    db.refresh(a)
    assert a.receipt_stored and inbox() == []
    say(db, media=inline())
    say(db, option="f:bill")
    svc.handle(db, PHONE, None, f"bl:{b.id}", None, provider="test")   # someone else's line: refused
    db.refresh(b)
    assert b.receipt_stored is None


def test_file_to_hr_new_ticket_then_on_the_open_one_and_cancel(db, ravi):
    say(db, media=inline(PDF, "salary.pdf"))
    assert "one message" in say(db, option="f:hr")[0]["text"]
    assert "#" in say(db, "My salary slip shows the wrong PF")[0]["text"]
    t = db.query(HelpTicket).one()
    first = db.query(HelpMessage).filter_by(ticket_id=t.id).order_by(HelpMessage.id).first()
    assert t.employee_id == ravi.id and first.files and first.files[0]["name"] == "salary.pdf"
    say(db, "see this", media=inline())
    assert f"#{t.id}" in say(db, option="f:hr")[0]["text"]
    last = db.query(HelpMessage).filter_by(ticket_id=t.id).order_by(HelpMessage.id.desc()).first()
    assert last.body == "see this" and last.files[0]["name"] == "IMG_1.jpg"
    t.status = "resolved"
    db.commit()
    say(db, "talk to hr")
    out = say(db, media=inline())[0]["text"]                           # a photo while writing to HR: in the ticket
    assert "#" in out and db.query(HelpTicket).count() == 2
    say(db, media=inline())
    assert "not kept" in say(db, option="f:cancel")[0]["text"] and inbox() == []
    s = db.query(WaSession).filter_by(phone=PHONE).one()
    assert s.step is None


def test_errors_feature_off_languages_and_unknown_numbers(db, ravi, monkeypatch):
    assert "PDF" in say(db, media={"unsupported": "audio"})[0]["text"]
    assert "10 MB" in say(db, media=inline(JPG + b"\x00" * wa_media.MAX_BYTES))[0]["text"]
    ravi.language = "hi"
    db.commit()
    q = say(db, media=inline())[0]
    assert "फ़ोटो" in q["text"] and q["options"][0][1] == "मेरा ID / दस्तावेज़"
    ravi.language = "ar"
    db.commit()
    assert "الصورة" in say(db, media=inline())[0]["text"]
    ravi.language = "en"
    svc.save_settings(db, {"features": {"files": False}})
    assert "can't be received" in say(db, media=inline())[0]["text"]
    assert all(o[0] != "m:files" for o in say(db, "menu")[0]["options"])
    calls = []
    monkeypatch.setattr(wa_media, "fetch", lambda *a, **k: calls.append(a))
    out = svc.handle(db, "+919000000009", None, None, None, provider="test",
                     media={"provider": "meta", "id": "M1"})
    assert calls == [] and out and out[0]["kind"] == "text"            # a stranger's file is never downloaded


def test_old_held_files_are_cleaned(db, ravi):
    import os
    import time
    say(db, media=inline())
    f = os.path.join(wa_media.INBOX, inbox()[0])
    os.utime(f, (time.time() - 25 * 3600,) * 2)
    svc.blank_old(db)
    assert inbox() == []


def test_hr_test_chat_with_a_file(db, ravi):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.core.database import get_db
    from app.core.dependencies import get_current_user
    from app.routers import wa_selfservice as router_mod
    hr = make_employee(db, "Hr", role="admin")
    api = FastAPI()
    api.include_router(router_mod.router, prefix="/api")
    api.dependency_overrides[get_db] = lambda: db
    api.dependency_overrides[get_current_user] = lambda: hr
    c = TestClient(api)
    r = c.post("/api/messaging/self-service/test-file", data={"employee_id": str(ravi.id), "text": "bill"},
               files={"file": ("bill.pdf", io.BytesIO(PDF), "application/pdf")})
    assert r.status_code == 200
    out = r.json()
    assert "Got your document" in out[0]["text"] and [o["id"] for o in out[0]["options"]][0] == "f:doc"
    assert c.post("/api/messaging/self-service/test-file", data={"employee_id": "999999"},
                  files={"file": ("x.pdf", io.BytesIO(PDF), "application/pdf")}).status_code == 404
