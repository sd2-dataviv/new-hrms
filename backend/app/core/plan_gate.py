"""34 D: refuses calls the cloud plan does not allow (a module off, read-only, suspended). Standalone: a no-op.
50 E: also a module the system root switched off in every company."""
import json

from starlette.concurrency import run_in_threadpool

from app.services import cloud_plan, company_kind

TITLES = {"module_off": "Not in your plan", "plan_read_only": "Read-only", "plan_suspended": "Account suspended",
          "module_off_company": "Switched Off"}


def refusal(method: str, path: str) -> tuple[int, str, str] | None:
    return cloud_plan.gate(method, path, cloud_plan.plan()) or company_kind.gate(path)


class PlanGateMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        path = scope.get("path") or ""
        if not (path.startswith("/api/") or path.startswith("/mcp") or path.startswith("/iclock")):
            return await self.app(scope, receive, send)
        refused = await run_in_threadpool(refusal, scope.get("method") or "GET", path)
        if refused is None:
            return await self.app(scope, receive, send)
        status, text, code = refused
        title = TITLES.get(code, "Not allowed")
        body = json.dumps({"type": f"/errors/{code}", "title": title, "status": status, "code": code,
                           "detail": text, "instance": path}).encode()
        await send({"type": "http.response.start", "status": status,
                    "headers": [(b"content-type", b"application/problem+json"),
                                (b"content-length", str(len(body)).encode())]})
        await send({"type": "http.response.body", "body": body})
