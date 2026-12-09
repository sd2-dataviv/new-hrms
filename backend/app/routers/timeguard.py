"""
TimeGuard exceptions (services/timeguard.py) for managers (their direct
reports) and HR (everyone).

  GET  /timeguard/exceptions?start=&end=&status=open|all&employee_id=
  POST /timeguard/review     {key, employee_id, status: ok|actioned|open, note}
  POST /timeguard/summary    {start, end}: AI digest (rule-based without an LLM)
  POST /timeguard/summary/stream  the same, as server-sent events (what the page uses)
"""
from datetime import date, datetime
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import require_permission
from app.core.permissions import TEAM_TIMESHEET_APPROVE
from app.core.fast_json import fast_get
from app.models.employee import Employee
from app.models.timesheet import TimeguardReview
from app.services import location_service, timeguard, timesheet_service
from app.services.audit_service import log_action

router = APIRouter(prefix="/timeguard", tags=["TimeGuard"])

MAX_RANGE_DAYS = 93
PUNCH_KEYS = ("geo", "spoof", "clock", "site", "ind", "sync", "face", "travel")
LOG_KEYS = ("early", "lateout", "ot", "unapproved_ot", "ban", "noout", "factory")
KEY_PREFIXES = tuple(f"{k}:" for k in PUNCH_KEYS + LOG_KEYS + ("lateness", "camdown"))   # every key services/timeguard.py makes


def _owner_of(db: Session, key: str) -> int | None:
    """Whose exception a key is (the punch / day / person it names), or None if it names nothing."""
    from app.models.attendance import AttendanceLog, AttendancePunch
    kind, _, rest = key.partition(":")
    parts = rest.split(":")
    try:
        if kind in PUNCH_KEYS:
            row = db.query(AttendancePunch.employee_id).filter(AttendancePunch.id == int(parts[-1])).first()
            return row[0] if row else None
        if kind in LOG_KEYS:
            row = db.query(AttendanceLog.employee_id).filter(AttendanceLog.id == int(parts[-1])).first()
            return row[0] if row else None
        if kind == "lateness":
            return int(parts[0])
        if kind == "camdown":
            return int(parts[1])
    except (ValueError, IndexError):
        return None
    return None


def _range(db: Session, actor: Employee, start: date | None, end: date | None) -> tuple[date, date, date]:
    today = location_service.now_in(location_service.timezone_for(db, actor)).date()
    end = end or today
    start = start or end.replace(day=1)
    if start > end:
        raise HTTPException(400, "The start date is after the end date")
    if (end - start).days > MAX_RANGE_DAYS:
        raise HTTPException(400, f"Pick at most {MAX_RANGE_DAYS} days")
    return start, end, today


def _scope(db: Session, actor: Employee, employee_id: int | None) -> list[int] | None:
    ids = timesheet_service.scope_ids(actor, db)
    if employee_id is None:
        return ids
    if ids is not None and employee_id not in ids:
        raise HTTPException(403, "This employee is not one of your direct reports")
    return [employee_id]


@fast_get(router, "/exceptions")
def list_exceptions(start: Optional[date] = None, end: Optional[date] = None,
                    status: Literal["open", "all"] = "open", employee_id: Optional[int] = None,
                    db: Session = Depends(get_db),
                    current_user: Employee = Depends(require_permission(TEAM_TIMESHEET_APPROVE))):
    start, end, today = _range(db, current_user, start, end)
    items = timeguard.find_exceptions(db, _scope(db, current_user, employee_id), start, end, today, status)
    return {"start": start.isoformat(), "end": end.isoformat(), "count": len(items), "exceptions": items}


class ReviewIn(BaseModel):
    key: str = Field(min_length=3, max_length=120)
    employee_id: int
    status: Literal["ok", "actioned", "open"]
    note: Optional[str] = Field(default=None, max_length=1000)


@router.post("/review")
def review_exception(payload: ReviewIn, request: Request, db: Session = Depends(get_db),
                     current_user: Employee = Depends(require_permission(TEAM_TIMESHEET_APPROVE))):
    """Mark an exception OK (nothing wrong) or actioned (dealt with); "open" undoes it."""
    if not payload.key.startswith(KEY_PREFIXES):
        raise HTTPException(400, "Unknown exception")
    timesheet_service.ensure_can_decide(current_user, payload.employee_id, db, "attendance exceptions")
    owner = _owner_of(db, payload.key)
    if owner is None:
        raise HTTPException(400, "Unknown exception")
    if owner != payload.employee_id:
        raise HTTPException(400, "That exception belongs to someone else")
    row = db.query(TimeguardReview).filter(TimeguardReview.key == payload.key).first()
    if row is not None and row.employee_id != payload.employee_id:
        raise HTTPException(400, "That exception belongs to someone else")
    if payload.status == "open":
        if row is not None:
            db.delete(row)
    else:
        if row is None:
            row = TimeguardReview(key=payload.key, employee_id=payload.employee_id)
            db.add(row)
        row.status, row.note, row.reviewed_by = payload.status, payload.note, current_user.id
        row.reviewed_at = datetime.utcnow()
    db.commit()
    log_action(db, "timeguard_reviewed", current_user.id,
               {"key": payload.key, "employee_id": payload.employee_id, "status": payload.status, "note": payload.note},
               request=request, resource_type="timeguard", resource_id=payload.key)
    return {"key": payload.key, "status": payload.status}


class SummaryIn(BaseModel):
    start: Optional[date] = None
    end: Optional[date] = None


@router.post("/summary")
def summary(payload: SummaryIn, db: Session = Depends(get_db),
            current_user: Employee = Depends(require_permission(TEAM_TIMESHEET_APPROVE))):
    start, end, today = _range(db, current_user, payload.start, payload.end)
    items = timeguard.find_exceptions(db, _scope(db, current_user, None), start, end, today, "open")
    return {"start": start.isoformat(), "end": end.isoformat(), "count": len(items),
            **timeguard.summarise(db, items, start, end)}


@router.post("/summary/stream")
def summary_stream(payload: SummaryIn, db: Session = Depends(get_db),
                   current_user: Employee = Depends(require_permission(TEAM_TIMESHEET_APPROVE))):
    """The summary as server-sent events (timeguard.summarise_stream): the
    words appear as the model writes them, and a slow model can't hit the
    gateway's time limit."""
    start, end, today = _range(db, current_user, payload.start, payload.end)
    items = timeguard.find_exceptions(db, _scope(db, current_user, None), start, end, today, "open")

    def events():
        yield timeguard._sse({"type": "meta", "count": len(items), "start": start.isoformat(), "end": end.isoformat()})
        yield from timeguard.summarise_stream(db, items, start, end)

    return StreamingResponse(events(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "Connection": "keep-alive",
                                      "X-Accel-Buffering": "no"})
