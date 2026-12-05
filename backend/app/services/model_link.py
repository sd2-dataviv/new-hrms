"""The live link to the face model(s) (2026-11-24): this HRMS keeps a WebSocket open on each model's
/ws/detections and turns every identification into a punch as it comes.

The model is an outside service and knows no HRMS: the HRMS connects to it (so a HRMS on a factory LAN,
with no public address, works too), with the model's API key. One link per model: the default one
(Face Attendance page / FACE_MODEL_URL) and each active face server (Devices -> Face servers).

  - First connection: from now on (yesterday's identifications are not replayed into attendance).
  - Then the last id processed is kept (app_settings "model_link_cursor:<key>"): after a break the model
    first sends what was missed (it keeps 48 h), then the new ones. Another log_id (the model's log was
    started anew, e.g. a deploy without its data folder): everything it has, punches repeated within
    PUNCH_DEDUPE_MINUTES at the same camera count once.
  - A break: tried again after 5 s, 10 s, 30 s, then every 60 s.
  - Each identification: services/face_events.py, the same as the webhook (camera entry / exit, ...);
    other companies' people are skipped.

Runs in the process that runs the scheduled jobs (app/scheduler.py: one process holds the lock), so every
identification is processed once. Its state, for the pages, is in app_settings "model_link_status".
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import threading
import time
from datetime import datetime, timezone
from urllib.parse import urlencode

from app.core.database import SessionLocal
from app.models.app_setting import AppSetting

BACKOFF = (5, 10, 30, 60)
STATUS_KEY = "model_link_status"
CURSOR_KEY = "model_link_cursor:{}"
OPEN_TIMEOUT = 15


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


# ─────────────────────────────────────────────────────────────── what to connect to

def targets(db) -> list[dict]:
    """[{key, name, url, api_key, server_id}]: the default model, then each active face server."""
    from app.models.device import FaceServer
    from app.services import face_model
    servers, seen = [], set()
    for s in db.query(FaceServer).execution_options(skip_scope=True).filter(FaceServer.is_active == True).order_by(FaceServer.id):  # noqa: E712
        c = face_model.server_config(s)
        # one link per model address: two links to one model record every check-in twice
        if c["url"] and _same(c["url"]) not in seen:
            seen.add(_same(c["url"]))
            servers.append({"key": f"server:{s.id}", "name": s.name, "url": c["url"], "api_key": c["api_key"],
                            "server_id": s.id})
    cfg = face_model.get_config(db)
    # the default model is skipped when a face server (which knows its site) already links to it
    if cfg.get("url") and _same(cfg["url"]) in seen:
        for t in servers:
            if _same(t["url"]) == _same(cfg["url"]):
                t["covers_default"] = True
    elif cfg.get("url"):
        return [{"key": "default", "name": "Face model", "url": cfg["url"], "api_key": cfg.get("api_key") or "",
                 "server_id": None}] + servers
    return servers


def _same(url: str) -> str:
    return url.strip().rstrip("/").lower()


def _fingerprint(t: dict) -> str:
    return hashlib.sha256(f"{t['url']}|{t['api_key']}".encode()).hexdigest()[:16]


def ws_url(t: dict, cursor: dict | None) -> str:
    base = t["url"].rstrip("/").replace("https://", "wss://", 1).replace("http://", "ws://", 1)
    query = {}
    if cursor and cursor.get("last_id") is not None:
        query["after"] = cursor["last_id"]
        if cursor.get("log_id"):
            query["log_id"] = cursor["log_id"]
    return f"{base}/ws/detections" + (f"?{urlencode(query)}" if query else "")


# ─────────────────────────────────────────────────────────────── kept state

def _get_json(db, key: str) -> dict | None:
    row = db.get(AppSetting, key)
    try:
        return json.loads(row.value) if row and row.value else None
    except ValueError:
        return None


def _set_json(db, key: str, value: dict) -> None:
    row = db.get(AppSetting, key)
    text = json.dumps(value)
    if row is None:
        db.add(AppSetting(key=key, value=text))
    else:
        row.value = text
    db.commit()


def load_cursor(db, key: str) -> dict | None:
    return _get_json(db, CURSOR_KEY.format(key))


def save_cursor(db, key: str, log_id: str | None, last_id: int) -> None:
    _set_json(db, CURSOR_KEY.format(key), {"log_id": log_id, "last_id": last_id})


_status: dict[str, dict] = {}
_status_lock = threading.Lock()
_status_saved = {"at": 0.0}


def set_status(key: str, session_factory=SessionLocal, force: bool = False, **fields) -> None:
    """In memory, and in app_settings for the pages (every few seconds, or now when the state changes)."""
    with _status_lock:
        cur = _status.setdefault(key, {})
        changed = fields.get("state") is not None and fields.get("state") != cur.get("state")
        cur.update(fields, updated_at=_now())
        snapshot = json.loads(json.dumps(_status))
        due = force or changed or time.monotonic() - _status_saved["at"] > 5
        if due:
            _status_saved["at"] = time.monotonic()
    if due:
        db = session_factory()
        try:
            _set_json(db, STATUS_KEY, snapshot)
        except Exception:                       # noqa: BLE001 - the state on a page must never stop the link
            db.rollback()
        finally:
            db.close()


def status(db) -> dict:
    """For the pages: {key: {name, state, since, last_detection, error, next_try_at, ...}}."""
    return _get_json(db, STATUS_KEY) or {}


# ─────────────────────────────────────────────────────────────── one identification

def _one(db, server, t: dict, msg: dict, domains_cache: dict) -> dict:
    from app.services import face_events
    if time.monotonic() - domains_cache.get("at", 0) > 300:
        domains_cache.update(at=time.monotonic(), domains=face_events.company_domains(db))
    try:
        seen = face_events.parse_seen_at(msg.get("seen_at"))
    except face_events.SeenAtError as err:
        return {"recorded": False, "reason": str(err)}
    return face_events.process(db, server, msg, via="link", seen_at=seen, domains=domains_cache["domains"],
                               also_default=bool(t.get("covers_default")))


def handle(session_factory, t: dict, msg: dict, domains_cache: dict) -> dict:
    """One "detection" message -> a punch (services/face_events.py). Runs in a worker thread."""
    from app.models.device import FaceServer
    db = session_factory()
    try:
        server = db.get(FaceServer, t["server_id"]) if t.get("server_id") else None
        return _one(db, server, t, msg, domains_cache)
    finally:
        db.close()


def handle_batch(session_factory, t: dict, msgs: list[dict], domains_cache: dict, log_id) -> list[dict]:
    """Detections in a row -> punches with one session; the cursor saved once, after the last one done."""
    from app.models.device import FaceServer
    db = session_factory()
    out: list[dict] = []
    try:
        server = db.get(FaceServer, t["server_id"]) if t.get("server_id") else None
        try:
            for msg in msgs:
                out.append(_one(db, server, t, msg, domains_cache))
        finally:
            if out:
                db.rollback()
                save_cursor(db, t["key"], log_id, int(msgs[len(out) - 1]["id"]))
        return out
    finally:
        db.close()


# ─────────────────────────────────────────────────────────────── the connection

async def run_link(t: dict, stop: asyncio.Event, session_factory=SessionLocal, connect=None) -> None:
    """Keep one model's link open until `stop` is set. `connect`: tests pass their own."""
    import websockets
    connect = connect or websockets.connect
    key, attempt, domains_cache = t["key"], 0, {}
    set_status(key, session_factory, force=True, name=t["name"], url=t["url"], state="connecting", error=None)
    while not stop.is_set():
        db = session_factory()
        try:
            cursor = load_cursor(db, key)
        finally:
            db.close()
        url = ws_url(t, cursor)
        headers = {"X-API-Key": t["api_key"]} if t["api_key"] else {}
        error = None
        try:
            async with connect(url, additional_headers=headers, open_timeout=OPEN_TIMEOUT,
                               ping_interval=20, ping_timeout=20, max_size=8 * 2 ** 20) as ws:
                set_status(key, session_factory, state="connected", since=_now(), error=None, next_try_at=None)
                attempt = 0
                log_id = (cursor or {}).get("log_id")
                async for msg in _grouped(ws, stop):
                    if isinstance(msg, list):            # detections: a backlog comes as one batch
                        results = await asyncio.to_thread(handle_batch, session_factory, t, msg, domains_cache,
                                                          log_id)
                        seen = [(m, r) for m, r in zip(msg, results) if not r.get("skipped")]
                        if seen:
                            m, result = seen[-1]
                            set_status(key, session_factory, force=True, last_detection={
                                "id": m["id"], "at": m.get("seen_at"), "name": m.get("name"),
                                "camera": m.get("camera_name"), "punch": result.get("punch"),
                                "recorded": result.get("recorded", True), "reason": result.get("reason")})
                        continue
                    kind = msg.get("type")
                    if kind == "hello":
                        if cursor is None or msg.get("log_id") != log_id and cursor.get("last_id") is None:
                            # first time: from now on, nothing old is replayed into attendance
                            db = session_factory()
                            try:
                                save_cursor(db, key, msg.get("log_id"), int(msg.get("last_id") or 0))
                            finally:
                                db.close()
                        log_id = msg.get("log_id")
                        set_status(key, session_factory, model_last_id=msg.get("last_id"))
                    elif kind == "gap":
                        set_status(key, session_factory, force=True,
                                   warning=f"Some identifications were dropped by the model before they were read "
                                           f"(after #{msg.get('after')}; it keeps them 48 h)")
                    elif kind == "ping":
                        set_status(key, session_factory, last_ping=_now(), model_last_id=msg.get("last_id"))
                    elif kind == "error":
                        error = msg.get("error") or "the model refused the link"
                        break
        except Exception as err:                # noqa: BLE001 - any failure: report it, wait, try again
            error = _explain(err, t["url"])
        if stop.is_set():
            break
        wait = BACKOFF[min(attempt, len(BACKOFF) - 1)]
        attempt += 1
        set_status(key, session_factory, force=True, state="reconnecting",
                   error=error or "The model closed the link", next_try_at=_in(wait))
        try:
            await asyncio.wait_for(stop.wait(), timeout=wait)
        except asyncio.TimeoutError:
            pass
    set_status(key, session_factory, force=True, state="stopped")


BATCH_MAX = 200


async def _grouped(ws, stop: asyncio.Event):
    """The messages (parsed) as they come; detections already waiting in a row come as one list."""
    q: asyncio.Queue = asyncio.Queue()

    async def pump():
        try:
            async for raw in _messages(ws, stop):
                q.put_nowait(json.loads(raw))
        finally:
            q.put_nowait(None)
    reader = asyncio.create_task(pump())
    held: list = []
    try:
        while True:
            msg = held.pop() if held else await q.get()
            if msg is None:
                break
            if msg.get("type") != "detection":
                yield msg
                continue
            batch = [msg]
            while len(batch) < BATCH_MAX and not q.empty():
                nxt = q.get_nowait()
                if nxt is None or nxt.get("type") != "detection":
                    held.append(nxt)
                    break
                batch.append(nxt)
            yield batch
        await reader                     # the reader's error (e.g. the link closed) goes to the caller
    finally:
        reader.cancel()


async def _messages(ws, stop: asyncio.Event):
    """The socket's messages until it closes or `stop` is set."""
    while not stop.is_set():
        try:
            yield await asyncio.wait_for(ws.recv(), timeout=1)
        except asyncio.TimeoutError:
            continue


def _in(seconds: float) -> str:
    return datetime.fromtimestamp(time.time() + seconds, timezone.utc).isoformat(timespec="seconds")


def _explain(err: Exception, url: str) -> str:
    status = getattr(getattr(err, "response", None), "status_code", None)
    if status in (403, 404):
        # FastAPI answers 403 to a WebSocket path it doesn't have; a wrong key is a 4401 close after the
        # handshake (below), so this is an older model (or a proxy that blocks the path)
        return (f"The model at {url} has no live link (/ws/detections, HTTP {status}): deploy the 2026-11-24 "
                f"version of the model or later")
    if status == 401:
        return f"The model at {url} refused the link (HTTP 401): check its API key"
    if status:
        return f"The model at {url} answered HTTP {status}"
    code = getattr(err, "code", None) or getattr(getattr(err, "rcvd", None), "code", None)
    if code == 4401:
        return "The model refused the API key"
    if isinstance(err, asyncio.TimeoutError):
        return f"The model at {url} didn't answer in {OPEN_TIMEOUT} s"
    return f"Can't reach the model at {url} ({type(err).__name__})"


# ─────────────────────────────────────────────────────────────── the background thread

class _Links:
    """One asyncio loop in a background thread; one task per model."""

    def __init__(self):
        self.loop: asyncio.AbstractEventLoop | None = None
        self.thread: threading.Thread | None = None
        self.tasks: dict[str, tuple] = {}          # key -> (fingerprint, task, stop event)
        self.lock = threading.Lock()

    def _start_loop(self):
        if self.thread and self.thread.is_alive():
            return
        self.loop = asyncio.new_event_loop()
        self.thread = threading.Thread(target=self.loop.run_forever, daemon=True, name="model-link")
        self.thread.start()

    def ensure(self, wanted: list[dict]) -> None:
        """Links for exactly `wanted`; a changed address or key: that link starts over."""
        with self.lock:
            self._start_loop()
            want = {t["key"]: t for t in wanted}
            for key, (fp, task, stop) in list(self.tasks.items()):
                if key not in want or _fingerprint(want[key]) != fp or task.done():
                    self.loop.call_soon_threadsafe(stop.set)
                    del self.tasks[key]
            for key, t in want.items():
                if key not in self.tasks:
                    stop = asyncio.Event()
                    fut = asyncio.run_coroutine_threadsafe(_start(t, stop), self.loop)
                    task = fut.result(timeout=5)
                    self.tasks[key] = (_fingerprint(t), task, stop)

    def stop_all(self) -> None:
        with self.lock:
            for _, _, stop in self.tasks.values():
                if self.loop:
                    self.loop.call_soon_threadsafe(stop.set)
            self.tasks.clear()


async def _start(t: dict, stop: asyncio.Event) -> asyncio.Task:
    return asyncio.get_running_loop().create_task(run_link(t, stop))


links = _Links()


def supervise() -> None:
    """Scheduler job (every 15 s, only in the process holding the scheduler lock)."""
    db = SessionLocal()
    try:
        wanted = targets(db)
    finally:
        db.close()
    links.ensure(wanted)


def stop_all() -> None:
    links.stop_all()
