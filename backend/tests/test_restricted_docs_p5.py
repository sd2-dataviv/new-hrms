"""Phase 5 (ONB-04, acceptance 9): a restricted document (vault, a joiner's file, a joiner's signed form) is listed
as "Restricted" with no number or file for HR without the switch; opening, editing or deleting it is refused with a
404 and audited; full HR and a custom role with the switch open it; the person always sees their own; it is never
shared with a manager.

    pytest tests/test_restricted_docs_p5.py -v
"""
from datetime import date, timedelta

import pytest
from fastapi import HTTPException
from starlette.requests import Request

from app.core import access_areas
from app.models.audit_log import AuditLog
from app.models.candidate import Candidate
from app.models.esign import SignRequest
from app.models.location import Location
from app.models.org import EmployeeIdDocument
from app.models.preboarding import CandidateFile
from app.routers import esign as esign_router, org as org_router, preboarding as pb_router, vault as vault_router
from app.services import field_security, vault
from test_hr_access_roles import _person as custom_person, _role as custom_role
from test_punches import db, make_employee  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit


def req(path="/api/x"):
    return Request({"type": "http", "method": "GET", "path": path, "headers": [], "query_string": b"",
                    "client": ("127.0.0.1", 1)})


def people(db):
    full = make_employee(db, "Full", role="admin")
    asst = make_employee(db, "Asst", role="admin")
    asst.hr_role = "assistant"
    pay = make_employee(db, "Pay", role="admin")
    pay.hr_role = "payroll"
    boss = make_employee(db, "Boss", role="manager")
    ravi = make_employee(db, "Ravi", manager=boss)
    db.commit()
    return full, asst, pay, boss, ravi


def police(db, ravi, restricted=True):
    d = EmployeeIdDocument(employee_id=ravi.id, kind="other", number="PCC-778899", notes="Police record",
                           expiry_date=date.today() + timedelta(days=300), status="verified", source="hr",
                           file_stored="x.pdf", file_name="pcc.pdf", file_type="application/pdf", file_size=10,
                           restricted=restricted)
    db.add(d)
    db.commit()
    return d


def blocked_rows(db):
    return db.query(AuditLog).filter_by(action="restricted_document_blocked").all()


def test_who_sees_restricted_documents(db):
    full, asst, pay, boss, ravi = people(db)
    aud = make_employee(db, "Aud", role="admin")
    aud.hr_role = "auditor"
    db.commit()
    with_switch = custom_person(db, "With", custom_role(db, "W", areas={"documents": "view"},
                                                        switches={"sens_restricted": True}))
    without = custom_person(db, "Without", custom_role(db, "WO", areas={"documents": "view"}))
    assert field_security.sees_restricted(full) and field_security.sees_restricted(with_switch)
    for u in (asst, pay, aud, without, boss, ravi):
        assert not field_security.sees_restricted(u)
    assert access_areas.TEMPLATES["full"]["switches"]["sens_restricted"] is True
    assert "sens_restricted" in access_areas.SWITCHES


def test_the_vault_lists_it_but_hides_the_file_and_audits_an_open(db):
    full, asst, pay, boss, ravi = people(db)
    d = police(db, ravi)
    row = vault_router.employee_docs(ravi.id, db, asst)["documents"][0]
    assert row["restricted"] and row["hidden"] and row["file"] is None and row["number"] is None
    assert row["notes"] is None and not row["can_reveal"]
    with pytest.raises(HTTPException) as e:
        vault_router._doc(db, asst, d.id, req())
    assert e.value.status_code == 404
    audit = blocked_rows(db)
    assert len(audit) == 1 and audit[0].details["document_id"] == d.id and audit[0].status == "failure"
    with pytest.raises(HTTPException) as e:                                      # nor its number through Show
        vault_router.reveal_number(d.id, req(), db, asst)
    assert e.value.status_code == 404 and len(blocked_rows(db)) == 2
    assert vault_router._doc(db, full, d.id, req()) is d                         # full HR opens it
    full_row = vault_router.employee_docs(ravi.id, db, full)["documents"][0]
    assert full_row["file"] and not full_row["hidden"]                           # §66 phase 6: masked, audited Show
    assert full_row["number"] == "\u2022" * 4 + "8899" and full_row["can_reveal"]
    assert vault_router._doc(db, ravi, d.id, req()) is d                         # the person: their own
    assert vault.doc_view(d, ravi)["file"] is not None


def test_the_profile_document_routes_follow_the_same_rule(db):
    full, asst, pay, boss, ravi = people(db)
    d = police(db, ravi)
    row = org_router.list_documents(ravi.id, db, asst)[0]
    assert row["hidden"] and row["number"] is None and row["file"] is None and not row["can_reveal"]
    with pytest.raises(HTTPException) as e:
        org_router._doc_or_404(db, d.id, asst, req())
    assert e.value.status_code == 404 and len(blocked_rows(db)) == 1
    with pytest.raises(HTTPException):
        org_router._doc_or_404(db, d.id, pay, req())                            # the payroll role neither
    assert org_router._doc_or_404(db, d.id, full, req()) is d
    assert org_router.list_documents(ravi.id, db, ravi)[0]["number"] == "PCC-778899"


def test_marking_restricted_needs_the_switch_and_stops_sharing(db):
    full, asst, pay, boss, ravi = people(db)
    d = police(db, ravi, restricted=False)
    vault.share(db, full, d, [boss.id])
    assert d.shared_with == [boss.id] and vault.can_see(boss, d)
    with pytest.raises(HTTPException) as e:
        vault.set_restricted(db, asst, d, True)
    assert e.value.status_code == 403
    vault.set_restricted(db, full, d, True)
    assert d.restricted and d.shared_with is None and not vault.can_see(boss, d)
    with pytest.raises(HTTPException) as e:
        vault.share(db, full, d, [boss.id])
    assert e.value.status_code == 409


def test_a_joiners_restricted_file_and_signed_form(db, monkeypatch):
    full, asst, pay, boss, ravi = people(db)
    loc = db.query(Location).first()
    c = Candidate(name="Joiner", phone="+919800000009", location_id=loc.id, designation="Clerk",
                  joining_date=date.today() + timedelta(days=10), status="preboarding")
    db.add(c)
    db.flush()
    f = CandidateFile(candidate_id=c.id, kind="police_rec", name="pcc.pdf", stored="s.pdf",
                      content_type="application/pdf", size=10, sha256="0" * 64, restricted=True)
    db.add(f)
    db.commit()
    assert pb_router._file_view(f, viewer=asst)["hidden"] and not pb_router._file_view(f, viewer=full)["hidden"]
    with pytest.raises(HTTPException) as e:
        pb_router.hr_file(c.id, f.id, req(), db, asst)
    assert e.value.status_code == 404 and blocked_rows(db)[0].details["candidate_id"] == c.id
    sent = []
    monkeypatch.setattr(pb_router.filestore, "send", lambda *a, **k: sent.append(a) or "file")
    assert pb_router.hr_file(c.id, f.id, req(), db, full) == "file" and sent
    r = SignRequest(title="Related-party disclosure", source="template", status="completed", fields={},
                    restricted=True)
    db.add(r)
    db.commit()
    with pytest.raises(HTTPException) as e:
        esign_router._open_file(db, r.id, asst, req())
    assert e.value.status_code == 404
    assert esign_router._open_file(db, r.id, full, req()) is r
