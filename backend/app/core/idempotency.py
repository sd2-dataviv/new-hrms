"""
Phase 10 A: Idempotency-Key for writes (IETF draft-ietf-httpapi-idempotency-key-header).

A client that sends `Idempotency-Key: <uuid>` on a POST / PUT / PATCH / DELETE gets
the same answer however many times the request is retried (a dropped connection, an
offline phone sending again, a double click):

  - first time: the request runs; a JSON answer (under 512 KB, status < 500) is kept 24 h
  - again, same body:   the kept answer is replayed (header Idempotency-Replayed: true)
  - again, other body:  422 idempotency_key_reused (a key belongs to one request)
  - while still running: 409 idempotency_in_progress (try again in a moment)
A 5xx or a file answer is not kept, so a retry runs the request again.

Keys are per caller (the Authorization header, else the IP) and per method + path.
Sign-in routes are left out. Clients without the header are not affected.
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timedelta

import anyio
from sqlalchemy import Column, DateTime, Integer, LargeBinary, String, Text
from sqlalchemy.exc import IntegrityError

from app.core.database import Base

METHODS = {"POST", "PUT", "PATCH", "DELETE"}
SKIP = ("/api/auth/login", "/api/auth/refresh", "/api/auth/logout", "/api/auth/register",
        "/api/auth/code/", "/api/auth/password/reset")      # roadmap 17: tokens are never kept in a record
KEEP_HOURS = 24
MAX_BODY = 512 * 1024
STALE = timedelta(minutes=2)          # a "processing" row older than this was a crash: run again


class IdempotencyRecord(Base):
    __tablename__ = "idempotency_records"

    scope_key   = Column(String(64), primary_key=True)          # sha256(caller, method, path, key)
    fingerprint = Column(String(64), nullable=False)            # sha256 of the request
    status      = Column(String(10), nullable=False)            # processing / done
    code        = Column(Integer, nullable=True)
    content_type = Column(String(100), nullable=True)
    body        = Column(LargeBinary, nullable=True)
    created_at  = Column(DateTime, nullable=False, default=datetime.utcnow, index=True)


def _sha(*parts: bytes | str) -> str:
    h = hashlib.sha256()
    for p in parts:
        h.update(p if isinstance(p, bytes) else p.encode())
        h.update(b"\x00")
    return h.hexdigest()


def _problem(status: int, code: str, detail: str) -> tuple[int, bytes]:
    from app.core.errors import current_request_id
    return status, json.dumps({"type": f"/errors/{code}", "title": "Repeated request", "status": status, "code": code,
                               "detail": detail, "request_id": current_request_id()}).encode()


class IdempotencyMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["method"] not in METHODS:
            return await self.app(scope, receive, send)
        headers = dict(scope.get("headers") or [])
        key = headers.get(b"idempotency-key", b"").decode("latin-1").strip()
        path = scope.get("path", "")
        if not key or not path.startswith("/api/") or path.startswith(SKIP):
            return await self.app(scope, receive, send)
        if not 8 <= len(key) <= 100:
            return await self._answer(send, *_problem(400, "bad_idempotency_key", "Idempotency-Key: 8 to 100 characters"))

        chunks, more = [], True
        while more:                                    # the whole body, to fingerprint and replay
            msg = await receive()
            if msg["type"] == "http.disconnect":
                return
            chunks.append(msg.get("body", b""))
            more = msg.get("more_body", False)
        body = b"".join(chunks)
        caller = headers.get(b"authorization", b"") or (scope.get("client") or ("?",))[0].encode()
        scope_key = _sha(caller, scope["method"], path, key)
        fingerprint = _sha(scope["method"], path, scope.get("query_string", b""), body)

        state, replay = await anyio.to_thread.run_sync(_claim, scope_key, fingerprint)
        if state == "replay":
            code, ctype, data = replay
            return await self._answer(send, code, data, ctype, replayed=True)
        if state == "mismatch":
            return await self._answer(send, *_problem(422, "idempotency_key_reused",
                                                      "This Idempotency-Key was used for a different request"))
        if state == "busy":
            return await self._answer(send, *_problem(409, "idempotency_in_progress",
                                                      "The same request is still being processed: try again in a moment"))

        sent_body = False

        async def replay_receive():
            nonlocal sent_body
            if not sent_body:
                sent_body = True
                return {"type": "http.request", "body": body, "more_body": False}
            return await receive()

        seen = {"code": None, "ctype": "", "body": [], "size": 0, "stored": False}

        async def store():
            if seen["stored"]:
                return
            seen["stored"] = True
            keep = (seen["code"] is not None and seen["code"] < 500 and "json" in seen["ctype"]
                    and seen["size"] <= MAX_BODY)
            await anyio.to_thread.run_sync(_finish, scope_key, keep, seen["code"], seen["ctype"],
                                           b"".join(seen["body"]) if keep else None)

        async def capture(message):
            if message["type"] == "http.response.start":
                seen["code"] = message["status"]
                seen["ctype"] = dict(message.get("headers") or []).get(b"content-type", b"").decode("latin-1")
            elif message["type"] == "http.response.body":
                piece = message.get("body", b"")
                if seen["size"] <= MAX_BODY:
                    seen["body"].append(piece)
                seen["size"] += len(piece)
                if not message.get("more_body", False):
                    await store()          # saved BEFORE the client has the answer: a fast retry replays it
            await send(message)

        try:
            await self.app(scope, replay_receive, capture)
        finally:
            await store()

    @staticmethod
    async def _answer(send, status: int, data: bytes, ctype: str = "application/problem+json", replayed: bool = False):
        from app.core.errors import current_request_id
        headers = [(b"content-type", ctype.encode()), (b"content-length", str(len(data)).encode()),
                   (b"x-request-id", current_request_id().encode())]
        if replayed:
            headers.append((b"idempotency-replayed", b"true"))
        await send({"type": "http.response.start", "status": status, "headers": headers})
        await send({"type": "http.response.body", "body": data})


def _session():
    from app.core.database import SessionLocal
    return SessionLocal()


def _claim(scope_key: str, fingerprint: str):
    """('run', None) | ('replay', (code, ctype, body)) | ('mismatch', None) | ('busy', None)"""
    db = _session()
    try:
        now = datetime.utcnow()
        rec = db.get(IdempotencyRecord, scope_key)
        if rec is not None and rec.created_at < now - timedelta(hours=KEEP_HOURS):
            db.delete(rec)
            db.commit()
            rec = None
        if rec is not None:
            if rec.fingerprint != fingerprint:
                return "mismatch", None
            if rec.status == "done":
                return "replay", (rec.code, rec.content_type or "application/json", rec.body or b"")
            if rec.created_at > now - STALE:
                return "busy", None
            rec.created_at = now                      # a stale "processing": run it again
            db.commit()
            return "run", None
        db.add(IdempotencyRecord(scope_key=scope_key, fingerprint=fingerprint, status="processing", created_at=now))
        try:
            db.commit()
        except IntegrityError:                        # the same request arrived at the same moment
            db.rollback()
            return "busy", None
        return "run", None
    finally:
        db.close()


def _finish(scope_key: str, keep: bool, code, ctype, body) -> None:
    db = _session()
    try:
        rec = db.get(IdempotencyRecord, scope_key)
        if rec is None:
            return
        if keep:
            rec.status, rec.code, rec.content_type, rec.body = "done", code, ctype[:100], body
        else:
            db.delete(rec)                             # a failure or a file: a retry runs again
        db.commit()
    finally:
        db.close()


def purge(db) -> int:
    """Delete records older than KEEP_HOURS (the scheduler runs this daily)."""
    n = db.query(IdempotencyRecord).filter(
        IdempotencyRecord.created_at < datetime.utcnow() - timedelta(hours=KEEP_HOURS)).delete()
    db.commit()
    return n
