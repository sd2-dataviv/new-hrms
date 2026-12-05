"""34 B: the headcount plan as an MCP tool for the HR assistant. Read-only; HR only (not in the employee /
manager sets). A thin wrapper over GET /manpower/current with the caller's token, so scoped HR applies."""
from fastmcp import Context

from app.mcp.helpers import _error, _get_access_token, _ok
from app.mcp.hr_client import client
from app.mcp.policy import annotations_for
from app.mcp.server import mcp

BY = ("line", "department", "site", "entity")


def _token(ctx: Context) -> str:
    return _get_access_token(ctx)


@mcp.tool(annotations=annotations_for("get_headcount_plan"))
async def get_headcount_plan(ctx: Context, entity_id: int | None = None, day: str | None = None,
                             by: str = "department"):
    """The approved headcount plan (manpower budget) in force and plan vs actual: planned heads, active heads,
    open requisitions, accepted offers, joiners, and the payroll cost against the budget with "budget used %".
    HR only.

    Args:
        entity_id: The company (legal entity); empty: yours / the default one.
        day: A day in the financial year (YYYY-MM-DD); empty: today.
        by: Group by "department" (default), "site", "line" (department x site x designation) or "entity".
    """
    if by not in BY:
        return _error(Exception(f"API error 422: by is one of {', '.join(BY)}"))
    try:
        data = await client.headcount_plan(_token(ctx), {"entity_id": entity_id, "day": day, "by": by})
        plan, va = (data or {}).get("plan"), (data or {}).get("vs_actual")
        if not plan:
            return _ok(data, message="No approved headcount plan for this company and year")
        t = va["total"]
        used = f", budget used {t['budget_used_pct']}%" if t.get("budget_used_pct") is not None else ""
        msg = (f"{plan['entity']} FY {plan['fy_label']} v{plan['version']} ({va['month']}): planned {t['planned']}, "
               f"active {t['active']}, open requisitions {t['open_requisitions']}, offers {t['accepted_offers']}{used}")
        return _ok(data, message=msg)
    except Exception as exc:
        return _error(exc)
