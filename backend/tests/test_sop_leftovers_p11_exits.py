"""§77 (§66 phase 11): offboarding leftovers: the resignation letter, four more letters, new default steps,
welfare support on a death.

    pytest tests/test_sop_leftovers_p11_exits.py -v
"""
import os
from datetime import date, timedelta

import pytest
from starlette.exceptions import HTTPException

from app.models.audit_log import AuditLog
from app.models.compliance import FinalSettlement
from app.models.document import Document
from app.models.exit import ExitCase
from app.models.org import LegalEntity
from app.routers import documents
from app.services import exits, org_scope, vault
from test_offboarding_69 import client, quiet, team  # noqa: F401  (quiet: autouse fixture)
from test_punches import db, make_employee  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit
TODAY = date.today()
PDF = b"%PDF-1.4 resignation letter"
JPG = b"\xff\xd8\xff\xe0" + b"2" * 120


@pytest.fixture(autouse=True)
def files(monkeypatch, tmp_path):
    monkeypatch.setattr(vault, "FILES_DIR", str(tmp_path / "vault"))
    monkeypatch.setattr(documents, "DOCS_DIR", str(tmp_path))


def company(db, emp, pack="india", country="IN", currency="INR") -> LegalEntity:
    ent = org_scope.entity_of(db, emp)
    if ent is None:
        ent = LegalEntity(name="Acme", country=country, currency=currency, timezone="Asia/Kolkata",
                          payroll_pack=pack, registration={}, rules={}, is_default=True)
        db.add(ent)
    else:
        ent.payroll_pack, ent.country, ent.currency = pack, country, currency
    db.commit()
    return ent


def letter(db, case_id: int, kind: str) -> Document:
    return db.get(Document, db.get(ExitCase, case_id).letters[kind])


# ─────────────────────────────────────────────────────────────── X1 the resignation letter

def test_the_resignation_letter_is_kept_replaced_and_seen_by_hr_and_the_person_only(db):
    t = team(db)
    c = exits.resign(db, t.ravi, None, "Moving to another city", None)
    who = {"u": t.ravi}
    api = client(db, who)
    url = f"/api/exits/{c.id}/resignation-letter"
    assert api.post(url, files={"file": ("note.txt", b"hello there", "text/plain")}).status_code == 415
    r = api.post(url, files={"file": ("letter.pdf", PDF, "application/pdf")})
    assert r.status_code == 200, r.text
    assert r.json()["resignation_file"]["name"] == "letter.pdf" and "stored" not in r.json()["resignation_file"]
    db.refresh(c)
    first = c.resignation_file["stored"]
    assert api.post(url, files={"file": ("letter.jpg", JPG, "image/jpeg")}).status_code == 200
    db.refresh(c)
    assert c.resignation_file["stored"] != first and not os.path.exists(vault.path(first))   # the old one goes
    assert api.get(url).content == JPG
    assert db.query(AuditLog).filter(AuditLog.action == "resignation_letter_viewed").count() == 0   # their own
    who["u"] = t.boss                                          # the manager sees the exit, not the letter
    assert api.get(url).status_code == 404 and "resignation_file" not in api.get(f"/api/exits/{c.id}").json()
    who["u"] = make_employee(db, "Stranger")
    assert api.post(url, files={"file": ("x.pdf", PDF, "application/pdf")}).status_code == 404
    who["u"] = t.hr
    assert api.get(url).content == JPG
    assert db.query(AuditLog).filter(AuditLog.action == "resignation_letter_viewed").count() == 1
    assert db.query(AuditLog).filter(AuditLog.action == "resignation_letter_saved").count() == 2
    exits.approve(db, c, t.hr, TODAY + timedelta(days=60), "waived", None)
    who["u"] = t.ravi
    r = api.post(url, files={"file": ("again.pdf", PDF, "application/pdf")})
    assert r.status_code == 409 and r.json()["code"] == "letter_locked"
    who["u"] = t.hr                                            # HR can still keep a scan they were handed
    assert api.post(url, files={"file": ("scan.pdf", PDF, "application/pdf")}).status_code == 200


def test_only_a_resignation_has_a_resignation_letter(db):
    t = team(db)
    c = exits.start_by_hr(db, t.hr, t.ravi, "termination", "Misconduct", TODAY + timedelta(days=5))
    r = client(db, {"u": t.hr}).post(f"/api/exits/{c.id}/resignation-letter",
                                    files={"file": ("x.pdf", PDF, "application/pdf")})
    assert r.status_code == 409 and r.json()["code"] == "not_a_resignation"


# ─────────────────────────────────────────────────────────────── X2 more letters

def test_termination_letter_waits_for_the_release_and_fits_only_its_kinds(db):
    t = team(db)
    c = exits.start_by_hr(db, t.hr, t.ravi, "termination", "Misconduct", TODAY + timedelta(days=5),
                          confidential=True, notice_pay_days=30)
    api = client(db, {"u": t.hr})
    r = api.post(f"/api/exits/{c.id}/letters/termination")
    assert r.status_code == 409 and r.json()["code"] == "exit_confidential"
    assert api.post(f"/api/exits/{c.id}/release").status_code == 200
    r = api.post(f"/api/exits/{c.id}/letters/termination")
    assert r.status_code == 200, r.text
    assert "termination" in r.json()["letters"]
    doc = letter(db, c.id, "termination")
    assert doc.document_type == "termination_letter" and doc.status == "published" and doc.published_at
    assert "30 days' pay in lieu of notice" in doc.html_content and t.ravi.name in doc.html_content
    assert api.post(f"/api/exits/{c.id}/letters/retirement").json()["code"] == "letter_not_for_kind"
    assert api.post(f"/api/exits/{c.id}/letters/labour_notice").json()["code"] == "letter_not_for_kind"
    assert api.post(f"/api/exits/{c.id}/letters/nope").status_code == 404
    assert db.query(AuditLog).filter(AuditLog.action == "exit_letter_made").count() == 1
    r = api.post(f"/api/exits/{c.id}/letters/termination")    # made again: the older one is archived
    assert r.status_code == 200 and db.get(Document, doc.id).status == "archived"


def test_the_labour_office_notice_is_a_draft_for_hr_even_while_hidden(db):
    t = team(db)
    c = exits.start_by_hr(db, t.hr, t.ravi, "redundancy", "Line closed", TODAY + timedelta(days=30), confidential=True)
    api = client(db, {"u": t.hr})
    r = api.post(f"/api/exits/{c.id}/letters/labour_notice")
    assert r.status_code == 200, r.text
    doc = letter(db, c.id, "labour_notice")
    assert doc.document_type == "labour_office_notice" and doc.status == "draft" and doc.published_at is None
    assert doc.published_by is None and t.ravi.name in doc.html_content


def test_retirement_and_leaving_tax_statements_come_from_the_fnf(db):
    t = team(db)
    company(db, t.ravi)
    c = exits.start_by_hr(db, t.hr, t.ravi, "retirement", None, TODAY - timedelta(days=1))
    api = client(db, {"u": t.hr})
    assert api.post(f"/api/exits/{c.id}/letters/retirement").json()["code"] == "settlement_needed"
    exits.make_settlement(db, c, t.hr, "The family of tasks is done on paper")
    r = api.post(f"/api/exits/{c.id}/letters/retirement")
    assert r.status_code == 200, r.text
    s = db.get(FinalSettlement, db.get(ExitCase, c.id).settlement_id)
    doc = letter(db, c.id, "retirement")
    assert doc.document_type == "retirement_statement" and f"{float(s.total):,.2f}" in doc.html_content
    r = api.post(f"/api/exits/{c.id}/letters/leaving_tax")
    assert r.status_code == 200, r.text
    doc = letter(db, c.id, "leaving_tax")
    assert doc.document_type == "leaving_tax_statement" and "Form 16" in doc.html_content
    assert {"retirement_statement", "leaving_tax_statement"} <= documents.PAY_DOC_TYPES


def test_the_leaving_tax_statement_is_for_india_only(db):
    t = team(db)
    company(db, t.ravi, pack="uae", country="AE", currency="AED")
    c = exits.start_by_hr(db, t.hr, t.ravi, "end_of_contract", None, TODAY - timedelta(days=1))
    r = client(db, {"u": t.hr}).post(f"/api/exits/{c.id}/letters/leaving_tax")
    assert r.status_code == 409 and r.json()["code"] == "not_india"


def test_a_letter_waits_for_the_approval(db):
    t = team(db)
    c = exits.resign(db, t.ravi, None, "Going abroad", None)
    r = client(db, {"u": t.hr}).post(f"/api/exits/{c.id}/letters/leaving_tax")
    assert r.status_code == 409


# ─────────────────────────────────────────────────────────────── X3 new default steps

def test_new_default_steps_reach_the_right_exits(db):
    t = team(db)
    c = exits.start_by_hr(db, t.hr, t.ravi, "redundancy", None, TODAY + timedelta(days=30))
    titles = {x.title for x in c.journey.tasks}
    assert {"Transfer or close the company phone number", "Fixed-asset transfer notice to Finance",
            "Share counselling and support information", "Pension and insurer exit notice"} <= titles
    other = make_employee(db, "Other", manager=t.boss)
    c2 = exits.start_by_hr(db, t.hr, other, "termination", "Misconduct", TODAY + timedelta(days=5))
    titles = {x.title for x in c2.journey.tasks}
    assert "Pension and insurer exit notice" in titles and "Share counselling and support information" not in titles
    third = make_employee(db, "Third", manager=t.boss)
    c3 = exits.start_by_hr(db, t.hr, third, "death", None, TODAY - timedelta(days=1))
    titles = {x.title for x in c3.journey.tasks}
    assert "Pension and insurer exit notice" not in titles and "Transfer or close the company phone number" in titles


# ─────────────────────────────────────────────────────────────── X4 welfare support

def test_welfare_support_is_a_line_of_a_death_fnf_when_the_company_set_it(db):
    t = team(db)
    ent = company(db, t.ravi)
    for bad in ({"99999": 1000}, {str(ent.id): -5}, {str(ent.id): exits.WELFARE_MAX + 1}):
        with pytest.raises(HTTPException):
            exits.save_settings(db, {"welfare_amounts": bad})
    api = client(db, {"u": t.hr})
    r = api.put("/api/exits/settings", json={"welfare_amounts": {str(ent.id): 50000}})
    assert r.status_code == 200, r.text
    assert r.json()["welfare_amounts"] == {str(ent.id): 50000.0} and exits.welfare_amount_for(db, t.ravi) == 50000
    c = exits.start_by_hr(db, t.hr, t.ravi, "death", None, TODAY - timedelta(days=1))
    made = exits.make_settlement(db, c, t.hr, "Family asked to settle now")
    line = next(i for i in made["items"] if i["label"] == "Funeral and welfare support")
    assert line["amount"] == 50000 and db.get(FinalSettlement, made["settlement_id"]).payee["name"] == "Sita"
    exits.save_settings(db, {"welfare_amounts": {str(ent.id): 0}})          # 0 = off
    assert exits.settings_of(db)["welfare_amounts"] == {} and exits.welfare_amount_for(db, t.ravi) == 0


def test_no_welfare_line_on_other_exits_or_when_it_is_off(db):
    t = team(db)
    ent = company(db, t.ravi)
    other = make_employee(db, "Other", manager=t.boss)
    c = exits.start_by_hr(db, t.hr, other, "death", None, TODAY - timedelta(days=1))
    assert all(i["label"] != "Funeral and welfare support" for i in exits.make_settlement(db, c, t.hr, "Now")["items"])
    exits.save_settings(db, {"welfare_amounts": {str(ent.id): 20000}})
    c = exits.start_by_hr(db, t.hr, t.ravi, "retirement", None, TODAY - timedelta(days=1))
    assert all(i["label"] != "Funeral and welfare support" for i in exits.make_settlement(db, c, t.hr, "Now")["items"])


def test_the_labour_office_notice_is_never_published_and_hr_sees_the_country(db):
    from app.routers import documents as doc_routes
    t = team(db)
    company(db, t.ravi)
    c = exits.start_by_hr(db, t.hr, t.ravi, "redundancy", "Line closed", TODAY + timedelta(days=30))
    from app.routers import exits as exit_routes
    api = client(db, {"u": t.hr}, exit_routes.router, doc_routes.router)
    assert api.get(f"/api/exits/{c.id}").json()["india"] is True
    api.post(f"/api/exits/{c.id}/letters/labour_notice")
    doc = letter(db, c.id, "labour_notice")
    r = api.post(f"/api/documents/{doc.id}/publish")
    assert r.status_code == 409 and db.get(Document, doc.id).status == "draft"
    who = client(db, {"u": t.boss})
    assert "india" not in who.get(f"/api/exits/{c.id}").json()
