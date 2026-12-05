"""2026-11-28: the §26 / §28 pay features as MCP tools: salary structures and the CTC calculator, payroll runs,
holds, off-cycle, payouts, statutory dues, tax and Form 16, salary advances, expense claims, benefits, the
helpdesk, contractor bills, job changes and pay revisions, salary benchmarks and exits.

Thin wrappers over the HRMS API with the caller's token: the same permissions as the pages (pay figures for
pay HR only, a person's own for themselves).
"""
from fastmcp import Context

from app.mcp.helpers import _error, _get_access_token, _ok
from app.mcp.hr_client import client
from app.mcp.policy import annotations_for
from app.mcp.server import mcp


NO_MARKET = "No market data (upload and map a survey under Salary benchmarks first)"


async def _call(ctx: Context, method: str, path: str, **kw):
    return await client._request(method, path, _get_access_token(ctx), **kw)


def _n(data) -> str:
    return f"{len(data)} item(s)" if isinstance(data, list) else "Success"


async def _get(ctx: Context, path: str, params: dict | None = None, hint: str | None = None):
    try:
        data = await _call(ctx, "GET", path, params=params or None)
        return _ok(data, message=_n(data))
    except Exception as exc:
        return _error(exc, hint_on_404=hint)


# ─────────────────────────────────────────────────────────────── salary structures and the CTC

@mcp.tool(annotations=annotations_for("get_my_salary_structure"))
async def get_my_salary_structure(ctx: Context):
    """My own salary structure and CTC breakup this month: basic, HRA, allowances, PF, ESI, gratuity, the
    yearly CTC and the take-home."""
    return await _get(ctx, "/salary/me")


@mcp.tool(annotations=annotations_for("get_employee_salary_structure"))
async def get_employee_salary_structure(employee_id: int, ctx: Context):
    """One employee's salary structure, CTC breakup and its history. Pay HR only.

    Args:
        employee_id: The employee's numeric id (from list_employees).
    """
    return await _get(ctx, f"/salary/employees/{employee_id}", hint="Invalid employee id. Use list_employees().")


@mcp.tool(annotations=annotations_for("list_salary_structures"))
async def list_salary_structures(ctx: Context):
    """The company's salary structure templates (Staff, Workers, ...) with their components. Pay HR only."""
    return await _get(ctx, "/salary/structures")


@mcp.tool(annotations=annotations_for("preview_ctc_breakup"))
async def preview_ctc_breakup(structure_id: int, ctx: Context, ctc_annual: float | None = None,
                              gross: float | None = None, state: str | None = None, regime: str | None = None):
    """The CTC calculator: the monthly breakup, employer costs and take-home for a yearly CTC or a monthly
    gross on a salary structure. Nothing is saved. Pay HR only.

    Args:
        structure_id: The structure (from list_salary_structures).
        ctc_annual: The yearly CTC in rupees (give this or gross).
        gross: The monthly gross in rupees.
        state: The state for PT / LWF, e.g. "Maharashtra".
        regime: "new" or "old" tax regime for the TDS estimate.
    """
    body = {"structure_id": structure_id, "ctc_annual": ctc_annual, "gross": gross, "state": state, "regime": regime}
    try:
        data = await _call(ctx, "POST", "/salary/calculator", json={k: v for k, v in body.items() if v is not None})
        return _ok(data)
    except Exception as exc:
        return _error(exc)


# ─────────────────────────────────────────────────────────────── payroll runs, holds, off-cycle, payouts

@mcp.tool(annotations=annotations_for("list_payroll_runs"))
async def list_payroll_runs(ctx: Context):
    """The payroll runs (month, status: running / done / failed, how many people, totals). Pay HR only."""
    return await _get(ctx, "/payroll/runs")


@mcp.tool(annotations=annotations_for("list_salary_holds"))
async def list_salary_holds(ctx: Context, active: bool = True):
    """Salaries on hold (skipped from the bank file) with the reason, or released ones. Pay HR only.

    Args:
        active: True for holds still on (default), False for released ones too.
    """
    return await _get(ctx, "/payroll/holds", {"active": active})


@mcp.tool(annotations=annotations_for("list_offcycle_runs"))
async def list_offcycle_runs(ctx: Context, year: int | None = None):
    """Off-cycle payroll runs (bonus, arrears, a correction, a full and final paid outside the month). Pay HR.

    Args:
        year: Only this year.
    """
    return await _get(ctx, "/payroll/off-cycle", {"year": year})


@mcp.tool(annotations=annotations_for("list_payout_batches"))
async def list_payout_batches(ctx: Context, status: str | None = None):
    """Salary / reimbursement payout batches to the bank (RazorpayX or a bank file): status, total, how many
    paid or failed. Pay HR only.

    Args:
        status: "draft", "approved", "sending", "sent", "done", "failures" or "cancelled".
    """
    return await _get(ctx, "/payouts/batches", {"status": status})


@mcp.tool(annotations=annotations_for("get_payout_batch"))
async def get_payout_batch(batch_id: int, ctx: Context):
    """One payout batch with each person's line (amount, status, failure reason). Pay HR only.

    Args:
        batch_id: From list_payout_batches.
    """
    return await _get(ctx, f"/payouts/batches/{batch_id}", hint="Invalid batch id. Use list_payout_batches().")


# ─────────────────────────────────────────────────────────────── statutory dues and tax

@mcp.tool(annotations=annotations_for("list_statutory_dues"))
async def list_statutory_dues(ctx: Context, year: int | None = None, month: int | None = None,
                              kind: str | None = None, status: str | None = None):
    """Statutory dues of a month (PF, ESI, PT, LWF, TDS on salary, contractor TDS): amount, due date, paid
    or overdue, challans. Pay HR only.

    Args:
        year: e.g. 2026.
        month: 1-12.
        kind: "pf", "esi", "tds" (on salary), "tds_ns" (contractors), "pt" or "lwf".
        status: "due", "part", "paid", "late" or "overdue".
    """
    return await _get(ctx, "/compliance/dues", {"year": year, "month": month, "kind": kind, "status": status})


@mcp.tool(annotations=annotations_for("get_dues_due_soon"))
async def get_dues_due_soon(ctx: Context, days: int = 7):
    """Statutory dues falling due in the next N days, and any overdue ones (the compliance calendar). Pay HR.

    Args:
        days: How far ahead, 1-60. Default 7.
    """
    return await _get(ctx, "/compliance/due-soon", {"days": days})


@mcp.tool(annotations=annotations_for("get_my_tax"))
async def get_my_tax(ctx: Context):
    """My income tax this year: the regime, my declarations (80C, HRA, ...), proofs, the projected tax and
    the TDS so far."""
    return await _get(ctx, "/tax/me")


@mcp.tool(annotations=annotations_for("list_my_tax_certificates"))
async def list_my_tax_certificates(ctx: Context):
    """My Form 16 / Form 130 TDS certificates published by HR (year, part)."""
    return await _get(ctx, "/tax/me/certificates")


# ─────────────────────────────────────────────────────────────── salary advances

@mcp.tool(annotations=annotations_for("get_my_advances"))
async def get_my_advances(ctx: Context):
    """My salary advances (on earned pay) with status, and how much I can ask for now."""
    return await _get(ctx, "/advances/me")


@mcp.tool(annotations=annotations_for("request_salary_advance"))
async def request_salary_advance(amount: float, ctx: Context, reason: str | None = None):
    """Ask for a salary advance out of the pay already earned this month; recovered in the payroll.

    Args:
        amount: In the company's currency, within the limit get_my_advances shows.
        reason: Optional, up to 300 characters.
    """
    try:
        data = await _call(ctx, "POST", "/advances/me", json={"amount": amount, "reason": reason})
        return _ok(data, message="Advance requested")
    except Exception as exc:
        return _error(exc)


@mcp.tool(annotations=annotations_for("list_salary_advances"))
async def list_salary_advances(ctx: Context, status: str | None = None, year: int | None = None,
                               month: int | None = None):
    """Everyone's salary advance requests (requested / approved / paid / rejected). Pay HR only.

    Args:
        status: e.g. "requested".
        year: e.g. 2026.
        month: 1-12.
    """
    return await _get(ctx, "/advances", {"status": status, "year": year, "month": month})


@mcp.tool(annotations=annotations_for("approve_salary_advance"))
async def approve_salary_advance(advance_id: int, ctx: Context, amount: float | None = None):
    """Approve a salary advance (optionally a smaller amount). Pay HR only.

    Args:
        advance_id: From list_salary_advances.
        amount: A smaller amount to approve; default the amount asked.
    """
    try:
        data = await _call(ctx, "POST", f"/advances/{advance_id}/approve", json={"amount": amount})
        return _ok(data, message="Advance approved")
    except Exception as exc:
        return _error(exc, hint_on_404="Invalid advance id. Use list_salary_advances().")


@mcp.tool(annotations=annotations_for("reject_salary_advance"))
async def reject_salary_advance(advance_id: int, ctx: Context, reason: str | None = None):
    """Reject a salary advance with a reason the person sees. Pay HR only.

    Args:
        advance_id: From list_salary_advances.
        reason: Up to 300 characters.
    """
    try:
        data = await _call(ctx, "POST", f"/advances/{advance_id}/reject", json={"reason": reason})
        return _ok(data, message="Advance rejected")
    except Exception as exc:
        return _error(exc, hint_on_404="Invalid advance id. Use list_salary_advances().")


# ─────────────────────────────────────────────────────────────── expense claims (reimbursements)

@mcp.tool(annotations=annotations_for("list_expense_claims"))
async def list_expense_claims(ctx: Context, scope: str = "mine", status: str | None = None,
                              employee_id: int | None = None):
    """Expense / reimbursement claims: mine, my team's (managers) or all (HR), with status and amounts.

    Args:
        scope: "mine" (default), "team" or "all".
        status: draft / submitted (waiting for the manager) / pending_hr / approved / paid / rejected / cancelled.
        employee_id: Only this person (HR).
    """
    return await _get(ctx, "/expenses/claims", {"scope": scope, "status": status, "employee_id": employee_id})


@mcp.tool(annotations=annotations_for("get_expense_claim"))
async def get_expense_claim(claim_id: int, ctx: Context):
    """One expense claim with its lines, flags, approvals and payment.

    Args:
        claim_id: From list_expense_claims.
    """
    return await _get(ctx, f"/expenses/claims/{claim_id}", hint="Invalid claim id. Use list_expense_claims().")


async def _decide_claim(ctx: Context, claim_id: int, approve: bool, note: str | None):
    claim = await _call(ctx, "GET", f"/expenses/claims/{claim_id}")
    status = (claim or {}).get("status")
    if status == "submitted":
        return await _call(ctx, "POST", f"/expenses/claims/{claim_id}/manager/{'approve' if approve else 'reject'}",
                           json={"note": note})
    if status == "pending_hr":
        if approve:
            return await _call(ctx, "POST", f"/expenses/claims/{claim_id}/hr/approve",
                               json={"note": note, "lines": [], "pay_now": None})
        return await _call(ctx, "POST", f"/expenses/claims/{claim_id}/hr/reject", json={"note": note})
    raise ValueError(f"The claim is {status or 'not found'}: nothing to decide")


@mcp.tool(annotations=annotations_for("approve_expense_claim"))
async def approve_expense_claim(claim_id: int, ctx: Context, note: str | None = None):
    """Approve an expense claim at its current step: the manager's (status submitted) or HR's (pending_hr).
    The claim is paid with the salary, or at once if the company's setting says so.

    Args:
        claim_id: From list_expense_claims.
        note: Optional, up to 500 characters.
    """
    try:
        return _ok(await _decide_claim(ctx, claim_id, True, note), message="Claim approved")
    except Exception as exc:
        return _error(exc, hint_on_404="Invalid claim id. Use list_expense_claims().")


@mcp.tool(annotations=annotations_for("reject_expense_claim"))
async def reject_expense_claim(claim_id: int, ctx: Context, note: str | None = None):
    """Reject an expense claim at its current step (manager or HR), with a note the person sees.

    Args:
        claim_id: From list_expense_claims.
        note: Why, up to 500 characters.
    """
    try:
        return _ok(await _decide_claim(ctx, claim_id, False, note), message="Claim rejected")
    except Exception as exc:
        return _error(exc, hint_on_404="Invalid claim id. Use list_expense_claims().")


# ─────────────────────────────────────────────────────────────── benefits, helpdesk

@mcp.tool(annotations=annotations_for("get_my_benefits"))
async def get_my_benefits(ctx: Context):
    """My benefits and group insurance: the plans I'm in, my dependants, the sum insured, the premium and my
    policy card."""
    return await _get(ctx, "/benefits/me")


@mcp.tool(annotations=annotations_for("list_help_categories"))
async def list_help_categories(ctx: Context):
    """Helpdesk categories a ticket can be raised in (HR, Payroll, Attendance, IT, Admin, Other, ...)."""
    return await _get(ctx, "/help/categories")


@mcp.tool(annotations=annotations_for("list_help_tickets"))
async def list_help_tickets(ctx: Context, scope: str = "mine", status: str | None = None):
    """Helpdesk tickets: mine, or the support queue (HR / owners) with status and who is on it.

    Args:
        scope: "mine" (default) or "queue".
        status: "open", "in_progress", "waiting", "resolved" or "closed".
    """
    return await _get(ctx, "/help/tickets", {"scope": scope, "status": status})


@mcp.tool(annotations=annotations_for("create_help_ticket"))
async def create_help_ticket(subject: str, description: str, ctx: Context, category_id: int | None = None):
    """Raise a helpdesk ticket for HR (a payslip question, a wrong PF number, a complaint ...).

    Args:
        subject: A few words.
        description: The question in full (5-5,000 characters).
        category_id: From list_help_categories; default "Other".
    """
    try:
        if category_id is None:
            cats = await _call(ctx, "GET", "/help/categories")
            pick = next((c for c in cats if str(c.get("name", "")).lower() == "other"), None) or (cats[0] if cats else None)
            category_id = pick["id"] if pick else 0
        data = await _call(ctx, "POST", "/help/tickets",
                           data={"category_id": str(category_id), "subject": subject, "description": description})
        return _ok(data, message=f"Ticket {data.get('number') or data.get('id')} raised")
    except Exception as exc:
        return _error(exc)


# ─────────────────────────────────────────────────────────────── contractors, job changes, benchmarks, exits

@mcp.tool(annotations=annotations_for("list_contractor_bills"))
async def list_contractor_bills(ctx: Context, status: str | None = None, payee_id: int | None = None):
    """Contractor / freelancer bills with the TDS worked out on them (194C / 194J), and their status. Pay HR.

    Args:
        status: "draft", "approved", "paid" or "cancelled".
        payee_id: Only this contractor.
    """
    return await _get(ctx, "/payees/bills", {"status": status, "payee_id": payee_id})


@mcp.tool(annotations=annotations_for("get_job_change_history"))
async def get_job_change_history(employee_id: int, ctx: Context):
    """One person's job changes over time: promotions, transfers, pay changes and rises, with the dates.

    Args:
        employee_id: From list_employees.
    """
    return await _get(ctx, f"/job-changes/employee/{employee_id}", hint="Invalid employee id. Use list_employees().")


@mcp.tool(annotations=annotations_for("list_pay_revisions"))
async def list_pay_revisions(ctx: Context):
    """Pay revision (increment) cycles: name, date, budget, status and the summary."""
    return await _get(ctx, "/pay-revisions")


@mcp.tool(annotations=annotations_for("get_role_benchmarks"))
async def get_role_benchmarks(ctx: Context, by: str = "site", entity_id: int | None = None):
    """Are we paying our current staff below / above the market? ("kya Fitters ko market se kam de rahe hain?")
    Salary benchmarks by role (designation x site or grade): our P25 / median / P75 against the market's, compa-ratio, how many are below the market P25, the
    legal minimum's headroom. For a new offer's pay use preview_offer_market. Pay HR only.

    Args:
        by: "site" (default) or "grade".
        entity_id: Only this company.
    """
    try:
        rows = await _call(ctx, "GET", "/benchmarks/roles", params={"by": by, "entity_id": entity_id})
    except Exception as exc:
        return _error(exc)
    for r in rows:
        if not r.get("market"):
            r["market"] = NO_MARKET
            r["vs_market_pct"] = r["below_p25"] = None
    have = sum(1 for r in rows if r["market"] != NO_MARKET)
    return _ok(rows, message=f"{len(rows)} role(s); market data for {have} of them"
               + ("" if have == len(rows) else f". {NO_MARKET} for the others: don't compare those with the market"))


@mcp.tool(annotations=annotations_for("get_pay_equity"))
async def get_pay_equity(ctx: Context, by: str = "role"):
    """The gender pay gap: women's and men's median pay by role, site or employment type, and overall
    (groups under the minimum size hidden; no names). Pay HR only.

    Args:
        by: "role" (default), "site" or "employment_type".
    """
    return await _get(ctx, "/benchmarks/equity", {"by": by})


@mcp.tool(annotations=annotations_for("preview_offer_market"))
async def preview_offer_market(designation: str, ctx: Context, monthly: float | None = None,
                               ctc_year: float | None = None, location_id: int | None = None,
                               grade_id: int | None = None):
    """Only for a NEW job offer or a candidate: check the offered pay against the market (P25-P75) and the
    grade's band, with a warning below P25 or above P75. Nothing is saved. For current staff's pay against the
    market use get_role_benchmarks. Pay HR.

    Args:
        designation: e.g. "Welder".
        monthly: The monthly pay offered.
        ctc_year: The yearly CTC offered.
        location_id: The site.
        grade_id: The pay grade.
    """
    try:
        data = await _call(ctx, "POST", "/benchmarks/offer-check",
                           json={"designation": designation, "monthly": monthly, "ctc_year": ctc_year,
                                 "location_id": location_id, "grade_id": grade_id})
        if not data.get("market"):
            data["market"] = NO_MARKET
        return _ok(data, message=data.get("warning") or data.get("position_text") or NO_MARKET)
    except Exception as exc:
        return _error(exc)


@mcp.tool(annotations=annotations_for("list_exits"))
async def list_exits(ctx: Context, status: str = "open", kind: str | None = None):
    """Resignations and exits: who is leaving, the last day, the notice, the full and final status. HR.

    Args:
        status: "open" (default), "all", or one status: requested / acknowledged / approved / completed /
            withdrawn / rejected / cancelled.
        kind: e.g. "resignation", "termination", "retirement".
    """
    return await _get(ctx, "/exits", {"status": status, "kind": kind})


@mcp.tool(annotations=annotations_for("get_my_exit"))
async def get_my_exit(ctx: Context):
    """My own resignation / exit, if any: status, notice and last day, the checklist and the settlement."""
    return await _get(ctx, "/exits/me")
