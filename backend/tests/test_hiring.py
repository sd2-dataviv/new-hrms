"""Phase 11 D: Day 1. The code series, the hire (one transaction, then follow-ups that
never undo it), postponing, the 00:05 job, the induction punch flag and payroll from
the joining day."""
import json
from datetime import date, datetime, time, timedelta

import pytest
from fastapi import HTTPException

from app.models.attendance import AttendanceLog
from app.models.candidate import Candidate
from app.models.compliance import EmployeeStatutory
from app.models.department import Department
from app.models.employee import Employee
from app.models.hiring import EmployeeCodeSeries
from app.models.imports import ImportBatch
from app.models.journey import Journey, JourneyTask
from app.models.location import Location
from app.models.org import EmployeeIdDocument, LegalEntity
from app.models.preboarding import Preboarding
from app.models.shift import ShiftAssignment
from app.models.shopfloor import PPEIssue
from app.services import face_model, hiring, secretbox
from app.services.attendance_punch import induction_pending
from test_punches import db, make_employee  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit
TODAY = date.today()


def setup(db, series=True, joining=None, **cand):
    hr = make_employee(db, "Hr", role="admin")
    boss = make_employee(db, "Boss", role="manager")
    boss.employee_code = "B-1"
    ent = LegalEntity(name="Acme India", country="IN", currency="INR", timezone="Asia/Kolkata", weekend_days=[6],
                      payroll_pack="india", registration={}, rules={})
    db.add(ent)
    db.flush()
    loc = Location(name="Pune Plant", timezone="Asia/Kolkata", entity_id=ent.id, is_active=True)
    db.add(loc)
    db.flush()
    db.add(Department(name="Fabrication", is_active=True))     # 37 B3: hiring uses the department list
    if series:
        db.add(EmployeeCodeSeries(entity_id=ent.id, prefix="PN", with_year=True, digits=4, next_seq=1, year=TODAY.year))
    c = Candidate(name="Ravi Kumar", phone="+919800000001", location_id=loc.id, designation="Welder",
                  department="Fabrication", pay_basis="daily", pay_rate=650, employment_type="full_time",
                  joining_date=joining or TODAY, reporting_manager_id=boss.id, language="hi", status="ready", **cand)
    db.add(c)
    db.flush()
    db.add(Preboarding(candidate_id=c.id, sections={}, data={
        "personal": {"name_as_id": "Ravi Kumar"},
        "bank": {"holder": "Ravi Kumar", "account_number": "123456789012", "ifsc": "SBIN0001234", "bank_name": "SBI"},
        "ids": {"pan": "ABCDE1234F", "aadhaar_last4": "9012", "passport_no": "P1234567", "passport_expiry": "2031-05-01",
                "passport_country": "IN"},
        "consent": {"accepted": True, "whatsapp_opt_in": True, "at": "2026-11-01T10:00:00"}}))
    db.commit()
    return hr, boss, ent, loc, c


def journey_for(db, c, boss):
    j = Journey(kind="onboarding", template_name="India factory worker", candidate_id=c.id, anchor_date=c.joining_date)
    db.add(j)
    db.flush()
    db.add_all([
        JourneyTask(journey_id=j.id, sort=1, title="Kit", owner="stores", type="issue_ppe", offset_days=-3,
                    due_date=c.joining_date - timedelta(days=3), status="done",
                    evidence={"prepared": [{"item": "Safety shoes", "size": "9", "quantity": 1}], "issue_on_day_1": True}),
        JourneyTask(journey_id=j.id, sort=2, title="Safety induction: watch and accept", owner="employee",
                    type="acknowledge", offset_days=0, due_date=c.joining_date, config={"induction": True}),
        JourneyTask(journey_id=j.id, sort=3, title="Buddy", owner="manager", type="checklist", offset_days=7,
                    due_date=c.joining_date + timedelta(days=7), assignee_id=boss.id)])
    db.commit()
    return j


def no_face(monkeypatch, err=None):
    def register(db, email, name, images, replace):
        if err:
            raise RuntimeError(err)
        return {"ok": True}
    monkeypatch.setattr(face_model, "register", register)


def test_the_code_series(db):
    hr, boss, ent, loc, c = setup(db)
    s = db.query(EmployeeCodeSeries).one()
    assert hiring.next_code(db, ent.id, take=False) == f"PN-{TODAY.year}-0001"
    assert hiring.next_code(db, ent.id, take=False) == f"PN-{TODAY.year}-0001"     # a look does not take it
    make_employee(db, "Typed").employee_code = f"PN-{TODAY.year}-0001"             # typed by hand: skipped
    db.commit()
    assert hiring.next_code(db, ent.id) == f"PN-{TODAY.year}-0002" and s.next_seq == 3
    s.with_year, s.digits, s.prefix, s.next_seq = False, 5, "DXB", 41
    assert hiring.next_code(db, ent.id) == "DXB-00041"
    s.is_active = False
    assert hiring.next_code(db, ent.id) is None


def test_a_new_year_restarts_the_count(db):
    hr, boss, ent, loc, c = setup(db)
    s = db.query(EmployeeCodeSeries).one()
    s.next_seq, s.year = 87, TODAY.year - 1
    db.commit()
    assert hiring.next_code(db, ent.id) == f"PN-{TODAY.year}-0001" and s.year == TODAY.year and s.next_seq == 2


def test_the_hire_makes_the_employee_from_the_verified_data(db, monkeypatch):
    hr, boss, ent, loc, c = setup(db)
    j = journey_for(db, c, boss)
    no_face(monkeypatch, err="face model down")
    out = hiring.hire(db, c.id, hr)
    emp = db.get(Employee, out["employee_id"])
    assert emp.employee_code == f"PN-{TODAY.year}-0001" and out["employee_code"] == emp.employee_code
    assert emp.name == "Ravi Kumar" and emp.designation == "Welder" and emp.department == "Fabrication"
    assert emp.location_id == loc.id and emp.reporting_manager_id == boss.id and emp.pay_basis == "daily"
    assert emp.pay_rate == 650 and emp.language == "hi" and emp.must_change_password and emp.is_active
    assert emp.join_date == datetime.combine(TODAY, time.min) and emp.whatsapp_opt_in
    st = db.query(EmployeeStatutory).filter_by(employee_id=emp.id).one()
    assert (st.pan, st.bank_account, st.bank_ifsc) == ("ABCDE1234F", "123456789012", "SBIN0001234")
    doc = db.query(EmployeeIdDocument).filter_by(employee_id=emp.id).one()
    assert doc.kind == "passport" and doc.expiry_date == date(2031, 5, 1)
    db.refresh(c)
    assert c.status == "hired" and c.employee_id == emp.id
    # the journey is theirs now: their own step is assigned to them, PPE prepared before Day 1 is issued
    db.refresh(j)
    assert j.employee_id == emp.id
    by = {t.title: t for t in j.tasks}
    assert by["Safety induction: watch and accept"].assignee_id == emp.id
    ppe = db.query(PPEIssue).filter_by(employee_id=emp.id).one()
    assert (ppe.item, ppe.size) == ("Safety shoes", "9") and by["Kit"].evidence["issue_on_day_1"] is False
    # the face model was down: the hire stands, and a follow-up to retry is on the journey
    fu = [t for t in j.tasks if (t.config or {}).get("followup")]
    assert [t.title for t in fu] == ["Register the face"]                          # no photos from pre-boarding
    assert out["followups"] and out["followups"][0]["task_id"] == fu[0].id
    # the temporary password is on the one-time login sheet, not in any message
    batch = db.get(ImportBatch, out["batch_id"])
    creds = json.loads(secretbox.open_(batch.credentials))
    assert creds[0]["login"] == emp.employee_code and len(creds[0]["password"]) == 12
    from app.models.messaging import MessageLog
    assert all(creds[0]["password"] not in (m.body or "") for m in db.query(MessageLog))
    with pytest.raises(HTTPException) as e:
        hiring.hire(db, c.id, hr)
    assert e.value.status_code == 409 and "already hired" in e.value.detail


def test_faces_from_pre_boarding_are_enrolled(db, monkeypatch, tmp_path):
    from app.models.preboarding import CandidateFile
    from app.services import preboarding
    hr, boss, ent, loc, c = setup(db)
    monkeypatch.setattr(preboarding, "FILES_DIR", str(tmp_path))
    for slot, ok in ((1, True), (2, None), (3, False)):
        (tmp_path / f"f{slot}.jpg").write_bytes(b"jpeg%d" % slot)
        db.add(CandidateFile(candidate_id=c.id, kind="face", slot=slot, name=f"f{slot}.jpg", stored=f"f{slot}.jpg",
                             content_type="image/jpeg", size=5, sha256="x", check={"ok": ok}))
    db.commit()
    sent = {}
    monkeypatch.setattr(face_model, "register", lambda db, email, name, images, replace: sent.update(
        email=email, n=len(images), replace=replace))
    out = hiring.hire(db, c.id, hr)
    emp = db.get(Employee, out["employee_id"])
    assert sent == {"email": emp.email, "n": 2, "replace": True} and out["followups"] == []   # the refused one is left out


def test_a_face_model_failure_is_a_retry_task_and_the_hire_stands(db, monkeypatch, tmp_path):
    from app.models.preboarding import CandidateFile
    from app.services import preboarding
    hr, boss, ent, loc, c = setup(db)
    j = journey_for(db, c, boss)
    monkeypatch.setattr(preboarding, "FILES_DIR", str(tmp_path))
    (tmp_path / "f1.jpg").write_bytes(b"jpeg")
    db.add(CandidateFile(candidate_id=c.id, kind="face", slot=1, name="f1.jpg", stored="f1.jpg",
                         content_type="image/jpeg", size=4, sha256="x", check={"ok": True}))
    db.commit()
    no_face(monkeypatch, err="Face model unreachable")
    out = hiring.hire(db, c.id, hr)
    assert db.get(Employee, out["employee_id"]).is_active and db.get(Candidate, c.id).status == "hired"
    t = db.get(JourneyTask, out["followups"][0]["task_id"])
    assert t.title == "Face enrolment failed: retry" and t.config["action"] == "retry_face"
    assert "could not be reached" in t.help and "http" not in t.help                 # words for HR, no addresses
    with pytest.raises(HTTPException) as e:                                          # still down
        hiring.retry_face(db, t, hr)
    assert e.value.status_code == 502
    no_face(monkeypatch)                                                             # back: Retry marks it done
    assert hiring.retry_face(db, t, hr).status == "done"


def test_what_blocks_a_hire(db, monkeypatch):
    hr, boss, ent, loc, c = setup(db, series=False)
    no_face(monkeypatch)
    k = hiring.check(db, c)
    assert not k["can_hire"] and "employee code series" in k["problems"][0]
    with pytest.raises(HTTPException) as e:
        hiring.hire(db, c.id, hr)
    assert e.value.status_code == 422 and "code series" in e.value.detail
    db.refresh(c)
    assert c.status == "ready" and db.query(Employee).filter(Employee.name == "Ravi Kumar").count() == 0
    db.add(EmployeeCodeSeries(entity_id=ent.id, prefix="PN", with_year=False, digits=3, next_seq=7))
    c.status = "preboarding"
    db.commit()
    with pytest.raises(HTTPException) as e:
        hiring.hire(db, c.id, hr)
    assert e.value.status_code == 409 and "not ready" in e.value.detail
    other = make_employee(db, "Taken")
    other.email, c.email, c.status = "ravi@acme.com", "ravi@acme.com", "ready"
    db.commit()
    k = hiring.check(db, c)
    assert not k["can_hire"] and any("Taken" in p for p in k["problems"])


def test_hire_now_before_the_day_moves_it_to_today(db, monkeypatch):
    hr, boss, ent, loc, c = setup(db, joining=TODAY + timedelta(days=6))
    j = journey_for(db, c, boss)
    no_face(monkeypatch)
    out = hiring.hire(db, c.id, hr)
    db.refresh(c)
    db.refresh(j)
    assert c.joining_date == TODAY and out["joining_date"] == TODAY.isoformat() and j.anchor_date == TODAY
    emp = db.get(Employee, out["employee_id"])
    sa = db.query(ShiftAssignment).filter_by(employee_id=emp.id).all()
    assert all(a.start_date == TODAY for a in sa)


def test_postpone_and_the_day1_job(db, monkeypatch):
    hr, boss, ent, loc, c = setup(db, joining=TODAY + timedelta(days=2))
    j = journey_for(db, c, boss)
    no_face(monkeypatch)
    with pytest.raises(HTTPException) as e:
        hiring.postpone(db, c, TODAY + timedelta(days=9), "  ", hr)
    assert e.value.status_code == 422
    with pytest.raises(HTTPException):
        hiring.postpone(db, c, TODAY - timedelta(days=1), "Too late", hr)
    hiring.postpone(db, c, TODAY + timedelta(days=9), "Notice period at the old job", hr)
    db.refresh(j)
    assert c.joining_date == TODAY + timedelta(days=9) and j.anchor_date == c.joining_date
    assert {t.title: t.due_date for t in j.tasks}["Buddy"] == c.joining_date + timedelta(days=7)
    # the job: not before 00:05 site time on the day, then yes
    day = c.joining_date
    assert not hiring.due(db, c, datetime.combine(day - timedelta(days=1), time(23, 59)))
    assert not hiring.due(db, c, datetime.combine(day, time(0, 4)))
    assert hiring.due(db, c, datetime.combine(day, time(0, 5)))
    assert hiring.run_due(db) == {"hired": 0, "failed": 0}                          # not today
    c.joining_date = TODAY
    db.commit()
    assert hiring.run_due(db)["hired"] == 1
    db.refresh(c)
    assert c.status == "hired"


def test_the_job_tells_hr_once_when_a_hire_fails(db, monkeypatch):
    from app.models.notification import Notification
    hr, boss, ent, loc, c = setup(db, series=False)
    no_face(monkeypatch)
    assert hiring.run_due(db) == {"hired": 0, "failed": 1}
    assert hiring.run_due(db) == {"hired": 0, "failed": 1}
    notes = db.query(Notification).filter_by(employee_id=hr.id, title=hiring.FAILED_TITLE).all()
    assert len(notes) == 1 and "code series" in notes[0].message


def test_a_rejoiner_comes_back_on_the_old_record(db, monkeypatch):
    hr, boss, ent, loc, c = setup(db)
    old = make_employee(db, "Ravi Old")
    old.employee_code, old.is_active, old.email = "PN-OLD-7", False, "ravi.old@acme.test"
    c.rejoin_of_id = old.id
    db.commit()
    no_face(monkeypatch)
    out = hiring.hire(db, c.id, hr)
    db.refresh(old)
    assert out["employee_id"] == old.id and out["rejoin"] and old.is_active and old.must_change_password
    assert old.employee_code == "PN-OLD-7" and old.join_date == datetime.combine(TODAY, time.min)
    assert db.query(EmployeeCodeSeries).one().next_seq == 1                          # no new code taken
    creds = json.loads(secretbox.open_(db.get(ImportBatch, out["batch_id"]).credentials))
    assert creds[0]["code"] == "PN-OLD-7"


def test_the_first_punch_before_the_induction_is_flagged(db, monkeypatch):
    hr, boss, ent, loc, c = setup(db)
    j = journey_for(db, c, boss)
    no_face(monkeypatch)
    out = hiring.hire(db, c.id, hr)
    emp_id = out["employee_id"]
    assert induction_pending(db, emp_id)
    t = next(t for t in db.get(Journey, j.id).tasks if t.config.get("induction"))
    t.status = "done"
    db.commit()
    assert not induction_pending(db, emp_id)


def test_payroll_pays_from_the_joining_day(db):
    from app.services import payroll_service
    emp = make_employee(db, "Late Joiner")
    emp.monthly_salary, emp.pay_basis = 30000.0, "monthly"
    first = TODAY.replace(day=1) - timedelta(days=1)                     # last month: every day is over
    first = first.replace(day=1)
    joined = first + timedelta(days=14)                                   # the 15th
    for k in range(14, 20):
        d = first + timedelta(days=k)
        db.add(AttendanceLog(employee_id=emp.id, date=d, login_time=datetime.combine(d, time(9, 55)),
                             logout_time=datetime.combine(d, time(19, 0)), worked_minutes=540, is_weekend=False))
    db.commit()
    full, _ = payroll_service.calculate(db, emp, first.month, first.year)
    emp.join_date = datetime.combine(joined, time.min)
    db.commit()
    part, warnings = payroll_service.calculate(db, emp, first.month, first.year)
    assert part["basic_salary"] < full["basic_salary"]
    assert any(w.startswith(f"Joined on {joined:%d %b %Y}: the 14 day(s) before") for w in warnings)


def test_the_shown_next_code_skips_codes_in_use(db):
    from app.services.hiring import series_view
    hr, boss, ent, loc, c = setup(db)
    s = db.query(EmployeeCodeSeries).one()
    for n in (1, 2):
        make_employee(db, f"Has{n}").employee_code = f"PN-{TODAY.year}-000{n}"
    db.commit()
    assert series_view(s, ent, db=db)["next_code"] == f"PN-{TODAY.year}-0003"     # what the hire will really take
    assert hiring.next_code(db, ent.id) == f"PN-{TODAY.year}-0003"


def test_day1_starts_probation(db, monkeypatch):
    from app.models.probation import ProbationReview
    hr, boss, ent, loc, c = setup(db)
    no_face(monkeypatch)
    emp = db.get(Employee, hiring.hire(db, c.id, hr)["employee_id"])
    assert emp.employment_status == "probation" and emp.probation_end == TODAY + timedelta(days=180)
    kinds = [r.kind for r in db.query(ProbationReview).filter_by(employee_id=emp.id).order_by(ProbationReview.due_date)]
    assert kinds == ["checkin", "checkin", "checkin", "decision"]


def test_a_laptop_kept_before_day1_is_handed_over_at_the_hire(db, monkeypatch):
    from app.models.asset import Asset, AssetCategory
    from app.services import assets, journeys
    hr, boss, ent, loc, c = setup(db)
    it = make_employee(db, "It")
    other = make_employee(db, "Other")
    cat = AssetCategory(name="Laptop", prefix="LAP", owners=[it.id])
    db.add(cat)
    db.flush()
    lap = Asset(tag="LAP-0002", name="MacBook Air", category_id=cat.id, status="in_stock")
    db.add(lap)
    j = Journey(kind="onboarding", template_name="India staff", candidate_id=c.id, anchor_date=c.joining_date)
    db.add(j)
    db.flush()
    t = JourneyTask(journey_id=j.id, sort=1, title="Laptop or desk", owner="it", type="issue_asset", offset_days=-3,
                    due_date=c.joining_date - timedelta(days=3), assignee_id=it.id)
    db.add(t)
    db.commit()
    journeys.complete(db, t, it, values={"asset_id": lap.id})          # before Day 1: kept, not handed over
    assert t.status == "done" and t.evidence["issue_on_day_1"] and lap.status == "in_stock"
    with pytest.raises(HTTPException) as e:                             # nobody else can take it meanwhile
        assets.assign(db, hr, lap, other.id)
    assert e.value.status_code == 409 and "kept for a joiner" in e.value.detail
    no_face(monkeypatch)
    out = hiring.hire(db, c.id, hr)
    db.refresh(lap)
    db.refresh(t)
    assert lap.status == "assigned" and lap.holder_id == out["employee_id"] and lap.acknowledged_at is None
    assert t.evidence["issue_on_day_1"] is False
    assert not [f for f in out["followups"] if "Asset" in f["title"]]


def test_a_button_punch_office_asks_for_no_face(db, monkeypatch):
    hr, boss, ent, loc, c = setup(db)
    loc.punch_method = "button"
    db.commit()
    no_face(monkeypatch)
    out = hiring.hire(db, c.id, hr)
    assert not [f for f in out["followups"] if "face" in f["title"].lower()]


def test_the_welcome_message_names_the_joiners_company(db, monkeypatch):
    from app.models.messaging import MessageLog
    hr, boss, ent, loc, c = setup(db)
    ent.legal_name = "Nimbus Labs Private Limited"
    db.commit()
    no_face(monkeypatch)
    out = hiring.hire(db, c.id, hr)
    bodies = [m.body for m in db.query(MessageLog).filter_by(employee_id=out["employee_id"], event="hr_message")]
    assert bodies and all("Acme Technologies" not in b for b in bodies)
