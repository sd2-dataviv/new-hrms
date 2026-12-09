"""AI-2 (2026-11-24): cameras, the camera log, shifts, timesheets, corrections and TimeGuard as MCP tools.

Thin wrappers over the HRMS API with the caller's token: the same permissions as the pages.
"""
from datetime import datetime, timedelta, timezone

from fastmcp import Context

from app.mcp.helpers import _error, _get_access_token, _ok
from app.mcp.hr_client import client
from app.mcp.policy import annotations_for
from app.mcp.server import mcp

IST = timezone(timedelta(hours=5, minutes=30))


async def _call(ctx: Context, method: str, path: str, **kw):
    return await client._request(method, path, _get_access_token(ctx), **kw)


# ─────────────────────────────────────────────────────────────── who was seen where

@mcp.tool(annotations=annotations_for("get_camera_log"))
async def get_camera_log(ctx: Context, date: str | None = None, employee_id: int | None = None):
    """Who the cameras (and machines, kiosks, Punch page) saw on a day: per person how many times at each
    camera, first and last time, and where the check-in / check-out came from.

    Args:
        date: YYYY-MM-DD; default today.
        employee_id: only this person.
    """
    try:
        data = await _call(ctx, "GET", "/attendance/camera-log", params={"date": date, "employee_id": employee_id})
        return _ok(data, message=f"{data.get('people', 0)} people, {data.get('sightings', 0)} sightings")
    except Exception as exc:
        return _error(exc)


@mcp.tool(annotations=annotations_for("get_recent_punches"))
async def get_recent_punches(ctx: Context, minutes: int = 60):
    """Only the check-ins / check-outs of the last N minutes (who came in or left just now), newest first.
    Not for today's attendance, who is present / absent / late: use get_today_attendance, get_daily_punches
    or get_team_attendance.

    Args:
        minutes: how far back, default 60.
    """
    try:
        data = await _call(ctx, "GET", "/attendance/camera-log")
        since = (datetime.now(IST) - timedelta(minutes=max(1, minutes))).strftime("%H:%M:%S")
        rows = [{"name": r["name"], "time": s["time"], "punch": s["outcome"], "device": (s.get("device") or {}).get("name")}
                for r in data.get("rows", []) for s in r.get("sightings", [])
                if s.get("outcome") in ("check_in", "check_out") and s["time"] >= since]
        rows.sort(key=lambda x: x["time"], reverse=True)
        return _ok(rows, message=f"{len(rows)} check-in / check-out in the last {minutes} min")
    except Exception as exc:
        return _error(exc)


# ─────────────────────────────────────────────────────────────── shifts

@mcp.tool(annotations=annotations_for("list_shifts"))
async def list_shifts(ctx: Context):
    """The shifts (name, times, grace, weekly offs, default). HR only."""
    try:
        days = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
        slim = [{"id": s.get("id"), "name": s.get("name"), "time": f"{s.get('start')}-{s.get('end')}",
                 "grace_min": s.get("grace_minutes"), "off": [days[d] for d in s.get("weekly_offs") or [] if 0 <= d < 7],
                 "default": s.get("is_default"), "people": s.get("employee_count")}
                for s in (await _call(ctx, "GET", "/shifts") or []) if s.get("is_active", True)]
        slim.sort(key=lambda s: (not s["default"], -(s["people"] or 0)))
        more = len(slim) - 30
        return _ok(slim[:30], message=f"{len(slim)} shift(s)" + (f"; the {more} with fewest people not listed" if more > 0 else ""))
    except Exception as exc:
        return _error(exc)


@mcp.tool(annotations=annotations_for("get_shift_roster"))
async def get_shift_roster(ctx: Context, start: str | None = None, days: int = 7):
    """Who works which shift on each day (the roster). HR only.

    Args:
        start: first day YYYY-MM-DD; default this week's Monday.
        days: how many days, default 7.
    """
    try:
        return _ok(await _call(ctx, "GET", "/shifts/roster", params={"start": start, "days": days}))
    except Exception as exc:
        return _error(exc)


@mcp.tool(annotations=annotations_for("get_employee_shift"))
async def get_employee_shift(employee_id: int, ctx: Context, date: str | None = None):
    """One person's shift on a day (times, grace, lunch). Self, their manager or HR.

    Args:
        employee_id: the employee's id.
        date: YYYY-MM-DD; default today.
    """
    try:
        return _ok(await _call(ctx, "GET", f"/shifts/employee/{employee_id}", params={"date": date}))
    except Exception as exc:
        return _error(exc)


@mcp.tool(annotations=annotations_for("assign_shift"))
async def assign_shift(employee_ids: list[int], shift_id: int, start_date: str, ctx: Context, end_date: str | None = None):
    """Put people on a shift from a date (until end_date, or until changed). HR only.

    Args:
        employee_ids: the employees' ids.
        shift_id: the shift's id (list_shifts).
        start_date: YYYY-MM-DD.
        end_date: YYYY-MM-DD, optional.
    """
    try:
        body = {"employee_ids": employee_ids, "shift_id": shift_id, "start_date": start_date, "end_date": end_date}
        return _ok(await _call(ctx, "POST", "/shifts/assign", json=body), status_code=201)
    except Exception as exc:
        return _error(exc)


# ─────────────────────────────────────────────────────────────── timesheets, corrections, TimeGuard

@mcp.tool(annotations=annotations_for("get_timesheet_status"))
async def get_timesheet_status(year: int, month: int, ctx: Context):
    """A month's timesheets per person: present / late / absent days, overtime, pending corrections,
    open exceptions, signed off or not. Managers (their team) and HR."""
    try:
        return _ok(await _call(ctx, "GET", "/timesheets", params={"year": year, "month": month}))
    except Exception as exc:
        return _error(exc)


@mcp.tool(annotations=annotations_for("list_corrections"))
async def list_corrections(ctx: Context, scope: str = "mine", status: str = "pending"):
    """Attendance correction requests. scope "mine" (your own) or "team" (the ones you can decide);
    status pending / approved / rejected / cancelled / all."""
    try:
        return _ok(await _call(ctx, "GET", "/attendance/corrections", params={"scope": scope, "status": status}))
    except Exception as exc:
        return _error(exc)


@mcp.tool(annotations=annotations_for("request_correction"))
async def request_correction(date: str, reason: str, ctx: Context, login_time: str | None = None,
                             logout_time: str | None = None, lunch_time: str | None = None):
    """Ask your manager / HR to correct your own attendance for a day.

    Args:
        date: YYYY-MM-DD.
        reason: why the times are wrong (at least 5 characters).
        login_time, logout_time, lunch_time: HH:MM (24 h); give at least the login or the logout time;
            leave out what is right.
    """
    try:
        body = {"date": date, "reason": reason, "login_time": login_time, "logout_time": logout_time,
                "lunch_time": lunch_time}
        return _ok(await _call(ctx, "POST", "/attendance/corrections", json=body), status_code=201)
    except Exception as exc:
        return _error(exc)


@mcp.tool(annotations=annotations_for("approve_correction"))
async def approve_correction(correction_id: int, ctx: Context, note: str | None = None):
    """Approve a correction request (its times are applied). The person's manager or HR."""
    try:
        return _ok(await _call(ctx, "POST", f"/attendance/corrections/{correction_id}/approve", json={"note": note}))
    except Exception as exc:
        return _error(exc)


@mcp.tool(annotations=annotations_for("reject_correction"))
async def reject_correction(correction_id: int, ctx: Context, note: str | None = None):
    """Reject a correction request. The person's manager or HR."""
    try:
        return _ok(await _call(ctx, "POST", f"/attendance/corrections/{correction_id}/reject", json={"note": note}))
    except Exception as exc:
        return _error(exc)


@mcp.tool(annotations=annotations_for("get_timeguard_exceptions"))
async def get_timeguard_exceptions(ctx: Context, start: str | None = None, end: str | None = None,
                                   status: str = "open", employee_id: int | None = None):
    """Suspicious attendance (TimeGuard): outside the geofence, impossible travel, off-shift punches,
    overtime spikes, repeated lateness, missing check-outs, low face match. Managers and HR.

    Args:
        start, end: YYYY-MM-DD; default the last 7 days.
        status: open (not reviewed) or all.
    """
    try:
        return _ok(await _call(ctx, "GET", "/timeguard/exceptions",
                               params={"start": start, "end": end, "status": status, "employee_id": employee_id}))
    except Exception as exc:
        return _error(exc)


# ─────────────────────────────────────────────────────────────── devices

@mcp.tool(annotations=annotations_for("list_cameras_status"))
async def list_cameras_status(ctx: Context):
    """The cameras: name, site, entry / exit, connected or not (and why), punches today. HR only."""
    try:
        data = await _call(ctx, "GET", "/devices/cameras")
        slim = [{"id": c.get("id"), "name": c.get("name"), "site": c.get("location"), "direction": c.get("direction_label"),
                 "status": (c.get("status") or {}).get("label"), "why": (c.get("status") or {}).get("text"),
                 "today": c.get("today")} for c in (data or [])]
        return _ok(slim, message=f"{len(slim)} camera(s)")
    except Exception as exc:
        return _error(exc)


@mcp.tool(annotations=annotations_for("get_model_link_status"))
async def get_model_link_status(ctx: Context):
    """The live link to the face model(s): connected or reconnecting, since when, the last identification. HR only."""
    try:
        return _ok(await _call(ctx, "GET", "/face/link"))
    except Exception as exc:
        return _error(exc)
