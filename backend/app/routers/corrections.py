"""
Attendance correction requests: an employee asks for a day's times to be
changed, their manager (or HR) decides.

  POST /attendance/corrections                 ask (yourself; today or the last 31 days)
  GET  /attendance/corrections?scope=&status=  mine, or the ones I can decide (team / everyone)
  POST /attendance/corrections/{id}/approve    apply the times (manager of the employee, or HR)
  POST /attendance/corrections/{id}/reject
  POST /attendance/corrections/{id}/cancel     the employee withdraws a pending request

Approving goes through services/day_edit.py, exactly like HR's own edit. A
signed-off month (timesheet_service) refuses requests and approvals.
"""
import re
from datetime import datetime, timedelta
from datetime import date as date_type
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.orm import Session, joinedload

from app.core.database import get_db
from app.core.dependencies import get_current_user, require_permission
from app.core.permissions import TEAM_TIMESHEET_APPROVE, has_permission
from app.models.employee import Employee
from app.models.timesheet import AttendanceCorrection
from app.services import location_service, timesheet_service
from app.services import approval_routes                 # §78 A
from app.services.audit_service import log_action
from app.services.day_edit import DayEditError, apply_day_times, current_times, resolve_times
from app.services.notification_service import notify

router = APIRouter(prefix="/attendance/corrections", tags=["Attendance corrections"])

WINDOW_DAYS = 31


def _hhmm_or_none(v):
    if v is None or str(v).strip() == "":
        return None
    v = str(v).strip()
    if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", v):
        raise ValueError("Use 24-hour HH:MM, e.g. 09:30 or 18:05")
    return v


MAX_HOURS = 16          # 42: check-in to check-out an employee may ask for


class CorrectionIn(BaseModel):
    date: date_type
    login_time: Optional[str] = None
    lunch_time: Optional[str] = None
    logout_time: Optional[str] = None
    reason: str = Field(min_length=5, max_length=1000)

    @field_validator("login_time", "lunch_time", "logout_time")
    @classmethod
    def _hhmm(cls, v):
        return _hhmm_or_none(v)

    @field_validator("reason")
    @classmethod
    def _reason(cls, v):
        v = v.strip()
        if len(v) < 5:
            raise ValueError("Say briefly why the times are wrong")
        return v


class DecisionIn(BaseModel):
    note: Optional[str] = Field(default=None, max_length=1000)


def _t(t):
    return t.strftime("%H:%M") if t else None


def view(c: AttendanceCorrection) -> dict:
    return {
        "id": c.id,
        "employee_id": c.employee_id,
        "employee_name": c.employee.name if c.employee else None,
        "date": c.date.isoformat(),
        "login_time": _t(c.login_time),
        "lunch_time": _t(c.lunch_time),
        "logout_time": _t(c.logout_time),
        "original": c.original or {},
        "reason": c.reason,
        "status": c.status,
        "decided_by": c.decider.name if c.decider else None,
        "decided_at": c.decided_at.isoformat() if c.decided_at else None,
        "decision_note": c.decision_note,
        "created_at": c.created_at.isoformat() if c.created_at else None,
    }


def _get(db: Session, correction_id: int) -> AttendanceCorrection:
    c = (db.query(AttendanceCorrection)
         .options(joinedload(AttendanceCorrection.employee), joinedload(AttendanceCorrection.decider))
         .filter(AttendanceCorrection.id == correction_id).first())
    if c is None:
        raise HTTPException(404, "Correction request not found")
    return c


def _approvers(db: Session, employee: Employee) -> list[Employee]:
    """Their manager, else the HR Heads of their entity (never the requester)."""
    from app.services.device_service import hr_heads_for_employee
    if employee.reporting_manager_id:
        mgr = (db.query(Employee)
               .filter(Employee.id == employee.reporting_manager_id, Employee.is_active == True).first())  # noqa: E712
        if mgr is not None:
            return [mgr]
    return hr_heads_for_employee(db, employee)


def _times_text(d: dict) -> str:
    return " / ".join(d.get(k) or "—" for k in ("login_time", "lunch_time", "logout_time"))


@router.post("", status_code=201)
def request_correction(payload: CorrectionIn, request: Request, db: Session = Depends(get_db),
                       current_user: Employee = Depends(get_current_user)):
    today = location_service.now_in(location_service.timezone_for(db, current_user)).date()
    if payload.date > today:
        raise HTTPException(400, "You can't correct a day that hasn't happened yet")
    if payload.date < today - timedelta(days=WINDOW_DAYS):
        raise HTTPException(400, f"Corrections can be requested for the last {WINDOW_DAYS} days only. Ask HR.")
    timesheet_service.ensure_unlocked(db, current_user.id, payload.date)
    pending = (db.query(AttendanceCorrection)
               .filter(AttendanceCorrection.employee_id == current_user.id,
                       AttendanceCorrection.date == payload.date,
                       AttendanceCorrection.status == "pending").first())
    if pending is not None:
        raise HTTPException(409, "You already have a pending request for this day. Cancel it to send a new one.")
    given = {"login_time": payload.login_time, "lunch_time": payload.lunch_time, "logout_time": payload.logout_time}
    if not any(given.values()):
        raise HTTPException(422, [{"loc": ["body", "login_time"], "msg": "Enter at least one time to correct",
                                   "type": "value_error"}])
    original = current_times(db, current_user.id, payload.date)
    proposed = {k: v or original.get(k) for k, v in given.items()}     # 42: a blank time keeps the day's own
    if not proposed["login_time"]:
        raise HTTPException(422, [{"loc": ["body", "login_time"], "type": "value_error",
                                   "msg": "Add the check-in time too: the day has none"}])
    try:
        login, _, logout, _ = resolve_times(db, current_user.id, payload.date, *proposed.values(), paid_ok=True)
    except DayEditError as err:
        raise HTTPException(400, str(err))
    if login and logout and logout - login > timedelta(hours=MAX_HOURS):
        raise HTTPException(422, [{"loc": ["body", "logout_time"], "type": "value_error",
                                   "msg": f"More than {MAX_HOURS} hours after check-in: check the times (HR records "
                                          "longer days)"}])
    if proposed == original:
        raise HTTPException(400, "Those are already the day's times")

    c = AttendanceCorrection(
        employee_id=current_user.id, date=payload.date, reason=payload.reason, original=original, status="pending",
        **{k: (datetime.strptime(v, "%H:%M").time() if v else None) for k, v in proposed.items()},
    )
    db.add(c)
    flow = approval_routes.start(db, "correction", c, current_user)            # §78 A: a matching route
    db.commit()
    db.refresh(c)

    approvers = approval_routes.approvers_of(db, flow, current_user) if flow is not None else _approvers(db, current_user)
    for a in approvers:
        notify(db, a.id, title="Attendance correction awaiting approval",
               message=f"{current_user.name} asks to change {payload.date:%d %b} "
                       f"from {_times_text(original)} to {_times_text(proposed)}: {payload.reason}",
               category="attendance", link="/inbox" if flow is not None else "/timesheets", created_by=current_user.id,
               event="approval_waiting")
    log_action(db, "correction_requested", current_user.id,
               {"correction_id": c.id, "date": payload.date.isoformat(), "original": original, "proposed": proposed,
                "notified": [a.id for a in approvers]},
               request=request, resource_type="attendance_correction", resource_id=c.id)
    return view(_get(db, c.id))


@router.get("")
def list_corrections(scope: Literal["mine", "team"] = "mine",
                     status: Literal["pending", "approved", "rejected", "cancelled", "all"] = "all",
                     limit: int = Query(200, ge=1, le=500),
                     db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    """`mine`: your own requests. `team`: the ones you can decide (your direct
    reports; HR: everyone's), needs team.timesheet.approve."""
    q = (db.query(AttendanceCorrection)
         .options(joinedload(AttendanceCorrection.employee), joinedload(AttendanceCorrection.decider)))
    if scope == "mine":
        q = q.filter(AttendanceCorrection.employee_id == current_user.id)
    else:
        if not has_permission(current_user.role, TEAM_TIMESHEET_APPROVE):
            raise HTTPException(403, "Only managers and HR can see others' correction requests")
        ids = timesheet_service.scope_ids(current_user, db)
        if ids is not None:
            q = q.filter(AttendanceCorrection.employee_id.in_(ids or [-1]))
    if status != "all":
        q = q.filter(AttendanceCorrection.status == status)
    rows = q.order_by(AttendanceCorrection.created_at.desc()).limit(limit).all()
    rows.sort(key=lambda c: c.status != "pending")      # pending first, newest first within each
    return [view(c) for c in rows]


def _decidable(db: Session, correction_id: int, actor: Employee) -> AttendanceCorrection:
    c = _get(db, correction_id)
    flow = approval_routes.open_flow(db, "correction", c.id, lock=True)   # §78 A: a routed request's own steps
    if flow is not None:
        approval_routes.check(db, flow, actor)
    else:
        timesheet_service.ensure_can_decide(actor, c.employee_id, db, "correction request")
    if c.status != "pending":
        raise HTTPException(400, f"This request is already {c.status}")
    return c


@router.post("/{correction_id}/approve")
def approve_correction(correction_id: int, payload: DecisionIn, request: Request, db: Session = Depends(get_db),
                       current_user: Employee = Depends(require_permission(TEAM_TIMESHEET_APPROVE))):
    c = _decidable(db, correction_id, current_user)
    flow = approval_routes.open_flow(db, "correction", c.id)
    if flow is not None:
        timesheet_service.ensure_unlocked(db, c.employee_id, c.date)
        if not approval_routes.approve(db, flow, current_user, payload.note):
            db.commit()                                         # the next step decides
            approval_routes.announce(db, flow, current_user, request)
            return {**view(_get(db, c.id)), "arrears": None}
    arrears = apply_approved(db, c, current_user, payload.note, request).arrears_info
    approval_routes.announce(db, flow, current_user, request)
    return {**view(_get(db, c.id)), "arrears": arrears}


def apply_approved(db: Session, c: AttendanceCorrection, actor: Employee, note: str | None, request=None,
                   via: str | None = None, whatsapp: bool = True) -> AttendanceCorrection:
    """Apply a pending correction's times as `actor` (who may decide it). 58: the Attendance Agent's approved
    check-out comes here too, with `via` in the audit and no WhatsApp / SMS (the app only)."""
    timesheet_service.ensure_unlocked(db, c.employee_id, c.date)
    now, was = current_times(db, c.employee_id, c.date), c.original or {}
    # 42: a time not asked for (as the day had it then) stays as the day has it now
    times = [(getattr(c, k) if _t(getattr(c, k)) != was.get(k) else None)
             or (datetime.strptime(now[k], "%H:%M").time() if now.get(k) else None)
             for k in ("login_time", "lunch_time", "logout_time")]
    try:
        log, before = apply_day_times(db, c.employee, c.date, *times, paid_ok=True)   # 59 B
    except DayEditError as err:
        raise HTTPException(400, f"The requested times no longer make a valid day: {err}")
    c.status, c.decided_by, c.decided_at, c.decision_note = "approved", actor.id, datetime.utcnow(), note
    db.commit()
    from app.services import attendance_arrears              # 59 B: a month already paid
    arrears = c.arrears_info = attendance_arrears.settle(db, c.employee, c.date, actor)
    after = {"login_time": _t(times[0]), "lunch_time": _t(times[1]), "logout_time": _t(times[2])}
    log_action(db, "correction_approved", actor.id,
               {"correction_id": c.id, "employee_id": c.employee_id, "date": c.date.isoformat(),
                "before": before, "after": after, "note": note, **({"via": via} if via else {}),
                **({"arrears": arrears} if arrears else {})},
               request=request, resource_type="attendance", resource_id=log.id)
    notify(db, c.employee_id, title="Attendance correction approved",
           message=f"Your times for {c.date:%d %b} are now {_times_text(after)}."
                   + (f" Note: {note}" if note else ""),
           category="attendance", link="/attendance", created_by=actor.id,
           event="correction_approved", params={"date": f"{c.date:%d %b}", "note": note})
    if whatsapp:
        from app.services import messaging
        messaging.notify_employee(db, c.employee, "correction_approved", date=f"{c.date:%d %b}")
    from app.services import webhooks                       # Phase 8 D
    webhooks.emit(db, "correction.decided", {
        "correction_id": c.id, "employee_id": c.employee_id, "employee_code": c.employee.employee_code,
        "date": c.date.isoformat(), "status": c.status, "note": c.decision_note,
        "login_time": _t(c.login_time), "lunch_time": _t(c.lunch_time), "logout_time": _t(c.logout_time)})
    return c


@router.post("/{correction_id}/reject")
def reject_correction(correction_id: int, payload: DecisionIn, request: Request, db: Session = Depends(get_db),
                      current_user: Employee = Depends(require_permission(TEAM_TIMESHEET_APPROVE))):
    c = _decidable(db, correction_id, current_user)
    flow = approval_routes.open_flow(db, "correction", c.id)
    if flow is not None:
        approval_routes.reject(db, flow, current_user, payload.note)
    c.status, c.decided_by, c.decided_at, c.decision_note = "rejected", current_user.id, datetime.utcnow(), payload.note
    db.commit()
    log_action(db, "correction_rejected", current_user.id,
               {"correction_id": c.id, "employee_id": c.employee_id, "date": c.date.isoformat(), "note": payload.note},
               request=request, resource_type="attendance_correction", resource_id=c.id)
    notify(db, c.employee_id, title="Attendance correction not approved",
           message=f"Your request to change {c.date:%d %b} was not approved."
                   + (f" Note: {payload.note}" if payload.note else ""),
           category="attendance", link="/attendance", created_by=current_user.id,
           event="correction_rejected", params={"date": f"{c.date:%d %b}", "note": payload.note})
    from app.services import messaging
    messaging.notify_employee(db, c.employee, "correction_rejected", date=f"{c.date:%d %b}")
    from app.services import webhooks                       # Phase 8 D
    webhooks.emit(db, "correction.decided", {
        "correction_id": c.id, "employee_id": c.employee_id, "employee_code": c.employee.employee_code,
        "date": c.date.isoformat(), "status": c.status, "note": c.decision_note,
        "login_time": _t(c.login_time), "lunch_time": _t(c.lunch_time), "logout_time": _t(c.logout_time)})
    approval_routes.announce(db, flow, current_user, request)
    return view(_get(db, c.id))


@router.post("/{correction_id}/cancel")
def cancel_correction(correction_id: int, request: Request, db: Session = Depends(get_db),
                      current_user: Employee = Depends(get_current_user)):
    c = _get(db, correction_id)
    if c.employee_id != current_user.id:
        raise HTTPException(403, "You can only cancel your own requests")
    if c.status != "pending":
        raise HTTPException(400, f"This request is already {c.status}")
    c.status, c.decided_at = "cancelled", datetime.utcnow()
    approval_routes.cancel(db, "correction", c.id, current_user.id)        # §78 A
    db.commit()
    log_action(db, "correction_cancelled", current_user.id, {"correction_id": c.id, "date": c.date.isoformat()},
               request=request, resource_type="attendance_correction", resource_id=c.id)
    return view(_get(db, c.id))
