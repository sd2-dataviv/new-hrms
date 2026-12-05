# HR Management — MCP Server

An [MCP](https://modelcontextprotocol.io) server that exposes the HR REST API as
tools any MCP-compatible client (Claude, an LLM agent, etc.) can call.

## Architecture — a thin proxy

The MCP server does **not** re-implement any logic or touch the database. Each
tool calls the existing REST API as the caller (a 5-minute HR token for that
person), which runs all business logic and enforces all authorization.

```
MCP client ──tools/call + Authorization: Bearer <OAuth token>──► /mcp (auth.py: verify, McpGuard)
                                                                    │  HR token for the same person
                                                                    ▼
                                                           HR REST API (/api/*)
```

## Sign-in: OAuth 2.1 (AI-3, 2026-11-26)

`/mcp` follows the MCP authorization spec, so Claude, ChatGPT, Cursor and other
clients connect with just the address `https://<hrms>/mcp`:

- No token → `401` with `WWW-Authenticate: Bearer resource_metadata=".../.well-known/oauth-protected-resource/mcp"`.
- Discovery: `/.well-known/oauth-protected-resource/mcp` (RFC 9728), `/.well-known/oauth-authorization-server/mcp` (RFC 8414).
- `/mcp/register` (RFC 7591) → the app is **pending** until HR approves it (Integrations → AI apps, or on the consent page).
- `/mcp/authorize` (PKCE S256) → the HRMS consent page `/oauth/consent` (normal sign-in + MFA, then Allow).
- `/mcp/token`: code (once, 60 s) → access token (1 h) + refresh token (30 days, rotated; reuse ends the grant; 14 days idle ends it).
- `/mcp/revoke` (RFC 7009). People disconnect apps under My profile → Connected AI apps.
- Scopes: `mcp:read`; `mcp:write` only for apps HR allowed changes; `delete_*` / `revoke_document` never.
- Who may connect: HR only (default) or everyone with their own permissions (setting under AI apps).
- Tools are listed and checked per caller (`McpGuard`): scope, role (`app.ai.agent.allowed_for`), policy; 120 calls/min per app and person; every call audited as `mcp_tool_called`.
- A normal sign-in JWT is **not** accepted on `/mcp`. The HRMS's own AI Assistant uses a short JWT with audience `hrms-mcp-internal` (`app.ai.toolbox.assistant_token`), which the REST API refuses.
- The public address comes from `MCP_PUBLIC_URL` (default `PUBLIC_APP_URL`).

### Example (FastMCP client, after the OAuth flow)

```python
import asyncio
from fastmcp import Client
from fastmcp.client.transports import StreamableHttpTransport

async def main():
    transport = StreamableHttpTransport(url="https://<hrms>/mcp", headers={"Authorization": "Bearer <access token>"})
    async with Client(transport) as client:
        print([t.name for t in await client.list_tools()])
        result = await client.call_tool("get_my_summary", {})
        print(result.data)   # {"message", "status", "data", "status_code"}

asyncio.run(main())
```

Every tool returns the same envelope:

```json
{ "message": "Success", "status": "SUCCESS", "data": {...}, "status_code": 200 }
```

On error `status` is `ERROR` / `NOT_FOUND` and `status_code` carries the upstream
HTTP code (e.g. `403` when the caller lacks permission).

## Files

| File | Role |
|------|------|
| `server.py` | The single `FastMCP("HR Management")` instance |
| `auth.py` | AI-3: `HrmsOAuth` (OAuth 2.1 over `services/mcp_oauth.py`) and `McpGuard` (scope / role / policy, rate limit, audit) |
| `helpers.py` | `_get_access_token(ctx)` (a 5-minute HR token for the caller), `_ok()`, `_error()` |
| `hr_client.py` | httpx client — one method per REST endpoint; forwards the Bearer token; strips `None` query params; handles 204 |
| `tool_loader.py` | Imports every `*_tools.py` so their `@mcp.tool()`s register |
| `<domain>_tools.py` | Thin tool wrappers, one file per domain |

`main.py` mounts the server: `app.mount("/mcp", mcp.http_app(path="/"))`, with the
MCP lifespan combined with the app's scheduler lifespan.

## Tool catalog (131 tools)

**employees** — `list_employees`, `get_employee`, `create_employee`,
`update_employee`, `delete_employee`, `list_employee_uploaded_documents`

**attendance** — `get_today_attendance`, `get_daily_punches`,
`get_attendance_summary`, `get_monthly_attendance_report`, `log_attendance`

**leaves** — `request_leave`, `approve_leave`, `reject_leave`,
`get_leave_balance`, `get_leave_history`, `get_pending_leaves`

**payroll** — `compute_payroll`, `get_payroll_history`, `get_payroll_record`

**analytics** — `get_analytics_dashboard`, `get_productivity_report`,
`get_anomalies`, `get_attrition_report`, `get_my_summary`, `get_my_attendance`,
`get_my_trend`, `get_my_leave`, `get_my_activity`, `get_org_headcount`,
`get_org_attendance`, `get_org_leave`, `get_org_filters`

**hr_policies** — `search_hr_policies`, `create_hr_policy`, `update_hr_policy`,
`delete_hr_policy`

**goals** — `get_my_goals`, `get_team_goals`, `list_goals`, `create_goal`,
`update_goal`, `update_goal_progress`

**tasks** — `get_my_tasks`, `list_tasks`, `create_task`, `update_task`,
`update_task_status`, `delete_task`

**team** — `get_team_members`, `get_team_summary`, `get_team_attendance`,
`get_team_tasks`, `get_team_pending_leaves`, `get_team_member_detail`

**documents** — `generate_document`, `list_documents`, `list_employee_documents`,
`publish_document`, `revoke_document`, `verify_document`, `get_document_versions`

**notifications** — `get_my_notifications`, `get_unread_notification_count`,
`mark_notification_read`, `mark_all_notifications_read`, `send_notification`

**audit** — `get_audit_logs`, `get_security_events`

**alerts** — `preview_alerts`, `run_alerts`

**departments** — `list_departments`, `get_department_tree`,
`get_department_members`, `create_department`, `update_department`,
`delete_department`, `create_team`, `assign_employee_to_department`

**workforce** (AI-2) — cameras, the camera log, shifts, timesheets, corrections, TimeGuard
(`workforce_tools.py`)

**pay** (2026-11-28, `pay_tools.py`) — salary structures and CTC: `get_my_salary_structure`,
`get_employee_salary_structure`, `list_salary_structures`, `preview_ctc_breakup`. Payroll runs and money:
`list_payroll_runs`, `list_salary_holds`, `list_offcycle_runs`, `list_payout_batches`, `get_payout_batch`.
Compliance and tax: `list_statutory_dues`, `get_dues_due_soon`, `get_my_tax`, `list_my_tax_certificates`.
Advances: `get_my_advances`, `request_salary_advance`, `list_salary_advances`, `approve_salary_advance`,
`reject_salary_advance`. Claims: `list_expense_claims`, `get_expense_claim`, `approve_expense_claim`,
`reject_expense_claim` (at the claim's step: the manager's or HR's). Benefits and helpdesk: `get_my_benefits`,
`list_help_categories`, `list_help_tickets`, `create_help_ticket`. Contractors and pay changes:
`list_contractor_bills`, `get_job_change_history`, `list_pay_revisions`. Benchmarks: `get_role_benchmarks`,
`get_pay_equity`, `preview_offer_market`. Exits: `list_exits`, `get_my_exit`.

**e-sign** (28 R, `esign_tools.py`) — documents to sign (NDA, contract, service agreement): `list_sign_requests`,
`get_sign_request` (HR all, a manager their team's), `list_my_documents_to_sign` (everyone their own),
`send_sign_reminder` (write, HR).

## Not exposed (by design)

- `POST /api/auth/login` — tokens are minted here; login stays HTTP-only.
- Document **download / html** endpoints — they stream PDF/HTML bytes, not JSON.
  Use `list_documents` / `verify_document`, or download via the web UI.

## Adding a new tool

1. Add a method to `hr_client.py` for the endpoint.
2. Add an `@mcp.tool()` wrapper in the relevant `<domain>_tools.py` (take
   `ctx: Context`, call the client with `_get_access_token(ctx)`, wrap in
   `_ok`/`_error`). Document each argument in the docstring.
3. If it's a new domain, add `from app.mcp import <domain>_tools` to `tool_loader.py`.
4. Rebuild the backend image (deps/code are copied at build time) and restart.
