from fastmcp import FastMCP

from app.mcp.auth import HrmsOAuth, McpGuard

# AI-3: OAuth 2.1 for outside AI apps; the guard checks scopes, role and policy on every tool
mcp = FastMCP("HR Management", auth=HrmsOAuth())
mcp.add_middleware(McpGuard())
