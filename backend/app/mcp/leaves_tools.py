from fastmcp import Context

from app.mcp.server import mcp
from app.mcp.policy import annotations_for
from app.mcp.hr_client import client
from app.mcp.helpers import _get_access_token, _ok, _error

_LEAVE_HINT = "Invalid leave request id. Use get_pending_leaves() to see open requests."


@mcp.tool(annotations=annotations_for("request_leave"))
async def request_leave(
    leave_type: str,
    start_date: str,
    end_date: str,
    ctx: Context,
    reason: str | None = None,
):
    """Submit a leave request for the calling user. Working days are counted
    automatically; days beyond the remaining balance become LOP (loss of pay).

    Args:
        leave_type: One of 'sick', 'casual', 'earned'.
        start_date: First day as YYYY-MM-DD (up to 31 days back, while that month is open).
        end_date: Last day as YYYY-MM-DD (>= start_date).
        reason: Optional reason for the leave.
    """
    payload = {
        "leave_type": leave_type,
        "start_date": start_date,
        "end_date": end_date,
        "reason": reason,
    }
    try:
        data = await client.request_leave(_get_access_token(ctx), payload)
        return _ok(data, message="Leave request submitted", status_code=201)
    except Exception as exc:
        return _error(exc)


@mcp.tool(annotations=annotations_for("approve_leave"))
async def approve_leave(leave_id: int, ctx: Context):
    """Approve a pending leave request. Admin, or the requester's manager only.

    Args:
        leave_id: The leave request's numeric id.
    """
    try:
        data = await client.approve_leave(_get_access_token(ctx), leave_id)
        return _ok(data, message="Leave approved")
    except Exception as exc:
        return _error(exc, hint_on_404=_LEAVE_HINT)


@mcp.tool(annotations=annotations_for("reject_leave"))
async def reject_leave(leave_id: int, ctx: Context):
    """Reject a pending leave request. Admin, or the requester's manager only.

    Args:
        leave_id: The leave request's numeric id.
    """
    try:
        data = await client.reject_leave(_get_access_token(ctx), leave_id)
        return _ok(data, message="Leave rejected")
    except Exception as exc:
        return _error(exc, hint_on_404=_LEAVE_HINT)


@mcp.tool(annotations=annotations_for("get_leave_balance"))
async def get_leave_balance(employee_id: int, ctx: Context):
    """Leave balances (earned/casual/sick — total, used, remaining, LOP) for an
    employee. Self or admin.

    Args:
        employee_id: The employee's numeric id.
    """
    try:
        data = await client.get_leave_balance(_get_access_token(ctx), employee_id)
        return _ok(data)
    except Exception as exc:
        return _error(exc)


@mcp.tool(annotations=annotations_for("get_leave_history"))
async def get_leave_history(employee_id: int, ctx: Context):
    """Full leave request history for an employee. Self, manager, or admin.

    Args:
        employee_id: The employee's numeric id.
    """
    try:
        data = await client.get_leave_history(_get_access_token(ctx), employee_id)
        return _ok(data)
    except Exception as exc:
        return _error(exc)


@mcp.tool(annotations=annotations_for("get_pending_leaves"))
async def get_pending_leaves(ctx: Context):
    """List all pending leave requests awaiting approval. Admins see all;
    managers see their direct reports'."""
    try:
        data = await client.get_pending_leaves(_get_access_token(ctx))
        return _ok(data, message=f"{len(data)} pending request(s)")
    except Exception as exc:
        return _error(exc)
