"""AI-4: traces of the AI Assistant, 👍 / 👎, AI Insights, retention and the daily alert (app/ai/tracing.py)."""
import json
from datetime import datetime, timedelta
from types import SimpleNamespace as NS

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.ai import agent, tracing
from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.models.ai_trace import AiEvalCase, AiTrace
from app.models.audit_log import AuditLog
from app.models.notification import Notification
from test_ai_agent import FakeBox, ScriptedModel, events, hr, no_real_embeddings, worker  # noqa: F401
from test_punches import db  # noqa: F401

pytestmark = pytest.mark.unit


class CountingModel(ScriptedModel):
    """Like ScriptedModel, and the stream ends with token usage as Ollama sends it."""

    def create(self, **kw):
        assert kw["stream_options"] == {"include_usage": True}
        return iter([*super().create(**kw), NS(choices=[], usage=NS(prompt_tokens=120, completion_tokens=9))])


def ask(db, user, q="aaj kaun aaya?", turns=None, box=None):
    model = CountingModel(turns or [{"calls": [("get_daily_punches", {"date": "2026-11-26"})]}, {"text": "Sahil aaya."}])
    evs = events(agent.stream(q, db, user, [], "tok", toolbox=box or FakeBox(), llm=model), with_trace=True)
    return evs, db.get(AiTrace, evs[0]["id"])


def test_a_question_leaves_its_trace(db, hr):  # noqa: F811
    evs, t = ask(db, hr)
    assert evs[0]["type"] == "trace" and t.kind == "ask" and t.employee_id == hr.id
    assert t.question == "aaj kaun aaya?" and t.answer == "Sahil aaya." and t.outcome == "answered"
    assert [s["kind"] for s in t.steps] == ["model", "tool", "model"]
    tool = t.steps[1]
    assert tool["name"] == "get_daily_punches" and tool["ok"] and tool["args"] == {"date": "2026-11-26"}
    assert t.steps[0]["calls"] == ["get_daily_punches"] and t.steps[0]["gen_ai.usage.input_tokens"] == 120
    assert t.input_tokens == 240 and t.output_tokens == 18 and t.model == "test-model"
    assert "get_daily_punches" in t.offered


def test_an_approval_and_its_decision_are_linked(db, hr):  # noqa: F811
    evs, t = ask(db, hr, "Ravi ko naya employee banao", [{"calls": [("create_employee", {"name": "Ravi", "password": "x"})]}])
    assert t.outcome == "approval" and t.action_id and t.steps[-1]["kind"] == "approval"
    assert t.steps[-1]["args"]["password"] == "***"
    out = events(agent.resume(t.action_id, True, db, hr, "tok", toolbox=FakeBox(), llm=CountingModel([{"text": "Ban gaya."}])),
                 with_trace=True)
    r = db.get(AiTrace, out[0]["id"])
    assert r.kind == "resume" and r.parent_id == t.id and r.action_id == t.action_id
    assert r.question == "Approve: create_employee" and r.answer == "Ban gaya."
    assert [s["name"] for s in r.steps if s["kind"] == "tool"] == ["create_employee"]


def test_a_model_failure_is_an_error_trace(db, hr):  # noqa: F811
    class Down:
        chat = NS(completions=NS(create=lambda **kw: (_ for _ in ()).throw(TimeoutError("timed out"))))
    evs = events(agent.stream("hi", db, hr, [], "tok", toolbox=FakeBox(), llm=Down()), with_trace=True)
    t = db.get(AiTrace, evs[0]["id"])
    assert t.outcome == "timeout" and "in time" in t.error and t.steps[-1]["ok"] is False


def test_an_abandoned_stream_is_still_saved(db, hr):  # noqa: F811
    gen = agent.stream("aaj kaun aaya?", db, hr, [], "tok", toolbox=FakeBox(),
                       llm=CountingModel([{"text": "aaj sab aaye"}]))
    first = json.loads(next(gen)[len("data: "):])
    gen.close()
    assert db.get(AiTrace, first["id"]).outcome == "cancelled"


def app_for(db, user):  # noqa: F811
    from app.routers import ai_insights, llm
    api = FastAPI()
    api.include_router(llm.router, prefix="/api")
    api.include_router(ai_insights.router, prefix="/api")
    api.dependency_overrides[get_db] = lambda: db
    api.dependency_overrides[get_current_user] = lambda: user
    return TestClient(api)


def test_feedback_only_on_your_own_answers(db, hr, worker):  # noqa: F811
    _, t = ask(db, hr)
    assert app_for(db, worker).post(f"/api/llm/traces/{t.id}/feedback", json={"rating": -1}).status_code == 404
    c = app_for(db, hr)
    assert c.post(f"/api/llm/traces/{t.id}/feedback", json={"rating": 5}).status_code == 422
    assert c.post(f"/api/llm/traces/{t.id}/feedback", json={"rating": -1, "note": "galat naam"}).status_code == 200
    db.refresh(t)
    assert t.rating == -1 and t.rating_note == "galat naam"


def test_insights_for_hr_only_and_opening_a_trace_is_audited(db, hr, worker):  # noqa: F811
    _, a = ask(db, hr)
    ask(db, hr, "Ravi ko naya employee banao", [{"calls": [("create_employee", {"name": "Ravi"})]}])
    tracing.rate(db, hr.id, a.id, -1, "slow")
    tracing.record_mcp(db, hr.id, "app-1", "get_my_summary", {}, 40, True)
    assert app_for(db, worker).get("/api/ai/insights").status_code == 403
    c = app_for(db, hr)
    s = c.get("/api/ai/insights?days=7").json()
    assert s["questions"] == 2 and s["outcomes"] == {"answered": 1, "approval": 1} and s["error_rate"] == 0
    assert s["feedback"] == {"up": 0, "down": 1} and s["tools"][0]["name"] == "get_daily_punches"
    assert s["approvals"] == {"pending": 1} and s["apps"][0]["calls"] == 1 and s["p95_ms"] >= s["p50_ms"]
    assert [r["id"] for r in c.get("/api/ai/traces?only=down").json()] == [a.id]
    assert len(c.get("/api/ai/traces?only=apps").json()) == 1
    full = c.get(f"/api/ai/traces/{a.id}").json()
    assert full["answer"] == "Sahil aaya." and full["steps"] and full["rating_note"] == "slow"
    assert db.query(AuditLog).filter_by(action="ai_trace_opened").count() == 1
    r = c.post(f"/api/ai/traces/{a.id}/eval-case", json={"must_include": ["Sahil"]})
    assert r.status_code == 201
    case = db.get(AiEvalCase, r.json()["id"])
    assert case.question == "aaj kaun aaya?" and case.expect_tools == ["get_daily_punches"] and case.must_include == ["Sahil"]
    assert c.get(f"/api/ai/traces/{a.id}").json()["eval_case"] == case.id
    assert c.delete(f"/api/ai/eval-cases/{case.id}").status_code == 200


def test_old_traces_go(db, hr):  # noqa: F811
    _, t = ask(db, hr)
    t.started_at = datetime.utcnow() - timedelta(days=31)
    db.commit()
    tid = t.id
    assert tracing.purge(db) == 1
    db.expire_all()
    assert db.query(AiTrace).filter_by(id=tid).count() == 0


def _yesterday(db, user, outcome, ms=2000):
    t = tracing.Trace("ask", user.id, "q")
    t.end(outcome)
    t.started = datetime(2026, 11, 25, 10, 0)
    t.finish(db)
    db.get(AiTrace, t.id).ms = ms
    db.commit()


def test_the_daily_alert(db, hr):  # noqa: F811
    now = datetime(2026, 11, 26, 2, 0)
    for _ in range(3):
        _yesterday(db, hr, "answered")
    assert tracing.check_health(db, now) is None                              # too few to judge
    _yesterday(db, hr, "timeout")
    _yesterday(db, hr, "error")
    alert = tracing.check_health(db, now)
    assert alert and alert["failed"] == 2 and "2 of 5" in alert["text"]
    n = db.query(Notification).filter_by(employee_id=hr.id).one()
    assert n.title == "AI Assistant needs a look" and n.link == "/ai-insights"


def test_insights_count_failed_tool_calls(db, hr):  # noqa: F811
    """37 B8: the headline said 0 % failed while tools failed; now the tool failure rate is shown too."""
    ask(db, hr)
    bad = FakeBox({"get_daily_punches": {"status": "ERROR", "message": "unexpected keyword employee_id"}})
    ask(db, hr, box=bad)
    s = tracing.insights(db, 7)
    assert s["error_rate"] == 0 and s["tool_calls"] == 2 and s["tool_failed"] == 1
    assert s["tool_error_rate"] == 0.5 and s["turns_with_tool_error"] == 1
