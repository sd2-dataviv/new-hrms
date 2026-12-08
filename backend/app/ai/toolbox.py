"""The HRMS's own MCP tools, for the AI Assistant (AI-1, 2026-11-24).

The assistant is an MCP client of this HRMS's /mcp, as the person (AI-3: with its own short token, same session): every tool
then runs with exactly their permissions, scope and audit, as from the web pages and any other MCP client.

  McpToolbox(token).tools()        [{name, description, parameters, policy}]   (the list is cached)
  McpToolbox(token).call(name, a)  the tool's answer: {"status", "data", "message", "status_code"}
"""
from __future__ import annotations

import asyncio
import threading
import time

from app.core.config import settings

_cache: dict = {"at": 0.0, "tools": None}
_cache_lock = threading.Lock()
CACHE_SECONDS = 300


class ToolError(RuntimeError):
    pass


def _run(coro, timeout: float):
    """Run one coroutine from a worker thread (the chat stream runs in one)."""
    return asyncio.run(asyncio.wait_for(coro, timeout=timeout))


def assistant_token(user_token: str) -> str:
    """AI-3: /mcp does not take a sign-in token; the assistant's own one for the same person and session."""
    from app.core.security import decode_token
    from app.services.mcp_oauth import internal_token
    try:
        p = decode_token(user_token)
    except Exception:                                    # noqa: BLE001 - /mcp then refuses it
        return user_token
    return internal_token(int(p["sub"]), p.get("sid")) if p.get("sub") else user_token


class McpToolbox:
    def __init__(self, token: str, url: str | None = None):
        self.token, self.url = assistant_token(token), url or settings.MCP_SELF_URL

    def _client(self):
        from fastmcp import Client
        from fastmcp.client.transports import StreamableHttpTransport
        return Client(StreamableHttpTransport(url=self.url, headers={"Authorization": f"Bearer {self.token}"}))

    def tools(self) -> list[dict]:
        from app.mcp.policy import policy_from_annotations
        with _cache_lock:
            if _cache["tools"] is not None and time.monotonic() - _cache["at"] < CACHE_SECONDS:
                return _cache["tools"]

        async def list_them():
            async with self._client() as c:
                return await c.list_tools()
        listed = _run(list_them(), 20)
        tools = [{"name": t.name, "description": _short(t.description),
                  "parameters": _clean_schema(t.inputSchema or {"type": "object", "properties": {}}),
                  "policy": policy_from_annotations(t.annotations)} for t in listed]
        with _cache_lock:
            _cache.update(at=time.monotonic(), tools=tools)
        return tools

    def call(self, name: str, args: dict, timeout: float | None = None) -> dict:
        async def call_it():
            async with self._client() as c:
                res = await c.call_tool(name, args, raise_on_error=False)
                return res
        try:
            res = _run(call_it(), timeout or settings.AI_TOOL_TIMEOUT_SECONDS)
        except asyncio.TimeoutError:
            raise ToolError(f"{name} took longer than {timeout or settings.AI_TOOL_TIMEOUT_SECONDS} s")
        except Exception as err:            # noqa: BLE001
            raise ToolError(f"{name} failed: {type(err).__name__}: {err}")
        is_error = bool(getattr(res, "is_error", False))
        text = "\n".join(getattr(c, "text", "") or "" for c in (getattr(res, "content", None) or []))
        data = getattr(res, "data", None)
        if data is None:
            data = getattr(res, "structured_content", None)
        if data is None:
            data = {"status": "ERROR" if is_error else "SUCCESS", "data": text}
        data = data if isinstance(data, dict) else {"status": "SUCCESS", "data": data}
        if is_error:                        # the error text goes to the trace, not only to data
            status = str(data.get("status") or "ERROR")
            data = {**data, "status": "ERROR" if status.upper() == "SUCCESS" else status,
                    "message": data.get("message") or text or f"{name} failed"}
        return data


def _short(text: str | None, limit: int = 240) -> str:
    """A tool's description for a small model: its first paragraph, at most `limit` characters."""
    first = (text or "").strip().split("\n\n")[0]
    first = " ".join(first.split())
    return first if len(first) <= limit else first[: limit - 1].rsplit(" ", 1)[0] + "…"


def _clean_schema(schema: dict) -> dict:
    """The tool's JSON schema for the model, without the MCP context argument."""
    props = {k: v for k, v in (schema.get("properties") or {}).items() if k != "ctx"}
    out = {"type": "object", "properties": props}
    req = [r for r in schema.get("required") or [] if r in props]
    if req:
        out["required"] = req
    return out


def forget_cache():
    with _cache_lock:
        _cache.update(at=0.0, tools=None)
