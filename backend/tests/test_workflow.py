"""Phase 10 C: delegation, approval SLAs and automations.

    pytest tests/test_workflow.py -v
"""
from datetime import date, datetime, timedelta

import pytest

from app.core.dependencies import is_manager_of, team_member_ids
from app.models.leave import LeaveRequest
from app.models.notification import Notification
from app.models.org import OvertimeApproval
from app.models.task import Task
from app.models.workflow import ApprovalDelegation, ApprovalReminder, AutomationRule, AutomationRun
from app.services import inbox, webhooks, workflow
from test_punches import db, make_employee  # noqa: F401  (fixtures)

pytestmark = pytest.mark.unit
TODAY = date.today()


def team(db):
    hr = make_employee(db, "Hr", role="admin")
    head = make_employee(db, "Head", role="manager")
    boss = make_employee(db, "Boss", role="manager", manager=head)
    cover = make_employee(db, "Cover", role="manager", manager=boss)     # stands in; reports to Boss
    ravi = make_employee(db, "Ravi", manager=boss)
    return hr, head, boss, cover, ravi


def delegate(db, frm, to, start=TODAY, end=TODAY + timedelta(days=5), revoked=False):
    d = ApprovalDelegation(delegator_id=frm.id, delegate_id=to.id, start_date=start, end_date=end,
                           revoked_at=datetime.utcnow() if revoked else None)
    db.add(d)
    db.commit()
    return d


def test_a_stand_in_decides_for_the_away_managers_team_but_never_for_themself(db):
    hr, head, boss, cover, ravi = team(db)
    assert not is_manager_of(cover, ravi.id, db)
    delegate(db, boss, cover)
    assert is_manager_of(cover, ravi.id, db)
    assert not is_manager_of(cover, cover.id, db)                         # Cover reports to Boss: still not their own
    assert set(team_member_ids(cover, db)) == {ravi.id}
    assert is_manager_of(boss, ravi.id, db)                               # the manager keeps their rights


def test_a_delegation_counts_only_on_its_dates_and_until_revoked(db):
    hr, head, boss, cover, ravi = team(db)
    delegate(db, boss, cover, start=TODAY + timedelta(days=1))
    delegate(db, boss, cover, start=TODAY - timedelta(days=9), end=TODAY - timedelta(days=1))
    delegate(db, boss, cover, revoked=True)
    assert not is_manager_of(cover, ravi.id, db) and team_member_ids(cover, db) == []
    assert workflow.delegators_for(db, cover, TODAY + timedelta(days=2)) == [boss.id]


def test_the_stand_in_sees_the_teams_requests_in_their_inbox(db):
    hr, head, boss, cover, ravi = team(db)
    for e in (ravi, cover):
        db.add(LeaveRequest(employee_id=e.id, leave_type="casual", start_date=TODAY, end_date=TODAY,
                            days_requested=1, status="pending", reason="x"))
    db.commit()
    assert inbox.items_for(db, cover) == []
    delegate(db, boss, cover)
    assert [i["employee"]["name"] for i in inbox.items_for(db, cover)] == ["Ravi"]    # not Cover's own


def test_sla_reminds_then_escalates_once_each(db):
    hr, head, boss, cover, ravi = team(db)
    now = datetime.utcnow()
    leave = LeaveRequest(employee_id=ravi.id, leave_type="casual", start_date=TODAY, end_date=TODAY, days_requested=1,
                         status="pending", reason="x", created_at=now - timedelta(hours=30))
    ot = OvertimeApproval(employee_id=ravi.id, date=TODAY, hours=2, status="pending", created_at=now - timedelta(hours=2))
    db.add_all([leave, ot])
    db.commit()
    delegate(db, boss, cover)

    assert workflow.run_sla(db, now) == {"reminders": 1, "escalations": 0}            # leave 30 h > 24; OT 2 h < 12
    to = {n.employee_id for n in db.query(Notification).filter_by(title="Waiting for your approval")}
    assert to == {boss.id, cover.id}                                                  # the manager and the stand-in
    assert workflow.run_sla(db, now) == {"reminders": 0, "escalations": 0}            # once only

    later = now + timedelta(hours=20)                                                 # leave 50 h > 48; OT 22 h > 12
    assert workflow.run_sla(db, later) == {"reminders": 1, "escalations": 1}
    esc = {n.employee_id for n in db.query(Notification).filter_by(title="Overdue approval")}
    assert esc == {head.id, hr.id}                                                    # skip-level manager and HR
    assert db.query(ApprovalReminder).count() == 3
    assert all(n.category == "approval" for n in db.query(Notification))


def test_sla_goes_to_hr_when_hr_must_decide_or_there_is_no_manager(db):
    hr, head, boss, cover, ravi = team(db)
    loner = make_employee(db, "Loner")
    db.add_all([LeaveRequest(employee_id=loner.id, leave_type="casual", start_date=TODAY, end_date=TODAY, days_requested=1,
                             status="pending", reason="x", created_at=datetime.utcnow() - timedelta(hours=25)),
                LeaveRequest(employee_id=ravi.id, leave_type="casual", start_date=TODAY, end_date=TODAY, days_requested=1,
                             status="pending_hr", reason="x", created_at=datetime.utcnow() - timedelta(hours=25))])
    db.commit()
    assert workflow.run_sla(db)["reminders"] == 2
    assert {n.employee_id for n in db.query(Notification)} == {hr.id}


def test_sla_settings_are_checked(db):
    assert workflow.sla_settings(db)["leave"] == {"remind_hours": 24, "escalate_hours": 48}
    out = workflow.save_sla(db, {"leave": {"remind_hours": 4, "escalate_hours": 8}})
    assert out["leave"] == {"remind_hours": 4, "escalate_hours": 8} and workflow.sla_settings(db) == out
    with pytest.raises(ValueError):
        workflow.save_sla(db, {"overtime": {"remind_hours": 30}})                    # past the escalation (24)


def test_conditions(db):
    data = {"days": 4, "leave_type": "Sick", "employee": {"department": "Welding"}}
    m = workflow.matches
    assert m([], data)
    assert m([{"field": "days", "op": "gte", "value": "3"}, {"field": "leave_type", "op": "eq", "value": "sick"}], data)
    assert not m([{"field": "days", "op": "gt", "value": 4}], data)
    assert m([{"field": "leave_type", "op": "in", "value": "casual, sick".replace(" ", "")}], data)
    assert m([{"field": "employee.department", "op": "contains", "value": "weld"}], data)
    assert not m([{"field": "missing", "op": "gte", "value": 1}], data)               # a missing number never matches
    assert m([{"field": "leave_type", "op": "ne", "value": "casual"}], data)


def test_an_automation_notifies_and_makes_tasks_when_its_event_fires(db):
    hr, head, boss, cover, ravi = team(db)
    db.add_all([
        AutomationRule(name="Long sick leave", event="leave.requested",
                       conditions=[{"field": "days", "op": "gte", "value": 3}],
                       actions=[{"type": "notify", "to": "manager", "title": "{name} asked for {days} days"},
                                {"type": "task", "to": "hr", "title": "Collect a medical certificate from {employee_code}",
                                 "due_in_days": 2, "priority": "high"}]),
        AutomationRule(name="Off", event="leave.requested", conditions=[], is_active=False,
                       actions=[{"type": "notify", "to": "hr", "title": "never"}]),
        AutomationRule(name="Other event", event="employee.created", conditions=[],
                       actions=[{"type": "notify", "to": "hr", "title": "never"}])])
    db.commit()
    webhooks.emit(db, "leave.requested", {"employee_id": ravi.id, "employee_code": "E1", "name": "Ravi", "days": 1})
    assert db.query(Notification).count() == 0 and db.query(AutomationRun).count() == 0      # 1 day: no match
    webhooks.emit(db, "leave.requested", {"employee_id": ravi.id, "employee_code": "E1", "name": "Ravi", "days": 4})
    n = db.query(Notification).one()
    assert (n.employee_id, n.title, n.category) == (boss.id, "Ravi asked for 4 days", "automation")
    t = db.query(Task).one()
    assert (t.employee_id, t.title, t.priority, t.due_date) == (hr.id, "Collect a medical certificate from E1", "high",
                                                                 TODAY + timedelta(days=2))
    rule = db.query(AutomationRule).filter_by(name="Long sick leave").one()
    run = db.query(AutomationRun).one()
    assert rule.run_count == 1 and run.ok and run.detail == "notified 1; 1 task(s)"


def test_a_broken_rule_is_logged_and_never_breaks_the_event(db):
    hr, *_ = team(db)
    db.add(AutomationRule(name="Bad", event="employee.created", conditions=[],
                          actions=[{"type": "task", "to": "hr", "title": "x", "due_in_days": "soon"}]))
    db.commit()
    webhooks.emit(db, "employee.created", {"employee_id": hr.id, "name": "New"})     # must not raise
    run = db.query(AutomationRun).one()
    assert run.ok is False and "ValueError" in run.detail
    assert db.query(Task).count() == 0
