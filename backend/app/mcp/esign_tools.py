"""Roadmap 28 R: documents to sign (NDA, contract, service agreement) as MCP tools: HR's requests and their state,
a person's own documents to sign, and a reminder to whoever still has to sign. The caller's token: the pages'
permissions apply (HR all, a manager their team's, everyone their own)."""
from fastmcp import Context

from app.mcp.helpers import _error, _ok
from app.mcp.pay_tools import _call, _get
from app.mcp.policy import annotations_for
from app.mcp.server import mcp


def _short(r: dict) -> dict:
    return {k: r.get(k) for k in ("id", "number", "title", "kind_label", "status", "signed", "to_sign", "sent_at",
                                  "expires_at", "completed_at")} | {
        "waiting_for": [s["name"] for s in r.get("signers", []) if s.get("status") == "waiting"]}


@mcp.tool(annotations=annotations_for("list_sign_requests"))
async def list_sign_requests(ctx: Context, status: str | None = None, kind: str | None = None, q: str | None = None,
                             department: str | None = None):
    """Documents sent to be signed electronically (NDAs, contracts, service agreements): who has signed and who
    is still to sign. HR sees all; a manager sees their team's.

    Args:
        status: "open" (waiting for signatures), "completed", "declined", "expired", "cancelled" or "draft".
        kind: "nda", "contract", "service_agreement", "consultant_agreement", "addendum" or "other".
        q: Part of the title or a signer's name (not a department: use `department`).
        department: Only requests sent to people of this department, e.g. "Engineering".
    """
    try:
        data = await _call(ctx, "GET", "/agreements", params={k: v for k, v in
                                                               {"status": status, "kind": kind, "q": q}.items() if v})
        rows = data.get("items", [])
        if department:
            people = await _call(ctx, "GET", "/employees")
            people = people if isinstance(people, list) else people.get("items", [])
            ids = {p["id"] for p in people if (p.get("department") or "").strip().lower() == department.strip().lower()}
            rows = [r for r in rows if any(s.get("employee_id") in ids and s.get("party") != "company"
                                           for s in r.get("signers", []))]
        items = [_short(r) for r in rows]
        if not items:                                   # say it plainly: nothing matched is not "nobody signed"
            return _ok([], message="No signing request matches these filters, so nothing can be said about who "
                                   "signed. Try without a filter, or with department / status.")
        return _ok(items, message=f"{len(items)} request(s); 'waiting_for' lists who has not signed yet")
    except Exception as exc:
        return _error(exc)


@mcp.tool(annotations=annotations_for("get_sign_request"))
async def get_sign_request(request_id: int, ctx: Context):
    """One signing request: the document, each signer and their state, and what happened when.

    Args:
        request_id: The request's numeric id (SR-0007 is 7; from list_sign_requests).
    """
    return await _get(ctx, f"/agreements/{request_id}", hint="Invalid request id. Use list_sign_requests().")


@mcp.tool(annotations=annotations_for("list_my_documents_to_sign"))
async def list_my_documents_to_sign(ctx: Context):
    """My own documents to sign (an NDA, a contract, an addendum ...) and the ones I signed. They are signed in
    the app under My documents → To sign."""
    try:
        data = await _call(ctx, "GET", "/agreements/mine/list")
        pick = lambda i: {"title": i["request"]["title"], "number": i["request"]["number"], "status": i["status"],
                          "can_sign": i["can_sign"], "signed_at": i.get("signed_at")}  # noqa: E731
        out = {"to_sign": [pick(i) for i in data.get("to_sign", [])], "others": [pick(i) for i in data.get("others", [])]}
        return _ok(out, message=f"{len(out['to_sign'])} to sign (open My documents → To sign)")
    except Exception as exc:
        return _error(exc)


@mcp.tool(annotations=annotations_for("send_sign_reminder"))
async def send_sign_reminder(request_id: int, ctx: Context):
    """Remind everyone who still has to sign a request (by WhatsApp / SMS / email, or in the app). HR only.

    Args:
        request_id: The request's numeric id (from list_sign_requests).
    """
    try:
        data = await _call(ctx, "POST", f"/agreements/{request_id}/remind")
        return _ok(data, message=f"Reminded {data.get('reminded', 0)} person(s)")
    except Exception as exc:
        return _error(exc, hint_on_404="Invalid request id. Use list_sign_requests().")
