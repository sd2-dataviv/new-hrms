"""
Overtime approved before it is worked (Phase 6 B). In a factory entity whose
rules say ot_requires_approval, payroll pays a day's overtime only up to the
hours approved for that day.

  POST /overtime                        ask for yourself (today or later): pending, your manager (or HR) decides
                                        a manager / HR for someone else: approved at once (also after the day)
  GET  /overtime?scope=mine|team&status=&start=&end=
  POST /overtime/{id}/approve | reject  the employee's manager, or HR (never your own)
  POST /overtime/{id}/cancel            the employee or who asked, while it is pending or still ahead
"""
from datetime import date, datetime, timedelta
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.orm import Session, joinedload

from app.core.database import get_db
from app.core.dependencies import get_current_user, is_manager_of, require_permission
from app.core.permissions import TEAM_TIMESHEET_APPROVE, has_permission
from app.models.employee import Employee
from app.models.org import OvertimeApproval
from app.services import location_service, org_scope, timesheet_service
from app.services import approval_routes                 # §78 A
from app.services.audit_service import log_action
from app.services.notification_service import notify

router = APIRouter(prefix="/overtime", tags=["Overtime"])

MIN_HOURS = 0.25
PAST_DAYS = 62          # how far back a manager / HR may approve worked overtime


class OvertimeIn(BaseModel):
    employee_id: Optional[int] = None          # default: yourself
    date: date
    hours: float = Field(gt=0, le=12)
    reason: Optional[str] = Field(None, max_length=300)

    @field_validator("hours")
    @classmethod
    def _hours(cls, v):
        v = round(v, 2)
        if v < MIN_HOURS:
            raise ValueError("At least 0.25 h (15 minutes)")
        return v

    @field_validator("date")
    @classmethod
    def _date(cls, v):
        if not (timesheet_service.MIN_DAY <= v <= timesheet_service.MAX_DAY):
            raise ValueError(timesheet_service.DAY_RANGE_TEXT)
        return v


def _date_error(msg: str) -> HTTPException:
    return HTTPException(422, [{"loc": ["body", "date"], "msg": msg, "type": "value_error"}])


class DecisionIn(BaseModel):
    note: Optional[str] = Field(None, max_length=300)


def view(r: OvertimeApproval, today: date | None = None) -> dict:
    return {"id": r.id, "employee_id": r.employee_id, "employee_name": r.employee.name if r.employee else None,
            "date": r.date.isoformat(), "hours": r.hours, "reason": r.reason, "status": r.status,
            "requested_by": r.requested_by, "decided_by": r.decided_by,
            "decided_at": r.decided_at.isoformat() if r.decided_at else None, "note": r.note,
            "created_at": r.created_at.isoformat() if r.created_at else None,
            # approved on or after the day it was worked: shown as "after" on the overtime register
            "approved_after": bool(r.status == "approved" and r.decided_at and r.decided_at.date() > r.date)}


def _today(db: Session, employee: Employee) -> date:
    return location_service.now_in(location_service.timezone_for(db, employee)).date()


def _approvers(db: Session, employee: Employee) -> list[Employee]:
    """Their manager, else the HR Heads of their entity (never the person)."""
    from app.services.device_service import hr_heads_for_employee
    if employee.reporting_manager_id:
        mgr = db.query(Employee).filter(Employee.id == employee.reporting_manager_id,
                                        Employee.is_active == True).first()  # noqa: E712
        if mgr is not None:
            return [mgr]
    return hr_heads_for_employee(db, employee)


def _get(db: Session, ot_id: int) -> OvertimeApproval:
    r = db.query(OvertimeApproval).options(joinedload(OvertimeApproval.employee)).filter(
        OvertimeApproval.id == ot_id).first()
    if r is None:
        raise HTTPException(404, "Overtime request not found")
    return r


@router.post("", status_code=201)
def ask_overtime(payload: OvertimeIn, request: Request, db: Session = Depends(get_db),
                 current_user: Employee = Depends(get_current_user)):
    if len((payload.reason or "").strip()) < 3:                 # 42: every overtime says why
        raise HTTPException(422, [{"loc": ["body", "reason"], "msg": "Why the overtime? (3+ characters)",
                                   "type": "value_error"}])
    emp_id = payload.employee_id or current_user.id
    for_self = emp_id == current_user.id
    if for_self:
        emp = current_user
        if payload.date < _today(db, emp):
            raise HTTPException(400, "Overtime is asked before it is worked: pick today or a later day. "
                                     "For a past day, ask your manager or HR.")
    else:
        if not (current_user.role == "admin" or is_manager_of(current_user, emp_id, db)):
            raise HTTPException(403, "Only their manager or HR can approve overtime for someone else")
        emp = db.query(Employee).filter(Employee.id == emp_id).first()
        if emp is None:
            raise HTTPException(404, "Employee not found")
        if not emp.is_active:
            raise HTTPException(422, [{"loc": ["body", "employee_id"], "msg": f"{emp.name} has left",
                                       "type": "value_error"}])
        if payload.date < _today(db, emp) - timedelta(days=PAST_DAYS):
            raise _date_error(f"Approve worked overtime within {PAST_DAYS} days of the day")
    if emp.join_date is not None and payload.date < emp.join_date.date():
        raise _date_error(f"{emp.name} joined on {emp.join_date:%d %b %Y}")
    if payload.date > _today(db, emp) + timedelta(days=31):
        raise HTTPException(400, "Overtime can be asked at most 31 days ahead")
    timesheet_service.ensure_unlocked(db, emp.id, payload.date)
    from app.services import leave_clash
    off = leave_clash.full_day_leave(db, emp.id, payload.date)
    if off is not None:                                         # 42: no overtime on a day off
        raise _date_error(f"{'You have' if for_self else emp.name + ' has'} {leave_clash.leave_text(off)} "
                          f"on {payload.date:%d %b}: no overtime that day")
    existing = (db.query(OvertimeApproval)
                .filter(OvertimeApproval.employee_id == emp.id, OvertimeApproval.date == payload.date,
                        OvertimeApproval.status.in_(("pending", "approved"))).first())
    if existing is not None:
        raise HTTPException(409, f"{emp.name} already has {existing.status} overtime on {payload.date:%d %b}. "
                                 "Cancel it first to change the hours.")
    now = datetime.utcnow()
    r = OvertimeApproval(employee_id=emp.id, date=payload.date, hours=payload.hours,
                         reason=(payload.reason or "").strip() or None, requested_by=current_user.id,
                         status="pending" if for_self else "approved",
                         decided_by=None if for_self else current_user.id, decided_at=None if for_self else now)
    db.add(r)
    flow = approval_routes.start(db, "overtime", r, emp) if for_self else None      # §78 A: a matching route
    db.commit()
    db.refresh(r)
    if for_self:
        for a in (approval_routes.approvers_of(db, flow, emp) if flow is not None else _approvers(db, emp)):
            notify(db, a.id, title="Overtime awaiting approval",
                   message=f"{emp.name} asks for {r.hours:g} h overtime on {r.date:%d %b}"
                           + (f": {r.reason}" if r.reason else ""),
                   category="attendance", link="/inbox" if flow is not None else "/compliance?tab=overtime",
                   created_by=current_user.id, event="approval_waiting")
    else:
        notify(db, emp.id, title="Overtime approved",
               message=f"{current_user.name} approved {r.hours:g} h overtime for you on {r.date:%d %b}.",
               category="attendance", link="/attendance", created_by=current_user.id,
               event="overtime_approved", params={"hours": f"{r.hours:g}", "date": f"{r.date:%d %b}"})
        from app.services import messaging     # Phase 7 B
        messaging.notify_employee(db, emp, "overtime_approved", hours=f"{r.hours:g}", date=f"{r.date:%d %b}")
    log_action(db, "overtime_requested" if for_self else "overtime_approved", current_user.id,
               {"employee_id": emp.id, "date": r.date.isoformat(), "hours": r.hours},
               request=request, resource_type="overtime", resource_id=r.id)
    if not for_self:
        from app.services import webhooks                       # Phase 8 D
        webhooks.emit(db, "overtime.decided", {
            "overtime_id": r.id, "employee_id": r.employee_id, "employee_code": r.employee.employee_code,
            "date": r.date.isoformat(), "hours": r.hours, "status": r.status})

    return view(_get(db, r.id))


@router.get("")
def list_overtime(scope: Literal["mine", "team"] = "mine",
                  status: Literal["pending", "approved", "rejected", "cancelled", "all"] = "all",
                  start: Optional[date] = None, end: Optional[date] = None,
                  db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    q = db.query(OvertimeApproval).options(joinedload(OvertimeApproval.employee))
    if scope == "mine":
        q = q.filter(OvertimeApproval.employee_id == current_user.id)
    else:
        if not has_permission(current_user.role, TEAM_TIMESHEET_APPROVE):
            raise HTTPException(403, "Only managers and HR can see others' overtime")
        ids = timesheet_service.scope_ids(current_user, db)
        if ids is not None:
            q = q.filter(OvertimeApproval.employee_id.in_(ids or [-1]))
    if status != "all":
        q = q.filter(OvertimeApproval.status == status)
    if start:
        q = q.filter(OvertimeApproval.date >= start)
    if end:
        q = q.filter(OvertimeApproval.date <= end)
    rows = q.order_by(OvertimeApproval.date.desc(), OvertimeApproval.id.desc()).limit(500).all()
    rows.sort(key=lambda r: r.status != "pending")
    return [view(r) for r in rows]


def _decide(ot_id: int, approve: bool, payload: DecisionIn, request: Request, db: Session, actor: Employee):
    r = _get(db, ot_id)
    flow = approval_routes.open_flow(db, "overtime", r.id, lock=True)     # §78 A: a routed request's own steps
    if flow is not None:
        approval_routes.check(db, flow, actor)
    else:
        # one rule for own requests: a manager never, HR only when there is no other HR (audited)
        timesheet_service.ensure_can_decide(actor, r.employee_id, db, "overtime request")
    if r.status != "pending":
        raise HTTPException(400, f"This request is already {r.status}")
    timesheet_service.ensure_unlocked(db, r.employee_id, r.date)
    if approve:                                                 # leave booked after the overtime was asked
        from app.services import leave_clash
        off = leave_clash.full_day_leave(db, r.employee_id, r.date)
        if off is not None:
            raise HTTPException(409, f"{r.employee.name} has {leave_clash.leave_text(off)} on {r.date:%d %b}: "
                                     "no overtime that day. Reject this request or cancel the leave.")
    if flow is not None and not approve:
        approval_routes.reject(db, flow, actor, payload.note)
    elif flow is not None and not approval_routes.approve(db, flow, actor, payload.note):
        db.commit()                                             # the next step decides
        approval_routes.announce(db, flow, actor, request)
        return view(_get(db, r.id))
    r.status = "approved" if approve else "rejected"
    r.decided_by, r.decided_at = actor.id, datetime.utcnow()
    r.note = (payload.note or "").strip() or None
    db.commit()
    notify(db, r.employee_id, title=f"Overtime {r.status}",
           message=f"{actor.name} {r.status} your {r.hours:g} h overtime on {r.date:%d %b}"
                   + (f": {r.note}" if r.note else "."),
           category="attendance", link="/attendance", created_by=actor.id,
           event=f"overtime_{r.status}", params={"hours": f"{r.hours:g}", "date": f"{r.date:%d %b}", "note": r.note})
    log_action(db, f"overtime_{r.status}", actor.id,
               {"employee_id": r.employee_id, "date": r.date.isoformat(), "hours": r.hours, "note": r.note},
               request=request, resource_type="overtime", resource_id=r.id)
    from app.services import messaging     # Phase 7 B
    messaging.notify_employee(db, r.employee, f"overtime_{r.status}", hours=f"{r.hours:g}", date=f"{r.date:%d %b}")
    from app.services import webhooks                       # Phase 8 D
    webhooks.emit(db, "overtime.decided", {
        "overtime_id": r.id, "employee_id": r.employee_id, "employee_code": r.employee.employee_code,
        "date": r.date.isoformat(), "hours": r.hours, "status": r.status})
    approval_routes.announce(db, flow, actor, request)
    return view(_get(db, r.id))


@router.post("/{ot_id}/approve")
def approve_overtime(ot_id: int, request: Request, payload: DecisionIn = DecisionIn(),
                     db: Session = Depends(get_db),
                     current_user: Employee = Depends(require_permission(TEAM_TIMESHEET_APPROVE))):
    return _decide(ot_id, True, payload, request, db, current_user)


@router.post("/{ot_id}/reject")
def reject_overtime(ot_id: int, request: Request, payload: DecisionIn = DecisionIn(),
                    db: Session = Depends(get_db),
                    current_user: Employee = Depends(require_permission(TEAM_TIMESHEET_APPROVE))):
    return _decide(ot_id, False, payload, request, db, current_user)


@router.post("/{ot_id}/cancel")
def cancel_overtime(ot_id: int, request: Request, db: Session = Depends(get_db),
                    current_user: Employee = Depends(get_current_user)):
    r = _get(db, ot_id)
    mine = current_user.id in (r.employee_id, r.requested_by)
    if not (mine or current_user.role == "admin"):
        raise HTTPException(403, "You can cancel only your own overtime requests")
    if r.status not in ("pending", "approved"):
        raise HTTPException(400, f"This request is already {r.status}")
    if r.status == "approved" and r.date < _today(db, r.employee) and current_user.role != "admin":
        raise HTTPException(400, "This overtime day has passed; ask HR to change it")
    timesheet_service.ensure_unlocked(db, r.employee_id, r.date)
    r.status = "cancelled"
    approval_routes.cancel(db, "overtime", r.id, current_user.id)          # §78 A
    db.commit()
    log_action(db, "overtime_cancelled", current_user.id, {"employee_id": r.employee_id, "date": r.date.isoformat()},
               request=request, resource_type="overtime", resource_id=r.id)
    return view(_get(db, r.id))
