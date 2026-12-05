from typing import List

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.models.employee import Employee
from app.ai import agent

router = APIRouter(prefix="/llm", tags=["LLM"])

SSE_HEADERS = {"Cache-Control": "no-cache", "Connection": "keep-alive", "X-Accel-Buffering": "no"}


def _token(request: Request) -> str:
    """The person's own sign-in token: the MCP tools run with it, so with their permissions."""
    return (request.headers.get("authorization") or "").split(" ")[-1]


class HistoryMessage(BaseModel):
    role: str     # "user" or "assistant"
    content: str


class LLMQueryRequest(BaseModel):
    question: str
    history: List[HistoryMessage] = []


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
    out = agent.answer(payload.question, db, current_user, history, _token(request))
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
    events = agent.stream(payload.question, db, current_user, history, _token(request))
    return StreamingResponse(events, media_type="text/event-stream", headers=SSE_HEADERS)


@router.post("/actions/{action_id}/{decision}")
def decide_action(action_id: str, decision: str, request: Request, db: Session = Depends(get_db),
                  current_user: Employee = Depends(get_current_user)):
    """AI-1: Approve / Decline a change the assistant proposed (its card). Only the person it was shown to,
    once, within AI_APPROVAL_MINUTES; then the assistant goes on (streamed, like /query/stream)."""
    if decision not in ("approve", "decline"):
        raise HTTPException(status_code=404, detail="Unknown decision")
    return StreamingResponse(agent.resume(action_id, decision == "approve", db, current_user, _token(request)),
                             media_type="text/event-stream", headers=SSE_HEADERS)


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
