"""Which tools fit a question, by meaning (AI-2, 2026-11-24).

Each tool's name, description and a few example questions (English / Hindi / Hinglish) are embedded once
with AI_EMBED_MODEL (bge-m3 on the Ollama server) and kept in memory; each question is embedded and the
tools are ranked by cosine similarity. A tool the question's words also point to (agent.DOMAINS) gets a
small boost. When embeddings are off or slow (AI_EMBED_TIMEOUT_SECONDS), rank() returns None and the agent
uses the words alone.
"""
from __future__ import annotations

import hashlib
import math
import threading

from app.core.config import settings

EXAMPLES: dict[str, list[str]] = {
    "get_today_attendance": ["who is present today", "aaj kaun aaya hai", "today's attendance"],
    "get_daily_punches": ["aaj kaun late aaya", "check-in times of everyone on a day", "kal ki attendance dikhao"],
    "get_attendance_summary": ["Sahil ki attendance summary", "how many days was Ansh present"],
    "get_monthly_attendance_report": ["is mahine ki attendance report", "monthly attendance of Abhishek"],
    "get_my_attendance": ["meri attendance", "my check-in this week"],
    "get_camera_log": ["Sahil aaj kitni baar dikha", "which camera saw Ansh today", "camera log of today"],
    "get_recent_punches": ["abhi kaun aaya", "who left in the last hour", "pichhle ghante mein kaun gaya"],
    "list_cameras_status": ["kaun sa camera offline hai", "are the cameras working", "camera ki haalat"],
    "get_model_link_status": ["is the face model connected", "model link status", "face model juda hai kya"],
    "list_shifts": ["what shifts do we have", "night shift ka time kya hai"],
    "get_shift_roster": ["is hafte ka roster", "who works night shift this week"],
    "get_employee_shift": ["Ansh ki shift kya hai", "what is Sahil's shift tomorrow"],
    "assign_shift": ["Sahil ko kal se night shift do", "put Ansh on the general shift from Monday"],
    "get_timesheet_status": ["is mahine ki timesheet", "whose timesheet is not signed off"],
    "list_corrections": ["kiski correction pending hai", "pending attendance corrections"],
    "request_correction": ["meri kal ki check-in galat hai", "I forgot to punch out yesterday, fix it"],
    "approve_correction": ["Sahil ki correction approve karo", "approve correction 12"],
    "reject_correction": ["reject that correction request"],
    "get_timeguard_exceptions": ["is hafte ke attendance exceptions", "suspicious punches", "kaun geofence ke bahar tha"],
    "get_leave_balance": ["meri kitni chhutti bachi hai", "Ansh's leave balance"],
    "request_leave": ["mujhe kal chhutti chahiye", "apply sick leave for Friday"],
    "list_leave_types": ["kaun kaun si chhutti le sakta hoon", "how many days of maternity leave do I get"],
    "approve_leave": ["Sahil ki leave approve karo"],
    "get_pending_leaves": ["pending leave requests", "kiski chhutti pending hai"],
    "compute_payroll": ["is mahine ki salary calculate karo", "run payroll for November"],
    "get_payroll_record": ["Ansh ki salary slip", "what was Sahil paid last month"],
    "list_employees": ["list all employees", "kitne log kaam karte hain"],
    "get_employee": ["Sahil ki details", "Ansh ka email kya hai"],
    "create_employee": ["naya employee banao", "add a new joiner"],
    "update_employee": ["Ravi ka department Sales kar do", "change Ansh's designation"],
    "search_hr_policies": ["notice period kitna hai", "leave carry forward policy", "working hours rule"],
    "generate_document": ["Sahil ka experience letter banao", "offer letter for Ravi"],
    "get_attrition_report": ["attrition risk", "kaun chhod sakta hai"],
}

_vectors: dict[str, tuple[str, list[float]]] = {}       # tool name -> (text hash, vector)
_lock = threading.Lock()


def tool_text(t: dict) -> str:
    ex = "; ".join(EXAMPLES.get(t["name"], []))
    return f"{t['name'].replace('_', ' ')}: {t['description']}" + (f" Examples: {ex}" if ex else "")


def _client(db):
    from openai import OpenAI
    from app.services import ai_model
    cfg = ai_model.get_config(db)
    if not cfg["url"]:
        return None
    return OpenAI(base_url=f"{cfg['url']}/v1", api_key=cfg["api_key"] or "ollama", max_retries=0)


def _embed(client, texts: list[str], timeout: float) -> list[list[float]]:
    res = client.embeddings.create(model=settings.AI_EMBED_MODEL, input=texts, timeout=timeout)
    return [d.embedding for d in res.data]


def _cos(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    na, nb = math.sqrt(sum(x * x for x in a)), math.sqrt(sum(y * y for y in b))
    return dot / (na * nb) if na and nb else 0.0


def scores(db, tools: list[dict], question: str, client=None) -> dict[str, float] | None:
    """{tool name: similarity} for the question, or None when embeddings are unavailable."""
    if not settings.AI_EMBED_MODEL:
        return None
    try:
        client = client or _client(db)
        if client is None:
            return None
        missing = []
        with _lock:
            for t in tools:
                h = hashlib.sha256(tool_text(t).encode()).hexdigest()[:16]
                if _vectors.get(t["name"], ("",))[0] != h:
                    missing.append((t, h))
        if missing:                                       # once per tool (or when its text changes)
            vecs = _embed(client, [tool_text(t) for t, _ in missing], timeout=60)
            with _lock:
                for (t, h), v in zip(missing, vecs):
                    _vectors[t["name"]] = (h, v)
        q = _embed(client, [question], timeout=settings.AI_EMBED_TIMEOUT_SECONDS)[0]
        with _lock:
            return {t["name"]: _cos(q, _vectors[t["name"]][1]) for t in tools if t["name"] in _vectors}
    except Exception:                                     # noqa: BLE001 - routing must never stop an answer
        return None


def forget():
    with _lock:
        _vectors.clear()
