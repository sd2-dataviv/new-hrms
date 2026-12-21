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


# A payslip as the model needs it: the amounts that are not zero, and the named lines
_SLIP = ("month", "year", "label", "currency", "paid_days", "days_in_month", "lop_days", "late_days", "basic_salary",
         "hra", "allowances_total", "overtime_hours", "overtime_pay", "production_pay", "bonus", "arrears",
         "reimbursement", "gross_salary", "employee_pf", "esi", "professional_tax", "lwf_employee", "tds",
         "social_employee", "loan_recovery", "leave_deduction", "late_deduction", "deductions", "net_salary",
         "payment_status", "pay_date")
_SLIP_LINES = ("earning_items", "allowance_items", "deduction_items", "input_items")


def _slip(record: dict) -> dict:
    out = {k: record[k] for k in _SLIP if record.get(k) not in (None, 0, "", [])}
    for k in _SLIP_LINES:
        lines = [{"label": i.get("label") or i.get("kind") or i.get("code"), "amount": i.get("amount")}
                 for i in record.get(k) or [] if isinstance(i, dict) and i.get("amount")]
        if lines:
            out[k] = lines
    return out


@mcp.tool(annotations=annotations_for("get_my_payslips"))
async def get_my_payslips(ctx: Context, months: int = 3):
    """The signed-in person's own last payslips (finalised months), newest first, each with its breakdown:
    basic, HRA, overtime, allowances, PF, ESI, professional tax, TDS, loss of pay, other deductions and net
    pay. Use it for "why is my pay lower this month", "explain my payslip", "what was cut from my salary":
    compare two months line by line and name each difference with its amount.

    Args:
        months: How many of the last payslips (1 to 12, default 3).
    """
    try:
        data = await client.my_payslips(_get_access_token(ctx), {"months": max(1, min(int(months or 3), 12))})
        slips = [_slip(r) for r in data]
        return _ok(slips, message=f"{len(slips)} payslip(s)" if slips else "No finalised payslip yet")
    except Exception as exc:
        return _error(exc)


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
