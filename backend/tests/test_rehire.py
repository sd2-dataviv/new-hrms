"""Roadmap 21: cancelling an approved exit, and rehiring someone who left.

    pytest tests/test_rehire.py -v
"""
from datetime import date, datetime, timedelta

import pytest
from starlette.exceptions import HTTPException

from app.core.errors import AppError
from app.models.job import JobChange
from app.models.leave import LeaveBalance
from app.models.notification import Notification
from app.models.probation import ProbationReview
from app.services import attendance_status, exits, face_model, password_links
from test_punches import db, make_employee  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit
TODAY = date.today()


def team(db):  # noqa: F811
    hr = make_employee(db, "Hr", role="admin")
    boss = make_employee(db, "Boss", role="manager")
    ravi = make_employee(db, "Ravi", manager=boss)
    ravi.monthly_salary, ravi.employment_status = 30000, "confirmed"
    ravi.join_date = datetime(2023, 4, 1)
    ravi.employee_code = "E-0007"
    db.commit()
    return hr, boss, ravi


@pytest.fixture(autouse=True)
def quiet(monkeypatch):
    monkeypatch.setattr(face_model, "delete", lambda db, label: {"deleted": label})
    sent = []
    monkeypatch.setattr(password_links, "_send", lambda to, subject, html: sent.append(to))
    monkeypatch.setattr(password_links, "email_ready", lambda: True)
    monkeypatch.setattr(password_links.settings, "PUBLIC_APP_URL", "http://app.test")
    return sent


def left(db, hr, ravi, kind="retirement"):  # noqa: F811
    """An exit to the end: HR's exit with a past last day, access off."""
    c = exits.start_by_hr(db, hr, ravi, kind, "Did not come back" if kind == "absconding" else None,
                          TODAY - timedelta(days=1))
    exits.end_access(db, c, hr)
    assert not ravi.is_active and ravi.employment_status == "exited"
    return c


# ─────────────────────────────────────────────────────────────── cancel

def test_cancel_an_approved_exit(db):  # noqa: F811
    hr, boss, ravi = team(db)
    c = exits.resign(db, ravi, "relocation", None, None)
    exits.approve(db, c, hr, TODAY + timedelta(days=30), "none", None)
    assert ravi.last_working_day == TODAY + timedelta(days=30) and ravi.employment_status == "notice"
    with pytest.raises(HTTPException) as e:
        exits.cancel(db, c, hr, "")
    assert e.value.status_code == 422
    exits.cancel(db, c, hr, "Accepted the counter-offer")
    assert c.status == "cancelled" and c.closed_note == "Accepted the counter-offer"
    assert ravi.last_working_day is None and ravi.employment_status == "confirmed" and ravi.is_active
    assert c.journey.status == "cancelled" and all(t.status in ("done", "skipped") for t in c.journey.tasks)
    assert exits.open_case(db, ravi.id) is None
    # the days after the old last day are no longer "left"
    later = TODAY + timedelta(days=40)
    assert attendance_status.employment_window(ravi) == (ravi.join_date.date(), None)
    assert db.query(Notification).filter_by(employee_id=ravi.id, title="Exit cancelled").count() == 1
    assert exits.resign(db, ravi, "relocation", None, None).status == "requested"     # can resign again later
    assert later


def test_cancel_only_when_approved_and_access_on(db):  # noqa: F811
    hr, boss, ravi = team(db)
    c = exits.resign(db, ravi, "relocation", None, None)
    with pytest.raises(HTTPException) as e:
        exits.cancel(db, c, hr, "Staying")
    assert e.value.status_code == 409 and "withdraw" in e.value.detail
    exits.withdraw(db, c, ravi, None)
    c = left(db, hr, ravi)
    with pytest.raises(HTTPException) as e:
        exits.cancel(db, c, hr, "Staying")
    assert e.value.status_code == 409 and "Rehire" in e.value.detail


def test_cancel_during_probation_goes_back_to_probation(db):  # noqa: F811
    hr, boss, ravi = team(db)
    ravi.employment_status, ravi.probation_end, ravi.confirmed_on = "probation", TODAY + timedelta(days=60), None
    db.commit()
    c = exits.resign(db, ravi, "relocation", None, None)
    exits.approve(db, c, hr, TODAY + timedelta(days=30), "none", None)
    exits.cancel(db, c, hr, "Stays on")
    assert ravi.employment_status == "probation"


# ─────────────────────────────────────────────────────────────── rehire

def test_rehire_brings_back_the_same_record(db, quiet):  # noqa: F811
    hr, boss, ravi = team(db)
    c = left(db, hr, ravi)
    joined = TODAY + timedelta(days=3)
    yr = joined.year                                     # the year they come back (late December: the next one)
    db.add(LeaveBalance(employee_id=ravi.id, leave_type="casual", year=yr, total_days=12, used_days=9))
    db.add(LeaveBalance(employee_id=ravi.id, leave_type="casual", year=yr - 1, total_days=12, used_days=3))
    db.commit()
    assert exits.needs_rehire(ravi)
    out = exits.rehire(db, ravi, hr, join_date=joined, designation="Senior Operator")
    assert out["join_date"] == joined.isoformat() and out["employment_status"] == "probation"
    assert out["invite"]["emailed"] is True and quiet == [ravi.email] and out["temp_password"] is None
    assert ravi.is_active and ravi.last_working_day is None and ravi.join_date.date() == joined
    assert ravi.designation == "Senior Operator" and ravi.employee_code == "E-0007"
    assert ravi.password_pending_at is not None and ravi.probation_end > joined
    # this year's leave starts fresh; last year's stays as history
    assert db.query(LeaveBalance).filter_by(employee_id=ravi.id, year=yr).count() == 0
    assert db.query(LeaveBalance).filter_by(employee_id=ravi.id, year=yr - 1).count() == 1
    jc = db.query(JobChange).filter_by(employee_id=ravi.id, kind="rehire").one()
    assert jc.before["join_date"] == "2023-04-01" and jc.before["exit_id"] == c.id and jc.status == "applied"
    assert db.query(Notification).filter(Notification.employee_id == hr.id,
                                         Notification.title == "Enrol a face again").count() == 1
    # attendance: before the new joining day "not_joined", never "left"
    assert attendance_status.employment_window(ravi) == (joined, None)
    with pytest.raises(HTTPException) as e:
        exits.rehire(db, ravi, hr)                                           # already active
    assert e.value.status_code == 409


def test_rehire_without_probation_and_without_email(db):  # noqa: F811
    hr, boss, ravi = team(db)
    from app.models.employee import NO_EMAIL_DOMAIN
    ravi.email = f"e-0007@{NO_EMAIL_DOMAIN}"
    db.commit()
    left(db, hr, ravi)
    out = exits.rehire(db, ravi, hr, probation=False)
    assert out["invite"] is None and out["temp_password"] and ravi.must_change_password
    assert ravi.employment_status == "confirmed" and ravi.confirmed_on == TODAY


def test_absconding_needs_confirming(db):  # noqa: F811
    hr, boss, ravi = team(db)
    left(db, hr, ravi, kind="absconding")
    with pytest.raises(AppError) as e:
        exits.rehire(db, ravi, hr)
    assert e.value.status_code == 409 and e.value.code == "rehire_confirm"
    out = exits.rehire(db, ravi, hr, confirm=True)
    assert out["warning"] == "Rehired after absconding." and ravi.is_active


def test_rehire_ends_old_probation_reviews(db):  # noqa: F811
    hr, boss, ravi = team(db)
    db.add(ProbationReview(employee_id=ravi.id, kind="decision", due_date=TODAY - timedelta(days=5)))
    db.commit()
    left(db, hr, ravi)
    exits.rehire(db, ravi, hr)
    old = db.query(ProbationReview).filter(ProbationReview.employee_id == ravi.id,
                                           ProbationReview.due_date == TODAY - timedelta(days=5)).one()
    assert old.status == "cancelled"
    assert db.query(ProbationReview).filter_by(employee_id=ravi.id, status="open").count() >= 1   # the new plan


def test_employee_code_taken_is_refused(db):  # noqa: F811
    hr, boss, ravi = team(db)
    other = make_employee(db, "Sita")
    other.employee_code = "E-0099"
    db.commit()
    left(db, hr, ravi)
    with pytest.raises(HTTPException) as e:
        exits.rehire(db, ravi, hr, employee_code="E-0099")
    assert e.value.status_code == 422


def test_plain_reactivation_is_refused(db, monkeypatch):  # noqa: F811
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.core.config import settings
    from app.core.database import get_db
    from app.core.rate_limit import limiter
    from app.core.security import hash_password
    from app.routers import auth as auth_router
    from app.routers import employees as employees_router
    from app.routers import exits as exits_router
    hr, boss, ravi = team(db)
    hr.email, hr.hashed_password = "hr@company.com", hash_password("Saffron-Loom-77")
    db.commit()
    left(db, hr, ravi)
    monkeypatch.setattr(settings, "PORTAL_MODE", "all_roles")
    monkeypatch.setattr(settings, "MFA_REQUIRED_FOR_HR", False)
    monkeypatch.setattr(limiter, "enabled", False)
    api = FastAPI()
    for r in (auth_router.router, employees_router.router, exits_router.router):
        api.include_router(r, prefix="/api")
    api.dependency_overrides[get_db] = lambda: db
    c = TestClient(api)
    tok = c.post("/api/auth/login", json={"email": "hr@company.com", "password": "Saffron-Loom-77"}).json()["access_token"]
    H = {"Authorization": f"Bearer {tok}"}
    r = c.put(f"/api/employees/{ravi.id}", headers=H, json={"is_active": True})
    assert r.status_code == 409 and "Rehire" in r.json()["detail"]
    r = c.post(f"/api/exits/rehire/{ravi.id}", headers=H, json={"join_date": TODAY.isoformat()})
    assert r.status_code == 200, r.text
    assert r.json()["invite"]["emailed"] is True
