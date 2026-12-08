from datetime import date, datetime, timedelta
from typing import List

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session, joinedload

from app.core.database import get_db
from app.core.dependencies import (
    ensure_self_or_admin,
    get_current_user,
    is_manager_of,
    require_admin,
    require_permission,
)
from app.core.permissions import TEAM_LEAVE_APPROVE
from app.models.employee import Employee
from app.models.leave import DAY_LEAVE_TYPES, LEAVE_DEFAULTS, CompOffCredit, LeaveBalance, LeaveRequest
from app.schemas.leave import (
    CompOffClaimIn,
    DecisionIn,
    LeaveBalanceResponse,
    LeaveRequestCreate,
    LeaveRequestResponse,
    YearEndIn,
)
from app.services.audit_service import LEAVE_APPROVED, LEAVE_REJECTED, log_action
from app.services import leave_policy, location_service
from app.services.notification_service import notify
from app.services.shift_service import ShiftResolver

router = APIRouter(prefix="/leaves", tags=["Leaves"])


def _ensure_can_decide(req: LeaveRequest, current_user: Employee, db: Session) -> None:
    """A manager may decide only on their own reports' requests.

    Also blocks self-approval: holding the permission is not enough if the
    request is your own, or a manager could sign off their own leave.
    """
    if current_user.role == "admin":
        from app.core.dependencies import ensure_hr_not_deciding_own
        ensure_hr_not_deciding_own(db, current_user, req.employee_id, "leave request")
        return
    if req.employee_id == current_user.id:
        raise HTTPException(status_code=403, detail="You cannot decide on your own leave request")
    if not is_manager_of(current_user, req.employee_id, db):
        raise HTTPException(status_code=403, detail="This employee is not one of your direct reports")


def _count_working_days(db: Session, employee_id: int, start: date, end: date) -> int:
    """Count days between start and end (inclusive), excluding the weekly offs
    of the employee's shift on each day (default shift: Sunday)."""
    shifts = ShiftResolver(db)
    days, current = 0, start
    while current <= end:
        if not shifts.is_off(employee_id, current):
            days += 1
        current += timedelta(days=1)
    return days


def _get_or_create_balance(db: Session, employee_id: int, leave_type: str, year: int) -> LeaveBalance:
    return leave_policy.balance_for(db, employee_id, leave_type, year)


BACKDATE_DAYS = 31          # leave for a past absence (e.g. sick leave) can be filed this far back


def _year_parts(db: Session, employee_id: int, start: date, end: date, days: float) -> list[tuple[int, float]]:
    """37 B2: the working days in each calendar year of the range (a half day: one part of 0.5)."""
    if start.year == end.year:
        return [(start.year, days)]
    parts = []
    for y in range(start.year, end.year + 1):
        n = _count_working_days(db, employee_id, max(start, date(y, 1, 1)), min(end, date(y, 12, 31)))
        if n:
            parts.append((y, float(n)))
    return parts


def _split_lop(db: Session, employee_id: int, kind: str, parts) -> list[dict]:
    """Each year's days against that year's balance: what is over it is unpaid (LOP)."""
    out = []
    for y, n in parts:
        bal = _get_or_create_balance(db, employee_id, kind, y)
        remaining = max(0.0, bal.total_days - bal.used_days)
        out.append({"year": y, "days": n, "lop": max(0.0, n - remaining)})
    return out


def _subject(db: Session, employee_id: int | None, user: Employee) -> Employee:
    """Who the leave is for: yourself, or (HR / their manager) someone else."""
    if not employee_id or employee_id == user.id:
        return user
    emp = db.query(Employee).filter(Employee.id == employee_id, Employee.is_active == True).first()  # noqa: E712
    if emp is None:
        raise HTTPException(status_code=404, detail="Employee not found")
    if user.role != "admin" and not is_manager_of(user, emp.id, db):
        raise HTTPException(status_code=403, detail="Only HR or their manager can file leave for someone")
    return emp


def _ensure_open_months(db: Session, employee_id: int, start: date, end: date) -> None:
    """A month whose payroll is final, or whose attendance is signed off, takes no more leave."""
    from app.models.payroll import PayrollRecord
    from app.services import timesheet_service
    d = start.replace(day=1)
    while d <= end:
        final = (db.query(PayrollRecord.id).filter(PayrollRecord.employee_id == employee_id, PayrollRecord.year == d.year,
                                                    PayrollRecord.month == d.month, PayrollRecord.status == "final",
                                                    PayrollRecord.run_kind == "regular").first())
        if final is not None:
            raise HTTPException(status_code=409, detail=f"{d:%B %Y}'s payroll is final: reopen it before changing leave")
        timesheet_service.ensure_unlocked(db, employee_id, max(d, start))
        d = (d + timedelta(days=32)).replace(day=1)


# ── Request Leave ─────────────────────────────────────────────────────────────

@router.post("/request", response_model=LeaveRequestResponse, status_code=201)
def request_leave(
    payload: LeaveRequestCreate,
    request: Request,
    db: Session = Depends(get_db),
    current_user: Employee = Depends(get_current_user),
):
    emp = _subject(db, payload.employee_id, current_user)
    today = location_service.now_in(location_service.timezone_for(db, emp)).date()
    if (today - payload.start_date).days > BACKDATE_DAYS:
        raise HTTPException(status_code=400, detail=f"Leave can be filed up to {BACKDATE_DAYS} days back")
    if payload.end_date > date(today.year + 1, 12, 31):          # 37 B2: this year and next only
        raise HTTPException(status_code=400, detail=f"Leave can be booked up to 31 Dec {today.year + 1}")
    _ensure_open_months(db, emp.id, payload.start_date, payload.end_date)
    days = _count_working_days(db, emp.id, payload.start_date, payload.end_date)
    if days == 0:
        raise HTTPException(status_code=400, detail="No working days in the selected range")
    if payload.half_day:
        days = 0.5          # one working day (the schema checks start == end), half of it
    hours = None
    if payload.leave_type == "short":
        try:
            hours = leave_policy.check_short(db, emp.id, payload.start_date,
                                             payload.start_time, payload.end_time)
        except ValueError as err:
            raise HTTPException(status_code=400, detail=str(err))
        days = 0.0          # hours, not days: no day balance is used

    # Reject a request that overlaps an existing pending/approved one. Two ranges
    # overlap iff each starts on or before the other ends.
    overlap = (
        db.query(LeaveRequest)
        .filter(
            LeaveRequest.employee_id == emp.id,
            LeaveRequest.status.in_(("pending", "pending_hr", "approved")),
            LeaveRequest.start_date <= payload.end_date,
            LeaveRequest.end_date >= payload.start_date,
        )
        .first()
    )
    if overlap:
        raise HTTPException(
            status_code=400,
            detail=f"This range overlaps an existing {overlap.status} leave request "
                   f"({overlap.start_date} to {overlap.end_date})",
        )

    ledger = None
    if payload.leave_type in DAY_LEAVE_TYPES:
        years = _split_lop(db, emp.id, payload.leave_type,
                           _year_parts(db, emp.id, payload.start_date, payload.end_date, days))
        lop_days = sum(p["lop"] for p in years)
        is_lop = lop_days > 0
        ledger = {"years": years}
    else:
        is_lop, lop_days = False, 0.0
        if payload.leave_type == "comp_off":
            available = leave_policy.comp_off_available(db, emp.id, payload.start_date)
            if days > available:
                raise HTTPException(status_code=400,
                                    detail=f"Not enough comp-off: you have {available:g} day(s) valid on "
                                           f"{payload.start_date}. Claim worked holidays / weekly offs first.")

    req = LeaveRequest(
        employee_id=emp.id,
        leave_type=payload.leave_type,
        start_date=payload.start_date,
        end_date=payload.end_date,
        days_requested=days,
        half_day=payload.half_day,
        start_time=payload.start_time if hours else None,
        end_time=payload.end_time if hours else None,
        hours=hours,
        is_lop=is_lop,
        lop_days=lop_days,
        status="pending",
        reason=payload.reason,
        ledger=ledger,
    )
    db.add(req)
    db.commit()
    db.refresh(req)

    # Tell whoever has to decide. Without this the request simply sits there —
    # the approver has no way to know it arrived. Falls back to admins when the
    # employee has no reporting manager set.
    approvers = []
    if emp.reporting_manager_id:
        approvers = (
            db.query(Employee)
            .filter(Employee.id == emp.reporting_manager_id, Employee.is_active == True)  # noqa: E712
            .all()
        )
    if not approvers:
        approvers = (
            db.query(Employee)
            .filter(Employee.role == "admin", Employee.is_active == True)  # noqa: E712
            .all()
        )

    for approver in approvers:
        notify(
            db, approver.id,
            title="Leave request awaiting approval",
            message=(f"{emp.name} requested {hours:g} h of short leave on {payload.start_date} "
                     f"({payload.start_time:%H:%M}-{payload.end_time:%H:%M})." if hours else
                     f"{emp.name} requested a half day ({payload.half_day} half) of "
                     f"{payload.leave_type} leave on {payload.start_date}." if payload.half_day else
                     f"{emp.name} requested {days:g} day(s) of {payload.leave_type} leave "
                     f"from {payload.start_date} to {payload.end_date}."),
            category="leave",
            link="/my-team" if approver.role == "manager" else "/leaves",
            created_by=current_user.id, event="approval_waiting",
        )
    if emp.id != current_user.id:                           # filed for them by HR or their manager
        notify(db, emp.id, title="Leave filed for you",
               message=f"{current_user.name} filed {req.leave_type} leave for you from {req.start_date} to {req.end_date}.",
               category="leave", link="/leaves", created_by=current_user.id)

    log_action(
        db, "leave_requested", current_user.id,
        {"leave_id": req.id, "employee_id": emp.id, "leave_type": req.leave_type, "days": days, "half_day": payload.half_day,
         "notified": [a.id for a in approvers]},
        request=request, resource_type="leave_request", resource_id=req.id,
    )
    from app.services import webhooks                       # Phase 8 D
    webhooks.emit(db, "leave.requested", {
        "leave_id": req.id, "employee_id": emp.id, "employee_code": emp.employee_code,
        "leave_type": req.leave_type, "start_date": req.start_date.isoformat(), "end_date": req.end_date.isoformat(),
        "days": req.days_requested, "half_day": req.half_day, "unpaid": bool(req.is_lop), "status": req.status})
    db.refresh(req)
    return req


# ── Admin: Approve ────────────────────────────────────────────────────────────

@router.put("/{leave_id}/approve", response_model=LeaveRequestResponse)
def approve_leave(
    leave_id: int,
    request: Request,
    db: Session = Depends(get_db),
    current_user: Employee = Depends(require_permission(TEAM_LEAVE_APPROVE)),
):
    req = db.query(LeaveRequest).filter(LeaveRequest.id == leave_id).first()
    if not req:
        raise HTTPException(status_code=404, detail="Leave request not found")
    if req.status not in ("pending", "pending_hr"):
        raise HTTPException(status_code=400, detail=f"Request is already {req.status}")
    if req.status == "pending_hr" and current_user.role != "admin":
        raise HTTPException(status_code=403, detail="This leave is waiting for HR's approval")
    _ensure_can_decide(req, current_user, db)
    _ensure_open_months(db, req.employee_id, req.start_date, req.end_date)

    # Two levels: a long or unpaid leave approved by the manager waits for HR.
    if req.status == "pending" and current_user.role != "admin" and leave_policy.needs_hr(req):
        req.status = "pending_hr"
        req.manager_approved_by = current_user.id
        req.manager_approved_at = datetime.utcnow()
        db.commit()
        db.refresh(req)
        for (hr_id,) in db.query(Employee.id).filter(Employee.role == "admin", Employee.is_active == True).all():  # noqa: E712
            notify(db, hr_id, title="Leave awaiting HR approval",
                   message=f"{current_user.name} approved {req.employee.name}'s {req.days_requested:g} day(s) of "
                           f"{req.leave_type} leave from {req.start_date}; it needs HR as well.",
                   category="leave", link="/leaves", created_by=current_user.id, event="approval_waiting")
        notify(db, req.employee_id, title="Leave approved by your manager",
               message=f"Your {req.leave_type} leave from {req.start_date} to {req.end_date} now waits for HR.",
               category="leave", link="/leaves", created_by=current_user.id)
        log_action(db, "leave_manager_approved", current_user.id,
                   {"leave_id": req.id, "employee_id": req.employee_id, "days": req.days_requested,
                    "lop_days": req.lop_days},
                   request=request, resource_type="leave_request", resource_id=req.id)
        return req

    if req.leave_type in DAY_LEAVE_TYPES:
        for part in leave_policy.ledger_years(req):
            balance = _get_or_create_balance(db, req.employee_id, req.leave_type, part["year"])
            balance.used_days += part["days"] - part["lop"]
            balance.lop_days  += part["lop"]
    elif req.leave_type == "comp_off":
        try:
            taken = leave_policy.consume_comp_off(db, req.employee_id, req.days_requested, req.start_date)
        except ValueError as err:
            db.rollback()
            raise HTTPException(status_code=400, detail=str(err))
        req.ledger = {"comp_off": taken}

    req.status      = "approved"
    req.approved_by = current_user.id
    db.commit()
    db.refresh(req)

    log_action(
        db, LEAVE_APPROVED, current_user.id,
        {
            "leave_id": req.id,
            "employee_id": req.employee_id,
            "leave_type": req.leave_type,
            "days": req.days_requested,
            "lop_days": req.lop_days,
        },
        request=request, resource_type="leave_request", resource_id=req.id,
    )
    notify(
        db, req.employee_id,
        title="Leave approved",
        message=f"Your {req.leave_type} leave from {req.start_date} to {req.end_date} was approved.",
        category="leave", link="/leaves", created_by=current_user.id,
        event="leave_approved", params={"kind": req.leave_type, "dates": _dates(req)},
    )
    _message_leave(db, req, "leave_approved")
    return req


# ── Cancel / withdraw (37 A1) ─────────────────────────────────────────────────

@router.put("/{leave_id}/cancel", response_model=LeaveRequestResponse)
@router.post("/{leave_id}/cancel", response_model=LeaveRequestResponse)          # 39 BUG-11: the usual spellings
@router.post("/{leave_id}/withdraw", response_model=LeaveRequestResponse)
@router.delete("/{leave_id}", response_model=LeaveRequestResponse)
def cancel_leave(
    leave_id: int,
    request: Request,
    payload: DecisionIn = DecisionIn(),
    db: Session = Depends(get_db),
    current_user: Employee = Depends(get_current_user),
):
    """Withdraw a pending leave (its owner) or cancel an approved one: the owner before it starts,
    HR (not their own) while its months are open. Approved days go back to the balance / comp-off."""
    req = db.query(LeaveRequest).filter(LeaveRequest.id == leave_id).first()
    if not req:
        raise HTTPException(status_code=404, detail="Leave request not found")
    own = req.employee_id == current_user.id
    hr = current_user.role == "admin" and not own
    if not own and not hr:
        raise HTTPException(status_code=403, detail="Only the employee or HR can cancel this leave")
    if hr:
        if db.query(Employee.id).filter(Employee.id == req.employee_id).first() is None:
            raise HTTPException(status_code=404, detail="Leave request not found")   # outside their scope
    if req.status not in ("pending", "pending_hr", "approved"):
        raise HTTPException(status_code=409, detail=f"This leave is already {req.status}")
    if req.status == "approved":
        today = location_service.now_in(location_service.timezone_for(db, req.employee)).date()
        if own and req.start_date <= today:
            raise HTTPException(status_code=409, detail="This leave has started: ask HR to cancel it")
        _ensure_open_months(db, req.employee_id, req.start_date, req.end_date)
    was = leave_policy.cancel(db, req, current_user.id, payload.note if payload else None)
    db.commit()
    db.refresh(req)

    log_action(db, "leave_cancelled" if was == "approved" else "leave_withdrawn", current_user.id,
               {"leave_id": req.id, "employee_id": req.employee_id, "leave_type": req.leave_type, "was": was,
                "days": req.days_requested, "note": req.cancel_note},
               request=request, resource_type="leave_request", resource_id=req.id)
    what = f"{req.leave_type} leave from {req.start_date} to {req.end_date}"
    if hr:
        notify(db, req.employee_id, title="Leave cancelled by HR",
               message=f"{current_user.name} cancelled your {what}."
                       + (f" Reason: {req.cancel_note}" if req.cancel_note else ""),
               category="leave", link="/leaves", created_by=current_user.id)
    else:
        told = {req.approved_by, req.manager_approved_by} - {None, current_user.id}
        if was != "approved" and req.employee and req.employee.reporting_manager_id:
            told.add(req.employee.reporting_manager_id)
        for uid in told - {current_user.id}:
            notify(db, uid, title="Leave withdrawn" if was != "approved" else "Leave cancelled",
                   message=f"{current_user.name} {'withdrew' if was != 'approved' else 'cancelled'} their {what}.",
                   category="leave", link="/leaves", created_by=current_user.id)
    from app.services import webhooks
    webhooks.emit(db, "leave.cancelled", {
        "leave_id": req.id, "employee_id": req.employee_id, "leave_type": req.leave_type,
        "start_date": req.start_date.isoformat(), "end_date": req.end_date.isoformat(),
        "days": req.days_requested, "was": was, "by": current_user.id})
    return req


# ── Admin: Reject ─────────────────────────────────────────────────────────────

@router.put("/{leave_id}/reject", response_model=LeaveRequestResponse)
def reject_leave(
    leave_id: int,
    request: Request,
    payload: DecisionIn = DecisionIn(),          # Phase 11 D: an optional reason, shown to the employee
    db: Session = Depends(get_db),
    current_user: Employee = Depends(require_permission(TEAM_LEAVE_APPROVE)),
):
    req = db.query(LeaveRequest).filter(LeaveRequest.id == leave_id).first()
    if not req:
        raise HTTPException(status_code=404, detail="Leave request not found")
    if req.status not in ("pending", "pending_hr"):
        raise HTTPException(status_code=400, detail=f"Request is already {req.status}")
    if req.status == "pending_hr" and current_user.role != "admin":
        raise HTTPException(status_code=403, detail="This leave is waiting for HR's decision")
    _ensure_can_decide(req, current_user, db)

    req.status      = "rejected"
    req.approved_by = current_user.id
    req.decision_note = ((payload.note or "").strip()[:500] or None) if payload else None
    db.commit()
    db.refresh(req)

    log_action(
        db, LEAVE_REJECTED, current_user.id,
        {"leave_id": req.id, "employee_id": req.employee_id, "leave_type": req.leave_type, "note": req.decision_note},
        request=request, resource_type="leave_request", resource_id=req.id,
    )
    notify(
        db, req.employee_id,
        title="Leave rejected",
        message=f"Your {req.leave_type} leave from {req.start_date} to {req.end_date} was not approved."
                + (f" Reason: {req.decision_note}" if req.decision_note else ""),
        category="leave", link="/leaves", created_by=current_user.id,
        event="leave_rejected", params={"kind": req.leave_type, "dates": _dates(req), "note": req.decision_note},
    )
    _message_leave(db, req, "leave_rejected")
    return req


def _message_leave(db: Session, req, event: str) -> None:
    """Phase 7 B: WhatsApp / SMS of the decision, in the employee's language."""
    from app.services import messaging, webhooks
    emp = db.get(Employee, req.employee_id)
    webhooks.emit(db, "leave.decided", {                       # Phase 8 B
        "leave_id": req.id, "employee_id": req.employee_id, "employee_code": emp.employee_code if emp else None,
        "leave_type": req.leave_type, "start_date": req.start_date.isoformat(), "end_date": req.end_date.isoformat(),
        "days": req.days_requested, "status": req.status, "note": req.decision_note})
    lang = emp.language if emp is not None and emp.language in messaging.TEXTS else "en"
    messaging.notify_employee(db, emp, event, kind=messaging.leave_kind(req.leave_type, lang), dates=_dates(req))


def _dates(req) -> str:
    return (f"{req.start_date:%d %b}" if req.start_date == req.end_date
            else f"{req.start_date:%d %b} – {req.end_date:%d %b}")


# ── Balance ───────────────────────────────────────────────────────────────────

@router.get("/balance/{employee_id}", response_model=List[LeaveBalanceResponse])
def get_leave_balance(
    employee_id: int,
    request: Request,
    db: Session = Depends(get_db),
    current_user: Employee = Depends(get_current_user),
):
    ensure_self_or_admin(employee_id, current_user, db, request, "leave_balance", allow_manager=True)   # stage 7: as the history

    emp = db.query(Employee).filter(Employee.id == employee_id).first()
    if not emp:
        raise HTTPException(status_code=404, detail="Employee not found")

    year = date.today().year
    balances = [
        _get_or_create_balance(db, employee_id, lt, year)
        for lt in ("sick", "casual", "earned")
    ]
    db.commit()
    return [LeaveBalanceResponse.from_orm_with_remaining(b) for b in balances]


# ── History ───────────────────────────────────────────────────────────────────

@router.get("/history/{employee_id}", response_model=List[LeaveRequestResponse])
def get_leave_history(
    employee_id: int,
    request: Request,
    db: Session = Depends(get_db),
    current_user: Employee = Depends(get_current_user),
):
    ensure_self_or_admin(employee_id, current_user, db, request, "leave_history", allow_manager=True)

    emp = db.query(Employee).filter(Employee.id == employee_id).first()
    if not emp:
        raise HTTPException(status_code=404, detail="Employee not found")

    return (
        db.query(LeaveRequest)
        .options(joinedload(LeaveRequest.employee))
        .filter(LeaveRequest.employee_id == employee_id)
        .order_by(LeaveRequest.created_at.desc())
        .all()
    )


# ── Admin: All Pending ────────────────────────────────────────────────────────

@router.get("/pending", response_model=List[LeaveRequestResponse])
def get_pending_leaves(
    db: Session = Depends(get_db),
    current_user: Employee = Depends(require_admin),
):
    return (
        db.query(LeaveRequest)
        .options(joinedload(LeaveRequest.employee))
        .filter(LeaveRequest.status.in_(("pending", "pending_hr")))
        .order_by(LeaveRequest.created_at.asc())
        .all()
    )


# ── Short leave and comp-off balances ─────────────────────────────────────────

@router.get("/extras/{employee_id}")
def get_leave_extras(employee_id: int, request: Request, db: Session = Depends(get_db),
                     current_user: Employee = Depends(get_current_user)):
    """This month's short-leave allowance and the comp-off balance."""
    ensure_self_or_admin(employee_id, current_user, db, request, "leave_balance")
    today = date.today()
    return {"short": leave_policy.short_allowance(db, employee_id, today.year, today.month),
            "comp_off": leave_policy.comp_off_balance(db, employee_id, today),
            "carry_forward_caps": leave_policy.carry_caps()}


# ── Comp-off claims ───────────────────────────────────────────────────────────

def _credit_view(c: CompOffCredit) -> dict:
    return {"id": c.id, "employee_id": c.employee_id, "employee_name": c.employee.name if c.employee else None,
            "worked_date": c.worked_date.isoformat(), "days": c.days, "reason": c.reason, "status": c.status,
            "decided_by": c.decider.name if c.decider else None,
            "decided_at": c.decided_at.isoformat() if c.decided_at else None, "decision_note": c.decision_note,
            "expires_on": c.expires_on.isoformat(), "used_days": c.used_days or 0,
            "created_at": c.created_at.isoformat() if c.created_at else None}


@router.get("/comp-off/eligible")
def comp_off_eligible(db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    """Your worked holidays / weekly offs that can still be claimed."""
    return leave_policy.comp_off_eligible(db, current_user)


@router.post("/comp-off/claim", status_code=201)
def claim_comp_off(payload: CompOffClaimIn, request: Request, db: Session = Depends(get_db),
                   current_user: Employee = Depends(get_current_user)):
    day = next((e for e in leave_policy.comp_off_eligible(db, current_user)
                if e["date"] == payload.worked_date.isoformat()), None)
    if day is None:
        raise HTTPException(status_code=400, detail=f"{payload.worked_date} can't be claimed: only a holiday or "
                            "weekly off worked for at least half a day, in the last "
                            f"{leave_policy.settings.COMP_OFF_EXPIRY_DAYS} days and not claimed before.")
    c = CompOffCredit(employee_id=current_user.id, worked_date=payload.worked_date, days=day["days"],
                      reason=(payload.reason or day["reason"])[:500], status="pending",
                      expires_on=date.fromisoformat(day["expires_on"]))
    db.add(c)
    db.commit()
    db.refresh(c)
    approvers = ([current_user.reporting_manager_id] if current_user.reporting_manager_id else
                 [i for (i,) in db.query(Employee.id).filter(Employee.role == "admin", Employee.is_active == True)])  # noqa: E712
    for a in approvers:
        notify(db, a, title="Comp-off claim awaiting approval",
               message=f"{current_user.name} worked {day['reason'].lower()} on {payload.worked_date} "
                       f"and claims {day['days']:g} day of comp-off.",
               category="leave", link="/leaves", created_by=current_user.id, event="approval_waiting")
    log_action(db, "comp_off_claimed", current_user.id, {"credit_id": c.id, "worked_date": str(c.worked_date),
                                                          "days": c.days}, request=request,
               resource_type="comp_off", resource_id=c.id)
    return _credit_view(c)


@router.get("/comp-off")
def list_comp_off(scope: str = "mine", status: str | None = None, db: Session = Depends(get_db),
                  current_user: Employee = Depends(get_current_user)):
    """scope=mine: your claims; scope=team: the claims you can decide
    (a manager: their direct reports; HR: everyone)."""
    q = db.query(CompOffCredit).options(joinedload(CompOffCredit.employee))
    if scope == "team":
        if current_user.role == "admin":
            pass
        elif current_user.role == "manager":
            ids = [i for (i,) in db.query(Employee.id).filter(Employee.reporting_manager_id == current_user.id)]
            q = q.filter(CompOffCredit.employee_id.in_(ids or [-1]))
        else:
            raise HTTPException(status_code=403, detail="Only managers and HR decide comp-off claims")
    else:
        q = q.filter(CompOffCredit.employee_id == current_user.id)
    if status:
        q = q.filter(CompOffCredit.status == status)
    return [_credit_view(c) for c in q.order_by(CompOffCredit.created_at.desc()).all()]


def _decide_comp_off(credit_id: int, approve: bool, payload: DecisionIn, request: Request, db: Session,
                     current_user: Employee) -> dict:
    c = db.query(CompOffCredit).filter(CompOffCredit.id == credit_id).first()
    if c is None:
        raise HTTPException(status_code=404, detail="Comp-off claim not found")
    if c.status != "pending":
        raise HTTPException(status_code=400, detail=f"This claim is already {c.status}")
    if current_user.role != "admin":
        if c.employee_id == current_user.id:
            raise HTTPException(status_code=403, detail="You cannot decide your own comp-off claim")
        if not is_manager_of(current_user, c.employee_id, db):
            raise HTTPException(status_code=403, detail="This employee is not one of your direct reports")
    c.status = "approved" if approve else "rejected"
    c.decided_by, c.decided_at = current_user.id, datetime.utcnow()
    c.decision_note = (payload.note or "")[:500] or None
    db.commit()
    db.refresh(c)
    notify(db, c.employee_id, title=f"Comp-off {c.status}",
           message=f"Your comp-off claim for {c.worked_date} ({c.days:g} day) was {c.status}"
                   + (f": {c.decision_note}" if c.decision_note else "."),
           category="leave", link="/leaves", created_by=current_user.id, event=f"compoff_{c.status}",
           params={"date": f"{c.worked_date:%d %b}", "days": f"{c.days:g}", "note": c.decision_note})
    log_action(db, f"comp_off_{c.status}", current_user.id,
               {"credit_id": c.id, "employee_id": c.employee_id, "days": c.days, "note": c.decision_note},
               request=request, resource_type="comp_off", resource_id=c.id)
    return _credit_view(c)


@router.post("/comp-off/{credit_id}/approve")
def approve_comp_off(credit_id: int, request: Request, payload: DecisionIn = DecisionIn(),
                     db: Session = Depends(get_db),
                     current_user: Employee = Depends(require_permission(TEAM_LEAVE_APPROVE))):
    return _decide_comp_off(credit_id, True, payload, request, db, current_user)


@router.post("/comp-off/{credit_id}/reject")
def reject_comp_off(credit_id: int, request: Request, payload: DecisionIn = DecisionIn(),
                    db: Session = Depends(get_db),
                    current_user: Employee = Depends(require_permission(TEAM_LEAVE_APPROVE))):
    return _decide_comp_off(credit_id, False, payload, request, db, current_user)


# ── Year-end carry-forward (HR) ───────────────────────────────────────────────

@router.post("/year-end")
def year_end(payload: YearEndIn, request: Request, db: Session = Depends(get_db),
             current_user: Employee = Depends(require_admin)):
    """Carry unused leave from payload.year - 1 into payload.year, up to the caps
    (LEAVE_CARRY_FORWARD). Runs by itself on 1 January; safe to run again."""
    if not 2020 <= payload.year <= date.today().year + 1:
        raise HTTPException(status_code=400, detail="Pick this year or next year")
    result = leave_policy.run_year_end(db, payload.year)
    log_action(db, "leave_year_end", current_user.id, result, request=request,
               resource_type="leave_balance", resource_id=payload.year)
    return result
