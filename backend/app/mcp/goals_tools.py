from fastmcp import Context

from app.mcp.server import mcp
from app.mcp.policy import annotations_for
from app.mcp.hr_client import client
from app.mcp.helpers import _get_access_token, _ok, _error

_GOAL_HINT = "Invalid goal id. Use list_goals() or get_my_goals() to find one."


@mcp.tool(annotations=annotations_for("get_my_goals"))
async def get_my_goals(ctx: Context):
    """The calling user's own goals/KPIs with progress."""
    try:
        return _ok(await client.get_my_goals(_get_access_token(ctx)))
    except Exception as exc:
        return _error(exc)


@mcp.tool(annotations=annotations_for("get_team_goals"))
async def get_team_goals(ctx: Context):
    """Goals for the calling manager's direct reports. Manager/admin."""
    try:
        return _ok(await client.get_team_goals(_get_access_token(ctx)))
    except Exception as exc:
        return _error(exc)


@mcp.tool(annotations=annotations_for("list_goals"))
async def list_goals(
    ctx: Context,
    employee_id: int | None = None,
    category: str | None = None,
    status: str | None = None,
):
    """List goals, optionally filtered. Admin.

    Args:
        employee_id: Filter to one employee's goals.
        category: Goal category (e.g. performance).
        status: Goal status filter.
    """
    params = {"employee_id": employee_id, "category": category, "status": status}
    try:
        return _ok(await client.list_goals(_get_access_token(ctx), params))
    except Exception as exc:
        return _error(exc)


@mcp.tool(annotations=annotations_for("create_goal"))
async def create_goal(
    employee_id: int,
    title: str,
    ctx: Context,
    description: str | None = None,
    category: str = "performance",
    target_value: float = 100.0,
    unit: str | None = None,
    weight: float = 1.0,
    start_date: str | None = None,
    due_date: str | None = None,
):
    """Assign a goal/KPI to an employee. Manager/admin.

    Args:
        employee_id: Whom the goal is for.
        title: Goal title.
        description: Optional detail.
        category: Goal category. Default 'performance'.
        target_value: Numeric target. Default 100.
        unit: Optional unit (e.g. '%', 'deals').
        weight: Importance weight 0<w<=10. Default 1.
        start_date: YYYY-MM-DD. Optional.
        due_date: YYYY-MM-DD. Optional.
    """
    payload = {
        "employee_id": employee_id, "title": title, "description": description,
        "category": category, "target_value": target_value, "unit": unit,
        "weight": weight, "start_date": start_date, "due_date": due_date,
    }
    try:
        return _ok(await client.create_goal(_get_access_token(ctx), payload),
                   message=f"Goal '{title}' created", status_code=201)
    except Exception as exc:
        return _error(exc)


@mcp.tool(annotations=annotations_for("update_goal"))
async def update_goal(
    goal_id: int,
    ctx: Context,
    title: str | None = None,
    description: str | None = None,
    target_value: float | None = None,
    weight: float | None = None,
    due_date: str | None = None,
    status: str | None = None,
):
    """Edit a goal. Manager/admin. Only the fields you pass are changed.

    Args:
        goal_id: The goal's numeric id.
    """
    payload = {k: v for k, v in {
        "title": title, "description": description, "target_value": target_value,
        "weight": weight, "due_date": due_date, "status": status,
    }.items() if v is not None}
    try:
        return _ok(await client.update_goal(_get_access_token(ctx), goal_id, payload),
                   message="Goal updated")
    except Exception as exc:
        return _error(exc, hint_on_404=_GOAL_HINT)


@mcp.tool(annotations=annotations_for("update_goal_progress"))
async def update_goal_progress(goal_id: int, current_value: float, ctx: Context):
    """Record progress on a goal by setting its current value.

    Args:
        goal_id: The goal's numeric id.
        current_value: The new current value (>= 0).
    """
    try:
        return _ok(await client.update_goal_progress(_get_access_token(ctx), goal_id, current_value),
                   message="Progress updated")
    except Exception as exc:
        return _error(exc, hint_on_404=_GOAL_HINT)
