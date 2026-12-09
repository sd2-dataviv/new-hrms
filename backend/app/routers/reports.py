"""
Timesheet reports (Phase 5 C), for the HR Head.

  GET    /reports/schedules              the scheduled reports
  POST   /reports/schedules              add one
  PUT    /reports/schedules/{id}         change one (is_active false pauses it)
  DELETE /reports/schedules/{id}
  POST   /reports/schedules/{id}/run     "Send now": make it for its last period and send it
  GET    /reports/runs                   the reports made (newest first)
  GET    /reports/runs/{id}/download     a report's Excel file again
  GET    /reports/timesheet.xlsx?start&end&scope&scope_id&scope_value   any range, downloaded at once
"""
import re
from datetime import date, time
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import require_admin
from app.models.employee import Employee
from app.models.report import ReportRun, ReportSchedule
from app.services import excel, location_service, timesheet_report
from app.services.audit_service import log_action

router = APIRouter(prefix="/reports", tags=["Reports"])
EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
MAX_ID = 2_147_483_647


class ScheduleFields(BaseModel):
    send_time: Optional[time] = None
    recipients: Optional[list[str]] = None
    scope: Optional[Literal["all", "location", "department", "agency"]] = None
    scope_id: Optional[int] = Field(None, ge=1, le=MAX_ID)
    scope_value: Optional[str] = Field(None, max_length=100)

    @field_validator("recipients")
    @classmethod
    def valid_recipients(cls, v):
        if v is None:
            return v
        out = [x.strip() for x in v if x and x.strip()]
        bad = [x for x in out if not EMAIL.match(x)]
        if bad:
            raise ValueError(f"Not an e-mail address: {', '.join(bad)}")
        if len(out) > 20:
            raise ValueError("At most 20 recipients")
        return out


class ScheduleIn(ScheduleFields):
    name: str = Field(..., min_length=2, max_length=100)
    frequency: Literal["daily", "weekly", "monthly"]
    send_time: time = time(8, 0)
    recipients: list[str] = []
    scope: Literal["all", "location", "department", "agency"] = "all"


class ScheduleUpdate(ScheduleFields):
    name: Optional[str] = Field(None, min_length=2, max_length=100)
    frequency: Optional[Literal["daily", "weekly", "monthly"]] = None
    is_active: Optional[bool] = None


def _view(s: ReportSchedule) -> dict:
    today = location_service.now_in(location_service.FALLBACK_TIMEZONE).date()
    start, end = timesheet_report.period_for(s.frequency, today)
    return {"id": s.id, "name": s.name, "frequency": s.frequency, "send_time": s.send_time.strftime("%H:%M"),
            "recipients": s.recipients or [], "scope": s.scope, "scope_id": s.scope_id, "scope_value": s.scope_value,
            "is_active": s.is_active, "last_run_on": s.last_run_on.isoformat() if s.last_run_on else None,
            "covers_now": {"start": start.isoformat(), "end": end.isoformat()}}


def _run_view(r: ReportRun) -> dict:
    return {"id": r.id, "schedule_id": r.schedule_id, "name": r.name, "start": r.start.isoformat(),
            "end": r.end.isoformat(), "scope": r.scope_label, "recipients": r.recipients or [], "status": r.status,
            "error": r.error, "filename": r.filename, "size": r.size,
            "created_at": r.created_at.isoformat() + "Z" if r.created_at else None}


def _check_scope(db: Session, scope: str, scope_id: int | None, scope_value: str | None) -> dict:
    """The scope as stored: only the field the scope uses (2026-12-08 fuzz: "all" kept any scope_id)."""
    clean = {"scope": scope, "scope_id": scope_id if scope in ("location", "agency") else None,
             "scope_value": scope_value if scope == "department" else None}
    try:
        timesheet_report.scope_people(db, scope, clean["scope_id"], clean["scope_value"])
    except ValueError as err:
        raise HTTPException(400, str(err))
    return clean


def _check_recipients(db: Session, user: Employee, recipients: list[str] | None) -> None:
    """Same rule as saved reports: e-mailing the file is a download, and only to the company's own addresses."""
    from app.services.report_builder import may_email_files, outside_recipients
    if recipients and not may_email_files(user):
        raise HTTPException(403, "Your HR role does not let you download files, so it can't schedule reports to be sent")
    outside = outside_recipients(db, recipients or [])
    if outside:
        raise HTTPException(422, [{"loc": ["body", "recipients"], "type": "value_error",
                                   "msg": "Only employees' e-mails or the company's own domains: " + ", ".join(outside)}])


def _schedule_or_404(db: Session, schedule_id: int) -> ReportSchedule:
    s = db.get(ReportSchedule, schedule_id)
    if s is None:
        raise HTTPException(404, "Report schedule not found")
    return s


@router.get("/schedules")
def list_schedules(db: Session = Depends(get_db), _: Employee = Depends(require_admin)):
    return [_view(s) for s in db.query(ReportSchedule).order_by(ReportSchedule.name).all()]


@router.post("/schedules", status_code=201)
def add_schedule(payload: ScheduleIn, request: Request, db: Session = Depends(get_db),
                 current_user: Employee = Depends(require_admin)):
    clean = _check_scope(db, payload.scope, payload.scope_id, payload.scope_value)
    _check_recipients(db, current_user, payload.recipients)
    s = ReportSchedule(**{**payload.model_dump(), **clean}, created_by=current_user.id)
    db.add(s)
    db.commit()
    db.refresh(s)
    log_action(db, "report_schedule_created", current_user.id, {"name": s.name, "frequency": s.frequency,
                                                                 "recipients": len(s.recipients or [])},
               request=request, resource_type="report_schedule", resource_id=s.id)
    return _view(s)


@router.put("/schedules/{schedule_id}")
def update_schedule(schedule_id: int, payload: ScheduleUpdate, request: Request, db: Session = Depends(get_db),
                    current_user: Employee = Depends(require_admin)):
    s = _schedule_or_404(db, schedule_id)
    changes = payload.model_dump(exclude_unset=True)
    merged = {k: changes.get(k, getattr(s, k)) for k in ("scope", "scope_id", "scope_value")}
    clean = _check_scope(db, merged["scope"], merged["scope_id"], merged["scope_value"])
    if "recipients" in changes:
        _check_recipients(db, current_user, changes["recipients"])
    if changes.keys() & clean.keys():
        changes.update(clean)
    for k, v in changes.items():
        setattr(s, k, v)
    db.commit()
    db.refresh(s)
    log_action(db, "report_schedule_updated", current_user.id, {k: str(v) for k, v in changes.items()},
               request=request, resource_type="report_schedule", resource_id=s.id)
    return _view(s)


@router.delete("/schedules/{schedule_id}", status_code=204)
def delete_schedule(schedule_id: int, request: Request, db: Session = Depends(get_db),
                    current_user: Employee = Depends(require_admin)):
    s = _schedule_or_404(db, schedule_id)
    name = s.name
    db.delete(s)
    db.commit()
    log_action(db, "report_schedule_deleted", current_user.id, {"name": name}, request=request,
               resource_type="report_schedule", resource_id=schedule_id)
    return Response(status_code=204)


@router.post("/schedules/{schedule_id}/run")
def run_now(schedule_id: int, request: Request, db: Session = Depends(get_db),
            current_user: Employee = Depends(require_admin)):
    """Make the report for the period it would cover today, and send it."""
    s = _schedule_or_404(db, schedule_id)
    start, end = timesheet_report.period_for(s.frequency, location_service.now_in(
        location_service.FALLBACK_TIMEZONE).date())
    try:
        r = timesheet_report.run(db, name=s.name, start=start, end=end, scope=s.scope, scope_id=s.scope_id,
                                 scope_value=s.scope_value, recipients=s.recipients, created_by=current_user.id)
    except ValueError as err:
        raise HTTPException(400, str(err))
    log_action(db, "report_sent", current_user.id, {"name": s.name, "status": r.status, "run_id": r.id},
               request=request, resource_type="report_run", resource_id=r.id)
    return _run_view(r)


@router.get("/runs")
def list_runs(limit: int = Query(50, ge=1, le=200), db: Session = Depends(get_db),
              _: Employee = Depends(require_admin)):
    rows = db.query(ReportRun).order_by(ReportRun.created_at.desc(), ReportRun.id.desc()).limit(limit).all()
    return [_run_view(r) for r in rows]


def _xlsx(content: bytes, filename: str) -> Response:
    return Response(content, media_type=excel.XLSX,
                    headers={"Content-Disposition": f'attachment; filename="{filename}"'})


@router.get("/runs/{run_id}/download")
def download_run(run_id: int, request: Request, db: Session = Depends(get_db),
                 current_user: Employee = Depends(require_admin)):
    r = db.get(ReportRun, run_id)
    if r is None:
        raise HTTPException(404, "Report not found")
    log_action(db, "report_downloaded", current_user.id, {"run_id": r.id, "name": r.name}, request=request,
               resource_type="report_run", resource_id=r.id)
    return _xlsx(r.content, r.filename)


@router.get("/timesheet.xlsx")
def download_timesheet(request: Request, start: date = Query(...), end: date = Query(...),
                       scope: Literal["all", "location", "department", "agency"] = "all",
                       scope_id: int | None = Query(None, ge=1, le=MAX_ID),
                       scope_value: str | None = Query(None, max_length=100),
                       db: Session = Depends(get_db), current_user: Employee = Depends(require_admin)):
    try:
        people, label = timesheet_report.scope_people(db, scope, scope_id, scope_value)
        content = timesheet_report.build(db, people, start, end, label)
    except ValueError as err:
        raise HTTPException(400, str(err))
    log_action(db, "report_downloaded", current_user.id, {"start": str(start), "end": str(end), "scope": label},
               request=request, resource_type="report_run")
    return _xlsx(content, timesheet_report.filename_for("timesheet", start, end))
