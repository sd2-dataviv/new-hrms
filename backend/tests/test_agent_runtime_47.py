"""Roadmap 47 B: the Agent Runtime, the Agent Inbox and the Needs Check Reviewer (unit, in-memory SQLite)."""
from datetime import date, datetime, timedelta

import pytest

from app.models.agent import AgentItem, AgentRun
from app.models.notification import Notification
from app.models.security import LoginEvent
from app.models.timesheet import AttendanceCorrection
from app.routers import agents as agents_router
from app.services import agent_runtime as rt
from app.services import attendance_status
from test_missed_day_47 import DAY, all_but, outage  # noqa: F401
from test_office_mode_45 import WORKDAYS, company, emp, november, pay, work  # noqa: F401  (fixtures)
from test_punches import db, make_employee  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit
KEY = "needs_check_reviewer"
TODAY = date(2026, 10, 20)           # six days after DAY: past the 3-day wait


@pytest.fixture
def hr(db):
    h = make_employee(db, "Hema", role="admin")
    for d in WORKDAYS:                       # HR was in all month: only Pat has a missed day
        work(db, h, d)
    return h


@pytest.fixture
def down(db, emp):
    """A company where Pat has no punch on 14 Oct while the entry camera was down."""
    company(db)
    all_but(db, emp)
    outage(db, datetime(2026, 10, 14, 3, 40), datetime(2026, 10, 14, 6, 10))
    return emp


def go(db, level=1, today=TODAY):
    rt.save_settings(db, KEY, enabled=True, level=level)
    return rt.run_agent(db, KEY, "manual", today=today)


def items(db):
    return db.query(AgentItem).order_by(AgentItem.id).all()


def test_a_day_with_no_sign_of_work_waits_for_approval(db, down):
    run = go(db)
    assert (run.status, run.items, run.trigger) == ("done", 1, "manual")
    (it,) = items(db)
    assert (it.status, it.action, it.employee_id, it.day) == ("pending_approval", "mark_unpaid", down.id, DAY)
    assert "no sign of work" in it.title and {e["label"] for e in it.evidence} >= {"Why", "Sign-ins that day"}


def test_level_zero_only_suggests(db, down):
    go(db, level=0)
    (it,) = items(db)
    assert it.status == "suggested" and it.level == 0


def test_the_same_day_is_not_suggested_twice_even_after_dismissal(db, down, hr):
    go(db)
    rt.decide(db, items(db)[0].id, False, hr)
    assert go(db).items == 0 and len(items(db)) == 1


def test_a_sign_in_or_correction_that_day_is_a_note_not_an_action(db, down):
    db.add(LoginEvent(employee_id=down.id, ok=True, ip_address="8.8.8.8", at=datetime(2026, 10, 14, 6, 0)))
    db.commit()
    go(db)
    (it,) = items(db)
    assert it.action is None and it.status == "suggested" and "likely worked" in it.title


def test_recent_days_are_left_for_the_person_to_confirm(db, down):
    assert go(db, today=date(2026, 10, 16)).items == 0          # only 2 days ago


def test_approving_marks_the_day_unpaid_once(db, down, hr):
    go(db)
    it = items(db)[0]
    done = rt.decide(db, it.id, True, hr)
    assert (done.status, done.decided_by) == ("done", hr.id) and "marked unpaid" in done.result
    assert attendance_status.statuses_for_range(db, down, DAY, DAY)[DAY][0].status == "unpaid_leave"
    assert pay(db, down).lop_days == 1
    with pytest.raises(rt.AgentError):
        rt.decide(db, it.id, True, hr)                          # a second click


def test_a_day_settled_meanwhile_is_closed_without_a_change(db, down, hr):
    go(db)
    work(db, down, DAY)                                         # a correction was applied
    done = rt.decide(db, items(db)[0].id, True, hr)
    assert done.status == "done" and "Already settled" in done.result
    assert pay(db, down).lop_days == 0


def test_dismiss_closes_it_and_only_open_items_can_be_dismissed(db, down, hr):
    go(db)
    it = items(db)[0]
    assert rt.decide(db, it.id, False, hr).status == "dismissed"
    with pytest.raises(rt.AgentError):
        rt.decide(db, it.id, False, hr)


def test_level_two_is_refused_for_an_action_that_needs_a_person(db):
    with pytest.raises(rt.AgentError):
        rt.save_settings(db, KEY, level=2)
    assert rt.settings_of(db, KEY) == {"enabled": False, "level": 0}


def test_money_and_exit_actions_can_never_be_registered():
    for name in ("payout", "terminate", "send_offer", "change_salary"):
        with pytest.raises(ValueError):
            rt.AgentSpec(key="x", name="x", description="x", run=lambda c: None,
                         actions={name: rt.ActionSpec(lambda *a: "", "x")})


def test_an_agent_that_fails_leaves_a_failed_run_and_no_items(db, monkeypatch):
    def boom(ctx):
        ctx.suggest(title="half done")
        raise RuntimeError("model down")
    monkeypatch.setitem(rt.REGISTRY, "boom", rt.AgentSpec("boom", "Boom", "x", boom))
    run = rt.run_agent(db, "boom", "manual")
    assert (run.status, run.items) == ("failed", 0) and "model down" in run.error
    assert db.query(AgentItem).count() == 0
    assert rt.run_agent(db, "boom", "manual").status == "failed"      # a failed run does not lock it


def test_the_item_limit_stops_a_run_early_and_keeps_what_it_made(db, monkeypatch):
    monkeypatch.setattr(rt, "MAX_ITEMS", 2)
    def many(ctx):
        for i in range(5):
            ctx.suggest(title=f"item {i}")
    monkeypatch.setitem(rt.REGISTRY, "many", rt.AgentSpec("many", "Many", "x", many))
    run = rt.run_agent(db, "many", "manual")
    assert (run.status, run.items) == ("done", 2) and "stopped early" in run.summary


def test_one_agent_cannot_run_twice_at_once(db, monkeypatch):
    monkeypatch.setitem(rt.REGISTRY, "slow", rt.AgentSpec("slow", "Slow", "x", lambda c: None))
    db.add(AgentRun(agent="slow", status="running", started_at=datetime.utcnow()))
    db.commit()
    with pytest.raises(rt.AgentError):
        rt.run_agent(db, "slow", "manual")
    db.query(AgentRun).update({"started_at": datetime.utcnow() - timedelta(minutes=30)})
    db.commit()
    assert rt.run_agent(db, "slow", "manual").status == "done"        # a stuck run stops blocking


def test_the_daily_job_runs_only_enabled_agents_then_expires_and_tells_hr(db, down, hr):
    assert "needs_check_reviewer" not in rt.run_due(db, TODAY)
    rt.save_settings(db, KEY, enabled=True, level=1)
    out = rt.run_due(db, TODAY)
    assert out[KEY] == "done" and out["digest"] == {"told": 1, "open": 1}
    n = db.query(Notification).filter(Notification.employee_id == hr.id, Notification.category == "agents").one()
    assert "1 waiting for your approval" in n.message
    db.query(AgentItem).update({"created_at": datetime.utcnow() - timedelta(days=20)})
    db.commit()
    assert rt.expire_old(db) == 1 and items(db)[0].status == "expired"


def test_the_inbox_endpoints(db, down, hr):
    go(db)
    rows = agents_router.list_agents(db=db, _=hr)
    assert rows[0]["key"] == KEY and rows[0]["enabled"] and rows[0]["level"] == 1 and rows[0]["waiting"] == 1
    got = agents_router.items(state="open", agent=None, limit=50, db=db, _=hr)
    assert got[0]["employee_name"] == down.name and got[0]["action_label"] == "Mark Unpaid"
    assert agents_router.runs(limit=5, agent=None, db=db, _=hr)[0]["status"] == "done"
    out = agents_router.approve(got[0]["id"], db=db, me=hr)
    assert out["status"] == "done"
    assert agents_router.items(state="open", agent=None, limit=50, db=db, _=hr) == []
    assert agents_router.items(state="all", agent=None, limit=50, db=db, _=hr)[0]["status"] == "done"
