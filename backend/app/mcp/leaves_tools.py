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
    event_date: str | None = None,
    reduced_reason: str | None = None,
    half_day: str | None = None,
):
    """Submit a leave request for the calling user. Working days are counted
    automatically; days beyond the remaining balance become LOP (loss of pay).

    Args:
        leave_type: A leave type code: 'casual', 'sick', 'earned', 'comp_off', 'wfh', or one of
            the company's own types such as maternity or bereavement (list_leave_types gives the codes
            this person can use and each type's rules).
        start_date: First day as YYYY-MM-DD (up to 31 days back, while that month is open).
        end_date: Last day as YYYY-MM-DD (>= start_date).
        reason: Optional reason for the leave.
        event_date: YYYY-MM-DD of the delivery, birth, adoption, death or marriage, when the type asks for it.
        reduced_reason: 'third_child', 'adoption' or 'commissioning' for a type with a shorter entitlement.
        half_day: 'first' or 'second' for half of one day (start_date = end_date); the other half can be
            asked for separately.
    """
    payload = {
        "leave_type": leave_type,
        "start_date": start_date,
        "end_date": end_date,
        "reason": reason,
        **({"event_date": event_date} if event_date else {}),
        **({"reduced_reason": reduced_reason} if reduced_reason else {}),
        **({"half_day": half_day} if half_day else {}),
    }
    try:
        data = await client.request_leave(_get_access_token(ctx), payload)
        return _ok(data, message="Leave request submitted", status_code=201)
    except Exception as exc:
        return _error(exc)


@mcp.tool(annotations=annotations_for("list_leave_types"))
async def list_leave_types(ctx: Context):
    """The leave types the calling user can ask for, with each one's rules: days (a year or at a time),
    working or calendar days, pay (full, half, unpaid, or steps such as 45 days full then 15 half), who it
    is for, the service needed, how often in service, and whether the request names an event date."""
    try:
        data = await client.list_leave_types(_get_access_token(ctx))
        return _ok(data, message=f"{len(data)} leave type(s)")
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
    """Leave balances (earned/casual/sick and the company's own yearly types — total,
    used, remaining, LOP) for an employee. Self or admin.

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
