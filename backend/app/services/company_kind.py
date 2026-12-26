"""Roadmap 50 E: the kind of company (factory, office, IT, all) and the feature modules it switches off.

  MODULES / KINDS / PRESETS   the one list of modules (label, own API prefixes) and what each kind switches off
  kind_of(e), off_of(e)       a company's kind ("all" when not set) and its modules off
  settings_in(payload)        kind / modules_off sent by the system root, as rules entries
  off_for(db, user)           the modules off in this person's menu (HR: off in every company they cover)
  off_everywhere(db)          the modules off in every active company (cached 10 s, for the API gate)
  gate(path)                  a refusal for a module off in every company, or None
                              (56 C1: get_current_user refuses one off in the person's own company)

Kept in legal_entities.rules ("kind", "modules_off"), no column of their own; only the system root changes them.
A company with no kind saved is "all" with nothing off.
"""
from __future__ import annotations

import threading
import time

from sqlalchemy.orm import Session

from app.services import cloud_plan

RULE_KEYS = ("kind", "modules_off")
CACHE_SECONDS = cloud_plan.CACHE_SECONDS
ONLY_ROOT = "Only the system admin changes the kind of company and its features"

# key: (label, its own API prefixes); a key also in cloud_plan.MODULES adds the cloud's prefixes
MODULES = {
    "factory": ("Factory Floor", ("/api/factory", "/api/shopfloor")),
    "cameras": ("Face & CCTV Attendance", ()),             # menu only: face punches and capture are never refused
    "contract": ("Contract Labour", ("/api/contract-labour", "/api/agencies")),
    "manpower": ("Manpower Plan", ("/api/manpower",)),
    "gate": ("Gate & Visitors", ()),
    "field": ("Field Staff", ()),
    "timesheets": ("Project Timesheets", ("/api/timesheets",)),
    "goals": ("Goals & Check-ins", ("/api/okrs", "/api/feedback", "/api/one-on-ones")),
    "interns": ("Interns", ("/api/internships",)),
    "hiring": ("Hiring", ()),
    "learning": ("Learning", ()),
    "ai": ("AI", ()),
    # 53: more of the menu a company can do without (menu only; data is kept)
    "payroll": ("Payroll", ()),
    "expenses": ("Expenses", ()),
    "performance": ("Performance Reviews", ()),
    "surveys": ("Surveys", ()),
    "helpdesk": ("Helpdesk", ()),
    "assets": ("Assets", ()),
    "relations": ("Employee Relations", ()),
    "shifts": ("Shifts", ()),
    "feed": ("Company Feed", ()),
    "journeys": ("Onboarding Journeys", ()),
    "probation": ("Probation", ()),
    "benefits": ("Benefits", ()),
    "tax_in": ("India Income Tax", ()),
    "insights": ("Analytics", ()),
    "esign": ("Agreements & E-sign", ()),
    "orgchart": ("Org Chart", ()),
    "cctv": ("CCTV Alerts", ("/api/cctv",)),                  # 68: opt-in (OPT_IN)
    "supplies": ("Supplies", ("/api/supplies",)),             # §76: opt-in (OPT_IN)
}
# 53: only these refuse API calls when off everywhere; the others hide pages only
GATED = ("factory", "cameras", "contract", "manpower", "gate", "field", "timesheets", "goals", "interns", "hiring",
         "learning", "ai", "cctv")
# 68: off for every company until switched on (rules["modules_on"]), whatever its kind or saved list
OPT_IN = ("cctv",)
GATED = GATED + ("supplies",)                                 # §76: refused when off, and opt-in
OPT_IN = OPT_IN + ("supplies",)
PREFIXES = {m: tuple(cloud_plan.MODULES.get(m, ())) + own for m, (_, own) in MODULES.items() if m in GATED}

KINDS = {
    "factory": ("Factory", "Plant, workshop, warehouse"),
    "office": ("Office", "Trading, services, sales"),
    "it": ("IT & Software", "Projects and teams"),
    "firm": ("Firm", "CA, law, consultancy"),
    "retail": ("Retail & Shops", "Shops and outlets"),
    "construction": ("Construction & Sites", "Project sites and field crews"),
    "all": ("All Features", "Everything, as today"),
}
PRESETS = {
    "factory": ("timesheets", "goals", "interns"),
    "office": ("factory", "cameras", "contract", "manpower"),
    "it": ("factory", "cameras", "contract", "manpower", "gate", "field"),
    "firm": ("factory", "cameras", "contract", "manpower", "gate", "field", "shifts"),
    "retail": ("factory", "contract", "manpower", "timesheets", "goals", "interns"),
    "construction": ("factory", "timesheets", "goals"),
    "all": (),
}
PAY_MODE = {"factory": "attendance", "office": "fixed", "it": "fixed", "firm": "fixed", "retail": "attendance",
            "construction": "attendance"}

_lock = threading.Lock()
_cache: dict = {"at": 0.0, "off": frozenset()}


def catalog() -> dict:
    return {"kinds": [{"key": k, "label": label, "description": text} for k, (label, text) in KINDS.items()],
            "modules": [{"key": m, "label": label} for m, (label, _) in MODULES.items()],
            "presets": {k: list(v) for k, v in PRESETS.items()}, "pay_mode": dict(PAY_MODE)}


def ordered(keys) -> list[str]:
    """Known module keys, once each, in the list's order."""
    keys = set(keys or ())
    return [m for m in MODULES if m in keys]


def check_kind(v):
    if v is not None and v not in KINDS:
        raise ValueError(f"kind must be one of {', '.join(KINDS)}")
    return v


def check_modules(v):
    if v is None:
        return v
    unknown = [k for k in v if k not in MODULES]
    if unknown:
        raise ValueError(f"Unknown module {unknown[0]}: use {', '.join(MODULES)}")
    return ordered(v)


def kind_of(e) -> str:
    v = (e.rules or {}).get("kind") if e is not None else None
    return v if v in KINDS else "all"


def off_of(e) -> list[str]:
    rules = (e.rules or {}) if e is not None else {}
    v = rules.get("modules_off")
    off = (set(v) if isinstance(v, list) else set(PRESETS[kind_of(e)])) - set(OPT_IN)   # 68: opt-in: modules_on only
    on = set(rules.get("modules_on") or ())
    return ordered(off | {m for m in OPT_IN if m not in on})


def settings_in(payload) -> dict:
    """The kind / modules off a create / update payload sends; a kind alone brings its preset."""
    sent = payload.model_dump(exclude_unset=True)
    kind, off = sent.get("kind"), sent.get("modules_off")
    if kind is None and off is None:
        return {}
    out = {"kind": kind} if kind is not None else {}
    out["modules_off"] = ordered(off) if off is not None else list(PRESETS[kind])
    if off is not None:                                  # 68: an opt-in module left out of the list is on
        out["modules_on"] = [m for m in OPT_IN if m not in off]
    return out


def sent(payload) -> bool:
    return bool(payload.model_fields_set & set(RULE_KEYS))


# ─────────────────────────────────────────────────────────────── who sees what

def _common(entities) -> frozenset:
    """Modules off in every one of these companies (none given: nothing off)."""
    out = None
    for e in entities:
        off = set(off_of(e))
        out = off if out is None else out & off
    return frozenset(out or ())


def _active(db: Session, ids=None) -> list:
    from app.models.org import LegalEntity
    q = db.query(LegalEntity).execution_options(skip_scope=True).filter(LegalEntity.is_active == True)  # noqa: E712
    if ids is not None:
        q = q.filter(LegalEntity.id.in_(ids or [-1]))
    return q.all()


def off_for(db: Session, user) -> list[str]:
    """An employee or manager: their company's. HR: off in every active company they cover (Group HR: all)."""
    from app.models.org import HRScope
    from app.services import org_scope
    if user.role == "admin":
        ids = {i for (i,) in db.query(HRScope.entity_id).execution_options(skip_scope=True)
               .filter(HRScope.employee_id == user.id)}
        ents = _active(db, ids if ids else None)
        return ordered(_common(ents) if ents else off_everywhere(db))
    e = org_scope.entity_of(db, user) or org_scope.default_entity(db)
    return off_of(e) if e is not None else []


def off_everywhere(db: Session | None = None) -> frozenset:
    now = time.monotonic()
    if now - _cache["at"] < CACHE_SECONDS:
        return _cache["off"]
    if db is None:
        from app.core import database
        s = database.SessionLocal()
        try:
            value = _common(_active(s))
        except Exception:  # noqa: BLE001  (no table yet, database down): nothing refused until it answers
            value = frozenset()
        finally:
            s.close()
    else:
        value = _common(_active(db))
    with _lock:
        _cache.update(at=now, off=value)
    return value


def forget() -> None:
    with _lock:
        _cache.update(at=0.0, off=frozenset())


# ─────────────────────────────────────────────────────────────── the API gate

def module_of(path: str) -> str | None:
    if cloud_plan._under(path, cloud_plan.ALWAYS + cloud_plan.CAPTURE):
        return None
    return next((m for m, prefixes in PREFIXES.items() if prefixes and cloud_plan._under(path, prefixes)), None)


def off_text(m: str) -> str:
    return f"{MODULES[m][0]} is switched off for every company. The system admin can switch it on in the System Console."


def company_off_text(m: str) -> str:
    return f"{MODULES[m][0]} is switched off for your company. Ask your system admin to switch it on."


def gate(path: str) -> tuple[int, str, str] | None:
    """(status, text, code) for a call to a module off in every active company, or None."""
    m = module_of(path)
    if m is None or m not in off_everywhere():
        return None
    return (403, off_text(m), "module_off_company")
