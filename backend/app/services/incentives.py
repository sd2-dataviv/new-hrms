"""
Phase 7 (§66): incentive plans, worked out per period, approved by another pay HR person, then paid as pay inputs.

  plans                 save_plan, add_version, save_version (an unlocked one), plan_view, version_for, period_of
  measures              template / check / apply: the plan-period sheet; production and review ratings are read
  runs                  create_run, calculate (every input stored, inputs_sha256), change_line, submit, approve,
                        return_run, cancel_run, approve_line (a held-back own line); correction runs pay the difference
  payroll               production_switched (the shop floor's incentive comes only from runs), explain(record)

A formula's parts add up (per unit above a threshold, a percent of a measure, achievement slabs, a rating table, the
production incentive as entered), times an optional rating multiplier, times the pro-rata factor; then the cap.
Money is Decimal, rounded half up to the currency's places.
"""
from __future__ import annotations

import calendar
import hashlib
import json
import re
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.models.employee import Employee
from app.models.incentive import (CADENCES, MEASURE_SOURCES, MONTHS_OF, PART_KINDS, PLAN_KINDS, PRORATE,
                                  IncentiveLine, IncentiveMeasure, IncentivePlan, IncentivePlanVersion, IncentiveRun)
from app.models.pay_inputs import PayInput

SWITCH_KEY = "incentive_production_from"
MAX_MONEY = Decimal("100000000")
PAY_BASES = ("monthly", "daily", "hourly", "piece", "stipend")
KEY_RE = re.compile(r"[a-z][a-z0-9_]{0,29}")
CODE_RE = re.compile(r"[A-Z0-9][A-Z0-9_-]{0,29}")
RATINGS = ("1", "2", "3", "4", "5")
DECIDED = ("approved", "held_back", "outside_payroll")
PRODUCTION_DEFAULTS = {
    "eligibility": {"pay_basis": ["monthly", "daily", "hourly"]},
    "measures": [{"key": "production", "name": "Production above target", "source": "production", "unit": "money"}],
    "formula": {"parts": [{"kind": "production", "measure": "production"}], "cap": None, "min_payout": 0,
                "prorate": "full"}}


def _err(loc: list, msg: str) -> HTTPException:
    return HTTPException(422, [{"loc": ["body", *loc], "msg": msg, "type": "value_error"}])


def _dec(v, loc: list, lo: Decimal | int | None = None, hi: Decimal | int | None = None,
         allow_none: bool = False) -> Decimal | None:
    if v is None or (isinstance(v, str) and not v.strip()):
        if allow_none:
            return None
        raise _err(loc, "A number")
    if isinstance(v, bool):
        raise _err(loc, "A number")
    try:
        x = Decimal(str(v).replace(",", "").strip())
    except (InvalidOperation, ValueError):
        raise _err(loc, "A number") from None
    if not x.is_finite():
        raise _err(loc, "A number")
    if lo is not None and x < Decimal(lo):
        raise _err(loc, f"At least {lo}")
    if hi is not None and x > Decimal(hi):
        raise _err(loc, f"At most {hi}")
    return x


def dp_of(currency: str | None) -> int:
    from app.services.gulf_payroll import money_dp
    return money_dp(currency)


def q(x, dp: int) -> Decimal:
    return Decimal(x if x is not None else 0).quantize(Decimal(1).scaleb(-dp), rounding=ROUND_HALF_UP)


def _s(x) -> str | None:
    return None if x is None else format(Decimal(x).normalize(), "f")


def _log(db: Session, hr: Employee | None, action: str, details: dict, request=None, rtype: str = "incentive_run",
         rid: int | None = None) -> None:
    from app.services.audit_service import log_action
    log_action(db, action, hr.id if hr else None, details, request=request, resource_type=rtype, resource_id=rid)


# ─────────────────────────────────────────────────────────────── periods

def _add_months(d: date, n: int) -> date:
    m = d.month - 1 + n
    return date(d.year + m // 12, m % 12 + 1, 1)


def _month_end(d: date) -> date:
    return date(d.year, d.month, calendar.monthrange(d.year, d.month)[1])


def period_of(plan: IncentivePlan, start, field: str = "period_start") -> tuple[date, date]:
    """(first, last day) of the plan's period starting on start: the first of a month that starts a period."""
    if isinstance(start, str):
        try:
            start = date.fromisoformat(start)
        except ValueError:
            raise _err([field], "A date (the period's first day)") from None
    if not isinstance(start, date):
        raise _err([field], "A date (the period's first day)")
    n = MONTHS_OF[plan.cadence]
    if start.day != 1 or (start.month - plan.year_start_month) % n:
        firsts = sorted({(plan.year_start_month - 1 + i * n) % 12 + 1 for i in range(12 // n)})
        raise _err([field], "A period starts on the 1st of " + ", ".join(calendar.month_abbr[m] for m in firsts))
    return start, _month_end(_add_months(start, n - 1))


def period_label(start: date, end: date) -> str:
    if (start.year, start.month) == (end.year, end.month):
        return f"{calendar.month_abbr[start.month]} {start.year}"
    if start.year == end.year:
        return f"{calendar.month_abbr[start.month]}–{calendar.month_abbr[end.month]} {end.year}"
    return f"{calendar.month_abbr[start.month]} {start.year} – {calendar.month_abbr[end.month]} {end.year}"


# ─────────────────────────────────────────────────────────────── the shop floor's incentive

def production_from(db: Session) -> date:
    """From this month the non-piece production incentive is paid only from approved runs (set by the migration;
    always, when it was never set)."""
    from app.models.app_setting import AppSetting
    row = db.get(AppSetting, SWITCH_KEY)
    try:
        return date.fromisoformat(row.value) if row is not None and row.value else date.min
    except ValueError:
        return date.min


def production_switched(db: Session, year: int, month: int) -> bool:
    return date(year, month, 1) >= production_from(db)


def production_run_approved(db: Session, employee_id: int, year: int, month: int) -> bool:
    """A production plan's approved run covers this person's month."""
    day = date(year, month, 1)
    return (db.query(IncentiveLine.id).join(IncentiveRun, IncentiveLine.run_id == IncentiveRun.id)
            .join(IncentivePlan, IncentiveRun.plan_id == IncentivePlan.id)
            .filter(IncentiveLine.employee_id == employee_id, IncentivePlan.kind == "production",
                    IncentiveRun.status == "approved", IncentiveRun.period_start <= day,
                    IncentiveRun.period_end >= day).first()) is not None


# ─────────────────────────────────────────────────────────────── plans and versions

def _entity(db: Session, entity_id):
    from app.models.org import LegalEntity
    from app.services import org_scope
    entity_id = org_scope.ensure_entity(db, int(entity_id) if entity_id else None)
    if not entity_id:
        return None
    ent = db.get(LegalEntity, int(entity_id))
    if ent is None:
        raise _err(["entity_id"], "That company was not found")
    return ent


def _id_list(v, loc: list) -> list[int]:
    if v in (None, ""):
        return []
    if not isinstance(v, list) or len(v) > 500:
        raise _err(loc, "A list")
    try:
        return sorted({int(x) for x in v if not isinstance(x, bool)})
    except (TypeError, ValueError):
        raise _err(loc, "A list of ids") from None


def clean_eligibility(raw) -> dict:
    raw = raw if isinstance(raw, dict) else {}
    out = {k: _id_list(raw.get(k), ["eligibility", k]) for k in ("grade_ids", "department_ids", "location_ids")}
    types = raw.get("employment_types") or []
    if not isinstance(types, list) or any(not isinstance(t, str) or not 0 < len(t.strip()) <= 20 for t in types):
        raise _err(["eligibility", "employment_types"], "Employment types")
    out["employment_types"] = sorted({t.strip() for t in types})
    bases = raw.get("pay_basis") or []
    if not isinstance(bases, list) or any(b not in PAY_BASES for b in bases):
        raise _err(["eligibility", "pay_basis"], "Monthly, daily, hourly, piece or stipend")
    out["pay_basis"] = sorted(set(bases))
    out["min_service_months"] = int(_dec(raw.get("min_service_months") or 0, ["eligibility", "min_service_months"], 0, 600))
    out["exclude_notice"] = bool(raw.get("exclude_notice", True))
    return out


def clean_measures(raw) -> list[dict]:
    if not isinstance(raw, list) or not 1 <= len(raw) <= 10:
        raise _err(["measures"], "One to ten measures")
    out, keys = [], set()
    for i, m in enumerate(raw):
        m = m if isinstance(m, dict) else {}
        key = str(m.get("key") or "").strip().lower()
        if not KEY_RE.fullmatch(key):
            raise _err(["measures", i, "key"], "A short key: letters, digits and _ (e.g. sales)")
        if key in keys:
            raise _err(["measures", i, "key"], "Each measure has its own key")
        keys.add(key)
        name = str(m.get("name") or "").strip()[:60]
        if not name:
            raise _err(["measures", i, "name"], "The measure's name")
        source = m.get("source") or "sheet"
        if source not in MEASURE_SOURCES:
            raise _err(["measures", i, "source"], "From the sheet, production or the review rating")
        item = {"key": key, "name": name, "source": source, "unit": str(m.get("unit") or "").strip()[:20]}
        if source == "review" and m.get("cycle_id"):
            item["cycle_id"] = int(_dec(m["cycle_id"], ["measures", i, "cycle_id"], 1))
        out.append(item)
    return out


def _table(raw, loc: list, hi: int) -> dict:
    if not isinstance(raw, dict) or not raw:
        raise _err(loc, "A value for each rating 1 to 5")
    out = {}
    for r in RATINGS:
        out[r] = _s(_dec(raw.get(r, raw.get(int(r), 0)), [*loc, r], 0, hi))
    return out


def clean_formula(raw, measures: list[dict]) -> dict:
    raw = raw if isinstance(raw, dict) else {}
    by_key = {m["key"]: m for m in measures}
    parts_raw = raw.get("parts")
    if not isinstance(parts_raw, list) or not 1 <= len(parts_raw) <= 10:
        raise _err(["formula", "parts"], "One to ten parts")
    parts = []
    for i, p in enumerate(parts_raw):
        p = p if isinstance(p, dict) else {}
        loc = ["formula", "parts", i]
        kind = p.get("kind")
        if kind not in PART_KINDS:
            raise _err([*loc, "kind"], "Per unit, percent, slabs, rating or production")
        m = by_key.get(str(p.get("measure") or ""))
        if m is None:
            raise _err([*loc, "measure"], "One of the plan's measures")
        if kind == "production" and m["source"] != "production":
            raise _err([*loc, "measure"], "A production measure")
        if kind == "rating" and m["source"] != "review":
            raise _err([*loc, "measure"], "A review rating measure")
        item = {"kind": kind, "measure": m["key"]}
        if kind == "per_unit":
            item["threshold"] = _s(_dec(p.get("threshold") or 0, [*loc, "threshold"], 0, MAX_MONEY))
            item["rate"] = _s(_dec(p.get("rate"), [*loc, "rate"], 0, MAX_MONEY))
        elif kind == "percent":
            item["percent"] = _s(_dec(p.get("percent"), [*loc, "percent"], 0, 100))
        elif kind in ("slabs", "rating"):
            base = p.get("base") or "fixed"
            if base not in ("fixed", "salary"):
                raise _err([*loc, "base"], "A fixed amount or the monthly salary")
            item["base"] = base
            if base == "fixed":
                item["amount"] = _s(_dec(p.get("amount"), [*loc, "amount"], 0, MAX_MONEY))
            if kind == "slabs":
                item["target"] = _s(_dec(p.get("target"), [*loc, "target"], Decimal("0.001"), MAX_MONEY))
                slabs = p.get("slabs")
                if not isinstance(slabs, list) or not 1 <= len(slabs) <= 10:
                    raise _err([*loc, "slabs"], "One to ten slabs")
                rows = sorted(((_dec((s or {}).get("from"), [*loc, "slabs", j, "from"], 0, 1000),
                                _dec((s or {}).get("pay"), [*loc, "slabs", j, "pay"], 0, 1000))
                               for j, s in enumerate(slabs)), key=lambda x: x[0])
                if len({r[0] for r in rows}) != len(rows):
                    raise _err([*loc, "slabs"], "Each slab starts at its own %")
                item["slabs"] = [{"from": _s(a), "pay": _s(b)} for a, b in rows]
            else:
                item["table"] = _table(p.get("table"), [*loc, "table"], 1000)
        parts.append(item)
    out = {"parts": parts, "multiplier": None, "cap": None, "min_payout": "0", "prorate": "days"}
    mult = raw.get("multiplier")
    if mult:
        m = by_key.get(str((mult or {}).get("measure") or ""))
        if m is None or m["source"] != "review":
            raise _err(["formula", "multiplier", "measure"], "A review rating measure")
        out["multiplier"] = {"measure": m["key"], "table": _table(mult.get("table"), ["formula", "multiplier", "table"], 10)}
    cap = _dec(raw.get("cap"), ["formula", "cap"], Decimal("0.001"), MAX_MONEY, allow_none=True)
    out["cap"] = _s(cap)
    out["min_payout"] = _s(_dec(raw.get("min_payout") or 0, ["formula", "min_payout"], 0, MAX_MONEY))
    prorate = raw.get("prorate") or "days"
    if prorate not in PRORATE:
        raise _err(["formula", "prorate"], "By days, the full amount, or nothing for joiners and leavers")
    out["prorate"] = prorate
    return out


def clean_version(plan: IncentivePlan, data: dict, before: IncentivePlanVersion | None = None) -> dict:
    defaults = PRODUCTION_DEFAULTS if plan.kind == "production" else {}
    pick = (lambda k: data[k] if k in data else (getattr(before, k) if before is not None else defaults.get(k)))
    measures = clean_measures(pick("measures"))
    return {"eligibility": clean_eligibility(pick("eligibility")), "measures": measures,
            "formula": clean_formula(pick("formula"), measures),
            "budget": _dec(data["budget"] if "budget" in data else (before.budget if before is not None else None),
                           ["budget"], Decimal("0.001"), MAX_MONEY, allow_none=True)}


def save_plan(db: Session, hr: Employee, data: dict, plan: IncentivePlan | None = None, request=None) -> IncentivePlan:
    new = plan is None
    used = (not new) and db.query(IncentiveRun.id).filter(IncentiveRun.plan_id == plan.id).first() is not None
    plan = plan or IncentivePlan(created_by=hr.id, kind="standard")
    if "name" in data or new:
        name = str(data.get("name") or "").strip()[:120]
        if not name:
            raise _err(["name"], "The plan's name")
        plan.name = name
    if "code" in data or new:
        code = str(data.get("code") or "").strip().upper().replace(" ", "-")
        if not CODE_RE.fullmatch(code):
            raise _err(["code"], "A short code: letters, digits, - or _ (e.g. SALES-Q)")
        other = db.query(IncentivePlan.id).filter(IncentivePlan.code == code, IncentivePlan.id != (plan.id or -1)).first()
        if other:
            raise _err(["code"], "Another plan has this code")
        plan.code = code
    for k in ("entity_id", "cadence", "year_start_month", "kind"):
        if used and k in data and data[k] != getattr(plan, k):
            raise HTTPException(409, "This plan has runs: its company, cadence, year start and kind stay as they are")
    if new or "entity_id" in data:
        ent = _entity(db, data.get("entity_id"))
        plan.entity_id = ent.id if ent is not None else None
        plan.currency = (ent.currency if ent is not None else "INR") or "INR"
        if new and not data.get("year_start_month"):
            plan.year_start_month = 4 if ent is None or ent.payroll_pack == "india" else 1
    if new or "cadence" in data:
        if (data.get("cadence") or "monthly") not in CADENCES:
            raise _err(["cadence"], "Monthly, quarterly, half-yearly or yearly")
        plan.cadence = data.get("cadence") or "monthly"
    if data.get("year_start_month"):
        plan.year_start_month = int(_dec(data["year_start_month"], ["year_start_month"], 1, 12))
    if new or "kind" in data:
        if (data.get("kind") or "standard") not in PLAN_KINDS:
            raise _err(["kind"], "Standard or production")
        plan.kind = data.get("kind") or "standard"
    if "is_active" in data:
        plan.is_active = bool(data["is_active"])
    if new:
        start = period_of(plan, data.get("effective_from"), "effective_from")[0]
        v = clean_version(plan, data)
        plan.versions = [IncentivePlanVersion(version=1, effective_from=start, created_by=hr.id, **v)]
        db.add(plan)
    db.commit()
    _log(db, hr, "incentive_plan_saved", {"plan_id": plan.id, "code": plan.code, "new": new,
                                          "changed": sorted(k for k in data if k not in ("eligibility", "measures",
                                                                                        "formula", "budget"))},
         request, "incentive_plan", plan.id)
    return plan


def add_version(db: Session, hr: Employee, plan: IncentivePlan, data: dict, request=None) -> IncentivePlanVersion:
    start = period_of(plan, data.get("effective_from"), "effective_from")[0]
    latest = plan.versions[-1] if plan.versions else None
    if latest is not None and start <= latest.effective_from:
        raise AppError(409, f"A new version starts after version {latest.version} "
                            f"({latest.effective_from:%d %b %Y})", code="version_overlaps")
    v = IncentivePlanVersion(plan_id=plan.id, version=(latest.version + 1) if latest else 1, effective_from=start,
                             created_by=hr.id, **clean_version(plan, data, latest))
    db.add(v)
    db.commit()
    _log(db, hr, "incentive_version_saved", {"plan_id": plan.id, "version": v.version, "new": True,
                                             "effective_from": start.isoformat()}, request, "incentive_plan", plan.id)
    return v


def save_version(db: Session, hr: Employee, v: IncentivePlanVersion, data: dict, request=None) -> IncentivePlanVersion:
    if v.locked_at is not None:
        raise AppError(409, f"Version {v.version} was used by an approved run: add a new version instead",
                       code="version_locked")
    plan = v.plan
    before = version_view(v)
    if "effective_from" in data:
        start = period_of(plan, data["effective_from"], "effective_from")[0]
        idx = plan.versions.index(v)
        lo = plan.versions[idx - 1].effective_from if idx > 0 else None
        hi = plan.versions[idx + 1].effective_from if idx + 1 < len(plan.versions) else None
        if (lo is not None and start <= lo) or (hi is not None and start >= hi):
            raise AppError(409, "A version starts between the versions before and after it", code="version_overlaps")
        v.effective_from = start
    for k, val in clean_version(plan, data, v).items():
        setattr(v, k, val)
    db.commit()
    _log(db, hr, "incentive_version_saved", {"plan_id": plan.id, "version": v.version, "before": before,
                                             "after": version_view(v)}, request, "incentive_plan", plan.id)
    return v


def version_for(plan: IncentivePlan, start: date) -> IncentivePlanVersion:
    found = [v for v in plan.versions if v.effective_from <= start]
    if not found:
        raise HTTPException(409, f"No version of {plan.name} covers {start:%b %Y}: its first starts "
                                 f"{plan.versions[0].effective_from:%d %b %Y}" if plan.versions else "The plan has no version")
    return found[-1]


def version_view(v: IncentivePlanVersion) -> dict:
    return {"id": v.id, "version": v.version, "effective_from": v.effective_from.isoformat(),
            "eligibility": v.eligibility or {}, "measures": v.measures or [], "formula": v.formula or {},
            "budget": _s(v.budget), "locked": v.locked_at is not None,
            "locked_at": v.locked_at.isoformat() if v.locked_at else None}


def plan_view(db: Session, plan: IncentivePlan) -> dict:
    from app.models.org import LegalEntity
    ent = db.get(LegalEntity, plan.entity_id) if plan.entity_id else None
    runs = db.query(IncentiveRun).filter(IncentiveRun.plan_id == plan.id, IncentiveRun.status != "cancelled").count()
    return {"id": plan.id, "name": plan.name, "code": plan.code, "entity_id": plan.entity_id,
            "entity": ent.name if ent is not None else None, "cadence": plan.cadence,
            "year_start_month": plan.year_start_month, "currency": plan.currency, "kind": plan.kind,
            "is_active": plan.is_active, "runs": runs, "versions": [version_view(v) for v in plan.versions]}


def listing(db: Session) -> list[dict]:
    return [plan_view(db, p) for p in db.query(IncentivePlan).order_by(IncentivePlan.is_active.desc(),
                                                                       IncentivePlan.name)]


# ─────────────────────────────────────────────────────────────── who is in a plan, and why not

def _in_company(db: Session, plan: IncentivePlan, emp: Employee) -> bool:
    from app.services import org_scope
    ent = org_scope.entity_of(db, emp)
    if plan.entity_id:
        return ent is not None and ent.id == plan.entity_id
    return ent is None or (ent.currency or "INR") == plan.currency


def candidates(db: Session, plan: IncentivePlan, start: date, end: date) -> list[Employee]:
    """Everyone in the plan's company employed at some time in the period (people who left included)."""
    from app.services.attendance_status import employment_window
    out = []
    for e in db.query(Employee).filter(Employee.role.in_(("employee", "manager", "admin"))).order_by(Employee.name):
        if (e.pay_basis or "monthly") == "unpaid":
            continue
        joined, last = employment_window(e)
        if (joined is not None and joined > end) or (last is not None and last < start):
            continue
        if last is None and not e.is_active:
            continue
        if _in_company(db, plan, e):
            out.append(e)
    return out


def _months_between(a: date, b: date) -> int:
    return (b.year - a.year) * 12 + b.month - a.month - (1 if b.day < a.day else 0)


def _names(db: Session, model, ids: list[int]) -> str:
    rows = db.query(model).filter(model.id.in_(ids or [-1])).all()
    return ", ".join(sorted(getattr(r, "name", str(r.id)) for r in rows)) or ", ".join(map(str, ids))


def eligibility_of(db: Session, el: dict, emp: Employee, end: date) -> tuple[bool, str | None, list[str]]:
    """(eligible, why not, flags) on the period's last day."""
    from app.models.department import Department
    from app.models.job import PayGrade
    from app.models.location import Location
    from app.services import location_service
    from app.services.attendance_status import employment_window
    if el.get("grade_ids") and emp.grade_id not in el["grade_ids"]:
        return False, "Not in grade " + _names(db, PayGrade, el["grade_ids"]), []
    if el.get("department_ids") and emp.department_id not in el["department_ids"]:
        return False, "Not in " + _names(db, Department, el["department_ids"]), []
    if el.get("location_ids"):
        loc = location_service.location_for(db, emp)
        if loc is None or loc.id not in el["location_ids"]:
            return False, "Not at " + _names(db, Location, el["location_ids"]), []
    if el.get("employment_types") and (emp.employment_type or "") not in el["employment_types"]:
        return False, f"Employment type {emp.employment_type or 'not set'} is not in the plan", []
    if el.get("pay_basis") and (emp.pay_basis or "monthly") not in el["pay_basis"]:
        return False, f"Paid {emp.pay_basis or 'monthly'}: the plan is for {', '.join(el['pay_basis'])}", []
    joined = employment_window(emp)[0]
    need = int(el.get("min_service_months") or 0)
    if need:
        have = _months_between(joined, end) if joined else 0
        if joined is None or have < need:
            return False, f"{max(have, 0)} months' service on {end:%d %b %Y}, needs {need}", []
    flags = []
    if (emp.employment_status or "") == "notice":
        if el.get("exclude_notice", True):
            return False, "On notice", []
        flags.append("on_notice")
    return True, None, flags


# ─────────────────────────────────────────────────────────────── measures

def _review_rating(db: Session, m: dict, emp_ids: list[int], end: date) -> dict[int, Decimal]:
    from app.models.performance import ReviewCycle, ReviewForm
    q_ = (db.query(ReviewForm, ReviewCycle).join(ReviewCycle, ReviewForm.cycle_id == ReviewCycle.id)
          .filter(ReviewForm.employee_id.in_(emp_ids or [-1]), ReviewForm.final_rating.isnot(None),
                  ReviewForm.released_at.isnot(None)))
    if m.get("cycle_id"):
        q_ = q_.filter(ReviewCycle.id == m["cycle_id"])
    else:
        q_ = q_.filter(ReviewCycle.period_end <= end)
    out: dict[int, tuple] = {}
    for f, c in q_.all():
        cur = out.get(f.employee_id)
        if cur is None or (c.period_end, c.id) > cur[0]:
            out[f.employee_id] = ((c.period_end, c.id), Decimal(f.final_rating))
    return {k: v[1] for k, v in out.items()}


def measure_values(db: Session, plan: IncentivePlan, v: IncentivePlanVersion, emps: list[Employee], start: date,
                   end: date) -> dict[int, dict]:
    """{employee id: {key: Decimal or None, "_above": pieces above target}} for the period."""
    from app.services import shopfloor
    ids = [e.id for e in emps]
    out: dict[int, dict] = {e.id: {} for e in emps}
    sheet = {(r.employee_id, r.measure_key): Decimal(r.value) for r in db.query(IncentiveMeasure).filter(
        IncentiveMeasure.plan_id == plan.id, IncentiveMeasure.period_start == start,
        IncentiveMeasure.employee_id.in_(ids or [-1]))}
    for m in v.measures or []:
        if m["source"] == "sheet":
            for e in emps:
                out[e.id][m["key"]] = sheet.get((e.id, m["key"]))
        elif m["source"] == "production":
            for e in emps:
                money, above = shopfloor.above_target(db, e, start, end)
                out[e.id][m["key"]] = Decimal(str(money))
                out[e.id]["_above"] = _s(Decimal(str(above)))
        else:
            ratings = _review_rating(db, m, ids, end)
            for e in emps:
                out[e.id][m["key"]] = ratings.get(e.id)
    return out


# ─────────────────────────────────────────────────────────────── the formula

def amount_of(formula: dict, values: dict, salary: Decimal, factor: Decimal, dp: int) -> tuple[Decimal, Decimal, list, list]:
    """(raw, amount, parts, flags) from the stored inputs: the same inputs always give the same amounts."""
    flags, parts, total = [], [], Decimal(0)
    for p in formula.get("parts") or []:
        m = values.get(p["measure"])
        if m is None:
            flags.append("no_data")
            m_ = Decimal(0)
        else:
            m_ = Decimal(m)
        kind = p["kind"]
        detail = {"kind": kind, "measure": p["measure"], "value": _s(m) if m is not None else None}
        if kind == "per_unit":
            v = max(Decimal(0), m_ - Decimal(p["threshold"])) * Decimal(p["rate"])
        elif kind == "percent":
            v = m_ * Decimal(p["percent"]) / 100
        elif kind == "production":
            v = m_
        else:
            base = Decimal(p["amount"]) if p["base"] == "fixed" else salary
            if kind == "slabs":
                ach = m_ / Decimal(p["target"]) * 100
                pay = Decimal(0)
                for s in p["slabs"]:
                    if ach >= Decimal(s["from"]):
                        pay = Decimal(s["pay"])
                detail.update(achieved=_s(q(ach, 1)), pay_percent=_s(pay))
            else:
                pay = Decimal(p["table"].get(str(int(m_)), "0")) if m is not None else Decimal(0)
                detail["pay_percent"] = _s(pay)
            v = base * pay / 100
            detail["base"] = _s(q(base, dp))
        detail["amount"] = _s(q(v, dp))
        parts.append(detail)
        total += v
    mult = formula.get("multiplier")
    if mult:
        r = values.get(mult["measure"])
        if r is None:
            flags.append("no_data")
            f = Decimal(0)
        else:
            f = Decimal(mult["table"].get(str(int(Decimal(r))), "0"))
        parts.append({"kind": "multiplier", "measure": mult["measure"], "value": _s(r) if r is not None else None,
                      "factor": _s(f)})
        total *= f
    raw = q(total * factor, dp)
    amount = raw
    if formula.get("cap") is not None and raw > Decimal(formula["cap"]):
        amount = q(Decimal(formula["cap"]), dp)
        flags.append("above_cap")
    if amount < Decimal(formula.get("min_payout") or 0):
        amount = q(0, dp)
    return raw, amount, parts, sorted(set(flags))


def _factor(prorate: str, emp: Employee, start: date, end: date) -> tuple[Decimal, int, int, list[str]]:
    """(factor, days employed, days in the period, flags joiner / leaver)."""
    from app.services.attendance_status import employment_window
    joined, last = employment_window(emp)
    a = max(start, joined) if joined else start
    b = min(end, last) if last else end
    days, period_days = max(0, (b - a).days + 1), (end - start).days + 1
    flags = (["joiner"] if joined and joined > start else []) + (["leaver"] if last and last < end else [])
    if not flags or prorate == "full":
        return Decimal(1), days, period_days, flags
    if prorate == "none":
        return Decimal(0), days, period_days, flags
    return Decimal(days) / Decimal(period_days), days, period_days, flags


def _version_sig(v: IncentivePlanVersion) -> dict:
    return {"id": v.id, "eligibility": v.eligibility, "measures": v.measures, "formula": v.formula,
            "budget": _s(v.budget)}


def _inputs_hash(run: IncentiveRun, v: IncentivePlanVersion) -> str:
    body = {"version": _version_sig(v), "period": [run.period_start.isoformat(), run.period_end.isoformat()],
            "kind": run.kind,
            "lines": [[ln.employee_id, ln.eligible, ln.why_not, ln.measures, {k: x for k, x in (ln.base or {}).items()
                                                                            if k != "parts"}, _s(ln.raw_amount)]
                      for ln in sorted(run.lines, key=lambda x: x.employee_id)]}
    return hashlib.sha256(json.dumps(body, sort_keys=True, default=str).encode()).hexdigest()


# ─────────────────────────────────────────────────────────────── runs

def _run_or_409(run: IncentiveRun, *statuses: str) -> None:
    if run.status not in statuses:
        raise AppError(409, f"This run is {run.status}", code="run_not_draft")


def create_run(db: Session, hr: Employee, plan: IncentivePlan, data: dict, request=None) -> IncentiveRun:
    if not plan.is_active:
        raise HTTPException(409, "This plan is switched off")
    start, end = period_of(plan, data.get("period_start"))
    v = version_for(plan, start)
    nxt = _add_months(end, 1)
    pay_year, pay_month = int(data.get("pay_year") or nxt.year), int(data.get("pay_month") or nxt.month)
    if not (2000 <= pay_year <= 2100 and 1 <= pay_month <= 12):
        raise _err(["pay_month"], "The month it is paid in")
    if date(pay_year, pay_month, 1) < date(end.year, end.month, 1):
        raise _err(["pay_month"], "Paid in the period's last month or later")
    kind = data.get("kind") or ("correction" if data.get("corrects_run_id") else "regular")
    live = (db.query(IncentiveRun).filter(IncentiveRun.plan_id == plan.id, IncentiveRun.period_start == start,
                                          IncentiveRun.status != "cancelled"))
    corrects = None
    if kind == "regular":
        other = live.filter(IncentiveRun.kind == "regular").first()
        if other is not None:
            raise AppError(409, f"{plan.name} already has run #{other.id} for {period_label(start, end)}: after "
                                "approval, a correction run changes it", code="run_exists")
    elif kind == "correction":
        corrects = live.filter(IncentiveRun.kind == "regular", IncentiveRun.status == "approved").first()
        if corrects is None:
            raise HTTPException(409, "A correction run corrects an approved run of the same period")
        if live.filter(IncentiveRun.kind == "correction", IncentiveRun.status.in_(("draft", "submitted",
                                                                                  "returned"))).first():
            raise AppError(409, "A correction run for this period is already open", code="run_exists")
    else:
        raise _err(["kind"], "A regular or a correction run")
    run = IncentiveRun(plan_id=plan.id, version_id=v.id, period_start=start, period_end=end, pay_year=pay_year,
                       pay_month=pay_month, kind=kind, corrects_run_id=corrects.id if corrects else None,
                       status="draft", total=0, created_by=hr.id)
    db.add(run)
    db.commit()
    _log(db, hr, "incentive_run_created", {"plan_id": plan.id, "period": period_label(start, end), "kind": kind},
         request, rid=run.id)
    return calculate(db, hr, run, request)


def _decided(db: Session, run: IncentiveRun) -> dict[int, Decimal]:
    """Per person, the amounts already approved for the plan and period (regular and correction runs)."""
    out: dict[int, Decimal] = {}
    for ln in (db.query(IncentiveLine).join(IncentiveRun, IncentiveLine.run_id == IncentiveRun.id)
               .filter(IncentiveRun.plan_id == run.plan_id, IncentiveRun.period_start == run.period_start,
                       IncentiveRun.status == "approved", IncentiveRun.id != run.id, IncentiveLine.eligible == True,  # noqa: E712
                       IncentiveLine.status.in_(DECIDED))):
        out[ln.employee_id] = out.get(ln.employee_id, Decimal(0)) + Decimal(ln.amount)
    return out


def calculate(db: Session, hr: Employee, run: IncentiveRun, request=None) -> IncentiveRun:
    """Every person in the plan's company, with the inputs used; amounts changed by hand (with their notes) kept."""
    from app.services import monthly_inputs
    _run_or_409(run, "draft", "returned")
    plan = run.plan
    v = version_for(plan, run.period_start)
    dp = dp_of(plan.currency)
    start, end = run.period_start, run.period_end
    months = MONTHS_OF[plan.cadence]
    emps = candidates(db, plan, start, end)
    values = measure_values(db, plan, v, emps, start, end)
    before = {ln.employee_id: ln for ln in run.lines}
    decided = _decided(db, run) if run.kind == "correction" else {}
    pay_from = date(run.pay_year, run.pay_month, 1)
    lines = []
    for e in emps:
        ok, why, flags = eligibility_of(db, v.eligibility or {}, e, end)
        vals = values.get(e.id, {})
        shown = {k: _s(x) if isinstance(x, Decimal) else x for k, x in vals.items()}
        ln = IncentiveLine(employee_id=e.id, eligible=ok, why_not=why, measures=shown, raw_amount=0, amount=0,
                           status="ready")
        if ok:
            factor, days, period_days, f2 = _factor((v.formula or {}).get("prorate", "days"), e, start, end)
            salary = Decimal(str(e.monthly_salary or 0)) * months
            raw, amount, parts, f3 = amount_of(v.formula or {}, vals, salary, factor, dp)
            base = {"salary": _s(q(salary, dp)), "months": months, "days": days, "period_days": period_days,
                    "factor": _s(q(factor, 6)), "version": v.version, "parts": parts}
            if run.kind == "correction":
                prev = q(decided.get(e.id, 0), dp)
                base["before"], base["worked_out"] = _s(prev), _s(amount)
                amount = q(amount - prev, dp)
                if amount < 0:
                    f3 = f3 + ["negative"]
            flags = sorted(set(flags + f2 + f3))
            if amount != 0 and monthly_inputs.payable_month(db, e, pay_from) is None:
                flags.append("no_open_month")
            ln.base, ln.raw_amount, ln.amount, ln.flags = base, raw, amount, flags or None
            old = before.get(e.id)
            if old is not None and old.changed_by and old.eligible:        # changed by hand: kept, with its note
                ln.amount, ln.changed_by = old.amount, old.changed_by
                ln.flags = sorted(set((ln.flags or []) + ["changed"]))
            if old is not None and old.note:
                ln.note = old.note
            if run.kind == "correction" and ln.amount == 0 and not ln.flags:
                continue                                                    # nothing to correct
        lines.append(ln)
    run.lines = lines
    run.version = v
    db.flush()
    _recount(run)
    run.calculated_by, run.calculated_at = hr.id, datetime.utcnow()
    run.inputs_sha256 = _inputs_hash(run, v)
    db.commit()
    _log(db, hr, "incentive_run_calculated", {"plan_id": plan.id, "version": v.version, "lines": len(lines),
                                              "count": run.count, "total": _s(run.total),
                                              "exceptions": run.exceptions, "sha256": run.inputs_sha256},
         request, rid=run.id)
    return run


def _recount(run: IncentiveRun) -> None:
    pays = [ln for ln in run.lines if ln.eligible and Decimal(ln.amount) != 0]
    run.count = len(pays)
    run.total = sum((Decimal(ln.amount) for ln in pays), Decimal(0))
    run.exceptions = sum(1 for ln in run.lines if ln.eligible and ln.flags)
    v = run.version
    run.over_budget = bool(v is not None and v.budget is not None and Decimal(run.total) > Decimal(v.budget))


def reproduce(db: Session, run: IncentiveRun) -> list[int]:
    """Lines whose stored inputs no longer give their amount (changed by hand and corrections left out)."""
    v = run.version
    dp = dp_of(run.plan.currency)
    bad = []
    for ln in run.lines:
        if not ln.eligible or ln.changed_by or run.kind == "correction":
            continue
        vals = {k: (Decimal(x) if x is not None and k != "_above" else x) for k, x in (ln.measures or {}).items()}
        b = ln.base or {}
        raw, amount, _, _ = amount_of(v.formula or {}, vals, Decimal(b.get("salary") or 0),
                                      Decimal(b.get("factor") or 1), dp)
        if raw != q(ln.raw_amount, dp) or amount != q(ln.amount, dp):
            bad.append(ln.id)
    return bad


def _unchanged(run: IncentiveRun) -> None:
    v = run.version
    if v is None or run.inputs_sha256 != _inputs_hash(run, v):
        raise AppError(409, "The plan's version changed after this run was worked out: calculate it again",
                       code="recalculate_first")


def change_line(db: Session, hr: Employee, ln: IncentiveLine, data: dict, request=None) -> IncentiveLine:
    run = ln.run
    _run_or_409(run, "draft", "returned")
    if ln.employee_id == hr.id:
        raise HTTPException(403, "Another pay HR person changes your own incentive")
    before = {"amount": _s(ln.amount), "note": ln.note}
    note = str(data.get("note") if "note" in data else (ln.note or "")).strip()[:300]
    if "amount" in data and data["amount"] is not None:
        if not ln.eligible:
            raise HTTPException(409, "This person is not in the plan: there is no amount to change")
        lo = -MAX_MONEY if run.kind == "correction" else Decimal(0)
        amt = q(_dec(data["amount"], ["amount"], lo, MAX_MONEY), dp_of(run.plan.currency))
        if amt != q(ln.amount, dp_of(run.plan.currency)):
            if len(str(data.get("note") or "").strip()) < 3:                 # its own reason, given with it
                raise _err(["note"], "Why the amount is changed (at least 3 characters)")
            ln.amount, ln.changed_by = amt, hr.id
            ln.flags = sorted(set((ln.flags or []) + ["changed"]))
    ln.note = note or None
    _recount(run)
    db.commit()
    _log(db, hr, "incentive_line_changed", {"line_id": ln.id, "employee_id": ln.employee_id, "before": before,
                                            "after": {"amount": _s(ln.amount), "note": ln.note}}, request, rid=run.id)
    return ln


def submit(db: Session, hr: Employee, run: IncentiveRun, note: str | None = None, request=None) -> IncentiveRun:
    _run_or_409(run, "draft", "returned")
    _unchanged(run)
    missing = [ln for ln in run.lines if ln.eligible and ln.flags and not (ln.note or "").strip()]
    if missing:
        names = {e.id: e.name for e in run_people(run)}
        raise AppError(409, f"{len(missing)} exception{'s need' if len(missing) != 1 else ' needs'} a note first: "
                            + ", ".join(names.get(ln.employee_id, str(ln.employee_id)) for ln in missing[:10]),
                       code="exceptions_need_note")
    if note is not None:
        run.note = str(note).strip()[:500] or None
    if run.over_budget and not (run.note or "").strip():
        raise AppError(409, "The run is over the plan's budget: add a note for the approver",
                       code="exceptions_need_note")
    run.status, run.submitted_by, run.submitted_at, run.return_note = "submitted", hr.id, datetime.utcnow(), None
    db.commit()
    _log(db, hr, "incentive_run_submitted", {"total": _s(run.total), "count": run.count}, request, rid=run.id)
    return run


def run_people(run: IncentiveRun) -> list[Employee]:
    return [ln.employee for ln in run.lines if ln.employee is not None]


def _approver(hr: Employee, run: IncentiveRun) -> None:
    from app.services import pay_approvers
    if hr.id in {run.created_by, run.calculated_by, run.submitted_by}:
        raise AppError(403, "Another pay HR person approves this run (not who made, worked out or sent it)",
                       code="maker_cannot_approve")
    if not pay_approvers.can_decide(hr):
        raise HTTPException(403, "Your HR role cannot approve pay")


def _pay_line(db: Session, run: IncentiveRun, ln: IncentiveLine, hr: Employee, pairs: dict) -> None:
    from app.services import monthly_inputs
    emp = ln.employee
    ym = monthly_inputs.payable_month(db, emp, date(run.pay_year, run.pay_month, 1))
    if ym is None:
        ln.status = "outside_payroll"
        ln.flags = sorted(set((ln.flags or []) + ["no_open_month"]))
        return
    label = f"{run.plan.name} {period_label(run.period_start, run.period_end)}"
    if run.kind == "correction":
        label = f"{label} (correction)"
    pi = PayInput(employee_id=emp.id, year=ym[0], month=ym[1], kind="incentive", label=label[:80],
                  amount=float(ln.amount), note=f"Incentive run #{run.id}", source="incentive", created_by=hr.id)
    db.add(pi)
    db.flush()
    ln.pay_input_id, ln.status = pi.id, "approved"
    pairs.setdefault(ym, []).append(emp.id)


def _recompute(db: Session, hr: Employee, pairs: dict) -> None:
    from app.services import monthly_inputs
    for (y, m), ids in sorted(pairs.items()):
        monthly_inputs.recompute_drafts(db, hr, y, m, ids)


def approve(db: Session, hr: Employee, run: IncentiveRun, request=None) -> IncentiveRun:
    _run_or_409(run, "submitted")
    _approver(hr, run)
    _unchanged(run)
    pairs: dict = {}
    held = 0
    for ln in run.lines:
        if not ln.eligible or ln.status != "ready":
            continue
        if ln.employee_id == hr.id:
            ln.status = "held_back"
            held += 1
        elif Decimal(ln.amount) == 0:
            ln.status = "approved"
        else:
            _pay_line(db, run, ln, hr, pairs)
    now = datetime.utcnow()
    if run.version is not None and run.version.locked_at is None:
        run.version.locked_at = now
    run.status, run.approved_by, run.approved_at = "approved", hr.id, now
    db.commit()
    outside = sum(1 for ln in run.lines if ln.status == "outside_payroll")
    _log(db, hr, "incentive_run_approved", {"total": _s(run.total), "count": run.count, "held_back": held,
                                            "outside_payroll": outside, "sha256": run.inputs_sha256}, request,
         rid=run.id)
    _tell(db, run.created_by, f"Incentive run approved: {run.plan.name}",
          f"{period_label(run.period_start, run.period_end)}: {run.count} paid"
          + (f", {outside} to pay outside payroll" if outside else "") + ".", hr)
    _recompute(db, hr, pairs)
    return run


def approve_line(db: Session, hr: Employee, ln: IncentiveLine, request=None) -> IncentiveRun:
    run = ln.run
    if ln.status != "held_back" or run.status != "approved":
        raise HTTPException(409, "Only a held-back line of an approved run")
    _approver(hr, run)
    if ln.employee_id == hr.id:
        raise HTTPException(403, "Another pay HR person approves your own incentive")
    pairs: dict = {}
    if Decimal(ln.amount) == 0:
        ln.status = "approved"
    else:
        _pay_line(db, run, ln, hr, pairs)
    db.commit()
    _log(db, hr, "incentive_line_approved", {"line_id": ln.id, "employee_id": ln.employee_id,
                                             "amount": _s(ln.amount), "status": ln.status}, request, rid=run.id)
    _recompute(db, hr, pairs)
    return run


def return_run(db: Session, hr: Employee, run: IncentiveRun, note: str | None, request=None) -> IncentiveRun:
    _run_or_409(run, "submitted")
    _approver(hr, run)
    note = str(note or "").strip()[:500]
    if len(note) < 3:
        raise _err(["note"], "What to change (at least 3 characters)")
    run.status, run.return_note = "returned", note
    db.commit()
    _log(db, hr, "incentive_run_returned", {"note": note}, request, rid=run.id)
    _tell(db, run.submitted_by or run.created_by, f"Incentive run returned: {run.plan.name}", note, hr)
    return run


def cancel_run(db: Session, hr: Employee, run: IncentiveRun, request=None) -> IncentiveRun:
    _run_or_409(run, "draft", "returned")
    run.status = "cancelled"
    db.commit()
    _log(db, hr, "incentive_run_cancelled", {}, request, rid=run.id)
    return run


def _tell(db: Session, emp_id: int | None, title: str, message: str, by: Employee) -> None:
    if not emp_id or emp_id == by.id:
        return
    from app.services.notification_service import notify
    notify(db, emp_id, title=title, message=message[:500], category="payroll", link="/payroll?tab=incentives",
           created_by=by.id)


def run_view(db: Session, run: IncentiveRun, viewer: Employee | None = None, with_lines: bool = True) -> dict:
    from app.services import pay_approvers
    ids = {i for i in (run.created_by, run.calculated_by, run.submitted_by, run.approved_by) if i}
    names = {e.id: e.name for e in db.query(Employee).filter(Employee.id.in_(ids or [-1]))}
    plan = run.plan
    makers = {run.created_by, run.calculated_by, run.submitted_by}
    can = (viewer is not None and run.status == "submitted" and viewer.id not in makers
           and pay_approvers.can_decide(viewer))
    out = {"id": run.id, "plan": {"id": plan.id, "name": plan.name, "code": plan.code, "currency": plan.currency,
                                  "kind": plan.kind},
           "version": run.version.version if run.version is not None else None,
           "period_start": run.period_start.isoformat(), "period_end": run.period_end.isoformat(),
           "period": period_label(run.period_start, run.period_end), "pay_year": run.pay_year,
           "pay_month": run.pay_month, "kind": run.kind, "corrects_run_id": run.corrects_run_id,
           "status": run.status, "count": run.count, "total": _s(run.total), "exceptions": run.exceptions,
           "over_budget": run.over_budget, "budget": _s(run.version.budget) if run.version is not None else None,
           "note": run.note, "return_note": run.return_note, "inputs_sha256": run.inputs_sha256,
           "created_by": names.get(run.created_by), "calculated_by": names.get(run.calculated_by),
           "calculated_at": run.calculated_at.isoformat() if run.calculated_at else None,
           "submitted_by": names.get(run.submitted_by),
           "submitted_at": run.submitted_at.isoformat() if run.submitted_at else None,
           "approved_by": names.get(run.approved_by),
           "approved_at": run.approved_at.isoformat() if run.approved_at else None,
           "can_approve": can,
           "approve_note": ("You made, worked out or sent this run: another pay HR person approves it"
                            if viewer is not None and run.status == "submitted" and viewer.id in makers else None)}
    if with_lines:
        inputs = {p.id: p for p in db.query(PayInput).filter(PayInput.id.in_(
            [ln.pay_input_id for ln in run.lines if ln.pay_input_id] or [-1]))}
        people = {e.id: e for e in db.query(Employee).filter(Employee.id.in_([ln.employee_id for ln in run.lines]
                                                                            or [-1]))}
        out["lines"] = [{"id": ln.id, "employee_id": ln.employee_id,
                         "name": people[ln.employee_id].name if ln.employee_id in people else None,
                         "code": people[ln.employee_id].employee_code if ln.employee_id in people else None,
                         "eligible": ln.eligible,
                         "why_not": ln.why_not, "measures": ln.measures or {}, "base": ln.base or {},
                         "raw_amount": _s(ln.raw_amount), "amount": _s(ln.amount), "flags": ln.flags or [],
                         "note": ln.note, "status": ln.status, "changed": bool(ln.changed_by),
                         "own": viewer is not None and ln.employee_id == viewer.id,
                         "paid_in": ({"year": inputs[ln.pay_input_id].year, "month": inputs[ln.pay_input_id].month}
                                     if ln.pay_input_id in inputs else None)}
                        for ln in run.lines]
    return out


def runs(db: Session, viewer: Employee, plan_id: int | None = None, status: str | None = None) -> list[dict]:
    q_ = db.query(IncentiveRun)
    if plan_id:
        q_ = q_.filter(IncentiveRun.plan_id == plan_id)
    if status:
        q_ = q_.filter(IncentiveRun.status == status)
    return [run_view(db, r, viewer, with_lines=False) for r in q_.order_by(IncentiveRun.id.desc()).limit(200)]


def inbox_items(db: Session, user: Employee) -> list[dict]:
    """Runs waiting for this approver, held-back lines a third person approves, and runs returned to their maker."""
    from app.services import inbox, pay_approvers
    out = []
    approver = pay_approvers.can_decide(user)
    for run in db.query(IncentiveRun).filter(IncentiveRun.status.in_(("submitted", "returned", "approved")))\
            .order_by(IncentiveRun.id).limit(200):
        makers = {run.created_by, run.calculated_by, run.submitted_by}
        label = f"{run.plan.name} {period_label(run.period_start, run.period_end)}"
        link = f"/payroll?tab=incentives&run={run.id}"
        if run.status == "submitted" and approver and user.id not in makers:
            out.append({"kind": "incentive_run", "id": run.id, "title": f"Incentive run to approve: {label}",
                        "subtitle": f"{run.count} paid · {run.plan.currency} {_s(q(run.total, dp_of(run.plan.currency)))}"
                                    + (f" · {run.exceptions} exception{'s' if run.exceptions != 1 else ''}"
                                       if run.exceptions else ""),
                        "employee": None, "created_at": inbox._iso(run.submitted_at),
                        "overdue": inbox._overdue(run.submitted_at), "link": link, "actions": []})
        elif run.status == "returned" and user.id in (run.submitted_by, run.created_by):
            out.append({"kind": "incentive_returned", "id": run.id, "title": f"Incentive run returned: {label}",
                        "subtitle": (run.return_note or "")[:120], "employee": None, "created_at": None,
                        "overdue": False, "link": link, "actions": []})
        elif run.status == "approved" and approver and user.id not in makers:
            for ln in run.lines:
                if ln.status == "held_back" and ln.employee_id != user.id:
                    out.append({"kind": "incentive_line", "id": ln.id, "title": f"Incentive to approve: {label}",
                                "subtitle": "The approver's own line: another pay HR person approves it",
                                "employee": inbox._emp(ln.employee), "created_at": inbox._iso(run.approved_at),
                                "overdue": inbox._overdue(run.approved_at), "link": link, "actions": []})
    return out


# ─────────────────────────────────────────────────────────────── the measures sheet

def _sheet_measures(v: IncentivePlanVersion) -> list[dict]:
    return [m for m in (v.measures or []) if m["source"] == "sheet"]


def sheet_columns(v: IncentivePlanVersion) -> list[dict]:
    return ([{"key": "employee_code", "label": "Employee code", "required": True, "help": ""},
             {"key": "name", "label": "Name", "required": False, "help": "For reading only"}]
            + [{"key": m["key"], "label": m["name"], "required": False, "help": m.get("unit") or ""}
               for m in _sheet_measures(v)])


def template(db: Session, plan: IncentivePlan, period_start) -> tuple[bytes, str]:
    from app.services import excel
    start, end = period_of(plan, period_start)
    v = version_for(plan, start)
    ms = _sheet_measures(v)
    if not ms:
        raise HTTPException(409, "This plan's measures are not entered by sheet")
    have = {(r.employee_id, r.measure_key): r.value for r in db.query(IncentiveMeasure).filter(
        IncentiveMeasure.plan_id == plan.id, IncentiveMeasure.period_start == start)}
    rows = [[e.employee_code or "", e.name, *(float(have[(e.id, m["key"])]) if (e.id, m["key"]) in have else ""
                                              for m in ms)]
            for e in candidates(db, plan, start, end)]
    book = excel.Book()
    book.sheet(f"{plan.code} {start:%b %Y}", [c["label"] for c in sheet_columns(v)], rows,
               note=f"{plan.name}, {period_label(start, end)}: one row a person. Blank = no value. Uploading again "
                    "replaces the values of the people in the file.")
    return book.bytes(), f"Incentive_{plan.code}_{start:%Y_%m}.xlsx"


def check(db: Session, plan: IncentivePlan, period_start, file_name: str, data: bytes) -> dict:
    from app.services import bulk_import
    start, end = period_of(plan, period_start)
    v = version_for(plan, start)
    ms = _sheet_measures(v)
    if not ms:
        raise HTTPException(409, "This plan's measures are not entered by sheet")
    try:
        rows = bulk_import.read_rows("incentive_measures", file_name, data, columns=sheet_columns(v))
    except bulk_import.ImportError_ as e:
        raise HTTPException(400, str(e)) from None
    people = {(e.employee_code or "").strip().lower(): e for e in candidates(db, plan, start, end) if e.employee_code}
    errors, items, seen = [], [], {}
    for n, r in rows:
        code = str(r.get("employee_code") or "").strip()
        if code.endswith(".0") and code[:-2].isdigit():
            code = code[:-2]
        if not code:
            if any(str(r.get(m["key"]) or "").strip() for m in ms):
                errors.append({"row": n, "column": "Employee code", "message": "The employee code"})
            continue
        e = people.get(code.lower())
        if e is None:
            errors.append({"row": n, "column": "Employee code",
                           "message": f"No one with code '{code}' in {plan.name} for {period_label(start, end)}"})
            continue
        if e.id in seen:
            errors.append({"row": n, "column": "Employee code", "message": f"{e.name} is also on row {seen[e.id]}"})
            continue
        seen[e.id] = n
        vals, bad = {}, False
        for m in ms:
            raw = r.get(m["key"])
            if raw is None or str(raw).strip() == "":
                vals[m["key"]] = None
                continue
            try:
                vals[m["key"]] = _dec(raw, [m["key"]], -MAX_MONEY, MAX_MONEY)
            except HTTPException:
                errors.append({"row": n, "column": m["name"], "message": "A number"})
                bad = True
        if not bad:
            items.append((n, e, vals))
    return {"file_name": file_name, "period": period_label(start, end), "rows": len(rows), "ok_rows": len(items),
            "error_rows": len({x["row"] for x in errors}), "errors": errors[:1000],
            "preview": [{"row": n, "employee_id": e.id, "name": e.name, "code": e.employee_code,
                         "values": {k: _s(x) for k, x in vals.items()}} for n, e, vals in items[:500]],
            "_items": items, "_start": start}


def apply(db: Session, hr: Employee, plan: IncentivePlan, period_start, file_name: str, data: bytes,
          request=None) -> dict:
    res = check(db, plan, period_start, file_name, data)
    if res["errors"]:
        raise HTTPException(422, {"message": "Nothing was saved: fix the rows with errors",
                                  "check": {k: x for k, x in res.items() if not k.startswith("_")}})
    start, now = res["_start"], datetime.utcnow()
    for _, e, vals in res["_items"]:
        for key, val in vals.items():
            row = (db.query(IncentiveMeasure).filter(IncentiveMeasure.plan_id == plan.id,
                                                     IncentiveMeasure.period_start == start,
                                                     IncentiveMeasure.employee_id == e.id,
                                                     IncentiveMeasure.measure_key == key).first())
            if val is None:
                if row is not None:
                    db.delete(row)
            elif row is None:
                db.add(IncentiveMeasure(plan_id=plan.id, period_start=start, employee_id=e.id, measure_key=key,
                                        value=val, source="sheet", entered_by=hr.id, entered_at=now))
            else:
                row.value, row.entered_by, row.entered_at = val, hr.id, now
    db.commit()
    _log(db, hr, "incentive_measures_applied", {"plan_id": plan.id, "period": res["period"], "rows": res["ok_rows"],
                                                "file": file_name[:120]}, request, "incentive_plan", plan.id)
    return {k: x for k, x in res.items() if not k.startswith("_")}


def measures_view(db: Session, plan: IncentivePlan, period_start) -> dict:
    start, end = period_of(plan, period_start)
    v = version_for(plan, start)
    rows = db.query(IncentiveMeasure).filter(IncentiveMeasure.plan_id == plan.id,
                                             IncentiveMeasure.period_start == start).all()
    by: dict[int, dict] = {}
    for r in rows:
        by.setdefault(r.employee_id, {})[r.measure_key] = _s(r.value)
    names = {e.id: e for e in db.query(Employee).filter(Employee.id.in_(list(by) or [-1]))}
    return {"period": period_label(start, end), "measures": _sheet_measures(v),
            "rows": [{"employee_id": i, "name": names[i].name, "code": names[i].employee_code, "values": vals}
                     for i, vals in by.items() if i in names]}


# ─────────────────────────────────────────────────────────────── on the payslip

def explain(db: Session, record) -> list[dict]:
    """Each incentive on a payslip: the plan, period, version, measures, parts, cap and pro-rata."""
    ids = [i.get("id") for i in (record.input_items or []) if i.get("kind") == "incentive" and i.get("id")]
    out = []
    lines = {ln.pay_input_id: ln for ln in db.query(IncentiveLine).filter(IncentiveLine.pay_input_id.in_(ids or [-1]))}
    for item in record.input_items or []:
        ln = lines.get(item.get("id"))
        if ln is None:
            continue
        run = ln.run
        v = run.version
        names = {m["key"]: m for m in (v.measures or [])} if v is not None else {}
        out.append({"input_id": item.get("id"), "label": item.get("label"), "amount": item.get("amount"),
                    "plan": run.plan.name, "period": period_label(run.period_start, run.period_end),
                    "version": v.version if v is not None else None, "kind": run.kind,
                    "currency": run.plan.currency,
                    "measures": [{"key": k, "name": names[k]["name"], "unit": names[k].get("unit") or "",
                                  "source": names[k]["source"], "value": val}
                                 for k, val in (ln.measures or {}).items() if k in names],
                    "parts": (ln.base or {}).get("parts") or [],
                    "formula": {k: (v.formula or {}).get(k) for k in ("parts", "multiplier", "cap", "prorate")}
                    if v is not None else {},
                    "factor": (ln.base or {}).get("factor"), "days": (ln.base or {}).get("days"),
                    "period_days": (ln.base or {}).get("period_days"), "raw_amount": _s(ln.raw_amount),
                    "worked_out": (ln.base or {}).get("worked_out"), "before": (ln.base or {}).get("before"),
                    "capped": "above_cap" in (ln.flags or []), "changed": bool(ln.changed_by)})
    return out
