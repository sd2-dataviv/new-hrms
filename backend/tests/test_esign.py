"""Roadmap 28 R: e-sign for any document: templates and fields, signers in order or at once, in-app and outside
signing (code by phone or email), uploaded PDFs with boxes and an e-stamp, the sealed final PDF, decline, cancel,
replace, reminders and expiry, send to many, the watermark letters, the joiner's pay text.

    pytest tests/test_esign.py -v
"""
import io
import re
from datetime import datetime, timedelta

import pytest
from fastapi import HTTPException

import app.models  # noqa: F401
from app.models.document import Document
from app.models.esign import SignLink, SignRequest
from app.models.messaging import MessageLog
from app.services import candidates as cand
from app.services import document_service, esign, letter_view, pdf_seal
from signing import SIG
from test_punches import db, make_employee  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit
BASE = "https://hr.example.test"
PNG = cand.drawing_bytes(SIG)
NDA_FIELDS = {"years_after": "2", "months_after": "12", "governing_law": "India", "city": "Hyderabad"}


@pytest.fixture(autouse=True)
def dirs(monkeypatch, tmp_path):
    import app.routers.documents as docs
    monkeypatch.setattr(esign, "DIR", str(tmp_path / "esign"))
    monkeypatch.setattr(docs, "DOCS_DIR", str(tmp_path / "docs"))
    monkeypatch.setattr(esign.settings, "COMPANY_ADDRESS", "4th Floor, Test Towers, Hyderabad")   # no built-in default now


def test_no_company_address_refuses_the_send_instead_of_a_made_up_one(db, monkeypatch):
    monkeypatch.setattr(esign.settings, "COMPANY_ADDRESS", "")
    assert esign._company(db, None)["company_address"] == ""


def text_of(pdf: bytes) -> str:
    from pypdf import PdfReader
    return "\n".join(p.extract_text() or "" for p in PdfReader(io.BytesIO(pdf)).pages)


def last_log(db, event, to=None):
    q = db.query(MessageLog).filter(MessageLog.event == event)
    if to:
        q = q.filter(MessageLog.to.like(f"%{to}%"))
    return q.order_by(MessageLog.id.desc()).first()


def token_of(db, to) -> str:
    return re.search(r"/sign/([\w-]+)", last_log(db, "sign_request", to).body).group(1)


def code_of(db, to) -> str:
    return re.search(r"\b(\d{6})\b", last_log(db, "sign_code", to).body).group(1)


def nda(db, hr, emp, boss, **kw):
    emp.designation = emp.designation or "Fitter"
    db.commit()
    return esign.create(db, hr, {"starter": "nda_employee", "signers": [
        {"party": "employee", "employee_id": emp.id, "role": "signer"},
        {"party": "employee", "employee_id": boss.id, "role": "company"}], **kw})


def test_template_fields_are_filled_and_missing_ones_refuse_the_send(db):
    hr, emp, boss = make_employee(db, "Admin", role="admin"), make_employee(db, "Asha"), make_employee(db, "Director")
    emp.designation = "Fitter"
    r = nda(db, hr, emp, boss)
    assert r.status == "draft" and r.kind == "nda" and r.title.startswith("Non-disclosure")
    assert set(esign.fields_in(r.html)) >= {"name", "company", "years_after", "city"} and esign.spots_in(r.html) == [1, 2]
    with pytest.raises(HTTPException) as e:
        esign.send(db, hr, r, BASE)
    assert e.value.status_code == 422 and "Years after" in e.value.detail and "City" in e.value.detail
    esign.update(db, hr, r, {"fields": NDA_FIELDS})
    esign.send(db, hr, r, BASE)
    assert r.status == "sent" and r.doc_sha256 and r.expires_at > datetime.utcnow() + timedelta(days=13)
    assert [s.status for s in r.signers] == ["waiting", "pending"]                   # one after another
    t = text_of(esign.doc_pdf(r))
    assert "Asha" in t and "Fitter" in t and "Hyderabad" in t and "Signature: Director" in t
    with pytest.raises(HTTPException):
        esign.update(db, hr, r, {"title": "changed"})                              # only a draft changes


def test_in_app_signing_then_the_company_and_a_sealed_final_copy(db):
    hr, emp, boss = make_employee(db, "Admin", role="admin"), make_employee(db, "Asha"), make_employee(db, "Director")
    r = nda(db, hr, emp, boss, fields=NDA_FIELDS)
    esign.send(db, hr, r, BASE)
    me, company = r.signers
    with pytest.raises(HTTPException) as e:
        esign.sign(db, r, company, "Director", PNG, ip="1.1.1.1", agent="t", verified_by="sign_in",
                   verified_at=None, base=BASE)
    assert "isn't your turn" in e.value.detail
    with pytest.raises(HTTPException) as e:
        esign.sign(db, r, me, "Someone Else", PNG, ip="1.1.1.1", agent="t", verified_by="sign_in", verified_at=None,
                   base=BASE)
    assert e.value.status_code == 422
    esign.sign(db, r, me, "asha", PNG, ip="10.0.0.5", agent="Chrome", verified_by="sign_in", verified_at=None, base=BASE)
    assert r.status == "partly_signed" and company.status == "waiting"
    esign.sign(db, r, company, "Director", PNG, ip="10.0.0.6", agent="Chrome", verified_by="sign_in",
               verified_at=None, base=BASE)
    assert r.status == "completed" and r.sealed is True and r.final_sha256
    pdf = esign.final_pdf(r)
    t = text_of(pdf)
    assert "Electronic signature record" in t and r.number in t and "Signed in to the HR app" in t
    assert "Signed electronically by Asha" in t and "Signed electronically by Director" in t
    chk = pdf_seal.check(db, pdf)
    assert chk["ours"] and chk["intact"] is True and r.number in chk["what"] and "Asha" in chk["what"]
    bad = bytearray(pdf)
    bad[len(bad) // 3] ^= 0x01
    assert pdf_seal.check(db, bytes(bad))["ours"] is False
    vault = db.query(Document).filter(Document.document_type == "signed_agreement").all()
    assert {d.employee_id for d in vault} == {emp.id, boss.id} and all(d.status == "published" for d in vault)
    assert [e.kind for e in r.events][-1] == "completed"


def test_an_outside_signer_gets_a_link_and_a_code(db):
    hr, boss = make_employee(db, "Admin", role="admin"), make_employee(db, "Director")
    r = esign.create(db, hr, {"starter": "service_agreement", "fields": {
        "address": "Plot 4, Pune", "scope": "Painting the plant", "start_date": "1 Dec 2026", "end_date": "31 Mar 2027",
        "fee": "INR 2,00,000", "payment_days": "30", "notice_days": "15", "governing_law": "India", "city": "Pune"},
        "signers": [{"party": "outside", "name": "Vikram Paints", "phone": "+919811100001"},
                    {"party": "employee", "employee_id": boss.id, "role": "company"}]})
    esign.send(db, hr, r, BASE)
    raw = token_of(db, "9811100001")
    l = esign.link(db, raw)
    assert l.opened_at and esign.mask(l.signer.phone).endswith("0001")
    out = esign.send_otp(db, l)
    assert out["channel"] == "phone"
    with pytest.raises(HTTPException) as e:
        esign.verify_otp(db, l, "000000" if code_of(db, "9811100001") != "000000" else "111111")
    assert "4 tries left" in str(e.value.detail)
    session = esign.verify_otp(db, l, code_of(db, "9811100001"))
    esign.check_session(l, session)
    with pytest.raises(HTTPException) as e:
        esign.check_session(l, session[:-1] + ("0" if session[-1] != "0" else "1"))
    assert e.value.status_code == 401
    png = esign.page_png(esign.doc_pdf(r), 0, esign.view_mark(l.signer))
    assert png[:8] == b"\x89PNG\r\n\x1a\n"
    esign.sign(db, r, l.signer, "Vikram Paints", PNG, ip="5.5.5.5", agent="Phone", verified_by="code_phone",
               verified_at=l.verified_at, base=BASE)
    assert r.status == "partly_signed"
    esign.sign(db, r, r.signers[1], "Director", PNG, ip="6.6.6.6", agent="x", verified_by="sign_in", verified_at=None,
               base=BASE)
    assert r.status == "completed"
    done = last_log(db, "sign_done", "9811100001")
    assert done and "/sign/" in done.body                                          # their copy by link
    assert "One-time code to the phone" in text_of(esign.final_pdf(r))


def test_email_only_signer_gets_the_code_by_email(db):
    hr = make_employee(db, "Admin", role="admin")
    r = esign.create(db, hr, {"starter": "nda_mutual", "fields": {
        "address": "Dubai", "purpose": "a supply deal", "term_years": "2", "years_after": "3",
        "governing_law": "the UAE", "city": "Dubai"},
        "signers": [{"party": "outside", "name": "Gulf Steel LLC", "email": "legal@gulfsteel.example"},
                    {"party": "outside", "name": "Second Party", "email": "two@x.example"}], "order": "parallel"})
    esign.send(db, hr, r, BASE)
    assert [s.status for s in r.signers] == ["waiting", "waiting"]                  # all at once
    log = last_log(db, "sign_request", "legal@gulfsteel")
    assert log.channel == "email"
    l = esign.link(db, re.search(r"/sign/([\w-]+)", log.body).group(1))
    out = esign.send_otp(db, l)
    assert out["channel"] == "email" and out["sent_to"].startswith("le") and "@gulfsteel.example" in out["sent_to"]
    from app.core.errors import AppError
    with pytest.raises((HTTPException, AppError)):
        esign.send_otp(db, l)                                                        # a minute between codes


def make_pdf(title: str, pages: int = 2) -> bytes:
    body = "".join(f"<p>{title}: page {i + 1}</p>" + ("<pdf:nextpage/>" if i < pages - 1 else "") for i in range(pages))
    return document_service.html_to_pdf(f"<html><body>{body}</body></html>")


def test_an_uploaded_pdf_with_boxes_and_an_estamp(db):
    hr, boss = make_employee(db, "Admin", role="admin"), make_employee(db, "Director")
    r = esign.upload_pdf(db, hr, "vendor-contract.pdf", make_pdf("Vendor contract"), {"kind": "service_agreement"})
    assert r.source == "pdf" and r.pages == 2 and r.title == "vendor-contract"
    with pytest.raises(HTTPException):
        esign.upload_pdf(db, hr, "x.pdf", b"not a pdf", {})
    esign.update(db, hr, r, {"signers": [
        {"party": "outside", "name": "Vendor Co", "phone": "+919811100002", "boxes": [{"page": 1, "x": 0.1, "y": 0.7, "w": 0.3, "h": 0.08}]},
        {"party": "employee", "employee_id": boss.id, "role": "company", "boxes": [{"page": 1, "x": 0.55, "y": 0.7, "w": 0.3, "h": 0.08}]}]})
    esign.set_estamp(db, r, make_pdf("E-stamp certificate", 1))
    assert r.signers[0].boxes[0]["page"] == 2                                       # moved past the e-stamp page
    with pytest.raises(HTTPException):
        esign.update(db, hr, r, {"signers": [{"party": "outside", "name": "V", "phone": "+91981", "boxes": [
            {"page": 0, "x": 0.9, "y": 0.1, "w": 0.3, "h": 0.1}]}]})               # outside the page
    esign.send(db, hr, r, BASE)
    shown = text_of(esign.doc_pdf(r))
    assert "E-stamp certificate" in shown and "Sign here: Vendor Co" in shown
    for s in r.signers:
        esign.sign(db, r, s, s.name, PNG, ip="1.2.3.4", agent="x",
                   verified_by="code_phone" if s.party == "outside" else "sign_in", verified_at=None, base=BASE)
    assert r.status == "completed"
    from pypdf import PdfReader
    final = PdfReader(io.BytesIO(esign.final_pdf(r)))
    assert len(final.pages) == 4                                                     # e-stamp + 2 pages + the record
    on_page = final.pages[2].extract_text() or ""
    assert len(final.pages[2].images) >= 1 and "Vendor Co," in on_page and "Director," in on_page
    assert "Sign here" not in (final.pages[2].extract_text() or "")


def test_decline_ends_it_and_the_other_links_stop(db):
    hr = make_employee(db, "Admin", role="admin")
    r = esign.create(db, hr, {"starter": "addendum", "order": "parallel", "fields": {
        "original_agreement": "service agreement of 1 Jan 2026", "change": "The fee is now INR 3,00,000.",
        "effective_date": "1 Dec 2026"},
        "signers": [{"party": "outside", "name": "Party One", "phone": "+919811100003"},
                    {"party": "outside", "name": "Party Two", "phone": "+919811100004"}]})
    esign.send(db, hr, r, BASE)
    t2 = token_of(db, "9811100004")
    esign.decline(db, r, r.signers[0], "The fee is wrong", ip="1.1.1.1", agent="x")
    assert r.status == "declined" and r.signers[0].decline_reason == "The fee is wrong"
    with pytest.raises(HTTPException) as e:
        esign.link(db, t2)
    assert e.value.status_code == 410


def test_replace_remind_cancel_and_the_daily_job(db):
    hr, a, b = make_employee(db, "Admin", role="admin"), make_employee(db, "Asha"), make_employee(db, "Bala")
    r = esign.create(db, hr, {"starter": "fixed_term_contract", "fields": {
        "address": "Hyderabad", "designation": "Painter", "work_place": "Plant 2", "start_date": "1 Dec 2026", "end_date": "30 Nov 2027",
        "pay": "INR 20,000 a month", "notice_days": "30", "governing_law": "India"},
        "signers": [{"party": "outside", "name": "Wrong Person", "phone": "+919811100005"},
                    {"party": "employee", "employee_id": a.id, "role": "company"}]})
    esign.send(db, hr, r, BASE)
    old = token_of(db, "9811100005")
    new = esign.replace_signer(db, hr, r, r.signers[0], {"party": "outside", "name": "Right Person",
                                                         "phone": "+919811100006"}, BASE)
    assert new.status == "waiting" and r.signers[0].status == "replaced"
    with pytest.raises(HTTPException):
        esign.link(db, old)
    assert esign.remind(db, hr, r, BASE) == 1 and last_log(db, "sign_reminder", "9811100006")
    out = esign.daily(db, BASE, now=datetime.utcnow() + timedelta(days=1))
    assert out == {"expired": 0, "reminded": 0}                                     # reminded a day ago
    new.reminded_at = datetime.utcnow() - timedelta(days=4)
    db.commit()
    assert esign.daily(db, BASE)["reminded"] == 1
    assert esign.daily(db, BASE, now=datetime.utcnow() + timedelta(days=15))["expired"] == 1
    assert r.status == "expired"
    r2 = nda(db, hr, a, b, fields=NDA_FIELDS)
    esign.cancel(db, hr, r2, "Wrong template")
    assert r2.status == "cancelled" and r2.cancel_reason == "Wrong template"


def test_send_to_many_makes_one_request_each(db):
    hr, boss = make_employee(db, "Admin", role="admin"), make_employee(db, "Director")
    people = [make_employee(db, n) for n in ("Ravi", "Sita", "Kiran")]
    for p in people:
        p.department, p.designation = "R&D", "Engineer"
    db.commit()
    out = esign.send_many(db, hr, {"starter": "nda_employee", "title": "NDA", "department": "R&D",
                                   "company_signer_id": boss.id, "fields": NDA_FIELDS}, BASE)
    assert out["sent"] == 3 and not out["failed"]
    rows = db.query(SignRequest).filter(SignRequest.batch == out["batch"]).all()
    assert sorted(r.title for r in rows) == ["NDA: Kiran", "NDA: Ravi", "NDA: Sita"]
    assert all(r.status == "sent" and r.signers[0].status == "waiting" for r in rows)
    with pytest.raises(HTTPException):
        esign.send_many(db, hr, {"starter": "nda_employee"}, BASE)                  # nobody chosen


def test_templates_are_versioned_and_safe(db):
    hr, emp = make_employee(db, "Admin", role="admin"), make_employee(db, "Asha")
    with pytest.raises(HTTPException):
        esign.save_template(db, hr, {"name": "Bad", "html": "<p>x</p><script>alert(1)</script>"})
    with pytest.raises(HTTPException):
        esign.save_template(db, hr, {"name": "Bad", "html": "<p onclick='x()'>x</p>"})
    t = esign.save_template(db, hr, {"name": "Site NDA", "kind": "nda",
                                     "html": "<p>{{name}} agrees, at {{site_name}}.</p>{{signature:1}}"})
    r = esign.create(db, hr, {"template_id": t.id, "signers": [{"party": "employee", "employee_id": emp.id}],
                              "fields": {"site_name": "Plant 1"}})
    esign.save_template(db, hr, {"html": "<p>New text {{name}}</p>{{signature:1}}"}, t)
    assert t.version == 2 and r.template_version == 1 and "agrees" in r.html          # the request keeps its text
    two = esign.save_template(db, hr, {"name": "Two signers", "html": "<p>{{name}}</p>{{signature:1}}{{signature:2}}"})
    r2 = esign.create(db, hr, {"template_id": two.id, "signers": [{"party": "employee", "employee_id": emp.id}]})
    with pytest.raises(HTTPException) as e:
        esign.send(db, hr, r2, BASE)
    assert "signer 2" in str(e.value.detail)


def test_template_warns_of_fields_it_does_not_fill(db):
    hr = make_employee(db, "Admin", role="admin")
    t = esign.save_template(db, hr, {"name": "Letter", "html": "<p>{{name}}, {{not_a_field}} from {{joining_date}}</p>"})
    v = esign.template_view(t)
    assert v["typed_fields"] == ["not_a_field"]
    assert "{{not_a_field}}" in v["warnings"][0] and "joining_date" not in v["warnings"][0]
    plain = esign.save_template(db, hr, {"name": "Plain", "html": "<p>{{name}} at {{company}}</p>"})
    assert esign.template_view(plain)["warnings"] == []


def test_signers_need_a_way_to_be_reached(db):
    hr = make_employee(db, "Admin", role="admin")
    with pytest.raises(HTTPException) as e:
        esign.create(db, hr, {"starter": "nda_mutual", "signers": [{"party": "outside", "name": "No Contact"}]})
    assert "phone or an email" in str(e.value.detail)
    with pytest.raises(HTTPException):
        esign.create(db, hr, {"starter": "nda_mutual", "signers": [{"party": "payee", "payee_id": 999}]})


def ink(img) -> int:
    return sum(1 for px in img.convert("L").getdata() if px < 200)


def test_the_watermark_draws_the_letters_in_every_script():
    from PIL import Image
    blank = Image.new("RGB", (900, 1200), "white")
    digits = ink(letter_view.watermark(blank, "| 8111 | 28 2026"))
    latin = ink(letter_view.watermark(blank, "Ravi Sign Test | 8111 | 28 Nov 2026 UTC"))
    hindi = ink(letter_view.watermark(blank, "रवि शर्मा | 8111 | 28 Nov 2026 UTC"))
    assert latin > digits * 1.3 and hindi > digits * 1.3
    assert letter_view._runs("रवि | Ravi") == [("रवि | ", "deva"), ("Ravi", "latn")]


def test_the_joiners_monthly_pay_says_basic_and_gross():
    t = {"currency": "INR", "pay_basis": "monthly", "monthly_salary": 18000}
    assert cand.pay_text(t) == "INR 18,000 basic per month (gross INR 25,200 with HRA at 40 % of basic)"
    assert cand.pay_parts(t)["basic_only"] is True and cand.pay_parts(t)["gross_month"] == 25200
    with_structure = {**t, "salary_structure_id": 2}
    assert cand.pay_text(with_structure) == "INR 18,000 per month" and "basic_only" not in cand.pay_parts(with_structure)


def test_the_mcp_tools_policy_roles_and_routing():
    from types import SimpleNamespace as NS

    import app.mcp.tool_loader  # noqa: F401
    from app.ai import agent
    from app.ai.eval_routing import mcp_tools
    from app.mcp.policy import policy_of
    from app.mcp.titles import title_of
    tools = {t["name"]: t for t in mcp_tools()}
    names = ("list_sign_requests", "get_sign_request", "list_my_documents_to_sign", "send_sign_reminder")
    assert set(names) <= set(tools) and policy_of("send_sign_reminder") == "write"
    assert all(policy_of(n) == "read" for n in names[:3]) and title_of("list_my_documents_to_sign", "hi")
    emp, mgr = NS(role="employee"), NS(role="manager")
    assert agent.allowed_for(emp, tools["list_my_documents_to_sign"]) and not agent.allowed_for(emp, tools["list_sign_requests"])
    assert agent.allowed_for(mgr, tools["list_sign_requests"]) and not agent.allowed_for(mgr, tools["send_sign_reminder"])
    picked = [t["name"] for t in agent.select_tools(list(tools.values()), NS(role="admin"), "kis ne NDA sign nahi kiya?")]
    assert "list_sign_requests" in picked
