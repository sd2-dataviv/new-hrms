"""§26 / §28 MCP tools (app/mcp/pay_tools.py): the right API call with the caller's token, the claim decided at
its step, the read / write policy and who gets them in the AI Assistant."""
import asyncio
from types import SimpleNamespace as NS

import pytest

from app.ai import agent
from app.mcp import pay_tools as p
from app.mcp.policy import policy_of

pytestmark = pytest.mark.unit


@pytest.fixture
def api(monkeypatch):
    calls, answers = [], {}

    async def fake(ctx, method, path, **kw):
        calls.append((method, path, kw))
        a = answers.get((method, path), answers.get(path, {}))
        if isinstance(a, Exception):
            raise a
        return a
    monkeypatch.setattr(p, "_call", fake)
    return calls, answers


def run(coro):
    return asyncio.run(coro)


def test_reads_call_the_matching_pages(api):
    calls, _ = api
    run(p.get_my_salary_structure(None))
    run(p.get_employee_salary_structure(7, None))
    run(p.list_payroll_runs(None))
    run(p.list_salary_holds(None, active=False))
    run(p.list_payout_batches(None, status="failures"))
    run(p.get_payout_batch(3, None))
    run(p.list_statutory_dues(None, year=2026, month=10, kind="pf"))
    run(p.get_dues_due_soon(None, days=14))
    run(p.get_my_tax(None))
    run(p.list_my_tax_certificates(None))
    run(p.get_my_advances(None))
    run(p.list_expense_claims(None, scope="team", status="submitted"))
    run(p.get_my_benefits(None))
    run(p.list_help_tickets(None, scope="queue"))
    run(p.list_contractor_bills(None, status="approved"))
    run(p.get_job_change_history(5, None))
    run(p.get_role_benchmarks(None, by="grade"))
    run(p.get_pay_equity(None, by="site"))
    run(p.list_exits(None))
    run(p.get_my_exit(None))
    assert [(m, path) for m, path, _ in calls] == [
        ("GET", "/salary/me"), ("GET", "/salary/employees/7"), ("GET", "/payroll/runs"), ("GET", "/payroll/holds"),
        ("GET", "/payouts/batches"), ("GET", "/payouts/batches/3"), ("GET", "/compliance/dues"),
        ("GET", "/compliance/due-soon"), ("GET", "/tax/me"), ("GET", "/tax/me/certificates"), ("GET", "/advances/me"),
        ("GET", "/expenses/claims"), ("GET", "/benefits/me"), ("GET", "/help/tickets"), ("GET", "/payees/bills"),
        ("GET", "/job-changes/employee/5"), ("GET", "/benchmarks/roles"), ("GET", "/benchmarks/equity"),
        ("GET", "/exits"), ("GET", "/exits/me")]
    assert calls[3][2]["params"] == {"active": False}
    assert calls[6][2]["params"] == {"year": 2026, "month": 10, "kind": "pf", "status": None}
    assert calls[11][2]["params"]["scope"] == "team"


def test_previews_and_writes_send_the_bodies(api):
    calls, answers = api
    answers[("POST", "/benchmarks/offer-check")] = {"warning": "Below the market P25", "position": "below_p25"}
    r = run(p.preview_offer_market("Welder", None, monthly=15_000))
    assert r["status"] == "SUCCESS" and r["message"] == "Below the market P25"
    run(p.preview_ctc_breakup(2, None, ctc_annual=600_000))
    assert calls[-1][2]["json"] == {"structure_id": 2, "ctc_annual": 600_000}
    run(p.request_salary_advance(5_000, None, reason="School fees"))
    assert calls[-1][:2] == ("POST", "/advances/me") and calls[-1][2]["json"]["amount"] == 5_000
    run(p.approve_salary_advance(9, None, amount=4_000))
    run(p.reject_salary_advance(10, None, reason="Over the limit"))
    assert [c[1] for c in calls[-2:]] == ["/advances/9/approve", "/advances/10/reject"]
    answers[("GET", "/help/categories")] = [{"id": 1, "name": "HR"}, {"id": 6, "name": "Other"}]
    answers[("POST", "/help/tickets")] = {"id": 4, "number": "HD-0004"}
    r = run(p.create_help_ticket("PF number", "My PF number is wrong", None))
    assert calls[-1][2]["data"]["category_id"] == "6" and r["message"] == "Ticket HD-0004 raised"


def test_a_claim_is_decided_at_its_step(api):
    calls, answers = api
    answers[("GET", "/expenses/claims/1")] = {"id": 1, "status": "submitted"}
    answers[("GET", "/expenses/claims/2")] = {"id": 2, "status": "pending_hr"}
    answers[("GET", "/expenses/claims/3")] = {"id": 3, "status": "paid"}
    run(p.approve_expense_claim(1, None, note="ok"))
    assert calls[-1][1] == "/expenses/claims/1/manager/approve"
    run(p.reject_expense_claim(1, None))
    assert calls[-1][1] == "/expenses/claims/1/manager/reject"
    run(p.approve_expense_claim(2, None))
    assert calls[-1][1] == "/expenses/claims/2/hr/approve" and calls[-1][2]["json"]["lines"] == []
    run(p.reject_expense_claim(2, None, note="No receipt"))
    assert calls[-1][1] == "/expenses/claims/2/hr/reject"
    r = run(p.approve_expense_claim(3, None))
    assert r["status"] == "ERROR" and "paid" in r["message"]


def test_errors_and_404_hints(api):
    _, answers = api
    answers[("GET", "/payouts/batches/99")] = Exception("API error 404 for GET x: Not found")
    r = run(p.get_payout_batch(99, None))
    assert r["status"] == "NOT_FOUND" and "list_payout_batches" in r["message"]
    answers[("GET", "/benchmarks/roles")] = Exception("API error 403 for GET x: Your HR role can't see pay")
    r = run(p.get_role_benchmarks(None))
    assert r["status_code"] == 403


def test_policy_and_who_gets_them():
    import app.mcp.tool_loader  # noqa: F401
    from app.ai.eval_routing import mcp_tools
    tools = {t["name"]: t for t in mcp_tools()}
    mine = [n for n in dir(p) if not n.startswith("_") and callable(getattr(p, n)) and n in tools]
    assert len(mine) == 34
    writes = {n for n in mine if policy_of(n) == "write"}
    assert writes == {"request_salary_advance", "approve_salary_advance", "reject_salary_advance",
                      "approve_expense_claim", "reject_expense_claim", "create_help_ticket"}
    assert {"preview_ctc_breakup", "preview_offer_market"} <= {n for n in mine if policy_of(n) == "read"}
    emp, mgr, hr = NS(role="employee"), NS(role="manager"), NS(role="admin")
    for_emp = {n for n in mine if agent.allowed_for(emp, tools[n])}
    assert "get_my_tax" in for_emp and "request_salary_advance" in for_emp and "create_help_ticket" in for_emp
    assert not for_emp & {"get_role_benchmarks", "list_payroll_runs", "approve_salary_advance", "approve_expense_claim"}
    assert agent.allowed_for(mgr, tools["approve_expense_claim"]) and not agent.allowed_for(mgr, tools["list_payroll_runs"])
    assert all(agent.allowed_for(hr, tools[n]) for n in mine)
    assert agent.EMPLOYEE_TOOLS <= set(tools) and agent.MANAGER_EXTRA <= set(tools)


def test_questions_find_the_new_tools():
    import app.mcp.tool_loader  # noqa: F401
    from app.ai.eval_routing import mcp_tools
    tools = mcp_tools()
    hr, emp = NS(role="admin"), NS(role="employee")

    def names(u, q):
        return [t["name"] for t in agent.select_tools(tools, u, q)]
    assert "get_my_advances" in names(emp, "meri salary advance ka status kya hai?")
    assert "get_dues_due_soon" in names(hr, "PF challan kab due hai?")
    assert "get_role_benchmarks" in names(hr, "are we paying welders below the market?")
    assert "get_my_tax" in names(emp, "mera TDS kitna kat raha hai, Form 16 kab milega?")
    assert "create_help_ticket" in names(emp, "HR ko complaint raise karni hai")
    assert "list_expense_claims" in names(hr, "kitne expense claims pending hain?")


def test_every_tool_has_a_friendly_title():
    import app.mcp.tool_loader  # noqa: F401
    from app.ai.eval_routing import mcp_tools
    from app.mcp.titles import TITLES, title_of
    names = {t["name"] for t in mcp_tools()}
    assert names == set(TITLES)
    assert all(all(x.strip() for x in v) for v in TITLES.values())
    assert title_of("get_leave_balance") == "Leave balance" and title_of("get_leave_balance", "hi") == "छुट्टी बैलेंस"
    assert title_of("get_leave_balance", "ar") == "رصيد الإجازات" and title_of("get_leave_balance", "xx") == "Leave balance"
    assert agent._label(NS(language="hi"), "get_my_advances") == "मेरे वेतन एडवांस"


def test_no_market_data_is_said_in_words(api):
    _, answers = api
    answers[("GET", "/benchmarks/roles")] = [
        {"designation": "Fitter", "median": 30000, "market": None, "vs_market_pct": None, "below_p25": 0},
        {"designation": "Welder", "median": 20000, "market": {"p50": 25000}, "vs_market_pct": 80.0, "below_p25": 3}]
    r = run(p.get_role_benchmarks(None))
    assert r["data"][0]["market"] == p.NO_MARKET and r["data"][0]["below_p25"] is None
    assert r["data"][1]["vs_market_pct"] == 80.0
    assert "market data for 1 of them" in r["message"] and "don't compare" in r["message"]
    answers[("POST", "/benchmarks/offer-check")] = {"market": None, "position": None, "warning": None}
    r = run(p.preview_offer_market("Fitter", None, monthly=18000))
    assert r["data"]["market"] == p.NO_MARKET and r["message"] == p.NO_MARKET
