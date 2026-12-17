"""Phase 11 C: pre-boarding (sections, files and faces, HR checks, BGV, appointment, ready).

    pytest tests/test_preboarding.py -v
"""
import io
import os
from datetime import date, timedelta

import pytest
from fastapi import HTTPException
from PIL import Image

from app.core.errors import AppError
from app.models.candidate import Candidate
from app.models.journey import Journey, JourneyStep, JourneyTemplate
from app.models.location import Location
from app.models.messaging import MessageLog
from app.models.org import LegalEntity
from app.models.preboarding import CandidateFile
from app.services import candidates as cands
from app.services import face_model, journeys, signatories
from app.services import preboarding as svc
from signing import SIG, signatory
from test_punches import db, make_employee  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit
PERSONAL = {"name_as_id": "Ravi Kumar", "dob": "1998-04-21", "gender": "male", "marital": "single",
            "father_or_spouse": "Mohan Kumar", "address": "12 MG Road, Shivaji Nagar", "city": "Pune",
            "state": "Maharashtra", "postal_code": "411005", "emergency_name": "Sita Kumar",
            "emergency_relation": "Mother", "emergency_phone": "+919800000002"}


def setup(db, country="IN"):
    hr = make_employee(db, "Hr", role="admin")
    boss = make_employee(db, "Boss", role="manager")
    loc = Location(name=f"Site {country}", timezone="Asia/Kolkata")
    if country != "IN":
        ent = LegalEntity(name=f"Co {country}", country=country, currency="AED", timezone="Asia/Dubai", weekend_days=[5, 6],
                          payroll_pack="uae", registration={}, rules={})
        db.add(ent)
        db.flush()
        loc.entity_id = ent.id
    db.add(loc)
    db.commit()
    c = Candidate(name="Ravi Kumar", phone="+919800000001", location_id=loc.id, designation="Welder", pay_basis="daily",
                  pay_rate=650, joining_date=date.today() + timedelta(days=10), reporting_manager_id=boss.id,
                  status="accepted")
    db.add(c)
    db.commit()
    return hr, boss, c


def jpeg(w=640, h=640, light=140):
    buf = io.BytesIO()
    Image.new("RGB", (w, h), (light, light, light)).save(buf, "JPEG")
    return buf.getvalue()


def faces_are(monkeypatch, *faces):
    monkeypatch.setattr(face_model, "recognize", lambda db, image: {"faces": list(faces)})


def errs(e):
    return {".".join(str(p) for p in x["loc"][1:]): x["msg"] for x in e.value.detail}


def test_each_section_is_checked_and_says_every_problem(db):
    hr, boss, c = setup(db)
    with pytest.raises(HTTPException) as e:
        svc.check_section(db, c, "personal", {**PERSONAL, "dob": str(date.today() - timedelta(days=365 * 16)),
                                              "postal_code": "41100", "emergency_phone": c.phone})
    got = errs(e)
    assert {"dob", "postal_code", "emergency_phone"} <= set(got) and "18" in got["dob"]
    assert svc.check_section(db, c, "personal", PERSONAL)["dob"] == "1998-04-21"
    with pytest.raises(HTTPException) as e:
        svc.check_section(db, c, "bank", {"holder": "Ravi Kumar", "account_number": "12345678901",
                                          "account_number_again": "12345678900", "ifsc": "SBIN1001234"})
    assert set(errs(e)) == {"account_number_again", "ifsc"}
    with pytest.raises(HTTPException) as e:
        svc.check_section(db, c, "ids", {"pan": "ABCDE1234F", "aadhaar_last4": "1234 5678 9012"})
    assert "never keep the full number" in errs(e)["aadhaar_last4"]
    assert svc.check_section(db, c, "ids", {"pan": "abcde1234f", "aadhaar_last4": "9012"})["pan"] == "ABCDE1234F"
    with pytest.raises(HTTPException) as e:
        svc.check_section(db, c, "nominees", {"nominees": [{"name": "Sita", "relation": "Mother", "share": 60},
                                                           {"name": "Mohan", "relation": "Father", "share": 30}]})
    assert "90" in errs(e)["nominees"]


def test_gulf_bank_and_ids(db):
    hr, boss, c = setup(db, "AE")
    assert svc.iban_ok("AE070331234567890123456") and not svc.iban_ok("AE070331234567890123457")
    with pytest.raises(HTTPException) as e:
        svc.check_section(db, c, "bank", {"holder": "Ravi", "iban": "GB82WEST12345698765432", "bank_name": "ENBD"})
    assert "starts with AE" in errs(e)["iban"]
    assert svc.check_section(db, c, "bank", {"holder": "Ravi Kumar", "iban": "AE07 0331 2345 6789 0123 456",
                                             "bank_name": "ENBD"})["iban"] == "AE070331234567890123456"
    with pytest.raises(HTTPException) as e:
        svc.check_section(db, c, "ids", {"passport_no": "N1234567", "passport_expiry": str(date.today()),
                                         "national_id": "123"})
    assert {"passport_expiry", "national_id"} <= set(errs(e))
    assert svc.required_docs(db, c) == ["photo", "passport"]


def test_files_and_the_face_check(db, monkeypatch):
    hr, boss, c = setup(db)
    with pytest.raises(HTTPException) as e:
        svc.add_file(db, c, "pan_card", None, "pan.exe", b"MZ\x90\x00")
    assert e.value.status_code == 415
    with pytest.raises(HTTPException) as e:
        svc.add_file(db, c, "face", 1, "f.pdf", b"%PDF-1.4")
    assert e.value.status_code == 415                                            # a face must be a photo
    faces_are(monkeypatch)
    assert svc.add_file(db, c, "face", 1, "a.jpg", jpeg()).check["reason"].startswith("No face")
    assert "too dark" in svc.add_file(db, c, "face", 1, "a.jpg", jpeg(light=20)).check["reason"]
    assert "too small" in svc.add_file(db, c, "face", 1, "a.jpg", jpeg(200, 200)).check["reason"]
    faces_are(monkeypatch, {"label": "x"}, {"label": "y"})
    assert "More than one" in svc.add_file(db, c, "face", 1, "a.jpg", jpeg()).check["reason"]
    faces_are(monkeypatch, {"label": "old@x.test", "recognised": True, "score": 0.91,
                            "employee": {"name": "Gopal"}})
    assert "already registered here (as Gopal)" in svc.add_file(db, c, "face", 1, "a.jpg", jpeg()).check["reason"]
    faces_are(monkeypatch, {"label": "Unknown", "recognised": False, "score": 0.2, "box": [100, 100, 400, 420],
                            "liveness": {"score": 0.97, "real": True}})
    for slot in (1, 2, 3):
        assert svc.add_file(db, c, "face", slot, "a.jpg", jpeg()).check["ok"] is True
    assert db.query(CandidateFile).filter_by(candidate_id=c.id, kind="face").count() == 3    # one per slot
    pb = svc.get(db, c)
    assert pb.sections["faces"]["status"] == "filled" and pb.sections.get("documents", {}).get("status") != "filled"
    monkeypatch.setattr(face_model, "recognize", lambda db, image: (_ for _ in ()).throw(RuntimeError("down")))
    assert svc.add_file(db, c, "face", 1, "a.jpg", jpeg()).check["ok"] is None              # kept; HR checks it
    for f in svc.files(db, c):
        svc._remove_stored(f)


def fill_all(db, c, monkeypatch):
    svc.save_section(db, c, "personal", PERSONAL)
    svc.save_section(db, c, "bank", {"holder": "Ravi Kumar", "account_number": "123456789012",
                                     "account_number_again": "123456789012", "ifsc": "SBIN0001234"})
    svc.save_section(db, c, "ids", {"pan": "ABCDE1234F", "aadhaar_last4": "9012"})
    svc.save_section(db, c, "nominees", {"nominees": [{"name": "Sita Kumar", "relation": "Mother", "share": 100}]})
    svc.save_section(db, c, "consent", {"accepted": True, "whatsapp_opt_in": True})
    for kind in ("photo", "pan_card", "aadhaar_masked"):
        svc.add_file(db, c, kind, None, f"{kind}.jpg", jpeg())
    faces_are(monkeypatch, {"label": "Unknown", "recognised": False, "score": 0.1})
    for slot in (1, 2, 3):
        svc.add_file(db, c, "face", slot, "f.jpg", jpeg())


def test_submit_check_send_back_and_ready(db, monkeypatch):
    hr, boss, c = setup(db)
    with pytest.raises(HTTPException) as e:
        svc.submit(db, c)
    assert e.value.status_code == 409 and "personal" in e.value.detail
    fill_all(db, c, monkeypatch)
    svc.submit(db, c)
    assert c.status == "preboarding"
    with pytest.raises(HTTPException) as e:
        svc.save_section(db, c, "bank", {})                                      # sent: being checked
    assert e.value.status_code == 409
    svc.send_back(db, c, "bank", "The IFSC is of another branch", hr)
    msg = db.query(MessageLog).filter_by(candidate_id=c.id, event="preboarding_fix").one()
    assert "IFSC is of another branch" in msg.body
    svc.save_section(db, c, "bank", {"holder": "Ravi Kumar", "account_number": "123456789012",
                                     "account_number_again": "123456789012", "ifsc": "HDFC0001234"})
    svc.submit(db, c)
    for k in svc.enabled(db):
        svc.verify(db, c, k, hr)
    with pytest.raises(HTTPException):
        svc.save_section(db, c, "personal", PERSONAL)                            # verified: locked
    r = svc.readiness(db, c)
    assert r["sections"] and not r["bgv"] and not r["ready"]
    sid = signatory(db, c, hr)
    with pytest.raises(AppError) as e:                                           # 48 B2: the check comes first
        svc.prepare_appointment(db, c, hr, sid)
    assert e.value.status_code == 409 and "background check" in e.value.detail
    with pytest.raises(HTTPException) as e:                                      # a reason alone is not enough
        svc.set_bgv(db, c, "discrepancy", "Old employer not reachable", "Plant head approved", hr)
    assert [x["loc"][-1] for x in e.value.detail] == ["risk_owner_id", "support_note"]
    svc.set_bgv(db, c, "discrepancy", "Old employer not reachable", "Plant head approved", hr, hr.id, "Mail of 3 Dec")
    o = svc.prepare_appointment(db, c, hr, sid)
    with pytest.raises(AppError):                                                # not signed by the company yet
        svc.send_appointment(db, c, hr, "https://hr.example")
    assert svc.appointment(c) is None and "background check is not clear" in signatories.override_text(db, o)
    signatories.sign(db, o, hr, cands.drawing_bytes(SIG))
    svc.send_appointment(db, c, hr, "https://hr.example")
    assert o.kind == "appointment" and cands.current_offer(c) is None            # not the job offer
    l = cands.link(db, db.query(MessageLog).filter_by(candidate_id=c.id, event="appointment_ready")
                   .one().body.rsplit("/", 1)[1], "preboarding")
    with pytest.raises(HTTPException):
        svc.sign_appointment(db, l, "Ravi", None, None)
    svc.sign_appointment(db, l, "Ravi Kumar", "1.2.3.4", "test")
    assert o.signature["countersigned_name"] == hr.name                          # the company signed first
    with pytest.raises(HTTPException):
        svc.countersign(db, c, hr)
    assert c.status == "ready" and svc.readiness(db, c)["ready"]
    os.remove(os.path.join(cands.OFFERS_DIR, o.pdf_file))
    for f in svc.files(db, c):
        svc._remove_stored(f)


def test_an_accepted_offer_starts_the_link_and_the_journey(db):
    hr, boss, c = setup(db)
    t = JourneyTemplate(kind="onboarding", name="Plant", conditions={"location_id": c.location_id, "pay_basis": "daily",
                                                                      "employment_type": "full_time"})   # beats the starters
    t.steps = [JourneyStep(sort=1, title="Buddy", owner="manager", offset_days=-3, type="checklist", config={}),
               JourneyStep(sort=2, title="Kit", owner="hr", offset_days=-2, type="issue_ppe",
                           config={"items": [{"item": "Safety shoes"}]}),
               JourneyStep(sort=3, title="Rules", owner="employee", offset_days=0, type="acknowledge", config={})]
    db.add(t)
    db.commit()
    out = svc.start(db, c, "https://hr.example")
    assert out["link"].startswith("https://hr.example/join/") and out["message"] == "test"
    j = db.get(Journey, out["journey_id"])
    assert j.candidate_id == c.id and j.employee_id is None and j.subject_name == "Ravi Kumar"
    buddy, kit, rules = j.tasks
    assert buddy.assignee_id == boss.id and rules.assignee_id is None            # their own step waits for Day 1
    journeys.complete(db, buddy, boss)
    journeys.complete(db, kit, hr, values={"sizes": {"Safety shoes": "9"}})
    assert kit.evidence["prepared"] == [{"item": "Safety shoes", "size": "9", "quantity": 1}]
    with pytest.raises(HTTPException) as e:
        journeys.complete(db, rules, hr)
    assert e.value.status_code == 409
    assert svc.start(db, c, "https://hr.example").get("journey_id") is None    # one journey only
    # postponed by 60 days: the pre-boarding link stays open until 30 days after the new day
    from app.models.candidate import CandidateLink
    c.joining_date = c.joining_date + timedelta(days=60)
    assert svc.extend_links(db, c) == 1
    db.commit()
    live = db.query(CandidateLink).filter_by(candidate_id=c.id, purpose="preboarding", revoked_at=None).one()
    assert live.expires_at.date() == c.joining_date + timedelta(days=30)
    assert j.template_name == "Plant"
