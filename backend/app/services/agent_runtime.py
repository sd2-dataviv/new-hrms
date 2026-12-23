"""47 B: the Agent Runtime. Agents are small code modules (services/agents/*) that look at the data and
leave items in the Agent Inbox; people decide. This module is the one engine they all run on.

  Autonomy (per agent, a setting, default 0):
    0  suggest   the item is shown; nothing can be run from it ("Mark Seen")
    1  approve   an action item waits for HR's Approve (then the registered action runs, as that HR)
    2  act       the registered action runs at once and is reported (only actions that allow it)
  NEVER: money out, offer letters, exits are not registered as actions here, and an agent that tries is refused.

  run_agent(db, key, trigger, by)      one run: limits, a lock, an audit row, items written, errors kept
  decide(db, item_id, approve, actor)  Approve (runs the action) / Dismiss; atomic, once
  run_due(db, today)                   the daily job: every enabled agent, then expiry, then HR's digest
  run_site_hour(db, now)               every half hour: a site-time agent (58) for the sites where it is now its hour

The agent's own text (an employee's note, a camera's message) is data in an item, never an instruction.
"""
from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Callable

from sqlalchemy.orm import Session

from app.models.agent import OPEN_STATUSES, AgentItem, AgentRun
from app.models.app_setting import AppSetting

MAX_ITEMS = 200                    # per run
MAX_SECONDS = 120                  # per run
LOCK_MINUTES = 10                  # a run still "running" this long blocks another of the same agent
EXPIRE_DAYS = 14                   # a waiting approval older than this lapses
NEVER = {"payout", "pay_salary", "send_offer", "terminate", "change_salary", "delete_employee"}


class AgentError(Exception):
    """Shown to HR as is (409 / 404 / 422 in the router)."""
    def __init__(self, message: str, status: int = 409):
        super().__init__(message)
        self.status = status


class ActionSkipped(Exception):
    """The action no longer applies (the day was settled meanwhile): the item is closed, not failed."""


class LimitReached(Exception):
    pass


@dataclass
class ActionSpec:
    fn: Callable                   # fn(db, item, actor) -> result text; actor is None only at level 2
    label: str                     # the button: "Mark Unpaid"
    max_level: int = 1             # 2 only for actions that need no person's name


@dataclass
class AgentSpec:
    key: str
    name: str
    description: str
    run: Callable                  # run(ctx)
    actions: dict[str, ActionSpec] = field(default_factory=dict)
    schedule: str = "Daily 07:30"
    default_level: int = 0
    site_hour: int | None = None   # 58: runs at this hour of each site's own time (HR may change it), not in run_due

    def __post_init__(self):
        bad = NEVER & set(self.actions)
        if bad:
            raise ValueError(f"Agent {self.key}: {sorted(bad)} can never be an agent action")


REGISTRY: dict[str, AgentSpec] = {}


def register(spec: AgentSpec) -> AgentSpec:
    REGISTRY[spec.key] = spec
    return spec


def load() -> dict[str, AgentSpec]:
    from app.services.agents import needs_check_reviewer  # noqa: F401  (registers itself; listed in this order)
    from app.services.agents import attendance_agent  # noqa: F401
    from app.services.agents import payroll_agent  # noqa: F401
    return REGISTRY


# ─────────────────────────────────────────────────────────────────────────── settings

def _key(agent: str) -> str:
    return f"agent:{agent}"


def settings_of(db: Session, agent: str) -> dict:
    """{"enabled": bool, "level": 0-2} (+ "hour" for a site-time agent); off and its default level until HR changes it."""
    row = db.get(AppSetting, _key(agent))
    try:
        v = json.loads(row.value) if row and row.value else {}
    except ValueError:
        v = {}
    spec = load().get(agent)
    top = max([a.max_level for a in spec.actions.values()] or [0]) if spec else 0
    level = v.get("level", spec.default_level if spec else 0)
    out = {"enabled": bool(v.get("enabled", False)), "level": min(level, top) if level in (0, 1, 2) else 0}
    if spec is not None and spec.site_hour is not None:
        hour = v.get("hour", spec.site_hour)
        out["hour"] = hour if isinstance(hour, int) and 0 <= hour <= 23 else spec.site_hour
    return out


def save_settings(db: Session, agent: str, enabled: bool | None = None, level: int | None = None,
                  hour: int | None = None) -> dict:
    spec = load().get(agent)
    if spec is None:
        raise AgentError("No such agent", 404)
    cur = settings_of(db, agent)
    top = max([a.max_level for a in spec.actions.values()] or [0])
    if level is not None:
        if level not in (0, 1, 2) or level > top:
            raise AgentError(f"{spec.name} can work at levels 0 to {top}", 422)
        cur["level"] = level
    if hour is not None:
        if spec.site_hour is None:
            raise AgentError(f"{spec.name} runs at a fixed time", 422)
        if not 0 <= hour <= 23:
            raise AgentError("Pick an hour from 00 to 23", 422)
        cur["hour"] = hour
    if enabled is not None:
        cur["enabled"] = bool(enabled)
    row = db.get(AppSetting, _key(agent))
    if row is None:
        db.add(AppSetting(key=_key(agent), value=json.dumps(cur)))
    else:
        row.value = json.dumps(cur)
    db.commit()
    return cur


# ─────────────────────────────────────────────────────────────────────────── running

class Context:
    """What an agent gets: the session, its level, and suggest()."""

    def __init__(self, db: Session, spec: AgentSpec, run: AgentRun, level: int, today: date, zones=None):
        self.db, self.spec, self.run, self.level, self.today = db, spec, run, level, today
        self.zones = zones             # 58: only the sites in these timezones (None: every site)
        self.started = time.monotonic()
        self.made = 0
        self.summary = None            # an agent may set its own run summary

    def suggest(self, *, title: str, employee_id: int | None = None, day: date | None = None, detail: str | None = None,
                evidence: list | None = None, action: str | None = None, params: dict | None = None,
                key: str | None = None) -> AgentItem | None:
        """One item. A key already seen for this agent (any status) is not made again. None: skipped."""
        if self.made >= MAX_ITEMS or time.monotonic() - self.started > MAX_SECONDS:
            raise LimitReached(f"Stopped after {self.made} items / {MAX_SECONDS} s")
        if action is not None and action not in self.spec.actions:
            raise ValueError(f"{self.spec.key}: action {action!r} is not registered")
        if key and self.db.query(AgentItem.id).filter(AgentItem.agent == self.spec.key, AgentItem.dedupe_key == key).first():
            return None
        lvl = min(self.level, self.spec.actions[action].max_level) if action else 0
        item = AgentItem(run_id=self.run.id, agent=self.spec.key, employee_id=employee_id, day=day, title=title[:200],
                         detail=detail, evidence=evidence or [], action=action, params=params or {}, level=lvl,
                         dedupe_key=key, status="pending_approval" if (action and lvl == 1) else "suggested")
        self.db.add(item)
        self.db.flush()
        self.made += 1
        if action and lvl == 2:
            self.db.commit()           # a failed action rolls back only itself
            _execute(self.db, item, None)
        return item


def _now() -> datetime:
    return datetime.utcnow()


def run_agent(db: Session, key: str, trigger: str = "schedule", by=None, today: date | None = None,
              zones=None) -> AgentRun:
    spec = load().get(key)
    if spec is None:
        raise AgentError("No such agent", 404)
    cutoff = _now() - timedelta(minutes=LOCK_MINUTES)
    if db.query(AgentRun.id).filter(AgentRun.agent == key, AgentRun.status == "running", AgentRun.started_at > cutoff).first():
        raise AgentError(f"{spec.name} is already running")
    run = AgentRun(agent=key, trigger=trigger, started_by=getattr(by, "id", None))
    db.add(run)
    db.commit()
    level = settings_of(db, key)["level"]
    ctx = Context(db, spec, run, level, today or date.today(), zones)
    try:
        spec.run(ctx)
        run.status, run.summary = "done", (ctx.summary or f"{ctx.made} item(s)")[:300]
    except LimitReached as e:
        run.status, run.summary, run.error = "done", f"{ctx.made} item(s), stopped early", str(e)[:300]
    except Exception as e:  # noqa: BLE001 - one agent's failure must not touch anything else
        db.rollback()
        run = db.get(AgentRun, run.id)
        run.status, run.error, run.summary = "failed", f"{type(e).__name__}: {e}"[:300], None
        ctx.made = 0
    run.items, run.ended_at = ctx.made if run.status == "done" else 0, _now()
    db.commit()
    from app.services.audit_service import log_action
    log_action(db, "agent_run", getattr(by, "id", None),
               {"agent": key, "trigger": trigger, "status": run.status, "items": run.items, "level": level},
               resource_type="agent_run", resource_id=run.id)
    return run


# ─────────────────────────────────────────────────────────────────────────── deciding

def _execute(db: Session, item: AgentItem, actor) -> None:
    """Run the item's action; the item ends done / failed. Never raises."""
    from app.services.audit_service import log_action
    act = REGISTRY[item.agent].actions[item.action]
    try:
        item.result = (act.fn(db, item, actor) or "Done")[:300]
        item.status = "done"
    except ActionSkipped as e:
        item.result, item.status = str(e)[:300], "done"
    except Exception as e:  # noqa: BLE001
        db.rollback()
        item = db.get(AgentItem, item.id)
        item.result, item.status = f"{getattr(e, 'detail', e)}"[:300], "failed"
    item.decided_by, item.decided_at = getattr(actor, "id", None), _now()
    log_action(db, "agent_item_action", getattr(actor, "id", None),
               {"agent": item.agent, "item": item.id, "action": item.action, "employee_id": item.employee_id,
                "status": item.status, "by": "person" if actor else "agent", "result": item.result},
               resource_type="agent_item", resource_id=item.id)


def decide(db: Session, item_id: int, approve: bool, actor) -> AgentItem:
    load()
    item = db.get(AgentItem, item_id)
    if item is None:
        raise AgentError("Item not found", 404)
    if approve:
        # one claim: a second click (or a second HR) finds it already taken
        n = (db.query(AgentItem).filter(AgentItem.id == item_id, AgentItem.status == "pending_approval")
             .update({"status": "approving"}, synchronize_session=False))
        db.commit()
        if n != 1:
            raise AgentError("This item is not waiting for approval any more")
        db.refresh(item)
        _execute(db, item, actor)
        db.commit()
        return item
    if item.status not in OPEN_STATUSES:
        raise AgentError("This item is already closed")
    item.status, item.decided_by, item.decided_at = "dismissed", actor.id, _now()
    from app.services.audit_service import log_action
    log_action(db, "agent_item_dismissed", actor.id, {"agent": item.agent, "item": item.id},
               resource_type="agent_item", resource_id=item.id)
    db.commit()
    return item


# ─────────────────────────────────────────────────────────────────────────── the daily job

def expire_old(db: Session, now: datetime | None = None) -> int:
    cutoff = (now or _now()) - timedelta(days=EXPIRE_DAYS)
    n = (db.query(AgentItem).filter(AgentItem.status == "pending_approval", AgentItem.created_at < cutoff)
         .update({"status": "expired", "result": "Not decided in time"}, synchronize_session=False))
    db.commit()
    return n


def digest(db: Session) -> dict:
    """One notice to each company-wide HR admin: how many items wait. {"told": n, "open": n}."""
    from app.models.employee import Employee
    from app.models.org import HRScope
    from app.services.notification_service import notify
    waiting = db.query(AgentItem).filter(AgentItem.status.in_(OPEN_STATUSES)).count()
    if not waiting:
        return {"told": 0, "open": 0}
    approvals = db.query(AgentItem).filter(AgentItem.status == "pending_approval").count()
    scoped = {i for (i,) in db.query(HRScope.employee_id).execution_options(skip_scope=True).distinct()}
    told = 0
    for hr in db.query(Employee).filter(Employee.role == "admin", Employee.is_active == True).all():  # noqa: E712
        if hr.id in scoped:
            continue
        notify(db, hr.id, title="AI agents: items for you",
               message=f"{waiting} item(s) in the Agent Inbox, {approvals} waiting for your approval.",
               category="agents", link="/agents", commit=False)
        told += 1
    db.commit()
    return {"told": told, "open": waiting}


def run_due(db: Session, today: date | None = None) -> dict:
    """Every enabled agent once, then expiry and the digest. One agent's failure is its own run's."""
    out = {}
    for key, spec in load().items():
        if spec.site_hour is not None or not settings_of(db, key)["enabled"]:
            continue
        try:
            r = run_agent(db, key, "schedule", today=today)
            out[key] = r.status
        except AgentError as e:
            out[key] = f"skipped: {e}"
    out["expired"] = expire_old(db)
    out["digest"] = digest(db)
    return out


def run_site_hour(db: Session, now: datetime | None = None) -> dict:
    """58: each enabled site-time agent, once a day per timezone, for the sites where it is now its hour."""
    from app.models.location import Location
    from app.services import location_service
    instant = now or location_service.utc_now()
    zones = {tz for (tz,) in db.query(Location.timezone).execution_options(skip_scope=True)
             .filter(Location.is_active == True).distinct()} or {location_service.FALLBACK_TIMEZONE}  # noqa: E712
    out = {}
    for key, spec in load().items():
        cfg = settings_of(db, key)
        if spec.site_hour is None or not cfg["enabled"]:
            continue
        due = {}
        for tz in sorted(zones):
            local = location_service.local_time(instant, tz)
            if local.hour == cfg["hour"] and local.minute < 30 and _last_day(db, key, tz) != local.date():
                due[tz] = local.date()
        if not due:
            continue
        try:
            r = run_agent(db, key, "schedule", zones=set(due))
            out[key] = r.status
        except AgentError as e:
            out[key] = f"skipped: {e}"
            continue
        for tz, day in due.items():
            _set_last_day(db, key, tz, day)
    return out


def _ran_key(key: str, tz: str) -> str:
    return f"{_key(key)}:ran:{tz}"[:100]


def _last_day(db: Session, key: str, tz: str) -> date | None:
    row = db.get(AppSetting, _ran_key(key, tz))
    try:
        return date.fromisoformat(row.value) if row and row.value else None
    except ValueError:
        return None


def _set_last_day(db: Session, key: str, tz: str, day: date) -> None:
    row = db.get(AppSetting, _ran_key(key, tz))
    if row is None:
        db.add(AppSetting(key=_ran_key(key, tz), value=day.isoformat()))
    else:
        row.value = day.isoformat()
    db.commit()
