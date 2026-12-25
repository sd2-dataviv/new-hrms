"""34 D: cloud mode. The plan the control plane sets on this stack (limits, modules, billing state).

  plan(db)              the plan, or None (standalone: nothing changes)
  set_plan(db, data)    from the signed /api/cloud/plan call
  gate(method, path)    a refusal (status, text) for a switched-off module, read-only or suspended
  verify(...)           the control plane's HMAC signature
  install_limit()       refuses an employee over the plan's limit (any code path, at flush)
"""
from __future__ import annotations

import hashlib
import hmac
import json
import threading
import time
from datetime import datetime

from fastapi import HTTPException
from sqlalchemy import event, func
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.app_setting import AppSetting

KEY = "cloud.plan"
CACHE_SECONDS = 10
SKEW_SECONDS = 300

MODULES = {
    "payroll": ("/api/payroll", "/api/payouts", "/api/salary", "/api/advances", "/api/tax", "/api/gulf",
                "/api/payees", "/api/benchmarks"),
    "hiring": ("/api/recruit", "/api/public/careers", "/api/public/interview", "/api/public/hiring"),
    "learning": ("/api/learning", "/api/public/learning"),
    "gate": ("/api/gate",),
    "field": ("/api/field",),
    "ai": ("/api/llm", "/api/ai", "/api/reviews", "/mcp"),
}
LABELS = {"payroll": "Payroll", "hiring": "Hiring", "learning": "Learning", "gate": "Gate pass",
          "field": "Field staff", "ai": "AI"}
STATES = ("active", "trial", "past_due", "grace", "read_only", "suspended")
ALWAYS = ("/api/auth", "/api/cloud", "/api/billing", "/api/plan", "/api/health", "/api/system")
CAPTURE = ("/iclock", "/api/iclock", "/api/kiosk", "/api/attendance/detected", "/api/face/checkin",
           "/api/cctv/events", "/api/cctv/heartbeat")     # 68: detection never stops over billing
READS = ("GET", "HEAD", "OPTIONS")

_lock = threading.Lock()
_cache: dict = {"at": 0.0, "plan": None}


def _under(path: str, prefixes) -> bool:
    return any(path == p or path.startswith(p + "/") for p in prefixes)


# ─────────────────────────────────────────────────────────────── the plan

def _load(db: Session) -> dict | None:
    row = db.get(AppSetting, KEY)
    if row is None or not row.value:
        return None
    try:
        data = json.loads(row.value)
    except (TypeError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def plan(db: Session | None = None) -> dict | None:
    now = time.monotonic()
    if now - _cache["at"] < CACHE_SECONDS:
        return _cache["plan"]
    if db is None:
        from app.core.database import SessionLocal
        s = SessionLocal()
        try:
            value = _load(s)
        except Exception:  # noqa: BLE001  (no table yet, database down): standalone until it answers
            value = None
        finally:
            s.close()
    else:
        value = _load(db)
    with _lock:
        _cache.update(at=now, plan=value)
    return value


def forget() -> None:
    with _lock:
        _cache.update(at=0.0, plan=None)


def clean(data: dict) -> dict:
    mods = data.get("modules") or {}
    if not isinstance(mods, dict):
        raise HTTPException(422, "modules must be an object")
    state = str(data.get("state") or "active")
    if state not in STATES:
        raise HTTPException(422, f"state must be one of {', '.join(STATES)}")
    limit = data.get("max_employees")
    if limit is not None and (not isinstance(limit, int) or limit < 1):
        raise HTTPException(422, "max_employees must be a whole number above 0, or null")
    return {"plan": str(data.get("plan") or "")[:40], "label": str(data.get("label") or data.get("plan") or "")[:80],
            "max_employees": limit, "modules": {m: bool(mods.get(m, True)) for m in MODULES},
            "state": state, "notice": str(data.get("notice") or "")[:300] or None,
            "trial_ends": data.get("trial_ends"), "period_end": data.get("period_end"),
            "updated_at": datetime.utcnow().isoformat() + "Z"}


def set_plan(db: Session, data: dict | None) -> dict | None:
    """None clears the plan (back to standalone)."""
    row = db.get(AppSetting, KEY)
    value = clean(data) if data is not None else None
    if row is None:
        row = AppSetting(key=KEY)
        db.add(row)
    row.value = json.dumps(value) if value is not None else None
    db.commit()
    with _lock:
        _cache.update(at=time.monotonic(), plan=value)
    return value


def modules_off(p: dict | None) -> list[str]:
    if not p:
        return []
    return [m for m, on in (p.get("modules") or {}).items() if not on]


def module_of(path: str) -> str | None:
    for m, prefixes in MODULES.items():
        if _under(path, prefixes):
            return m
    return None


def gate(method: str, path: str, p: dict | None) -> tuple[int, str, str] | None:
    """(status, text, code) to refuse the call, or None."""
    if not p or _under(path, ALWAYS):
        return None
    state = p.get("state") or "active"
    if state == "suspended":
        return (403, "This account is suspended. An admin can see why and pay on the Billing page.", "plan_suspended")
    m = module_of(path)
    if m and m in modules_off(p):
        return (403, f"The {LABELS[m]} module is not in your plan. An admin can add it on the Billing page.",
                "module_off")
    if state == "read_only" and method.upper() not in READS and not _under(path, CAPTURE):
        return (403, "The account is read-only until the payment is made: you can view and export, not change. "
                     "An admin can pay on the Billing page.", "plan_read_only")
    return None


def check_ai(db: Session | None = None) -> str | None:
    """A reason the AI may not be used (the plan, or 50 E: every company, turns it off), or None."""
    from app.services import company_kind
    try:
        p = plan(db)
    except Exception:  # noqa: BLE001  (a stand-in session in tests, no table yet)
        return None
    if isinstance(p, dict) and "ai" in modules_off(p):
        return "AI is not in your plan. An admin can add it on the Billing page."
    try:
        if "ai" in company_kind.off_everywhere(db):
            return company_kind.off_text("ai")
    except Exception:  # noqa: BLE001
        return None
    return None


# ─────────────────────────────────────────────────────────────── the control plane's signature

def body_hash(body: bytes) -> str:
    return hashlib.sha256(body or b"").hexdigest()


def sign(secret: str, ts: str, method: str, path: str, body: bytes) -> str:
    msg = f"{ts}\n{method.upper()}\n{path}\n{body_hash(body)}".encode()
    return hmac.new(secret.encode(), msg, hashlib.sha256).hexdigest()


def verify(secret: str, ts: str | None, sig: str | None, method: str, path: str, body: bytes,
           now: float | None = None) -> None:
    if not secret:
        raise HTTPException(404, "Not found")
    try:
        t = int(ts or "")
    except ValueError:
        raise HTTPException(401, "Bad signature")
    if abs((now or time.time()) - t) > SKEW_SECONDS:
        raise HTTPException(401, "The signed call is too old or from the future")
    if not sig or not hmac.compare_digest(sign(secret, str(t), method, path, body), sig):
        raise HTTPException(401, "Bad signature")


# ─────────────────────────────────────────────────────────────── the employee limit

def active_count(db: Session) -> int:
    from app.models.employee import Employee
    return (db.query(func.count(Employee.id)).execution_options(skip_scope=True)
            .filter(Employee.is_active == True).scalar() or 0)  # noqa: E712


def _before_flush(session: Session, flush_context, instances) -> None:
    from app.models.employee import Employee
    from sqlalchemy import inspect as sa_inspect
    added = sum(1 for o in session.new if isinstance(o, Employee) and o.is_active is not False)
    for o in session.dirty:
        if isinstance(o, Employee) and o.is_active:
            hist = sa_inspect(o).attrs.is_active.history
            if hist.deleted and hist.deleted[0] is False:
                added += 1
    if not added:
        return
    with session.no_autoflush:
        try:
            p = plan(session)
        except Exception:  # noqa: BLE001
            p = None
        limit = (p or {}).get("max_employees")
        if not limit:
            return
        have = active_count(session)
    if have + added > limit:
        raise HTTPException(403, f"Your plan allows {limit} active employees and you have {have}. "
                                 f"An admin can upgrade on the Billing page.")


_installed = False


def install_limit() -> None:
    global _installed
    if not _installed:
        event.listen(Session, "before_flush", _before_flush)
        _installed = True
