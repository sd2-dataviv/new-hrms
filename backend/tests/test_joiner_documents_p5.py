"""Phase 5 (ONB-02, acceptance 1 and 2): the documents a joiner owes, from the onboarding template's set (else the
country list), each with a due date from the joining day; an overdue required one blocks Ready to Join until it is
sent or HR waives it; reminders every 3 days; what is still owed at Day 1 is sent from My Documents.

    pytest tests/test_joiner_documents_p5.py -v
"""
from datetime import date, datetime, timedelta

import pytest
from starlette.exceptions import HTTPException as HttpError

from app.models.audit_log import AuditLog
from app.models.candidate import Candidate
from app.models.journey import JourneyStep, JourneyTemplate
from app.models.messaging import MessageLog
from app.models.notification import Notification
from app.models.org import EmployeeIdDocument
from app.models.preboarding import CandidateFile, JoinerDocument
from app.services import hiring, joiner_documents as svc, org_scope, preboarding, vault
from test_org_scope import org  # noqa: F401  (fixture)
from test_preboarding import jpeg, setup
from test_punches import db, make_employee  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit
TODAY = date.today()
BASE = "https://hr.example"


@pytest.fixture(autouse=True)
def files(monkeypatch, tmp_path):
    monkeypatch.setattr(preboarding, "FILES_DIR", str(tmp_path / "pre"))
    monkeypatch.setattr(vault, "FILES_DIR", str(tmp_path / "vault"))


def sales_set(db, c, items=None):
    t = JourneyTemplate(kind="onboarding", name="Company A, Sales",
                        conditions={"location_id": c.location_id, "pay_basis": "daily",
                                    "employment_type": "full_time"},          # beats the starter templates
                        documents=items or [
                            {"key": "pan_card", "label": "PAN card", "due_days": -3},
                            {"key": "police_rec", "label": "Police record", "due_days": 42, "restricted": True,
                             "vault_kind": "police_verification"},
                            {"key": "relieving", "label": "Relieving letter", "due_days": 0, "required": False}])
    t.steps = [JourneyStep(sort=1, title="Buddy", owner="manager", offset_days=-1, type="checklist", config={})]
    db.add(t)
    db.commit()
    return t


def by_key(db, c):
    return {r.key: r for r in db.query(JoinerDocument).filter_by(candidate_id=c.id)}


def test_no_set_keeps_the_country_list_due_on_the_joining_day(db):
    hr, boss, c = setup(db)
    preboarding.send_link(db, c, BASE)
    rows = by_key(db, c)
    assert sorted(rows) == ["aadhaar_masked", "pan_card", "photo"]
    assert all(r.required and r.due_date == c.joining_date and r.status == "missing" for r in rows.values())
    assert sorted(preboarding.required_docs(db, c)) == ["aadhaar_masked", "pan_card", "photo"]
    preboarding.send_link(db, c, BASE)                                    # sent again: the same rows
    assert len(by_key(db, c)) == 3


def test_the_set_gives_exactly_its_items_and_their_due_dates(db):
    hr, boss, c = setup(db)
    sales_set(db, c)
    preboarding.send_link(db, c, BASE)
    rows = by_key(db, c)
    assert sorted(rows) == ["pan_card", "police_rec", "relieving"]
    assert rows["pan_card"].due_date == c.joining_date - timedelta(days=3)
    assert rows["police_rec"].due_date == c.joining_date + timedelta(days=42) and rows["police_rec"].restricted
    assert not rows["relieving"].required
    assert preboarding.required_docs(db, c) == ["pan_card"]               # due by Day 1 and required
    f = preboarding.add_file(db, c, "police_rec", None, "pcc.jpg", jpeg())  # the set's own key is accepted
    assert f.restricted and by_key(db, c)["police_rec"].status == "uploaded"
    with pytest.raises(HttpError):
        preboarding.add_file(db, c, "spaceship", None, "x.jpg", jpeg())
    preboarding.remove_file(db, c, f.id)
    assert by_key(db, c)["police_rec"].status == "missing"
    public = {d["key"]: d for d in preboarding_form(db, c)}
    assert public["police_rec"]["after_joining"] and "restricted" not in public["police_rec"]


def preboarding_form(db, c):
    from app.routers import preboarding as router
    return router._form(db, c, masked=False)["documents"]


def test_section_checks_move_the_rows(db):
    hr, boss, c = setup(db)
    preboarding.send_link(db, c, BASE)
    for kind in ("photo", "pan_card", "aadhaar_masked"):
        preboarding.add_file(db, c, kind, None, f"{kind}.jpg", jpeg())
    preboarding.send_back(db, c, "documents", "The PAN photo is blurred", hr)
    assert {r.status for r in by_key(db, c).values()} == {"returned"}
    assert by_key(db, c)["pan_card"].note == "The PAN photo is blurred"
    preboarding.add_file(db, c, "pan_card", None, "pan2.jpg", jpeg())
    assert by_key(db, c)["pan_card"].status == "uploaded"


def test_an_overdue_required_document_blocks_ready_until_waived(db):
    hr, boss, c = setup(db)
    preboarding.send_link(db, c, BASE)
    late = by_key(db, c)["photo"]
    late.due_date = TODAY - timedelta(days=2)
    db.commit()
    r = preboarding.readiness(db, c)
    assert not r["ready"] and not r["documents_due"] and any(t.startswith("Overdue: Photo") for t in r["todo"])
    with pytest.raises(HttpError):
        svc.waive(db, hr, c, "photo", "no")
    db.rollback()
    svc.waive(db, hr, c, "photo", "Photo taken at the gate on Day 1")
    assert by_key(db, c)["photo"].status == "waived" and "photo" not in preboarding.required_docs(db, c)
    assert preboarding.readiness(db, c)["documents_due"]
    assert db.query(AuditLog).filter_by(action="joiner_document_waived").count() == 1
    with pytest.raises(HttpError) as e:
        svc.waive(db, hr, c, "photo", "again")
    assert e.value.status_code == 409


def test_reminders_every_three_days_and_a_ready_joiner_goes_back(db):
    hr, boss, c = setup(db)
    preboarding.send_link(db, c, BASE)
    late = by_key(db, c)["pan_card"]
    late.due_date = TODAY - timedelta(days=1)
    c.status = "ready"
    db.commit()
    out = svc.run_daily(db)
    assert out == {"reminders": 1, "back_from_ready": 1}
    db.refresh(c)
    assert c.status == "preboarding"
    sms = db.query(MessageLog).filter_by(candidate_id=c.id, event="hr_message").all()
    assert len(sms) == 1 and "PAN card" in sms[0].body
    assert db.query(Notification).filter_by(employee_id=hr.id, title="Joiner documents overdue").count() == 1
    assert svc.run_daily(db)["reminders"] == 0                            # not again within 3 days
    late.reminded_at = datetime.utcnow() - timedelta(days=4)
    db.commit()
    assert svc.run_daily(db)["reminders"] == 1


def test_postponing_moves_the_due_dates(db):
    hr, boss, c = setup(db)
    sales_set(db, c)
    preboarding.send_link(db, c, BASE)
    c.status = "preboarding"
    db.commit()
    hiring.postpone(db, c, c.joining_date + timedelta(days=7), "Notice period", hr)
    assert by_key(db, c)["police_rec"].due_date == c.joining_date + timedelta(days=42)


def test_what_is_still_owed_at_day_one_is_sent_from_my_documents(db):
    hr, boss, c = setup(db)
    sales_set(db, c)
    preboarding.send_link(db, c, BASE)
    emp = make_employee(db, "Ravi Kumar")
    svc.at_hire(db, c, emp)
    c.employee_id, c.status = emp.id, "hired"
    db.commit()
    owed = {d["key"]: d for d in vault.mine(db, emp)["to_send"]}
    assert "police_rec" in owed and owed["police_rec"]["due_date"] == str(c.joining_date + timedelta(days=42))
    row = svc.owed_row(db, emp, "police_rec")
    with pytest.raises(HttpError):
        svc.owed_row(db, emp, "spaceship")
    doc = vault.add_mine(db, emp, {"kind": "police_verification"}, "pcc.jpg", jpeg())
    svc.on_vault_upload(db, row, doc)
    db.commit()
    assert doc.restricted and row.status == "uploaded" and row.vault_document_id == doc.id
    vault.reject(db, hr, doc, "Not attested")
    assert row.status == "returned" and row.note == "Not attested"
    doc2 = vault.add_mine(db, emp, {"kind": "police_verification"}, "pcc2.jpg", jpeg())
    svc.on_vault_upload(db, row, doc2)
    vault.verify(db, hr, doc2)
    assert row.status == "verified" and "police_rec" not in {d["key"] for d in vault.mine(db, emp)["to_send"]}


def test_a_joiner_added_by_hand_gets_the_set_when_hr_sends_the_link(db):
    hr, boss, c = setup(db)
    sales_set(db, c)
    c.status = "accepted"                                                 # no offer: HR added them and sends the link
    db.commit()
    preboarding.send_link(db, c, BASE)
    assert sorted(by_key(db, c)) == ["pan_card", "police_rec", "relieving"]


def test_company_scoped_hr_sees_the_joiners_documents_of_their_sites(org):  # noqa: F811
    db = org.db
    pune = Candidate(name="New Pune", phone="+919800000001", location_id=org.pune.id, designation="Welder",
                     joining_date=TODAY + timedelta(days=10), status="accepted")
    dubai = Candidate(name="New Dubai", phone="+971500000001", location_id=org.dubai.id, designation="Packer",
                      joining_date=TODAY + timedelta(days=10), status="accepted")
    db.add_all([pune, dubai])
    db.flush()
    for c in (pune, dubai):
        db.add(JoinerDocument(candidate_id=c.id, key="photo", label="Photo", due_date=c.joining_date))
    db.commit()
    org_scope.apply(db, org.uae_hr)
    try:
        assert [r.candidate_id for r in db.query(JoinerDocument).all()] == [dubai.id]   # before Day 1 too
    finally:
        db.info.pop(org_scope.SCOPE_KEY, None)


def test_two_owed_documents_of_one_vault_kind_both_stay_current(db):
    hr, boss, c = setup(db)
    preboarding.send_link(db, c, BASE)                                    # PAN and Aadhaar: both "national_id"
    emp = make_employee(db, "Ravi Kumar")
    svc.at_hire(db, c, emp)
    db.commit()
    pan, aadhaar = svc.owed_row(db, emp, "pan_card"), svc.owed_row(db, emp, "aadhaar_masked")
    d1 = vault.add_mine(db, emp, {"kind": "national_id"}, "pan.jpg", jpeg(), owed=True)
    svc.on_vault_upload(db, pan, d1)
    d2 = vault.add_mine(db, emp, {"kind": "national_id"}, "aadhaar.jpg", jpeg(), owed=True)
    svc.on_vault_upload(db, aadhaar, d2)
    db.commit()
    db.refresh(d1)
    assert not d1.superseded and not d2.superseded
    vault.reject(db, hr, d1, "Blurred")
    again = vault.add_mine(db, emp, {"kind": "national_id"}, "pan2.jpg", jpeg(), owed=True,
                           owed_prev=pan.vault_document_id)               # its own earlier copy is replaced
    db.refresh(d1)
    db.refresh(d2)
    assert d1.superseded and not d2.superseded and not again.superseded
