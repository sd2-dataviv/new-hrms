from fastmcp import Context

from app.mcp.server import mcp
from app.mcp.policy import annotations_for
from app.mcp.hr_client import client
from app.mcp.helpers import _get_access_token, _ok, _error

_POLICY_HINT = "Invalid policy id. Use search_hr_policies() to list policies."
_CATEGORIES = "leave | salary | conduct | benefits | general"


@mcp.tool(annotations=annotations_for("search_hr_policies"))
async def search_hr_policies(
    ctx: Context,
    search: str | None = None,
    category: str | None = None,
    active_only: bool = True,
):
    """Search company HR policies. Use this for any question about company rules
    (leave, salary structure, notice period, conduct, benefits, etc.) — never
    answer policy questions from memory.

    Args:
        search: Keyword(s) to match in policy name/description.
        category: Filter by category (leave | salary | conduct | benefits | general).
        active_only: Only return active policies (default true).
    """
    params = {"search": search, "category": category, "active_only": active_only}
    try:
        data = await client.list_policies(_get_access_token(ctx), params)
        return _ok(data, message=f"{len(data)} polic(ies)")
    except Exception as exc:
        return _error(exc)


@mcp.tool(annotations=annotations_for("create_hr_policy"))
async def create_hr_policy(
    policy_name: str,
    category: str,
    description: str,
    ctx: Context,
    effective_date: str | None = None,
    is_active: bool = True,
):
    """Create a company HR policy. Admin only.

    Args:
        policy_name: Short policy title.
        category: One of leave | salary | conduct | benefits | general.
        description: Full policy text.
        effective_date: Optional date the policy takes effect (YYYY-MM-DD).
        is_active: Whether the policy is active/visible. Default true.
    """
    payload = {
        "policy_name": policy_name,
        "category": category,
        "description": description,
        "effective_date": effective_date,
        "is_active": is_active,
    }
    try:
        data = await client.create_policy(_get_access_token(ctx), payload)
        return _ok(data, message=f"Policy '{policy_name}' created", status_code=201)
    except Exception as exc:
        return _error(exc)


@mcp.tool(annotations=annotations_for("update_hr_policy"))
async def update_hr_policy(
    policy_id: int,
    ctx: Context,
    policy_name: str | None = None,
    category: str | None = None,
    description: str | None = None,
    effective_date: str | None = None,
    is_active: bool | None = None,
):
    """Update an HR policy. Admin only. Only the fields you pass are changed.

    Args:
        policy_id: The policy's numeric id.
        category: If set, one of leave | salary | conduct | benefits | general.
    """
    payload = {
        k: v for k, v in {
            "policy_name": policy_name,
            "category": category,
            "description": description,
            "effective_date": effective_date,
            "is_active": is_active,
        }.items() if v is not None
    }
    try:
        data = await client.update_policy(_get_access_token(ctx), policy_id, payload)
        return _ok(data, message="Policy updated")
    except Exception as exc:
        return _error(exc, hint_on_404=_POLICY_HINT)


@mcp.tool(annotations=annotations_for("delete_hr_policy"))
async def delete_hr_policy(policy_id: int, ctx: Context):
    """Delete an HR policy. Admin only.

    Args:
        policy_id: The policy's numeric id.
    """
    try:
        await client.delete_policy(_get_access_token(ctx), policy_id)
        return _ok(None, message=f"Policy {policy_id} deleted")
    except Exception as exc:
        return _error(exc, hint_on_404=_POLICY_HINT)
