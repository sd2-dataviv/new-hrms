"""
Phase 10 A: one error format for the whole API, and a request id on every call.

Every error answers RFC 9457 "problem details" (application/problem+json):

    {"type": "/errors/not_found", "title": "Not found", "status": 404, "code": "not_found",
     "detail": "Employee not found",            <- unchanged: what the API always said
     "errors": [{"field": "email", "message": "..."}],   (validation only)
     "request_id": "7f3a9c2e1b4d", "instance": "/api/employees/42"}

`detail` keeps its old value and shape (text, a validation list or an object), so
nothing that reads it breaks. `code` is stable for programs; `request_id` is shown
to the user as "Reference: ..." and is in the server log next to the error.

  RequestIdMiddleware   X-Request-ID in (if sane) or a new one; echoed on every response
  AppError              raise AppError(409, "...", code="edit_conflict") for a specific code
  install(app)          the exception handlers
"""
from __future__ import annotations

import contextvars
import logging
import re
import uuid

from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

log = logging.getLogger("hrms.errors")
request_id_var: contextvars.ContextVar[str] = contextvars.ContextVar("request_id", default="-")
_SANE = re.compile(r"^[A-Za-z0-9._-]{6,64}$")

CODES = {400: ("bad_request", "Bad request"), 401: ("unauthenticated", "Sign in again"),
         403: ("forbidden", "Not allowed"), 404: ("not_found", "Not found"), 405: ("method_not_allowed", "Not allowed"),
         409: ("conflict", "Conflict"), 410: ("gone", "No longer available"),
         412: ("precondition_failed", "Changed by someone else"), 413: ("too_large", "Too large"),
         415: ("unsupported_media_type", "Unsupported file"), 423: ("account_locked", "Account locked"), 422: ("validation_error", "Check the highlighted fields"),
         429: ("rate_limited", "Too many requests"), 500: ("internal_error", "Something went wrong"),
         502: ("bad_gateway", "A connected service did not answer"),
         503: ("unavailable", "Temporarily unavailable"), 504: ("timeout", "A connected service timed out")}
# Well-known details that deserve their own code (the UI reacts to them)
DETAIL_CODES = {"change your password first": "password_change_required",
                "this portal is for the hr team": "hr_only_portal",
                "could not validate credentials": "session_expired"}


class AppError(StarletteHTTPException):
    """An HTTP error with a specific, stable code."""

    def __init__(self, status_code: int, detail, code: str, headers: dict | None = None):
        super().__init__(status_code=status_code, detail=detail, headers=headers)
        self.code = code


def current_request_id() -> str:
    return request_id_var.get()


class RequestIdMiddleware:
    """Pure ASGI (no BaseHTTPMiddleware): cheap, and safe with streaming responses."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        incoming = dict(scope.get("headers") or []).get(b"x-request-id", b"").decode("latin-1")
        rid = incoming if _SANE.match(incoming or "") else uuid.uuid4().hex[:16]
        token = request_id_var.set(rid)
        scope.setdefault("state", {})["request_id"] = rid

        async def send_with_id(message):
            if message["type"] == "http.response.start":
                headers = [h for h in message.get("headers", []) if h[0].lower() != b"x-request-id"]
                headers.append((b"x-request-id", rid.encode()))
                message = {**message, "headers": headers}
            await send(message)
        try:
            await self.app(scope, receive, send_with_id)
        finally:
            request_id_var.reset(token)


def _code_for(status: int, detail) -> str:
    text = (detail if isinstance(detail, str) else (detail or {}).get("message", "") if isinstance(detail, dict) else "")
    for start, code in DETAIL_CODES.items():
        if text.lower().startswith(start):
            return code
    return CODES.get(status, ("error", "Error"))[0]


def _rid(request: Request) -> str:
    """The request's id: from the scope (it outlives the middleware, for the 500 handler) or the context."""
    return getattr(request.state, "request_id", None) or current_request_id()


def problem(request: Request, status: int, detail, code: str | None = None, errors: list | None = None,
            headers: dict | None = None) -> JSONResponse:
    code = code or _code_for(status, detail)
    rid = _rid(request)
    body = {"type": f"/errors/{code}", "title": CODES.get(status, (code, "Error"))[1], "status": status, "code": code,
            "detail": jsonable_encoder(detail), "request_id": rid, "instance": request.url.path}
    if errors:
        body["errors"] = errors
    # The 500 handler runs outside the request-id middleware, so the header is set here too
    return JSONResponse(body, status_code=status, headers={**(headers or {}), "X-Request-ID": rid},
                        media_type="application/problem+json")


def _field_errors(exc) -> list[dict]:
    """[{field, message}] from a validation error, or from a handler's own
    HTTPException(422, [{"loc": [...], "msg": ...}]) (e.g. custom fields)."""
    items = exc.errors() if isinstance(exc, RequestValidationError) else exc
    out = []
    for e in items:
        if not isinstance(e, dict):
            continue
        loc = [str(p) for p in e.get("loc", []) if p not in ("body", "query", "path", "header", "form")]
        out.append({"field": ".".join(loc) or None,
                    "message": str(e.get("msg", "")).replace("Value error, ", "")})
    return out


def install(app: FastAPI) -> None:
    @app.exception_handler(StarletteHTTPException)
    async def http_error(request: Request, exc: StarletteHTTPException):
        if exc.status_code >= 500:
            log.error("HTTP %s on %s %s [request %s]: %s", exc.status_code, request.method, request.url.path,
                      _rid(request), exc.detail)
        errors = _field_errors(exc.detail) if exc.status_code == 422 and isinstance(exc.detail, list) else None
        return problem(request, exc.status_code, exc.detail, getattr(exc, "code", None),
                       errors=errors or None, headers=getattr(exc, "headers", None))

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError):
        return problem(request, 422, jsonable_encoder(exc.errors()), "validation_error", errors=_field_errors(exc))

    @app.exception_handler(Exception)
    async def unexpected(request: Request, exc: Exception):
        rid = _rid(request)
        log.exception("Unhandled error on %s %s [request %s]", request.method, request.url.path, rid)
        try:        # Go-live Stage 4: recorded and alerted (throttled); only the path, the reference, the error type
            from app.services import monitoring
            monitoring.server_error(request.url.path, rid, exc)
        except Exception:  # noqa: BLE001
            pass
        return problem(request, 500, "Something went wrong on our side. Please try again; if it keeps happening, "
                                     f"tell HR support the reference {rid}.", "internal_error")


def rate_limited(request: Request, exc) -> JSONResponse:
    """slowapi's RateLimitExceeded, as a problem with Retry-After."""
    retry = 60
    try:
        retry = int(getattr(exc, "limit", None).limit.get_expiry())
    except Exception:  # noqa: BLE001
        pass
    return problem(request, 429, f"Too many requests: {getattr(exc, 'detail', '')}. Wait a moment and try again.",
                   "rate_limited", headers={"Retry-After": str(retry)})
