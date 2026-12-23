"""
60: each company's AI policy and its own AI server, set by the root (System Console -> Companies -> Edit -> AI).
Whether the assistant is on at all, and for whom, stays the company's setup answer "ai" (53).

  rules["ai"] = {"changes": bool, "pay": bool, "server": {"url", "key" (sealed), "model"}}
    changes  the assistant may offer changes (each still waits for the person's Approve); off: it only reads
    pay      it may answer about pay (salary, payslips, tax, advances, claims, payroll); off: those tools go
    server   this company's own AI server; none: the one in System Console -> Settings

  policy_of(entity) / for_user(db, user)     {"changes", "pay"}
  tool_ok(policy, tool)                      may the assistant offer this tool here
  server_of(entity)                          {"url", "api_key", "model"} or None
  view(entity) / save(entity, **values)      for the root (the key only as a hint)
"""
from __future__ import annotations

import inspect

from app.services import secretbox

DEFAULTS = {"changes": True, "pay": True}
_PAY: set[str] | None = None


def _rules(entity) -> dict:
    ai = ((entity.rules or {}) if entity is not None else {}).get("ai")
    return ai if isinstance(ai, dict) else {}


def policy_of(entity) -> dict:
    r = _rules(entity)
    return {k: bool(r.get(k, v)) for k, v in DEFAULTS.items()}


def for_user(db, user) -> dict:
    from app.services import org_scope
    return policy_of(org_scope.entity_of(db, user) if user is not None else None)


def pay_tools() -> set[str]:
    """The tools of the pay and payroll MCP modules."""
    global _PAY
    if _PAY is None:
        from app.mcp import pay_tools as a, payroll_tools as b
        _PAY = {n for m in (a, b) for n, f in inspect.getmembers(m, inspect.iscoroutinefunction)
                if not n.startswith("_") and f.__module__ == m.__name__}
    return _PAY


def tool_ok(policy: dict, tool: dict) -> bool:
    if not policy["changes"] and tool.get("policy") == "write":
        return False
    return policy["pay"] or tool.get("name") not in pay_tools()


def server_of(entity) -> dict | None:
    s = _rules(entity).get("server")
    if not isinstance(s, dict) or not (s.get("url") or "").strip():
        return None
    return {"url": s["url"].strip().rstrip("/"), "api_key": secretbox.open_(s["key"]) if s.get("key") else "",
            "model": (s.get("model") or "").strip()}


def view(entity) -> dict:
    s = server_of(entity)
    key = (s or {}).get("api_key") or ""
    return {**policy_of(entity),
            "server": {"url": s["url"], "model": s["model"], "api_key_set": bool(key),
                       "api_key_hint": f"…{key[-4:]}" if len(key) >= 8 else ("set" if key else "")} if s else None}


def save(entity, changes: bool | None = None, pay: bool | None = None, url: str | None = None,
         api_key: str | None = None, model: str | None = None) -> dict:
    """None = leave as is; url "" = back to the central server (its key and model go too); another url drops the
    old key. -> what changed, without the key's value."""
    r = dict(_rules(entity))
    before = view(entity)
    for k, v in (("changes", changes), ("pay", pay)):
        if v is not None:
            r[k] = bool(v)
    s = dict(r.get("server") or {})
    if url is not None:
        new = url.strip().rstrip("/")
        if not new:
            s, api_key, model = {}, None, None
        elif new != s.get("url"):
            s = {"url": new}                      # a new server: its key and model are given again
    if s:
        if api_key is not None:
            s["key"] = secretbox.seal(api_key.strip()) if api_key.strip() else None
        if model is not None:
            s["model"] = model.strip()
    r["server"] = s or None
    entity.rules = {**(entity.rules or {}), "ai": r}
    after = view(entity)
    return {k: {"from": before[k], "to": after[k]} for k in after if before[k] != after[k]}
