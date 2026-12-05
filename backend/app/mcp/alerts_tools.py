from fastmcp import Context

from app.mcp.server import mcp
from app.mcp.policy import annotations_for
from app.mcp.hr_client import client
from app.mcp.helpers import _get_access_token, _ok, _error


@mcp.tool(annotations=annotations_for("preview_alerts"))
async def preview_alerts(ctx: Context):
    """Preview the HR alerts that would be sent (absentees, high attrition risk,
    payroll not computed, low productivity) without sending them. Admin."""
    try:
        return _ok(await client.preview_alerts(_get_access_token(ctx)))
    except Exception as exc:
        return _error(exc)


@mcp.tool(annotations=annotations_for("run_alerts"))
async def run_alerts(ctx: Context):
    """Trigger all HR alerts now (email if configured, else logged). Admin."""
    try:
        return _ok(await client.run_alerts(_get_access_token(ctx)), message="Alerts triggered")
    except Exception as exc:
        return _error(exc)
