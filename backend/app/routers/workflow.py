"""
Phase 10 C: delegation, approval SLAs and automations.

  GET    /workflow/delegations                  mine (given and received); HR: all
  POST   /workflow/delegations                  {delegate_id, start_date, end_date, note, delegator_id? (HR)}
  DELETE /workflow/delegations/{id}             revoke
  GET/PUT /workflow/sla                         {leave|overtime|correction: {remind_hours, escalate_hours}} (HR)
  POST   /workflow/sla/run                      run the reminders now (HR)
  GET    /workflow/events                       the events rules can react to, with example fields
  GET/POST /workflow/automations, PUT/DELETE /workflow/automations/{id}, GET /workflow/automations/{id}/runs (HR)
"""
from datetime import date, datetime
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field, StrictInt, field_validator, model_validator
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import require_admin, require_permission
from app.core.permissions import TEAM_TIMESHEET_APPROVE
from app.models.employee import Employee
from app.models.workflow import ApprovalDelegation, AutomationRule, AutomationRun
from app.services import webhooks, workflow
from app.services.audit_service import log_action

router = APIRouter(prefix="/workflow", tags=["Workflow"])
approver = require_permission(TEAM_TIMESHEET_APPROVE)

EVENT_FIELDS = {
    "punch.created": ["employee_id", "employee_code", "kind", "source", "flagged", "location_id"],
    "punch.flagged": ["employee_id", "employee_code", "kind", "source", "reason", "codes", "location_id"],
    "leave.requested": ["employee_id", "employee_code", "leave_type", "days", "unpaid", "start_date", "end_date"],
    "leave.decided": ["employee_id", "employee_code", "leave_type", "days", "status"],
    "correction.decided": ["employee_id", "employee_code", "date", "status"],
    "overtime.decided": ["employee_id", "employee_code", "hours", "date", "status"],
    "timesheet.signed": ["year", "month", "signed_by"],
    "payroll.finalised": ["finalised_by"],
    "employee.created": ["employee_id", "employee_code", "name", "department", "designation", "location_id"],
    "employee.updated": ["employee_id", "employee_code", "name", "department", "designation"],
    "employee.deactivated": ["employee_id", "employee_code", "name", "department"],
    "device.offline": ["kind", "name", "location_id", "reason"],
    "device.online": ["kind", "name", "location_id"],
    "safety.reported": ["kind", "kind_label", "location", "description", "days_lost"],
    "journey.step": ["employee_id", "employee_code", "name", "kind", "template", "step", "owner", "anchor_date"],
    "journey.completed": ["employee_id", "employee_code", "name", "kind", "template", "anchor_date"],
    "offer.sent": ["candidate_id", "name", "designation", "department", "location_id", "joining_date", "pay_basis"],
    "offer.accepted": ["candidate_id", "name", "designation", "department", "location_id", "joining_date", "pay_basis"],
    "offer.declined": ["candidate_id", "name", "designation", "department", "location_id", "joining_date", "reason"],
    "preboarding.submitted": ["candidate_id", "name", "designation", "department", "location_id", "joining_date"],
    "preboarding.verified": ["candidate_id", "name", "designation", "department", "location_id", "joining_date"],
    "resignation.submitted": ["employee_id", "employee_code", "name", "department", "kind"],
    "resignation.approved": ["employee_id", "employee_code", "name", "department", "kind", "last_day"],
    "exit.started": ["employee_id", "employee_code", "name", "department", "kind", "last_day"],
    "employee.exited": ["employee_id", "employee_code", "name", "department", "kind", "last_day"],
    "employee.hired": ["employee_id", "employee_code", "name", "department", "designation", "location_id",
                       "candidate_id", "joining_date"],                                       # Phase 11 D
    "probation.checkin_due": ["employee_id", "employee_code", "name", "department", "kind", "day", "due_date"],   # Phase 12
    "probation.decided": ["employee_id", "employee_code", "name", "department", "outcome", "new_end"],
    "employee.confirmed": ["employee_id", "employee_code", "name", "department", "designation", "confirmed_on"],
    "internship.ended": ["employee_id", "employee_code", "name", "department", "track", "status", "start_date", "end_date"],
}


def _iso(d):
    return d.isoformat() if d else None


# ─────────────────────────────────────────────────────────────── delegation

class DelegationIn(BaseModel):
    delegate_id: StrictInt
    start_date: date
    end_date: date
    note: Optional[str] = Field(None, max_length=200)
    delegator_id: Optional[StrictInt] = None    # HR may set one up for a manager

    @model_validator(mode="after")
    def dates(self):
        if self.end_date < self.start_date:
            raise ValueError("The end date is before the start date")
        if (self.end_date - self.start_date).days > 180:
            raise ValueError("At most 180 days")
        return self


def _delegation_view(d: ApprovalDelegation) -> dict:
    today = date.today()
    return {"id": d.id, "delegator": {"id": d.delegator_id, "name": d.delegator.name if d.delegator else None},
            "delegate": {"id": d.delegate_id, "name": d.delegate.name if d.delegate else None},
            "start_date": d.start_date.isoformat(), "end_date": d.end_date.isoformat(), "note": d.note,
            "revoked": d.revoked_at is not None,
            "active": d.revoked_at is None and d.start_date <= today <= d.end_date}


@router.get("/approvers")
def approvers(db: Session = Depends(get_db), current_user: Employee = Depends(approver)):
    """Who can stand in: active managers and HR (names only, for the picker)."""
    rows = (db.query(Employee).filter(Employee.is_active == True, Employee.role.in_(("manager", "admin")))  # noqa: E712
            .order_by(Employee.name).limit(1000).all())
    return [{"id": e.id, "name": e.name, "designation": e.designation, "department": e.department, "role": e.role}
            for e in rows]


def _scope_ids(db: Session) -> set | None:
    """A scoped HR Head's people (None: no limit)."""
    from app.services import org_scope
    s = org_scope.current(db)
    return None if s is None else set(s.employee_ids)


@router.get("/delegations")
def list_delegations(db: Session = Depends(get_db), current_user: Employee = Depends(approver)):
    q = db.query(ApprovalDelegation)
    if current_user.role != "admin":
        q = q.filter((ApprovalDelegation.delegator_id == current_user.id) | (ApprovalDelegation.delegate_id == current_user.id))
    elif (ids := _scope_ids(db)) is not None:
        q = q.filter(ApprovalDelegation.delegator_id.in_(sorted(ids) or [-1]))
    return [_delegation_view(d) for d in q.order_by(ApprovalDelegation.start_date.desc()).limit(200)]


@router.post("/delegations", status_code=201)
def add_delegation(payload: DelegationIn, request: Request, db: Session = Depends(get_db),
                   current_user: Employee = Depends(approver)):
    delegator_id = payload.delegator_id or current_user.id
    if delegator_id != current_user.id and current_user.role != "admin":
        raise HTTPException(403, "You can set up a stand-in only for yourself")
    if payload.delegate_id == delegator_id:
        raise HTTPException(400, "Choose someone else to stand in")
    ids = _scope_ids(db)
    delegator = db.get(Employee, delegator_id)
    if delegator is None or not delegator.is_active or (ids is not None and delegator_id not in ids):
        raise HTTPException(404, "That manager was not found")
    if delegator.role not in ("manager", "admin"):
        raise HTTPException(400, f"{delegator.name} is not a manager: there is nothing to approve for them")
    delegate = db.get(Employee, payload.delegate_id)
    if delegate is None or not delegate.is_active or (ids is not None and delegate.id not in ids):
        raise HTTPException(404, "That person was not found")
    if delegate.role not in ("manager", "admin"):
        raise HTTPException(400, f"{delegate.name} is not a manager or HR: only they can approve")
    if payload.end_date < date.today():
        raise HTTPException(400, "The dates are in the past")
    clash = (db.query(ApprovalDelegation).filter(ApprovalDelegation.delegator_id == delegator_id,
                                                 ApprovalDelegation.revoked_at.is_(None),
                                                 ApprovalDelegation.end_date >= date.today(),
                                                 ApprovalDelegation.start_date <= payload.end_date,
                                                 ApprovalDelegation.end_date >= payload.start_date).first())
    if clash is not None:
        raise HTTPException(409, f"A stand-in is already set for {clash.start_date:%d %b} – {clash.end_date:%d %b}: "
                                 "end that one first")
    d = ApprovalDelegation(delegator_id=delegator_id, delegate_id=delegate.id, start_date=payload.start_date,
                           end_date=payload.end_date, note=payload.note, created_by=current_user.id)
    db.add(d)
    db.commit()
    db.refresh(d)
    log_action(db, "delegation_added", current_user.id, _delegation_view(d), request=request,
               resource_type="delegation", resource_id=d.id)
    from app.services.notification_service import notify
    notify(db, delegate.id, title="You are standing in for approvals",
           message=f"{d.delegator.name}'s team, {d.start_date:%d %b} – {d.end_date:%d %b}. Their requests show in your Inbox.",
           category="approval", link="/inbox", created_by=current_user.id)
    return _delegation_view(d)


@router.delete("/delegations/{delegation_id}", status_code=204)
def revoke_delegation(delegation_id: int, request: Request, db: Session = Depends(get_db),
                      current_user: Employee = Depends(approver)):
    d = db.get(ApprovalDelegation, delegation_id)
    ids = _scope_ids(db) if current_user.role == "admin" else None
    if d is None or (ids is not None and d.delegator_id not in ids):
        raise HTTPException(404, "Not found")
    if current_user.role != "admin" and current_user.id not in (d.delegator_id, d.created_by):
        raise HTTPException(403, "Only the manager who set it up, or HR, can end it")
    if d.revoked_at is None:
        d.revoked_at = datetime.utcnow()
        db.commit()
        log_action(db, "delegation_revoked", current_user.id, {"id": d.id}, request=request,
                   resource_type="delegation", resource_id=d.id)
    return Response(status_code=204)


# ─────────────────────────────────────────────────────────────── SLAs

class SlaIn(BaseModel):
    leave: Optional[dict[str, int]] = None
    overtime: Optional[dict[str, int]] = None
    correction: Optional[dict[str, int]] = None

    @field_validator("leave", "overtime", "correction")
    @classmethod
    def hours(cls, v):
        if v is None:
            return v
        for k, x in v.items():
            if k not in ("remind_hours", "escalate_hours") or not 1 <= int(x) <= 24 * 30:
                raise ValueError("remind_hours / escalate_hours: 1 to 720")
        return v


@router.get("/sla")
def get_sla(db: Session = Depends(get_db), _: Employee = Depends(require_admin)):
    return workflow.sla_settings(db)


@router.put("/sla")
def put_sla(payload: SlaIn, request: Request, db: Session = Depends(get_db),
            current_user: Employee = Depends(require_admin)):
    try:
        out = workflow.save_sla(db, payload.model_dump(exclude_none=True))
    except ValueError as e:
        raise HTTPException(400, str(e))
    log_action(db, "approval_sla_changed", current_user.id, out, request=request, resource_type="settings")
    return out


@router.post("/sla/run")
def run_sla(db: Session = Depends(get_db), _: Employee = Depends(require_admin)):
    return workflow.run_sla(db)


# ─────────────────────────────────────────────────────────────── automations

class Condition(BaseModel):
    field: str = Field(..., min_length=1, max_length=60)
    op: Literal[workflow.OPS] = "eq"
    value: str | float | int | bool | list = ""


class Action(BaseModel):
    type: Literal[workflow.ACTION_TYPES]
    journey_kind: Optional[Literal["onboarding", "probation", "confirmation", "exit"]] = None   # start_journey
    template_id: Optional[int] = None                                                          # start_journey
    to: Literal[workflow.RECIPIENTS] = "hr"
    title: str = Field(..., min_length=2, max_length=200)
    message: Optional[str] = Field(None, max_length=500)
    due_in_days: Optional[int] = Field(None, ge=0, le=365)      # task
    priority: Optional[Literal["low", "medium", "high"]] = None  # task
    link: Optional[str] = Field(None, max_length=200, pattern=r"^/")   # notify


class RuleIn(BaseModel):
    name: str = Field(..., min_length=2, max_length=120)
    event: str
    conditions: list[Condition] = []
    actions: list[Action] = Field(..., min_length=1, max_length=10)
    is_active: bool = True

    @field_validator("event")
    @classmethod
    def known(cls, v):
        if v not in webhooks.EVENTS:
            raise ValueError(f"Unknown event; one of {', '.join(webhooks.EVENTS)}")
        return v


class RuleUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=2, max_length=120)
    conditions: Optional[list[Condition]] = None
    actions: Optional[list[Action]] = Field(None, min_length=1, max_length=10)
    is_active: Optional[bool] = None


def _rule_view(r: AutomationRule) -> dict:
    return {"id": r.id, "name": r.name, "event": r.event, "conditions": r.conditions or [], "actions": r.actions or [],
            "is_active": r.is_active, "run_count": r.run_count or 0, "last_run_at": _iso(r.last_run_at)}


@router.get("/events")
def events(_: Employee = Depends(require_admin)):
    return [{"event": k, "label": v, "fields": EVENT_FIELDS.get(k, [])} for k, v in webhooks.EVENTS.items()]


@router.get("/automations")
def list_rules(db: Session = Depends(get_db), _: Employee = Depends(require_admin)):
    return [_rule_view(r) for r in db.query(AutomationRule).order_by(AutomationRule.created_at.desc())]


@router.post("/automations", status_code=201)
def add_rule(payload: RuleIn, request: Request, db: Session = Depends(get_db),
             current_user: Employee = Depends(require_admin)):
    r = AutomationRule(name=payload.name.strip(), event=payload.event,
                       conditions=[c.model_dump() for c in payload.conditions],
                       actions=[a.model_dump(exclude_none=True) for a in payload.actions], is_active=payload.is_active,
                       created_by=current_user.id)
    db.add(r)
    db.commit()
    db.refresh(r)
    log_action(db, "automation_added", current_user.id, _rule_view(r), request=request, resource_type="automation",
               resource_id=r.id)
    return _rule_view(r)


@router.put("/automations/{rule_id}")
def update_rule(rule_id: int, payload: RuleUpdate, request: Request, db: Session = Depends(get_db),
                current_user: Employee = Depends(require_admin)):
    r = db.get(AutomationRule, rule_id)
    if r is None:
        raise HTTPException(404, "Automation not found")
    data = payload.model_dump(exclude_unset=True)
    if data.get("name"):
        r.name = data["name"].strip()
    if payload.conditions is not None:
        r.conditions = [c.model_dump() for c in payload.conditions]
    if payload.actions is not None:
        r.actions = [a.model_dump(exclude_none=True) for a in payload.actions]
    if payload.is_active is not None:
        r.is_active = payload.is_active
    db.commit()
    log_action(db, "automation_updated", current_user.id, _rule_view(r), request=request, resource_type="automation",
               resource_id=r.id)
    return _rule_view(r)


@router.delete("/automations/{rule_id}", status_code=204)
def delete_rule(rule_id: int, request: Request, db: Session = Depends(get_db),
                current_user: Employee = Depends(require_admin)):
    r = db.get(AutomationRule, rule_id)
    if r is None:
        raise HTTPException(404, "Automation not found")
    name = r.name
    db.delete(r)
    db.commit()
    log_action(db, "automation_deleted", current_user.id, {"name": name}, request=request, resource_type="automation",
               resource_id=rule_id)
    return Response(status_code=204)


@router.get("/automations/{rule_id}/runs")
def rule_runs(rule_id: int, db: Session = Depends(get_db), _: Employee = Depends(require_admin)):
    rows = (db.query(AutomationRun).filter(AutomationRun.rule_id == rule_id)
            .order_by(AutomationRun.id.desc()).limit(50).all())
    return [{"id": x.id, "event": x.event, "ok": x.ok, "detail": x.detail, "created_at": _iso(x.created_at)} for x in rows]
