"""Roadmap 53 B: the company's setup answers that now act — the AI choice, approvals, sign-in ways.

    pytest tests/test_profile_applied_53.py -v
"""
from datetime import date

import pytest

from app.models.leave import LeaveRequest
from app.services import ai_chat, company_profile as cp, leave_policy, login_codes
from test_company_kind_50e import company, fresh, person, site  # noqa: F401  (fixtures)
from test_punches import db  # noqa: F401

pytestmark = pytest.mark.unit


def _setup(db, co, **answers):  # noqa: F811
    cp.apply(co, {**cp.preset_profile("office_firm"), **answers})
    db.commit()


def test_the_ai_choice_of_the_company(db):  # noqa: F811
    co = company(db, "Pune Plant", default=True)
    pune = site(db, co, "Pune")
    worker, hr = person(db, "Ravi", pune), person(db, "Asha", pune, role="admin")
    assert ai_chat.allowed(db, worker) == ai_chat.features(db)["everyone"] and ai_chat.allowed(db, hr)  # not set up
    _setup(db, co, ai="hr")
    assert not ai_chat.allowed(db, worker) and ai_chat.allowed(db, hr)
    _setup(db, co, ai="off")
    assert not ai_chat.allowed(db, worker) and not ai_chat.allowed(db, hr)
    _setup(db, co, ai="everyone")
    ai_chat.save_features(db, everyone=True)
    assert ai_chat.allowed(db, worker)


def test_manager_then_hr_for_every_leave(db):  # noqa: F811
    co = company(db, "Nexora", default=True)
    worker = person(db, "Ravi", site(db, co, "Noida"))
    day = date(2026, 3, 2)
    req = LeaveRequest(employee_id=worker.id, leave_type="casual", start_date=day, end_date=day, days_requested=1,
                       status="pending", is_lop=False)
    db.add(req)
    db.commit()
    assert not leave_policy.needs_hr(req, db)                            # one day: the manager is enough
    _setup(db, co, approvals="two")
    assert leave_policy.needs_hr(req, db)
    req.leave_type = "short"
    assert not leave_policy.needs_hr(req, db)                            # short leave stays with the manager
    _setup(db, co, approvals="none")
    assert cp.answer_for(db, worker, "approvals") == "none"              # the leave route files it as pending_hr


def test_the_sign_in_ways_of_the_company(db):  # noqa: F811
    co = company(db, "Shreeji", default=True)
    surat = site(db, co, "Surat")
    worker, hr = person(db, "Ravi", surat), person(db, "Asha", surat, role="admin")
    assert not cp.signin_refuses(db, worker, "password")                 # not set up: as before
    _setup(db, co, signin=["otp"])
    assert not cp.signin_refuses(db, worker, "password")                 # codes are off: nobody is locked out
    login_codes.save_settings(db, {"enabled": True})
    db.commit()
    assert cp.signin_refuses(db, worker, "password") and not cp.signin_refuses(db, worker, "otp")
    assert not cp.signin_refuses(db, hr, "password")                     # HR keeps their password
    _setup(db, co, signin=["password", "sso"])
    why = login_codes.refusal(db, worker, "login", {"location_ids": [], "entity_ids": []})
    assert why and why[0] == "company_codes_off"
    assert login_codes.refusal(db, worker, "reset", {"location_ids": [], "entity_ids": []}) is None
