"""
Phase 10 C: delegation, approval SLAs (reminders and escalation) and automations.

  delegators_for(db, user, day)     whose approvals `user` stands in for today
  sla_settings(db) / save_sla(...)  hours before a reminder / an escalation, per kind
  run_sla(db, now)                  the scheduler: remind the approver, then escalate to the
                                    skip-level manager and HR (each once per request)
  run_automations(db, event, data)  matching rules' actions, logged per run
"""
from __future__ import annotations

import json
import logging
from datetime import date, datetime, timedelta

from sqlalchemy.orm import Session

from app.models.app_setting import AppSetting
from app.models.employee import Employee
from app.models.workflow import ApprovalDelegation, ApprovalReminder, AutomationRule, AutomationRun

log = logging.getLogger(__name__)
SLA_KEY = "approval_sla"
SLA_DEFAULTS = {"leave": {"remind_hours": 24, "escalate_hours": 48},
                "overtime": {"remind_hours": 12, "escalate_hours": 24},
                "correction": {"remind_hours": 24, "escalate_hours": 72},
                # Phase 14 A: the manager's step and HR / Finance's step of expense claims and trips
                "expense": {"remind_hours": 48, "escalate_hours": 96},
                "expense_hr": {"remind_hours": 48, "escalate_hours": 120},
                "travel": {"remind_hours": 24, "escalate_hours": 48},
                "travel_hr": {"remind_hours": 24, "escalate_hours": 48},
                "headcount_plan": {"remind_hours": 48, "escalate_hours": 120}}       # 34 B
OPS = ("eq", "ne", "in", "gte", "lte", "gt", "lt", "contains")
ACTION_TYPES = ("notify", "task", "whatsapp", "start_journey")   # Phase 11 A: the last two
RECIPIENTS = ("employee", "manager", "hr")


# ─────────────────────────────────────────────────────────────── delegation

def delegators_for(db: Session, user: Employee, day: date | None = None) -> list[int]:
    """Managers whose team `user` decides for today (active delegations to them)."""
    day = day or date.today()
    return [d.delegator_id for d in db.query(ApprovalDelegation).filter(
        ApprovalDelegation.delegate_id == user.id, ApprovalDelegation.revoked_at.is_(None),
        ApprovalDelegation.start_date <= day, ApprovalDelegation.end_date >= day)]


def delegates_of(db: Session, manager_id: int, day: date | None = None) -> list[int]:
    day = day or date.today()
    return [d.delegate_id for d in db.query(ApprovalDelegation).filter(
        ApprovalDelegation.delegator_id == manager_id, ApprovalDelegation.revoked_at.is_(None),
        ApprovalDelegation.start_date <= day, ApprovalDelegation.end_date >= day)]


# ─────────────────────────────────────────────────────────────── SLAs

def sla_settings(db: Session) -> dict:
    row = db.get(AppSetting, SLA_KEY)
    try:
        saved = json.loads(row.value) if row and row.value else {}
    except ValueError:
        saved = {}
    return {k: {**v, **(saved.get(k) or {})} for k, v in SLA_DEFAULTS.items()}


def save_sla(db: Session, changes: dict) -> dict:
    cur = sla_settings(db)
    for kind, v in changes.items():
        if kind in cur and isinstance(v, dict):
            cur[kind].update({k: int(x) for k, x in v.items() if k in ("remind_hours", "escalate_hours") and x is not None})
            if cur[kind]["escalate_hours"] <= cur[kind]["remind_hours"]:
                raise ValueError(f"{kind}: escalate after the reminder (more hours)")
    row = db.get(AppSetting, SLA_KEY)
    if row is None:
        db.add(AppSetting(key=SLA_KEY, value=json.dumps(cur)))
    else:
        row.value = json.dumps(cur)
    db.commit()
    return cur


def _hr_heads(db: Session) -> list[Employee]:
    return db.query(Employee).filter(Employee.role == "admin", Employee.is_active == True).all()  # noqa: E712


def _pending(db: Session):
    """(kind, item id, employee, created_at, label, needs_hr, link) for each pending request."""
    from app.models.leave import LeaveRequest
    from app.models.org import OvertimeApproval
    from app.models.timesheet import AttendanceCorrection
    from app.services.leave_policy import short_lapsed
    from app.services.approval_routes import open_keys
    routed = open_keys(db)                                   # §78 A: reminded per step (approval_routes.remind)
    for r in db.query(LeaveRequest).filter(LeaveRequest.status.in_(("pending", "pending_hr"))):
        if short_lapsed(db, r) or ("leave", r.id) in routed:  # a short leave's day is over: nothing to chase
            continue
        yield ("leave", r.id, r.employee, r.created_at, f"leave from {r.start_date:%d %b}", r.status == "pending_hr", "/inbox")
    for r in db.query(OvertimeApproval).filter(OvertimeApproval.status == "pending"):
        if ("overtime", r.id) not in routed:
            yield ("overtime", r.id, r.employee, r.created_at, f"{r.hours:g} h overtime on {r.date:%d %b}", False, "/inbox")
    for c in db.query(AttendanceCorrection).filter(AttendanceCorrection.status == "pending"):
        if ("correction", c.id) not in routed:
            yield ("correction", c.id, c.employee, c.created_at, f"a correction for {c.date:%d %b}", False, "/inbox")
    from app.services import expenses
    yield from (x for x in expenses.pending_for_sla(db) if x[0] not in ("expense", "expense_hr")
                or ("expense", x[1]) not in routed)
    from app.services import manpower                        # 34 B: headcount plans
    yield from manpower.pending_for_sla(db)


def run_sla(db: Session, now: datetime | None = None) -> dict:
    """Remind the approver after remind_hours; after escalate_hours tell the skip-level
    manager and HR. Each request gets each message once."""
    from app.services.notification_service import notify
    now = now or datetime.utcnow()
    sla = sla_settings(db)
    sent = {"reminders": 0, "escalations": 0}
    done = {(r.kind, r.item_id, r.level) for r in db.query(ApprovalReminder)}
    for kind, item_id, emp, created, label, needs_hr, link in list(_pending(db)):
        if emp is None or created is None:
            continue
        age = (now - created).total_seconds() / 3600
        rule = sla[kind]
        manager = db.get(Employee, emp.reporting_manager_id) if emp.reporting_manager_id else None
        approvers = [] if needs_hr or manager is None else [manager.id, *delegates_of(db, manager.id, now.date())]
        if not approvers:
            approvers = [h.id for h in _hr_heads(db) if h.id != emp.id]
        if age >= rule["remind_hours"] and (kind, item_id, 1) not in done:
            for a in set(approvers):
                notify(db, a, title="Waiting for your approval",
                       message=f"{emp.name}'s {label} has waited {int(age)} h.", category="approval", link=link,
                       commit=False)
            db.add(ApprovalReminder(kind=kind, item_id=item_id, level=1, sent_at=now))
            sent["reminders"] += 1
        if age >= rule["escalate_hours"] and (kind, item_id, 2) not in done:
            skip = db.get(Employee, manager.reporting_manager_id) if manager and manager.reporting_manager_id else None
            targets = {h.id for h in _hr_heads(db)} | ({skip.id} if skip else set())
            targets.discard(emp.id)
            for t in targets:
                notify(db, t, title="Overdue approval", category="approval", link=link, commit=False,
                       message=f"{emp.name}'s {label} has waited {int(age)} h"
                               + (f" for {manager.name}" if manager and not needs_hr else "") + ".")
            db.add(ApprovalReminder(kind=kind, item_id=item_id, level=2, sent_at=now))
            sent["escalations"] += 1
    from app.services import approval_routes                 # §78 A: routed requests, per step
    approval_routes.remind(db, now, sla, done, sent)
    db.commit()
    from app.services import recruit_shortlist                # §70: the hiring manager's shortlist (logged there)
    recruit_shortlist.run_sla(db, now)
    return sent


# ─────────────────────────────────────────────────────────────── automations

class _Safe(dict):
    def __missing__(self, key):
        return ""


def _value(data: dict, path: str):
    cur = data
    for part in path.split("."):
        if not isinstance(cur, dict):
            return None
        cur = cur.get(part)
    return cur


def matches(conditions: list[dict], data: dict) -> bool:
    for c in conditions or []:
        v, op, want = _value(data, c.get("field", "")), c.get("op", "eq"), c.get("value")
        try:
            ok = {"eq": lambda: str(v).lower() == str(want).lower(),
                  "ne": lambda: str(v).lower() != str(want).lower(),
                  "in": lambda: str(v).lower() in [str(x).lower() for x in (want if isinstance(want, list) else
                                                                           str(want).split(","))],
                  "contains": lambda: str(want).lower() in str(v).lower(),
                  "gte": lambda: float(v) >= float(want), "lte": lambda: float(v) <= float(want),
                  "gt": lambda: float(v) > float(want), "lt": lambda: float(v) < float(want)}[op]()
        except (TypeError, ValueError, KeyError):
            ok = False
        if not ok:
            return False
    return True


def _people(db: Session, to: str, data: dict) -> list[Employee]:
    emp = db.get(Employee, data.get("employee_id")) if data.get("employee_id") else None
    if to == "employee":
        return [emp] if emp else []
    if to == "manager":
        m = db.get(Employee, emp.reporting_manager_id) if emp and emp.reporting_manager_id else None
        return [m] if m else _hr_heads(db)                 # no manager: HR picks it up
    return _hr_heads(db)


def run_automations(db: Session, event: str, data: dict) -> int:
    """Every active rule for `event` whose conditions match: its actions. Never raises."""
    try:
        rules = db.query(AutomationRule).filter(AutomationRule.event == event, AutomationRule.is_active == True).all()  # noqa: E712
    except Exception:  # noqa: BLE001
        return 0
    ran = 0
    for rule in rules:
        if not matches(rule.conditions, data):
            continue
        ok, notes = True, []
        try:
            fill = _Safe({k: v for k, v in data.items() if not isinstance(v, (dict, list))})
            for a in rule.actions or []:
                people = _people(db, a.get("to", "hr"), data)
                title = str(a.get("title") or rule.name).format_map(fill)[:200]
                message = str(a.get("message") or "").format_map(fill)[:500]
                if a.get("type") == "notify":
                    from app.services.notification_service import notify
                    for p in people:
                        notify(db, p.id, title=title, message=message or title, category="automation",
                               link=a.get("link") or None, commit=False)
                    notes.append(f"notified {len(people)}")
                elif a.get("type") == "task":
                    from app.models.task import Task
                    due = date.today() + timedelta(days=int(a.get("due_in_days") or 0)) if a.get("due_in_days") is not None else None
                    for p in people:
                        db.add(Task(employee_id=p.id, title=title, description=message or None,
                                    priority=a.get("priority") or "medium", due_date=due, status="pending"))
                    notes.append(f"{len(people)} task(s)")
                elif a.get("type") == "whatsapp":
                    from app.services import messaging
                    sent = sum(1 for p in people if messaging.notify_employee(db, p, "hr_message",
                                                                                message=message or title))
                    notes.append(f"WhatsApp {sent}/{len(people)}")
                elif a.get("type") == "start_journey":
                    from app.models.journey import JourneyTemplate
                    from app.services import journeys
                    emp = db.get(Employee, data.get("employee_id")) if data.get("employee_id") else None
                    if emp is None:
                        raise ValueError("this event has no employee")
                    tpl = db.get(JourneyTemplate, a["template_id"]) if a.get("template_id") else None
                    j = journeys.start(db, a.get("journey_kind") or "onboarding", emp, date.today(), tpl, commit=False)
                    db.flush()
                    notes.append(f"journey {j.template_name} started")
            rule.run_count = (rule.run_count or 0) + 1
            rule.last_run_at = datetime.utcnow()
        except Exception as e:  # noqa: BLE001  (a broken rule must not break the HR action)
            ok = False
            notes.append(f"{type(e).__name__}: {e}"[:200])
            log.exception("automation %s on %s", rule.id, event)
        db.add(AutomationRun(rule_id=rule.id, event=event, ok=ok, detail="; ".join(notes)[:500]))
        try:
            db.commit()
            ran += 1
        except Exception:  # noqa: BLE001
            db.rollback()
    return ran
