"""Phase 17 C: retention rules: rejected candidates (files too), unmatched face snapshots, punch photos, people who
left anonymised after 3 years with pay and statutory records kept until 8, the audit log trimmed after 7; a legal
hold skips a person; nothing is removed twice; every removal counted and audited (never the values); the preview.

    pytest tests/test_retention.py -v
"""
from datetime import date, datetime, time, timedelta

import pytest
from fastapi import HTTPException

import app.models.privacy  # noqa: F401  (the tables, before the db fixture's create_all)
from app.models.attendance import AttendanceLog, AttendancePunch
from app.models.audit_log import AuditLog
from app.models.candidate import Candidate
from app.models.compliance import EmployeeLoan, EmployeeStatutory
from app.models.device import FaceAlias, UnmatchedFace
from app.models.location import Location
from app.models.org import EmployeeIdDocument
from app.models.payroll import PayrollRecord
from app.models.preboarding import CandidateFile
from app.models.privacy import LegalHold, RetentionMark
from app.services import preboarding, retention, vault
from test_punches import db, make_employee  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit
TODAY = date(2026, 11, 16)


@pytest.fixture
def files(tmp_path, monkeypatch):
    monkeypatch.setattr(vault, "FILES_DIR", str(tmp_path / "vault"))
    monkeypatch.setattr(preboarding, "FILES_DIR", str(tmp_path / "pre"))
    (tmp_path / "vault").mkdir()
    (tmp_path / "pre").mkdir()
    return tmp_path


def at(d: date) -> datetime:
    return datetime.combine(d, time(9))


def leaver(db, name, left: date, **kw):
    e = make_employee(db, name)
    e.is_active, e.last_working_day = False, left
    e.phone, e.date_of_birth = "+919800011122", date(1985, 3, 4)
    e.address = {"line": "12 Mill Road", "city": "Pune"}
    e.emergency_contact = {"name": "Sita", "phone": "+919800099999"}
    for k, v in kw.items():
        setattr(e, k, v)
    db.add(EmployeeStatutory(employee_id=e.id, uan="100200300400", pan="ABCDE1234F", bank_account="123456789012",
                             bank_ifsc="HDFC0001234", payment_mode="bank"))
    for y, m in ((left.year, left.month), (left.year - 1, left.month)):
        db.add(PayrollRecord(employee_id=e.id, year=y, month=m, status="final", net_salary=1000))
    db.commit()
    return e


def candidate(db, name, status, updated: date, hired=None):
    loc = db.query(Location).first()
    c = Candidate(name=name, phone="+919811100000", location_id=loc.id, designation="Operator",
                  joining_date=updated, status=status, employee_id=hired.id if hired else None)
    db.add(c)
    db.commit()
    c.updated_at = at(updated)
    db.commit()
    return c


# ─────────────────────────────────────────────────────────────── settings

def test_settings_defaults_and_limits(db):
    s = retention.settings_of(db)
    assert s == {"enabled": True, "rejected_candidate_months": 12, "unmatched_face_days": 30, "punch_photo_days": 90,
                 "anonymise_after_years": 3, "pay_records_years": 8, "audit_log_years": 7}
    assert retention.save_settings(db, None, {"punch_photo_days": 60})["punch_photo_days"] == 60
    assert retention.settings_of(db)["punch_photo_days"] == 60
    with pytest.raises(HTTPException) as e:
        retention.save_settings(db, None, {"audit_log_years": 0})
    assert e.value.detail[0]["loc"][-1] == "audit_log_years"
    with pytest.raises(HTTPException):
        retention.save_settings(db, None, {"pay_records_years": 2})      # less than the anonymising (3)


# ─────────────────────────────────────────────────────────────── each rule

def test_rejected_candidates_and_their_files(db, files):
    old = candidate(db, "Old Reject", "dropped", TODAY - timedelta(days=400))
    new = candidate(db, "New Reject", "declined", TODAY - timedelta(days=100))
    hired_emp = make_employee(db, "Hired")
    hired = candidate(db, "Hired", "hired", TODAY - timedelta(days=900), hired=hired_emp)
    open_ = candidate(db, "Open", "offered", TODAY - timedelta(days=900))
    (files / "pre" / "old.pdf").write_bytes(b"x")
    db.add(CandidateFile(candidate_id=old.id, kind="pan_card", name="pan.pdf", stored="old.pdf",
                         content_type="application/pdf", size=1, sha256="0" * 64))
    db.commit()
    out = retention.run_daily(db, TODAY)
    assert out["candidates"] == 1 and out["candidate_files"] == 1
    ids = {c.id for c in db.query(Candidate)}
    assert old.id not in ids and {new.id, hired.id, open_.id} <= ids
    assert not (files / "pre" / "old.pdf").exists() and db.query(CandidateFile).count() == 0
    assert retention.run_daily(db, TODAY)["candidates"] == 0              # nothing twice


def test_unmatched_faces_and_punch_photos(db, files):
    def pic(n):
        (files / n).write_bytes(b"\xff\xd8")
        return str(files / n)
    u_old = UnmatchedFace(email="x@cam", seen_at=at(TODAY - timedelta(days=40)), photo_path=pic("u1.jpg"),
                          created_at=at(TODAY - timedelta(days=40)))
    u_new = UnmatchedFace(email="y@cam", seen_at=at(TODAY - timedelta(days=5)), photo_path=pic("u2.jpg"),
                          created_at=at(TODAY - timedelta(days=5)))
    alice = make_employee(db, "Alice")
    u_linked = UnmatchedFace(email="z@cam", seen_at=at(TODAY - timedelta(days=40)), status="linked",
                             linked_employee_id=alice.id, created_at=at(TODAY - timedelta(days=40)))
    log = AttendanceLog(employee_id=alice.id, date=TODAY - timedelta(days=100))
    db.add_all([u_old, u_new, u_linked, log])
    db.commit()
    p_old = AttendancePunch(employee_id=alice.id, log_id=log.id, punched_at=at(TODAY - timedelta(days=100)), kind="in",
                            source="camera", photo_path=pic("p1.jpg"), created_at=at(TODAY - timedelta(days=100)))
    p_new = AttendancePunch(employee_id=alice.id, log_id=log.id, punched_at=at(TODAY - timedelta(days=10)), kind="out",
                            source="selfie", photo_path=pic("p2.jpg"), created_at=at(TODAY - timedelta(days=10)))
    db.add_all([p_old, p_new])
    db.commit()
    out = retention.run_daily(db, TODAY)
    assert out["unmatched_faces"] == 1 and out["punch_photos"] == 1
    assert {u.email for u in db.query(UnmatchedFace)} == {"y@cam", "z@cam"}
    assert not (files / "u1.jpg").exists() and (files / "u2.jpg").exists()
    db.refresh(p_old)
    db.refresh(p_new)
    assert p_old.photo_path is None and not (files / "p1.jpg").exists()
    assert p_new.photo_path and (files / "p2.jpg").exists()
    assert db.query(AttendancePunch).count() == 2                         # the punch stays, only its picture goes


def test_people_who_left_are_anonymised_keeping_pay(db, files):
    gone = leaver(db, "Ravi Kumar Singh", TODAY - timedelta(days=3 * 365 + 5), employee_code="E100", device_user_id="77")
    recent = leaver(db, "Recent Leaver", TODAY - timedelta(days=2 * 365))
    (files / "vault" / "pp.pdf").write_bytes(b"%PDF")
    db.add(EmployeeIdDocument(employee_id=gone.id, kind="passport", number="P999", file_stored="pp.pdf"))
    db.add(FaceAlias(email="cam-ravi@x", employee_id=gone.id))
    db.commit()
    out = retention.run_daily(db, TODAY)
    assert out["anonymised"] == 1
    db.refresh(gone)
    assert gone.name == "R.K.S." and gone.email == f"anonymised-{gone.id}@no-email.hrms.internal"
    assert gone.phone is None and gone.address is None and gone.emergency_contact is None
    assert gone.date_of_birth is None and gone.device_user_id is None
    assert gone.employee_code == "E100"                                    # the pay records still name the person's code
    st = db.query(EmployeeStatutory).filter_by(employee_id=gone.id).one()
    assert st.bank_account is None and st.bank_ifsc is None and st.uan == "100200300400" and st.pan == "ABCDE1234F"
    assert db.query(PayrollRecord).filter_by(employee_id=gone.id).count() == 2   # kept until 8 years
    assert db.query(EmployeeIdDocument).filter_by(employee_id=gone.id).count() == 0
    assert not (files / "vault" / "pp.pdf").exists() and db.query(FaceAlias).count() == 0
    db.refresh(recent)
    assert recent.name == "Recent Leaver" and recent.phone                  # not yet 3 years
    audit = db.query(AuditLog).filter_by(action="employee_anonymised").one()
    assert audit.resource_id == str(gone.id) and audit.details["counts"]["documents"] == 1
    text = str(audit.details)
    assert "Ravi" not in text and "+9198" not in text and "Mill Road" not in text   # counts only, never values
    run = db.query(AuditLog).filter_by(action="retention_run").one()
    assert run.details["anonymised"] == 1
    # nothing twice
    assert retention.run_daily(db, TODAY)["anonymised"] == 0
    assert db.query(RetentionMark).filter_by(employee_id=gone.id, kind="anonymised").count() == 1
    assert db.query(AuditLog).filter_by(action="employee_anonymised").count() == 1


def test_pay_records_deleted_after_eight_years(db, files):
    old = leaver(db, "Very Old", TODAY - timedelta(days=8 * 365 + 10))
    db.add(EmployeeLoan(employee_id=old.id, amount=1000, instalment=100, start_year=2017, start_month=1))
    db.commit()
    long_serving = leaver(db, "Long Serving", TODAY - timedelta(days=4 * 365))
    db.add(PayrollRecord(employee_id=long_serving.id, year=TODAY.year - 9, month=1, status="final", net_salary=1))
    db.commit()
    out = retention.run_daily(db, TODAY)
    assert out["anonymised"] == 2 and out["pay_records_people"] == 1
    assert db.query(PayrollRecord).filter_by(employee_id=old.id).count() == 0
    assert db.query(EmployeeStatutory).filter_by(employee_id=old.id).count() == 0
    assert db.query(EmployeeLoan).filter_by(employee_id=old.id).count() == 0
    # a payslip past 8 years of someone who left 4 years ago goes; their recent ones stay
    assert db.query(PayrollRecord).filter_by(employee_id=long_serving.id).count() == 2
    assert out["payslips"] == 3
    assert db.query(AuditLog).filter_by(action="pay_records_deleted").count() == 1
    again = retention.run_daily(db, TODAY)
    assert again["pay_records_people"] == 0 and again["payslips"] == 0


def test_legal_hold_skips_the_person(db, files):
    held = leaver(db, "Held Person", TODAY - timedelta(days=9 * 365))
    db.add(LegalHold(employee_id=held.id, reason="Court case"))
    db.add(AuditLog(action="employee_updated", resource_type="employee", resource_id=str(held.id),
                    timestamp=at(TODAY - timedelta(days=8 * 365))))
    db.commit()
    out = retention.run_daily(db, TODAY)
    assert out["anonymised"] == 0 and out["pay_records_people"] == 0 and out["skipped_on_hold"] == 1
    db.refresh(held)
    assert held.name == "Held Person" and db.query(PayrollRecord).filter_by(employee_id=held.id).count() == 2
    assert db.query(AuditLog).filter_by(action="employee_updated").count() == 1   # the held person's history stays
    db.query(LegalHold).update({"active": False})
    db.commit()
    assert retention.run_daily(db, TODAY)["anonymised"] == 1                       # released: done next time


def test_audit_log_trimmed_after_seven_years(db):
    db.add_all([AuditLog(action="old_thing", timestamp=at(TODAY - timedelta(days=7 * 365 + 10))),
                AuditLog(action="newer_thing", timestamp=at(TODAY - timedelta(days=6 * 365)))])
    db.commit()
    out = retention.run_daily(db, TODAY)
    assert out["audit_logs"] == 1
    acts = {a.action for a in db.query(AuditLog)}
    assert "old_thing" not in acts and "newer_thing" in acts and "retention_run" in acts


def test_disabled_does_nothing(db):
    leaver(db, "Gone", TODAY - timedelta(days=5 * 365))
    retention.save_settings(db, None, {"enabled": False})
    assert retention.run_daily(db, TODAY)["disabled"] is True
    assert db.query(RetentionMark).count() == 0


# ─────────────────────────────────────────────────────────────── preview

def test_preview_next_month(db):
    soon = leaver(db, "Soon Due", TODAY - timedelta(days=3 * 365 - 10))      # 3 years in 10 days or so
    later = leaver(db, "Later", TODAY - timedelta(days=2 * 365))
    held = leaver(db, "On Hold", TODAY - timedelta(days=4 * 365))
    db.add(LegalHold(employee_id=held.id, reason="Inspection"))
    candidate(db, "Reject", "expired", TODAY - timedelta(days=350))         # 12 months in about 2 weeks
    db.commit()
    p = retention.preview(db, TODAY)
    names = {x["name"]: x for x in p["anonymise"]}
    assert "Soon Due" in names and "Later" not in names and names["On Hold"]["on_hold"] is True
    assert names["Soon Due"]["due_on"] > TODAY.isoformat()
    assert p["counts"]["anonymise"] == 1 and p["counts"]["on_hold"] == 1 and p["counts"]["candidates"] == 1
    assert p["candidates"][0]["name"] == "Reject"
    # the preview removes nothing, and today's run doesn't touch what is only due next month
    assert retention.run_daily(db, TODAY)["anonymised"] == 0
    db.refresh(soon)
    db.refresh(later)
    assert soon.name == "Soon Due" and db.query(Candidate).count() == 1
