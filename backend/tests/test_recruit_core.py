"""Roadmap 29: the shared hiring core (applicants, applications, screening, pay rules, retention).

    pytest tests/test_recruit_core.py -v
"""
from datetime import date, datetime, timedelta

import pytest

from app.models.location import Location
from app.models.org import LegalEntity
from app.models.recruit import Application, Vacancy
from app.services import recruit_core as rc
from test_punches import db, make_employee  # noqa: F401  (fixture)

pytestmark = pytest.mark.unit


def _vacancy(db, **kw):
    ent = db.query(LegalEntity).first()
    if ent is None:
        ent = LegalEntity(name="Shreeji", country="IN", currency="INR", timezone="Asia/Kolkata", weekend_days=[6], payroll_pack="india", is_default=True)
        db.add(ent)
        db.flush()
    loc = db.query(Location).first()
    loc.entity_id = ent.id
    v = Vacancy(code=rc.next_number(db, Vacancy, "V", "code"), entity_id=ent.id, location_id=loc.id,
                designation="CNC Operator", title="CNC Operator", pay_min=18000, pay_target=22000, pay_max=26000,
                questions=[{"id": "night", "text": "Can you work night shift?", "kind": "yes_no",
                            "knockout": {"op": "eq", "value": "yes"}},
                           {"id": "years", "text": "Years on CNC?", "kind": "number", "required": True}],
                skills=[{"name": "CNC", "weight": 3, "keywords": ["fanuc"]}, {"name": "Welding", "weight": 1}],
                **kw)
    db.add(v)
    db.flush()
    return v


def test_same_person_is_found_and_numbers_count_up(db):
    v = _vacancy(db)
    assert v.code == "V-0001"
    assert rc.next_number(db, Vacancy, "V", "code") == "V-0002"
    a, made = rc.upsert_applicant(db, v.entity_id, name="Sunil Pawar", phone="+919876543210", consent=True)
    b, made2 = rc.upsert_applicant(db, v.entity_id, name="Sunil P", phone="98765 43210", city="Pune")
    assert made and not made2 and a.id == b.id and b.city == "Pune" and a.consent_at is not None


def test_knockout_score_and_pay_rules(db):
    v = _vacancy(db)
    a, _ = rc.upsert_applicant(db, v.entity_id, name="Ravi", phone="+919811111111", skills=["Fanuc CNC"],
                               expected_pay=21000)
    app, made = rc.apply(db, a, v, answers={"night": "yes"})
    assert made and app.stage == "applied"
    r = rc.evaluate(db, app)
    assert r["missing"] == ["years"] and app.screening == "asking"
    app.answers = {"night": "yes", "years": 3}
    r = rc.evaluate(db, app)
    assert r["screening"] == "passed" and r["score"] == 75 and r["pay"] == "ok"
    app.expected_pay = 25000
    assert rc.evaluate(db, app)["hr_reason"] == "out_of_band"
    app.expected_pay = 30000
    assert rc.evaluate(db, app)["hr_reason"] == "above_band"
    app.answers = {"night": "no", "years": 3}
    assert rc.evaluate(db, app)["knockout"] == "night" and app.screening == "failed"


def test_pay_text_follows_admins_choice(db):
    v = _vacancy(db)
    assert rc.pay_text(v, "en") is None
    v.pay_disclosure = "up_to"
    assert rc.pay_text(v, "en") == "Pay up to ₹26,000 a month"
    v.pay_disclosure = "range"
    assert rc.pay_text(v, "hi") == "वेतन ₹18,000 से ₹26,000 प्रति माह"


def test_stage_moves_leave_a_line_and_retention_waits_for_open_applications(db):
    v = _vacancy(db)
    a, _ = rc.upsert_applicant(db, v.entity_id, name="Asha", phone="+919822222222", pool_consent=True)
    app, _ = rc.apply(db, a, v)
    rc.set_retention(db, a)
    assert a.delete_after is None                                    # open application: kept
    rc.move(db, app, "rejected", by=None, reason="no night shift", reason_code="requirements")
    assert app.outcome_reason == "no night shift"
    a.last_activity_at = datetime(2026, 1, 1)
    rc.set_retention(db, a)
    assert a.delete_after == date(2026, 1, 1) + timedelta(days=365)  # 12 months for the pool
    rc.erase(db, a)
    assert a.phone is None and a.name == "Deleted applicant" and a.erased_at
    assert db.query(Application).filter(Application.applicant_id == a.id).count() == 1


def test_links_open_and_expire(db):
    v = _vacancy(db)
    a, _ = rc.upsert_applicant(db, v.entity_id, name="Imran", email="imran@example.com")
    raw = rc.new_link(db, a, "book", days=1)
    assert rc.open_link(db, raw, "book").applicant_id == a.id
    with pytest.raises(Exception):
        rc.open_link(db, raw, "erase")


def test_links_use_the_browsers_address_when_no_public_url(monkeypatch):
    from app.core.config import settings
    monkeypatch.setattr(settings, "PUBLIC_APP_URL", "")
    monkeypatch.setitem(rc.LAST_BASE, "url", "")
    assert rc.public_url("/careers/1") == "/careers/1"
    rc.remember_base("http://127.0.0.1:5195")
    assert rc.public_url("/careers/1") == "http://127.0.0.1:5195/careers/1"
    rc.remember_base("javascript:alert(1)")
    assert rc.public_url("/x") == "http://127.0.0.1:5195/x"
