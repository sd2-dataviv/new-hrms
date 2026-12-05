"""What each MCP tool may do from an AI assistant (AI-1, 2026-11-24).

  read     runs at once (get_, list_, search_, preview_, verify_)
  write    changes data: the HRMS AI Assistant asks the person to approve it first
  blocked  never from an assistant (deletes, revoking a document): use the HRMS pages

Sent to every MCP client as the standard tool annotations (readOnlyHint / destructiveHint), so other
clients (Claude Desktop, ...) can ask before a change too.
"""
from mcp.types import ToolAnnotations

READ_PREFIXES = ("get_", "list_", "search_", "preview_", "verify_")
BLOCKED = {"delete_employee", "delete_department", "delete_task", "delete_hr_policy", "revoke_document"}


def policy_of(name: str) -> str:
    if name in BLOCKED or name.startswith("delete_"):
        return "blocked"
    if name.startswith(READ_PREFIXES):
        return "read"
    return "write"


def annotations_for(name: str) -> ToolAnnotations:
    p = policy_of(name)
    from app.mcp.titles import title_of
    return ToolAnnotations(title=title_of(name), readOnlyHint=p == "read",
                           destructiveHint=p == "blocked", openWorldHint=False)


def policy_from_annotations(annotations) -> str:
    """The policy back from a tool's annotations, as an MCP client sees them."""
    if annotations is None:
        return "write"                       # unlabelled: ask first
    if getattr(annotations, "destructiveHint", False):
        return "blocked"
    return "read" if getattr(annotations, "readOnlyHint", False) else "write"
