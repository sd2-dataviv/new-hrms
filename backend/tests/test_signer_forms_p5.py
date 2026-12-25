"""Phase 5 (ONB-03, acceptance 8): an e-sign template's signer fields are filled in by the signer (a related-party
disclosure); a joiner's document set can hold such a form: it is sent with the pre-boarding link, signed with its
answers (kept with the template version), counted as done, and filed in the person's vault at hire.

    pytest tests/test_signer_forms_p5.py -v
"""
from datetime import date, timedelta

import pytest
from fastapi import HTTPException
from starlette.exceptions import HTTPException as HttpError

import app.models  # noqa: F401
from app.models.esign import SignRequest
from app.models.journey import JourneyStep, JourneyTemplate
from app.models.org import EmployeeIdDocument
from app.models.preboarding import JoinerDocument
from app.services import candidates as cand, esign, joiner_documents, preboarding, signer_forms, vault
from signing import SIG
from test_preboarding import setup
from test_punches import db, make_employee  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit
PNG = cand.drawing_bytes(SIG)
HTML = ("<h2>Related-party disclosure</h2><p>I, {{name}}, declare:</p>"
        "<p>Relatives working here: {{relatives}}</p><p>Outside business: {{outside_business}}</p>"
        "<p>Since: {{since}}</p><p>{{signature:1}}</p>")
ASKED = [{"key": "relatives", "label": "Relatives working here", "kind": "long"},
         {"key": "outside_business", "label": "Do you run an outside business?", "kind": "yes_no"},
         {"key": "since", "label": "Since", "kind": "date", "required": False}]


@pytest.fixture(autouse=True)
def dirs(monkeypatch, tmp_path):
    import app.routers.documents as docs
    monkeypatch.setattr(esign, "DIR", str(tmp_path / "esign"))
    monkeypatch.setattr(docs, "DOCS_DIR", str(tmp_path / "docs"))
    monkeypatch.setattr(esign.settings, "COMPANY_ADDRESS", "4th Floor, Test Towers, Pune")
    monkeypatch.setattr(preboarding, "FILES_DIR", str(tmp_path / "pre"))
    monkeypatch.setattr(vault, "FILES_DIR", str(tmp_path / "vault"))


def template(db, hr):
    return esign.save_template(db, hr, {"name": "Related-party disclosure", "kind": "other", "html": HTML,
                                        "signer_fields": ASKED})


def test_signer_fields_are_checked_and_versioned(db):
    hr = make_employee(db, "Hr", role="admin")
    with pytest.raises(HTTPException):
        esign.save_template(db, hr, {"name": "Bad", "html": HTML, "signer_fields": [{"key": "nowhere"}]})
    with pytest.raises(HTTPException):
        esign.save_template(db, hr, {"name": "Bad", "html": HTML, "signer_fields": [{"key": "relatives", "kind": "photo"}]})
    db.rollback()
    t = template(db, hr)
    view = esign.template_view(t)
    assert [f["key"] for f in view["signer_fields"]] == ["relatives", "outside_business", "since"]
    assert "relatives" not in view["typed_fields"]                       # HR never types them
    v = t.version
    esign.save_template(db, hr, {"signer_fields": ASKED[:2]}, t)
    assert t.version == v + 1                                            # what the signer fills changed


def test_the_joiner_fills_and_signs_the_form_in_their_set(db):
    hr, boss, c = setup(db)
    c.created_by = hr.id
    db.commit()
    t = template(db, hr)
    tpl = JourneyTemplate(kind="onboarding", name="Plant", documents=[
        {"key": "disclosure", "label": "Related-party disclosure", "due_days": 0, "restricted": True,
         "form_template_id": t.id}],
        conditions={"location_id": c.location_id, "pay_basis": "daily", "employment_type": "full_time"})
    tpl.steps = [JourneyStep(sort=1, title="Buddy", owner="manager", offset_days=-1, type="checklist", config={})]
    db.add(tpl)
    db.commit()
    preboarding.send_link(db, c, "https://hr.example")
    row = db.query(JoinerDocument).filter_by(candidate_id=c.id, key="disclosure").one()
    r = db.get(SignRequest, row.sign_request_id)
    assert r.status == "sent" and r.restricted and r.template_version == t.version
    assert [f["key"] for f in r.signer_fields] == ["relatives", "outside_business", "since"]
    assert signer_forms.link_for(db, row, "https://hr.example").startswith("https://hr.example/sign/")
    assert "disclosure" not in preboarding.required_docs(db, c)          # a form, not an upload
    assert any(x == "Sign: Related-party disclosure" for x in preboarding.readiness(db, c)["todo"])
    s = esign.answerer(r)
    assert s.candidate_id == c.id
    with pytest.raises(HttpError) as e:                                  # the questions come first
        esign.sign(db, r, s, c.name, PNG, ip="1.2.3.4", agent="t", verified_by="code_phone", verified_at=None,
                   base="https://hr.example", answers={"relatives": "None"})
    assert e.value.status_code == 422
    db.rollback()
    r = db.get(SignRequest, row.sign_request_id)
    s = esign.answerer(r)
    esign.sign(db, r, s, c.name, PNG, ip="1.2.3.4", agent="t", verified_by="code_phone", verified_at=None,
               base="https://hr.example", answers={"relatives": "My cousin in Stores", "outside_business": "no"})
    db.refresh(row)
    assert r.status == "completed" and row.status == "verified"
    assert s.answers == {"relatives": "My cousin in Stores", "outside_business": "no"}
    assert "My cousin in Stores" in esign.record_html(db, r) and "No" in esign.fill(db, r)
    assert not any(x.startswith("Sign:") for x in preboarding.readiness(db, c)["todo"])
    emp = make_employee(db, "Ravi Kumar")
    c.employee_id = emp.id
    signer_forms.at_hire(db, c, emp)
    db.commit()
    doc = db.get(EmployeeIdDocument, row.vault_document_id)
    assert doc.employee_id == emp.id and doc.kind == "other" and doc.restricted and doc.status == "verified"
    signer_forms.at_hire(db, c, emp)                                     # never filed twice
    assert db.query(EmployeeIdDocument).filter_by(employee_id=emp.id).count() == 1


def test_the_form_request_lasts_until_its_due_day_and_moves_with_the_joining_day(db):
    hr, boss, c = setup(db)
    c.created_by, c.joining_date = hr.id, date.today() + timedelta(days=40)
    db.commit()
    t = template(db, hr)
    tpl = JourneyTemplate(kind="onboarding", name="Plant", documents=[
        {"key": "disclosure", "label": "Disclosure", "due_days": 0, "form_template_id": t.id}],
        conditions={"location_id": c.location_id, "pay_basis": "daily", "employment_type": "full_time"})
    tpl.steps = [JourneyStep(sort=1, title="Buddy", owner="manager", offset_days=-1, type="checklist", config={})]
    db.add(tpl)
    db.commit()
    preboarding.send_link(db, c, "https://hr.example")
    row = db.query(JoinerDocument).filter_by(candidate_id=c.id, key="disclosure").one()
    r = db.get(SignRequest, row.sign_request_id)
    assert r.expires_at == signer_forms.sign_by(db, c, c.joining_date)  # the due day, not 14 days from today
    c.joining_date += timedelta(days=30)                                 # postponed
    db.commit()
    joiner_documents.refit(db, c)
    db.commit()
    db.refresh(r)
    assert row.due_date == c.joining_date and r.expires_at == signer_forms.sign_by(db, c, c.joining_date)
    assert all(x.expires_at > r.expires_at for s in r.signers for x in s.links if x.revoked_at is None)


def test_a_missing_form_template_leaves_the_row_to_hr(db):
    hr, boss, c = setup(db)
    tpl = JourneyTemplate(kind="onboarding", name="Plant", documents=[
        {"key": "disclosure", "label": "Disclosure", "due_days": 0, "form_template_id": 999}],
        conditions={"location_id": c.location_id, "pay_basis": "daily", "employment_type": "full_time"})
    db.add(tpl)
    db.commit()
    preboarding.send_link(db, c, "https://hr.example")
    row = db.query(JoinerDocument).filter_by(candidate_id=c.id, key="disclosure").one()
    assert row.sign_request_id is None and row.status == "missing"
    assert "disclosure" in preboarding.required_docs(db, c)              # then it is owed as an upload
    joiner_documents.waive(db, hr, c, "disclosure", "Signed on paper")
    assert db.get(JoinerDocument, row.id).status == "waived"
    _ = timedelta


def test_a_form_in_a_set_needs_nothing_typed_by_hr_and_one_signer(db):
    hr = make_employee(db, "Hr", role="admin")
    ok = template(db, hr)
    joiner_documents.check_forms(db, [{"form_template_id": ok.id}])
    typed = esign.save_template(db, hr, {"name": "Typed", "html": "<p>{{name}} {{bonus}}</p>{{signature:1}}"})
    two = esign.save_template(db, hr, {"name": "Two", "html": "<p>{{name}}</p>{{signature:1}}{{signature:2}}"})
    for t in (typed, two):
        with pytest.raises(HTTPException):
            joiner_documents.check_forms(db, [{"form_template_id": t.id}])
    with pytest.raises(HTTPException):
        joiner_documents.check_forms(db, [{"form_template_id": 999}])
