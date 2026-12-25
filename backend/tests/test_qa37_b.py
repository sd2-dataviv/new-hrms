"""Roadmap 37 B1, B5, B6, B7: the code series link on the hire check, review cycle eligibility / due dates / draft
delete, the possible duplicate expense flag, closing a vacancy with open applicants, and the joiner's joining date.

    pytest tests/test_qa37_b.py -v
"""
from datetime import date, datetime, timedelta

import pytest
from fastapi import HTTPException

import app.models.performance  # noqa: F401  (the tables, before the db fixture's create_all)
from app.models.audit_log import AuditLog
from app.models.candidate import Candidate
from app.models.location import Location
from app.models.org import LegalEntity
from app.models.performance import ReviewCycle, ReviewForm, ReviewTemplate
from app.models.recruit import Application, Vacancy
from app.routers import candidates as cand_router
from app.services import expenses, hiring
from app.services import performance as perf
from app.services import recruit_core as rc
from app.services import recruit_vacancies as vac_svc
from test_punches import db, make_employee  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit
TODAY = date.today()


def _joined(e, days_ago):
    e.join_date = datetime.combine(TODAY - timedelta(days=days_ago), datetime.min.time())


# ─────────────────────────────────────────────────────────────── B5 performance

def _tpl(db, kind):
    perf.ensure_defaults(db)
    return db.query(ReviewTemplate).filter_by(kind=kind).first()


def _cycle(db, hr, **kw):
    d = dict(name="Annual review", period_start=TODAY - timedelta(days=300), period_end=TODAY,
             template_id=_tpl(db, "staff").id, self_due=TODAY + timedelta(days=5), manager_due=TODAY + timedelta(days=10))
    d.update(kw)
    return perf.save_cycle(db, hr, None, d)


@pytest.fixture
def quiet_perf(monkeypatch):
    monkeypatch.setattr(perf, "_whatsapp", lambda db, emp, text: None)


def test_review_cycle_minimum_tenure_and_future_joiners(db, quiet_perf):
    hr = make_employee(db, "Hr", role="admin")
    _joined(hr, 1000)
    old = make_employee(db, "Old")
    _joined(old, 400)
    new = make_employee(db, "New")
    _joined(new, 30)
    future = make_employee(db, "Future")
    _joined(future, -10)
    db.commit()
    c = _cycle(db, hr)
    assert c.min_tenure_days == 90
    p = perf.preview(db, c)
    assert {x["name"] for x in p["people"]} == {"Hr", "Old"}
    why = {x["name"]: x["reason"] for x in p["excluded"]}
    assert why["New"] == "Joined less than 90 days before the period end"
    assert why["Future"].startswith("Joins after the period ends")
    perf.save_cycle(db, hr, c, {"name": c.name, "period_start": c.period_start, "period_end": c.period_end,
                                "template_id": c.template_id, "min_tenure_days": 0})
    assert c.min_tenure_days == 0 and perf.cycle_view(db, c)["min_tenure_days"] == 0
    p = perf.preview(db, c)
    assert {x["name"] for x in p["people"]} == {"Hr", "Old", "New"}
    assert {x["name"] for x in p["excluded"]} == {"Future"}          # future joiners always left out
    with pytest.raises(HTTPException) as e:
        _cycle(db, hr, min_tenure_days=-1)
    assert e.value.detail[0]["loc"][-1] == "min_tenure_days"


def test_review_cycle_due_dates(db, quiet_perf):
    hr = make_employee(db, "Hr", role="admin")
    for kw, field in [({"self_due": TODAY - timedelta(days=1)}, "self_due"),
                      ({"manager_due": TODAY - timedelta(days=1), "self_due": None, "self_review": False}, "manager_due"),
                      ({"period_start": TODAY + timedelta(days=3), "period_end": TODAY + timedelta(days=30),
                        "self_due": TODAY + timedelta(days=1)}, "self_due")]:
        with pytest.raises(HTTPException) as e:
            _cycle(db, hr, **kw)
        assert e.value.status_code == 422 and e.value.detail[0]["loc"][-1] == field, kw
    c = _cycle(db, hr)
    # an old draft whose dates have passed still saves an unrelated change
    c.self_due = TODAY - timedelta(days=2)
    db.commit()
    body = {"name": "Renamed", "period_start": c.period_start, "period_end": c.period_end, "template_id": c.template_id}
    assert perf.save_cycle(db, hr, c, body).name == "Renamed"
    with pytest.raises(HTTPException) as e:
        perf.save_cycle(db, hr, c, {**body, "self_due": TODAY - timedelta(days=1)})
    assert e.value.detail[0]["loc"][-1] == "self_due"


def test_only_a_draft_cycle_is_deleted(db, quiet_perf):
    hr = make_employee(db, "Hr", role="admin")
    ravi = make_employee(db, "Ravi")
    _joined(ravi, 400)
    _joined(hr, 400)
    db.commit()
    c = _cycle(db, hr)
    db.add(ReviewForm(cycle_id=c.id, employee_id=ravi.id, template_id=c.template_id, status="self"))
    db.commit()
    cid = c.id
    perf.delete_cycle(db, hr, c)
    assert db.get(ReviewCycle, cid) is None and db.query(ReviewForm).filter_by(cycle_id=cid).count() == 0
    log = db.query(AuditLog).filter_by(action="review_cycle_deleted").one()
    assert log.details["cycle_id"] == cid and log.details["forms"] == 1
    live = _cycle(db, hr, name="Live one")
    perf.launch(db, hr, live)
    with pytest.raises(HTTPException) as e:
        perf.delete_cycle(db, hr, live)
    assert e.value.status_code == 409 and db.get(ReviewCycle, live.id) is not None


# ─────────────────────────────────────────────────────────────── B6 expenses

def _line(day, **kw):
    return {"date": day, "category": "food", "description": "Lunch", "amount": 300, **kw}


def _dups(db, c):
    return [f for f in expenses.check(db, c) if "duplicate" in f["code"]]


def test_possible_duplicate_expense_lines(db, monkeypatch, tmp_path):
    monkeypatch.setattr(expenses, "FILES_DIR", str(tmp_path))
    monkeypatch.setattr(expenses, "_whatsapp", lambda db, emp, text: None)
    ravi = make_employee(db, "Ravi")
    day = TODAY - timedelta(days=2)
    c = expenses.create_claim(db, ravi, "Site visit")
    a = expenses.add_line(db, c, _line(day))
    expenses.add_line(db, c, _line(day))                          # no merchant: the old check missed it
    expenses.add_line(db, c, _line(day, category="local_conveyance", description="Auto"))
    f = _dups(db, c)
    assert [(x["code"], x["line_id"]) for x in f] == [("possible_duplicate", a.id)]
    assert "possible duplicate" in f[0]["message"] and "in this claim" in f[0]["message"]
    # across the person's other claims, a draft included
    other = expenses.create_claim(db, ravi, "Same lunch again")
    o = expenses.add_line(db, other, _line(day, merchant="Cafe"))
    f = _dups(db, other)
    assert [(x["code"], x["line_id"]) for x in f] == [("possible_duplicate", o.id)]
    assert f"in claim #{c.id}" in f[0]["message"]
    c.status = "rejected"
    db.commit()
    assert _dups(db, other) == []                                 # a rejected claim does not count
    # the exact duplicate (same merchant) stays a "duplicate"
    expenses.add_line(db, other, _line(day, merchant="cafe"))
    assert [x["code"] for x in _dups(db, other)] == ["duplicate"]


# ─────────────────────────────────────────────────────────────── B7 hiring: closing a vacancy

def _vacancy(db):
    ent = LegalEntity(name="Shreeji", country="IN", currency="INR", timezone="Asia/Kolkata", weekend_days=[6],
                      payroll_pack="india", is_default=True)
    db.add(ent)
    db.flush()
    loc = db.query(Location).first()
    loc.entity_id = ent.id
    v = Vacancy(code=rc.next_number(db, Vacancy, "V", "code"), entity_id=ent.id, location_id=loc.id,
                designation="CNC Operator", title="CNC Operator", status="open")
    db.add(v)
    db.flush()
    return v


def test_closing_a_vacancy_with_open_applicants(db, monkeypatch):
    from app.services import messaging
    sent = []
    monkeypatch.setattr(messaging, "notify_phone", lambda db, phone, country, event, **kw: sent.append((phone, kw)))
    hr = make_employee(db, "Hr", role="admin")
    v = _vacancy(db)
    apps = []
    for i, name in enumerate(("Asha", "Ravi", "Sunil")):
        a, _ = rc.upsert_applicant(db, v.entity_id, name=name, phone=f"+91981111111{i}", consent=True)
        app, _ = rc.apply(db, a, v)
        apps.append(app)
    apps[2].stage = "selected"                                     # selected moves on to the offer: not open
    db.commit()
    with pytest.raises(HTTPException) as e:
        vac_svc.vacancy_status(db, hr, v, "closed")
    assert e.value.status_code == 409 and e.value.detail["open_applications"] == 2
    assert "2 applications are still open" in e.value.detail["message"]
    assert v.status == "open"
    vac_svc.vacancy_status(db, hr, v, "paused")                    # pausing is not refused
    assert v.status == "paused"
    vac_svc.vacancy_status(db, hr, v, "closed", reject_open=True, message="Thank you, the job is closed now.")
    assert v.status == "closed"
    stages = {a.applicant.name: db.get(Application, a.id).stage for a in apps}
    assert stages == {"Asha": "rejected", "Ravi": "rejected", "Sunil": "selected"}
    assert all(db.get(Application, a.id).outcome_reason == "Vacancy closed" for a in apps[:2])
    assert sum(1 for _, kw in sent if kw.get("message") == "Thank you, the job is closed now.") == 2
    assert db.query(AuditLog).filter_by(action="vacancy_open_rejected").count() == 1


def test_filling_a_vacancy_tells_with_the_standard_text(db, monkeypatch, tmp_path):
    from app.services import messaging, recruit_regret
    monkeypatch.setattr(rc, "FILES_DIR", str(tmp_path))
    sent = []
    monkeypatch.setattr(messaging, "notify_phone", lambda db, phone, country, event, **kw: sent.append((phone, kw)))
    hr = make_employee(db, "Hr", role="admin")
    v = _vacancy(db)
    a, _ = rc.upsert_applicant(db, v.entity_id, name="Asha", phone="+919811111119", consent=True)
    app, _ = rc.apply(db, a, v)
    db.commit()
    with pytest.raises(HTTPException) as e:
        vac_svc.vacancy_status(db, hr, v, "filled")
    assert e.value.detail["open_applications"] == 1 and "1 application is still open" in e.value.detail["message"]
    vac_svc.vacancy_status(db, hr, v, "filled", reject_open=True)
    assert v.status == "filled" and db.get(Application, app.id).stage == "rejected" and len(sent) == 0
    assert recruit_regret.send_due(db) == 1 and len(sent) == 1          # §70: the regret letter, from the queue


# ─────────────────────────────────────────────────────────────── B7 hiring: the joining date

def _site(db):
    loc = db.query(Location).first()
    return loc


def test_a_joining_date_before_today_is_refused(db):
    hr = make_employee(db, "Hr", role="admin")
    loc = _site(db)
    body = dict(name="Ravi Kumar", phone="+919800000002", location_id=loc.id, designation="Welder", pay_basis="daily",
                pay_rate=650)
    with pytest.raises(HTTPException) as e:
        cand_router.add_candidate(cand_router.CandidateIn(**body, joining_date=TODAY - timedelta(days=1)), None, db, hr)
    assert e.value.status_code == 422 and e.value.detail[0]["loc"] == ["body", "joining_date"]
    assert e.value.detail[0]["msg"] == "Choose today or a later day"
    cand_router._check_joining(db, loc.id, TODAY + timedelta(days=1))          # today or later: fine
    # an old joining date on an unrelated edit still saves; moving it into the past does not
    c = Candidate(name="Asha Rao", phone="+919800000003", location_id=loc.id, designation="Fitter", pay_basis="daily",
                  pay_rate=600, employment_type="full_time", joining_date=TODAY - timedelta(days=5), status="selected")
    db.add(c)
    db.commit()
    out = cand_router.update_candidate(c.id, cand_router.CandidateUpdate(designation="Senior fitter",
                                                                         joining_date=c.joining_date), None, None, db, hr)
    assert out["designation"] == "Senior fitter"
    with pytest.raises(HTTPException) as e:
        cand_router.update_candidate(c.id, cand_router.CandidateUpdate(joining_date=TODAY - timedelta(days=1)),
                                     None, None, db, hr)
    assert e.value.detail[0]["loc"][-1] == "joining_date"
    out = cand_router.update_candidate(c.id, cand_router.CandidateUpdate(joining_date=TODAY), None, None, db, hr)
    assert out["joining_date"].startswith(TODAY.isoformat())


# ─────────────────────────────────────────────────────────────── B1 the hire check links to the code series

def test_hire_check_links_to_the_code_series(db):
    ent = LegalEntity(name="Acme India", country="IN", currency="INR", timezone="Asia/Kolkata", weekend_days=[6],
                      payroll_pack="india", registration={}, rules={})
    db.add(ent)
    db.flush()
    loc = Location(name="Pune Plant", timezone="Asia/Kolkata", entity_id=ent.id, is_active=True)
    db.add(loc)
    db.flush()
    c = Candidate(name="Ravi Kumar", phone="+919800000001", location_id=loc.id, designation="Welder",
                  pay_basis="daily", pay_rate=650, employment_type="full_time", joining_date=TODAY, status="ready")
    db.add(c)
    db.commit()
    k = hiring.check(db, c)
    assert not k["can_hire"] and k["code_series_link"] == "/organisation?tab=entities"
    p = next(x for x in k["problems"] if "code series" in x)
    assert "Acme India" in p and "Organisation → Entities & divisions → Employee codes" in p
