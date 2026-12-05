from fastmcp import Context

from app.mcp.server import mcp
from app.mcp.policy import annotations_for
from app.mcp.hr_client import client
from app.mcp.helpers import _get_access_token, _ok, _error

_TASK_HINT = "Invalid task id. Use list_tasks() or get_my_tasks() to find one."


@mcp.tool(annotations=annotations_for("get_my_tasks"))
async def get_my_tasks(ctx: Context):
    """The calling user's own assigned tasks."""
    try:
        return _ok(await client.get_my_tasks(_get_access_token(ctx)))
    except Exception as exc:
        return _error(exc)


@mcp.tool(annotations=annotations_for("list_tasks"))
async def list_tasks(
    ctx: Context,
    employee_id: int | None = None,
    status: str | None = None,
    priority: str | None = None,
):
    """List tasks, optionally filtered. Admin/manager.

    Args:
        employee_id: Filter to one employee's tasks.
        status: Task status filter (e.g. pending, in_progress, completed).
        priority: Priority filter (low, medium, high).
    """
    params = {"employee_id": employee_id, "status": status, "priority": priority}
    try:
        return _ok(await client.list_tasks(_get_access_token(ctx), params))
    except Exception as exc:
        return _error(exc)


@mcp.tool(annotations=annotations_for("create_task"))
async def create_task(
    employee_id: int,
    title: str,
    ctx: Context,
    description: str | None = None,
    priority: str = "medium",
    due_date: str | None = None,
):
    """Assign a task to an employee. Manager/admin.

    Args:
        employee_id: Whom the task is for.
        title: Task title.
        description: Optional detail.
        priority: low | medium | high. Default 'medium'.
        due_date: YYYY-MM-DD. Optional.
    """
    payload = {
        "employee_id": employee_id, "title": title, "description": description,
        "priority": priority, "due_date": due_date,
    }
    try:
        return _ok(await client.create_task(_get_access_token(ctx), payload),
                   message=f"Task '{title}' created", status_code=201)
    except Exception as exc:
        return _error(exc)


@mcp.tool(annotations=annotations_for("update_task"))
async def update_task(
    task_id: int,
    ctx: Context,
    title: str | None = None,
    description: str | None = None,
    priority: str | None = None,
    due_date: str | None = None,
    status: str | None = None,
):
    """Edit a task. Manager/admin. Only the fields you pass are changed.

    Args:
        task_id: The task's numeric id.
    """
    payload = {k: v for k, v in {
        "title": title, "description": description, "priority": priority,
        "due_date": due_date, "status": status,
    }.items() if v is not None}
    try:
        return _ok(await client.update_task(_get_access_token(ctx), task_id, payload),
                   message="Task updated")
    except Exception as exc:
        return _error(exc, hint_on_404=_TASK_HINT)


@mcp.tool(annotations=annotations_for("update_task_status"))
async def update_task_status(task_id: int, status: str, ctx: Context):
    """Update just a task's status (e.g. mark it in_progress or completed).

    Args:
        task_id: The task's numeric id.
        status: New status (pending | in_progress | completed).
    """
    try:
        return _ok(await client.update_task_status(_get_access_token(ctx), task_id, status),
                   message="Task status updated")
    except Exception as exc:
        return _error(exc, hint_on_404=_TASK_HINT)


@mcp.tool(annotations=annotations_for("delete_task"))
async def delete_task(task_id: int, ctx: Context):
    """Delete a task. Manager/admin.

    Args:
        task_id: The task's numeric id.
    """
    try:
        await client.delete_task(_get_access_token(ctx), task_id)
        return _ok(None, message=f"Task {task_id} deleted")
    except Exception as exc:
        return _error(exc, hint_on_404=_TASK_HINT)
