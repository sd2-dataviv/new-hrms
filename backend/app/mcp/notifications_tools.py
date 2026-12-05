from fastmcp import Context

from app.mcp.server import mcp
from app.mcp.policy import annotations_for
from app.mcp.hr_client import client
from app.mcp.helpers import _get_access_token, _ok, _error


@mcp.tool(annotations=annotations_for("get_my_notifications"))
async def get_my_notifications(ctx: Context):
    """The calling user's own notifications (newest first)."""
    try:
        return _ok(await client.get_my_notifications(_get_access_token(ctx)))
    except Exception as exc:
        return _error(exc)


@mcp.tool(annotations=annotations_for("get_unread_notification_count"))
async def get_unread_notification_count(ctx: Context):
    """Count of the calling user's unread notifications."""
    try:
        return _ok(await client.get_unread_count(_get_access_token(ctx)))
    except Exception as exc:
        return _error(exc)


@mcp.tool(annotations=annotations_for("mark_notification_read"))
async def mark_notification_read(notification_id: int, ctx: Context):
    """Mark one of the calling user's notifications as read.

    Args:
        notification_id: The notification's numeric id.
    """
    try:
        return _ok(await client.mark_notification_read(_get_access_token(ctx), notification_id),
                   message="Marked read")
    except Exception as exc:
        return _error(exc)


@mcp.tool(annotations=annotations_for("mark_all_notifications_read"))
async def mark_all_notifications_read(ctx: Context):
    """Mark all of the calling user's notifications as read."""
    try:
        return _ok(await client.mark_all_read(_get_access_token(ctx)), message="All marked read")
    except Exception as exc:
        return _error(exc)


@mcp.tool(annotations=annotations_for("send_notification"))
async def send_notification(
    title: str,
    ctx: Context,
    employee_id: int | None = None,
    department: str | None = None,
    message: str | None = None,
    category: str = "announcement",
    link: str | None = None,
):
    """Send a notification to one employee or broadcast. Requires the
    notification.send permission.

    Args:
        title: Notification title.
        employee_id: Target employee. Omit to broadcast.
        department: Scope a broadcast to one department.
        message: Body text.
        category: Category (default 'announcement').
        link: Optional in-app link.
    """
    payload = {k: v for k, v in {
        "title": title, "employee_id": employee_id, "department": department,
        "message": message, "category": category, "link": link,
    }.items() if v is not None}
    try:
        return _ok(await client.send_notification(_get_access_token(ctx), payload),
                   message="Notification sent", status_code=201)
    except Exception as exc:
        return _error(exc)
