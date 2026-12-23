"""Roadmap 58: the Attendance Agent (unit, in-memory SQLite)."""
from datetime import date, datetime, time, timedelta

import pytest

from app.models.agent import AgentItem
from app.models.attendance import AttendanceLog, AttendancePunch
from app.models.audit_log import AuditLog
from app.models.location import Location
from app.models.notification import Notification
from app.models.timesheet import AttendanceCorrection
from app.routers import agents as agents_router
from app.services import agent_runtime as rt
from app.services import messaging, org_scope, timeguard
from app.services.agents import attendance_agent as aa
from app.services.shift_service import ShiftResolver
from test_punches import clock, db, make_employee  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit
KEY = "attendance_agent"
DAY = date(2026, 10, 20)                       # a Tuesday: "yesterday" for the morning run
MORNING = datetime(2026, 10, 21, 6, 5)         # 06:05 at the site


@pytest.fixture(autouse=True)
def quiet(monkeypatch):
    """No AI server in unit tests, and WhatsApp / SMS must never be called."""
    sent = []
    monkeypatch.setattr(timeguard, "summarise", lambda db, exc, s, e: {"summary": f"{len(exc)} exception(s)", "ai": False})
    monkeypatch.setattr(messaging, "notify_employee", lambda *a, **k: sent.append(a))
    return sent


@pytest.fixture
def people(db):
    hr = make_employee(db, "Hema", role="admin")
    boss = make_employee(db, "Mona", role="manager")
    pat = make_employee(db, "Pat", manager=boss)
    return hr, boss, pat


def day(db, emp, d=DAY, start=(10, 0), end=(19, 0)):
    log = AttendanceLog(employee_id=emp.id, date=d, login_time=datetime.combine(d, time(*start)),
                        logout_time=datetime.combine(d, time(*end)) if end else None)
    db.add(log)
    db.commit()
    return log


def seen(db, log, hh, mm):
    db.add(AttendancePunch(employee_id=log.employee_id, log_id=log.id, punched_at=datetime.combine(log.date, time(hh, mm)),
                           kind="sighting", source="camera", outcome="present"))
    db.commit()


def go(db, clock, level=None, at=MORNING):
    clock(at)
    rt.save_settings(db, KEY, enabled=True, level=level)
    return rt.run_agent(db, KEY, "manual")


def items(db, **f):
    q = db.query(AgentItem).filter(AgentItem.agent == KEY, AgentItem.employee_id.isnot(None))
    return [i for i in q.order_by(AgentItem.id) if all(getattr(i, k) == v for k, v in f.items())]


def summary(db):
    return db.query(AgentItem).filter(AgentItem.agent == KEY, AgentItem.employee_id.is_(None)).all()


def test_defaults_wait_for_approval_at_six_site_time(db):
    assert rt.settings_of(db, KEY) == {"enabled": False, "level": 1, "hour": 6}
    assert rt.settings_of(db, "needs_check_reviewer") == {"enabled": False, "level": 0}
    assert set(aa.ACTIONS) == {"add_checkout", "ask_manager", "send_late_reminder", "remind_approver"}
    assert not rt.NEVER & set(aa.ACTIONS)


def test_the_hour_is_hr_setting_and_only_for_site_time_agents(db):
    assert rt.save_settings(db, KEY, hour=7)["hour"] == 7
    for bad in (dict(key=KEY, hour=24), dict(key="needs_check_reviewer", hour=6)):
        with pytest.raises(rt.AgentError):
            rt.save_settings(db, bad["key"], hour=bad["hour"])


def test_a_missing_check_out_takes_the_last_camera_sighting_and_approving_goes_through_a_correction(db, clock, people, quiet):
    hr, _, pat = people
    log = day(db, pat, end=None)
    seen(db, log, 13, 5)
    seen(db, log, 16, 10)
    run = go(db, clock)
    assert run.status == "done"
    (it,) = items(db, action="add_checkout")
    assert (it.status, it.day, it.params["logout_time"]) == ("pending_approval", DAY, "16:10")
    assert "camera sighting at 16:10" in it.detail
    done = rt.decide(db, it.id, True, hr)
    assert done.status == "done" and "check-out set to 16:10" in done.result
    db.refresh(log)
    assert log.logout_time == datetime(2026, 10, 20, 16, 10)
    c = db.query(AttendanceCorrection).one()
    assert (c.status, c.decided_by, c.original["logout_time"]) == ("approved", hr.id, None)
    assert c.reason.startswith("Attendance Agent")
    audit = db.query(AuditLog).filter(AuditLog.action == "correction_approved").one()
    assert audit.details["via"] == KEY and audit.performed_by == hr.id
    assert db.query(Notification).filter(Notification.employee_id == pat.id).count() == 1
    assert quiet == []                                            # no WhatsApp / SMS


def test_without_a_sighting_the_shift_end_is_suggested(db, clock, people):
    day(db, people[2], end=None)
    go(db, clock)
    (it,) = items(db, action="add_checkout")
    assert it.params["logout_time"] == "19:00" and "General shift" in it.params["why"]


def test_a_day_settled_meanwhile_is_closed_without_a_change(db, clock, people):
    hr, _, pat = people
    log = day(db, pat, end=None)
    go(db, clock)
    log.logout_time = datetime(2026, 10, 20, 18, 0)
    db.commit()
    done = rt.decide(db, items(db)[0].id, True, hr)
    assert done.status == "done" and "Already has a check-out" in done.result
    assert db.query(AttendanceCorrection).count() == 0


def test_a_shift_that_just_ended_is_left_for_later(db, people):
    log = day(db, people[2], end=None)
    assert aa._checkout(db, log.employee_id, DAY, ShiftResolver(db), datetime(2026, 10, 20, 20, 0)) == (None, None)
    assert aa._checkout(db, log.employee_id, DAY, ShiftResolver(db), MORNING)[0] == datetime(2026, 10, 20, 19, 0)


def test_overtime_asks_the_manager_and_changes_nothing(db, clock, people):
    hr, boss, pat = people
    log = day(db, pat, end=(23, 0))
    go(db, clock)
    (it,) = items(db, action="ask_manager")
    done = rt.decide(db, it.id, True, hr)
    assert done.result == "Asked Mona to confirm the overtime"
    n = db.query(Notification).filter(Notification.employee_id == boss.id).one()
    assert "4 h 00 m overtime" in n.message and n.link == "/timesheets"
    db.refresh(log)
    assert log.logout_time == datetime(2026, 10, 20, 23, 0)


def test_the_fourth_late_day_drafts_a_reminder_that_only_suggests_at_level_zero(db, clock, people):
    _, boss, pat = people
    for d in (13, 14, 15, 20):
        day(db, pat, date(2026, 10, d), start=(11, 0))
    go(db, clock, level=0)
    (it,) = items(db, action="send_late_reminder")
    assert it.status == "suggested" and "late 4 days in October" in it.title
    assert "13 Oct, 14 Oct, 15 Oct, 20 Oct" in it.params["text"]


def test_an_approved_late_reminder_goes_in_the_app_to_the_person_and_their_manager(db, clock, people, quiet):
    hr, boss, pat = people
    for d in (13, 14, 15, 20):
        day(db, pat, date(2026, 10, d), start=(11, 0))
    go(db, clock)
    done = rt.decide(db, items(db, action="send_late_reminder")[0].id, True, hr)
    assert done.result == "Reminder sent in the app to Pat and Mona"
    assert {n.employee_id for n in db.query(Notification)} == {pat.id, boss.id}
    assert quiet == []


def test_a_correction_waiting_two_days_reminds_the_approver_by_itself_at_level_two(db, clock, people):
    _, boss, pat = people
    day(db, pat)
    db.add(AttendanceCorrection(employee_id=pat.id, date=date(2026, 10, 16), reason="Forgot to punch",
                                status="pending", created_at=datetime.utcnow() - timedelta(days=3)))
    db.add(AttendanceCorrection(employee_id=pat.id, date=date(2026, 10, 19), reason="Too new",
                                status="pending", created_at=datetime.utcnow()))
    db.commit()
    go(db, clock, level=2)
    (it,) = items(db, action="remind_approver")
    assert it.status == "done" and it.decided_by is None and it.result == "Reminded Mona"
    assert db.query(Notification).filter(Notification.employee_id == boss.id).count() == 1


def test_off_shift_punches_are_notes(db, clock, people):
    day(db, people[2], start=(6, 0), end=(15, 0))
    go(db, clock)
    (it,) = items(db)
    assert it.action is None and it.status == "suggested" and "far outside shift hours" in it.title


def test_the_day_in_short_is_for_company_wide_hr_only(db, clock, people, monkeypatch):
    hr, _, pat = people
    day(db, pat, end=None)
    monkeypatch.setattr(timeguard, "summarise", lambda *a: {"summary": "One check-out is missing.", "ai": True})
    go(db, clock)
    (s,) = summary(db)
    assert s.title == "Tue 20 Oct: 1 of 3 present" and s.detail == "One check-out is missing."
    ev = {e["label"]: e["value"] for e in s.evidence}
    assert ev["Check-outs to add"] == "1" and ev["Waiting for you"] == "1" and ev["Written by"].startswith("AI")
    seen_by = lambda: {i["title"] for i in agents_router.items(state="open", agent=KEY, limit=50, db=db, _=hr)}  # noqa: E731
    assert s.title in seen_by()
    db.info[org_scope.SCOPE_KEY] = org_scope.Scope(frozenset({1}), {hr.id, pat.id}, set(), "Nimbus")
    try:
        assert s.title not in seen_by() and len(seen_by()) == 1        # Pat's own item still shows
    finally:
        db.info.pop(org_scope.SCOPE_KEY)


def test_nothing_is_suggested_twice(db, clock, people):
    day(db, people[2], end=None)
    go(db, clock)
    first = db.query(AgentItem).count()
    assert go(db, clock).items == 0 and db.query(AgentItem).count() == first


def test_the_daily_job_leaves_it_to_the_site_time_job(db, clock, people):
    day(db, people[2], end=None)
    rt.save_settings(db, KEY, enabled=True)
    assert KEY not in rt.run_due(db)
    assert db.query(AgentItem).count() == 0


def test_it_runs_once_at_six_in_each_site_s_own_time(db, clock, people):
    dubai = Location(name="Dubai Yard", timezone="Asia/Dubai", is_active=True)
    db.add(dubai)
    db.commit()
    gulf = make_employee(db, "Omar")
    gulf.location_id = dubai.id
    db.commit()
    day(db, people[2], end=None)
    day(db, gulf, end=None)
    rt.save_settings(db, KEY, enabled=True)
    def at(h, m, tz="Asia/Kolkata"):
        clock(datetime(2026, 10, 21, h, m), tz)
        return rt.run_site_hour(db)
    assert at(5, 40) == {}
    assert at(6, 5) == {KEY: "done"}
    assert {i.employee_id for i in items(db)} == {people[2].id}           # Dubai is still 04:35
    assert at(6, 20) == {}                                                # once a day
    assert at(6, 10, "Asia/Dubai") == {KEY: "done"}
    assert {i.employee_id for i in items(db)} == {people[2].id, gulf.id}
    assert len(summary(db)) == 2


def test_the_agent_card_shows_its_hour(db, people):
    hr = people[0]
    agents_router.change_settings(KEY, agents_router.SettingsIn(hour=5), db=db, me=hr)
    row = next(a for a in agents_router.list_agents(db=db, _=hr) if a["key"] == KEY)
    assert (row["hour"], row["level"], row["schedule"]) == (5, 1, "Daily 05:00, each site's own time")


def test_the_day_in_short_comes_first_and_survives_the_item_limit(db, clock, people, monkeypatch):
    monkeypatch.setattr(rt, "MAX_ITEMS", 2)
    for p in people:
        day(db, p, end=None)
    run = go(db, clock)
    assert run.status == "done" and run.items == 2
    made = db.query(AgentItem).filter(AgentItem.agent == KEY).order_by(AgentItem.id).all()
    assert made[-1].employee_id is None                                  # newest: shown first in the Inbox
    ev = {e["label"]: e["value"] for e in made[-1].evidence}
    assert ev["Check-outs to add"] == "3" and ev["Left for the next run"] == "2"
    monkeypatch.setattr(rt, "MAX_ITEMS", 200)
    assert len(items(db, action="add_checkout")) == 1 and go(db, clock).items == 2   # the rest come next time


def test_a_check_in_after_the_shift_end_is_a_note_for_hr(db, clock, people):
    day(db, people[2], start=(19, 55), end=None)
    go(db, clock)
    (it,) = items(db)
    assert it.action is None and "no check-out" in it.title
    assert it.detail == ("Checked in at 19:55 and never checked out; the end of the General shift (19:00) is not after "
                         "the check-in. Set the times in Timesheets.")
