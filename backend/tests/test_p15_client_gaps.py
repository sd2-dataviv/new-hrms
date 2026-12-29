"""§81 (Phase 15): the gaps left after phase 14: a regret-letter signatory outside HR (an SVP) saves their own
signature from My Profile, and a redundancy's meetings come in the calendar feed.

    pytest tests/test_p15_client_gaps.py -v
"""
from datetime import date, datetime, time, timedelta

import pytest

from app.models.notification import Notification
from app.services import calendar_feeds, exit_playbooks, exits
from app.services import recruit_core as rc
from app.services import recruit_regret
from test_offboarding_69 import quiet, team  # noqa: F401  (quiet: autouse fixture)
from test_p14_recruitment import api, png_signature, sent  # noqa: F401  (sent: autouse fixture)
from test_punches import db, make_employee  # noqa: F401  (fixtures)
from test_recruit_e import setup

pytestmark = pytest.mark.unit
TODAY = date.today()


def test_an_svp_outside_hr_signs_the_regret_letters_from_my_profile(db):
    s = setup(db)
    svp = make_employee(db, "Svpone")
    svp.designation = "Senior Vice President"
    clerk = make_employee(db, "Clerk")
    db.commit()
    who = {"u": s.hr}
    c = api(db, who)
    r = c.put("/api/recruit/settings", json={"regret_signatory": {"person_id": svp.id, "title": "SVP, Human Resources"}})
    assert r.status_code == 200, r.text
    note = db.query(Notification).filter(Notification.employee_id == svp.id).one()
    assert note.link == "/my-profile#my-signature" and "sign the regret letters" in note.title.lower()
    who["u"] = clerk                                                    # not the signatory
    assert c.get("/api/recruit/regret-signature/mine").json() == {"signatory": False}
    r = c.put("/api/recruit/regret-signature/mine", json={"drawing": png_signature()})
    assert r.status_code == 403 and r.json()["code"] == "not_the_signatory"
    assert c.delete("/api/recruit/regret-signature/mine").status_code == 403
    who["u"] = svp
    mine = c.get("/api/recruit/regret-signature/mine").json()
    assert mine == {"signatory": True, "name": "Svpone", "title": "SVP, Human Resources", "has_signature": False,
                    "signed_at": None}
    r = c.put("/api/recruit/regret-signature/mine", json={"drawing": png_signature()})
    assert r.status_code == 200 and r.json()["has_signature"] is True
    assert c.get("/api/recruit/regret-signature/mine.png").content.startswith(b"\x89PNG")
    html = recruit_regret.letter_html(db, s.app, s.hr)
    assert "<b>Svpone</b>" in html and "SVP, Human Resources" in html and "data:image/png;base64," in html
    r = c.delete("/api/recruit/regret-signature/mine")
    assert r.status_code == 200 and r.json()["has_signature"] is False
    assert rc.settings_of(db)["regret_signatory"]["person_id"] == svp.id


def test_naming_yourself_sends_no_notice_and_a_leaver_cannot_be_named(db):
    s = setup(db)
    gone = make_employee(db, "Gone")
    gone.is_active = False
    db.commit()
    c = api(db, {"u": s.hr})
    r = c.put("/api/recruit/settings", json={"regret_signatory": {"person_id": s.hr.id, "title": "HR Manager"}})
    assert r.status_code == 200
    assert db.query(Notification).filter(Notification.employee_id == s.hr.id,
                                         Notification.link == "/my-profile#my-signature").count() == 0
    r = c.put("/api/recruit/settings", json={"regret_signatory": {"person_id": gone.id, "title": "SVP"}})
    assert r.status_code == 422 and "active person" in r.text


def test_a_redundancys_meetings_come_in_the_calendar_feed(db):
    t = team(db)
    c = exits.start_by_hr(db, t.hr, t.ravi, "redundancy", "Role closed", TODAY + timedelta(days=45))
    at = datetime.combine(TODAY + timedelta(days=2), time(10))
    exit_playbooks.save_redundancy_meeting(db, c, t.hr, "manager", at, 30, "Manager's cabin", None, send=False)
    first, last = TODAY, TODAY + timedelta(days=30)
    assert exit_playbooks.redundancy_meetings_for(db, t.ravi, first, last) == []          # not sent yet: not theirs
    boss = exit_playbooks.redundancy_meetings_for(db, t.boss, first, last)
    assert [(m[1], m[2], m[4]) for m in boss] == [("Redundancy meeting: Ravi", at, "Manager's cabin")]
    exit_playbooks.save_redundancy_meeting(db, c, t.hr, "manager", at, 30, "Manager's cabin", None, send=True)
    exit_playbooks.save_redundancy_meeting(db, c, t.hr, "hr", at + timedelta(days=1), 45, "HR room", None, send=True)
    mine = exit_playbooks.redundancy_meetings_for(db, t.ravi, first, last)
    assert [m[1] for m in mine] == ["Redundancy meeting with your manager", "Redundancy meeting with HR"]
    assert [m[1] for m in exit_playbooks.redundancy_meetings_for(db, t.hr, first, last)] == ["Redundancy meeting: Ravi"]
    assert exit_playbooks.redundancy_meetings_for(db, t.hr2, first, last) == []           # not theirs
    token = calendar_feeds.make(db, t.ravi, "mine")
    feed = calendar_feeds.ics(db, token)
    assert "SUMMARY:Redundancy meeting with your manager" in feed and "LOCATION:HR room" in feed
    host = calendar_feeds.ics(db, calendar_feeds.make(db, t.boss, "mine"))
    assert "SUMMARY:Redundancy meeting: Ravi" in host
    c.status = "cancelled"
    db.commit()
    assert exit_playbooks.redundancy_meetings_for(db, t.ravi, first, last) == []          # a cancelled exit: gone
