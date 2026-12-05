"""Quick manual tester for the HR MCP server.

Logs in to get a JWT, connects to the mounted MCP endpoint, and either lists the
tools or calls one.

Usage (from the host, or inside the hr-backend container):

    # list every tool
    python mcp_try.py

    # call a tool with no args
    python mcp_try.py get_analytics_dashboard

    # call a tool with JSON args
    python mcp_try.py get_employee '{"employee_id": 1}'
    python mcp_try.py list_employees '{"include_inactive": true}'

Env overrides:
    HR_MCP_URL   (default http://localhost:8020/mcp/)
    HR_API_URL   (default http://localhost:8020/api)  -- used only for login
    HR_EMAIL     (default admin@company.com)
    HR_PASSWORD  (default admin123)
"""
import asyncio
import json
import os
import sys

import httpx
from fastmcp import Client
from fastmcp.client.transports import StreamableHttpTransport

MCP_URL = os.getenv("HR_MCP_URL", "http://localhost:8020/mcp/")
API_URL = os.getenv("HR_API_URL", "http://localhost:8020/api")
EMAIL = os.getenv("HR_EMAIL", "admin@company.com")
PASSWORD = os.getenv("HR_PASSWORD", "admin123")


def login() -> str:
    r = httpx.post(f"{API_URL}/auth/login", json={"email": EMAIL, "password": PASSWORD}, timeout=30)
    r.raise_for_status()
    return r.json()["access_token"]


async def main():
    token = login()
    transport = StreamableHttpTransport(url=MCP_URL, headers={"Authorization": f"Bearer {token}"})

    tool_name = sys.argv[1] if len(sys.argv) > 1 else None
    tool_args = json.loads(sys.argv[2]) if len(sys.argv) > 2 else {}

    async with Client(transport) as client:
        if not tool_name:
            tools = await client.list_tools()
            print(f"{len(tools)} tools as {EMAIL}:\n")
            for t in sorted(tools, key=lambda x: x.name):
                print(f"  {t.name}")
            print("\nCall one:  python mcp_try.py <tool_name> '<json-args>'")
            return

        print(f"call {tool_name}({tool_args}) as {EMAIL}\n")
        result = await client.call_tool(tool_name, tool_args)
        print(json.dumps(result.data, indent=2, default=str))


if __name__ == "__main__":
    asyncio.run(main())
