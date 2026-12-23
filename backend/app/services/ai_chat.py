"""51 (2026-12-21): the AI Assistant's saved chats. A person opens only their own (HR still sees each question
and answer as a trace under AI Insights, AI-4; a file's text is never in a trace).

  features(db) / save_features(db, …)        what HR switched on: history, files, voice, everyone (plan G)
  allowed(db, user)                           may this person use the assistant
  open_chat(db, user, question, …)            before the stream: the chat, the question kept, the files, the history
  ask(db, user, question, chat, token)        the events of one question; in a saved chat the answer is kept
  decide(db, user, action_id, approve, token) the same after Approve / Decline on a change card
  listing / detail / rename / delete          the person's chats
  purge(db)                                   chats nobody went on with for AI_CHAT_DAYS, files never sent
  expire_actions(db)                          60, hourly: a change card nobody decided in time is closed and its
                                              asker told once; after KEEP_ACTION_DAYS a card keeps no conversation
"""
from __future__ import annotations

import json
import logging
import secrets
import time
from concurrent.futures import ThreadPoolExecutor, TimeoutError as StillRunning
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from fastapi import HTTPException
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.ai import agent
from app.core.config import settings
from app.core.permissions import AI_QUERY, permissions_for_user
from app.models.ai_action import AiPendingAction
from app.models.ai_chat import AiAttachment, AiConversation, AiMessage
from app.models.app_setting import AppSetting
from app.models.employee import Employee
from app.services import ai_files, ai_page

log = logging.getLogger(__name__)

# everyone (plan G): employees and managers too; off = only people with ai.query (HR)
FEATURES = {"history": "ai_chat_history", "files": "ai_chat_files", "voice": "ai_chat_voice",
            "everyone": "ai_chat_everyone"}
NOT_ON = "The AI Assistant is not switched on for you. Ask HR to switch it on."
FILE_TOOL = "get_attached_file"        # the timeline's name for reading a file
BEAT_SECONDS = 15                      # a line on the stream while a photo is read, so no proxy drops it
BEAT = ": reading\n\n"
TITLE_CHARS = 60
MAX_HISTORY_TEXT = 8000


# ─────────────────────────────────────────────────────────────── what is switched on

def features(db: Session) -> dict:
    """All on until HR switches one off (AI settings)."""
    rows = {r.key: (r.value or "").strip().lower() for r in
            db.query(AppSetting).filter(AppSetting.key.in_(list(FEATURES.values())))}
    return {name: rows.get(key) != "off" for name, key in FEATURES.items()}


def save_features(db: Session, **wanted) -> dict:
    """True / False to set, None to leave. -> what changed."""
    now, changed = features(db), {}
    for name, value in wanted.items():
        if value is None or name not in FEATURES or now[name] == bool(value):
            continue
        row = db.get(AppSetting, FEATURES[name])
        if row is None:
            db.add(AppSetting(key=FEATURES[name], value="on" if value else "off"))
        else:
            row.value = "on" if value else "off"
        changed[name] = bool(value)
    if changed:
        db.commit()
    return changed


def limits() -> dict:
    return {"max_mb": settings.AI_ATTACH_MAX_MB, "max_files": settings.AI_ATTACH_MAX_FILES, "accept": ai_files.ACCEPT}


def is_hr(user: Employee) -> bool:
    return AI_QUERY in permissions_for_user(user)


def allowed(db: Session, user: Employee) -> bool:
    """HR (ai.query) always; everyone else who works here while HR keeps the assistant on for all.
    53: the company's setup can switch it off for the company, or keep it to HR."""
    if not getattr(user, "is_active", True):
        return False
    from app.services import company_profile
    mode = company_profile.answer_for(db, user, "ai")
    if mode == "off":
        return False
    return is_hr(user) or (mode != "hr" and features(db)["everyone"])


# ─────────────────────────────────────────────────────────────── one question

@dataclass
class Chat:
    conv_id: str | None = None                     # None: nothing is kept (the old way)
    title: str = ""
    created: bool = False
    files: list = field(default_factory=list)      # what the model reads with this question
    history: list | None = None
    page: dict | None = None                       # plan G: the page the question is asked from


def _iso(when: datetime | None) -> str | None:
    return when.isoformat(timespec="seconds") + "Z" if when else None


def title_from(question: str) -> str:
    line = " ".join((question or "").split())
    if len(line) <= TITLE_CHARS:
        return line or "New chat"
    cut = line[:TITLE_CHARS].rsplit(" ", 1)[0]
    return (cut if len(cut) > TITLE_CHARS // 2 else line[:TITLE_CHARS]) + "…"


def own(db: Session, user: Employee, conv_id: str) -> AiConversation:
    conv = db.get(AiConversation, conv_id) if conv_id else None
    if conv is None or conv.employee_id != user.id:
        raise HTTPException(404, "This chat was not found")
    return conv


def history_of(db: Session, conv_id: str, limit: int = 10) -> list[dict]:
    """The chat so far, as the model reads it: the last questions and answers; a file is named, not repeated."""
    rows = (db.query(AiMessage)
            .filter(AiMessage.conversation_id == conv_id, AiMessage.role.in_(("user", "assistant")), AiMessage.content != "")
            .order_by(AiMessage.id.desc()).limit(limit).all())
    out = []
    for m in reversed(rows):
        names = [f.get("name") for f in (m.data or {}).get("files") or []] if m.role == "user" else []
        text = m.content + (f"\n[Attached: {', '.join(n for n in names if n)}]" if names else "")
        out.append({"role": m.role, "content": text[:MAX_HISTORY_TEXT]})
    return out


def _page(db: Session, user: Employee, page) -> dict | None:
    """One of the person's own pages or nothing: a wrong address never stops a question."""
    try:
        return ai_page.resolve(db, user, page)
    except Exception:                           # noqa: BLE001
        log.warning("the page of a question could not be read", exc_info=True)
        return None


def open_chat(db: Session, user: Employee, question: str, save: bool = False, conversation_id: str | None = None,
              attachment_ids: list[str] | None = None, history: list | None = None, page=None) -> Chat:
    """Everything that can be refused is refused here, before the stream starts (403 / 404 / 422)."""
    on = features(db)
    if attachment_ids and not on["files"]:
        raise HTTPException(403, "Attaching files is switched off for this company.")
    files = ai_files.mine(db, user, attachment_ids) if attachment_ids else []
    page = _page(db, user, page) if page else None
    if not on["history"] or not (save or conversation_id):
        return Chat(files=files, history=history, page=page)
    now = datetime.utcnow()
    if conversation_id:
        conv = own(db, user, conversation_id)
        chat = Chat(conv_id=conv.id, title=conv.title, history=history_of(db, conv.id), page=page)
    else:
        conv = AiConversation(id=secrets.token_hex(16), employee_id=user.id, title=title_from(question),
                              created_at=now, updated_at=now)
        db.add(conv)
        chat = Chat(conv_id=conv.id, title=conv.title, created=True, history=[], page=page)
    conv.updated_at = now
    data = {}
    if files:
        data["files"] = [{"id": f.id, "name": f.name, "kind": f.kind, "size": f.size} for f in files]
    if page:
        data["page"] = {"path": page["path"], "label": page["label"]}
    msg = AiMessage(conversation_id=conv.id, role="user", content=question, created_at=now, data=data or None)
    db.add(msg)
    db.flush()
    for f in files:
        f.conversation_id, f.message_id = conv.id, msg.id
    db.commit()
    chat.files = files or ai_files.latest(db, chat.conv_id)
    if chat.created:
        _trim(db, user.id)
    return chat


def _answer(db: Session, user: Employee, question: str, chat: Chat, token: str, toolbox, llm):
    """The files that still have to be read, then the assistant's own events."""
    for f in chat.files:
        if f.status in ("pending", "held"):
            yield agent._sse({"type": "status", "text": f"Reading {f.name}…", "tool": FILE_TOOL, "label": f.name})
            t0 = time.monotonic()
            with ThreadPoolExecutor(1) as pool:
                job = pool.submit(ai_files.ready, db, f)
                while True:
                    try:
                        ok = job.result(timeout=BEAT_SECONDS)
                        break
                    except StillRunning:
                        yield BEAT
            yield agent._sse({"type": "tool", "name": FILE_TOOL, "ok": ok, "ms": round((time.monotonic() - t0) * 1000),
                              "label": f.name})
    yield from agent.stream(question, db, user, chat.history, token, toolbox=toolbox, llm=llm,
                            context=ai_files.block(chat.files, question), chat_id=chat.conv_id, page=chat.page)


def ask(db: Session, user: Employee, question: str, chat: Chat, token: str, toolbox=None, llm=None):
    events = _answer(db, user, question, chat, token, toolbox, llm)
    if chat.conv_id is None:
        yield from events
        return
    yield agent._sse({"type": "conversation", "id": chat.conv_id, "title": chat.title, "created": chat.created})
    yield from _recorded(db, chat.conv_id, events)


def decide(db: Session, user: Employee, action_id: str, approve: bool, token: str, toolbox=None, llm=None):
    """Approve / Decline: the assistant goes on, in the chat the card was shown in."""
    action = db.get(AiPendingAction, action_id)
    conv_id = (action.state or {}).get("chat_id") if action is not None and action.employee_id == user.id else None
    conv = db.get(AiConversation, conv_id) if conv_id else None
    events = agent.resume(action_id, approve, db, user, token, toolbox=toolbox, llm=llm)
    if conv is None or conv.employee_id != user.id:
        yield from events
    else:
        yield from _recorded(db, conv.id, events)


def _now_ms() -> int:
    return round(time.time() * 1000)


def _recorded(db: Session, conv_id: str, events):
    """The events passed on, and what they said kept in the chat however the stream ends."""
    text, steps, docs, links, card, trace_id, open_step, done = [], [], [], [], None, None, None, False
    t0 = time.monotonic()
    try:
        for event in events:
            p = json.loads(event[len("data: "):]) if event.startswith("data: ") else {}     # a beat says nothing
            kind = p.get("type")
            if kind == "trace":
                trace_id = p.get("id")
            elif kind == "text":
                text.append(p.get("text") or "")
            elif kind == "status" and (p.get("tool") or p.get("label")):
                open_step = {"kind": "tool", "name": p.get("tool"), "label": p.get("label"), "at": _now_ms()}
            elif kind == "tool":
                ms = p.get("ms") or 0
                step = open_step or {"kind": "tool", "name": p.get("name"), "label": p.get("label"), "at": _now_ms() - ms}
                steps.append({**step, "name": p.get("name") or step.get("name"), "label": p.get("label") or step.get("label"),
                              "ok": p.get("ok") is not False, "ms": ms})
                open_step = None
            elif kind == "document":
                docs.append(p)
            elif kind == "confirm":
                card = {k: p.get(k) for k in ("id", "tool", "title", "details", "expires_at")}
                steps.append({"kind": "confirm", "title": p.get("title"), "at": _now_ms(), "ms": 0})
            elif kind == "links":
                links = p.get("pages") or []
            elif kind == "done":
                done = True
            yield event
    finally:
        close = getattr(events, "close", None)
        if close:
            close()                                   # the assistant saves its trace first
        _keep(db, conv_id, "".join(text), steps, docs, links, card, trace_id,
              round((time.monotonic() - t0) * 1000), stopped=not done)


def _keep(db: Session, conv_id: str, text: str, steps: list, docs: list, links: list, card: dict | None,
          trace_id: str | None, total_ms: int, stopped: bool) -> None:
    try:
        db.rollback()
        conv = db.get(AiConversation, conv_id)
        if conv is None:                              # deleted while the answer came
            return
        now = datetime.utcnow()
        for doc in docs:
            db.add(AiMessage(conversation_id=conv_id, role="document", content="", data=doc, created_at=now))
        if text or steps:
            db.add(AiMessage(conversation_id=conv_id, role="assistant", content=text, trace_id=trace_id, created_at=now,
                             data={"steps": steps, "total_ms": total_ms, "links": links, "stopped": stopped}))
        if card:
            db.add(AiMessage(conversation_id=conv_id, role="confirm", content="", data=card, action_id=card.get("id"),
                             created_at=now))
        conv.updated_at = now
        db.commit()
    except Exception:                                 # noqa: BLE001 - keeping the chat never breaks the answer
        log.warning("ai chat: the answer could not be kept", exc_info=True)
        db.rollback()


# ─────────────────────────────────────────────────────────────── the person's chats

def listing(db: Session, user: Employee, q: str = "", limit: int = 30, offset: int = 0) -> dict:
    if not features(db)["history"]:
        return {"items": [], "total": 0}
    rows = db.query(AiConversation).filter(AiConversation.employee_id == user.id)
    s = (q or "").strip()[:100]
    if s:
        like = "%" + s.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        said = (db.query(AiMessage.conversation_id)
                .filter(AiMessage.role.in_(("user", "assistant")), AiMessage.content.ilike(like, escape="\\")))
        rows = rows.filter(or_(AiConversation.title.ilike(like, escape="\\"), AiConversation.id.in_(said)))
    total = rows.count()
    page = rows.order_by(AiConversation.updated_at.desc(), AiConversation.id).offset(max(0, offset)).limit(limit).all()
    return {"items": [_head(c) for c in page], "total": total}


def _head(c: AiConversation) -> dict:
    return {"id": c.id, "title": c.title, "created_at": _iso(c.created_at), "updated_at": _iso(c.updated_at)}


def detail(db: Session, user: Employee, conv_id: str) -> dict:
    conv = own(db, user, conv_id)
    msgs = db.query(AiMessage).filter(AiMessage.conversation_id == conv.id).order_by(AiMessage.id).all()
    files = {a.id: a for a in db.query(AiAttachment).filter(AiAttachment.conversation_id == conv.id)}
    asked = [m.action_id for m in msgs if m.action_id]
    actions = {a.id: a for a in db.query(AiPendingAction).filter(AiPendingAction.id.in_(asked))} if asked else {}
    now, out = datetime.utcnow(), []
    for m in msgs:
        d = m.data or {}
        row = {"id": m.id, "role": m.role, "created_at": _iso(m.created_at)}
        if m.role == "user":
            row["content"] = m.content
            row["files"] = [{**f, "status": files[f["id"]].status if f.get("id") in files else "failed"}
                            for f in d.get("files") or []]
            if d.get("page"):
                row["page"] = d["page"]
        elif m.role == "assistant":
            row.update(content=m.content, trace_id=m.trace_id, steps=d.get("steps") or [], total_ms=d.get("total_ms"),
                       links=d.get("links") or [], stopped=bool(d.get("stopped")))
        elif m.role == "confirm":
            a = actions.get(m.action_id)
            state = a.status if a is not None else "expired"
            if state == "pending" and a.expires_at < now:
                state = "expired"
            row.update(action=d, state=state)
        elif m.role == "document":
            row["doc"] = d
        out.append(row)
    return {**_head(conv), "messages": out}


def rename(db: Session, user: Employee, conv_id: str, title: str) -> dict:
    conv = own(db, user, conv_id)
    conv.title = " ".join(title.split())[:200]
    db.commit()
    return {"id": conv.id, "title": conv.title}


def _drop(db: Session, ids: list[str]) -> None:
    """Chats with their messages and files (the rows by hand: SQLite in tests has no cascade)."""
    if not ids:
        return
    ai_files.forget(db.query(AiAttachment).filter(AiAttachment.conversation_id.in_(ids)).all())
    for model in (AiAttachment, AiMessage):
        db.query(model).filter(model.conversation_id.in_(ids)).delete(synchronize_session=False)
    db.query(AiConversation).filter(AiConversation.id.in_(ids)).delete(synchronize_session=False)
    db.commit()


def delete(db: Session, user: Employee, conv_id: str) -> None:
    _drop(db, [own(db, user, conv_id).id])


def _trim(db: Session, employee_id: int) -> None:
    """At most AI_CHAT_MAX chats a person: the ones longest untouched go."""
    extra = (db.query(AiConversation.id).filter(AiConversation.employee_id == employee_id)
             .order_by(AiConversation.updated_at.desc(), AiConversation.id).offset(settings.AI_CHAT_MAX).all())
    _drop(db, [i for (i,) in extra])


KEEP_ACTION_DAYS = 7


def expire_actions(db: Session, now: datetime | None = None) -> dict:
    from app.services.notification_service import notify
    now = now or datetime.utcnow()
    lapsed = (db.query(AiPendingAction).filter(AiPendingAction.status == "pending", AiPendingAction.expires_at < now)
              .all())
    for a in lapsed:
        a.status, a.decided_at = "expired", now
        try:
            title = (json.loads(a.summary or "{}") or {}).get("title") or a.tool
        except ValueError:
            title = a.tool
        notify(db, a.employee_id, title="AI Request Not Done",
               message=f'The assistant asked for your Approve to "{title}" and nobody answered within '
                       f"{settings.AI_APPROVAL_MINUTES} minutes, so nothing was changed. Ask again if it is still needed.",
               category="general", commit=False)
    old = (db.query(AiPendingAction).filter(AiPendingAction.status != "pending",
                                            AiPendingAction.created_at < now - timedelta(days=KEEP_ACTION_DAYS)).all())
    cleared = 0
    for a in old:
        if a.state:
            a.state, cleared = {}, cleared + 1
    db.commit()
    return {"expired": len(lapsed), "cleared": cleared}


def purge(db: Session) -> dict:
    chats = 0
    if settings.AI_CHAT_DAYS > 0:
        before = datetime.utcnow() - timedelta(days=settings.AI_CHAT_DAYS)
        old = [i for (i,) in db.query(AiConversation.id).filter(AiConversation.updated_at < before)]
        _drop(db, old)
        chats = len(old)
    return {"chats": chats, "files": ai_files.purge(db)}
