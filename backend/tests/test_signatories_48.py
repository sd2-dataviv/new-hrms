"""48 A5 / B2: the company's authorised signatory signs before a letter goes out; one reference, a date and both
signatures on the PDF; a template error stops the sending; the background check override.

    pytest tests/test_signatories_48.py -v
"""
import io
import os
from datetime import date, timedelta

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from starlette.exceptions import HTTPException as HttpError

from app.core.dependencies import get_current_user
from app.models.candidate import Candidate
from app.models.location import Location
from app.models.notification import Notification
from app.models.org import LegalEntity
from app.services import candidates as cand
from app.services import filestore, inbox, signatories
from app.services import preboarding as pre
from signing import SIG
from test_file_links_48 import _api
from test_punches import db, make_employee  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def offers_dir(monkeypatch, tmp_path):
    monkeypatch.setattr(cand, "OFFERS_DIR", str(tmp_path / "offers"))


def setup(db):
    ent = LegalEntity(name="Nimbus Labs Private Limited", country="IN", currency="INR", timezone="Asia/Kolkata",
                      payroll_pack="india", is_default=True)
    db.add(ent)
    db.flush()
    site = Location(name="Bengaluru", timezone="Asia/Kolkata", entity_id=ent.id)
    db.add(site)
    db.flush()
    hr, boss, other = (make_employee(db, n, role=r) for n, r in (("Hr", "admin"), ("Boss", "manager"), ("Other", "employee")))
    c = Candidate(name="Ravi Kumar", phone="+919876500001", location_id=site.id, designation="Engineer",
                  pay_basis="monthly", monthly_salary=50_000, joining_date=date.today() + timedelta(days=10))
    db.add(c)
    db.commit()
    return ent, hr, boss, other, c


def test_the_list(db):
    ent, hr, boss, other, c = setup(db)
    with pytest.raises(HttpError) as e:                                          # nobody yet: no letter
        signatories.pick(db, c, hr)
    assert e.value.code == "no_signatory" and "Nimbus Labs" in e.value.detail
    with pytest.raises(HTTPException) as e:
        signatories.add(db, hr, ent.id, boss.id, "Director", "")
    assert e.value.detail[0]["loc"][-1] == "authority"
    s = signatories.add(db, hr, ent.id, boss.id, "Director", "Board resolution of 1 Apr 2026")
    with pytest.raises(HTTPException) as e:
        signatories.add(db, hr, ent.id, boss.id, "Director", "Again")
    assert e.value.status_code == 409
    with pytest.raises(HTTPException) as e:                                      # the sender is not the signatory
        signatories.pick(db, c, hr)
    assert e.value.detail[0]["loc"][-1] == "signatory_id"
    assert signatories.pick(db, c, hr, s.id)["name"] == boss.name
    signatories.remove(db, hr, ent.id, s.id)
    assert signatories.listed(db, ent.id) == [] and s.removed_by == hr.id and s.removed_at


def test_only_the_signatory_signs_then_it_goes_out(db):
    ent, hr, boss, other, c = setup(db)
    s = signatories.add(db, hr, ent.id, boss.id, "Director", "Board resolution")
    o = cand.make_offer(db, c, hr, None, 7)
    for _ in range(2):                                                           # not chosen, then not signed
        with pytest.raises(HttpError) as e:
            cand.send_offer(db, o, hr, "https://hr.example")
        assert e.value.code == "not_signed"
        signatories.ask(db, o, hr, signatories.pick(db, c, hr, s.id))
        db.commit()
    assert db.query(Notification).filter_by(employee_id=boss.id, link=f"/letters/{o.id}").count() >= 1
    assert [x["kind"] for x in signatories.inbox_items(db, boss)] == ["letter_sign"]
    assert signatories.inbox_items(db, hr) == []
    for who in (hr, other):
        with pytest.raises(HTTPException) as e:
            signatories.for_person(db, who, o.id)
        assert e.value.status_code == 404
    signatories.send_back(db, o, boss, "The designation is wrong")
    assert o.terms["sign"]["status"] == "returned"
    with pytest.raises(HTTPException):                                           # chosen again first
        signatories.sign(db, o, boss, cand.drawing_bytes(SIG))
    signatories.ask(db, o, hr, signatories.pick(db, c, hr, s.id))
    signatories.sign(db, o, boss, cand.drawing_bytes(SIG))
    t = o.terms
    assert t["signatory"] == {"id": s.id, "person_id": boss.id, "name": boss.name, "designation": "Director",
                              "authority": "Board resolution"}
    raw = open(os.path.join(cand.OFFERS_DIR, t["sign"]["drawing"]), "rb").read()
    assert raw[:8] == b"HRMSENC1"                                                # the signature: encrypted on disk
    assert "Authorised Signatory" in o.html and boss.name in o.html and "data:image/png" in o.html
    cand.send_offer(db, o, hr, "https://hr.example")
    assert o.status == "sent"


def test_the_pdf_has_one_reference_both_signatures_and_dates(db, monkeypatch):
    from pypdf import PdfReader
    monkeypatch.setattr(cand, "otp_required", lambda db: False)
    ent, hr, boss, other, c = setup(db)
    s = signatories.add(db, hr, ent.id, boss.id, "Director", "Board resolution")
    o = cand.make_offer(db, c, hr, None, 7, s.id)
    signatories.sign(db, o, boss, cand.drawing_bytes(SIG))
    token = cand.send_offer(db, o, hr, "https://hr.example")["link"].rsplit("/", 1)[1]
    cand.accept(db, cand.link(db, token, "offer"), "Ravi Kumar", None, None, cand.drawing_bytes(SIG))
    pdf = PdfReader(io.BytesIO(filestore.read(os.path.join(cand.OFFERS_DIR, o.pdf_file))))
    text = " ".join(" ".join(p.extract_text().split()) for p in pdf.pages)
    ref = o.terms["ref_no"]
    assert cand.ref_of(o) == ref and text.count(ref) >= 2                        # on the letter and the audit page
    assert f"OFR/{c.id:05d}" not in text
    day = cand.site_day(db, c, o.decided_at)
    assert text.count(day) >= 2 and "Director" in text and boss.name in text
    letter_images = sum(len(p.images) for p in pdf.pages)
    assert letter_images >= 2                                                    # the company's and the candidate's


def test_a_template_error_sends_nothing(db, monkeypatch):
    from app.services import document_service
    ent, hr, boss, other, c = setup(db)
    monkeypatch.setattr(document_service, "render_html", lambda *a, **k: 1 / 0)
    with pytest.raises(HttpError) as e:
        cand.make_offer(db, c, hr, None, 7)
    assert e.value.code == "letter_template" and "Nothing was sent" in e.value.detail
    db.rollback()
    assert [o for o in c.offers if o.status == "sent"] == [] and c.status == "selected"


def test_the_routes_and_what_the_candidate_never_sees(db, monkeypatch):
    from app.routers import candidates as r_cand
    from app.routers import letters, org
    from app.routers import preboarding as r_pre
    monkeypatch.setattr(cand, "otp_required", lambda db: False)
    ent, hr, boss, other, c = setup(db)
    api = _api(db, r_cand.router, r_cand.public, letters.router, org.router, r_pre.router, r_pre.public)
    cl = TestClient(api)

    def as_(who):
        api.dependency_overrides[get_current_user] = lambda: who

    assert cl.get("/api/letters/to-sign").status_code == 401
    as_(hr)
    r = cl.post(f"/api/org/entities/{ent.id}/signatories", json={"person_id": boss.id, "designation": "Director",
                                                                 "authority": "Board resolution"})
    assert r.status_code == 201, r.text
    sid = r.json()["id"]
    assert [x["id"] for x in cl.get(f"/api/candidates/{c.id}/signatories").json()["signatories"]] == [sid]
    c.status = "preboarding"
    db.commit()
    r = cl.post(f"/api/candidates/{c.id}/appointment", json={"signatory_id": sid})
    assert r.status_code == 409 and r.json()["code"] == "bgv_first"
    r = cl.put(f"/api/candidates/{c.id}/bgv", json={"status": "in_progress", "override": "Joining is urgent"})
    assert r.status_code == 422
    r = cl.post(f"/api/candidates/{c.id}/bgv/file", files={"file": ("mail.pdf", b"%PDF-1.4 mail", "application/pdf")})
    assert r.status_code == 201 and r.json()["bgv"]["has_file"] is True
    assert cl.get(f"/api/candidates/{c.id}/bgv/file").content == b"%PDF-1.4 mail"
    r = cl.put(f"/api/candidates/{c.id}/bgv", json={"status": "in_progress", "override": "Joining is urgent",
                                                    "risk_owner_id": boss.id})
    assert r.status_code == 200 and r.json()["bgv"]["override_info"]["risk_owner"] == boss.name
    oid = cl.post(f"/api/candidates/{c.id}/appointment", json={"signatory_id": sid}).json()["id"]
    assert cl.post(f"/api/candidates/{c.id}/appointment/send").json()["code"] == "not_signed"
    assert cl.get(f"/api/letters/{oid}").status_code == 404                      # HR did not get to sign it
    as_(boss)
    seen = cl.get(f"/api/letters/{oid}").json()
    assert "Joining is urgent" in seen["override"] and boss.name in seen["html"]
    assert [x["id"] for x in cl.get("/api/letters/to-sign").json()] == [oid]
    assert cl.post(f"/api/letters/{oid}/sign", json={}).status_code == 422
    assert cl.post(f"/api/letters/{oid}/sign", json={"drawing": SIG}).status_code == 200
    as_(hr)
    r = cl.post(f"/api/candidates/{c.id}/appointment/send")
    assert r.status_code == 200, r.text
    token = cand.live_token(db, c, "preboarding")
    form = cl.get(f"/api/public/join/{token}/form").text
    letter = cl.get(f"/api/public/join/{token}/appointment").text
    for body in (form, letter):
        assert "urgent" not in body and "Board resolution" not in body and "override" not in body.lower()


def test_a_limited_hr_cannot_override_the_check(db):
    ent, hr, boss, other, c = setup(db)
    hr.hr_role = "payroll"
    db.commit()
    with pytest.raises(HTTPException) as e:
        pre.set_bgv(db, c, "in_progress", None, "Joining is urgent", hr, boss.id, "Mail")
    assert e.value.status_code == 403
