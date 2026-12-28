"""
Phase 14 A: expenses and travel.

  policy_for(db, emp)            the company's expense policy (per legal entity), with the overrides
                                 for the person's designation or grade applied
  check(db, claim)               the flags: over a limit, no receipt, too old, a duplicate,
                                 a weekend or holiday; each warns, or blocks if HR set that rule to block
  claims                         create / lines / receipt / submit → the manager → HR/Finance → approved
  payroll_items(...)             approved claims paid with a month's payroll (not taxed), stamped
                                 at compute, "paid" when the month is finalised
  trips                          travel requests with an advance; the trip's claims are set against it;
                                 run_due() recovers a balance unsettled 30 days after the trip (a loan)
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import re
import secrets
from datetime import date, datetime, timedelta

from fastapi import HTTPException
from sqlalchemy.orm import Session, joinedload

from app.models.app_setting import AppSetting
from app.models.employee import Employee
from app.models.expense import CATEGORIES, MODES, VEHICLES, ExpenseClaim, ExpenseLine, TravelRequest

POLICY_KEY = "expense_policy"
FILES_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), "stored_documents", "expenses")
MAX_FILE = 8 * 1024 * 1024
TYPES = {"application/pdf": (b"%PDF",), "image/jpeg": (b"\xff\xd8",), "image/png": (b"\x89PNG",), "image/webp": (b"RIFF",)}
ADVANCE_DAYS = 30          # an advance not settled this long after the trip is recovered in payroll
ACTIVE = ("submitted", "pending_hr", "approved", "paid")
OPEN_CLAIM = ("draft", "submitted", "pending_hr")
ON_THE_TRIP = ("local_conveyance", "mileage", "food", "lodging")     # spent during a trip (tickets are bought before)
LABELS = {"travel": "Travel (Tickets)", "local_conveyance": "Local Conveyance", "mileage": "Own Vehicle (km)",
          "food": "Food", "lodging": "Lodging", "mobile_internet": "Mobile / Internet", "medical": "Medical",
          "other": "Other"}

# Starting values, per currency (HR changes them per company). Limits: None = no limit.
_IN = {"categories": {"travel": {}, "local_conveyance": {"limit_per_day": 1500}, "mileage": {},
                      "food": {"limit_per_day": 1000}, "lodging": {"limit_per_day": 4000},
                      "mobile_internet": {"limit_per_claim": 1000}, "medical": {}, "other": {}},
       "receipt_above": 500, "km_rates": {"car": 12.0, "two_wheeler": 6.0},
       "max_line": 1_000_000, "unusual_above": 100_000}
_GULF = {"categories": {"travel": {}, "local_conveyance": {"limit_per_day": 100}, "mileage": {},
                        "food": {"limit_per_day": 100}, "lodging": {"limit_per_day": 500},
                        "mobile_internet": {"limit_per_claim": 150}, "medical": {}, "other": {}},
         "receipt_above": 50, "km_rates": {"car": 1.0, "two_wheeler": 0.5},
         "max_line": 50_000, "unusual_above": 5_000}
_SCALE = {"KWD": 0.1, "OMR": 0.1, "BHD": 0.1}          # a dinar / rial is worth about ten dirhams
COMMON = {"max_age_days": 60, "age_mode": "warn", "receipt_mode": "warn", "flag_weekends": True, "overrides": [],
          "max_km_day": 1000,              # 42: own-vehicle km a day, all claims together
          "pay_now_default": False}        # 28 N: approved claims paid at once (a payment batch), not with the salary


def _err(field: str, msg: str) -> HTTPException:
    return HTTPException(422, [{"loc": ["body", field], "msg": msg, "type": "value_error"}])


SYMBOLS = {"INR": "₹"}          # as the screens show it; other currencies by their code


def _money(cur: str, x: float) -> str:
    return f"{SYMBOLS[cur]}{x:,.2f}" if cur in SYMBOLS else f"{cur} {x:,.2f}"


def _entity(db: Session, emp: Employee):
    from app.services import org_scope
    return org_scope.entity_of(db, emp)


def currency_of(db: Session, emp: Employee) -> str:
    e = _entity(db, emp)
    return (getattr(e, "currency", None) or "INR").upper()


def today_for(db: Session, emp: Employee) -> date:
    from app.services import location_service
    return location_service.now_in(location_service.timezone_for(db, emp)).date()


# ─────────────────────────────────────────────────────────────── the policy

def default_policy(currency: str) -> dict:
    base = json.loads(json.dumps(_IN if currency == "INR" else _GULF))
    k = _SCALE.get(currency, 1.0)
    if k != 1.0:
        for c in base["categories"].values():
            for f in ("limit_per_day", "limit_per_claim"):
                if c.get(f):
                    c[f] = round(c[f] * k, 3)
        for f in ("receipt_above", "max_line", "unusual_above"):
            base[f] = round(base[f] * k, 3)
        base["km_rates"] = {v: round(r * k, 3) for v, r in base["km_rates"].items()}
    for name in CATEGORIES:
        c = base["categories"].setdefault(name, {})
        c.setdefault("enabled", True)
        c.setdefault("limit_per_day", None)
        c.setdefault("limit_per_claim", None)
        c.setdefault("mode", "warn")
    return {**json.loads(json.dumps(COMMON)), **base, "currency": currency}


def _saved(db: Session) -> dict:
    row = db.get(AppSetting, POLICY_KEY)
    try:
        return json.loads(row.value) if row and row.value else {}
    except ValueError:
        return {}


def policy(db: Session, entity) -> dict:
    """The company's policy: the saved one over the defaults for its currency."""
    cur = (getattr(entity, "currency", None) or "INR").upper()
    p = default_policy(cur)
    saved = _saved(db).get(str(getattr(entity, "id", "default"))) or {}
    for k, v in saved.items():
        if k == "categories" and isinstance(v, dict):
            for name, c in v.items():
                if name in p["categories"] and isinstance(c, dict):
                    p["categories"][name].update(c)
        elif k in p and k != "currency":
            p[k] = v
    return p


def policy_for(db: Session, emp: Employee) -> dict:
    """The policy for this person: the company's, with overrides for their designation or grade."""
    p = policy(db, _entity(db, emp))
    designation = (emp.designation or "").strip().lower()
    grade = str(((getattr(emp, "custom", None) or {}).get("grade")) or "").strip().lower()
    for o in p.get("overrides") or []:
        value = str(o.get("value") or "").strip().lower()
        hit = value and ((o.get("match") == "designation" and value == designation)
                         or (o.get("match") == "grade" and value == grade))
        if hit and o.get("category") in p["categories"]:
            c = p["categories"][o["category"]]
            for f in ("limit_per_day", "limit_per_claim"):
                if f in o:
                    c[f] = o[f]
    return p


def _num(v, field: str, lo: float = 0.0, hi: float = 10_000_000, allow_none: bool = True):
    if v in (None, ""):
        if allow_none:
            return None
        raise _err(field, "Enter an amount")
    try:
        x = float(v)
    except (TypeError, ValueError):
        raise _err(field, "Enter a number") from None
    if not math.isfinite(x) or x < lo or x > hi:
        raise _err(field, f"Between {lo:g} and {hi:,.0f}")
    return x


def save_policy(db: Session, entity, values: dict) -> dict:
    """Validate and save a company's policy (only the known fields)."""
    clean: dict = {}
    cats = values.get("categories") or {}
    if not isinstance(cats, dict):
        raise _err("categories", "Categories, by name")
    clean["categories"] = {}
    for name, c in cats.items():
        if name not in CATEGORIES or not isinstance(c, dict):
            raise _err("categories", f"Unknown category: {name}")
        out = {}
        if "enabled" in c:
            out["enabled"] = bool(c["enabled"])
        for f in ("limit_per_day", "limit_per_claim"):
            if f in c:
                out[f] = _num(c[f], f"categories.{name}.{f}", 0.01)
        if "mode" in c:
            if c["mode"] not in ("warn", "block"):
                raise _err(f"categories.{name}.mode", "Warn or block")
            out["mode"] = c["mode"]
        clean["categories"][name] = out
    if "receipt_above" in values:
        clean["receipt_above"] = _num(values["receipt_above"], "receipt_above", 0, allow_none=False)
    for f in ("max_line", "unusual_above"):              # 42: a hard cap a line, and a flag above
        if f in values:
            clean[f] = _num(values[f], f, 0.01, MAX_BASE, allow_none=False)
    if "max_line" in clean or "unusual_above" in clean:
        now = policy(db, entity)
        if clean.get("unusual_above", now["unusual_above"]) >= clean.get("max_line", now["max_line"]):
            raise _err("unusual_above", "Less than the Largest Line Allowed (a larger line can't be sent)")
    if "max_km_day" in values:
        clean["max_km_day"] = int(_num(values["max_km_day"], "max_km_day", 1, 5000, allow_none=False))
    if "max_age_days" in values:
        clean["max_age_days"] = int(_num(values["max_age_days"], "max_age_days", 1, 366, allow_none=False))
    for f in ("age_mode", "receipt_mode"):
        if f in values:
            if values[f] not in ("warn", "block"):
                raise _err(f, "Warn or block")
            clean[f] = values[f]
    if "flag_weekends" in values:
        clean["flag_weekends"] = bool(values["flag_weekends"])
    if "pay_now_default" in values:
        clean["pay_now_default"] = bool(values["pay_now_default"])
    if "km_rates" in values:
        kr = values["km_rates"] or {}
        if not isinstance(kr, dict):
            raise _err("km_rates", "A rate per km for each vehicle")
        clean["km_rates"] = {v: _num(kr.get(v), f"km_rates.{v}", 0, 1000, allow_none=False) for v in VEHICLES if v in kr}
    if "overrides" in values:
        ovs = []
        raw = values["overrides"] or []
        if not isinstance(raw, list) or len(raw) > 200:
            raise _err("overrides", "A list of up to 200 limits")
        for i, o in enumerate(raw):
            if not isinstance(o, dict):
                raise _err(f"overrides.{i}.match", "A limit for a designation or grade")
            if o.get("match") not in ("designation", "grade"):
                raise _err(f"overrides.{i}.match", "Designation or grade")
            if not str(o.get("value") or "").strip():
                raise _err(f"overrides.{i}.value", "Which designation or grade")
            if o.get("category") not in CATEGORIES:
                raise _err(f"overrides.{i}.category", "Choose a category")
            ovs.append({"match": o["match"], "value": str(o["value"]).strip()[:100], "category": o["category"],
                        "limit_per_day": _num(o.get("limit_per_day"), f"overrides.{i}.limit_per_day", 0.01),
                        "limit_per_claim": _num(o.get("limit_per_claim"), f"overrides.{i}.limit_per_claim", 0.01)})
        clean["overrides"] = ovs
    saved = _saved(db)
    key = str(getattr(entity, "id", "default"))
    old = saved.get(key) or {}
    merged = {**old, **{k: v for k, v in clean.items() if k != "categories"}}
    merged["categories"] = {**(old.get("categories") or {})}
    for name, c in clean["categories"].items():
        merged["categories"][name] = {**merged["categories"].get(name, {}), **c}
    saved[key] = merged
    row = db.get(AppSetting, POLICY_KEY)
    if row is None:
        db.add(AppSetting(key=POLICY_KEY, value=json.dumps(saved)))
    else:
        row.value = json.dumps(saved)
    db.commit()
    return policy(db, entity)


# ─────────────────────────────────────────────────────────────── checks (flags)

def _holiday(db: Session, emp: Employee, day: date) -> str | None:
    from app.models.holiday import Holiday
    from app.services.attendance_status import site_of
    h = (db.query(Holiday).filter(Holiday.date == day)
         .filter((Holiday.location_id.is_(None)) | (Holiday.location_id == site_of(db, emp))).first())
    return h.name if h else None


def check(db: Session, claim: ExpenseClaim, today: date | None = None) -> list[dict]:
    """Every flag for the claim's lines: {code, message, line_id, block}."""
    emp = claim.employee
    p = policy_for(db, emp)
    cur = claim.currency
    today = today or today_for(db, emp)
    flags: list[dict] = []

    def flag(code, msg, line=None, block=False):
        flags.append({"code": code, "message": msg, "line_id": line.id if line is not None else None, "block": bool(block)})

    lines = list(claim.lines)
    # other active claims of this person (a limit per day can't be beaten by splitting the claim)
    others = (db.query(ExpenseLine).join(ExpenseClaim)
              .filter(ExpenseClaim.employee_id == emp.id, ExpenseClaim.id != claim.id,
                      ExpenseClaim.status.in_(ACTIVE)).all())
    # possible duplicates are also looked for in the person's drafts
    not_rejected = (db.query(ExpenseLine).join(ExpenseClaim)
                    .filter(ExpenseClaim.employee_id == emp.id, ExpenseClaim.id != claim.id,
                            ExpenseClaim.status.notin_(("rejected", "cancelled"))).all())
    for ln in lines:
        c = p["categories"].get(ln.category) or {}
        if not c.get("enabled", True):
            flag("category_off", f"{LABELS.get(ln.category, ln.category)} is not claimable here.", ln, True)
        if ln.category != "mileage" and not ln.receipt_stored and ln.base_amount > float(p["receipt_above"] or 0):
            flag("no_receipt", f"{ln.date:%d %b}, {_money(cur, ln.base_amount)}: a receipt is needed above "
                               f"{_money(cur, float(p['receipt_above']))}.", ln, p["receipt_mode"] == "block")
        age = (today - ln.date).days
        if age > int(p["max_age_days"]):
            flag("too_old", f"{ln.date:%d %b %Y} is {age} days ago; claims are accepted for {p['max_age_days']} days.",
                 ln, p["age_mode"] == "block")
        if p.get("flag_weekends", True):
            hol = _holiday(db, emp, ln.date)
            if hol:
                flag("holiday", f"{ln.date:%d %b} is a holiday ({hol}).", ln)
            else:
                from app.services import shift_service
                try:
                    off = shift_service.is_weekly_off(db, emp.id, ln.date)
                except Exception:  # noqa: BLE001  (no shift set up: no weekend check)
                    off = False
                if off:
                    flag("weekend", f"{ln.date:%d %b} is a weekly off.", ln)
        if p.get("unusual_above") and ln.base_amount > float(p["unusual_above"]):
            flag("unusual_amount", f"{ln.date:%d %b}, {_money(cur, ln.base_amount)}: an unusual amount (above "
                                   f"{_money(cur, float(p['unusual_above']))}), check the bill.", ln)
        t = claim.trip
        last = ln.date + timedelta(days=max(1, int(ln.days or 1)) - 1)
        if t is not None and ln.category in ON_THE_TRIP and (ln.date < t.start_date or last > t.end_date):
            flag("outside_trip", f"{ln.date:%d %b}: outside the trip to {t.to_place} "
                                 f"({t.start_date:%d %b} – {t.end_date:%d %b}).", ln)
        most = float(p.get("max_line") or MAX_BASE)
        if ln.base_amount > most + 0.004:                # 42: filled from a bill, or the limit was lowered since
            flag("over_cap", f"{ln.date:%d %b}, {_money(cur, ln.base_amount)}: more than {_money(cur, most)} on one "
                             "line (HR sets this limit).", ln, True)
        possible = None
        for o in [*lines, *not_rejected]:
            if o.id == ln.id or (o in lines and o.id < ln.id) or ln.id is None:
                continue
            same_receipt = ln.receipt_sha256 and o.receipt_sha256 == ln.receipt_sha256
            same_amount = o.date == ln.date and abs(o.base_amount - ln.base_amount) < 0.01
            same_bill = (same_amount and ln.merchant
                         and (o.merchant or "").strip().lower() == ln.merchant.strip().lower())
            if (same_receipt or same_bill) and (o in lines or o in others):
                where = "in this claim" if o in lines else f"in claim #{o.claim_id}"
                flag("duplicate", f"{ln.date:%d %b}, {_money(cur, ln.base_amount)}: the same "
                                  f"{'receipt' if same_receipt else 'amount, date and merchant'} as a line {where}.", ln)
                break
            if possible is None and same_amount and o.category == ln.category:
                possible = o
        else:
            if possible is not None:
                where = "in this claim" if possible in lines else f"in claim #{possible.claim_id}"
                flag("possible_duplicate", f"{ln.date:%d %b}, {_money(cur, ln.base_amount)}: possible duplicate, the "
                                           f"same date, category and amount as a line {where}.", ln)
    # limits: per day (with the person's other active claims) and per claim
    for name, c in p["categories"].items():
        mine = [ln for ln in lines if ln.category == name]
        if not mine:
            continue
        label = LABELS.get(name, name)
        if c.get("limit_per_day"):
            limit = float(c["limit_per_day"])
            per_day: dict = {}                 # a line of several days / nights is spread over them
            firsts: dict = {}
            for ln in [*mine, *[o for o in others if o.category == name]]:
                n = max(1, int(getattr(ln, "days", None) or 1))
                for k in range(n):
                    dd = ln.date + timedelta(days=k)
                    per_day[dd] = per_day.get(dd, 0.0) + ln.base_amount / n
                    if ln in mine:
                        firsts.setdefault(dd, ln)
            for day in sorted(firsts):
                total = round(per_day[day], 2)
                if total > limit + 0.004:
                    first = firsts[day]
                    flag("over_limit", f"{label} on {day:%d %b}: {_money(cur, total)}, over the {_money(cur, limit)} "
                                       f"a day limit by {_money(cur, total - limit)}.", first, c.get("mode") == "block")
        if c.get("limit_per_claim"):
            limit = float(c["limit_per_claim"])
            total = sum(ln.base_amount for ln in mine)
            if total > limit + 0.004:
                flag("over_limit", f"{label}: {_money(cur, total)} in this claim, over the {_money(cur, limit)} limit "
                                   f"by {_money(cur, total - limit)}.", mine[0], c.get("mode") == "block")
    most_km = float(p.get("max_km_day") or 1000)           # 42: own-vehicle km a day, every open claim
    by_day: dict = {}
    for ln in lines:
        if ln.category == "mileage" and ln.km:
            by_day.setdefault(ln.date, []).append(ln)
    for day, mine in sorted(by_day.items()):
        km = sum(float(x.km or 0) for x in [*mine, *[o for o in not_rejected
                                                     if o.category == "mileage" and o.date == day]])
        if km > most_km + 1e-9:
            flag("km_day", f"{day:%d %b}: {km:,.0f} km claimed, more than {most_km:,.0f} km a day.", mine[0], True)
    return flags


# ─────────────────────────────────────────────────────────────── claims

def _recount(claim: ExpenseClaim) -> None:
    claim.total = round(sum(ln.base_amount for ln in claim.lines), 2)


def _editable(claim: ExpenseClaim) -> None:
    if claim.status != "draft":
        raise HTTPException(409, "Only a draft can be changed" + (": edit it again first" if claim.status == "rejected" else ""))


def create_claim(db: Session, emp: Employee, title: str, trip_id: int | None = None) -> ExpenseClaim:
    title = (title or "").strip()
    if len(title) < 2:
        raise _err("title", "Give the claim a name, e.g. Pune visit, November")
    trip = _own_trip(db, emp, trip_id) if trip_id else None
    c = ExpenseClaim(employee_id=emp.id, title=title[:150], trip_id=trip.id if trip else None,
                     currency=currency_of(db, emp), status="draft")
    db.add(c)
    db.commit()
    return c


def _own_trip(db: Session, emp: Employee, trip_id: int) -> TravelRequest:
    t = db.get(TravelRequest, trip_id)
    if t is None or t.employee_id != emp.id:
        raise _err("trip_id", "Choose one of your trips")
    if t.status not in ("approved", "closed"):
        raise _err("trip_id", "Only an approved trip can have claims")
    return t


def update_claim(db: Session, claim: ExpenseClaim, title: str | None, trip_id: int | None, set_trip: bool) -> ExpenseClaim:
    _editable(claim)
    if title is not None:
        if len(title.strip()) < 2:
            raise _err("title", "Give the claim a name")
        claim.title = title.strip()[:150]
    if set_trip:
        claim.trip_id = _own_trip(db, claim.employee, trip_id).id if trip_id else None
    db.commit()
    return claim


# ISO 4217 codes in use (a typo like XYZ is refused)
CURRENCY_CODES = frozenset("""AED AFN ALL AMD ANG AOA ARS AUD AWG AZN BAM BBD BDT BGN BHD BIF BMD BND BOB BRL BSD BTN BWP
BYN BZD CAD CDF CHF CLP CNY COP CRC CUP CVE CZK DJF DKK DOP DZD EGP ERN ETB EUR FJD FKP GBP GEL GHS GIP GMD GNF GTQ GYD
HKD HNL HTG HUF IDR ILS INR IQD IRR ISK JMD JOD JPY KES KGS KHR KMF KPW KRW KWD KYD KZT LAK LBP LKR LRD LSL LYD MAD MDL
MGA MKD MMK MNT MOP MRU MUR MVR MWK MXN MYR MZN NAD NGN NIO NOK NPR NZD OMR PAB PEN PGK PHP PKR PLN PYG QAR RON RSD RUB
RWF SAR SBD SCR SDG SEK SGD SHP SLE SOS SRD SSP STN SYP SZL THB TJS TMT TND TOP TRY TTD TWD TZS UAH UGX USD UYU UZS VES
VND VUV WST XAF XCD XOF XPF YER ZAR ZMW ZWL""".split())
MAX_BASE = 10_000_000


def _line_values(db: Session, claim: ExpenseClaim, d: dict, line: ExpenseLine | None = None) -> dict:
    emp = claim.employee
    p = policy_for(db, emp)
    v: dict = {}
    category = d.get("category", line.category if line else None)
    if category not in CATEGORIES:
        raise _err("category", "Choose a category")
    if not p["categories"].get(category, {}).get("enabled", True):
        raise _err("category", f"{LABELS[category]} is not claimable in your company")
    v["category"] = category
    day = d.get("date", line.date if line else None)
    if isinstance(day, str):
        try:
            day = date.fromisoformat(day)
        except ValueError:
            raise _err("date", "Pick the date") from None
    if not isinstance(day, date):
        raise _err("date", "Pick the date")
    if day > today_for(db, emp):
        raise _err("date", "The date can't be in the future")
    if day < today_for(db, emp) - timedelta(days=366):
        raise _err("date", "More than a year ago: check the date")
    joined = emp.join_date.date() if isinstance(emp.join_date, datetime) else emp.join_date
    if joined and day < joined:
        raise _err("date", f"Before they joined ({joined:%d %b %Y})")
    v["date"] = day
    desc = str(d.get("description", line.description if line else "") or "").strip()
    if len(desc) < 2:
        raise _err("description", "What was it for?")
    v["description"] = desc[:300]
    v["merchant"] = (str(d.get("merchant", line.merchant if line else "") or "").strip()[:120]) or None
    if category == "mileage":
        km = _num(d.get("km", line.km if line else None), "km", 0.1, 5000, allow_none=False)
        vehicle = d.get("vehicle", line.vehicle if line else None) or "car"
        if vehicle not in VEHICLES:
            raise _err("vehicle", "Car or two-wheeler")
        rate = float((p.get("km_rates") or {}).get(vehicle) or 0)
        if rate <= 0:
            raise _err("vehicle", "No rate per km is set for this vehicle: ask HR")
        most = float(p.get("max_km_day") or 1000)
        q = (db.query(ExpenseLine).join(ExpenseClaim)
             .filter(ExpenseClaim.employee_id == emp.id, ExpenseClaim.status.notin_(("rejected", "cancelled")),
                     ExpenseLine.category == "mileage", ExpenseLine.date == day))
        if line is not None and line.id is not None:
            q = q.filter(ExpenseLine.id != line.id)
        before = sum(float(o.km or 0) for o in q.all())
        if before + km > most + 1e-9:                     # 42: 5,000 km in a day is a typo
            raise _err("km", f"At most {most:,.0f} km a day" + (f" ({before:,.0f} km already claimed on {day:%d %b})"
                                                              if before else ""))
        v.update(km=km, vehicle=vehicle, currency=claim.currency, rate=1.0, amount=round(km * rate, 2))
        v["base_amount"] = v["amount"]
        _cap(p, v["base_amount"], "km", claim.currency)
        return v
    v.update(km=None, vehicle=None)
    days = d.get("days", line.days if line else None)       # stage 7: a 4-night hotel on one line
    try:
        days = int(days) if days not in (None, "") else None
    except (TypeError, ValueError):
        raise _err("days", "1 to 60 days") from None
    if days is not None and not 1 <= days <= 60:
        raise _err("days", "1 to 60 days")
    if days and day + timedelta(days=days - 1) > today_for(db, emp):
        raise _err("days", "The days covered can't run into the future")
    v["days"] = days if days and days > 1 else None
    amount = _num(d.get("amount", line.amount if line else None), "amount", 0.01, allow_none=False)
    cur = str(d.get("currency", line.currency if line else claim.currency) or claim.currency).strip().upper()
    if not re.fullmatch(r"[A-Z]{3}", cur) or (cur != claim.currency and cur not in CURRENCY_CODES):
        raise _err("currency", "A 3-letter currency code, e.g. USD")
    if cur == claim.currency:
        rate = 1.0
    else:
        rate = _num(d.get("rate", line.rate if line and line.currency == cur else None), "rate", 0.000001, 100_000,
                    allow_none=False)
    if amount * rate > MAX_BASE:
        raise _err("rate" if cur != claim.currency else "amount",
                   f"That comes to more than {MAX_BASE:,} {claim.currency}: check the amount and the rate")
    v.update(amount=round(amount, 2), currency=cur, rate=rate, base_amount=round(amount * rate, 2))
    _cap(p, v["base_amount"], "rate" if cur != claim.currency else "amount", claim.currency)
    return v


def _cap(p: dict, base: float, field: str, cur: str) -> None:
    most = float(p.get("max_line") or MAX_BASE)
    if base > most + 0.004:                              # 42: a 1-crore line is a typo, not a bill
        raise _err(field, f"More than {_money(cur, most)} on one line: check the amount (HR sets this limit)")


def add_line(db: Session, claim: ExpenseClaim, d: dict) -> ExpenseLine:
    _editable(claim)
    if len(claim.lines) >= 100:
        raise HTTPException(409, "A claim has at most 100 lines: start another claim")
    ln = ExpenseLine(claim_id=claim.id, **_line_values(db, claim, d))
    db.add(ln)
    db.flush()
    db.refresh(claim)
    _recount(claim)
    db.commit()
    return ln


def _line_of(db: Session, claim: ExpenseClaim, line_id: int) -> ExpenseLine:
    ln = db.get(ExpenseLine, line_id)
    if ln is None or ln.claim_id != claim.id:
        raise HTTPException(404, "Line not found")
    return ln


def update_line(db: Session, claim: ExpenseClaim, line_id: int, d: dict) -> ExpenseLine:
    _editable(claim)
    ln = _line_of(db, claim, line_id)
    for k, val in _line_values(db, claim, d, ln).items():
        setattr(ln, k, val)
    from app.services import bill_ocr
    bill_ocr.saved(ln)
    db.flush()
    _recount(claim)
    db.commit()
    return ln


def delete_line(db: Session, claim: ExpenseClaim, line_id: int) -> None:
    _editable(claim)
    ln = _line_of(db, claim, line_id)
    _remove_file(ln.receipt_stored)
    db.delete(ln)
    db.flush()
    db.refresh(claim)
    _recount(claim)
    db.commit()


def _sniff(data: bytes) -> str | None:
    for ctype, magics in TYPES.items():
        if any(data.startswith(m) for m in magics):
            return ctype
    return None


def _remove_file(stored: str | None) -> None:
    if stored:
        try:
            os.remove(os.path.join(FILES_DIR, os.path.basename(stored)))
        except OSError:
            pass


def check_file(data: bytes) -> str:
    if not data:
        raise _err("file", "The file is empty")
    if len(data) > MAX_FILE:
        raise HTTPException(413, "The file is over 8 MB. Take the photo again, or send a smaller PDF.")
    ctype = _sniff(data)
    if ctype is None:
        raise HTTPException(415, "A photo (JPG, PNG, WebP) or a PDF, please")
    return ctype


def add_receipt(db: Session, claim: ExpenseClaim, line_id: int, filename: str, data: bytes, blank=(),
                via: str | None = None) -> ExpenseLine:
    _editable(claim)
    ln = _line_of(db, claim, line_id)
    ctype = check_file(data)
    os.makedirs(FILES_DIR, exist_ok=True)
    ext = {"application/pdf": ".pdf", "image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp"}[ctype]
    stored = f"{claim.id}-{ln.id}-{secrets.token_hex(8)}{ext}"
    from app.services import filestore            # 28 O: encrypted at rest
    filestore.write(os.path.join(FILES_DIR, stored), data)
    _remove_file(ln.receipt_stored)
    ln.receipt_stored, ln.receipt_name, ln.receipt_type = stored, (filename or stored)[:120], ctype
    ln.receipt_size, ln.receipt_sha256 = len(data), hashlib.sha256(data).hexdigest()
    from app.services import bill_ocr            # 34 A: the bill read after the commit
    bill_ocr.start(db, ln, blank, via)
    db.commit()
    return ln


def remove_receipt(db: Session, claim: ExpenseClaim, line_id: int) -> ExpenseLine:
    _editable(claim)
    ln = _line_of(db, claim, line_id)
    _remove_file(ln.receipt_stored)
    ln.receipt_stored = ln.receipt_name = ln.receipt_type = ln.receipt_sha256 = None
    ln.receipt_size = None
    from app.services import bill_ocr
    bill_ocr.stop(ln)
    db.commit()
    return ln


def receipt_path(ln: ExpenseLine) -> str | None:
    return os.path.join(FILES_DIR, os.path.basename(ln.receipt_stored)) if ln.receipt_stored else None


def _manager(db: Session, emp: Employee) -> Employee | None:
    m = db.get(Employee, emp.reporting_manager_id) if emp.reporting_manager_id else None
    return m if m is not None and m.is_active and m.id != emp.id else None


def submit(db: Session, claim: ExpenseClaim, by: Employee, pay_now: bool | None = None) -> ExpenseClaim:
    _editable(claim)
    if pay_now is not None:
        claim.pay_now_asked = bool(pay_now)                # 28 N: the person asks to be paid at once
    if not claim.lines:
        raise _err("lines", "Add at least one expense")
    empty = [ln for ln in claim.lines if ln.base_amount <= 0]       # 34 A: a bill not read yet
    if empty:
        raise HTTPException(422, [{"loc": ["body", "lines", ln.id], "type": "value_error",
                                   "msg": f"{ln.date:%d %b}, {ln.description}: type the amount"} for ln in empty])
    flags = check(db, claim)
    blocked = [f for f in flags if f["block"]]
    if blocked:
        raise HTTPException(422, [{"loc": ["body", "lines", f["line_id"] or 0], "msg": f["message"], "type": "value_error"}
                                  for f in blocked])
    _recount(claim)
    claim.flags = flags
    m = _manager(db, claim.employee)
    claim.manager_id = m.id if m else None
    claim.status = "submitted" if m else "pending_hr"
    claim.submitted_at = datetime.utcnow()
    claim.manager_by = claim.manager_at = claim.manager_note = None
    claim.hr_by = claim.hr_at = claim.hr_note = None
    from app.services import approval_routes                 # §78 A: a matching route takes over the steps
    flow = approval_routes.start(db, "expense", claim, claim.employee)
    if flow is not None:
        claim.status = approval_routes.waiting_status(flow, "submitted")
    db.commit()
    who = ([a.id for a in approval_routes.approvers_of(db, flow, claim.employee)] if flow is not None
           else [m.id] if m else _hr_ids(db, claim.employee_id))
    _tell(db, who, "Expense claim to approve",
          f"{claim.employee.name}: {claim.title}, {_money(claim.currency, claim.total)}"
          + (f" ({len(flags)} flag{'s' if len(flags) != 1 else ''})" if flags else "") + ".",
          f"/expenses/claims/{claim.id}", by.id)
    return claim


def _hr_ids(db: Session, not_id: int | None = None) -> list[int]:
    """HR whose companies cover this person (not the person)."""
    from app.services.org_scope import hr_covering
    emp = db.query(Employee).execution_options(skip_scope=True).filter(Employee.id == not_id).first() if not_id else None
    return hr_covering(db, emp)


def _tell(db: Session, ids, title: str, message: str, link: str, by: int | None = None) -> None:
    from app.services.notification_service import notify
    for pid in {i for i in ids if i}:
        notify(db, pid, title=title, message=message, category="approval", link=link, created_by=by, commit=False)
    db.commit()


def _whatsapp(db: Session, emp: Employee, text: str) -> None:
    try:
        from app.services import messaging
        messaging.notify_employee(db, emp, "hr_message", message=text)
    except Exception:  # noqa: BLE001  (a message that can't go out never undoes the decision)
        pass


def can_manager_decide(db: Session, user: Employee, emp_id: int) -> bool:
    from app.core.dependencies import is_manager_of
    return user.id != emp_id and is_manager_of(user, emp_id, db)


def _needs_note(note: str | None) -> str:
    note = (note or "").strip()
    if len(note) < 3:
        raise _err("note", "Say why, so they can fix it")
    return note[:500]


def manager_decide(db: Session, claim: ExpenseClaim, user: Employee, approve: bool, note: str | None) -> ExpenseClaim:
    if claim.status != "submitted":
        raise HTTPException(409, f"This claim is {claim.status.replace('_', ' ')}")
    from app.services import approval_routes
    flow = approval_routes.open_flow(db, "expense", claim.id, lock=True)      # §78 A: the route's own steps
    if flow is not None:
        return _routed(db, claim, flow, user, approve, note)
    if not can_manager_decide(db, user, claim.employee_id):
        raise HTTPException(403, "Only their manager decides this step")
    claim.manager_by, claim.manager_at = user.id, datetime.utcnow()
    if approve:
        claim.manager_note = (note or "").strip()[:500] or None
        claim.status = "pending_hr"
        db.commit()
        _tell(db, _hr_ids(db, claim.employee_id), "Expense claim for HR / Finance",
              f"{claim.employee.name}: {claim.title}, {_money(claim.currency, claim.total)}, approved by {user.name}.",
              f"/expenses/claims/{claim.id}", user.id)
    else:
        claim.manager_note = _needs_note(note)
        claim.status = "rejected"
        db.commit()
        _rejected(db, claim, user, claim.manager_note)
    return claim


def _rejected(db: Session, claim: ExpenseClaim, user: Employee, note: str) -> None:
    _tell(db, [claim.employee_id], "Expense claim sent back", f"{claim.title}: {note}", f"/expenses/claims/{claim.id}", user.id)
    _whatsapp(db, claim.employee, f"your expense claim \"{claim.title}\" was sent back: {note}. Open the app to fix it.")


def hr_decide(db: Session, claim: ExpenseClaim, user: Employee, approve: bool, note: str | None,
              lines: list[dict] | None = None, pay_now: bool | None = None) -> ExpenseClaim:
    """HR / Finance: approve (optionally cutting lines: {line_id, approved_amount, note}) or send back."""
    if claim.status != "pending_hr":
        raise HTTPException(409, f"This claim is {claim.status.replace('_', ' ')}"
                                 + (": the manager approves it first" if claim.status == "submitted" else ""))
    from app.services import approval_routes
    flow = approval_routes.open_flow(db, "expense", claim.id, lock=True)      # §78 A: the route's own steps
    if flow is not None:
        return _routed(db, claim, flow, user, approve, note, lines, pay_now)
    if user.role != "admin":
        raise HTTPException(403, "HR or Finance decides this step")
    if user.id == claim.employee_id:
        raise HTTPException(403, "Another HR person approves your own claim")
    if not approve:
        claim.hr_by, claim.hr_at, claim.hr_note = user.id, datetime.utcnow(), _needs_note(note)
        claim.status = "rejected"
        db.commit()
        _rejected(db, claim, user, claim.hr_note)
        _hook(db, "expense.decided", claim, decision="rejected")
        return claim
    return _approved(db, claim, user, note, lines, pay_now)


def _routed(db: Session, claim: ExpenseClaim, flow, user: Employee, approve: bool, note: str | None,
            lines: list[dict] | None = None, pay_now: bool | None = None) -> ExpenseClaim:
    """§78 A: a claim on an approval route. The current step's approvers decide (HR covering the person may step
    in); the last step approves it as HR / Finance would; a step's send-back ends it."""
    from app.services import approval_routes
    approval_routes.check(db, flow, user)
    now = datetime.utcnow()
    if not approve:
        note = _needs_note(note)
        approval_routes.reject(db, flow, user, note)
        if claim.status == "pending_hr":
            claim.hr_by, claim.hr_at, claim.hr_note = user.id, now, note
        else:
            claim.manager_by, claim.manager_at, claim.manager_note = user.id, now, note
        claim.status = "rejected"
        db.commit()
        _rejected(db, claim, user, note)
        _hook(db, "expense.decided", claim, decision="rejected")
    elif not approval_routes.approve(db, flow, user, note):
        claim.manager_by, claim.manager_at, claim.manager_note = user.id, now, (note or "").strip()[:500] or None
        claim.status = approval_routes.waiting_status(flow, "submitted")
        db.commit()
    else:
        _approved(db, claim, user, note, lines, pay_now)
    approval_routes.announce(db, flow, user)
    return claim


def _approved(db: Session, claim: ExpenseClaim, user: Employee, note: str | None, lines: list[dict] | None = None,
              pay_now: bool | None = None) -> ExpenseClaim:
    """The claim approved, a line cut with its reason; what it pays after a travel advance; the person told."""
    by_id = {ln.id: ln for ln in claim.lines}
    for i, cut in enumerate(lines or []):
        ln = by_id.get(cut.get("line_id"))
        if ln is None:
            raise _err(f"lines.{i}.line_id", "Not a line of this claim")
        amt = _num(cut.get("approved_amount"), f"lines.{i}.approved_amount", 0, ln.base_amount)
        if amt is not None and amt < ln.base_amount - 0.004:
            reason = str(cut.get("note") or "").strip()
            if len(reason) < 3:
                raise _err(f"lines.{i}.note", "Say why the amount is cut")
            ln.approved_amount, ln.hr_note = round(amt, 2), reason[:300]
        else:
            ln.approved_amount, ln.hr_note = None, None
    claim.approved_total = round(sum(ln.base_amount if ln.approved_amount is None else ln.approved_amount
                                     for ln in claim.lines), 2)
    claim.advance_offset = 0.0
    t = claim.trip
    if t is not None and t.advance_paid > 0 and t.recovery_loan_id is None:
        left = round(t.advance_paid - t.advance_settled, 2)
        claim.advance_offset = round(max(0.0, min(left, claim.approved_total)), 2)
        t.advance_settled = round(t.advance_settled + claim.advance_offset, 2)
        if t.advance_settled >= t.advance_paid - 0.004 and t.status == "approved":
            t.status, t.closed_at = "closed", datetime.utcnow()
    claim.payable = round(claim.approved_total - claim.advance_offset, 2)
    claim.hr_by, claim.hr_at, claim.hr_note = user.id, datetime.utcnow(), (note or "").strip()[:500] or None
    claim.status = "approved"
    claim.pay_now = bool(pay_now) if pay_now is not None else bool(policy_for(db, claim.employee).get("pay_now_default"))
    if claim.payable <= 0:                 # all of it was covered by the advance: nothing to pay
        claim.status, claim.paid_at, claim.paid_via = "paid", datetime.utcnow(), "advance"
    db.commit()
    msg = (f"{claim.title}: {_money(claim.currency, claim.approved_total)} approved"
           + (f" ({_money(claim.currency, claim.total - claim.approved_total)} less than claimed)"
              if claim.approved_total < claim.total - 0.004 else "")
           + (f"; {_money(claim.currency, claim.advance_offset)} set against your travel advance" if claim.advance_offset else "")
           + ((f"; {_money(claim.currency, claim.payable)} will be paid to your bank account soon." if claim.pay_now
               else f"; {_money(claim.currency, claim.payable)} comes with your next salary.") if claim.payable > 0 else "."))
    _tell(db, [claim.employee_id], "Expense claim approved", msg, f"/expenses/claims/{claim.id}", user.id)
    _whatsapp(db, claim.employee, f"your expense claim is approved. {msg}")
    _hook(db, "expense.decided", claim, decision="approved")
    return claim


def reopen(db: Session, claim: ExpenseClaim, user: Employee) -> ExpenseClaim:
    """The person edits a sent-back claim and sends it again."""
    if claim.status != "rejected":
        raise HTTPException(409, "Only a claim that was sent back can be edited again")
    if user.id != claim.employee_id:
        raise HTTPException(403, "Only the person who claimed it")
    claim.status = "draft"
    for ln in claim.lines:
        ln.approved_amount = ln.hr_note = None
    db.commit()
    return claim


def cancel(db: Session, claim: ExpenseClaim, user: Employee) -> ExpenseClaim:
    if claim.status not in (*OPEN_CLAIM, "rejected"):
        raise HTTPException(409, f"This claim is {claim.status}: it can't be cancelled")
    if user.id != claim.employee_id and user.role != "admin":
        raise HTTPException(403, "Only the person who claimed it, or HR")
    claim.status = "cancelled"
    from app.services import approval_routes                 # §78 A
    approval_routes.cancel(db, "expense", claim.id, user.id)
    db.commit()
    return claim


# ─────────────────────────────────────────────────────────────── payroll

def payroll_items(db: Session, employee_id: int, year: int, month: int) -> tuple[float, list[dict], list[int]]:
    """Approved claims paid with this month: those already in it, and approved ones not in a payroll yet
    (approved by the end of the month after this one, so an old month's recompute doesn't take new claims)."""
    key = year * 12 + month
    out, ids = [], []
    in_fnf = _in_settlement(db, employee_id)              # paid with the full & final instead
    rows = (db.query(ExpenseClaim).filter(ExpenseClaim.employee_id == employee_id,
                                          ExpenseClaim.status.in_(("approved", "paid")),
                                          ExpenseClaim.offcycle_record_id.is_(None))      # 26 E: paid off-cycle
            .order_by(ExpenseClaim.hr_at, ExpenseClaim.id).all())
    batched = in_batch(db, [c.id for c in rows])
    for c in rows:
        mine = c.payroll_year == year and c.payroll_month == month
        new = c.payroll_year is None and c.status == "approved" and c.hr_at is not None \
            and key >= c.hr_at.year * 12 + c.hr_at.month - 1 and not c.pay_now        # 28 N: paid at once instead
        if (mine or new) and (c.payable or 0) > 0 and c.id not in in_fnf and c.id not in batched:
            out.append({"claim_id": c.id, "label": f"Expense claim #{c.id}: {c.title}", "amount": round(c.payable, 2)})
            ids.append(c.id)
    return round(sum(i["amount"] for i in out), 2), out, ids


def in_batch(db: Session, claim_ids: list[int]) -> set[int]:
    """28 N: claims in a live payment-batch line (being paid at once): not paid by a payroll or a settlement."""
    from app.models.payout import PayoutLine
    from app.services.payouts import live_lines
    if not claim_ids:
        return set()
    return {ln.claim_id for ln in live_lines(db, PayoutLine.claim_id, claim_ids)}


def set_pay_now(db: Session, claim: ExpenseClaim, user: Employee, on: bool) -> ExpenseClaim:
    """28 N: HR / Finance: pay an approved claim at once (a payment batch), or with the salary again."""
    if claim.status != "approved":
        raise HTTPException(409, f"This claim is {claim.status.replace('_', ' ')}")
    if claim.payroll_year is not None or claim.offcycle_record_id is not None:
        raise HTTPException(409, "This claim is in a computed payslip already: it comes with that salary")
    if claim.id in in_batch(db, [claim.id]):
        raise HTTPException(409, "This claim is in a payment batch: cancel that line first")
    if claim.id in _in_settlement(db, claim.employee_id):
        raise HTTPException(409, "This claim is in the person's final settlement")
    claim.pay_now = bool(on)
    db.commit()
    return claim


def paid_now(db: Session, claim: ExpenseClaim, when: datetime | None, ref: str | None) -> None:
    """28 N: from a payment line: paid (when given), or back to approved (a failed / reversed payment)."""
    if when is None:
        if claim.status == "paid" and claim.paid_via in ("now", "outside"):
            claim.status, claim.paid_at, claim.paid_via, claim.payment_ref = "approved", None, None, None
        return
    first = claim.status != "paid"
    claim.status, claim.paid_at, claim.paid_via = "paid", when, "outside" if ref == "outside" else "now"
    claim.payment_ref = (ref or "")[:40] or None
    if first:
        amount = _money(claim.currency, claim.payable or 0)
        _tell(db, [claim.employee_id], "Expense claim paid",
              f"{claim.title}: {amount} was paid to your bank account" + (f" (ref {ref})." if ref and ref != "outside" else "."),
              f"/expenses/claims/{claim.id}", None)
        _whatsapp(db, claim.employee, f"your expense claim \"{claim.title}\" of {amount} was paid to your bank account.")
        _hook(db, "expense.paid", claim, payment_ref=claim.payment_ref)


def trip_paid(db: Session, t: TravelRequest, amount: float, when: datetime | None, ref: str | None,
              by: int | None) -> None:
    """28 N: a travel advance paid through a payment batch (when None: the payment failed / was reversed)."""
    if when is None:
        if t.advance_payment_ref and (t.advance_settled or 0) <= 0.004:
            t.advance_paid, t.advance_paid_at, t.advance_paid_by, t.advance_payment_ref = 0.0, None, None, None
        return
    first = not t.advance_paid
    t.advance_paid, t.advance_paid_at, t.advance_paid_by = round(amount, 2), when, by
    t.advance_payment_ref = (ref or "batch")[:40]
    if first:
        _tell(db, [t.employee_id], "Travel advance paid", f"{_money(t.currency, t.advance_paid)} for {t.to_place} was "
              f"paid to your bank account. Claim the trip's expenses within {ADVANCE_DAYS} days of coming back.",
              f"/expenses/travel/{t.id}", by)


def _hook(db: Session, event: str, c: ExpenseClaim, **extra) -> None:
    """28 P: the claim's webhook (never breaks the HR action)."""
    from app.services import webhooks
    e = c.employee
    webhooks.emit(db, event, {"claim_id": c.id, "employee_id": c.employee_id,
                              "employee_code": e.employee_code if e else None, "title": c.title, "status": c.status,
                              "currency": c.currency, "approved_total": c.approved_total, "payable": c.payable,
                              "pay_now": bool(c.pay_now), "paid_via": c.paid_via, **extra})


def _in_settlement(db: Session, employee_id: int) -> set[int]:
    from app.models.compliance import FinalSettlement
    ids: set[int] = set()
    for s in db.query(FinalSettlement).filter(FinalSettlement.employee_id == employee_id,
                                              FinalSettlement.status.in_(("draft", "approved"))):
        for i in s.items or []:
            code = str(i.get("code") or "")
            if code.startswith("expense:"):
                ids.add(int(code.split(":")[1]))
    return ids


def settlement_items(db: Session, employee_id: int) -> list[dict]:
    """For a full & final: approved claims not in a payroll yet (paid), and open travel advances (recovered)."""
    out = []
    rows = (db.query(ExpenseClaim).filter(ExpenseClaim.employee_id == employee_id, ExpenseClaim.status == "approved",
                                          ExpenseClaim.payroll_year.is_(None)).order_by(ExpenseClaim.id).all())
    batched = in_batch(db, [c.id for c in rows])           # 28 N: being paid at once
    for c in rows:
        if (c.payable or 0) > 0 and c.id not in batched:
            out.append({"code": f"expense:{c.id}", "label": f"Expense claim #{c.id}: {c.title}",
                        "amount": round(c.payable, 2), "detail": "Approved, not yet paid with a salary"})
    for t in (db.query(TravelRequest).filter(TravelRequest.employee_id == employee_id, TravelRequest.advance_paid > 0,
                                             TravelRequest.recovery_loan_id.is_(None),
                                             TravelRequest.status.in_(("approved", "closed")))):
        left = round(t.advance_paid - t.advance_settled, 2)
        if left > 0.004:
            out.append({"code": f"advance:{t.id}", "label": f"Travel advance #{t.id} ({t.to_place}) not settled",
                        "amount": -left, "detail": f"{t.advance_paid:,.2f} paid, {t.advance_settled:,.2f} settled"})
    return out


def settle_with_fnf(db: Session, items: list[dict]) -> None:
    """The full & final is approved: its claims are paid and its advances settled (the caller commits)."""
    now = datetime.utcnow()
    for i in items:
        code = str(i.get("code") or "")
        if code.startswith("expense:"):
            c = db.get(ExpenseClaim, int(code.split(":")[1]))
            if c is not None and c.status == "approved":
                c.status, c.paid_at, c.paid_via = "paid", now, "settlement"
        elif code.startswith("advance:"):
            t = db.get(TravelRequest, int(code.split(":")[1]))
            if t is not None and not t.recovery_loan_id:
                t.advance_settled = round(t.advance_settled - float(i.get("amount") or 0), 2)   # amount is negative
                t.status, t.closed_at = "closed", now


def stamp(db: Session, employee_id: int, year: int, month: int, claim_ids: list[int]) -> None:
    """At compute: these claims are paid with year/month (others stamped to it are released)."""
    for c in db.query(ExpenseClaim).filter(ExpenseClaim.employee_id == employee_id,
                                           ExpenseClaim.payroll_year == year, ExpenseClaim.payroll_month == month,
                                           ExpenseClaim.status == "approved", ExpenseClaim.offcycle_record_id.is_(None)):
        if c.id not in claim_ids:
            c.payroll_year = c.payroll_month = None
    for c in db.query(ExpenseClaim).filter(ExpenseClaim.id.in_(claim_ids or [-1])):
        c.payroll_year, c.payroll_month = year, month


def _paid_by(r):
    """26 E: the claims a payslip pays: an off-cycle one its own; the regular one those not paid off-cycle."""
    if getattr(r, "run_kind", "regular") == "off_cycle":
        return ExpenseClaim.offcycle_record_id == r.id
    return ExpenseClaim.offcycle_record_id.is_(None)


def offcycle_items(db: Session, employee_id: int, record_id: int | None) -> tuple[float, list[dict], list[int]]:
    """26 E: approved claims for an off-cycle payslip: its own, and approved ones not in any payroll yet."""
    in_fnf = _in_settlement(db, employee_id)
    out, ids = [], []
    for c in (db.query(ExpenseClaim).filter(ExpenseClaim.employee_id == employee_id,
                                            ExpenseClaim.status.in_(("approved", "paid")))
              .order_by(ExpenseClaim.hr_at, ExpenseClaim.id)):
        mine = record_id is not None and c.offcycle_record_id == record_id
        new = c.status == "approved" and c.payroll_year is None and c.offcycle_record_id is None and not c.pay_now
        if (mine or new) and (c.payable or 0) > 0 and c.id not in in_fnf and c.id not in in_batch(db, [c.id]):
            out.append({"claim_id": c.id, "label": f"Expense claim #{c.id}: {c.title}", "amount": round(c.payable, 2)})
            ids.append(c.id)
    return round(sum(i["amount"] for i in out), 2), out, ids


def stamp_offcycle(db: Session, record, claim_ids: list[int]) -> None:
    """26 E: these claims are paid by this off-cycle payslip (others it held are released)."""
    for c in db.query(ExpenseClaim).filter(ExpenseClaim.offcycle_record_id == record.id, ExpenseClaim.status == "approved"):
        if c.id not in claim_ids:
            c.offcycle_record_id = c.payroll_year = c.payroll_month = None
    for c in db.query(ExpenseClaim).filter(ExpenseClaim.id.in_(claim_ids or [-1])):
        c.offcycle_record_id, c.payroll_year, c.payroll_month = record.id, record.year, record.month


def mark_paid(db: Session, records) -> None:
    """The month is finalised: its claims are paid."""
    now = datetime.utcnow()
    paid = []
    for r in records:
        for c in db.query(ExpenseClaim).filter(ExpenseClaim.employee_id == r.employee_id, ExpenseClaim.status == "approved",
                                               ExpenseClaim.payroll_year == r.year, ExpenseClaim.payroll_month == r.month,
                                               _paid_by(r)):
            c.status, c.paid_at, c.paid_via = "paid", now, "payroll"
            _tell(db, [c.employee_id], "Expense claim paid",
                  f"{c.title}: {_money(c.currency, c.payable or 0)} is in your {date(r.year, r.month, 1):%B %Y} salary.",
                  f"/expenses/claims/{c.id}")
            paid.append(c)
    db.commit()
    for c in paid:
        _hook(db, "expense.paid", c, payroll_month=f"{c.payroll_year}-{c.payroll_month:02d}")


def unpay(db: Session, record) -> None:
    """The month is reopened: its claims are approved again (and paid when it is finalised again)."""
    for c in db.query(ExpenseClaim).filter(ExpenseClaim.employee_id == record.employee_id, ExpenseClaim.status == "paid",
                                           ExpenseClaim.payroll_year == record.year,
                                           ExpenseClaim.payroll_month == record.month, _paid_by(record)):
        c.status, c.paid_at = "approved", None
    db.commit()


# ─────────────────────────────────────────────────────────────── travel

def _trip_values(db: Session, emp: Employee, d: dict) -> dict:
    v = {}
    for f, label in (("from_place", "Where from"), ("to_place", "Where to")):
        s = str(d.get(f) or "").strip()
        if len(s) < 2:
            raise _err(f, label + "?")
        if not any(ch.isalpha() for ch in s):
            raise _err(f, "A place name, e.g. Pune")
        v[f] = s[:120]
    if " ".join(v["from_place"].lower().split()) == " ".join(v["to_place"].lower().split()):
        raise _err("to_place", "Where to? It's the same as where from")      # 42
    try:
        start = date.fromisoformat(str(d.get("start_date")))
    except ValueError:
        raise _err("start_date", "Pick the first day") from None
    try:
        end = date.fromisoformat(str(d.get("end_date")))
    except ValueError:
        raise _err("end_date", "Pick the last day") from None
    today = today_for(db, emp)
    if start < today - timedelta(days=30):
        raise _err("start_date", "More than 30 days ago: claim the expenses instead")
    if start > today + timedelta(days=366):
        raise _err("start_date", "More than a year ahead: check the date")
    if end < start:
        raise _err("end_date", "The last day can't be before the first day")
    if (end - start).days > 180:
        raise _err("end_date", "A trip of at most 180 days")
    clash = (db.query(TravelRequest).filter(TravelRequest.employee_id == emp.id,
                                            TravelRequest.status.in_(("submitted", "pending_hr", "approved")),
                                            TravelRequest.start_date <= end, TravelRequest.end_date >= start).first())
    if clash is not None:
        raise _err("start_date", f"These days overlap your trip to {clash.to_place} "
                                 f"({clash.start_date:%d %b} – {clash.end_date:%d %b %Y})")
    v["start_date"], v["end_date"] = start, end
    purpose = str(d.get("purpose") or "").strip()
    if len(purpose) < 3:
        raise _err("purpose", "What is the trip for?")
    v["purpose"] = purpose[:500]
    mode = d.get("mode") or "train"
    if mode not in MODES:
        raise _err("mode", "How will you travel?")
    v["mode"] = mode
    v["estimated_cost"] = round(_num(d.get("estimated_cost"), "estimated_cost", 0, allow_none=False), 2)
    adv = round(_num(d.get("advance_amount"), "advance_amount", 0) or 0.0, 2)
    if adv > v["estimated_cost"] + 0.004:
        raise _err("advance_amount", "The advance can't be more than the estimated cost")
    v["advance_amount"] = adv
    return v


def create_trip(db: Session, emp: Employee, d: dict) -> TravelRequest:
    v = _trip_values(db, emp, d)
    m = _manager(db, emp)
    t = TravelRequest(employee_id=emp.id, currency=currency_of(db, emp), manager_id=m.id if m else None,
                      status="submitted" if m else "pending_hr", **v)
    db.add(t)
    db.commit()
    _tell(db, [m.id] if m else _hr_ids(db, emp.id), "Travel request to approve",
          f"{emp.name}: {t.from_place} → {t.to_place}, {t.start_date:%d %b}"
          + (f", advance {_money(t.currency, t.advance_amount)}" if t.advance_amount else "") + ".",
          f"/expenses/travel/{t.id}", emp.id)
    return t


def trip_manager_decide(db: Session, t: TravelRequest, user: Employee, approve: bool, note: str | None) -> TravelRequest:
    if t.status != "submitted":
        raise HTTPException(409, f"This trip is {t.status.replace('_', ' ')}")
    if not can_manager_decide(db, user, t.employee_id):
        raise HTTPException(403, "Only their manager decides this step")
    t.manager_by, t.manager_at = user.id, datetime.utcnow()
    if approve:
        t.manager_note = (note or "").strip()[:500] or None
        t.status = "pending_hr"
        db.commit()
        _tell(db, _hr_ids(db, t.employee_id), "Travel request for HR / Finance",
              f"{t.employee.name}: {t.to_place}, {t.start_date:%d %b}, approved by {user.name}.", f"/expenses/travel/{t.id}", user.id)
    else:
        t.manager_note, t.status = _needs_note(note), "rejected"
        db.commit()
        _tell(db, [t.employee_id], "Travel request not approved", f"{t.to_place}: {t.manager_note}", f"/expenses/travel/{t.id}", user.id)
    return t


def trip_hr_decide(db: Session, t: TravelRequest, user: Employee, approve: bool, note: str | None,
                   advance: float | None = None) -> TravelRequest:
    if t.status != "pending_hr":
        raise HTTPException(409, f"This trip is {t.status.replace('_', ' ')}"
                                 + (": the manager approves it first" if t.status == "submitted" else ""))
    if user.role != "admin":
        raise HTTPException(403, "HR or Finance decides this step")
    if user.id == t.employee_id:
        raise HTTPException(403, "Another HR person approves your own trip")
    t.hr_by, t.hr_at = user.id, datetime.utcnow()
    if not approve:
        t.hr_note, t.status = _needs_note(note), "rejected"
        db.commit()
        _tell(db, [t.employee_id], "Travel request not approved", f"{t.to_place}: {t.hr_note}", f"/expenses/travel/{t.id}", user.id)
        return t
    if advance is not None:
        a = _num(advance, "advance", 0, t.advance_amount, allow_none=False)
        t.advance_amount = round(a, 2)
    t.hr_note, t.status = (note or "").strip()[:500] or None, "approved"
    db.commit()
    _tell(db, [t.employee_id], "Travel request approved",
          f"{t.from_place} → {t.to_place}, {t.start_date:%d %b}"
          + (f". Advance {_money(t.currency, t.advance_amount)}: Finance will pay it." if t.advance_amount else "."),
          f"/expenses/travel/{t.id}", user.id)
    return t


def _trip_in_batch(db: Session, t: TravelRequest) -> bool:
    """The trip's advance is in a live payment batch (being paid there)."""
    from app.models.payout import PayoutLine
    from app.services.payouts import live_lines
    return live_lines(db, PayoutLine.trip_id, [t.id]).first() is not None


def pay_advance(db: Session, t: TravelRequest, user: Employee, amount: float) -> TravelRequest:
    if t.status != "approved":
        raise HTTPException(409, "Only an approved trip's advance can be paid")
    if t.advance_paid > 0:
        raise HTTPException(409, "The advance is already paid")
    if user.id == t.employee_id:
        raise HTTPException(403, "Another HR person records your own travel advance")
    if _trip_in_batch(db, t):
        raise HTTPException(409, "This advance is in a payment batch: it is paid there")
    a = _num(amount, "amount", 0.01, t.advance_amount or 0, allow_none=False)
    t.advance_paid, t.advance_paid_at, t.advance_paid_by = round(a, 2), datetime.utcnow(), user.id
    # claims of this trip approved before the advance was paid are set against it now? No: they are
    # paid (or in payroll) already; the advance is then settled by later claims, returned, or recovered.
    db.commit()
    _tell(db, [t.employee_id], "Travel advance paid", f"{_money(t.currency, t.advance_paid)} for {t.to_place}. "
          f"Claim the trip's expenses within {ADVANCE_DAYS} days of coming back; what is not covered is taken "
          "from your salary.", f"/expenses/travel/{t.id}", user.id)
    return t


def advance_returned(db: Session, t: TravelRequest, user: Employee, amount: float) -> TravelRequest:
    """Finance got cash back from the person."""
    left = round(t.advance_paid - t.advance_settled, 2)
    if t.advance_paid <= 0 or left <= 0 or t.recovery_loan_id:
        raise HTTPException(409, "Nothing of the advance is open")
    a = round(_num(amount, "amount", 0.01, left, allow_none=False), 2)
    t.advance_returned = round(t.advance_returned + a, 2)
    t.advance_settled = round(t.advance_settled + a, 2)
    if t.advance_settled >= t.advance_paid - 0.004:
        t.status, t.closed_at = "closed", datetime.utcnow()
    db.commit()
    return t


def recover_advance(db: Session, t: TravelRequest, by: Employee | None = None, today: date | None = None) -> TravelRequest:
    """What the trip's claims did not cover becomes a salary deduction (one instalment, next payroll)."""
    from app.models.compliance import EmployeeLoan
    left = round(t.advance_paid - t.advance_settled, 2)
    if left <= 0 or t.recovery_loan_id:
        raise HTTPException(409, "Nothing of the advance is open")
    today = today or date.today()
    if by is not None and by.id == t.employee_id:
        raise HTTPException(403, "Another HR person recovers your own travel advance")
    if t.end_date and t.end_date >= today:
        raise HTTPException(409, f"The trip ends on {t.end_date:%d %b %Y}: recover what is open after it is over")
    loan = EmployeeLoan(employee_id=t.employee_id, kind="advance", amount=left, instalment=left,
                        start_year=today.year, start_month=today.month, status="active",
                        reason=f"Travel advance #{t.id} ({t.to_place}) not settled", created_by=by.id if by else None)
    db.add(loan)
    db.flush()
    t.recovery_loan_id, t.status, t.closed_at = loan.id, "closed", datetime.utcnow()
    db.commit()
    _tell(db, [t.employee_id], "Travel advance recovered from salary",
          f"{_money(t.currency, left)} of the advance for {t.to_place} was not covered by claims: it is taken "
          "from your next salary.", f"/expenses/travel/{t.id}", by.id if by else None)
    return t


def run_due(db: Session, today: date | None = None) -> int:
    """Daily: advances still open 30 days after the trip ended are recovered."""
    today = today or date.today()
    n = 0
    for t in db.query(TravelRequest).filter(TravelRequest.status == "approved", TravelRequest.advance_paid > 0,
                                            TravelRequest.recovery_loan_id.is_(None),
                                            TravelRequest.end_date < today - timedelta(days=ADVANCE_DAYS)).all():
        if t.advance_paid - t.advance_settled > 0.004:
            recover_advance(db, t, None, today)
            n += 1
    return n


def cancel_trip(db: Session, t: TravelRequest, user: Employee) -> TravelRequest:
    if user.id != t.employee_id and user.role != "admin":
        raise HTTPException(403, "Only the person who asked, or HR")
    if t.status not in ("submitted", "pending_hr", "approved") or t.advance_paid > 0:
        raise HTTPException(409, "This trip can't be cancelled" + (" (the advance is paid)" if t.advance_paid > 0 else ""))
    if _trip_in_batch(db, t):
        raise HTTPException(409, "This trip's advance is in a payment batch: cancel that batch first")
    if any(c.status not in ("cancelled", "rejected") for c in t.claims):
        raise HTTPException(409, "This trip has claims: cancel them first")
    t.status = "cancelled"
    db.commit()
    return t


# ─────────────────────────────────────────────────────────────── views

def _who(db: Session, i: int | None) -> dict | None:
    e = db.get(Employee, i) if i else None
    return {"id": e.id, "name": e.name} if e else None


def _iso(d) -> str | None:
    return (d.isoformat() + ("Z" if isinstance(d, datetime) else "")) if d else None


def _ocr_view(ln: ExpenseLine) -> dict | None:
    if not ln.ocr_status:
        return None
    f = ln.ocr_fields or {}
    return {"status": ln.ocr_status, "read": f.get("read"), "check": f.get("filled") or [], "note": f.get("note"),
            "text": ln.ocr_text}


def line_view(ln: ExpenseLine, checks: list | None = None) -> dict:
    return {"ocr": _ocr_view(ln), "bill_checks": checks or [],
            "id": ln.id, "date": ln.date.isoformat(), "category": ln.category, "category_label": LABELS.get(ln.category),
            "description": ln.description, "merchant": ln.merchant, "amount": ln.amount, "currency": ln.currency,
            "rate": ln.rate, "base_amount": ln.base_amount, "km": ln.km, "vehicle": ln.vehicle, "days": ln.days,
            "approved_amount": ln.approved_amount, "hr_note": ln.hr_note,
            "receipt": ({"name": ln.receipt_name, "type": ln.receipt_type, "size": ln.receipt_size,
                         "url": f"/api/expenses/lines/{ln.id}/receipt"} if ln.receipt_stored else None)}


def claim_view(db: Session, c: ExpenseClaim, viewer: Employee, full: bool = True) -> dict:
    e = c.employee
    out = {"id": c.id, "title": c.title, "status": c.status, "currency": c.currency, "total": c.total,
           "approved_total": c.approved_total, "advance_offset": c.advance_offset, "payable": c.payable,
           "employee": {"id": e.id, "name": e.name, "employee_code": e.employee_code, "department": e.department,
                        "designation": e.designation} if e else None,
           "trip": ({"id": c.trip.id, "to_place": c.trip.to_place, "start_date": c.trip.start_date.isoformat()}
                    if c.trip else None),
           "lines_count": len(c.lines), "submitted_at": _iso(c.submitted_at), "created_at": _iso(c.created_at),
           "payroll_month": f"{c.payroll_year}-{c.payroll_month:02d}" if c.payroll_year else None,
           "paid_at": _iso(c.paid_at), "pay_now": bool(c.pay_now), "pay_now_asked": bool(c.pay_now_asked),
           "paid_via": c.paid_via or ("payroll" if c.status == "paid" and c.payroll_year else None),
           "payment_ref": c.payment_ref}
    flags = check(db, c) if c.status == "draft" else (c.flags or [])
    out["flags_count"] = len(flags)
    if not full:
        return out
    from app.services import approval_routes, bill_ocr
    badges = bill_ocr.checks(db, list(c.lines))
    route = approval_routes.brief(db, "expense", c.id, viewer) if c.status != "draft" else None    # §78 A
    routed = route is not None and route["status"] == "open"
    out.update(lines=[line_view(ln, badges.get(ln.id)) for ln in c.lines], flags=flags,
               manager=_who(db, c.manager_id), manager_by=_who(db, c.manager_by), manager_at=_iso(c.manager_at),
               manager_note=c.manager_note, hr_by=_who(db, c.hr_by), hr_at=_iso(c.hr_at), hr_note=c.hr_note,
               route=route,
               can={"edit": c.status == "draft" and viewer.id == c.employee_id,
                    "submit": c.status == "draft" and viewer.id == c.employee_id,
                    "reopen": c.status == "rejected" and viewer.id == c.employee_id,
                    "cancel": c.status in (*OPEN_CLAIM, "rejected") and (viewer.id == c.employee_id or viewer.role == "admin"),
                    "manager_decide": c.status == "submitted" and (route["can_decide"] if routed
                                                                   else can_manager_decide(db, viewer, c.employee_id)),
                    "hr_decide": c.status == "pending_hr" and (route["can_decide"] if routed else
                                                               viewer.role == "admin" and viewer.id != c.employee_id)})
    if c.status == "draft":
        out["policy"] = _policy_brief(policy_for(db, e))
    return out


def _policy_brief(p: dict) -> dict:
    return {"currency": p["currency"], "receipt_above": p["receipt_above"], "max_age_days": p["max_age_days"],
            "km_rates": p["km_rates"],
            "categories": {k: {"enabled": v.get("enabled", True), "limit_per_day": v.get("limit_per_day"),
                               "limit_per_claim": v.get("limit_per_claim"), "mode": v.get("mode", "warn")}
                           for k, v in p["categories"].items()}}


def trip_view(db: Session, t: TravelRequest, viewer: Employee, full: bool = True) -> dict:
    e = t.employee
    out = {"id": t.id, "status": t.status, "from_place": t.from_place, "to_place": t.to_place,
           "start_date": t.start_date.isoformat(), "end_date": t.end_date.isoformat(), "purpose": t.purpose,
           "mode": t.mode, "estimated_cost": t.estimated_cost, "advance_amount": t.advance_amount, "currency": t.currency,
           "advance_paid": t.advance_paid, "advance_settled": t.advance_settled, "advance_returned": t.advance_returned,
           "advance_open": round(max(0.0, t.advance_paid - t.advance_settled), 2) if not t.recovery_loan_id else 0.0,
           "recovered_in_payroll": round(t.advance_paid - t.advance_settled, 2) if t.recovery_loan_id else 0.0,
           "recover_after": (t.end_date + timedelta(days=ADVANCE_DAYS)).isoformat(),
           "employee": {"id": e.id, "name": e.name, "employee_code": e.employee_code, "department": e.department} if e else None,
           "created_at": _iso(t.created_at)}
    if not full:
        return out
    out.update(manager=_who(db, t.manager_id), manager_by=_who(db, t.manager_by), manager_at=_iso(t.manager_at),
               manager_note=t.manager_note, hr_by=_who(db, t.hr_by), hr_at=_iso(t.hr_at), hr_note=t.hr_note,
               advance_paid_at=_iso(t.advance_paid_at), advance_paid_by=_who(db, t.advance_paid_by),
               advance_payment_ref=t.advance_payment_ref,                       # 28 N: paid through a batch
               claims=[{"id": c.id, "title": c.title, "status": c.status, "total": c.total,
                        "approved_total": c.approved_total, "advance_offset": c.advance_offset} for c in t.claims],
               can={"cancel": t.status in ("submitted", "pending_hr", "approved") and not t.advance_paid
                    and (viewer.id == t.employee_id or viewer.role == "admin"),
                    "manager_decide": t.status == "submitted" and can_manager_decide(db, viewer, t.employee_id),
                    "hr_decide": t.status == "pending_hr" and viewer.role == "admin" and viewer.id != t.employee_id,
                    "pay_advance": viewer.role == "admin" and t.status == "approved" and t.advance_amount > 0
                    and not t.advance_paid,
                    "settle": viewer.role == "admin" and t.advance_paid > 0 and not t.recovery_loan_id
                    and t.advance_paid - t.advance_settled > 0.004,
                    "claim": viewer.id == t.employee_id and t.status in ("approved", "closed")})
    return out


# ─────────────────────────────────────────────────────────────── reports

def report(db: Session, start: date, end: date, by: str) -> dict:
    """Approved and paid claims with expenses dated in [start, end], by category / department / person."""
    rows = (db.query(ExpenseLine).join(ExpenseClaim)
            .filter(ExpenseClaim.status.in_(("approved", "paid")), ExpenseLine.date >= start, ExpenseLine.date <= end).all())
    groups: dict[tuple, dict] = {}
    for ln in rows:
        c = ln.claim
        e = c.employee
        if by == "category":
            key, label = ln.category, LABELS.get(ln.category, ln.category)
        elif by == "department":
            key = label = (e.department if e and e.department else "Unassigned")
        else:
            key, label = (e.id if e else 0), (e.name if e else "?")
        g = groups.setdefault((c.currency, key), {"key": key, "label": label, "currency": c.currency,
                                                  "claims": set(), "lines": 0, "total": 0.0})
        g["claims"].add(c.id)
        g["lines"] += 1
        g["total"] += ln.base_amount if ln.approved_amount is None else ln.approved_amount
    out = sorted(({**g, "claims": len(g["claims"]), "total": round(g["total"], 2)} for g in groups.values()),
                 key=lambda g: (g["currency"], -g["total"]))
    totals: dict[str, float] = {}
    for g in out:
        totals[g["currency"]] = round(totals.get(g["currency"], 0.0) + g["total"], 2)
    return {"by": by, "start": start.isoformat(), "end": end.isoformat(), "rows": out, "totals": totals}


# ─────────────────────────────────────────────────────────────── inbox and reminders

def _waiting_for(db: Session, user: Employee, hr: bool, model):
    """Stage 4: the claims / trips this person may decide, in SQL (before the limit; a manager missed theirs
    when more than 300 were waiting company-wide): submitted by their (or their delegators') reports, and
    for HR everything at the HR step. inbox_items still checks each one as before."""
    from sqlalchemy import or_, select
    conds = []
    if user.role in ("manager", "admin"):
        from app.services.workflow import delegators_for
        bosses = [user.id, *delegators_for(db, user)]
        reports = select(Employee.id).where(Employee.reporting_manager_id.in_(bosses))
        conds.append((model.status == "submitted") & model.employee_id.in_(reports))
    if hr:
        conds.append(model.status == "pending_hr")
    if not conds:
        return model.id.is_(None)            # nothing (ids are never null)
    return (model.employee_id != user.id) & or_(*conds)


def inbox_items(db: Session, user: Employee, hr: bool) -> list[dict]:
    from app.services.inbox import _day, _emp, _iso as iso, _overdue
    out = []
    deleg: list = []

    def can_decide(emp: Employee | None) -> bool:
        """can_manager_decide without two queries a claim (the person is loaded with the claim)."""
        if user.role not in ("manager", "admin") or emp is None or emp.id == user.id:
            return False
        if emp.reporting_manager_id == user.id:
            return True
        if not deleg:
            from app.services.workflow import delegators_for
            deleg.append(set(delegators_for(db, user)))
        return emp.reporting_manager_id is not None and emp.reporting_manager_id in deleg[0]

    from app.services.approval_routes import unrouted
    for c in (db.query(ExpenseClaim).options(joinedload(ExpenseClaim.employee))
              .filter(_waiting_for(db, user, hr, ExpenseClaim))
              .filter(unrouted("expense", ExpenseClaim.id))          # §78 A: routed claims come from their route
              .order_by(ExpenseClaim.submitted_at).limit(300)):
        if c.employee_id == user.id:
            continue
        mgr_step = c.status == "submitted" and can_decide(c.employee)
        hr_step = c.status == "pending_hr" and hr
        if not (mgr_step or hr_step):
            continue
        since = c.manager_at if c.status == "pending_hr" and c.manager_at else c.submitted_at
        base = f"/api/expenses/claims/{c.id}/{'manager' if mgr_step else 'hr'}"
        n = len(c.flags or [])
        out.append({"kind": "expense", "id": c.id, "title": f"Expense claim: {c.employee.name}",
                    "subtitle": " · ".join(x for x in (c.title, _money(c.currency, c.total),
                                                       f"{n} flag{'s' if n != 1 else ''}" if n else "",
                                                       "approved by the manager" if hr_step and c.manager_by else "") if x),
                    "employee": _emp(c.employee), "created_at": iso(since), "overdue": _overdue(since),
                    "link": f"/expenses/claims/{c.id}",
                    "actions": [{"action": "approve", "method": "POST", "path": f"{base}/approve", "needs_note": False},
                                {"action": "reject", "method": "POST", "path": f"{base}/reject", "needs_note": True,
                                 "note_required": True, "label": "Send back"}]})
    for t in (db.query(TravelRequest).options(joinedload(TravelRequest.employee))
              .filter(_waiting_for(db, user, hr, TravelRequest))
              .order_by(TravelRequest.submitted_at).limit(300)):
        if t.employee_id == user.id:
            continue
        mgr_step = t.status == "submitted" and can_decide(t.employee)
        hr_step = t.status == "pending_hr" and hr
        if not (mgr_step or hr_step):
            continue
        since = t.manager_at if t.status == "pending_hr" and t.manager_at else t.submitted_at
        base = f"/api/expenses/travel/{t.id}/{'manager' if mgr_step else 'hr'}"
        out.append({"kind": "travel", "id": t.id, "title": f"Travel: {t.employee.name}",
                    "subtitle": " · ".join(x for x in (f"{t.from_place} → {t.to_place}", _day(t.start_date),
                                                       f"advance {_money(t.currency, t.advance_amount)}" if t.advance_amount else "")
                                           if x),
                    "employee": _emp(t.employee), "created_at": iso(since), "overdue": _overdue(since),
                    "link": f"/expenses/travel/{t.id}",
                    "actions": [{"action": "approve", "method": "POST", "path": f"{base}/approve", "needs_note": False},
                                {"action": "reject", "method": "POST", "path": f"{base}/reject", "needs_note": True,
                                 "note_required": True, "label": "Send back"}]})
    return out


def pending_for_sla(db: Session):
    """(kind, id, employee, since, label, needs_hr, link) for the approval reminders (Phase 10 C)."""
    for c in db.query(ExpenseClaim).filter(ExpenseClaim.status.in_(("submitted", "pending_hr"))):
        hr = c.status == "pending_hr"
        yield ("expense_hr" if hr else "expense", c.id, c.employee, (c.manager_at if hr and c.manager_at else c.submitted_at),
               f"expense claim \"{c.title}\"", hr, f"/expenses/claims/{c.id}")
    for t in db.query(TravelRequest).filter(TravelRequest.status.in_(("submitted", "pending_hr"))):
        hr = t.status == "pending_hr"
        yield ("travel_hr" if hr else "travel", t.id, t.employee, (t.manager_at if hr and t.manager_at else t.submitted_at),
               f"trip to {t.to_place}", hr, f"/expenses/travel/{t.id}")
