"""34 D: refuses calls the cloud plan does not allow (a module off, read-only, suspended). Standalone: a no-op."""
import json

from starlette.concurrency import run_in_threadpool

from app.services import cloud_plan

TITLES = {"module_off": "Not in your plan", "plan_read_only": "Read-only", "plan_suspended": "Account suspended"}


class PlanGateMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        path = scope.get("path") or ""
        if not (path.startswith("/api/") or path.startswith("/mcp") or path.startswith("/iclock")):
            return await self.app(scope, receive, send)
        p = await run_in_threadpool(cloud_plan.plan)
        refusal = cloud_plan.gate(scope.get("method") or "GET", path, p)
        if refusal is None:
            return await self.app(scope, receive, send)
        status, text, code = refusal
        title = TITLES.get(code, "Not allowed")
        body = json.dumps({"type": f"/errors/{code}", "title": title, "status": status, "code": code,
                           "detail": text, "instance": path}).encode()
        await send({"type": "http.response.start", "status": status,
                    "headers": [(b"content-type", b"application/problem+json"),
                                (b"content-length", str(len(body)).encode())]})
        await send({"type": "http.response.body", "body": body})
