"""Plan G: the page a question is asked from (the AI panel on pages).

  resolve(db, user, page)   the person's own page for the address they are on, with what they have open there
  block(page)               what the model is told about it
  tools(page)               the tools that matter on that page, in the space the person is in
  hint(page)                for a page without such a list: words that bring its tools

The address is checked against the person's own pages (services/app_map.py); anything else is dropped.
The open record is data for the model, never a grant: what it may read is decided by the person's access.
"""
from __future__ import annotations

import re

from app.services import app_map

KINDS = {"employee": "employee", "payroll_month": "payroll month", "policy": "HR policy", "vacancy": "vacancy",
         "applicant": "applicant", "leave_request": "leave request"}
SPACES = ("me", "manage")
HOME = "/dashboard"                    # the address "/" shows it
LABEL_CHARS = 80
HINT_WORDS = 8
_ID = re.compile(r"[A-Za-z0-9_.:-]{1,40}")

# The tools that matter on a page: (the person's own, their work for others). Each person is offered only
# the ones their role has (agent.allowed_for), so one list serves an employee, a manager and HR.
TOOLS = {
    "/dashboard": (("get_my_summary", "get_my_tasks", "get_leave_balance"),
                   ("get_analytics_dashboard", "get_pending_leaves", "get_attrition_report", "get_team_summary")),
    "/inbox": (("get_my_tasks", "list_my_documents_to_sign", "get_my_notifications"),
               ("get_pending_leaves", "list_corrections", "list_expense_claims", "list_agent_items")),
    "/payroll": (("get_my_payslips", "get_my_salary_structure", "list_my_tax_certificates"),
                 ("list_payroll_runs", "get_payroll_history", "list_salary_holds")),
    "/tax": (("get_my_tax", "list_my_tax_certificates", "get_my_payslips"), ()),
    "/leaves": (("get_leave_balance", "get_my_leave", "list_leave_types"),
                ("get_pending_leaves", "get_org_leave", "get_team_pending_leaves")),
    "/attendance": (("get_my_attendance", "get_my_summary", "list_corrections"),
                    ("get_team_attendance", "get_today_attendance", "get_timeguard_exceptions")),
    "/timesheets": ((), ("get_timesheet_status", "list_corrections", "get_team_attendance")),
    "/expenses": (("list_expense_claims", "get_expense_claim", "search_hr_policies"), ()),
    "/hr-policies": (("search_hr_policies",), ()),
    "/help": (("list_help_tickets", "list_help_categories", "search_app_pages"), ()),
    "/performance": (("get_my_goals", "get_my_summary", "get_my_trend"),
                     ("get_team_goals", "list_goals", "get_team_summary")),
    "/hiring": ((), ("list_open_vacancies", "list_applicants_by_stage", "get_hiring_funnel")),
    "/employees": ((), ("list_employees", "get_employee", "get_job_change_history")),
    "/analytics": ((), ("get_analytics_dashboard", "get_attrition_report", "get_org_headcount")),
    "/reports": ((), ("get_monthly_attendance_report", "get_overtime_summary", "search_app_pages")),
    "/compliance": ((), ("list_statutory_dues", "get_dues_due_soon")),
    "/exits": (("get_my_exit",), ("list_exits",)),
}
_NOISE = re.compile(r"[\x00-\x1f\x7f<>\"`{}\[\]]+")


def _line(text, limit: int) -> str:
    """One plain line: no control characters and nothing that could close our quotes."""
    return re.sub(r"\s+", " ", _NOISE.sub(" ", str(text or ""))).strip()[:limit]


def _record(given) -> dict | None:
    if not isinstance(given, dict) or given.get("kind") not in KINDS:
        return None
    rid, label = str(given.get("id") or "").strip(), _line(given.get("label"), LABEL_CHARS)
    if not _ID.fullmatch(rid):
        rid = ""
    if not rid and not label:
        return None
    return {"kind": given["kind"], "id": rid, "label": label}


def resolve(db, user, page) -> dict | None:
    """{"path", "label", "where", "what", "words", "space", "record"} for one of the person's own pages,
    else None. "/employees/12" is the Employees page; a page in both spaces takes the place of `space`."""
    if not isinstance(page, dict):
        return None
    path = str(page.get("path") or "").split("?")[0].split("#")[0]
    if not path.startswith("/") or len(path) > 200:
        return None
    path = path.rstrip("/") or HOME
    own = {p["path"]: p for p in app_map.pages_for(db, user, both=True) if "?" not in p["path"]}
    hit = own.get(path)
    if hit is None:
        above = [p for p in own if path.startswith(p + "/")]
        hit = own[max(above, key=len)] if above else None
    if hit is None:
        return None
    space = page.get("space") if page.get("space") in SPACES else None
    if space == "manage" and not hit.get("manage"):
        space = None
    return {"path": hit["path"], "label": hit["label"], "what": hit["what"], "words": list(hit["words"]),
            "where": hit["manage"] if space == "manage" else hit["where"], "space": space,
            "record": _record(page.get("record"))}


def block(page: dict | None) -> str:
    if not page:
        return ""
    # what the page is for stands in the list above it ("Where things are"): the agent puts the page there
    lines = [f'\nWhere the person is now: the page "{page["label"]}" (menu: {page["where"]}). '
             "They are already on it: do not tell them to open it."]
    if page.get("space") == "manage":
        lines.append("They are in the Manage space: the question is about their work for other people, "
                     'unless they say "my".')
    elif page.get("space") == "me":
        lines.append("They are in My Space: the question is about their own records, unless they name someone.")
    rec = page.get("record")
    if rec:
        name = f' "{rec["label"]}"' if rec["label"] else ""
        rid = f' (id {rec["id"]})' if rec["id"] else ""
        lines.append(f'Open on that page: {KINDS[rec["kind"]]}{name}{rid}. "This", "it" and "here" mean that. '
                     "It is only what the page shows: read it with your tools before you say anything about it.")
    return "\n".join(lines) + "\n"


def tools(page: dict | None) -> list[str]:
    if not page:
        return []
    mine, work = TOOLS.get(page["path"], ((), ()))
    if page.get("space") == "manage":
        return [*work] or [*mine]
    if page.get("space") == "me":
        return [*mine] or [*work]
    return [*mine, *work]                       # one space: the role decides which of them the person has


def hint(page: dict | None) -> str:
    if not page:
        return ""
    return " ".join([page["label"], *page.get("words", [])[:HINT_WORDS]])
