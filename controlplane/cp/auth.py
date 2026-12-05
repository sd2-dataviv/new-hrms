"""The operator's sign-in: CP_OPERATOR_EMAIL and a scrypt hash (python -m cp.tools hash-password), a signed
session cookie (8 h, HttpOnly, SameSite=Strict) and an X-CP header on every call (no cross-site requests).
5 wrong passwords lock the sign-in for 15 minutes."""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import time

from fastapi import HTTPException, Request

from cp import config, sealing

COOKIE = "cp_op"
SESSION_SECONDS = 8 * 3600
LOCK_AFTER, LOCK_FOR = 5, 15 * 60
_fails: dict[str, list[float]] = {}


def hash_password(password: str, n: int = 2**14) -> str:
    salt = secrets.token_bytes(16)
    h = hashlib.scrypt(password.encode(), salt=salt, n=n, r=8, p=1, dklen=32)
    return f"scrypt${n}${base64.b64encode(salt).decode()}${base64.b64encode(h).decode()}"


def check_password(password: str, stored: str) -> bool:
    try:
        kind, n, salt, h = stored.split("$")
        if kind != "scrypt":
            return False
        got = hashlib.scrypt(password.encode(), salt=base64.b64decode(salt), n=int(n), r=8, p=1, dklen=32)
        return hmac.compare_digest(got, base64.b64decode(h))
    except (ValueError, TypeError):
        return False


def _sig(blob: str) -> str:
    return hmac.new(sealing.derived("operator-session"), blob.encode(), hashlib.sha256).hexdigest()


def make_session(email: str) -> str:
    blob = base64.urlsafe_b64encode(json.dumps({"e": email, "x": int(time.time()) + SESSION_SECONDS}).encode()).decode()
    return f"{blob}.{_sig(blob)}"


def read_session(token: str | None) -> str | None:
    if not token or "." not in token:
        return None
    blob, sig = token.rsplit(".", 1)
    if not hmac.compare_digest(_sig(blob), sig):
        return None
    try:
        data = json.loads(base64.urlsafe_b64decode(blob))
    except ValueError:
        return None
    if data.get("x", 0) < time.time() or data.get("e") != config.settings.operator_email:
        return None
    return data["e"]


def login(email: str, password: str, ip: str) -> str:
    s = config.settings
    recent = [t for t in _fails.get(ip, []) if t > time.time() - LOCK_FOR]
    _fails[ip] = recent
    if len(recent) >= LOCK_AFTER:
        raise HTTPException(423, "Too many wrong tries. Try again in 15 minutes.")
    ok = (s.operator_email and s.operator_password_hash and hmac.compare_digest(email.strip().lower(), s.operator_email)
          and check_password(password, s.operator_password_hash))
    if not ok:
        recent.append(time.time())
        raise HTTPException(401, "Wrong email or password")
    _fails.pop(ip, None)
    return make_session(s.operator_email)


def operator(request: Request) -> str:
    if request.method not in ("GET", "HEAD") and request.headers.get("x-cp") != "1":
        raise HTTPException(403, "Missing X-CP header")
    who = read_session(request.cookies.get(COOKIE))
    if not who:
        raise HTTPException(401, "Sign in to the operator console")
    return who
