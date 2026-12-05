"""AI-3 (2026-11-26): OAuth 2.1 on /mcp (fastmcp's OAuthProvider over services/mcp_oauth.py) and the guard
that filters and checks every tool by the token's scopes, the person's role and the tool's policy."""
from __future__ import annotations

import threading
import time
from collections import defaultdict, deque

import anyio
from fastmcp.exceptions import ToolError
from fastmcp.server.auth import AccessToken, OAuthProvider
from fastmcp.server.dependencies import get_access_token
from fastmcp.server.middleware import Middleware
from mcp.server.auth.provider import (AuthorizationCode, AuthorizationParams, AuthorizeError, RefreshToken,
                                      RegistrationError, TokenError)
from mcp.server.auth.settings import ClientRegistrationOptions, RevocationOptions
from mcp.shared.auth import OAuthClientInformationFull, OAuthToken

from app.core.config import settings
from app.core.database import SessionLocal
from app.services import mcp_oauth as svc


def _db(fn, *a):
    """Run a service call in a worker thread with its own session."""
    def run():
        db = SessionLocal()
        try:
            return fn(db, *a)
        finally:
            db.close()
    return anyio.to_thread.run_sync(run)


class HrmsOAuth(OAuthProvider):
    def __init__(self):
        super().__init__(
            base_url=svc.public_base() + "/mcp",
            client_registration_options=ClientRegistrationOptions(enabled=True, valid_scopes=svc.SCOPES,
                                                                  default_scopes=svc.SCOPES),
            revocation_options=RevocationOptions(enabled=True),
            required_scopes=[svc.READ],
        )

    def _get_resource_url(self, path=None):                   # the resource is /mcp, not /mcp/
        return self.base_url

    async def get_client(self, client_id: str) -> OAuthClientInformationFull | None:
        data = await _db(svc.client_data, client_id)
        return OAuthClientInformationFull.model_validate(data) if data else None

    async def register_client(self, client_info: OAuthClientInformationFull) -> None:
        info = client_info.model_dump(mode="json", exclude_none=True)
        try:
            await _db(svc.register, info, client_info.client_secret)
        except svc.OAuthRefused as e:
            code = e.code if e.code in ("invalid_redirect_uri", "invalid_client_metadata") else "invalid_client_metadata"
            raise RegistrationError(error=code, error_description=str(e))

    async def authorize(self, client: OAuthClientInformationFull, params: AuthorizationParams) -> str:
        p = {"scopes": params.scopes, "code_challenge": params.code_challenge, "redirect_uri": str(params.redirect_uri),
             "redirect_uri_provided_explicitly": params.redirect_uri_provided_explicitly, "state": params.state,
             "resource": params.resource}
        try:
            return await _db(svc.start_request, client.client_id, p)
        except svc.OAuthRefused as e:
            raise AuthorizeError(error="invalid_request", error_description=str(e))

    async def load_authorization_code(self, client, authorization_code: str) -> AuthorizationCode | None:
        d = await _db(svc.load_code, client.client_id, authorization_code)
        return AuthorizationCode(**d) if d else None

    async def exchange_authorization_code(self, client, authorization_code: AuthorizationCode) -> OAuthToken:
        try:
            return OAuthToken(**await _db(svc.exchange_code, client.client_id, authorization_code.code))
        except svc.OAuthRefused as e:
            raise TokenError(error="invalid_grant", error_description=str(e))

    async def load_refresh_token(self, client, refresh_token: str) -> RefreshToken | None:
        d = await _db(svc.load_refresh, client.client_id, refresh_token)
        return RefreshToken(**d) if d else None

    async def exchange_refresh_token(self, client, refresh_token: RefreshToken, scopes: list[str]) -> OAuthToken:
        try:
            return OAuthToken(**await _db(svc.exchange_refresh, client.client_id, refresh_token.token, scopes))
        except svc.OAuthRefused as e:
            raise TokenError(error=e.code if e.code == "invalid_scope" else "invalid_grant", error_description=str(e))

    async def load_access_token(self, token: str) -> AccessToken | None:
        d = await _db(svc.verify, token)
        if not d:
            return None
        return AccessToken(token=token, client_id=d["client_id"], scopes=d["scopes"], expires_at=d["expires_at"],
                           resource=d["resource"], subject=str(d["employee_id"]),
                           claims={"employee_id": d["employee_id"], "sid": d.get("sid"), "app": d.get("app_name")})

    async def revoke_token(self, token) -> None:
        await _db(svc.revoke, token.token)


# ─────────────────────────────────────────────────────────────── the guard

_calls: dict[str, deque] = defaultdict(deque)
_calls_lock = threading.Lock()


def _too_many(key: str) -> bool:
    limit, t = settings.MCP_CLIENT_CALLS_PER_MINUTE, time.monotonic()
    with _calls_lock:
        q = _calls[key]
        while q and t - q[0] > 60:
            q.popleft()
        if len(q) >= limit:
            return True
        q.append(t)
        return False


def who() -> dict | None:
    """The caller of this MCP request: {employee_id, client_id, scopes, sid, internal, app}."""
    at = get_access_token()
    if at is None or not at.claims:
        return None
    return {"employee_id": at.claims["employee_id"], "client_id": at.client_id, "scopes": list(at.scopes or []),
            "sid": at.claims.get("sid"), "app": at.claims.get("app"), "internal": at.client_id == svc.INTERNAL_CLIENT}


def _user(employee_id: int):
    from app.models.employee import Employee
    db = SessionLocal()
    try:
        return db.get(Employee, employee_id)
    finally:
        db.close()


def may_use(caller: dict, user, name: str, policy: str) -> str | None:
    """None when the caller may use the tool, else why not."""
    if policy == "blocked":
        return "deleting is not possible from an AI app; use the HRMS page"
    if policy == "write" and svc.WRITE not in caller["scopes"]:
        return "this app may only read; HR can allow changes for it (Integrations → AI apps)"
    if not caller["internal"]:
        from app.ai.agent import allowed_for
        if user is None or not allowed_for(user, {"name": name, "policy": policy}):
            return "not available for your role"
    return None


class McpGuard(Middleware):
    async def on_list_tools(self, context, call_next):
        tools = await call_next(context)
        caller = who()
        if caller is None:
            return tools
        from app.mcp.policy import policy_of
        user = await anyio.to_thread.run_sync(_user, caller["employee_id"])
        return [t for t in tools if may_use(caller, user, t.name, policy_of(t.name)) is None]

    async def on_call_tool(self, context, call_next):
        caller = who()
        if caller is None:
            return await call_next(context)
        from app.mcp.policy import policy_of
        name = context.message.name
        user = await anyio.to_thread.run_sync(_user, caller["employee_id"])
        why = may_use(caller, user, name, policy_of(name))
        if not caller["internal"] and why is None and _too_many(f"{caller['client_id']}:{caller['employee_id']}"):
            why = "too many calls from this app; wait a minute"
        args = context.message.arguments or {}
        if why:
            if not caller["internal"]:
                await anyio.to_thread.run_sync(_audit, caller, name, args, why, 0, False)
            raise ToolError(why)
        if caller["internal"]:
            return await call_next(context)
        t0, ok = time.monotonic(), False
        try:
            result = await call_next(context)
            ok = not getattr(result, "is_error", False)
            return result
        finally:
            await anyio.to_thread.run_sync(_audit, caller, name, args, None, round((time.monotonic() - t0) * 1000), ok)


def _audit(caller: dict, name: str, args: dict, refused: str | None, ms: int, ok: bool):
    """An outside app's tool call: the audit log and an AI-4 trace (with its time)."""
    from app.ai import tracing
    from app.ai.agent import redact
    from app.services.audit_service import log_action
    db = SessionLocal()
    try:
        log_action(db, "mcp_tool_called", caller["employee_id"],
                   {"tool": name, "args": redact(args), "client_id": caller["client_id"], "app": caller.get("app"),
                    "refused": refused, "ms": ms, "ok": ok}, status="failure" if refused or not ok else "success")
        tracing.record_mcp(db, caller["employee_id"], caller["client_id"], name, redact(args), ms, ok, refused)
    finally:
        db.close()
