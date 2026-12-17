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
                if scope.get("path", "").startswith("/api") and not any(h[0].lower() == b"cache-control" for h in headers):
                    headers.append((b"cache-control", b"no-store, private"))       # 48: nothing kept by the browser
                message = {**message, "headers": headers}
            await send(message)
        try:
            await self.app(scope, receive, send_with_id)
        finally:
            request_id_var.reset(token)


_NON_FINITE_KEY = re.compile(rb'"([^"\\]{1,80})"\s*:\s*(?:-?Infinity|NaN)\b')


class _NonFinite(ValueError):
    pass


def _refuse_constant(name):
    raise _NonFinite(name)


def non_finite_field(body: bytes) -> str | None:
    """The field holding a bare NaN / Infinity in a JSON body ("" if not found by name), else None."""
    if b"NaN" not in body and b"Infinity" not in body:
        return None
    import json
    try:
        json.loads(body, parse_constant=_refuse_constant)
    except _NonFinite:
        m = _NON_FINITE_KEY.search(body)
        return m.group(1).decode("utf-8", "replace") if m else ""
    except ValueError:
        return None
    return None


class NonFiniteJsonGuard:
    """Python's JSON reader takes NaN / Infinity, which then break every response: refuse them with a 422."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope.get("method") not in ("POST", "PUT", "PATCH"):
            return await self.app(scope, receive, send)
        ctype = dict(scope.get("headers") or []).get(b"content-type", b"").lower()
        if b"json" not in ctype:
            return await self.app(scope, receive, send)
        chunks, more = [], True
        while more:
            msg = await receive()
            if msg["type"] != "http.request":
                return await self.app(scope, receive, send)
            chunks.append(msg.get("body", b""))
            more = msg.get("more_body", False)
        body = b"".join(chunks)
        field = non_finite_field(body)
        if field is not None:
            words = "Enter a real number (NaN and Infinity are not allowed)"
            resp = problem(Request(scope), 422, [{"loc": ["body", *([field] if field else [])], "msg": words,
                                                  "type": "value_error"}], "validation_error",
                           errors=[{"field": field or None, "message": words}])
            return await resp(scope, receive, send)
        done = False

        async def replay():
            nonlocal done
            if not done:
                done = True
                return {"type": "http.request", "body": body, "more_body": False}
            return await receive()
        await self.app(scope, replay, send)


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


_DB_REFUSED = {   # pgcode / SQLite text -> status, code, words
    "23503": (422, "bad_reference", "Something this refers to does not exist. Check the ids sent."),
    "23505": (409, "already_exists", "This already exists."),
    "23502": (422, "missing_value", "A required value is missing."),
    "23514": (422, "value_not_allowed", "A value is not allowed."),
}
_SQLITE = {"FOREIGN KEY": "23503", "UNIQUE": "23505", "NOT NULL": "23502", "CHECK": "23514"}


def known_db_error(exc: Exception) -> tuple[int, str, str] | None:
    """Input the database refused (a 4xx), or a full connection pool (503); None for a real fault."""
    from sqlalchemy.exc import IntegrityError, TimeoutError as PoolTimeout
    text = f"{exc} {getattr(exc, 'orig', '') or ''}"
    if "cannot contain NUL" in text:
        return 400, "bad_characters", "The request has a character that is not allowed (NUL)."
    if getattr(getattr(exc, "orig", None), "pgcode", None) == "22001" or "value too long" in text:   # 37 B3
        return 422, "too_long", "A value is longer than allowed. Shorten it and try again."
    from sqlalchemy.exc import DBAPIError
    pgcode = getattr(getattr(exc, "orig", None), "pgcode", None) if isinstance(exc, DBAPIError) else None
    if pgcode == "22003":                                  # a number too large for its column
        return 422, "out_of_range", "A number is too large. Check the numbers and try again."
    if pgcode in ("22P02", "22007", "22008"):              # e.g. NaN in a JSON value, a bad date
        return 422, "bad_value", "A value is not in the right format. Check it and try again."
    if pgcode in ("2201W", "2201X"):                       # a negative page size or offset
        return 422, "bad_paging", "The page size and offset must be 0 or more."
    if isinstance(exc, IntegrityError):
        pg = getattr(exc.orig, "pgcode", None) or next((c for k, c in _SQLITE.items() if f"{k} constraint" in text), None)
        return _DB_REFUSED.get(pg)
    if isinstance(exc, PoolTimeout):
        return 503, "busy", "The server is busy right now. Please try again in a moment."
    return None


async def unexpected(request: Request, exc: Exception):
    rid = _rid(request)
    known = known_db_error(exc)
    if known and known[0] < 500:
        log.warning("%s on %s %s [request %s]: %s", known[1], request.method, request.url.path, rid,
                    type(exc).__name__)
        return problem(request, known[0], known[2], known[1])
    log.exception("Unhandled error on %s %s [request %s]", request.method, request.url.path, rid)
    try:        # Go-live Stage 4: recorded and alerted (throttled); only the path, the reference, the error type
        from app.services import monitoring
        monitoring.server_error(request.url.path, rid, exc)
    except Exception:  # noqa: BLE001
        pass
    if known:
        return problem(request, known[0], known[2], known[1], headers={"Retry-After": "5"})
    return problem(request, 500, "Something went wrong on our side. Please try again; if it keeps happening, "
                                 f"tell HR support the reference {rid}.", "internal_error")


class CatchAll:
    """An unexpected error answered inside the app. Starlette's own 500 handler raises the error again after
    answering, and the server then drops the connection: other calls sharing it (through nginx, Cloudflare)
    failed too ("the origin returned an invalid or incomplete response")."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        started = False

        async def watch(message):
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
            await send(message)
        try:
            await self.app(scope, receive, watch)
        except Exception as exc:  # noqa: BLE001
            if started:                                    # half an answer sent: nothing better to do
                raise
            resp = await unexpected(Request(scope, receive), exc)
            await resp(scope, receive, send)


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
        # 2026-12-08 sweep: never echo what was sent (a password, a token); nothing reads it
        items = [{k: v for k, v in e.items() if k != "input"} if isinstance(e, dict) else e for e in exc.errors()]
        return problem(request, 422, jsonable_encoder(items), "validation_error", errors=_field_errors(exc))

    app.add_exception_handler(Exception, unexpected)       # what CatchAll can't answer (a middleware's own error)
    app.add_middleware(CatchAll)                           # installed first: the innermost, next to the routes


def rate_limited(request: Request, exc) -> JSONResponse:
    """slowapi's RateLimitExceeded, as a problem with Retry-After."""
    retry = 60
    try:
        retry = int(getattr(exc, "limit", None).limit.get_expiry())
    except Exception:  # noqa: BLE001
        pass
    return problem(request, 429, f"Too many requests: {getattr(exc, 'detail', '')}. Wait a moment and try again.",
                   "rate_limited", headers={"Retry-After": str(retry)})
