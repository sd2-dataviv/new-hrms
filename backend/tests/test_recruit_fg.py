"""Roadmap 29 F (channels: connectors, accounts, Indeed feed, e-mail-in, referrals, agencies) and 29 G (reports,
MCP tools).

    pytest tests/test_recruit_fg.py -q -p no:cacheprovider -W ignore
"""
import asyncio
import base64
import io
import zipfile
from datetime import date, datetime, timedelta
from email.message import EmailMessage
from types import SimpleNamespace as NS
from xml.etree import ElementTree as ET

import httpx
import pytest

from app.models.agency import Agency
from app.models.candidate import Candidate, Offer
from app.models.location import Location
from app.models.org import LegalEntity
from app.models.pay_inputs import PayInput
from app.models.recruit import (Applicant, ApplicantFile, Application, ChannelPost, InboundMail,
                                Interview, Referral, Scorecard, Vacancy)
from app.services import email_in, referrals
from app.services import recruit_channels as ch
from app.services import recruit_core as rc
from app.services import recruit_reports as rr
from app.services.job_connectors import base as jbase
from test_punches import db, make_employee  # noqa: F401  (fixture)

pytestmark = pytest.mark.unit
BASE = "https://jobs.example.test"


@pytest.fixture(autouse=True)
def _env(monkeypatch, tmp_path):
    from app.core.config import settings
    monkeypatch.setattr(settings, "PUBLIC_APP_URL", BASE)
    monkeypatch.setattr(rc, "FILES_DIR", str(tmp_path / "applicants"))
    from app.services import careers
    monkeypatch.setattr(careers, "PARSE_IN_BACKGROUND", False)
    try:                                                  # 29 C's parser: no AI in unit tests
        from app.services import resume_parse
        monkeypatch.setattr(resume_parse, "ai_json", lambda *a, **k: None)
    except ImportError:
        pass


def _entity(db):
    ent = db.query(LegalEntity).first()
    if ent is None:
        ent = LegalEntity(name="Shreeji", country="IN", currency="INR", timezone="Asia/Kolkata", weekend_days=[6],
                          payroll_pack="india", is_default=True)
        db.add(ent)
        db.flush()
        loc = db.query(Location).first()
        loc.entity_id = ent.id
    return ent


def _vacancy(db, title="CNC Operator", **kw):
    ent = _entity(db)
    loc = db.query(Location).first()
    v = Vacancy(code=rc.next_number(db, Vacancy, "V", "code"), entity_id=ent.id, location_id=loc.id,
                designation=title, title=title, description=f"Run {title} machines", status=kw.pop("status", "open"),
                pay_min=18000, pay_max=26000, pay_disclosure="up_to", referral_bonus=kw.pop("referral_bonus", 5000),
                i18n={"hi": {"title": "सीएनसी ऑपरेटर", "description": "मशीन चलाना"}}, **kw)
    db.add(v)
    db.flush()
    return v


def _client(db, who):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.core.database import get_db
    from app.core.dependencies import get_current_user
    from app.core.rate_limit import limiter
    from app.routers import recruit_channels as rcr
    from app.routers import recruit_reports as rrr
    api = FastAPI()
    api.state.limiter = limiter
    for r in (rcr.router, rcr.public, rrr.router):
        api.include_router(r, prefix="/api")
    api.dependency_overrides[get_db] = lambda: db
    api.dependency_overrides[get_current_user] = lambda: who["user"]
    return TestClient(api)


def _docx(text: str) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("[Content_Types].xml", "<Types/>")
        body = "".join(f"<w:p><w:r><w:t>{line}</w:t></w:r></w:p>" for line in text.splitlines())
        ns = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
        z.writestr("word/document.xml", f'<w:document xmlns:w="{ns}"><w:body>{body}</w:body></w:document>')
    return buf.getvalue()


def _mock(handler):
    return lambda: httpx.Client(transport=httpx.MockTransport(handler))


# ─────────────────────────────────────────────── connectors and accounts

def test_without_an_account_a_post_is_manual_with_a_kit(db):
    v = _vacancy(db)
    out = ch.post(db, v, ["naukri", "apna"])
    assert [p["status"] for p in out] == ["manual", "manual"]
    kit = out[0]["kit"]
    assert kit["link"] == f"{BASE}/careers/{v.entity_id}/jobs/{v.code}?src=naukri"
    assert base64.b64decode(kit["qr_png"])[:8] == b"\x89PNG\r\n\x1a\n"
    assert {t["lang"] for t in kit["texts"]} == {"en", "hi"}
    assert "Pay up to ₹26,000 a month" in kit["texts"][0]["share"] and kit["link"] in kit["texts"][0]["share"]
    assert out[1]["kit"]["link"].endswith("?src=apna")
    p = db.query(ChannelPost).filter_by(vacancy_id=v.id, channel="naukri").one()
    assert ch.kit_of(db, p)["link"] == kit["link"] and p.posted_at is not None
    v.status = "draft"
    with pytest.raises(Exception):
        ch.post(db, v, ["naukri"])


def test_a_connected_portal_is_called_and_failures_are_kept(db, monkeypatch):
    v = _vacancy(db)
    seen = []

    def handler(req: httpx.Request):
        seen.append((req.method, req.url.path, req.headers.get("authorization"), req.content))
        if req.url.host == "api.naukri.test":
            if req.url.path == "/v1/jobs":
                return httpx.Response(201, json={"id": "N-77", "url": "https://naukri.test/job/77"})
            return httpx.Response(200, json={"ok": True})
        return httpx.Response(401, json={"message": "bad key"})
    monkeypatch.setattr(jbase, "client_factory", _mock(handler))
    ch.save_account(db, v.entity_id, "naukri", True, {"base_url": "https://api.naukri.test/v1", "api_key": "k-1"})
    ch.save_account(db, v.entity_id, "indeed", True, {"base_url": "https://indeed.test", "api_key": "wrong"})
    out = {p["channel"]: p for p in ch.post(db, v, ["naukri", "indeed", "google"])}
    assert out["naukri"]["status"] == "live" and out["naukri"]["external_id"] == "N-77"
    assert out["naukri"]["url"] == "https://naukri.test/job/77"
    assert seen[0][:3] == ("POST", "/v1/jobs", "Bearer k-1") and b"src=naukri" in seen[0][3]
    assert out["indeed"]["status"] == "failed" and out["indeed"]["error"] == "The portal answered 401: bad key"
    assert out["google"]["status"] == "live" and out["google"]["url"].endswith(f"/jobs/{v.code}")
    assert (out["naukri"]["connected"], out["indeed"]["connected"], out["google"]["connected"]) == (True, True, True)
    assert ch.post(db, v, ["apna"])[0]["connected"] is False
    assert ch.test_account(db, v.entity_id, "naukri")["ok"] is True
    assert ch.test_account(db, v.entity_id, "indeed")["ok"] is False
    assert ch.account_of(db, v.entity_id, "indeed").status == "error"
    v.status = "paused"                                  # pausing closes the live posts (close_posts)
    assert ch.close_posts(db, v) == 3
    assert seen[-1][:2] == ("POST", "/v1/jobs/N-77/close")
    assert {p.channel: p.status for p in db.query(ChannelPost).filter_by(vacancy_id=v.id)} == {
        "naukri": "closed", "indeed": "failed", "google": "closed", "apna": "closed"}


def test_pausing_through_29b_closes_the_posts(db):
    rv = pytest.importorskip("app.services.recruit_vacancies")
    v = _vacancy(db)
    ch.post(db, v, ["apna", "google"])
    rv._close_posts(db, v)                                # 29 B's vacancy_status hook → close_vacancy_posts
    assert {p.status for p in db.query(ChannelPost).filter_by(vacancy_id=v.id)} == {"closed"}


def test_account_secrets_are_masked_and_kept(db):
    hr = make_employee(db, "Hr", role="admin")
    v = _vacancy(db)
    c = _client(db, {"user": hr})
    r = c.put("/api/recruit/channels/accounts/naukri", json={"enabled": True, "config": {
        "base_url": "https://api.naukri.test", "api_key": "s3cr3t-key", "account_id": "A1"}})
    assert r.status_code == 200, r.text
    assert r.json()["config"]["api_key"] == "***" and "s3cr3t" not in r.text
    r = c.put("/api/recruit/channels/accounts/naukri", json={"enabled": True, "config": {
        "base_url": "https://api.naukri.test", "api_key": "***", "account_id": "A2"}})
    acc = ch.account_of(db, v.entity_id, "naukri")
    assert acc.config["api_key"] == "s3cr3t-key" and acc.config["account_id"] == "A2"
    got = c.get("/api/recruit/channels/accounts")
    assert got.status_code == 200 and "s3cr3t" not in got.text
    naukri = next(a for a in got.json()["accounts"] if a["channel"] == "naukri")
    assert naukri["connected"] and naukri["config"]["api_key"] == "***"
    bad = c.put("/api/recruit/channels/accounts/naukri", json={"enabled": True, "config": {"base_url": "ftp://x"}})
    assert bad.status_code == 422
    mail = c.put("/api/recruit/channels/accounts/email", json={"enabled": True, "config": {
        "host": "imap.example.test", "user": "jobs@example.test", "password": "pw-123"}}).json()
    secret = ch.account_of(db, v.entity_id, "email").config["webhook_secret"]
    assert mail["webhook_url"].endswith(f"/api/public/hiring/mail/{secret}") and mail["config"]["password"] == "***"
    again = c.put("/api/recruit/channels/accounts/email", json={"enabled": True, "config": {
        **mail["config"], "folder": "Jobs"}}).json()
    acc = ch.account_of(db, v.entity_id, "email")
    assert "webhook_url" not in again and acc.config["webhook_secret"] == secret and acc.config["password"] == "pw-123"
    listed = c.get("/api/recruit/channels/accounts")
    assert secret not in listed.text
    em = next(a for a in listed.json()["accounts"] if a["channel"] == "email")
    assert em["webhook_set"] is True and em["webhook_path"] == "/api/public/hiring/mail/{secret}"
    assert next(a for a in listed.json()["accounts"] if a["channel"] == "naukri").get("webhook_set") is None
    emp = make_employee(db, "Worker")
    assert _client(db, {"user": emp}).get("/api/recruit/channels/accounts").status_code == 403


def test_indeed_feed_has_only_public_open_jobs_and_is_valid_xml(db):
    hr = make_employee(db, "Hr", role="admin")
    ok = _vacancy(db, title="Welder <TIG> & MIG")
    _vacancy(db, title="Internal only", is_public=False)
    _vacancy(db, title="Closed one", status="closed")
    _vacancy(db, title="Expired", closes_on=date.today() - timedelta(days=1))
    xml = ch.indeed_xml(db, ok.entity_id)
    root = ET.fromstring(xml)
    jobs = root.findall("job")
    assert [j.findtext("title") for j in jobs] == ["Welder <TIG> & MIG"]
    assert jobs[0].findtext("referencenumber") == ok.code and jobs[0].findtext("url").endswith("?src=indeed")
    assert b"&lt;TIG&gt; &amp; MIG" in xml
    r = _client(db, {"user": hr}).get(f"/api/public/hiring/{ok.entity_id}/indeed.xml")
    assert r.status_code == 200 and r.headers["content-type"].startswith("application/xml")
    assert _client(db, {"user": hr}).get("/api/public/hiring/999/indeed.xml").status_code == 404


# ─────────────────────────────────────────────── e-mail-in

def _eml(frm, to, subject, body, attach: tuple | None = None, mid="<m1@mail.test>") -> bytes:
    m = EmailMessage()
    m["From"], m["To"], m["Subject"], m["Message-ID"] = frm, to, subject, mid
    m.set_content(body)
    if attach:
        m.add_attachment(attach[1], maintype="application", subtype="octet-stream", filename=attach[0])
    return bytes(m)


def test_email_in_reads_the_tag_the_portal_and_the_resume_once(db):
    v = _vacancy(db)
    raw = _eml("Naukri Alerts <alerts@naukri.com>", f"jobs+{v.code}@shreeji.test", "New response",
               "A jobseeker applied to your job.",
               attach=("Ramesh_CV.docx", _docx("Ramesh Kumar\nPhone: +91 98765 43210\nramesh.k@example.com\nCNC Fanuc")))
    row, made = email_in.ingest(db, raw)
    assert made and row.status == "made" and row.channel == "naukri" and row.vacancy_id == v.id, row.error
    a = db.get(Applicant, row.applicant_id)
    assert (a.name, a.email, a.source) == ("Ramesh Kumar", "ramesh.k@example.com", "naukri")
    assert rc.digits(a.phone).endswith("9876543210") and "Fanuc" in (a.resume_text or "")
    f = db.query(ApplicantFile).filter_by(applicant_id=a.id).one()
    from app.services import filestore
    assert filestore.read(f.path)[:2] == b"PK"
    app = db.query(Application).filter_by(applicant_id=a.id).one()
    assert app.source == "naukri" and db.get(ChannelPost, app.channel_post_id).channel == "naukri"
    again, made2 = email_in.ingest(db, raw)
    assert not made2 and again.id == row.id and db.query(InboundMail).count() == 1
    direct = _eml("Sunil Pawar <sunil.p@gmail.com>", "hr@shreeji.test", f"Application for {v.code} welder",
                  "Please find my details. Call 9822012345.", mid="<m2@mail.test>")
    row2, _ = email_in.ingest(db, direct)
    a2 = db.get(Applicant, row2.applicant_id)
    assert row2.channel == "email" and (a2.name, a2.email, a2.source) == ("Sunil Pawar", "sunil.p@gmail.com", "email")
    lost, _ = email_in.ingest(db, _eml("x@y.test", "hr@shreeji.test", "Hello", "CV attached", mid="<m3@mail.test>"))
    assert lost.status == "skipped" and lost.applicant_id is None
    nobody, _ = email_in.ingest(db, _eml("alerts@indeed.com", "hr@x.test", f"{v.code}", "no contact here",
                                         mid="<m4@mail.test>"))
    assert nobody.status == "failed" and "No phone" in nobody.error


class FakeImap:
    def __init__(self, mails):
        self.mails = mails
        self.calls = []

    def login(self, user, pw):
        self.calls.append(("login", user))

    def select(self, folder, readonly=False):
        self.calls.append(("select", folder, readonly))
        return "OK", [b"1"]

    def search(self, charset, *crit):
        return "OK", [b" ".join(str(i + 1).encode() for i in range(len(self.mails)))]

    def fetch(self, num, what):
        raw = self.mails[int(num) - 1]
        if "HEADER.FIELDS" in what:
            mid = raw.split(b"Message-ID: ")[1].split(b"\n")[0].strip()
            return "OK", [(b"1 (BODY[HEADER.FIELDS (MESSAGE-ID)]", b"Message-ID: " + mid + b"\r\n\r\n"), b")"]
        return "OK", [(b"1 (BODY[]", raw), b")"]

    def logout(self):
        self.calls.append(("logout",))


def test_imap_poll_is_read_only_and_reads_each_mail_once(db, monkeypatch):
    hr = make_employee(db, "Hr", role="admin")
    v = _vacancy(db)
    box = FakeImap([_eml("Asha <asha@gmail.com>", f"jobs+{v.code}@x.test", "CV", "Hi, 9811122233",
                         mid="<i1@mail.test>")])
    monkeypatch.setattr(email_in, "imap_factory", lambda host, port, ssl: box)
    ch.save_account(db, v.entity_id, "email", True, {"host": "imap.x.test", "user": "u", "password": "p"})
    db.commit()
    assert email_in.poll_all(db)["made"] == 1
    assert ("select", "INBOX", True) in box.calls
    assert email_in.poll_all(db)["read"] == 0
    assert ch.test_account(db, v.entity_id, "email")["ok"]
    c = _client(db, {"user": hr})
    r = c.post("/api/recruit/channels/mail/upload", files={"file": ("x.eml", _eml(
        "Ravi <ravi@gmail.com>", "hr@x.test", "nothing", "hello", mid="<u1@mail.test>"), "message/rfc822")})
    assert r.status_code == 200 and r.json()["status"] == "skipped"
    assert [m["status"] for m in c.get("/api/recruit/channels/mail?status=skipped").json()] == ["skipped"]


def test_the_mail_webhook_needs_the_secret(db):
    hr = make_employee(db, "Hr", role="admin")
    v = _vacancy(db)
    out = ch.save_account(db, v.entity_id, "email", True, {})
    secret = out["webhook_url"].rsplit("/", 1)[1]
    db.commit()
    c = _client(db, {"user": hr})
    raw = _eml("Meena <meena@gmail.com>", f"jobs+{v.code}@x.test", "CV", "9811100011", mid="<w1@mail.test>")
    assert c.post("/api/public/hiring/mail/not-the-secret", content=raw,
                  headers={"content-type": "message/rfc822"}).status_code == 404
    r = c.post(f"/api/public/hiring/mail/{secret}", content=raw, headers={"content-type": "message/rfc822"})
    assert r.status_code == 200 and r.json() == {"status": "made", "new": True}
    raw2 = _eml("Gita <gita@gmail.com>", f"jobs+{v.code}@x.test", "CV", "9811100022", mid="<w2@mail.test>")
    r = c.post(f"/api/public/hiring/mail/{secret}", data={"email": raw2.decode()})     # SendGrid's "email" field
    assert r.status_code == 200 and r.json()["status"] == "made"
    assert email_in.account_for_secret(db, secret[:-1] + ("y" if secret.endswith("x") else "x")) is None
    ch.save_account(db, v.entity_id, "email", False, {})                              # turned off: no mail in
    db.commit()
    assert c.post(f"/api/public/hiring/mail/{secret}", content=raw, headers={"content-type": "message/rfc822"}).status_code == 404


# ─────────────────────────────────────────────── referrals

def test_referral_rules_day1_and_the_bonus_pay_input(db, monkeypatch):
    v = _vacancy(db, referral_bonus=5000)
    ravi = make_employee(db, "Ravi")
    ravi.phone = "+919800000001"
    priya = make_employee(db, "Priya")
    worker = make_employee(db, "Worker")
    worker.phone = "+919800000099"
    db.commit()
    with pytest.raises(Exception) as e:
        referrals.refer(db, ravi, vacancy_id=v.id, name="Me", phone="98000 00001")
    assert "yourself" in str(e.value.detail)
    with pytest.raises(Exception) as e:
        referrals.refer(db, ravi, vacancy_id=v.id, name="W", phone="9800000099")
    assert "already works here" in str(e.value.detail)
    r = referrals.refer(db, ravi, vacancy_id=v.id, name="Kiran Rao", phone="+919811000001", note="Good welder")
    a = db.get(Applicant, r.applicant_id)
    assert a.source == "referral" and a.referrer_id == ravi.id and r.bonus_amount == 5000
    assert referrals.refer(db, ravi, vacancy_id=v.id, name="Kiran", phone="9811000001").id == r.id
    with pytest.raises(Exception) as e:
        referrals.refer(db, priya, vacancy_id=v.id, name="Kiran", phone="9811000001")
    assert e.value.status_code == 409
    v2 = _vacancy(db, title="Fitter")
    r2 = referrals.refer(db, priya, vacancy_id=v2.id, name="Kiran", phone="9811000001")   # same person, other job
    assert r2.applicant_id == a.id and db.get(Applicant, a.id).referrer_id == ravi.id
    mine = referrals.mine(db, ravi)
    assert mine[0]["where"] == "Received" and "score" not in mine[0] and "screening" not in mine[0]
    # Day 1: the employee made from the application's Candidate
    app = db.get(Application, r.application_id)
    joiner = make_employee(db, "Kiran")
    joining = date(2026, 1, 5)
    c = Candidate(name="Kiran Rao", phone="+919811000001", location_id=v.location_id, designation="CNC",
                  joining_date=joining, status="hired", employee_id=joiner.id)
    db.add(c)
    db.flush()
    app.candidate_id, app.stage = c.id, "selected"
    from app.services import hiring
    hiring._referral_joined(db, c, joiner)
    db.refresh(r)
    assert r.status == "joined" and r.bonus_due_on == joining + timedelta(days=90)
    assert referrals.run_due(db, today=r.bonus_due_on - timedelta(days=1)) == {"added": 0, "closed": 0, "paid": 0}
    assert referrals.run_due(db, today=r.bonus_due_on)["added"] == 1
    pi = db.get(PayInput, r.pay_input_id)
    assert (pi.employee_id, pi.amount, pi.kind, pi.year, pi.month) == (ravi.id, 5000, "bonus", 2026, 4)
    assert r.status == "bonus_due" and referrals.mine(db, ravi)[-1]["status"] in ("bonus_due", "submitted")
    from app.services import monthly_inputs
    monkeypatch.setattr(monthly_inputs, "final_record", lambda db_, e, y, m: object() if (y, m) == (2026, 4) else None)
    assert referrals.run_due(db, today=r.bonus_due_on)["paid"] == 1 and r.status == "bonus_paid"
    with pytest.raises(Exception):
        referrals.close(db, r, ravi)


def test_a_joiner_who_left_gets_no_bonus_and_the_api_rules(db):
    v = _vacancy(db)
    hr = make_employee(db, "Hr", role="admin")
    emp = make_employee(db, "Ravi")
    who = {"user": emp}
    c = _client(db, who)
    jobs = c.get("/api/recruit/channels/internal-jobs").json()
    assert jobs[0]["code"] == v.code and jobs[0]["referral_bonus"] == 5000 and "pay_max" not in jobs[0]
    r = c.post("/api/recruit/channels/referrals", data={"vacancy_id": v.id, "name": "Anil Das", "phone": "9822000002"})
    assert r.status_code == 200, r.text
    assert r.json()["where"] == "Received" and r.json()["job"] == v.title
    assert c.get("/api/recruit/channels/referrals").status_code == 403
    assert [m["currency"] for m in c.get("/api/recruit/channels/referrals/mine").json()] == ["INR"]
    who["user"] = hr
    ref = c.get("/api/recruit/channels/referrals").json()[0]
    assert ref["referrer"] == "Ravi" and ref["stage"] == "applied" and ref["currency"] == "INR"
    assert jobs[0]["currency"] == "INR" and c.get("/api/recruit/channels/referrals/mine").json() == []
    row = db.get(Referral, ref["id"])
    joiner = make_employee(db, "Anil")
    joiner.is_active = False
    cand = Candidate(name="Anil", phone="9822000002", location_id=v.location_id, designation="CNC",
                     joining_date=date(2026, 1, 1), status="hired", employee_id=joiner.id)
    db.add(cand)
    db.flush()
    db.get(Application, row.application_id).candidate_id = cand.id
    referrals.on_joined(db, cand, joiner)
    assert referrals.run_due(db, today=date(2026, 6, 1))["closed"] == 1 and row.status == "closed"
    assert db.query(PayInput).count() == 0
    r = c.post(f"/api/recruit/channels/referrals/{row.id}/close")
    assert r.status_code == 200 and r.json()["status"] == "closed"


# ─────────────────────────────────────────────── agencies

def test_agency_links_submit_and_see_only_their_own(db):
    hr = make_employee(db, "Hr", role="admin")
    v = _vacancy(db)
    a1, a2 = Agency(name="Alpha Staffing"), Agency(name="Beta Manpower")
    db.add_all([a1, a2])
    db.commit()
    c = _client(db, {"user": hr})
    l1 = c.post(f"/api/recruit/channels/vacancies/{v.id}/agency-link", json={"agency_id": a1.id, "fee": 8000}).json()
    l2 = c.post(f"/api/recruit/channels/vacancies/{v.id}/agency-link", json={"agency_id": a2.id}).json()
    assert l1["url"] == f"{BASE}/hiring/agency/{l1['token']}"
    t1, t2 = l1["token"], l2["token"]
    page = c.get(f"/api/public/hiring/agency/{t1}").json()
    assert page["vacancy"]["code"] == v.code and page["agency"] == "Alpha Staffing" and page["submissions"] == []
    form = {"name": "Mohan Lal", "phone": "9833000003", "email": "mohan@example.com", "consent": "true"}
    assert c.post(f"/api/public/hiring/agency/{t1}", data={**form, "consent": "false"}).status_code == 422
    r = c.post(f"/api/public/hiring/agency/{t1}", data=form,
               files={"resume": ("cv.pdf", b"%PDF-1.4\n%%EOF", "application/pdf")})
    assert r.status_code == 200, r.text
    assert [s["name"] for s in r.json()["submissions"]] == ["Mohan Lal"] and "9833000003" not in r.text
    a = db.query(Applicant).filter_by(name="Mohan Lal").one()
    assert a.source == "agency" and a.agency_id == a1.id and a.consent_at is not None and len(a.files) == 1
    assert c.get(f"/api/public/hiring/agency/{t2}").json()["submissions"] == []
    r = c.post(f"/api/public/hiring/agency/{t2}", data=form)                               # someone else's person
    assert r.status_code == 200 and [(s["name"], s["where"]) for s in r.json()["submissions"]] == [("Mohan Lal", "Received")]
    assert db.query(Applicant).filter_by(name="Mohan Lal").one().agency_id == a1.id
    assert c.post(f"/api/public/hiring/agency/{t2}", data=form).status_code == 409        # the same one twice
    assert c.post(f"/api/public/hiring/agency/{t1}", data=form).status_code == 409        # already submitted
    assert c.post(f"/api/public/hiring/agency/{t1}", data={**form, "phone": "9833000004", "email": ""},
                  files={"resume": ("cv.exe", b"MZ", "application/octet-stream")}).status_code == 422
    new = c.post(f"/api/recruit/channels/vacancies/{v.id}/agency-link", json={"agency_id": a1.id}).json()
    assert c.get(f"/api/public/hiring/agency/{t1}").status_code == 410 and new["fee"] == 8000
    assert c.get("/api/public/hiring/agency/nope").status_code == 404
    posts = c.get(f"/api/recruit/channels/vacancies/{v.id}/posts").json()["posts"]
    agency = next(p for p in posts if p["channel"] == "agency")
    assert agency["applicants"] == 1 and all("token_sha256" not in x for x in agency["meta"]["links"])


# ─────────────────────────────────────────────── reports

def _dataset(db):
    v = _vacancy(db)
    boss, lead = make_employee(db, "Boss", role="manager"), make_employee(db, "Lead", role="manager")
    ag = Agency(name="Gamma")
    db.add(ag)
    db.flush()
    p = ch._post_row(db, v, "naukri")
    p.cost, p.status = 1000, "manual"
    ap = ch._post_row(db, v, "agency")
    ap.meta = {"links": [{"agency_id": ag.id, "agency": "Gamma", "token_sha256": "x", "fee": 4000}]}
    t0 = datetime(2026, 3, 1, 10)

    def person(n, source, **kw):
        a, _ = rc.upsert_applicant(db, v.entity_id, name=f"P{n}", phone=f"+91981230000{n}", source=source,
                                   agency_id=ag.id if source == "agency" else None)
        app, _ = rc.apply(db, a, v, source=source)
        app.applied_at = t0
        for k, val in kw.items():
            setattr(app, k, val)
        return app
    person(1, "careers")
    person(2, "naukri", screening="passed", stage="rejected")
    a3 = person(3, "naukri", screening="passed", stage="interview")
    a4 = person(4, "agency", screening="passed", stage="selected")
    i3 = Interview(application_id=a3.id, entity_id=v.entity_id, round_name="Technical", starts_at=t0 + timedelta(days=3),
                   minutes=30, interviewer_ids=[boss.id, lead.id], status="done")
    i4 = Interview(application_id=a4.id, entity_id=v.entity_id, round_name="Technical", starts_at=t0 + timedelta(days=4),
                   minutes=30, interviewer_ids=[boss.id], status="done")
    db.add_all([i3, i4])
    db.flush()
    db.add(Scorecard(interview_id=i3.id, interviewer_id=boss.id, overall=4, submitted_at=i3.starts_at + timedelta(hours=2)))
    db.add(Scorecard(interview_id=i4.id, interviewer_id=boss.id, overall=5, submitted_at=i4.starts_at + timedelta(days=3)))
    joiner = make_employee(db, "P4")
    c = Candidate(name="P4", phone="+919812300004", location_id=v.location_id, designation="CNC",
                  joining_date=date(2026, 3, 21), status="hired", employee_id=joiner.id)
    db.add(c)
    db.flush()
    c.created_at = datetime(2026, 3, 11)
    db.add(Offer(candidate_id=c.id, status="accepted", html="x", html_sha256="x", expires_at=datetime(2026, 4, 1)))
    a4.candidate_id = c.id
    from app.models.recruit_campaign import RecruitCampaign, RecruitCampaignVacancy      # §78 K: By Campaign
    camp = RecruitCampaign(entity_id=v.entity_id, name="March Drive", starts_on=date(2026, 3, 1),
                           ends_on=date(2026, 3, 31), currency="INR", status="ended")
    db.add(camp)
    db.flush()
    db.add(RecruitCampaignVacancy(campaign_id=camp.id, vacancy_id=v.id))
    db.commit()
    return v, boss, lead


def test_each_report_on_a_small_dataset(db):
    v, boss, lead = _dataset(db)
    f = rr.funnel(db, vacancy_id=v.id)
    assert [(s["step"], s["count"]) for s in f["summary"]["steps"]] == [
        ("applied", 4), ("screened", 3), ("interviewed", 2), ("selected", 1), ("joined", 1)]
    assert f["summary"]["steps"][1]["drop_off"] == 25.0 and f["summary"]["dropped_after"] == {"screened": 1}
    assert f["rows"][0]["applied"] == 4 and f["rows"][0]["joined"] == 1
    assert rr.funnel(db, frm=date(2026, 3, 2))["summary"]["applications"] == 0
    t = rr.time_to_hire(db)
    assert t["summary"]["to_selected"]["average"] == 10 and t["summary"]["to_joined"]["median"] == 20
    s = {r["source"]: r for r in rr.sources(db)["rows"]}
    assert s["agency"]["joined"] == 1 and s["naukri"]["applicants"] == 2 and s["naukri"]["interviewed"] == 1
    cost = rr.cost(db)["rows"][0]
    assert (cost["posting_cost"], cost["agency_fees"], cost["joined"], cost["cost_per_hire"]) == (1000, 4000, 1, 5000)
    iv = {r["name"]: r for r in rr.interviewers(db, now=datetime(2026, 4, 1))["rows"]}
    assert (iv["Boss"]["interviews"], iv["Boss"]["on_time"], iv["Boss"]["late"]) == (2, 1, 1)
    assert iv["Lead"]["missing"] == 1 and iv["Lead"]["on_time_rate"] == 0.0
    o = rr.offers(db)
    assert o["summary"]["accepted"] == 1 and o["summary"]["acceptance_rate"] == 100.0


def test_reports_are_hr_only_and_come_as_csv(db):
    _dataset(db)
    hr = make_employee(db, "Hr", role="admin")
    who = {"user": hr}
    c = _client(db, who)
    for name in rr.REPORTS:
        r = c.get(f"/api/recruit/reports/{name}")
        assert r.status_code == 200 and r.json()["report"] == name, name
    r = c.get("/api/recruit/reports/sources?format=csv")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
    lines = r.content.decode("utf-8-sig").splitlines()
    assert lines[0].startswith("source,applicants,screened") and len(lines) == 4
    assert c.get("/api/recruit/reports/funnel?from=2026-03-05&to=2026-03-01").status_code == 422
    assert rr.csv_of([{"name": "=cmd()", "n": -1}]).splitlines()[1] == "'=cmd(),-1"
    for name, fn in rr.REPORTS.items():                                   # the empty header matches a full one
        rows = fn(db)["rows"]
        assert rows and list(rows[0]) == rr.COLUMNS[name], name
    r = c.get("/api/recruit/reports/time-to-hire?format=csv&from=2030-01-01")
    assert r.content.decode("utf-8-sig").strip() == ",".join(rr.COLUMNS["time-to-hire"])
    who["user"] = make_employee(db, "Mgr", role="manager")
    assert c.get("/api/recruit/reports/funnel").status_code == 403


# ─────────────────────────────────────────────── MCP tools

def test_mcp_tools_call_the_hiring_pages_and_are_hr_only(monkeypatch):
    from app.ai import agent
    from app.mcp import recruit_tools as rt
    from app.mcp.policy import policy_of
    calls = []

    class Fake:
        async def list_vacancies(self, token, params):
            calls.append(("vacancies", params))
            return {"items": [{"id": 1, "code": "V-0001", "title": "Welder", "secret": "x"}]}

        async def list_applicants(self, token, params):
            calls.append(("applicants", params))
            return [{"id": 1, "stage": "shortlisted"}, {"id": 2, "stage": "shortlisted"}]

        async def search_talent_pool(self, token, payload):
            calls.append(("pool", payload))
            return [{"applicant_id": 9, "why": "CNC"}]

        async def list_interviews(self, token, params):
            calls.append(("interviews", params))
            return []

        async def hiring_report(self, token, name, params):
            calls.append((name, params))
            return {"summary": {"steps": [{"step": "applied", "count": 4}, {"step": "joined", "count": 1}]}}
    monkeypatch.setattr(rt, "client", Fake())
    monkeypatch.setattr(rt, "_token", lambda ctx: "t")
    run = asyncio.run
    r = run(rt.list_open_vacancies(None, q="weld"))
    assert r["data"] == [{"id": 1, "code": "V-0001", "title": "Welder"}] and calls[-1][1]["status"] == "open"
    assert run(rt.list_applicants_by_stage(None, stage="shortlisted"))["message"] == "2 applicant(s): shortlisted 2"
    assert run(rt.list_applicants_by_stage(None, stage="nope"))["status"] == "ERROR"
    assert run(rt.search_talent_pool(None, skills=["CNC"]))["data"][0]["why"] == "CNC"
    assert calls[-1] == ("pool", {"skills": ["CNC"]})
    assert run(rt.search_talent_pool(None))["status_code"] == 422
    run(rt.get_interview_schedule(None, from_date="2026-03-01"))
    assert calls[-1][1] == {"from": "2026-03-01", "to": "2026-03-08", "mine": None}
    assert run(rt.get_hiring_funnel(None, vacancy_id=3))["message"] == "applied 4 → joined 1"
    names = ("list_open_vacancies", "list_applicants_by_stage", "search_talent_pool", "get_interview_schedule",
             "get_hiring_funnel")
    assert all(policy_of(n) == "read" for n in names)
    assert not set(names) & agent.EMPLOYEE_TOOLS
    # plan G: a manager reads their own vacancies and applicants (the API gives a manager only those)
    assert set(names) & agent.MANAGER_EXTRA == {"list_open_vacancies", "list_applicants_by_stage"}
    from app.ai.eval_routing import mcp_tools
    tools = mcp_tools()
    by = {t["name"]: t for t in tools}
    assert all(agent.allowed_for(NS(role="admin"), by[n]) for n in names)
    assert not agent.allowed_for(NS(role="employee"), by["list_open_vacancies"])
    picked = [t["name"] for t in agent.select_tools(tools, NS(role="admin"), "kitne applicants shortlist hue welder vacancy mein?")]
    assert "list_applicants_by_stage" in picked


def test_an_agency_or_mail_resume_does_not_wait_for_the_ai(db, monkeypatch):
    from fpdf import FPDF

    from app.services import careers, resume_parse
    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("Helvetica", size=11)
    pdf.cell(0, 7, "Curriculum MIG welder, 5 years")
    v = _vacancy(db)
    a, _ = rc.upsert_applicant(db, v.entity_id, name="Ravi", phone="+919812300077", source="agency")
    queued = []
    monkeypatch.setattr(careers, "PARSE_IN_BACKGROUND", True)
    monkeypatch.setattr(careers, "_parse_after_commit", lambda db_, aid, fid: queued.append((aid, fid)))
    monkeypatch.setattr(resume_parse, "parse", lambda *x, **k: pytest.fail("parsed in the request"))
    f = ch.store_resume(db, a, "ravi.pdf", bytes(pdf.output()), "application/pdf")
    assert queued == [(a.id, f.id)] and "welder" in (a.resume_text or "")
