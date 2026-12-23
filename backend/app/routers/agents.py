"""47 B: the AI agents and their Agent Inbox (HR).

  GET  /agents                       each agent: settings, last run, items waiting
  PUT  /agents/{key}                 {enabled, level, hour}  (0 suggest, 1 approve, 2 act; hour: site-time agents)
  POST /agents/{key}/run             run it now
  GET  /agents/runs                  what ran, when, how it ended
  GET  /agents/items?state=open|all  the Agent Inbox
  POST /agents/items/{id}/approve    runs the item's action, as the HR who approved
  POST /agents/items/{id}/dismiss
"""
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import require_admin
from app.models.agent import OPEN_STATUSES, AgentItem, AgentRun
from app.models.employee import Employee
from app.services import agent_runtime as rt

router = APIRouter(prefix="/agents", tags=["agents"])


class SettingsIn(BaseModel):
    enabled: Optional[bool] = None
    level: Optional[Literal[0, 1, 2]] = None
    hour: Optional[int] = Field(None, ge=0, le=23)


def _err(e: rt.AgentError):
    return HTTPException(e.status, str(e))


def run_view(r: AgentRun) -> dict:
    return {"id": r.id, "agent": r.agent, "trigger": r.trigger, "status": r.status, "items": r.items,
            "summary": r.summary, "error": r.error, "started_at": r.started_at.isoformat() + "Z",
            "ended_at": r.ended_at.isoformat() + "Z" if r.ended_at else None, "started_by": r.started_by}


def _visible(db: Session, q):
    """HR sees items about the people in their scope (the Employee query is already scoped). 58: an item about
    nobody in particular (the day in short) is the whole company's, so only company-wide HR sees it."""
    from app.services import org_scope
    mine = AgentItem.employee_id.in_(db.query(Employee.id))
    return q.filter(mine if org_scope.current(db) is not None else or_(AgentItem.employee_id.is_(None), mine))


def _schedule(spec, cfg: dict) -> str:
    return f"Daily {cfg['hour']:02d}:00, each site's own time" if "hour" in cfg else spec.schedule


def item_view(i: AgentItem, names: dict, specs: dict) -> dict:
    act = specs.get(i.agent).actions.get(i.action) if i.action and specs.get(i.agent) else None
    return {"id": i.id, "agent": i.agent, "agent_name": specs[i.agent].name if i.agent in specs else i.agent,
            "employee_id": i.employee_id, "employee_name": names.get(i.employee_id),
            "day": i.day.isoformat() if i.day else None, "title": i.title, "detail": i.detail,
            "evidence": i.evidence or [], "action": i.action, "action_label": act.label if act else None,
            "level": i.level, "status": i.status, "result": i.result, "decided_by": i.decided_by,
            "decided_at": i.decided_at.isoformat() + "Z" if i.decided_at else None,
            "created_at": i.created_at.isoformat() + "Z"}


@router.get("")
def list_agents(db: Session = Depends(get_db), _: Employee = Depends(require_admin)):
    out = []
    for key, spec in rt.load().items():
        last = db.query(AgentRun).filter(AgentRun.agent == key).order_by(AgentRun.id.desc()).first()
        waiting = _visible(db, db.query(AgentItem).filter(AgentItem.agent == key, AgentItem.status.in_(OPEN_STATUSES))).count()
        cfg = rt.settings_of(db, key)
        out.append({"key": key, "name": spec.name, "description": spec.description, "schedule": _schedule(spec, cfg),
                    "max_level": max([a.max_level for a in spec.actions.values()] or [0]),
                    **cfg, "last_run": run_view(last) if last else None, "waiting": waiting})
    return out


@router.put("/{key}")
def change_settings(key: str, body: SettingsIn, db: Session = Depends(get_db), me: Employee = Depends(require_admin)):
    try:
        out = rt.save_settings(db, key, body.enabled, body.level, body.hour)
    except rt.AgentError as e:
        raise _err(e) from None
    from app.services.audit_service import log_action
    log_action(db, "agent_settings", me.id, {"agent": key, **out}, resource_type="agent", resource_id=key)
    return {"key": key, **out}


@router.post("/{key}/run")
def run_now(key: str, db: Session = Depends(get_db), me: Employee = Depends(require_admin)):
    try:
        return run_view(rt.run_agent(db, key, "manual", by=me))
    except rt.AgentError as e:
        raise _err(e) from None


@router.get("/runs")
def runs(limit: int = Query(30, ge=1, le=200), agent: Optional[str] = Query(None, max_length=40),
         db: Session = Depends(get_db), _: Employee = Depends(require_admin)):
    q = db.query(AgentRun)
    if agent:
        q = q.filter(AgentRun.agent == agent)
    return [run_view(r) for r in q.order_by(AgentRun.id.desc()).limit(limit).all()]


@router.get("/items")
def items(state: Literal["open", "all"] = "open", agent: Optional[str] = Query(None, max_length=40),
          limit: int = Query(100, ge=1, le=300), db: Session = Depends(get_db), _: Employee = Depends(require_admin)):
    q = db.query(AgentItem)
    if state == "open":
        q = q.filter(AgentItem.status.in_(OPEN_STATUSES))
    if agent:
        q = q.filter(AgentItem.agent == agent)
    rows = _visible(db, q).order_by(AgentItem.id.desc()).limit(limit).all()
    names = {i: n for i, n in db.query(Employee.id, Employee.name).filter(Employee.id.in_([r.employee_id for r in rows if r.employee_id] or [-1]))}
    return [item_view(r, names, rt.load()) for r in rows]


def _item_for(db: Session, item_id: int) -> AgentItem:
    row = _visible(db, db.query(AgentItem).filter(AgentItem.id == item_id)).first()
    if row is None:
        raise HTTPException(404, "Item not found")
    return row


def _decide(db: Session, item_id: int, approve: bool, me: Employee) -> dict:
    _item_for(db, item_id)
    try:
        row = rt.decide(db, item_id, approve, me)
    except rt.AgentError as e:
        raise _err(e) from None
    names = dict(db.query(Employee.id, Employee.name).filter(Employee.id == row.employee_id)) if row.employee_id else {}
    return item_view(row, names, rt.load())


@router.post("/items/{item_id}/approve")
def approve(item_id: int, db: Session = Depends(get_db), me: Employee = Depends(require_admin)):
    return _decide(db, item_id, True, me)


@router.post("/items/{item_id}/dismiss")
def dismiss(item_id: int, db: Session = Depends(get_db), me: Employee = Depends(require_admin)):
    return _decide(db, item_id, False, me)
