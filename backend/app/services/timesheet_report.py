"""
Timesheet reports as Excel files (Phase 5 C): made on a schedule, by "Send
now", or downloaded for any range.

Sheets:
  Summary     per person: days present / late / half / absent, leave days,
              hours worked, overtime hours, flagged punches
  Daily       per person per day: status, check-in, check-out, hours, overtime, flags
  Exceptions  TimeGuard's open exceptions in the range

E-mailed (with the file attached) when SMTP is set up; otherwise the run is
kept as "not_emailed", to download from the Reports page.
"""
import calendar
import re
from datetime import date, datetime, timedelta

from sqlalchemy.orm import Session

from app.core.config import settings  # noqa: F401  (tests patch timesheet_report.settings)
from app.models.agency import Agency
from app.models.attendance import AttendancePunch
from app.models.employee import Employee
from app.models.location import Location
from app.models.report import ReportRun, ReportSchedule
from app.services import attendance_status, central_settings, excel, location_service, timeguard
from app.services.payroll_service import worked_minutes_of
from app.services.shift_service import ShiftResolver

MAX_DAYS = 93


def period_for(frequency: str, today: date) -> tuple[date, date]:
    """The days a scheduled report covers when it runs on `today`."""
    if frequency == "daily":
        y = today - timedelta(days=1)
        return y, y
    if frequency == "weekly":
        monday = today - timedelta(days=today.weekday() + 7)
        return monday, monday + timedelta(days=6)
    last = today.replace(day=1) - timedelta(days=1)                  # monthly: last month
    return last.replace(day=1), last


def is_due(s: ReportSchedule, now_local: datetime) -> bool:
    today = now_local.date()
    if not s.is_active or s.last_run_on == today or now_local.time() < s.send_time:
        return False
    if s.frequency == "weekly":
        return today.weekday() == 0
    if s.frequency == "monthly":
        return today.day == 1
    return True


def scope_people(db: Session, scope: str, scope_id: int | None, scope_value: str | None) -> tuple[list[Employee], str]:
    """(active employees in the scope, a label for it)."""
    q = db.query(Employee).filter(Employee.is_active == True)  # noqa: E712
    label = "Everyone"
    if scope == "location":
        loc = db.get(Location, scope_id) if scope_id else None
        if loc is None:
            raise ValueError("Pick the site for the report")
        if loc.is_default:      # people with no site belong to the default one
            q = q.filter((Employee.location_id == loc.id) | (Employee.location_id.is_(None)))
        else:
            q = q.filter(Employee.location_id == loc.id)
        label = f"Site: {loc.name}"
    elif scope == "department":
        if not scope_value:
            raise ValueError("Pick the department for the report")
        q = q.filter(Employee.department == scope_value)
        label = f"Department: {scope_value}"
    elif scope == "agency":
        agency = db.get(Agency, scope_id) if scope_id else None
        if agency is None:
            raise ValueError("Pick the agency for the report")
        q = q.filter(Employee.agency_id == agency.id)
        label = f"Agency: {agency.name}"
    return q.order_by(Employee.name).all(), label


def _hm(dt):
    return dt.strftime("%H:%M") if dt else ""


def build(db: Session, people: list[Employee], start: date, end: date, label: str) -> bytes:
    if end < start or (end - start).days >= MAX_DAYS:
        raise ValueError(f"Pick a range of 1 to {MAX_DAYS} days")
    shifts = ShiftResolver(db).prefetch([e.id for e in people])
    flagged = {}
    if people:
        for p in (db.query(AttendancePunch)
                  .filter(AttendancePunch.employee_id.in_([e.id for e in people]), AttendancePunch.flagged == True)  # noqa: E712
                  .all()):
            flagged.setdefault((p.employee_id, p.punched_at.date()), []).append(p.flag_reason or "flagged")
    summary, daily = [], []
    for emp in people:
        counts = {"present": 0, "late": 0, "half_day": 0, "absent": 0}
        leave_days = minutes = ot = flags = 0
        for d, (st, log) in attendance_status.statuses_for_range(db, emp, start, end).items():
            policy = shifts.policy(emp.id, d)
            worked = worked_minutes_of(log) if log is not None else 0
            overtime = attendance_status.live_flags(log, policy)[2] if log is not None and log.login_time else 0
            day_flags = flagged.get((emp.id, d), [])
            if st.status in counts:
                counts[st.status] += 1
            if attendance_status.is_leave_status(st.status) or st.half_leave:
                leave_days += 0.5 if st.half_leave else 1
            minutes += worked
            ot += overtime
            flags += len(day_flags)
            daily.append([emp.name, d.isoformat(), d.strftime("%a"), st.status.replace("_", " "),
                          _hm(log.login_time) if log else "", _hm(log.logout_time) if log else "",
                          round(worked / 60, 2), round(overtime / 60, 2), "; ".join(day_flags)])
        summary.append([emp.name, emp.email, emp.department or "", counts["present"], counts["late"],
                        counts["half_day"], counts["absent"], leave_days, round(minutes / 60, 2),
                        round(ot / 60, 2), flags])
    exceptions = timeguard.find_exceptions(db, [e.id for e in people], start, end,
                                           location_service.now_in(location_service.FALLBACK_TIMEZONE).date(),
                                           "open") if people else []
    book = excel.Book()
    note = f"Timesheet {start:%d %b %Y} - {end:%d %b %Y} · {label} · made {datetime.now():%d %b %Y %H:%M}"
    book.sheet("Summary", ["Name", "Email", "Department", "Present", "Late", "Half days", "Absent", "Leave days",
                           "Hours worked", "Overtime hours", "Flagged punches"], summary, note=note)
    book.sheet("Daily", ["Name", "Date", "Day", "Status", "Check-in", "Check-out", "Hours", "Overtime",
                         "Flags"], daily)
    book.sheet("Exceptions", ["Severity", "Date", "Name", "Rule", "Detail", "Review"],
               [[e["severity"], e["date"], e["employee_name"], e["title"], e["detail"],
                 (e.get("review") or {}).get("status", "")] for e in exceptions])
    return book.bytes()


def filename_for(name: str, start: date, end: date) -> str:
    base = re.sub(r"[^A-Za-z0-9]+", "_", name).strip("_") or "timesheet"
    span = start.isoformat() if start == end else f"{start.isoformat()}_to_{end.isoformat()}"
    return f"{base}_{span}.xlsx"


def run(db: Session, *, name: str, start: date, end: date, scope: str = "all", scope_id: int | None = None,
        scope_value: str | None = None, recipients: list[str] | None = None, schedule: ReportSchedule | None = None,
        created_by: int | None = None) -> ReportRun:
    """Make the report, e-mail it if possible, and keep the run with its file."""
    from app.services.alert_service import _send_email   # alert_service imports a lot; keep it lazy

    people, label = scope_people(db, scope, scope_id, scope_value)
    content = build(db, people, start, end, label)
    filename = filename_for(name, start, end)
    recipients = [r.strip() for r in (recipients or []) if r and r.strip()]
    from app.services.report_builder import outside_recipients
    outside = outside_recipients(db, recipients)   # 2026-12-08 sweep: never mail the file outside the company
    recipients = [r for r in recipients if r not in outside]
    status, error = "not_emailed", None
    if not recipients:
        error = "No recipients" + (f" (not sent outside the company: {', '.join(outside)})" if outside else "")
    elif not central_settings.email_ready(db):
        error = "E-mail (SMTP) is not set up: download it from the Reports page"
    else:
        period = f"{start:%d %b %Y}" if start == end else f"{start:%d %b} - {end:%d %b %Y}"
        body = (f"<p>The {name} timesheet for <b>{period}</b> ({label}, {len(people)} people) is attached.</p>"
                f"<p style='color:#666'>Sent by the HRMS. Sheets: Summary, Daily, Exceptions.</p>")
        sent = [r for r in recipients if _send_email(r, f"Timesheet: {name} ({period})", body,
                                                     attachments=[(filename, content, excel.XLSX)])]
        if sent:
            status = "emailed"
            if len(sent) < len(recipients):
                error = f"Not delivered to: {', '.join(r for r in recipients if r not in sent)}"
            if outside:
                error = ((error + "; ") if error else "") + f"Not sent outside the company: {', '.join(outside)}"
        else:
            status, error = "failed", "The e-mail could not be sent (see the server log)"
    r = ReportRun(schedule_id=schedule.id if schedule else None, name=name, start=start, end=end, scope_label=label,
                  recipients=recipients, status=status, error=error, filename=filename, content=content,
                  size=len(content), created_by=created_by)
    db.add(r)
    if schedule is not None:
        schedule.last_run_on = location_service.now_in(location_service.FALLBACK_TIMEZONE).date()
    db.commit()
    db.refresh(r)
    return r


def run_due(db: Session) -> int:
    """Run every schedule that is due now (the scheduler calls this every 5 minutes)."""
    now_local = location_service.now_in(location_service.FALLBACK_TIMEZONE)
    n = 0
    for s in db.query(ReportSchedule).filter(ReportSchedule.is_active == True).all():  # noqa: E712
        if not is_due(s, now_local):
            continue
        start, end = period_for(s.frequency, now_local.date())
        try:
            run(db, name=s.name, start=start, end=end, scope=s.scope, scope_id=s.scope_id,
                scope_value=s.scope_value, recipients=s.recipients, schedule=s)
            n += 1
        except Exception as err:   # noqa: BLE001  one broken schedule must not stop the others
            db.rollback()
            s.last_run_on = now_local.date()
            db.commit()
            print(f"[REPORTS] {s.name} failed: {err}")
    return n


def month_range(year: int, month: int) -> tuple[date, date]:
    return date(year, month, 1), date(year, month, calendar.monthrange(year, month)[1])
