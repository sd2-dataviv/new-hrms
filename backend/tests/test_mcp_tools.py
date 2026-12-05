"""Integration tests for the MCP server (app/mcp).

Runs against the live stack like the rest of the suite. Since AI-3 (2026-11-26) /mcp takes OAuth tokens only:
each test user connects a test app the way Claude or ChatGPT would (register, HR approves, /authorize, Allow,
/token with PKCE), then lists and calls tools. Tools still enforce the same auth as the REST API.

    pytest backend/tests/test_mcp_tools.py -v
"""
import asyncio
import base64
import hashlib
import secrets
from urllib.parse import parse_qs, urlparse

import httpx
import pytest

from conftest import BASE_URL

# fastmcp ships with the backend; skip cleanly if a bare env lacks it.
pytest.importorskip("fastmcp")
from fastmcp import Client                                    # noqa: E402
from fastmcp.client.transports import StreamableHttpTransport  # noqa: E402

MCP_URL = BASE_URL.rstrip("/") + "/mcp"
REDIRECT = "http://localhost:3333/callback"


def _h(token):
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture(scope="module")
def app_id(admin_token):
    """A test AI app, approved by HR; everyone may connect while this module runs."""
    with httpx.Client(base_url=BASE_URL, timeout=30) as c:
        cid = c.post("/mcp/register", json={"client_name": "pytest MCP client", "redirect_uris": [REDIRECT],
                                             "token_endpoint_auth_method": "none",
                                             "grant_types": ["authorization_code", "refresh_token"]}).json()["client_id"]
        assert c.put(f"/api/oauth/apps/{cid}", headers=_h(admin_token), json={"status": "approved"}).status_code == 200
        before = c.get("/api/oauth/apps", headers=_h(admin_token)).json()["settings"]["who_can_connect"]
        c.put("/api/oauth/settings", headers=_h(admin_token), json={"who_can_connect": "everyone"})
        yield cid
        c.put("/api/oauth/settings", headers=_h(admin_token), json={"who_can_connect": before})
        c.put(f"/api/oauth/apps/{cid}", headers=_h(admin_token), json={"status": "blocked"})


_tokens: dict = {}


def _oauth(cid, user_token):
    """The app's access token for the person signed in with user_token (they choose Allow)."""
    if user_token in _tokens:
        return _tokens[user_token]
    verifier = secrets.token_urlsafe(48)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    with httpx.Client(base_url=BASE_URL, timeout=30, follow_redirects=False) as c:
        r = c.get("/mcp/authorize", params={"response_type": "code", "client_id": cid, "redirect_uri": REDIRECT,
                                            "code_challenge": challenge, "code_challenge_method": "S256",
                                            "state": "t", "scope": "mcp:read"})
        rid = parse_qs(urlparse(r.headers["location"]).query)["req"][0]
        red = c.post(f"/api/oauth/requests/{rid}/allow", headers=_h(user_token), json={}).json()["redirect"]
        code = parse_qs(urlparse(red).query)["code"][0]
        tok = c.post("/mcp/token", data={"grant_type": "authorization_code", "client_id": cid, "code": code,
                                         "redirect_uri": REDIRECT, "code_verifier": verifier}).json()
    _tokens[user_token] = tok["access_token"]
    return tok["access_token"]


def _mcp(access, name=None, args=None):
    """List tools (name=None) or call one, returning its data envelope (or the refusal)."""
    async def run():
        async with Client(StreamableHttpTransport(url=MCP_URL, headers=_h(access))) as client:
            if name is None:
                return [t.name for t in await client.list_tools()]
            result = await client.call_tool(name, args or {}, raise_on_error=False)
            return {"refused": result.content[0].text} if result.is_error else result.data
    return asyncio.run(run())


def test_a_sign_in_token_is_not_an_mcp_token(admin_token):
    r = httpx.post(MCP_URL, headers={**_h(admin_token), "Accept": "application/json, text/event-stream"},
                   json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"}, timeout=30)
    assert r.status_code == 401 and "resource_metadata" in r.headers["www-authenticate"]


def test_lists_the_expected_tools(app_id, admin_token):
    tools = _mcp(_oauth(app_id, admin_token))
    assert len(tools) >= 50
    for expected in ["list_employees", "get_analytics_dashboard", "search_hr_policies", "get_my_summary"]:
        assert expected in tools
    assert "compute_payroll" not in tools and not any(t.startswith("delete_") for t in tools)   # read-only app


def test_read_tool_returns_success_envelope(app_id, admin_token):
    data = _mcp(_oauth(app_id, admin_token), "get_analytics_dashboard")
    assert data["status"] == "SUCCESS"
    assert data["status_code"] == 200
    assert "active_employees" in data["data"]


def test_get_employee_by_id(app_id, admin_token):
    data = _mcp(_oauth(app_id, admin_token), "get_employee", {"employee_id": 1})
    assert data["status"] == "SUCCESS"
    assert data["data"]["id"] == 1


def test_bad_id_surfaces_404_envelope(app_id, admin_token):
    data = _mcp(_oauth(app_id, admin_token), "get_employee", {"employee_id": 999999})
    assert data["status_code"] == 404
    assert data["status"] == "NOT_FOUND"


def test_employee_gets_no_admin_tools(app_id, alice_token):
    access = _oauth(app_id, alice_token)
    assert "list_employees" not in _mcp(access)
    assert "not available for your role" in _mcp(access, "list_employees", {})["refused"]


def test_employee_can_read_own_analytics(app_id, alice_token):
    data = _mcp(_oauth(app_id, alice_token), "get_my_summary")
    assert data["status"] == "SUCCESS"
    assert data["status_code"] == 200


def test_a_write_tool_needs_hr_to_allow_changes(app_id, admin_token):
    assert "only read" in _mcp(_oauth(app_id, admin_token), "create_task", {"title": "x"})["refused"]


def test_the_pay_tools_answer(app_id, admin_token, alice_token):
    """§26 / §28 tools (app/mcp/pay_tools.py): HR reads pay figures; an employee reads only their own."""
    hr, alice = _oauth(app_id, admin_token), _oauth(app_id, alice_token)
    assert {"list_payroll_runs", "get_role_benchmarks", "list_statutory_dues"} <= set(_mcp(hr))
    for name in ("list_payroll_runs", "get_dues_due_soon", "list_expense_claims", "get_role_benchmarks"):
        assert _mcp(hr, name)["status"] == "SUCCESS", name
    mine = set(_mcp(alice))
    assert {"get_my_tax", "get_my_advances", "get_my_benefits", "list_help_tickets"} <= mine
    assert "list_payroll_runs" not in mine and "get_role_benchmarks" not in mine
    for name in ("get_my_tax", "get_my_advances", "get_my_salary_structure", "list_help_tickets"):
        assert _mcp(alice, name)["status_code"] in (200, 404), name
    assert "not available for your role" in _mcp(alice, "get_role_benchmarks", {})["refused"]
