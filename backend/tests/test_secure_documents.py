"""Roadmap 28 O: files encrypted at rest (round trip, a changed byte refused, older plain files, the one-off pass,
key rotation), sealed database fields (bank account, ID numbers, pre-boarding answers: ciphertext in the table,
plain in the code, equality still works), the view-only letter (page images with a watermark, no text or PDF for
the candidate), the drawn signature, the company seal (made, uploaded, a changed PDF detected), the countersign.

    pytest tests/test_secure_documents.py -v
"""
import io
import os
from datetime import date, timedelta

import pytest
from fastapi import HTTPException
from sqlalchemy import text

import app.models.benefits  # noqa: F401
import app.models.company_seal  # noqa: F401
from app.models.candidate import Candidate
from app.models.compliance import EmployeeStatutory
from app.models.location import Location
from app.services import candidates as cand
from app.services import filestore, letter_view, pdf_seal
from signing import SIG, company_signs
from test_punches import db, make_employee  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def offers_dir(monkeypatch, tmp_path):
    monkeypatch.setattr(cand, "OFFERS_DIR", str(tmp_path / "offers"))


# ─────────────────────────────────────────────────────────────── files

def test_files_encrypted_changed_refused_plain_read_and_the_pass(tmp_path):
    p = str(tmp_path / "a" / "id.pdf")
    filestore.write(p, b"%PDF-1.4 secret")
    raw = open(p, "rb").read()
    assert raw[:8] == b"HRMSENC1" and b"secret" not in raw and filestore.read(p) == b"%PDF-1.4 secret"
    bad = bytearray(raw)
    bad[-3] ^= 0xFF
    open(p, "wb").write(bytes(bad))
    with pytest.raises(HTTPException) as e:
        filestore.read(p)
    assert e.value.status_code == 409
    plain = str(tmp_path / "a" / "old.jpg")
    open(plain, "wb").write(b"\xff\xd8old photo")
    assert filestore.read(plain) == b"\xff\xd8old photo"                       # an older plain file
    assert filestore.encrypt_existing([str(tmp_path)]) == {"encrypted": 1, "already": 1, "failed": 0}
    assert filestore.encrypt_existing([str(tmp_path)])["encrypted"] == 0         # safe to repeat
    assert open(plain, "rb").read(8) == b"HRMSENC1" and filestore.read(plain) == b"\xff\xd8old photo"
    r = filestore.send(plain, "image/jpeg", "my photo.jpg")
    assert r.body == b"\xff\xd8old photo" and "no-store" in r.headers["cache-control"]
    assert filestore.sha256_of(plain) == __import__("hashlib").sha256(b"\xff\xd8old photo").hexdigest()


def test_key_rotation(tmp_path, monkeypatch):
    from app.core.config import settings
    a, b = filestore.new_key(), filestore.new_key()
    monkeypatch.setattr(settings, "FILES_KEY", a, raising=False)
    p = str(tmp_path / "x.bin")
    filestore.write(p, b"one")
    monkeypatch.setattr(settings, "FILES_KEY", b, raising=False)
    with pytest.raises(HTTPException):                                       # without the old key: can't
        filestore.read(p)
    monkeypatch.setattr(settings, "FILES_KEY_OLD", a, raising=False)
    assert filestore.read(p) == b"one"
    q = str(tmp_path / "y.bin")
    filestore.write(q, b"two")
    monkeypatch.setattr(settings, "FILES_KEY_OLD", "", raising=False)
    assert filestore.read(q) == b"two"
    monkeypatch.setattr(settings, "FILES_KEY", "", raising=False)            # sealed before FILES_KEY was set
    r = str(tmp_path / "z.bin")
    filestore.write(r, b"three")
    monkeypatch.setattr(settings, "FILES_KEY", b, raising=False)
    assert filestore.read(r) == b"three"                                      # still readable
    assert filestore.encrypt_existing([str(tmp_path)], rotate=True)["encrypted"] >= 1
    monkeypatch.setattr(settings, "FILES_KEY_OLD", a, raising=False)
    assert filestore.read(p) == b"one" and filestore.read(r) == b"three"


def test_vault_files_are_stored_encrypted(db, tmp_path, monkeypatch):
    from app.services import vault
    monkeypatch.setattr(vault, "FILES_DIR", str(tmp_path))
    f = vault.store("passport", "p.pdf", b"%PDF-1.4 passport scan")
    on_disk = open(os.path.join(str(tmp_path), f["stored"]), "rb").read()
    assert on_disk[:8] == b"HRMSENC1" and filestore.read(vault.path(f["stored"])) == b"%PDF-1.4 passport scan"


# ─────────────────────────────────────────────────────────────── database fields

def test_sealed_fields_in_the_table_and_plain_in_the_code(db):
    from app.models.org import EmployeeIdDocument
    from app.models.payee import Payee
    from app.models.preboarding import Preboarding
    e = make_employee(db, "Ravi")
    db.add(EmployeeStatutory(employee_id=e.id, bank_account="50100012345678", bank_ifsc="HDFC0000123", iban=None))
    db.add(EmployeeIdDocument(employee_id=e.id, kind="national_id", number="1234 5678 9012"))
    p1 = Payee(name="A", bank_account="77700011122")
    p2 = Payee(name="B", bank_account="77700011122")
    db.add_all([p1, p2])
    site = Location(name="Pune", timezone="Asia/Kolkata")
    db.add(site)
    db.flush()
    c = Candidate(name="C", phone="+919800000009", designation="x", joining_date=date.today(), location_id=site.id)
    db.add(c)
    db.flush()
    db.add(Preboarding(candidate_id=c.id, sections={}, data={"bank": {"account": "999988887777"}}))
    db.commit()
    raw = db.execute(text("SELECT bank_account FROM employee_statutory")).scalar()
    assert raw.startswith("enc1:") and "50100012345678" not in raw
    assert db.execute(text("SELECT number FROM employee_id_documents")).scalar().startswith("enc1:")
    pre = db.execute(text("SELECT data FROM preboardings")).scalar()
    assert "999988887777" not in str(pre) and "_enc" in str(pre)
    db.expire_all()
    assert db.query(EmployeeStatutory).filter_by(employee_id=e.id).one().bank_account == "50100012345678"
    assert db.query(Preboarding).one().data == {"bank": {"account": "999988887777"}}
    assert db.query(Payee).filter(Payee.bank_account == "77700011122").count() == 2   # equality still works
    from app.core.fieldcrypt import open_str
    assert open_str("plain-old-value") == "plain-old-value"                         # older plain values read


# ─────────────────────────────────────────────────────────────── the letter, the signature, the seal

def offer(db):
    hr = make_employee(db, "Hr", role="admin")
    site = Location(name="Pune", timezone="Asia/Kolkata")
    db.add(site)
    db.commit()
    c = Candidate(name="Ravi Kumar", phone="+919876500001", location_id=site.id, designation="Welder",
                  pay_basis="daily", pay_rate=650, joining_date=date.today() + timedelta(days=10))
    db.add(c)
    db.commit()
    o = cand.make_offer(db, c, hr, "Bring your ID", 7)
    company_signs(db, o, hr)
    out = cand.send_offer(db, o, hr, "https://hr.example")
    return hr, c, o, out["link"].rsplit("/", 1)[1]


def test_view_only_pages_carry_the_watermark(db):
    hr, c, o, token = offer(db)
    n = letter_view.page_count(o.html)
    assert n >= 1
    png = letter_view.page_png(o.html, 0, cand.view_mark(c))
    from PIL import Image
    marked = Image.open(io.BytesIO(png)).convert("RGB")
    base = letter_view._pages(o.html)[0]
    diff = sum(1 for a, b in zip(marked.getdata(), base.getdata()) if a != b)
    assert png[1:4] == b"PNG" and diff > 5000                                  # the watermark is drawn on it
    with pytest.raises(HTTPException):
        letter_view.page_png(o.html, n, "x")
    assert "+91" in cand.view_mark(c) and "0001" in cand.view_mark(c) and "Ravi Kumar" in cand.view_mark(c)


def test_public_letter_has_no_text_and_pages_are_not_kept(db, monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.core.database import get_db
    from app.routers import candidates as routes
    monkeypatch.setattr(cand, "otp_required", lambda db: False)
    hr, c, o, token = offer(db)
    api = FastAPI()
    api.include_router(routes.public, prefix="/api")
    api.dependency_overrides[get_db] = lambda: db
    cl = TestClient(api)
    letter = cl.get(f"/api/public/offer/{token}/letter").json()
    assert "html" not in letter and letter["pages"] >= 1
    page = cl.get(f"/api/public/offer/{token}/letter/pages/0")
    assert page.status_code == 200 and page.headers["content-type"] == "image/png"
    assert "no-store" in page.headers["cache-control"]
    assert cl.post(f"/api/public/offer/{token}/accept", json={"full_name": "Ravi Kumar"}).status_code == 422  # no drawing
    r = cl.post(f"/api/public/offer/{token}/accept", json={"full_name": "Ravi Kumar", "drawing": SIG})
    assert r.status_code == 200, r.text
    assert not [p for p in api.routes if "pdf" in getattr(p, "path", "")]       # no PDF for the candidate


def test_drawing_checks():
    assert cand.drawing_bytes(SIG)[1:4] == b"PNG"
    import base64

    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGBA", (300, 100), (255, 255, 255, 0)).save(buf, "PNG")
    with pytest.raises(HTTPException) as e:
        cand.drawing_bytes("data:image/png;base64," + base64.b64encode(buf.getvalue()).decode())
    assert "empty" in e.value.detail[0]["msg"]
    with pytest.raises(HTTPException):
        cand.drawing_bytes("data:image/png;base64," + base64.b64encode(b"GIF89a....").decode())


def test_signed_pdf_is_sealed_and_a_change_shows(db):
    hr, c, o, token = offer(db)
    l = cand.link(db, token, "offer")
    cand.accept(db, l, "Ravi Kumar", "1.2.3.4", "Mozilla", cand.drawing_bytes(SIG))
    assert o.signature["sealed"] is True and o.signature["drawing_file"]
    pdf = filestore.read(os.path.join(cand.OFFERS_DIR, o.pdf_file))
    r = pdf_seal.check(db, pdf)
    assert r["ours"] and r["sealed"] and r["intact"] is True and "Offer for Ravi Kumar" in r["what"]
    bad = bytearray(pdf)
    i = pdf.find(b"/Contents") + 300
    bad[i] = (bad[i] + 1) % 256
    r2 = pdf_seal.check(db, bytes(bad))
    assert r2["ours"] is False and (r2["intact"] is False or r2.get("error"))
    assert pdf_seal.seal_for(db, None).source == "generated"


def test_uploaded_seal_and_the_countersign(db, monkeypatch):
    import datetime as dt

    from cryptography import x509
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.hazmat.primitives.serialization import BestAvailableEncryption, pkcs12
    from cryptography.x509.oid import NameOID

    from app.services import preboarding
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "ABC Industries (DSC)")])
    now = dt.datetime.now(dt.timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
            .serial_number(7).not_valid_before(now - dt.timedelta(days=1)).not_valid_after(now + dt.timedelta(days=365))
            .sign(key, hashes.SHA256()))
    pfx = pkcs12.serialize_key_and_certificates(b"dsc", key, cert, None, BestAvailableEncryption(b"pw"))
    with pytest.raises(HTTPException):
        pdf_seal.upload(db, None, None, pfx, "wrong")
    s = pdf_seal.upload(db, None, None, pfx, "pw")
    assert s.source == "uploaded" and "ABC Industries" in s.subject and pdf_seal.seal_for(db, None).id == s.id
    hr, c, o, token = offer(db)
    o.kind = "appointment"
    o.terms = {k: v for k, v in o.terms.items() if k not in ("signatory", "sign")}      # a letter from before 48 A5
    db.commit()
    preboarding_link = cand.link(db, token, "offer")
    monkeypatch.setattr(preboarding, "appointment", lambda cc: o)            # the letter to sign
    preboarding.sign_appointment(db, preboarding_link, "Ravi Kumar", None, None, cand.drawing_bytes(SIG))
    first = o.pdf_sha256
    monkeypatch.setattr(preboarding, "check_ready", lambda db_, cc: None)
    preboarding.countersign(db, c, hr, cand.drawing_bytes(SIG))
    assert o.signature["candidate_pdf_sha256"] == first and o.pdf_sha256 != first
    r = pdf_seal.check(db, filestore.read(os.path.join(cand.OFFERS_DIR, o.pdf_file)))
    assert r["ours"] and r["intact"] and any("ABC Industries" in (x["signer"] or "") for x in r["seals"])


def test_check_pdf_route_runs_the_seal_check(db):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.core.database import get_db
    from app.core.dependencies import get_current_user
    from app.routers import candidates as routes
    hr, c, o, token = offer(db)
    l = cand.link(db, token, "offer")
    cand.accept(db, l, "Ravi Kumar", None, None, cand.drawing_bytes(SIG))
    pdf = filestore.read(os.path.join(cand.OFFERS_DIR, o.pdf_file))
    api = FastAPI()
    api.include_router(routes.router, prefix="/api")
    api.dependency_overrides[get_db] = lambda: db
    api.dependency_overrides[get_current_user] = lambda: hr
    r = TestClient(api).post("/api/hiring/check-pdf", files={"file": ("s.pdf", pdf, "application/pdf")}).json()
    assert r["ours"] and r["sealed"] and r["intact"] is True and "error" not in r            # inside an async route
