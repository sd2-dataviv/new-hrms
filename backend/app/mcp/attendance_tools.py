from fastmcp import Context

from app.mcp.server import mcp
from app.mcp.policy import annotations_for
from app.mcp.hr_client import client
from app.mcp.helpers import _get_access_token, _ok, _error

_EMPLOYEE_HINT = "Invalid employee id. Use list_employees() to get valid ids."


@mcp.tool(annotations=annotations_for("get_today_attendance"))
async def get_today_attendance(ctx: Context):
    """Today's attendance rows. Admins see everyone; employees see only their
    own. Each row includes check-in/out, active/idle minutes and status."""
    try:
        data = await client.get_today_attendance(_get_access_token(ctx))
        return _ok(data, message=f"{len(data)} row(s) for today")
    except Exception as exc:
        return _error(exc)


@mcp.tool(annotations=annotations_for("get_daily_punches"))
async def get_daily_punches(ctx: Context, date: str | None = None):
    """Per-employee check-in / lunch / check-out for a day (IST). Admins see
    everyone; employees see only their own row.

    Args:
        date: Day as YYYY-MM-DD. Defaults to today.
    """
    try:
        data = await client.get_daily_punches(_get_access_token(ctx), date)
        return _ok(data)
    except Exception as exc:
        return _error(exc)


@mcp.tool(annotations=annotations_for("get_attendance_summary"))
async def get_attendance_summary(employee_id: int, ctx: Context):
    """All-time attendance summary for an employee: total days, active/idle
    minutes and productivity score. Self, manager (of that report), or admin.

    Args:
        employee_id: The employee's numeric id.
    """
    try:
        data = await client.get_attendance_summary(_get_access_token(ctx), employee_id)
        return _ok(data)
    except Exception as exc:
        return _error(exc, hint_on_404=_EMPLOYEE_HINT)


@mcp.tool(annotations=annotations_for("get_monthly_attendance_report"))
async def get_monthly_attendance_report(employee_id: int, month: int, year: int, ctx: Context):
    """Monthly attendance report: working days, present/absent, late count,
    half days, overtime hours, attendance %. Self, manager, or admin.

    Args:
        employee_id: The employee's numeric id.
        month: Month 1-12.
        year: Four-digit year, e.g. 2026.
    """
    try:
        data = await client.get_monthly_report(_get_access_token(ctx), employee_id, month, year)
        return _ok(data)
    except Exception as exc:
        return _error(exc, hint_on_404=_EMPLOYEE_HINT)


@mcp.tool(annotations=annotations_for("log_attendance"))
async def log_attendance(
    employee_id: int,
    date: str,
    ctx: Context,
    login_time: str | None = None,
    lunch_time: str | None = None,
    logout_time: str | None = None,
    active_minutes: int = 0,
    idle_minutes: int = 0,
    is_holiday: bool = False,
):
    """Create or update an attendance record for one employee on one day
    (upsert). Late/half-day/overtime flags are auto-derived. An employee may
    only log their own; admins may log for anyone.

    Args:
        employee_id: The employee's numeric id.
        date: Day as YYYY-MM-DD.
        login_time: Check-in as ISO datetime (e.g. 2026-07-27T09:30:00). Optional.
        lunch_time: Lunch as ISO datetime. Optional.
        logout_time: Check-out as ISO datetime. Optional.
        active_minutes: Active (working) minutes tracked.
        idle_minutes: Idle minutes tracked.
        is_holiday: Mark the day as a company holiday.
    """
    payload = {
        "employee_id": employee_id,
        "date": date,
        "login_time": login_time,
        "lunch_time": lunch_time,
        "logout_time": logout_time,
        "active_minutes": active_minutes,
        "idle_minutes": idle_minutes,
        "is_holiday": is_holiday,
    }
    try:
        data = await client.log_attendance(_get_access_token(ctx), payload)
        return _ok(data, message="Attendance logged")
    except Exception as exc:
        return _error(exc, hint_on_404=_EMPLOYEE_HINT)


@mcp.tool(annotations=annotations_for("get_overtime_summary"))
async def get_overtime_summary(year: int, month: int, ctx: Context, site: str | None = None,
                               department: str | None = None, by: str = "person", top: int = 10):
    """Overtime worked in a month, added up: who (or which site / department) did the most. HR only.

    Args:
        year: Four-digit year, e.g. 2026.
        month: Month 1-12.
        site: Only this site, e.g. "Pune Plant".
        department: Only this department, e.g. "Production".
        by: "person" (default), "site" or "department".
        top: How many rows, largest first (default 10).
    """
    import calendar
    from app.mcp.pay_tools import _call
    group = {"person": "employee_name", "site": "site", "department": "department"}.get(by, "employee_name")
    last = calendar.monthrange(int(year), int(month))[1]
    filters = [{"field": "date", "op": "between", "value": [f"{year}-{month:02d}-01", f"{year}-{month:02d}-{last}"]},
               {"field": "overtime_minutes", "op": "gt", "value": 0}]
    if site:
        filters.append({"field": "site", "op": "in", "value": [site]})
    if department:
        filters.append({"field": "department", "op": "in", "value": [department]})
    definition = {"dataset": "attendance", "filters": filters, "group_by": [{"field": group}],
                  "aggregates": [{"fn": "sum", "field": "overtime_hours"}, {"fn": "count"}],
                  "sort": [{"field": "sum__overtime_hours", "dir": "desc"}], "limit": max(1, min(int(top), 100))}
    try:
        data = await _call(ctx, "POST", "/report-builder/preview", json={"definition": definition})
        rows = [{by: r[0], "overtime_hours": round(float(r[1] or 0), 2), "days_with_overtime": r[2]}
                for r in data.get("rows", [])]
        return _ok(rows, message=f"{len(rows)} row(s), largest first" if rows else "No overtime in that month")
    except Exception as exc:
        return _error(exc)
