"""Phase 5 (acceptance 10): once a joiner is Ready to Join (or hired), HR sends one all-staff welcome notice to their
company: a feed post with an in-app notice, an e-mail copy sent after the answer, WhatsApp when ticked; the Day-1
site welcome then stays off for that person.

    pytest tests/test_welcome_notice_p5.py -v
"""
from datetime import date, datetime, time

import pytest
from fastapi import HTTPException

from app.core.config import settings
from app.models.audit_log import AuditLog
from app.models.employee import Employee
from app.models.feed import FeedPost
from app.models.location import Location
from app.models.notification import Notification
from app.models.org import LegalEntity
from app.services import feed, messaging
from test_preboarding import setup
from test_punches import db, make_employee  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit


@pytest.fixture
def mailed(monkeypatch):
    out = []
    monkeypatch.setattr(messaging, "email_many_later", lambda to, subject, body: out.append((sorted(to), subject)))
    monkeypatch.setattr(settings, "SMTP_USER", "hr@example.test")
    monkeypatch.setattr(settings, "SMTP_PASSWORD", "x")
    return out


def company(db, c):
    ent = LegalEntity(name="Acme India", country="IN", currency="INR", timezone="Asia/Kolkata", weekend_days=[6],
                      payroll_pack="india", registration={}, rules={})
    db.add(ent)
    db.flush()
    db.get(Location, c.location_id).entity_id = ent.id
    c.department = "Fabrication"
    for e in db.query(Employee).all():
        e.location_id = c.location_id                                     # everyone works at the joiner's company
    db.commit()
    return ent


def test_the_draft_names_the_job_the_site_and_the_day(db):
    hr, boss, c = setup(db)
    ent = company(db, c)
    d = feed.welcome_draft(db, c)
    assert d["title"] == "Welcome Ravi Kumar" and d["audience"] == {"entity_ids": [ent.id]} and not d["sent"]
    assert d["text"] == (f"Please welcome Ravi Kumar, who joins us as Welder in Fabrication at {c.location.name} "
                         f"on {c.joining_date:%d %b %Y}.")


def test_sent_once_by_feed_and_email_when_ready(db, mailed):
    hr, boss, c = setup(db)
    company(db, c)
    with pytest.raises(HTTPException) as e:
        feed.welcome_notice(db, hr, c, {})
    assert e.value.status_code == 409                                     # not ready to join yet
    c.status = "ready"
    db.commit()
    out = feed.welcome_notice(db, hr, c, {"text": "Please welcome Ravi to the Pune plant!", "email": True})
    post = db.get(FeedPost, out["post"].id)
    assert post.text == "Please welcome Ravi to the Pune plant!" and post.dedupe_key == f"welcome_notice:{c.id}"
    assert out["emailed"] == len(mailed[0][0]) and mailed[0][1] == "Welcome Ravi Kumar"
    assert boss.email in mailed[0][0] and hr.email not in mailed[0][0]    # not to the sender
    assert db.query(Notification).filter_by(employee_id=boss.id).count() == 1
    assert db.query(AuditLog).filter_by(action="welcome_notice_sent").count() == 1
    assert feed.welcome_draft(db, c)["sent"]
    with pytest.raises(HTTPException) as e:
        feed.welcome_notice(db, hr, c, {})
    assert e.value.status_code == 409


def test_the_day1_site_welcome_stays_off_after_the_notice(db, mailed):
    hr, boss, c = setup(db)
    company(db, c)
    c.status = "ready"
    db.commit()
    feed.welcome_notice(db, hr, c, {})
    emp = make_employee(db, "Ravi Kumar")
    emp.join_date = datetime.combine(date.today(), time.min)
    c.employee_id = emp.id
    db.commit()
    assert feed._noticed(db, emp)
    other = make_employee(db, "Asha")
    assert not feed._noticed(db, other)
