"""
Monthly timesheet sign-off.

  GET  /timesheets?year=&month=[&location_id=&department=]
                                    one row per person in scope (optionally one site / department): the month's
                                    counts, pending corrections, open TimeGuard
                                    exceptions, signed or not
  POST /timesheets/sign             {year, month, employee_ids, note}
  POST /timesheets/reopen           {year, month, employee_ids}  (HR only)

A manager signs off their direct reports (never themselves), HR anyone. Only
a month that has ended can be signed. A signed month refuses HR edits, the
manual log and correction requests (timesheet_service.ensure_unlocked).
"""
from collections import Counter
from datetime import date
from typing import Annotated, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field, StrictInt, field_validator
from sqlalchemy import func
from sqlalchemy.orm import Session, defer

from app.core.database import get_db
from app.core.dependencies import require_permission
from app.core.permissions import TEAM_TIMESHEET_APPROVE, TIMESHEET_REOPEN
from app.core.fast_json import fast_get
from app.models.employee import Employee
from app.models.timesheet import AttendanceCorrection, TimesheetSignoff
from app.services import location_service, timeguard, timesheet_service
from app.services.attendance_status import is_leave_status, live_flags, statuses_for_range_many
from app.services.audit_service import log_action
from app.services.shift_service import ShiftResolver

router = APIRouter(prefix="/timesheets", tags=["Timesheets"])

PRESENT = ("present", "late", "half_day")
LEAVES = ("sick_leave", "casual_leave", "paid_leave", "unpaid_leave")   # 38: is_leave_status counts every type


def _today(db: Session, actor: Employee) -> date:
    return location_service.now_in(location_service.timezone_for(db, actor)).date()


def _people(db: Session, actor: Employee, location_id: int | None = None,
            department: str | None = None, search: str | None = None, query: bool = False):
    ids = timesheet_service.scope_ids(actor, db)
    q = db.query(Employee).filter(Employee.is_active == True)  # noqa: E712
    if ids is not None:
        q = q.filter(Employee.id.in_(ids or [-1]))
    if location_id:              # Stage 4: one site at a time for a big company (no site set = the default site)
        from app.models.location import Location
        loc = db.get(Location, location_id)
        if loc is not None and loc.is_default:
            q = q.filter((Employee.location_id == location_id) | (Employee.location_id.is_(None)))
        else:
            q = q.filter(Employee.location_id == location_id)
    if department:
        q = q.filter(Employee.department == department)
    if search:
        from app.routers.employees import _search
        q = _search(q, search, Employee.name, Employee.employee_code, Employee.email)
    q = q.order_by(Employee.name)
    return q if query else q.all()


@fast_get(router, "")
def month_timesheets(year: int = Query(..., ge=2000, le=2100), month: int = Query(..., ge=1, le=12),
                     db: Session = Depends(get_db),
                     current_user: Employee = Depends(require_permission(TEAM_TIMESHEET_APPROVE)),
                     location_id: Annotated[Optional[int], Query(ge=1)] = None,
                     department: Annotated[Optional[str], Query(max_length=100)] = None,
                     page: Annotated[Optional[int], Query(ge=1, le=100_000)] = None,
                     size: Annotated[int, Query(ge=1, le=500)] = 50,
                     q: Annotated[Optional[str], Query(max_length=100)] = None):
    """34 S: with `page` (and `size`, `q`), only that page of people is worked out, and the answer adds
    `total`, `page` and `size`."""
    first, last = timesheet_service.month_range(year, month)
    today = _today(db, current_user)
    found = _people(db, current_user, location_id, (department or "").strip() or None, q if page else None,
                    query=page is not None)
    if page is not None:
        total = found.with_entities(func.count(Employee.id)).order_by(None).scalar()
        people = (found.options(defer(Employee.custom), defer(Employee.address), defer(Employee.emergency_contact))
                  .order_by(Employee.id).offset((page - 1) * size).limit(size).all())
    else:
        people = found
    ids = [p.id for p in people]
    signoffs = {s.employee_id: s for s in db.query(TimesheetSignoff)
                .filter(TimesheetSignoff.year == year, TimesheetSignoff.month == month,
                        TimesheetSignoff.employee_id.in_(ids or [-1])).all()}
    pending = dict(db.query(AttendanceCorrection.employee_id, func.count(AttendanceCorrection.id))
                   .filter(AttendanceCorrection.status == "pending",
                           AttendanceCorrection.date >= first, AttendanceCorrection.date <= last,
                           AttendanceCorrection.employee_id.in_(ids or [-1]))
                   .group_by(AttendanceCorrection.employee_id).all())
    # one batch, not ~10 queries a person; first, so TimeGuard below reuses the month's rows (same session)
    shifts = ShiftResolver(db).prefetch(ids)          # one resolver for the three
    by_person = statuses_for_range_many(db, people, first, last, shifts)
    exc = Counter(e["employee_id"] for e in timeguard.find_exceptions(db, ids, first, min(last, today), today, "open",
                                                                       shifts))

    from app.core.dependencies import another_hr
    own_ok = current_user.role == "admin" and not another_hr(db, current_user)      # 48 B3: as ensure_can_decide
    rows = []
    for emp in people:
        days = by_person[emp.id]
        counts = Counter(st.status for st, _ in days.values())
        overtime = sum(live_flags(log, shifts.policy(emp.id, d))[2]
                       for d, (_, log) in days.items() if log is not None and log.login_time)
        s = signoffs.get(emp.id)
        rows.append({
            "employee_id": emp.id, "name": emp.name, "department": emp.department, "role": emp.role,
            "present": sum(counts[k] for k in PRESENT), "late": counts["late"], "half_day": counts["half_day"],
            "absent": counts["absent"],
            # a half-day leave counts 0.5, as on the monthly report
            "leave": sum(0.5 if st.half_leave else 1 for st, _ in days.values()
                         if is_leave_status(st.status) or st.half_leave),
            "overtime_hours": round(overtime / 60, 1),
            "pending_corrections": pending.get(emp.id, 0),
            "open_exceptions": exc.get(emp.id, 0),
            "signed": s is not None,
            "signed_by": s.signer.name if s and s.signer else None,
            "signed_at": s.signed_at.isoformat() if s else None,
            "can_sign": emp.id != current_user.id or own_ok,
        })
    out = {"year": year, "month": month, "ended": timesheet_service.month_has_ended(year, month, today),
           "can_reopen": current_user.role == "admin", "location_id": location_id,
           "department": (department or "").strip() or None, "rows": rows}
    if page is not None:
        out.update(total=total, page=page, size=size)
    return out


class SignIn(BaseModel):
    year: int = Field(ge=2000, le=2100)
    month: int = Field(ge=1, le=12)
    employee_ids: list[StrictInt] = Field(min_length=1, max_length=1000)
    note: Optional[str] = Field(default=None, max_length=1000)
    confirm_pending: bool = False     # sign off although corrections are waiting (decided after a reopen)


@router.post("/sign")
def sign_off(payload: SignIn, request: Request, db: Session = Depends(get_db),
             current_user: Employee = Depends(require_permission(TEAM_TIMESHEET_APPROVE))):
    if not timesheet_service.month_has_ended(payload.year, payload.month, _today(db, current_user)):
        raise HTTPException(400, "A month can be signed off only after it has ended")
    ids = sorted(set(payload.employee_ids))
    skipped, refused = [], None
    for emp_id in ids:                                       # 48 B3: the rest are signed; these come back with the reason
        try:
            timesheet_service.ensure_can_decide(current_user, emp_id, db, "timesheet")
        except HTTPException as e:
            skipped.append({"employee_id": emp_id, "reason": str(e.detail)})
            refused = refused or e
    if refused is not None and len(skipped) == len(ids):
        raise refused
    ids = [i for i in ids if i not in {s["employee_id"] for s in skipped}]
    found = {r[0] for r in db.query(Employee.id).filter(Employee.id.in_(ids)).all()}
    if missing := [i for i in ids if i not in found]:
        raise HTTPException(404, f"Employee(s) not found: {missing}")
    already = {r[0] for r in db.query(TimesheetSignoff.employee_id)
               .filter(TimesheetSignoff.year == payload.year, TimesheetSignoff.month == payload.month,
                       TimesheetSignoff.employee_id.in_(ids)).all()}
    new = [i for i in ids if i not in already]
    first, last = timesheet_service.month_range(payload.year, payload.month)
    waiting = (db.query(AttendanceCorrection)
               .filter(AttendanceCorrection.employee_id.in_(new or [-1]), AttendanceCorrection.status == "pending",
                       AttendanceCorrection.date >= first, AttendanceCorrection.date <= last).all())
    if waiting and not payload.confirm_pending:
        from app.core.errors import AppError
        raise AppError(409, f"{len(waiting)} correction request(s) are still waiting for this month. Decide them "
                            "first, or sign off anyway (they can be approved only after a reopen).",
                       code="pending_corrections")
    for emp_id in new:
        db.add(TimesheetSignoff(employee_id=emp_id, year=payload.year, month=payload.month,
                                signed_by=current_user.id, note=payload.note))
    db.commit()
    log_action(db, "timesheet_signed", current_user.id,
               {"year": payload.year, "month": payload.month, "employee_ids": new, "already": sorted(already),
                "note": payload.note, "pending_corrections": [c.id for c in waiting]},
               request=request, resource_type="timesheet", resource_id=f"{payload.year}-{payload.month:02d}")
    if new:                                                 # Phase 8 D
        from app.services import webhooks
        codes = dict(db.query(Employee.id, Employee.employee_code).filter(Employee.id.in_(new)))
        webhooks.emit(db, "timesheet.signed", {"year": payload.year, "month": payload.month,
                                               "employees": [{"employee_id": i, "employee_code": codes.get(i)} for i in new],
                                               "signed_by": current_user.name, "note": payload.note})
    names = dict(db.query(Employee.id, Employee.name).filter(Employee.id.in_([s["employee_id"] for s in skipped] or [-1])))
    return {"signed": len(new), "already_signed": len(already),
            "skipped": [{**s, "name": names.get(s["employee_id"])} for s in skipped]}


class ReopenIn(BaseModel):
    year: int = Field(ge=2000, le=2100)
    month: int = Field(ge=1, le=12)
    employee_ids: list[StrictInt] = Field(min_length=1, max_length=1000)
    reason: str = Field(max_length=1000)

    @field_validator("reason")
    @classmethod
    def _reason(cls, v):
        v = v.strip()
        if len(v) < 5:
            raise ValueError("Say briefly why the month is reopened")
        return v


@router.post("/reopen")
def reopen(payload: ReopenIn, request: Request, db: Session = Depends(get_db),
           current_user: Employee = Depends(require_permission(TIMESHEET_REOPEN))):
    rows = (db.query(TimesheetSignoff)
            .filter(TimesheetSignoff.year == payload.year, TimesheetSignoff.month == payload.month,
                    TimesheetSignoff.employee_id.in_(payload.employee_ids)).all())
    removed = [{"employee_id": r.employee_id, "signed_by": r.signed_by,
                "signed_at": r.signed_at.isoformat()} for r in rows]
    for r in rows:
        db.delete(r)
    db.commit()
    log_action(db, "timesheet_reopened", current_user.id,
               {"year": payload.year, "month": payload.month, "reopened": removed, "reason": payload.reason},
               request=request, resource_type="timesheet", resource_id=f"{payload.year}-{payload.month:02d}")
    return {"reopened": len(rows)}
