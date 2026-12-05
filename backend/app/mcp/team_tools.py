from fastmcp import Context

from app.mcp.server import mcp
from app.mcp.policy import annotations_for
from app.mcp.hr_client import client
from app.mcp.helpers import _get_access_token, _ok, _error


@mcp.tool(annotations=annotations_for("get_team_members"))
async def get_team_members(ctx: Context):
    """List the calling manager's direct reports. Manager/admin."""
    try:
        return _ok(await client.get_team(_get_access_token(ctx), "members"))
    except Exception as exc:
        return _error(exc)


@mcp.tool(annotations=annotations_for("get_team_summary"))
async def get_team_summary(ctx: Context):
    """Summary stats for the calling manager's team. Manager/admin."""
    try:
        return _ok(await client.get_team(_get_access_token(ctx), "summary"))
    except Exception as exc:
        return _error(exc)


@mcp.tool(annotations=annotations_for("get_team_attendance"))
async def get_team_attendance(ctx: Context, month: int | None = None, year: int | None = None):
    """Attendance for the calling manager's team for a month. Manager/admin.

    Args:
        month: Month 1-12. Defaults to current month.
        year: Four-digit year. Defaults to current year.
    """
    try:
        return _ok(await client.get_team(_get_access_token(ctx), "attendance",
                                         {"month": month, "year": year}))
    except Exception as exc:
        return _error(exc)


@mcp.tool(annotations=annotations_for("get_team_tasks"))
async def get_team_tasks(ctx: Context):
    """Tasks across the calling manager's team. Manager/admin."""
    try:
        return _ok(await client.get_team(_get_access_token(ctx), "tasks"))
    except Exception as exc:
        return _error(exc)


@mcp.tool(annotations=annotations_for("get_team_pending_leaves"))
async def get_team_pending_leaves(ctx: Context):
    """Pending leave requests from the calling manager's team. Manager/admin."""
    try:
        return _ok(await client.get_team(_get_access_token(ctx), "leaves/pending"))
    except Exception as exc:
        return _error(exc)


@mcp.tool(annotations=annotations_for("get_team_member_detail"))
async def get_team_member_detail(employee_id: int, ctx: Context):
    """Detailed view of one team member (attendance, tasks, goals, leave).
    Manager (of that report) or admin.

    Args:
        employee_id: The team member's numeric id.
    """
    try:
        return _ok(await client.get_team_member(_get_access_token(ctx), employee_id))
    except Exception as exc:
        return _error(exc, hint_on_404="Not your report, or invalid employee id.")
