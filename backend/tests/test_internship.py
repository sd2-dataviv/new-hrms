"""Internships and apprenticeships (roadmap §11): the record and its review plan, an
extension, goals and reviews, the stipend in payroll (PF / ESI off by default), intern and
apprentice leave, completing (certificate, nothing paid after the last day, login kept 30
days), ending early, converting to a job (same login, shorter probation), apprentice seats."""
from datetime import date, datetime, time, timedelta

import pytest
from fastapi import HTTPException

from app.models.attendance import AttendanceLog
from app.models.document import Document
from app.models.internship import ApprenticeSite, InternshipReview
from app.models.location import Location
from app.models.org import LegalEntity
from app.services import internship as svc
from app.services import leave_policy
from test_punches import db, make_employee  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit
TODAY = date.today()
GOOD = {"learning": 4, "quality": 3, "attitude": 5, "attendance": 4}


@pytest.fixture(autouse=True)
def _docs(tmp_path, monkeypatch):
    from app.routers import documents
    monkeypatch.setattr(documents, "DOCS_DIR", str(tmp_path))


def people(db, rules=None):
    hr = make_employee(db, "Hr", role="admin")
    mentor = make_employee(db, "Mentor", role="manager")
    ent = LegalEntity(name="Co IN", country="IN", currency="INR", timezone="Asia/Kolkata", weekend_days=[6],
                      payroll_pack="india", registration={}, rules=rules or {})
    db.add(ent)
    db.flush()
    loc = Location(name="Pune", timezone="Asia/Kolkata", entity_id=ent.id, is_active=True)
    db.add(loc)
    db.flush()
    riya = make_employee(db, "Riya", manager=mentor)
    riya.location_id, riya.phone = loc.id, "+919800000009"
    riya.join_date = datetime.combine(TODAY, time.min)
    riya.employment_type = "intern"
    db.commit()
    return hr, mentor, ent, loc, riya


def test_an_internship_and_its_reviews(db):
    hr, mentor, ent, loc, riya = people(db)
    i = svc.create(db, riya, end_date=TODAY + timedelta(days=60), mentor_id=mentor.id, stipend=8000, by=hr,
                   college={"name": "COEP", "coordinator_email": "tp@coep.ac.in"})
    assert i.status == "active" and riya.employment_type == "intern"
    assert riya.pay_basis == "stipend" and riya.monthly_salary == 8000
    kinds = [(r.kind, r.due_date) for r in db.query(InternshipReview).filter_by(internship_id=i.id).order_by(InternshipReview.due_date)]
    assert kinds == [("mid", TODAY + timedelta(days=30)), ("final", TODAY + timedelta(days=60))]
    with pytest.raises(HTTPException) as e:
        svc.create(db, riya, by=hr)
    assert e.value.status_code == 409
    long_ = make_employee(db, "Long")
    long_.employment_type = "intern"
    j = svc.create(db, long_, start_date=TODAY, end_date=TODAY + timedelta(days=180), by=hr)   # longer than 90 days
    ks = [r.kind for r in db.query(InternshipReview).filter_by(internship_id=j.id, status="open")]
    assert ks.count("monthly") == 5 and ks[-1] == "final"


def test_can_list_says_who_gets_the_list(db):
    from app.routers.internships import can_list
    hr, mentor, ent, loc, riya = people(db)
    buddy, plain = make_employee(db, "Buddy"), make_employee(db, "Plain")
    svc.create(db, riya, end_date=TODAY + timedelta(days=60), mentor_id=buddy.id, by=hr)
    assert can_list(db=db, user=hr) == {"list": True} and can_list(db=db, user=mentor) == {"list": True}
    assert can_list(db=db, user=buddy) == {"list": True} and can_list(db=db, user=plain) == {"list": False}


def test_an_extension_needs_a_reason_and_moves_the_final_review(db):
    hr, mentor, ent, loc, riya = people(db)
    i = svc.create(db, riya, end_date=TODAY + timedelta(days=60), mentor_id=mentor.id, by=hr)
    with pytest.raises(HTTPException) as e:
        svc.update(db, i, hr, end_date=TODAY + timedelta(days=90))
    assert e.value.detail[0]["loc"][-1] == "reason"
    svc.update(db, i, hr, end_date=TODAY + timedelta(days=90), reason="Project needs a month more")
    final = db.query(InternshipReview).filter_by(internship_id=i.id, kind="final", status="open").one()
    assert final.due_date == TODAY + timedelta(days=90)
    assert i.history[-1]["what"] == "extended" and i.history[-1]["reason"] == "Project needs a month more"
    with pytest.raises(HTTPException):
        svc.update(db, i, hr, end_date=TODAY - timedelta(days=1))


def test_goals_and_the_final_review(db):
    hr, mentor, ent, loc, riya = people(db)
    other = make_employee(db, "Other", role="manager")
    i = svc.create(db, riya, end_date=TODAY + timedelta(days=20), mentor_id=mentor.id, by=hr)
    with pytest.raises(HTTPException) as e:
        svc.set_goals(db, i, other, ["x"])
    assert e.value.status_code == 403
    with pytest.raises(HTTPException):
        svc.set_goals(db, i, mentor, ["Stock report", "stock report"])                      # twice
    svc.set_goals(db, i, mentor, ["Build the stock report", "Learn the ERP"])
    g1, g2 = i.goals
    final = db.query(InternshipReview).filter_by(internship_id=i.id, kind="final").one()
    with pytest.raises(HTTPException) as e:
        svc.submit_review(db, final.id, riya, GOOD, None, None)                              # not their own
    assert e.value.status_code == 403
    with pytest.raises(HTTPException) as e:
        svc.submit_review(db, final.id, mentor, GOOD, {g1.id: "achieved"}, None)             # every goal on the final
    assert e.value.detail[0]["loc"][-1] == str(g2.id)
    r = svc.submit_review(db, final.id, mentor, GOOD, {g1.id: "achieved", g2.id: "partly"}, "Solid work")
    assert r.status == "submitted" and g1.outcome == "achieved" and g2.outcome == "partly"
    own = svc.view(db, i, riya, full=False)
    assert "Solid work" not in str(own) and "ratings" not in str(own["reviews"])
    assert [g["outcome"] for g in own["goals"]] == ["achieved", "partly"]


def test_the_stipend_in_payroll(db):
    from app.services import payroll_service
    hr, mentor, ent, loc, riya = people(db)
    first = (TODAY.replace(day=1) - timedelta(days=1)).replace(day=1)          # last month
    riya.join_date = datetime.combine(first, time.min)
    db.commit()
    svc.create(db, riya, start_date=first, end_date=first + timedelta(days=120), stipend=30000, by=hr)
    for k in range(5):
        d = first + timedelta(days=k + 1)
        db.add(AttendanceLog(employee_id=riya.id, date=d, login_time=datetime.combine(d, time(9, 50)),
                             logout_time=datetime.combine(d, time(18, 30)), worked_minutes=520, is_weekend=False))
    db.commit()
    rec, warnings = payroll_service.calculate(db, riya, first.month, first.year)
    assert rec["hra"] == 0 and rec["employee_pf"] == 0 and rec["esi"] == 0 and rec["basic_salary"] > 0
    assert any("Stipend: no PF" in w for w in warnings)
    assert not any("rate set" in w or "stipend amount" in w for w in warnings)      # the stipend is the monthly amount
    ent.rules = {"stipend_pf": True, "stipend_esi": True}
    db.commit()
    rec2, _ = payroll_service.calculate(db, riya, first.month, first.year)
    assert rec2["employee_pf"] > 0                                                   # the company turned it on


def test_intern_and_apprentice_leave(db):
    hr, mentor, ent, loc, riya = people(db)
    riya.join_date = datetime.combine(date(TODAY.year, 1, 1), time.min)          # an internship starts on or after joining
    svc.create(db, riya, start_date=date(TODAY.year, 1, 1), end_date=date(TODAY.year, 6, 30), by=hr)
    assert leave_policy.entitled_days(db, riya.id, "earned", TODAY.year) == 0.0
    assert leave_policy.entitled_days(db, riya.id, "casual", TODAY.year) == 0.0
    ent.rules = {"intern_casual_days_per_month": 1}
    db.commit()
    assert leave_policy.entitled_days(db, riya.id, "casual", TODAY.year) == 6.0      # 6 months x 1
    ap = make_employee(db, "Appu")
    ap.employment_type = "intern"
    ap.location_id = loc.id
    db.commit()
    svc.create(db, ap, track="apprentice", start_date=date(TODAY.year, 1, 1), end_date=date(TODAY.year + 1, 12, 31), by=hr)
    assert leave_policy.entitled_days(db, ap.id, "casual", TODAY.year) == 12.0
    assert leave_policy.entitled_days(db, ap.id, "sick", TODAY.year) == 15.0
    assert leave_policy.entitled_days(db, ap.id, "earned", TODAY.year) == 0.0


def test_complete_gives_the_certificate_and_stops_pay(db):
    hr, mentor, ent, loc, riya = people(db)
    riya.join_date = datetime.combine(TODAY - timedelta(days=60), time.min)
    i = svc.create(db, riya, start_date=TODAY - timedelta(days=60), end_date=TODAY + timedelta(days=30), by=hr)
    with pytest.raises(HTTPException) as e:
        svc.complete(db, i, hr)                                                        # not its last week
    assert "end it early" in e.value.detail
    i.end_date = TODAY + timedelta(days=3)
    db.commit()
    svc.complete(db, i, hr)
    assert i.status == "completed" and i.actual_end == TODAY and riya.employment_status == "exited"
    doc = db.get(Document, i.certificate_id)
    assert doc.document_type == "internship_certificate" and doc.status == "published" and doc.signed_by == hr.id
    assert riya.is_active                                                              # still signs in for 30 days
    assert svc.last_paid_day(db, riya) == TODAY
    svc.run_daily(db, TODAY + timedelta(days=svc.LOGIN_DAYS_AFTER_END))
    db.refresh(riya)
    assert not riya.is_active


def test_end_early_with_a_reason(db):
    hr, mentor, ent, loc, riya = people(db)
    i = svc.create(db, riya, end_date=TODAY + timedelta(days=60), by=hr)
    with pytest.raises(HTTPException):
        svc.end_early(db, i, hr, "", False)
    svc.end_early(db, i, hr, "Went back to college for exams", False)
    assert i.status == "ended_early" and i.certificate_id is None
    assert db.query(InternshipReview).filter_by(internship_id=i.id, status="open").count() == 0


def test_offer_a_job_keeps_the_login_and_shortens_probation(db, monkeypatch):
    from app.models.candidate import Candidate
    from app.models.hiring import EmployeeCodeSeries
    from app.services import face_model, hiring
    monkeypatch.setattr(face_model, "register", lambda *a, **k: {"ok": True})
    hr, mentor, ent, loc, riya = people(db)
    riya.employee_code, riya.hashed_password, riya.email = "IN-7", "keep-me", "riya@acme.com"
    db.add(EmployeeCodeSeries(entity_id=ent.id, prefix="PN", with_year=True, digits=4, next_seq=1, year=TODAY.year))
    from app.models.department import Department
    db.add(Department(name="Planning", is_active=True))       # 37 B3
    db.commit()
    riya.join_date = datetime.combine(TODAY - timedelta(days=89), time.min)
    i = svc.create(db, riya, start_date=TODAY - timedelta(days=89), end_date=TODAY + timedelta(days=1), mentor_id=mentor.id,
                   stipend=10000, by=hr)
    with pytest.raises(HTTPException):
        svc.convert(db, i, hr, TODAY - timedelta(days=1), "Analyst", None)
    cid = svc.convert(db, i, hr, TODAY, "Junior analyst", "Planning")
    c = db.get(Candidate, cid)
    assert c.rejoin_of_id == riya.id and c.status == "selected" and c.designation == "Junior analyst"
    with pytest.raises(HTTPException) as e:
        svc.convert(db, i, hr, TODAY, None, None)
    assert e.value.status_code == 409                                                  # one under way
    c.monthly_salary, c.status = 25000, "ready"                                        # offer accepted, ready (11 B/C)
    db.commit()
    out = hiring.hire(db, cid, hr)
    db.refresh(riya)
    db.refresh(i)
    assert out["employee_id"] == riya.id and riya.employee_code == "IN-7" and riya.hashed_password == "keep-me"
    assert riya.pay_basis == "monthly" and riya.monthly_salary == 25000 and riya.employment_type == "full_time"
    assert i.status == "converted" and i.actual_end == TODAY - timedelta(days=1)
    assert riya.employment_status == "probation" and riya.probation_end == TODAY + timedelta(days=180 - 89)


def test_apprentice_seats_and_the_stipend_floor(db):
    hr, mentor, ent, loc, riya = people(db)
    for n in range(39):                                                              # 40 at the site with Riya
        e = make_employee(db, f"W{n}")
        e.location_id = loc.id
    db.commit()
    i = svc.create(db, riya, track="apprentice", end_date=TODAY + timedelta(days=365), stipend=7000, trade="Fitter", by=hr)
    seat = next(s for s in svc.apprentice_seats(db) if s["location_id"] == loc.id)
    assert (seat["workforce"], seat["apprentices"], seat["minimum"], seat["status"]) == (40, 1, 1, "ok")
    db.add(ApprenticeSite(location_id=loc.id, quota_percent=2.5, stipend_floors={"1": 9000}))
    db.commit()
    assert "below the floor" in svc.stipend_floor_warning(db, i)
