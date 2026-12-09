import threading
from typing import List, Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.core.errors import AppError
from app.core.dependencies import get_current_user
from app.models.employee import Employee
from app.ai import agent

router = APIRouter(prefix="/llm", tags=["LLM"])

SSE_HEADERS = {"Cache-Control": "no-cache", "Connection": "keep-alive", "X-Accel-Buffering": "no"}


_RUNS: dict[int, int] = {}
_RUNS_LOCK = threading.Lock()


def _start_run(emp_id: int) -> None:
    """A cap on assistant runs at once (each holds a DB connection while the model thinks)."""
    with _RUNS_LOCK:
        if _RUNS.get(emp_id, 0) >= settings.AI_MAX_RUNS_PER_PERSON or sum(_RUNS.values()) >= settings.AI_MAX_RUNS:
            raise AppError(429, "The assistant is busy right now. Please wait a moment and try again.",
                           code="ai_busy", headers={"Retry-After": "10"})
        _RUNS[emp_id] = _RUNS.get(emp_id, 0) + 1


def _end_run(emp_id: int) -> None:
    with _RUNS_LOCK:
        n = _RUNS.get(emp_id, 0) - 1
        if n > 0:
            _RUNS[emp_id] = n
        else:
            _RUNS.pop(emp_id, None)


class _guarded:
    """The events, releasing the run once: at the end, on close, or if never read."""

    def __init__(self, events, emp_id: int):
        self._events, self._emp, self._done = events, emp_id, False

    def __iter__(self):
        try:
            yield from self._events
        finally:
            self.release()

    def release(self) -> None:
        with _RUNS_LOCK:
            if self._done:
                return
            self._done = True
        _end_run(self._emp)

    def __del__(self):
        self.release()


def _token(request: Request) -> str:
    """The person's own sign-in token: the MCP tools run with it, so with their permissions."""
    return (request.headers.get("authorization") or "").split(" ")[-1]


# 2026-12-08 sweep: bounded input (the agent uses the last 10 turns anyway)
MAX_QUESTION = 4000
MAX_HISTORY = 20
MAX_HISTORY_TEXT = 8000


class HistoryMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str

    @field_validator("content", mode="before")
    @classmethod
    def _cut(cls, v):
        return v[:MAX_HISTORY_TEXT] if isinstance(v, str) else v


class LLMQueryRequest(BaseModel):
    question: str = Field(..., max_length=MAX_QUESTION)
    history: List[HistoryMessage] = []

    @field_validator("history", mode="before")
    @classmethod
    def _last(cls, v):
        return v[-MAX_HISTORY:] if isinstance(v, list) else v


@router.post("/query")
def llm_query(
    payload: LLMQueryRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: Employee = Depends(get_current_user),
):
    if not payload.question.strip():
        raise HTTPException(status_code=400, detail="Question cannot be empty")

    history = [{"role": m.role, "content": m.content} for m in payload.history]
    _start_run(current_user.id)
    try:
        out = agent.answer(payload.question, db, current_user, history, _token(request))
    finally:
        _end_run(current_user.id)
    return {"question": payload.question, **out}


@router.post("/query/stream")
def llm_query_stream(
    payload: LLMQueryRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: Employee = Depends(get_current_user),
):
    if not payload.question.strip():
        raise HTTPException(status_code=400, detail="Question cannot be empty")

    history = [{"role": m.role, "content": m.content} for m in payload.history]
    _start_run(current_user.id)
    events = _guarded(agent.stream(payload.question, db, current_user, history, _token(request)), current_user.id)
    return StreamingResponse(events, media_type="text/event-stream", headers=SSE_HEADERS)


@router.post("/actions/{action_id}/{decision}")
def decide_action(action_id: str, decision: str, request: Request, db: Session = Depends(get_db),
                  current_user: Employee = Depends(get_current_user)):
    """AI-1: Approve / Decline a change the assistant proposed (its card). Only the person it was shown to,
    once, within AI_APPROVAL_MINUTES; then the assistant goes on (streamed, like /query/stream)."""
    if decision not in ("approve", "decline"):
        raise HTTPException(status_code=404, detail="Unknown decision")
    _start_run(current_user.id)
    events = _guarded(agent.resume(action_id, decision == "approve", db, current_user, _token(request)), current_user.id)
    return StreamingResponse(events, media_type="text/event-stream", headers=SSE_HEADERS)


class FeedbackBody(BaseModel):
    rating: int           # 1 = 👍, -1 = 👎
    note: str | None = None


@router.post("/traces/{trace_id}/feedback")
def feedback(trace_id: str, body: FeedbackBody, db: Session = Depends(get_db),
             current_user: Employee = Depends(get_current_user)):
    """AI-4: 👍 / 👎 on one of your own answers (HR sees it under AI Insights)."""
    from app.ai import tracing
    if body.rating not in (1, -1):
        raise HTTPException(status_code=422, detail="rating is 1 or -1")
    if tracing.rate(db, current_user.id, trace_id, body.rating, body.note) is None:
        raise HTTPException(status_code=404, detail="Answer not found")
    return {"ok": True}
