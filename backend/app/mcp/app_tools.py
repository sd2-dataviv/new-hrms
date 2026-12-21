from fastmcp import Context

from app.mcp.server import mcp
from app.mcp.policy import annotations_for
from app.mcp.hr_client import client
from app.mcp.helpers import _get_access_token, _ok, _error


@mcp.tool(annotations=annotations_for("search_app_pages"))
async def search_app_pages(query: str, ctx: Context, limit: int = 5):
    """Find where something is done in this HRMS: the page, its place in the menu and the steps of the task.
    Use this for "where is…", "which page…" and "how do I…" questions about the app itself, and before
    naming any page, menu or section. Never name a page that is not in the result. Only pages the
    signed-in person can open are returned.

    Args:
        query: What the person wants to do or find, in their own words (English or Hinglish).
        limit: How many pages to return (1 to 20, default 5).
    """
    try:
        data = await client.app_pages(_get_access_token(ctx), {"q": query, "limit": max(1, min(int(limit or 5), 20))})
        items = data.get("items") or []
        return _ok(items, message=f"{len(items)} page(s)" if items else "No page fits: do not name one")
    except Exception as exc:
        return _error(exc)
