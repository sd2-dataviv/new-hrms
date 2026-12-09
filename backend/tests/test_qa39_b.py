"""Roadmap 39 B: QA round 2 medium/low fixes (learning, probation, entity registration, internships, dependants,
OKRs and 1:1s, awards, surveys, currencies, pay revisions, job changes, gate, overtime, payees, delegations).

    pytest tests/test_qa39_b.py -v
"""
from datetime import date, datetime, time, timedelta

import pytest
from fastapi import HTTPException
from pydantic import ValidationError

import app.models.okr  # noqa: F401  (the tables, before the db fixture's create_all)
import app.models.payee  # noqa: F401
import app.models.survey  # noqa: F401
import app.models.workflow  # noqa: F401
from app.models.goal import Goal
from app.models.job import JobChange
from app.models.location import Location
from app.models.payroll import PayrollRecord
from app.routers import org as org_router
from app.routers import overtime as ot_router
from app.routers import payees as payees_router
from app.routers import workflow as wf_router
from app.services import benefits, feed, gate, internship, job_changes, learning, okr, pay_revision, payee_tds
from app.services import probation, surveys
from test_punches import db, make_employee  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit
TODAY = date.today()


def raises(fn, *a, **kw) -> HTTPException:
    with pytest.raises(HTTPException) as e:
        fn(*a, **kw)
    return e.value


def joined(e, days_ago):
    e.join_date = datetime.combine(TODAY - timedelta(days=days_ago), time.min)


# ─────────────────────────────────────────────────────────────── learning (BUG-17/18/33/34/35/36)

def _course(db, hr, **kw):
    items = [{"kind": "text", "title": "Read", "body": "Wear your helmet."},
             {"kind": "question", "body": "Helmet?", "q_kind": "single", "options": ["Yes", "No"], "answer": [0]}]
    return learning.save_course(db, hr, None, {"title": "Safety basics", "items": items, **kw})


def test_course_zero_attempts_or_pass_mark_fail(db):
    hr = make_employee(db, "Hr", role="admin")
    assert raises(_course, db, hr, max_attempts=0).status_code == 422
    assert raises(_course, db, hr, pass_mark=0).status_code == 422
    c = _course(db, hr)
    assert (c.max_attempts, c.pass_mark) == (3, 70)


def test_assign_lists_unknown_or_inactive_people(db):
    hr = make_employee(db, "Hr", role="admin")
    gone = make_employee(db, "Gone")
    gone.is_active = False
    db.commit()
    c = _course(db, hr)
    e = raises(learning.assign, db, hr, c, [gone.id, 9999])
    assert e.status_code == 422 and str(gone.id) in e.detail[0]["msg"] and "9999" in e.detail[0]["msg"]


def test_quiz_needs_lessons_seen_and_an_answer(db):
    hr = make_employee(db, "Hr", role="admin")
    ravi = make_employee(db, "Ravi")
    c = _course(db, hr)
    learning.assign(db, hr, c, [ravi.id])
    a = learning._current(db, ravi.id, c.id)
    q = next(it.id for it in c.items if it.kind == "question")
    text = next(it.id for it in c.items if it.kind != "question")
    assert raises(learning.submit_quiz, db, ravi, a, {str(q): [0]}).status_code == 409
    learning.mark_seen(db, ravi, a, text)
    assert raises(learning.submit_quiz, db, ravi, a, {}).status_code == 422
    assert (a.attempts or 0) == 0
    assert learning.submit_quiz(db, ravi, a, {str(q): [0]})["passed"] is True


def test_session_past_start_and_zero_minutes(db):
    hr = make_employee(db, "Hr", role="admin")
    c = _course(db, hr)
    base = {"course_id": c.id, "trainer_name": "Outside", "minutes": 60}
    past = (datetime.now() - timedelta(days=2)).strftime("%Y-%m-%dT09:00")
    later = (datetime.now() + timedelta(days=2)).strftime("%Y-%m-%dT09:00")
    assert raises(learning.save_session, db, hr, None, {**base, "starts_at": past}).status_code == 422
    assert raises(learning.save_session, db, hr, None, {**base, "starts_at": later, "minutes": 0}).status_code == 422
    s = learning.save_session(db, hr, None, {**base, "starts_at": later})
    assert raises(learning.save_session, db, hr, s, {"starts_at": past}).status_code == 422
    assert learning.save_session(db, hr, s, {"venue": "Hall"}).venue == "Hall"      # unchanged start: fine


# ─────────────────────────────────────────────────────────────── probation (BUG-19/20)

def test_probation_already_over_is_refused(db):
    e = make_employee(db, "Old")
    joined(e, 400)
    db.commit()
    err = raises(probation.start, db, e)
    assert err.status_code == 422 and "would already have ended" in err.detail


def test_new_hire_probation_skips_interns_and_old_joiners(db):
    new = make_employee(db, "New")
    joined(new, 0)
    intern = make_employee(db, "Intern")
    intern.employment_type = "intern"
    old = make_employee(db, "Old")
    joined(old, 400)
    db.commit()
    for e in (new, intern, old):
        probation.start_for_new_hire(db, e)
    assert new.employment_status == "probation" and new.probation_end is not None
    assert intern.employment_status == "confirmed" and old.employment_status == "confirmed"


# ─────────────────────────────────────────────────────────────── entity fields (BUG-21/37)

def test_entity_registration_and_currency():
    assert org_router.EntityFields(registration={"PAN": "aaapl1234c", "cin": "x"}).registration["PAN"] == "AAAPL1234C"
    assert org_router.EntityFields(registration={"gstin": ""}).registration == {"gstin": ""}
    for bad in ({"pan": "123"}, {"TAN": "ABC"}, {"gstin": "27AAPFU0939F1Z"}):
        with pytest.raises(ValidationError):
            org_router.EntityFields(registration=bad)
    assert org_router.EntityFields(currency="aed").currency == "AED"
    with pytest.raises(ValidationError):
        org_router.EntityFields(currency="XYZ")


def test_pay_grade_currency(db):
    hr = make_employee(db, "Hr", role="admin")
    assert raises(job_changes.save_grade, db, hr, {"name": "G1", "currency": "XYZ", "min_pay": 1, "mid_pay": 2,
                                                   "max_pay": 3}).status_code == 422


# ─────────────────────────────────────────────────────────────── internships (BUG-22)

def test_internship_needs_an_end_and_not_a_permanent_person(db):
    perm = make_employee(db, "Perm")
    intern = make_employee(db, "Intern")
    intern.employment_type = "intern"
    db.commit()
    assert raises(internship.create, db, perm, end_date=TODAY + timedelta(days=60)).status_code == 409
    assert raises(internship.create, db, intern).status_code == 422
    assert internship.create(db, intern, end_date=TODAY + timedelta(days=60)).end_date == TODAY + timedelta(days=60)


# ─────────────────────────────────────────────────────────────── dependants (BUG-23/24)

def test_one_spouse_and_children_up_to_25(db):
    e = make_employee(db, "Ravi")
    benefits.save_dependant(db, e, {"name": "Asha", "relation": "spouse"})
    assert raises(benefits.save_dependant, db, e, {"name": "Second", "relation": "spouse"}).status_code == 422
    old = TODAY.replace(year=TODAY.year - 30)
    assert raises(benefits.save_dependant, db, e, {"name": "Big", "relation": "child",
                                                   "date_of_birth": old}).status_code == 422
    kid = benefits.save_dependant(db, e, {"name": "Kid", "relation": "child", "date_of_birth": date(2015, 1, 1)})
    assert kid.id


# ─────────────────────────────────────────────────────────────── OKRs and 1:1s (BUG-27/28/29/30)

@pytest.fixture
def quiet_okr(monkeypatch):
    monkeypatch.setattr(okr, "_whatsapp", lambda db, emp, text: None)


def test_key_result_progress_only_by_check_in(db, quiet_okr):
    hr = make_employee(db, "Hr", role="admin")
    o = okr.create_objective(db, hr, {"title": "Fewer rejects", "level": "company", "period": "Q4 2026",
                                      "key_results": [{"title": "Rejects fixed", "target_value": 10}]})
    g = db.query(Goal).filter(Goal.id.isnot(None)).first()
    e = raises(okr.update_key_result, db, hr, g.id, {"current_value": 5})
    assert e.status_code == 422 and "check-in" in e.detail[0]["msg"]
    assert okr.update_key_result(db, hr, g.id, {"current_value": g.current_value, "title": "Rejects fixed!"}).title


def test_one_on_one_overlap_duration_and_completed(db, quiet_okr):
    lead = make_employee(db, "Lead", role="manager")
    ravi = make_employee(db, "Ravi", manager=lead)
    sita = make_employee(db, "Sita", manager=lead)
    at = datetime.combine(TODAY + timedelta(days=2), time(10))
    assert raises(okr.create_one_on_one, db, lead, {"report_id": ravi.id, "scheduled_at": at,
                                                    "duration_minutes": 0}).status_code == 422
    o = okr.create_one_on_one(db, lead, {"report_id": ravi.id, "scheduled_at": at, "duration_minutes": 30})
    assert raises(okr.create_one_on_one, db, lead, {"report_id": sita.id,
                                                    "scheduled_at": at + timedelta(minutes=15)}).status_code == 409
    o2 = okr.create_one_on_one(db, lead, {"report_id": sita.id, "scheduled_at": at + timedelta(minutes=30)})
    assert raises(okr.update_one_on_one, db, lead, o2, {"scheduled_at": at + timedelta(minutes=10)}).status_code == 409
    o.status = "completed"
    db.commit()
    assert raises(okr.add_item, db, lead, o, "agenda", "Something to say").status_code == 422


# ─────────────────────────────────────────────────────────────── awards and surveys (BUG-31/32)

def test_award_period_near_today(db, monkeypatch):
    monkeypatch.setattr(feed, "_tell", lambda *a, **kw: None, raising=False)
    hr = make_employee(db, "Hr", role="admin")
    loc = db.query(Location).first()
    far = TODAY.replace(day=1) + timedelta(days=100)
    e = raises(feed.create_award, db, hr, {"location_id": loc.id, "period": f"{far:%Y-%m}"})
    assert e.status_code == 422 and e.detail[0]["loc"][-1] == "period"


def test_survey_unknown_question_ids(db, monkeypatch):
    monkeypatch.setattr(surveys, "_whatsapp", lambda db, emp, text: None)
    hr = make_employee(db, "Hr", role="admin")
    ravi = make_employee(db, "Ravi")
    s = surveys.save_survey(db, hr, None, {"template": "pulse", "closes_on": TODAY + timedelta(days=6)})
    surveys.open_survey(db, hr, s)
    e = raises(surveys.respond, db, ravi, s, {"99999": 3})
    assert e.status_code == 422 and "99999" in e.detail[0]["msg"]


# ─────────────────────────────────────────────────────────────── job changes and pay revisions (BUG-38/39)

def test_second_open_job_change_is_refused(db, monkeypatch):
    monkeypatch.setattr(job_changes, "_tell", lambda *a, **kw: None)
    hr = make_employee(db, "Hr", role="admin")
    ravi = make_employee(db, "Ravi")
    job_changes.propose(db, hr, ravi, "promotion", TODAY, {"designation": "Senior Operator"})
    e = raises(job_changes.propose, db, hr, ravi, "role_change", TODAY, {"designation": "Lead"})
    assert e.status_code == 409
    assert db.query(JobChange).count() == 1


def test_pay_revision_date_window_and_final_month(db):
    hr = make_employee(db, "Hr", role="admin")
    ravi = make_employee(db, "Ravi")
    data = {"name": "Annual increment", "budget_kind": "percent", "budget_value": 5}
    far = TODAY + timedelta(days=400)
    assert raises(pay_revision._clean, db, {**data, "effective_date": far.isoformat()}, None).status_code == 422
    base = dict(active_hours=0, expected_hours=0, basic_salary=0, hra=0, overtime_pay=0, bonus=0, employee_pf=0,
                employer_pf=0, esi=0, deductions=0, tax=0, leave_deduction=0, lop_days=0, net_salary=0,
                gross_salary=0, status="final")
    db.add(PayrollRecord(employee_id=ravi.id, year=TODAY.year, month=TODAY.month, **base))
    db.commit()
    e = raises(pay_revision._clean, db, {**data, "effective_date": TODAY.replace(day=1).isoformat()}, None)
    assert e.status_code == 422 and "final" in e.detail[0]["msg"]


# ─────────────────────────────────────────────────────────────── gate, overtime (BUG-40/41)

def test_material_pass_zero_quantity(db):
    ravi = make_employee(db, "Ravi")
    e = raises(gate.create_material, db, ravi, {"kind": "non_returnable", "purpose": "Scrap sale",
                                                "items": [{"description": "Scrap", "qty": 0}]})
    assert e.status_code == 422 and e.detail[0]["loc"][-1] == "items.0.qty"


def test_overtime_more_than_31_days_ahead(db):
    ravi = make_employee(db, "Ravi")
    body = ot_router.OvertimeIn(date=TODAY + timedelta(days=40), hours=2, reason="Stock count")
    e = raises(ot_router.ask_overtime, body, None, db, ravi)
    assert e.status_code == 400 and "31 days" in e.detail


# ─────────────────────────────────────────────────────────────── payees (BUG-42, PY-16)

def test_payee_unknown_fields_and_gstin(db):
    with pytest.raises(ValidationError):
        payees_router.PayeeIn(name="Ravi", nickname="R")
    hr = make_employee(db, "Hr", role="admin")
    e = raises(payee_tds.save_payee, db, hr, {"name": "Ravi Sharma", "gstin": "BAD"})
    assert e.status_code == 422 and e.detail[0]["loc"][-1] == "gstin"
    assert payee_tds.save_payee(db, hr, {"name": "Shah Co", "gstin": "27aapfu0939f1zv"}).gstin == "27AAPFU0939F1ZV"


def test_draft_bills_count_toward_the_yearly_threshold(db):
    hr = make_employee(db, "Hr", role="admin")
    p = payee_tds.save_payee(db, hr, {"name": "Ravi Sharma", "pan": "ABCPS1234K", "category": "contractor"})
    on = date(2026, 10, 5)
    payee_tds.save_bill(db, hr, {"payee_id": p.id, "number": "B1", "bill_date": on, "amount": 25_000.0})
    payee_tds.save_bill(db, hr, {"payee_id": p.id, "number": "B2", "bill_date": on, "amount": 25_000.0})
    payee_tds.save_bill(db, hr, {"payee_id": p.id, "number": "B3", "bill_date": on, "amount": 25_000.0})
    w = payee_tds.compute_tds(db, p, "contractor", 30_000.0, on)        # drafts: 75,000 + 30,000 crosses 1 lakh
    assert w["tds"] > 0


# ─────────────────────────────────────────────────────────────── delegations (BUG-44)

def test_overlapping_delegation_is_refused(db, monkeypatch):
    from app.services import notification_service
    monkeypatch.setattr(notification_service, "notify", lambda *a, **kw: None)
    boss = make_employee(db, "Boss", role="manager")
    one = make_employee(db, "One", role="manager")
    two = make_employee(db, "Two", role="manager")
    body = wf_router.DelegationIn(delegate_id=one.id, start_date=TODAY, end_date=TODAY + timedelta(days=5))
    wf_router.add_delegation(body, None, db, boss)
    again = wf_router.DelegationIn(delegate_id=two.id, start_date=TODAY + timedelta(days=3),
                                   end_date=TODAY + timedelta(days=9))
    assert raises(wf_router.add_delegation, again, None, db, boss).status_code == 409
    later = wf_router.DelegationIn(delegate_id=two.id, start_date=TODAY + timedelta(days=6),
                                   end_date=TODAY + timedelta(days=9))
    assert wf_router.add_delegation(later, None, db, boss)["delegate"]["id"] == two.id
