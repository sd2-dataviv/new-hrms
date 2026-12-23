"""AI-4 (2026-11-26): what each AI Assistant question did, and how the assistant is doing.

  t = Trace("ask", user.id, question)       steps: t.model_step(...), t.tool_step(...), t.say(text)
  t.finish(db)                              one row in ai_traces; never raises

Then for HR: insights() (questions a day, p50 / p95 time, errors, tools, approvals, 👍 / 👎, outside apps),
traces() / trace(), purge() (AI_TRACE_DAYS) and check_health() (the daily alert).
"""
from __future__ import annotations

import secrets
import time
from collections import Counter, defaultdict
from datetime import datetime, timedelta

from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.ai_trace import AiEvalCase, AiTrace

MAX_TEXT = 4000


def _pct(values: list[int], p: float) -> int:
    if not values:
        return 0
    v = sorted(values)
    return v[min(len(v) - 1, int(round(p * (len(v) - 1))))]


class Trace:
    def __init__(self, kind: str, employee_id: int | None, question: str | None = None, client_id: str | None = None,
                 parent_id: str | None = None):
        self.id = secrets.token_hex(16)
        self.kind, self.employee_id, self.question = kind, employee_id, question
        self.client_id, self.parent_id = client_id, parent_id
        self.started = datetime.utcnow()
        self.t0 = time.monotonic()
        self.steps: list[dict] = []
        self.parts: list[str] = []
        self.model = None
        self.offered: list[str] = []
        self.routing: dict = {}
        self.outcome, self.error, self.action_id = None, None, None
        self.input_tokens = self.output_tokens = 0
        self.done = False

    def _at(self) -> int:
        return round((time.monotonic() - self.t0) * 1000)

    def model_step(self, ms: int, ok: bool, usage: dict | None = None, finish: str | None = None, tools: int = 0,
                   calls: list | None = None, error: str | None = None):
        u = usage or {}
        self.input_tokens += int(u.get("input_tokens") or 0)
        self.output_tokens += int(u.get("output_tokens") or 0)
        self.steps.append({"kind": "model", "name": self.model, "at": self._at() - ms, "ms": ms, "ok": ok,
                           "gen_ai.usage.input_tokens": u.get("input_tokens"),
                           "gen_ai.usage.output_tokens": u.get("output_tokens"),
                           "finish": finish, "tools_offered": tools, "calls": calls or [], "error": error})

    def tool_step(self, name: str, ms: int, ok: bool, args: dict | None = None, message: str | None = None,
                  policy: str | None = None):
        self.steps.append({"kind": "tool", "name": name, "at": self._at() - ms, "ms": ms, "ok": ok, "args": args or {},
                           "policy": policy, "message": (message or "")[:300] or None})

    def say(self, text: str):
        self.parts.append(text)

    def end(self, outcome: str, error: str | None = None):
        if self.outcome is None or outcome in ("error", "timeout"):
            self.outcome, self.error = outcome, (error or None) and error[:300]

    def finish(self, db: Session, outcome: str | None = None):
        if self.done:
            return
        self.done = True
        try:
            db.rollback()
        except Exception:                        # noqa: BLE001
            pass
        try:
            db.add(AiTrace(id=self.id, kind=self.kind, employee_id=self.employee_id, client_id=self.client_id,
                           parent_id=self.parent_id, action_id=self.action_id,
                           question=(self.question or "")[:MAX_TEXT] or None,
                           answer=("".join(self.parts)[:MAX_TEXT] or None), model=self.model,
                           offered=self.offered, routing=self.routing, steps=self.steps,
                           outcome=self.outcome or outcome or "answered", error=self.error,
                           input_tokens=self.input_tokens, output_tokens=self.output_tokens, ms=self._at(),
                           started_at=self.started))
            db.commit()
        except Exception:                        # noqa: BLE001 - tracing must never break the chat
            db.rollback()


def record_mcp(db: Session, employee_id: int, client_id: str, tool: str, args: dict, ms: int, ok: bool,
               refused: str | None = None):
    """An outside app's tool call (AI-3) as a one-step trace."""
    t = Trace("mcp", employee_id, question=tool, client_id=client_id)
    t.tool_step(tool, ms, ok and not refused, args, refused)
    t.end("refused" if refused else ("answered" if ok else "error"), refused)
    t.t0 = time.monotonic() - ms / 1000
    t.finish(db)


# ─────────────────────────────────────────────────────────────── feedback

def rate(db: Session, employee_id: int, trace_id: str, rating: int, note: str | None) -> AiTrace | None:
    t = db.get(AiTrace, trace_id)
    if t is None or t.employee_id != employee_id or t.kind == "mcp" or rating not in (1, -1):
        return None
    t.rating, t.rating_note, t.rated_at = rating, (note or "").strip()[:500] or None, datetime.utcnow()
    db.commit()
    return t


# ─────────────────────────────────────────────────────────────── for HR

def _since(days: int) -> datetime:
    return datetime.utcnow() - timedelta(days=max(1, min(days, 90)))


def insights(db: Session, days: int = 7) -> dict:
    from app.models.ai_action import AiPendingAction
    rows = db.query(AiTrace).filter(AiTrace.started_at >= _since(days)).all()
    asks = [r for r in rows if r.kind in ("ask", "resume")]
    apps = [r for r in rows if r.kind == "mcp"]
    per_day: dict[str, Counter] = defaultdict(Counter)
    tools, tool_ms, tool_fail, people = Counter(), defaultdict(list), Counter(), set()
    turns_tool_failed = 0
    for r in asks:
        d = r.started_at.date().isoformat()
        per_day[d]["questions"] += 1
        per_day[d][r.outcome] += 1
        people.add(r.employee_id)
        failed_here = False
        for s in r.steps or []:
            if s.get("kind") == "tool":
                tools[s["name"]] += 1
                tool_ms[s["name"]].append(int(s.get("ms") or 0))
                if not s.get("ok"):
                    tool_fail[s["name"]] += 1
                    failed_here = True
        turns_tool_failed += failed_here
    n_tools, n_tool_fail = sum(tools.values()), sum(tool_fail.values())
    n = len([r for r in asks if r.kind == "ask"])
    outcomes = Counter(r.outcome for r in asks if r.kind == "ask")
    ms = [r.ms for r in asks if r.kind == "ask" and r.outcome in ("answered", "approval")]
    acts = db.query(AiPendingAction).filter(AiPendingAction.created_at >= _since(days)).all()
    app_use = defaultdict(lambda: {"calls": 0, "refused": 0, "people": set()})
    for r in apps:
        a = app_use[r.client_id]
        a["calls"] += 1
        a["refused"] += r.outcome == "refused"
        a["people"].add(r.employee_id)
    from app.models.oauth import OAuthClient
    names = {c.id: c.name for c in db.query(OAuthClient).filter(OAuthClient.id.in_(list(app_use) or [""])).all()}
    return {
        "days": days,
        "questions": n, "people": len(people),
        "p50_ms": _pct(ms, 0.5), "p95_ms": _pct(ms, 0.95),
        "outcomes": dict(outcomes),
        "error_rate": round((outcomes["error"] + outcomes["timeout"]) / n, 3) if n else 0,
        "tool_calls": n_tools, "tool_failed": n_tool_fail,
        "tool_error_rate": round(n_tool_fail / n_tools, 3) if n_tools else 0,
        "turns_with_tool_error": turns_tool_failed,
        "tokens": {"input": sum(r.input_tokens for r in asks), "output": sum(r.output_tokens for r in asks)},
        "per_day": [{"day": d, **c} for d, c in sorted(per_day.items())],
        "tools": [{"name": k, "calls": v, "failed": tool_fail[k], "p50_ms": _pct(tool_ms[k], 0.5)}
                  for k, v in tools.most_common(15)],
        "approvals": dict(Counter(a.status for a in acts)),
        "feedback": {"up": sum(1 for r in asks if r.rating == 1), "down": sum(1 for r in asks if r.rating == -1)},
        "apps": [{"client_id": k, "name": names.get(k, k), "calls": v["calls"], "refused": v["refused"],
                  "people": len(v["people"])} for k, v in sorted(app_use.items(), key=lambda kv: -kv[1]["calls"])],
    }


def _row(r: AiTrace, names: dict) -> dict:
    return {"id": r.id, "kind": r.kind, "employee": {"id": r.employee_id, "name": names.get(r.employee_id)},
            "client_id": r.client_id, "question": (r.question or "")[:160], "outcome": r.outcome, "ms": r.ms,
            "tools": [s["name"] for s in r.steps or [] if s.get("kind") == "tool"], "rating": r.rating,
            "started_at": r.started_at}


def traces(db: Session, days: int = 7, only: str | None = None, limit: int = 100) -> list[dict]:
    from app.models.employee import Employee
    q = db.query(AiTrace).filter(AiTrace.started_at >= _since(days))
    if only == "down":
        q = q.filter(AiTrace.rating == -1)
    elif only == "problems":
        q = q.filter(AiTrace.outcome.in_(["error", "timeout"]))
    elif only == "apps":
        q = q.filter(AiTrace.kind == "mcp")
    else:
        q = q.filter(AiTrace.kind != "mcp")
    rows = q.order_by(AiTrace.started_at.desc()).limit(max(1, min(limit, 500))).all()
    ids = {r.employee_id for r in rows}
    names = {e.id: e.name for e in db.query(Employee).filter(Employee.id.in_(list(ids) or [0])).all()}
    return [_row(r, names) for r in rows]


def trace(db: Session, trace_id: str) -> dict | None:
    from app.models.employee import Employee
    r = db.get(AiTrace, trace_id)
    if r is None:
        return None
    emp = db.get(Employee, r.employee_id) if r.employee_id else None
    return {**_row(r, {r.employee_id: emp.name if emp else None}), "question": r.question, "answer": r.answer,
            "model": r.model, "offered": r.offered, "routing": r.routing, "steps": r.steps, "error": r.error,
            "input_tokens": r.input_tokens, "output_tokens": r.output_tokens, "parent_id": r.parent_id,
            "action_id": r.action_id, "rating_note": r.rating_note,
            "eval_case": db.query(AiEvalCase.id).filter_by(trace_id=r.id).scalar()}


def to_eval_case(db: Session, actor_id: int, trace_id: str, expect_tools: list | None = None,
                 must_include: list | None = None, note: str | None = None) -> AiEvalCase | None:
    from app.models.employee import Employee
    r = db.get(AiTrace, trace_id)
    if r is None or r.kind != "ask" or not r.question:
        return None
    emp = db.get(Employee, r.employee_id) if r.employee_id else None
    used = [s["name"] for s in r.steps or [] if s.get("kind") == "tool"]
    case = AiEvalCase(question=r.question, role=(emp.role if emp else "admin"),
                      expect_tools=[t for t in (expect_tools if expect_tools is not None else used) if t][:5],
                      must_include=[w.strip() for w in (must_include or []) if w and w.strip()][:5],
                      note=(note or r.rating_note or "")[:500] or None, trace_id=r.id, created_by=actor_id)
    db.add(case)
    db.commit()
    return case


def purge(db: Session, days: int | None = None) -> int:
    cut = datetime.utcnow() - timedelta(days=days or settings.AI_TRACE_DAYS)
    n = db.query(AiTrace).filter(AiTrace.started_at < cut).delete(synchronize_session=False)
    db.commit()
    return n


def check_health(db: Session, now: datetime | None = None) -> dict | None:
    """Yesterday's questions: too many errors / timeouts or too slow -> every HR Head gets a notification."""
    from app.models.employee import Employee
    from app.services.notification_service import notify
    now = now or datetime.utcnow()
    start = datetime(now.year, now.month, now.day) - timedelta(days=1)
    rows = db.query(AiTrace).filter(AiTrace.kind == "ask", AiTrace.started_at >= start,
                                    AiTrace.started_at < start + timedelta(days=1)).all()
    if len(rows) < settings.AI_ALERT_MIN_QUESTIONS:
        return None
    bad = sum(1 for r in rows if r.outcome in ("error", "timeout"))
    rate_ = bad / len(rows)
    p95 = _pct([r.ms for r in rows if r.outcome in ("answered", "approval")], 0.95)
    why = []
    if rate_ > settings.AI_ALERT_ERROR_RATE:
        why.append(f"{bad} of {len(rows)} questions failed or timed out ({round(rate_ * 100)}%)")
    if p95 > settings.AI_ALERT_P95_SECONDS * 1000:
        why.append(f"95% of answers took up to {round(p95 / 1000)} s")
    if not why:
        return None
    text = "Yesterday the AI Assistant: " + "; ".join(why) + ". Check the AI server under AI Insights."
    from app.core.permissions import AI_INSIGHTS, permissions_for_user
    for hr in db.query(Employee).filter(Employee.role == "admin", Employee.is_active == True).all():  # noqa: E712
        if AI_INSIGHTS in permissions_for_user(hr):                   # 60: those who can open AI Insights
            notify(db, hr.id, "AI Assistant needs a look", text, category="general", link="/ai-insights")
    return {"questions": len(rows), "failed": bad, "p95_ms": p95, "text": text}
