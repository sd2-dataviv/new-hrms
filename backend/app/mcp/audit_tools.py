from fastmcp import Context

from app.mcp.server import mcp
from app.mcp.policy import annotations_for
from app.mcp.hr_client import client
from app.mcp.helpers import _get_access_token, _ok, _error


@mcp.tool(annotations=annotations_for("get_audit_logs"))
async def get_audit_logs(
    ctx: Context,
    action: str | None = None,
    status: str | None = None,
    employee_id: int | None = None,
    limit: int = 50,
    offset: int = 0,
):
    """Query the audit log. Requires the audit.read permission.

    Args:
        action: Exact action name to filter (e.g. login_failed, employee_deleted).
        status: 'success' or 'failure'.
        employee_id: Filter by the acting user.
        limit: Max rows (default 50).
        offset: Pagination offset.
    """
    params = {
        "action": action, "status": status, "employee_id": employee_id,
        "limit": limit, "offset": offset,
    }
    try:
        return _ok(await client.get_audit_logs(_get_access_token(ctx), params))
    except Exception as exc:
        return _error(exc)


@mcp.tool(annotations=annotations_for("get_security_events"))
async def get_security_events(ctx: Context, limit: int = 50, offset: int = 0):
    """List security-relevant audit events (failed logins, denials, etc.).
    Requires the audit.read permission.

    Args:
        limit: Max rows (default 50).
        offset: Pagination offset.
    """
    params = {"limit": limit, "offset": offset}
    try:
        return _ok(await client.get_security_events(_get_access_token(ctx), params))
    except Exception as exc:
        return _error(exc)
