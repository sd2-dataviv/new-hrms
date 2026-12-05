from fastmcp import Context

from app.mcp.server import mcp
from app.mcp.policy import annotations_for
from app.mcp.hr_client import client
from app.mcp.helpers import _get_access_token, _ok, _error

_DEPT_HINT = "Invalid department id. Use list_departments() to find one."


@mcp.tool(annotations=annotations_for("list_departments"))
async def list_departments(ctx: Context):
    """List all departments with headcount."""
    try:
        return _ok(await client.list_departments(_get_access_token(ctx)))
    except Exception as exc:
        return _error(exc)


@mcp.tool(annotations=annotations_for("get_department_tree"))
async def get_department_tree(ctx: Context):
    """Department hierarchy as a tree (parent/child)."""
    try:
        return _ok(await client.department_tree(_get_access_token(ctx)))
    except Exception as exc:
        return _error(exc)


@mcp.tool(annotations=annotations_for("get_department_members"))
async def get_department_members(department_id: int, ctx: Context):
    """List employees in a department.

    Args:
        department_id: The department's numeric id.
    """
    try:
        return _ok(await client.department_members(_get_access_token(ctx), department_id))
    except Exception as exc:
        return _error(exc, hint_on_404=_DEPT_HINT)


@mcp.tool(annotations=annotations_for("create_department"))
async def create_department(
    name: str,
    ctx: Context,
    code: str | None = None,
    description: str | None = None,
    head_id: int | None = None,
    parent_id: int | None = None,
):
    """Create a department. Admin.

    Args:
        name: Department name.
        code: Optional short code.
        description: Optional description.
        head_id: Optional employee id of the department head.
        parent_id: Optional parent department id (for a sub-department).
    """
    payload = {k: v for k, v in {
        "name": name, "code": code, "description": description,
        "head_id": head_id, "parent_id": parent_id,
    }.items() if v is not None}
    try:
        return _ok(await client.create_department(_get_access_token(ctx), payload),
                   message=f"Department '{name}' created", status_code=201)
    except Exception as exc:
        return _error(exc)


@mcp.tool(annotations=annotations_for("update_department"))
async def update_department(
    department_id: int,
    ctx: Context,
    name: str | None = None,
    code: str | None = None,
    description: str | None = None,
    head_id: int | None = None,
    parent_id: int | None = None,
    is_active: bool | None = None,
):
    """Update a department. Admin. Only the fields you pass are changed.

    Args:
        department_id: The department's numeric id.
    """
    payload = {k: v for k, v in {
        "name": name, "code": code, "description": description,
        "head_id": head_id, "parent_id": parent_id, "is_active": is_active,
    }.items() if v is not None}
    try:
        return _ok(await client.update_department(_get_access_token(ctx), department_id, payload),
                   message="Department updated")
    except Exception as exc:
        return _error(exc, hint_on_404=_DEPT_HINT)


@mcp.tool(annotations=annotations_for("delete_department"))
async def delete_department(department_id: int, ctx: Context):
    """Delete a department. Admin.

    Args:
        department_id: The department's numeric id.
    """
    try:
        await client.delete_department(_get_access_token(ctx), department_id)
        return _ok(None, message=f"Department {department_id} deleted")
    except Exception as exc:
        return _error(exc, hint_on_404=_DEPT_HINT)


@mcp.tool(annotations=annotations_for("create_team"))
async def create_team(
    name: str,
    department_id: int,
    ctx: Context,
    description: str | None = None,
    lead_id: int | None = None,
):
    """Create a team within a department. Admin.

    Args:
        name: Team name.
        department_id: Parent department id.
        description: Optional description.
        lead_id: Optional employee id of the team lead.
    """
    payload = {k: v for k, v in {
        "name": name, "department_id": department_id,
        "description": description, "lead_id": lead_id,
    }.items() if v is not None}
    try:
        return _ok(await client.create_team(_get_access_token(ctx), payload),
                   message=f"Team '{name}' created", status_code=201)
    except Exception as exc:
        return _error(exc)


@mcp.tool(annotations=annotations_for("assign_employee_to_department"))
async def assign_employee_to_department(
    employee_id: int,
    ctx: Context,
    department_id: int | None = None,
    team_id: int | None = None,
):
    """Assign an employee to a department and/or team. Admin.

    Args:
        employee_id: The employee's numeric id.
        department_id: Target department id.
        team_id: Target team id.
    """
    payload = {k: v for k, v in {
        "department_id": department_id, "team_id": team_id,
    }.items() if v is not None}
    try:
        return _ok(await client.assign_employee(_get_access_token(ctx), employee_id, payload),
                   message="Employee assigned")
    except Exception as exc:
        return _error(exc)
