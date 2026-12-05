"""
Shared helpers for the demo-company stages. Everything goes through the HTTP API, never the database.

Run any stage from backend/:  .venv/Scripts/python -m scripts.demo_company.<stage_module>

  API                     base URL: env DEMO_API, default http://127.0.0.1:8041/api (stack 5195 only)
  FILES_DIR               C:\\Users\\Abhishek\\Downloads\\HRMS-5195-test-files (env DEMO_FILES overrides)
  folder(name)            FILES_DIR/<name>, created; e.g. folder("imports")
  ADMIN, PASSWORD         ("admin@company.com", "admin123"); the common password of demo people: Shreeji@2026

  login(email, password)  -> access token; cached per email (re-login on 401); waits out the login rate limit
  req(method, path, token=None, as_=None, ok=(200..299), **httpx_kwargs)
                          -> parsed JSON (or the httpx.Response for files / when raw=True). token: a token, or
                          as_=(email, password) to sign in first; default: the HR admin. Raises ApiError
                          (.status, .detail, .method, .path, .body) with the server's error detail.
  try_req(...)            the same, but returns (ok, result_or_ApiError) instead of raising
  upload(path, file_path, fields=None, token=None) multipart POST of a local file (field "file")
  items(data)             a list endpoint's rows, whether it returns a list or {"items": [...]}

  load_state() / save_state(state)   FILES_DIR/state.json: ids of everything created, shared by the stages
  update_state(**kv)      merge keys into state.json and save
  record(stage, feature, ok, note, files=[], **extra)
                          append a result to FILES_DIR/results/<stage>.json (one entry per feature; a re-run
                          replaces the entry of the same feature). Later combined into a report.
  bug(stage, title, request, response, expected)
                          append a bug to FILES_DIR/results/bugs.json (deduplicated by title)
"""
from __future__ import annotations

import json
import os
import time
from datetime import datetime
from pathlib import Path

import httpx

API = os.environ.get("DEMO_API", "http://127.0.0.1:8041/api").rstrip("/")
FILES_DIR = Path(os.environ.get("DEMO_FILES", r"C:\Users\Abhishek\Downloads\HRMS-5195-test-files"))
STATE_FILE = FILES_DIR / "state.json"
ADMIN = ("admin@company.com", "admin123")
PASSWORD = "Shreeji@2026"

_client = httpx.Client(timeout=120)
_tokens: dict[str, tuple[str, str]] = {}


class ApiError(Exception):
    def __init__(self, method, path, status, detail, body=None):
        self.method, self.path, self.status, self.detail, self.body = method, path, status, detail, body
        super().__init__(f"{method} {path} -> {status}: {json.dumps(detail, default=str)[:1500]}")


def folder(name: str) -> Path:
    p = FILES_DIR / name
    p.mkdir(parents=True, exist_ok=True)
    return p


def _url(path: str) -> str:
    if path.startswith("http"):
        return path
    return API + (path[4:] if path.startswith("/api/") else path)


def _detail(r: httpx.Response):
    try:
        j = r.json()
        return j.get("detail", j) if isinstance(j, dict) else j
    except ValueError:
        return r.text[:2000]


def login(email: str, password: str, fresh: bool = False) -> str:
    if not fresh and email in _tokens and _tokens[email][1] == password:
        return _tokens[email][0]
    for attempt in range(8):
        r = _client.post(_url("/auth/login"), json={"email": email, "password": password})
        if r.status_code == 429:
            time.sleep(8 + attempt * 4)
            continue
        if r.status_code != 200:
            raise ApiError("POST", "/auth/login", r.status_code, _detail(r), {"email": email})
        tok = r.json().get("access_token")
        if not tok:
            raise ApiError("POST", "/auth/login", r.status_code, r.json(), {"email": email})
        _tokens[email] = (tok, password)
        return tok
    raise ApiError("POST", "/auth/login", 429, "rate limited", {"email": email})


def forget(email: str) -> None:
    _tokens.pop(email, None)


def req(method: str, path: str, token: str | None = None, as_: tuple | None = None, ok=None, raw: bool = False,
        **kw):
    who = as_ or ADMIN
    tok = token or login(*who)
    for attempt in range(8):
        headers = {**kw.pop("headers", {}), "Authorization": f"Bearer {tok}"}
        r = _client.request(method, _url(path), headers=headers, **kw)
        if r.status_code == 401 and token is None and attempt == 0:
            tok = login(*who, fresh=True)
            continue
        if r.status_code == 429:
            time.sleep(8 + attempt * 4)
            continue
        break
    good = ok if ok is not None else range(200, 300)
    if r.status_code not in good:
        body = kw.get("json") if "json" in kw else kw.get("params")
        raise ApiError(method, path, r.status_code, _detail(r), body)
    if raw:
        return r
    ct = r.headers.get("content-type", "")
    if "json" in ct and r.content:
        return r.json()
    return r if r.content else None


def try_req(*a, **kw):
    try:
        return True, req(*a, **kw)
    except ApiError as e:
        return False, e


def upload(path: str, file_path, fields: dict | None = None, token: str | None = None, **kw):
    p = Path(file_path)
    mime = "text/csv" if p.suffix == ".csv" else \
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" if p.suffix == ".xlsx" else \
        "application/octet-stream"
    return req("POST", path, token=token, files={"file": (p.name, p.read_bytes(), mime)}, data=fields or {}, **kw)


def items(data):
    if isinstance(data, dict):
        for k in ("items", "rows", "results", "data"):
            if isinstance(data.get(k), list):
                return data[k]
    return data or []


def load_state() -> dict:
    try:
        return json.loads(STATE_FILE.read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        return {}


def save_state(state: dict) -> None:
    FILES_DIR.mkdir(parents=True, exist_ok=True)
    STATE_FILE.write_text(json.dumps(state, indent=2, default=str), encoding="utf-8")


def update_state(**kv) -> dict:
    s = load_state()
    s.update(kv)
    save_state(s)
    return s


def _append(file: Path, entry: dict, key: str) -> None:
    try:
        rows = json.loads(file.read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        rows = []
    rows = [r for r in rows if r.get(key) != entry.get(key)] + [entry]
    file.write_text(json.dumps(rows, indent=2, default=str), encoding="utf-8")


def record(stage: str, feature: str, ok: bool, note: str, files=(), **extra) -> None:
    entry = {"stage": stage, "feature": feature, "ok": bool(ok), "note": note,
             "files": [str(f) for f in files], "at": datetime.now().isoformat(timespec="seconds"), **extra}
    _append(folder("results") / f"{stage}.json", entry, "feature")
    print(f"[{'PASS' if ok else 'FAIL'}] {stage} / {feature}: {note}")


def bug(stage: str, title: str, request, response, expected: str) -> None:
    entry = {"stage": stage, "title": title, "request": request, "response": response, "expected": expected,
             "at": datetime.now().isoformat(timespec="seconds")}
    _append(folder("results") / "bugs.json", entry, "title")
    print(f"[BUG] {title}")
