"""Roadmap 29 G: hiring as MCP tools for the HR assistant: open vacancies, applicants by stage, the talent pool,
the interview schedule and the hiring funnel. Read-only; HR roles only (not in the employee / manager sets).
Thin wrappers over the HRMS API with the caller's token, so the pages' permissions apply."""
from datetime import date, timedelta

from fastmcp import Context

from app.mcp.helpers import _error, _get_access_token, _ok
from app.mcp.hr_client import client
from app.mcp.policy import annotations_for
from app.mcp.server import mcp

STAGES = ("applied", "screening", "hr_review", "shortlisted", "interview", "selected", "rejected", "withdrawn",
          "on_hold")


def _token(ctx: Context) -> str:
    return _get_access_token(ctx)


def _items(data) -> list:
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        for k in ("items", "rows", "results", "applicants", "vacancies", "interviews"):
            if isinstance(data.get(k), list):
                return data[k]
    return []


def _pick(row: dict, keys: tuple) -> dict:
    out = {k: row[k] for k in keys if k in row}
    return out or row


@mcp.tool(annotations=annotations_for("list_open_vacancies"))
async def list_open_vacancies(ctx: Context, q: str | None = None, location_id: int | None = None):
    """Open job vacancies (V-0003 …): title, site, openings, closing date and how many applied. HR only.

    Args:
        q: Part of the title, designation or code, e.g. "welder".
        location_id: Only this site's vacancies.
    """
    try:
        data = await client.list_vacancies(_token(ctx), {"status": "open", "q": q, "location_id": location_id})
        rows = [_pick(r, ("id", "code", "title", "designation", "site", "location", "location_id", "openings",
                          "status", "closes_on", "applicants", "counts", "hiring_manager")) for r in _items(data)]
        if not rows:
            return _ok([], message="No open vacancy matches")
        return _ok(rows, message=f"{len(rows)} open vacancy(ies)")
    except Exception as exc:
        return _error(exc)


@mcp.tool(annotations=annotations_for("list_applicants_by_stage"))
async def list_applicants_by_stage(ctx: Context, stage: str | None = None, vacancy_id: int | None = None,
                                   q: str | None = None, source: str | None = None):
    """Job applicants, by pipeline stage and vacancy: name, score, screening result, source. HR only.

    Args:
        stage: "applied", "screening", "hr_review", "shortlisted", "interview", "selected", "rejected",
            "withdrawn" or "on_hold". Empty: every stage. "Screened" applicants (passed the automatic screening,
            waiting for a person to shortlist) are "hr_review" with screening "passed".
        vacancy_id: The vacancy's numeric id (from list_open_vacancies).
        q: Part of a name, phone or e-mail.
        source: Where they came from, e.g. "naukri", "referral", "agency", "careers", "email".
    """
    if stage and stage not in STAGES:
        return _error(Exception(f"API error 422: stage is one of {', '.join(STAGES)}"))
    try:
        data = await client.list_applicants(_token(ctx), {"stage": stage, "vacancy_id": vacancy_id, "q": q,
                                                           "source": source})
        rows = _items(data)
        by = {}
        for r in rows:
            s = r.get("stage") or "-"
            by[s] = by.get(s, 0) + 1
        msg = f"{len(rows)} applicant(s)" + (": " + ", ".join(f"{k} {v}" for k, v in by.items()) if by else "")
        return _ok(rows, message=msg)
    except Exception as exc:
        return _error(exc, hint_on_404="Invalid vacancy id. Use list_open_vacancies().")


@mcp.tool(annotations=annotations_for("search_talent_pool"))
async def search_talent_pool(ctx: Context, vacancy_id: int | None = None, q: str | None = None,
                             location: str | None = None, min_experience: float | None = None,
                             skills: list[str] | None = None):
    """Find past applicants in the talent pool who fit a vacancy or a description (ranked, with why). Only people
    who agreed to be contacted are invited later. HR only.

    Args:
        vacancy_id: Find people like this vacancy (from list_open_vacancies).
        q: Free text, e.g. "CNC operator Fanuc Pune".
        location: A city or area.
        min_experience: Years of experience at least.
        skills: Skills to look for, e.g. ["welding", "TIG"].
    """
    body = {k: v for k, v in {"vacancy_id": vacancy_id, "q": q, "location": location,
                              "min_experience": min_experience, "skills": skills}.items() if v not in (None, "", [])}
    if not body:
        return _error(Exception("API error 422: give a vacancy_id or some words (q / skills) to search for"))
    try:
        data = await client.search_talent_pool(_token(ctx), body)
        rows = _items(data)
        return _ok(rows, message=f"{len(rows)} match(es) in the talent pool")
    except Exception as exc:
        return _error(exc, hint_on_404="Invalid vacancy id. Use list_open_vacancies().")


@mcp.tool(annotations=annotations_for("get_interview_schedule"))
async def get_interview_schedule(ctx: Context, from_date: str | None = None, to_date: str | None = None,
                                 mine: bool = False):
    """Interviews between two dates (default: today and the next 7 days): candidate, vacancy, round, time,
    interviewers, status. HR only.

    Args:
        from_date: YYYY-MM-DD (default today).
        to_date: YYYY-MM-DD (default 7 days after from_date).
        mine: Only interviews I am on.
    """
    try:
        start = date.fromisoformat(from_date) if from_date else date.today()
        end = date.fromisoformat(to_date) if to_date else start + timedelta(days=7)
    except ValueError:
        return _error(Exception("API error 422: dates as YYYY-MM-DD"))
    try:
        data = await client.list_interviews(_token(ctx), {"from": start.isoformat(), "to": end.isoformat(),
                                                          "mine": "true" if mine else None})
        rows = _items(data)
        return _ok(rows, message=f"{len(rows)} interview(s) from {start:%d %b} to {end:%d %b %Y}")
    except Exception as exc:
        return _error(exc)


@mcp.tool(annotations=annotations_for("get_hiring_funnel"))
async def get_hiring_funnel(ctx: Context, vacancy_id: int | None = None, from_date: str | None = None,
                            to_date: str | None = None):
    """The hiring funnel: applied → screened → interviewed → selected → joined, with the drop-off at each step,
    for one vacancy or all. HR only.

    Args:
        vacancy_id: One vacancy (from list_open_vacancies); empty: all.
        from_date: Applications from this day (YYYY-MM-DD).
        to_date: Applications up to this day (YYYY-MM-DD).
    """
    try:
        data = await client.hiring_report(_token(ctx), "funnel", {"vacancy_id": vacancy_id, "from": from_date,
                                                                  "to": to_date})
        steps = ((data or {}).get("summary") or {}).get("steps") or []
        msg = " → ".join(f"{s['step']} {s['count']}" for s in steps) or "No applications in this period"
        return _ok(data, message=msg)
    except Exception as exc:
        return _error(exc, hint_on_404="Invalid vacancy id. Use list_open_vacancies().")
