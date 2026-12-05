"""The signed calls between the control plane and a client stack: HMAC-SHA256 with the client's CLOUD_SECRET over
time, method, path and the body's hash (the same scheme as the HRMS's app/services/cloud_plan.py)."""
from __future__ import annotations

import hashlib
import hmac
import json
import time

import httpx

SKEW_SECONDS = 300


def sign(secret: str, ts: str, method: str, path: str, body: bytes) -> str:
    msg = f"{ts}\n{method.upper()}\n{path}\n{hashlib.sha256(body or b'').hexdigest()}".encode()
    return hmac.new(secret.encode(), msg, hashlib.sha256).hexdigest()


def headers(secret: str, method: str, path: str, body: bytes, ts: int | None = None) -> dict:
    t = str(int(ts if ts is not None else time.time()))
    return {"X-HRMS-Cloud-Time": t, "X-HRMS-Cloud-Sig": sign(secret, t, method, path, body),
            "Content-Type": "application/json"}


def valid(secret: str, ts: str | None, sig: str | None, method: str, path: str, body: bytes,
          now: float | None = None) -> bool:
    try:
        t = int(ts or "")
    except ValueError:
        return False
    if abs((now or time.time()) - t) > SKEW_SECONDS or not sig:
        return False
    return hmac.compare_digest(sign(secret, str(t), method, path, body), sig)


def call(base: str, secret: str, method: str, path: str, payload=None, timeout: float = 20,
         transport: httpx.BaseTransport | None = None) -> httpx.Response:
    body = json.dumps(payload).encode() if payload is not None else b""
    with httpx.Client(timeout=timeout, transport=transport) as c:
        return c.request(method, base.rstrip("/") + path, content=body or None,
                         headers=headers(secret, method, path, body))
