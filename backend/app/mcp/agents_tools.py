"""47 B: the AI agents' reports and Agent Inbox, read only (approving is done on the Agent Inbox page)."""
from fastmcp import Context

from app.mcp.server import mcp
from app.mcp.policy import annotations_for
from app.mcp.hr_client import client
from app.mcp.helpers import _get_access_token, _ok, _error


@mcp.tool(annotations=annotations_for("get_agent_reports"))
async def get_agent_reports(ctx: Context, limit: int = 10):
    """What the AI agents did lately: which agent ran, when, how it ended and how many items it left. Admin."""
    try:
        return _ok(await client.get_agent_reports(_get_access_token(ctx), limit=max(1, min(int(limit), 50))))
    except Exception as exc:
        return _error(exc)


@mcp.tool(annotations=annotations_for("list_agent_items"))
async def list_agent_items(ctx: Context, state: str = "open"):
    """The Agent Inbox: suggestions and approvals the AI agents left for HR. state = open (default) or all. Admin."""
    try:
        return _ok(await client.list_agent_items(_get_access_token(ctx), state="all" if state == "all" else "open"))
    except Exception as exc:
        return _error(exc)
