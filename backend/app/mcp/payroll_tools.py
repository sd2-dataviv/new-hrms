from fastmcp import Context

from app.mcp.server import mcp
from app.mcp.policy import annotations_for
from app.mcp.hr_client import client
from app.mcp.helpers import _get_access_token, _ok, _error

_EMPLOYEE_HINT = "Invalid employee id. Use list_employees() to get valid ids."


@mcp.tool(annotations=annotations_for("compute_payroll"))
async def compute_payroll(
    employee_id: int,
    month: int,
    year: int,
    ctx: Context,
    bonus: float = 0.0,
    deductions: float = 0.0,
):
    """Compute and save payroll for an employee for a month. Admin only.
    Salary is prorated by tracked active hours; HRA, overtime, PF, ESI, TDS and
    LOP are applied automatically per Indian statutory rules.

    Args:
        employee_id: The employee's numeric id.
        month: Month 1-12.
        year: Four-digit year, e.g. 2026.
        bonus: Extra one-time bonus in rupees. Default 0.
        deductions: Extra manual deductions in rupees. Default 0.
    """
    payload = {"bonus": bonus, "deductions": deductions}
    try:
        data = await client.compute_payroll(_get_access_token(ctx), employee_id, month, year, payload)
        return _ok(data, message=f"Payroll computed for {month}/{year}")
    except Exception as exc:
        return _error(exc, hint_on_404=_EMPLOYEE_HINT)


@mcp.tool(annotations=annotations_for("get_payroll_history"))
async def get_payroll_history(employee_id: int, ctx: Context):
    """List all saved payroll records for an employee. Self or admin.

    Args:
        employee_id: The employee's numeric id.
    """
    try:
        data = await client.get_employee_payroll(_get_access_token(ctx), employee_id)
        return _ok(data, message=f"{len(data)} payroll record(s)")
    except Exception as exc:
        return _error(exc, hint_on_404=_EMPLOYEE_HINT)


@mcp.tool(annotations=annotations_for("get_payroll_record"))
async def get_payroll_record(record_id: int, ctx: Context):
    """Get one payroll record with the full salary breakdown (basic, HRA,
    overtime, PF, ESI, TDS, LOP, net). Self or admin.

    Args:
        record_id: The payroll record's numeric id (from get_payroll_history).
    """
    try:
        data = await client.get_payroll_record(_get_access_token(ctx), record_id)
        return _ok(data)
    except Exception as exc:
        return _error(exc, hint_on_404="Invalid payroll record id. Use get_payroll_history() to find one.")
