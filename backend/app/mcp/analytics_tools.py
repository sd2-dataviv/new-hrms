from fastmcp import Context

from app.mcp.server import mcp
from app.mcp.policy import annotations_for
from app.mcp.hr_client import client
from app.mcp.helpers import _get_access_token, _ok, _error


def _org_filters(department, designation, employment_type, manager_id, active_only):
    return {
        "department": department,
        "designation": designation,
        "employment_type": employment_type,
        "manager_id": manager_id,
        "active_only": active_only,
    }


# ── Org dashboard (admin / analytics.org.read) ───────────────────────────────

@mcp.tool(annotations=annotations_for("get_analytics_dashboard"))
async def get_analytics_dashboard(ctx: Context):
    """Org dashboard: total & active headcount, average productivity, department
    distribution (active employees), and top performers this month. Admin."""
    try:
        return _ok(await client.get_dashboard(_get_access_token(ctx)))
    except Exception as exc:
        return _error(exc)


@mcp.tool(annotations=annotations_for("get_productivity_report"))
async def get_productivity_report(ctx: Context, month: int | None = None, year: int | None = None):
    """Per-employee productivity report (active/idle hours, score). Admin.

    Args:
        month: Month 1-12. Defaults to current month.
        year: Four-digit year. Defaults to current year.
    """
    try:
        return _ok(await client.get_productivity(_get_access_token(ctx), month, year))
    except Exception as exc:
        return _error(exc)


@mcp.tool(annotations=annotations_for("get_anomalies"))
async def get_anomalies(ctx: Context):
    """Flag employees with unusually low activity / anomalous attendance. Admin."""
    try:
        return _ok(await client.get_anomalies(_get_access_token(ctx)))
    except Exception as exc:
        return _error(exc)


@mcp.tool(annotations=annotations_for("get_attrition_report"))
async def get_attrition_report(ctx: Context):
    """Attrition risk score (0-100) and risk band per employee. Admin."""
    try:
        return _ok(await client.get_attrition(_get_access_token(ctx)))
    except Exception as exc:
        return _error(exc)


# ── My analytics (any authenticated user, own data) ──────────────────────────

@mcp.tool(annotations=annotations_for("get_my_summary"))
async def get_my_summary(ctx: Context):
    """The calling user's own analytics summary (attendance, productivity,
    punctuality, leave utilisation)."""
    try:
        return _ok(await client.get_my(_get_access_token(ctx), "summary"))
    except Exception as exc:
        return _error(exc)


@mcp.tool(annotations=annotations_for("get_my_attendance"))
async def get_my_attendance(ctx: Context, month: int | None = None, year: int | None = None):
    """The calling user's own attendance analytics for a month.

    Args:
        month: Month 1-12. Defaults to current month.
        year: Four-digit year. Defaults to current year.
    """
    try:
        return _ok(await client.get_my(_get_access_token(ctx), "attendance",
                                        {"month": month, "year": year}))
    except Exception as exc:
        return _error(exc)


@mcp.tool(annotations=annotations_for("get_my_trend"))
async def get_my_trend(ctx: Context):
    """The calling user's own monthly trend series (attendance %, productivity,
    punctuality over recent months)."""
    try:
        return _ok(await client.get_my(_get_access_token(ctx), "trend"))
    except Exception as exc:
        return _error(exc)


@mcp.tool(annotations=annotations_for("get_my_leave"))
async def get_my_leave(ctx: Context):
    """The calling user's own leave utilisation (balances, used, remaining)."""
    try:
        return _ok(await client.get_my(_get_access_token(ctx), "leave"))
    except Exception as exc:
        return _error(exc)


@mcp.tool(annotations=annotations_for("get_my_activity"))
async def get_my_activity(ctx: Context):
    """The calling user's own recent activity breakdown."""
    try:
        return _ok(await client.get_my(_get_access_token(ctx), "activity"))
    except Exception as exc:
        return _error(exc)


# ── Org analytics with filters (admin / analytics.org.read) ──────────────────

@mcp.tool(annotations=annotations_for("get_org_headcount"))
async def get_org_headcount(
    ctx: Context,
    department: str | None = None,
    designation: str | None = None,
    employment_type: str | None = None,
    manager_id: int | None = None,
    active_only: bool = True,
):
    """Org headcount analytics, sliceable by filters (tenure bands, salary
    bands, distributions). Admin.

    Args:
        department: Filter to one department.
        designation: Filter to one designation.
        employment_type: full_time | part_time | contract | intern.
        manager_id: Only employees reporting to this manager.
        active_only: Exclude deactivated employees (default true).
    """
    params = _org_filters(department, designation, employment_type, manager_id, active_only)
    try:
        return _ok(await client.get_org(_get_access_token(ctx), "headcount", params))
    except Exception as exc:
        return _error(exc)


@mcp.tool(annotations=annotations_for("get_org_attendance"))
async def get_org_attendance(
    ctx: Context,
    month: int | None = None,
    year: int | None = None,
    department: str | None = None,
    designation: str | None = None,
    employment_type: str | None = None,
    manager_id: int | None = None,
    active_only: bool = True,
):
    """Org-wide attendance analytics for a month, sliceable by filters. Admin.

    Args:
        month: Month 1-12. Defaults to current month.
        year: Four-digit year. Defaults to current year.
        department, designation, employment_type, manager_id, active_only: filters.
    """
    params = _org_filters(department, designation, employment_type, manager_id, active_only)
    params.update({"month": month, "year": year})
    try:
        return _ok(await client.get_org(_get_access_token(ctx), "attendance", params))
    except Exception as exc:
        return _error(exc)


@mcp.tool(annotations=annotations_for("get_org_leave"))
async def get_org_leave(
    ctx: Context,
    year: int | None = None,
    department: str | None = None,
    designation: str | None = None,
    employment_type: str | None = None,
    manager_id: int | None = None,
    active_only: bool = True,
):
    """Org-wide leave analytics for a year, sliceable by filters. Admin.

    Args:
        year: Four-digit year. Defaults to current year.
        department, designation, employment_type, manager_id, active_only: filters.
    """
    params = _org_filters(department, designation, employment_type, manager_id, active_only)
    params["year"] = year
    try:
        return _ok(await client.get_org(_get_access_token(ctx), "leave", params))
    except Exception as exc:
        return _error(exc)


@mcp.tool(annotations=annotations_for("get_org_filters"))
async def get_org_filters(ctx: Context):
    """List the available filter values (departments, designations, employment
    types, managers) to use with the org analytics tools. Admin."""
    try:
        return _ok(await client.get_org(_get_access_token(ctx), "filters"))
    except Exception as exc:
        return _error(exc)
