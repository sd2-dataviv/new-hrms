"""
HR sign-in with the 2-step phone code on a test stack (the code is read from the test outbox, message_logs).

  hr_token(emp_id)   an access token for admin@company.com (1) or Anusha (43); the session is kept in
                     FILES_DIR/results/.hr_sessions.json and renewed with /auth/refresh (each refresh token works
                     once), so a re-run needs no new code. Waits out the 5-codes-an-hour limit instead of failing.
  hr_req(emp_id, method, path, **kw) / hr_try(...)   like common.req / try_req, as that HR person
"""
from __future__ import annotations

import json
import os
import subprocess
import time

import httpx

from scripts.demo_company.common import ApiError, _detail, _url, folder

HR = {1: ("admin@company.com", "admin123"), 43: ("anusha.varma@shreeji-auto.example", "Shreeji@2026")}
DB = ["docker", "exec", os.environ.get("DEMO_DB_CONTAINER", "hrms-runs-db-1"), "psql", "-U", "hr_user", "-d", "hr_manager", "-t", "-A", "-c"]
FILE = folder("results") / ".hr_sessions.json"
_c = httpx.Client(timeout=180)
_live: dict[int, str] = {}


def _sql(q: str) -> str:
    return subprocess.run(DB + [q], capture_output=True, text=True).stdout.strip()


def _saved() -> dict:
    try:
        return json.loads(FILE.read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        return {}


def _save(emp_id: int, refresh: str) -> None:
    s = _saved()
    s[str(emp_id)] = refresh
    FILE.write_text(json.dumps(s), encoding="utf-8")


def _code(emp_id: int, after: str) -> str | None:
    for _ in range(15):
        out = _sql(f"select left(body,6) || '|' || created_at from message_logs where employee_id={emp_id} "
                   "order by id desc limit 1;")
        if "|" in out:
            code, at = out.split("|", 1)
            if at > after and code.isdigit():
                return code
        time.sleep(1)
    return None


def _sign_in(emp_id: int) -> str:
    email, pw = HR[emp_id]
    for attempt in range(20):
        before = _sql(f"select coalesce(max(created_at)::text,'') from message_logs where employee_id={emp_id};")
        r = _c.post(_url("/auth/login"), json={"email": email, "password": pw})
        if r.status_code == 429:
            print(f"  sign-in of {email} rate limited: waiting 5 min")
            time.sleep(300)
            continue
        j = r.json()
        if "access_token" in j:
            _save(emp_id, j.get("refresh_token") or "")
            return j["access_token"]
        if "mfa_token" not in j:
            raise ApiError("POST", "/auth/login", r.status_code, _detail(r), {"email": email})
        code = _code(emp_id, before)
        if code is None:                          # no new code: the hourly limit or the 60 s resend wait
            print(f"  no new sign-in code for {email} yet: waiting")
            time.sleep(70 if attempt < 2 else 600)
            continue
        v = _c.post(_url("/auth/mfa/verify"), json={"mfa_token": j["mfa_token"], "code": code, "method": "code"})
        if v.status_code == 200 and "access_token" in v.json():
            _save(emp_id, v.json().get("refresh_token") or "")
            return v.json()["access_token"]
        print(f"  code refused for {email}: {v.status_code} {v.text[:200]}; waiting")
        time.sleep(70)
    raise RuntimeError(f"HR sign-in failed for {email}")


def _refresh(emp_id: int) -> str | None:
    rt = _saved().get(str(emp_id))
    if not rt:
        return None
    r = _c.post(_url("/auth/refresh"), json={"refresh_token": rt})
    if r.status_code != 200:
        return None
    j = r.json()
    _save(emp_id, j.get("refresh_token") or "")
    return j.get("access_token")


def hr_token(emp_id: int = 1, fresh: bool = False) -> str:
    if not fresh and emp_id in _live:
        return _live[emp_id]
    tok = _refresh(emp_id) or _sign_in(emp_id)
    _live[emp_id] = tok
    return tok


def hr_req(emp_id: int, method: str, path: str, ok=None, raw: bool = False, **kw):
    tok = hr_token(emp_id)
    for attempt in range(6):
        headers = {**kw.pop("headers", {}), "Authorization": f"Bearer {tok}"}
        r = _c.request(method, _url(path), headers=headers, **kw)
        if r.status_code == 401 and attempt == 0:
            tok = hr_token(emp_id, fresh=True)
            continue
        if r.status_code == 429:
            time.sleep(8 + attempt * 4)
            continue
        break
    good = ok if ok is not None else range(200, 300)
    if r.status_code not in good:
        raise ApiError(method, path, r.status_code, _detail(r), kw.get("json") if "json" in kw else kw.get("params"))
    if raw:
        return r
    if "json" in r.headers.get("content-type", "") and r.content:
        return r.json()
    return r if r.content else None


def hr_try(emp_id: int, *a, **kw):
    try:
        return True, hr_req(emp_id, *a, **kw)
    except ApiError as e:
        return False, e
