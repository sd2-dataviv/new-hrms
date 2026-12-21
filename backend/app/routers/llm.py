import threading
from typing import List, Literal, Optional

from fastapi import APIRouter, Depends, File, HTTPException, Request, Response, UploadFile
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.core.errors import AppError
from app.core.dependencies import get_current_user
from app.models.employee import Employee
from app.ai import agent
from app.services import ai_chat, ai_files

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


def ai_user(db: Session = Depends(get_db), user: Employee = Depends(get_current_user)) -> Employee:
    """Plan G: HR always; employees and managers while HR keeps the assistant on for everyone."""
    if not ai_chat.allowed(db, user):
        raise HTTPException(status_code=403, detail=ai_chat.NOT_ON)
    return user


def _token(request: Request) -> str:
    """The person's own sign-in token: the MCP tools run with it, so with their permissions."""
    return (request.headers.get("authorization") or "").split(" ")[-1]


# 2026-12-08 sweep: bounded input (the agent uses the last 10 turns anyway)
MAX_QUESTION = 4000
MAX_HISTORY = 20
MAX_HISTORY_TEXT = 8000
MAX_PAGE = 1000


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
    # 51: a saved chat (the server keeps and reads its history) and the files sent with this question
    save: bool = False
    conversation_id: Optional[str] = Field(default=None, max_length=32)
    attachment_ids: List[str] = Field(default_factory=list, max_length=20)
    # plan G: the page the question is asked from ({"path", "space", "record"}); checked in services/ai_page.py
    page: Optional[dict] = None

    @field_validator("page", mode="before")
    @classmethod
    def _small(cls, v):
        return v if isinstance(v, dict) and len(str(v)) <= MAX_PAGE else None

    @field_validator("history", mode="before")
    @classmethod
    def _last(cls, v):
        return v[-MAX_HISTORY:] if isinstance(v, list) else v


@router.post("/query")
def llm_query(
    payload: LLMQueryRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: Employee = Depends(ai_user),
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
    current_user: Employee = Depends(ai_user),
):
    if not payload.question.strip():
        raise HTTPException(status_code=400, detail="Question cannot be empty")

    history = [{"role": m.role, "content": m.content} for m in payload.history]
    _start_run(current_user.id)
    try:
        chat = ai_chat.open_chat(db, current_user, payload.question, payload.save, payload.conversation_id,
                                 payload.attachment_ids, history, page=payload.page)
    except Exception:
        _end_run(current_user.id)
        raise
    events = _guarded(ai_chat.ask(db, current_user, payload.question, chat, _token(request)), current_user.id)
    return StreamingResponse(events, media_type="text/event-stream", headers=SSE_HEADERS)


@router.post("/actions/{action_id}/{decision}")
def decide_action(action_id: str, decision: str, request: Request, db: Session = Depends(get_db),
                  current_user: Employee = Depends(ai_user)):
    """AI-1: Approve / Decline a change the assistant proposed (its card). Only the person it was shown to,
    once, within AI_APPROVAL_MINUTES; then the assistant goes on (streamed, like /query/stream)."""
    if decision not in ("approve", "decline"):
        raise HTTPException(status_code=404, detail="Unknown decision")
    _start_run(current_user.id)
    events = _guarded(ai_chat.decide(db, current_user, action_id, decision == "approve", _token(request)),
                      current_user.id)
    return StreamingResponse(events, media_type="text/event-stream", headers=SSE_HEADERS)


class FeedbackBody(BaseModel):
    rating: int           # 1 = 👍, -1 = 👎
    note: str | None = None


@router.post("/traces/{trace_id}/feedback")
def feedback(trace_id: str, body: FeedbackBody, db: Session = Depends(get_db),
             current_user: Employee = Depends(ai_user)):
    """AI-4: 👍 / 👎 on one of your own answers (HR sees it under AI Insights)."""
    from app.ai import tracing
    if body.rating not in (1, -1):
        raise HTTPException(status_code=422, detail="rating is 1 or -1")
    if tracing.rate(db, current_user.id, trace_id, body.rating, body.note) is None:
        raise HTTPException(status_code=404, detail="Answer not found")
    return {"ok": True}


# ─────────────────────────────────────────────────────────────── 51: saved chats and their files

@router.get("/conversations")
def list_conversations(q: str = "", limit: int = 30, offset: int = 0, db: Session = Depends(get_db),
                       current_user: Employee = Depends(ai_user)):
    """Your own chats, newest first; q searches the titles and what was said."""
    return ai_chat.listing(db, current_user, q, max(1, min(limit, 100)), max(0, offset))


@router.get("/conversations/{conv_id}")
def get_conversation(conv_id: str, db: Session = Depends(get_db), current_user: Employee = Depends(ai_user)):
    return ai_chat.detail(db, current_user, conv_id)


class RenameBody(BaseModel):
    title: str = Field(..., max_length=400)


@router.patch("/conversations/{conv_id}")
def rename_conversation(conv_id: str, body: RenameBody, db: Session = Depends(get_db),
                        current_user: Employee = Depends(ai_user)):
    title = " ".join(body.title.split())
    if not 1 <= len(title) <= 120:
        raise HTTPException(status_code=422, detail="A title of 1 to 120 characters, please")
    return ai_chat.rename(db, current_user, conv_id, title)


@router.delete("/conversations/{conv_id}", status_code=204)
def delete_conversation(conv_id: str, db: Session = Depends(get_db), current_user: Employee = Depends(ai_user)):
    ai_chat.delete(db, current_user, conv_id)
    return Response(status_code=204)


@router.post("/attachments", status_code=201)
def add_attachment(file: UploadFile = File(...), db: Session = Depends(get_db),
                   current_user: Employee = Depends(ai_user)):
    """A file for the next question: PDF, Word, Excel, CSV, text or a photo. Yours only; virus-scanned, encrypted."""
    if not ai_chat.features(db)["files"]:
        raise HTTPException(status_code=403, detail="Attaching files is switched off for this company.")
    data = file.file.read(settings.AI_ATTACH_MAX_MB * 1024 * 1024 + 1)
    return ai_files.view(ai_files.add(db, current_user, data, file.filename or ""))


@router.delete("/attachments/{att_id}", status_code=204)
def remove_attachment(att_id: str, db: Session = Depends(get_db), current_user: Employee = Depends(ai_user)):
    ai_files.remove(db, current_user, att_id)
    return Response(status_code=204)


@router.get("/attachments/{att_id}/file")
def open_attachment(att_id: str, db: Session = Depends(get_db), current_user: Employee = Depends(ai_user)):
    from app.services import filestore
    att = ai_files.own(db, current_user, att_id)
    return filestore.send(ai_files.path(att.stored), att.mime, att.name, inline=att.kind in ("image", "pdf"))
