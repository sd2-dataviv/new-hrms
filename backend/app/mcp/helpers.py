import re

from fastmcp import Context




def _get_access_token(ctx: Context) -> str:
    """A 5-minute HR API token for the person behind this MCP request (AI-3).

    /mcp takes an OAuth token of an outside app or the AI Assistant's own token, neither of which the HR API
    accepts; the call goes on with a fresh HR token for that person, so with exactly their permissions.
    """
    from app.mcp.auth import who
    from app.services.mcp_oauth import hr_token
    caller = who()
    if caller is None:
        raise PermissionError("not signed in")
    return hr_token(caller["employee_id"], caller.get("sid"), caller["client_id"])


def _ok(data, message: str = "Success", status_code: int = 200):
    return {
        "message": message,
        "status": "SUCCESS",
        "data": data,
        "status_code": status_code,
    }


def _error(exc: Exception, hint_on_404: str = ""):
    """Turn an httpx/API exception into the standard error envelope.

    The client raises `API error <code> ...`; we parse the code back out so
    the model can distinguish a 403 (not allowed) from a 404 (bad id) etc.
    """
    text = str(exc)
    match = re.search(r"API error (\d+)", text)
    status_code = int(match.group(1)) if match else 500
    if status_code == 404 and hint_on_404:
        text = f"{text} — {hint_on_404}"
    return {
        "message": text,
        "status": "NOT_FOUND" if status_code == 404 else "ERROR",
        "data": None,
        "status_code": status_code,
    }
