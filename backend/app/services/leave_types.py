"""
38 A: leave types, the six built-ins and HR's own, from the leave_types table.

  kind          yearly (a balance a year) / per_event (up to `days` a time, no balance) / none (no balance);
                comp_off, short, wfh: the built-ins' own flows
  day_basis     working (weekly offs skipped; holidays as `holidays` says) / calendar (every day counts)
  pay           full / half / unpaid; pay_tiers [{days, share}] come first, counted per request
  over_balance  refuse / lop: days over the balance (yearly) or the per-time limit (per_event)
  38 C          holidays charged / skipped (working days); eligibility: gender (a warning), service, times in
                service, days worked in 12 months; an event date (delivery, death ...); a shorter entitlement

A built-in with no row (a fresh test database) works from BUILTINS, exactly as before 38.
"""
import re
from dataclasses import dataclass, field, replace
from datetime import datetime

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models.leave import (DAY_BASES, EVENTS, GENDERS, HOLIDAY_RULES, HR_KINDS, OVER_BALANCE, PAY_RULES,
                              LeaveBalance, LeaveRequest, LeaveType)

CODE_RE = re.compile(r"^[a-z][a-z0-9_]{1,19}$")
MUSTER_RE = re.compile(r"^[A-Za-z0-9()/.\-½]{1,8}$")
NAME_LANGS = ("en", "hi", "ar", "mr", "ta", "te", "kn", "bn", "ml", "ur")
# a code whose day status ("<code>_leave") or filter name would clash
RESERVED = {"paid", "unpaid", "lop", "on", "leave", "half", "holiday", "weekend", "present", "absent", "late",
            "pending", "types", "approve", "reject", "cancel", "withdraw", "balance", "history", "request", "extras"}
HIDDEN = "Leave"


@dataclass(frozen=True)
class LType:
    code: str
    kind: str
    names: dict = field(default_factory=dict)
    days: float | None = None
    day_basis: str = "working"
    pay: str = "full"
    pay_tiers: tuple = ()                 # ((days, share), ...)
    over_balance: str = "lop"
    half_day_allowed: bool = True
    carry_cap: float | None = None
    encashable: bool = False
    needs_hr: bool = False
    muster_code: str | None = None
    hide_from_team: bool = False
    builtin: bool = False
    active: bool = True
    sort: int = 100
    entity_id: int | None = None
    id: int | None = None
    updated_at: datetime | None = None
    holidays: str = "charged"
    gender: str | None = None
    min_service_days: int | None = None
    times_per_service: int | None = None
    worked_days_12m: int | None = None
    event: str | None = None
    reduced_days: float | None = None
    preset: str | None = None

    @property
    def yearly(self) -> bool:
        return self.kind == "yearly"

    @property
    def calendar(self) -> bool:
        return self.day_basis == "calendar"

    @property
    def skips_holidays(self) -> bool:
        return self.day_basis == "working" and self.holidays == "skipped"

    @property
    def pays_less(self) -> bool:
        """Unpaid or half pay, by rule or by a step."""
        return PAY_RULES.get(self.pay, 1.0) < 1 or any(s < 1 for _, s in self.pay_tiers)

    def name(self, lang: str = "en") -> str:
        n = self.names or {}
        return (n.get(lang) or n.get("en") or BUILTIN_NAMES.get(self.code)
                or self.code.replace("_", " ").title()).strip()

    def share_at(self, i: int) -> float:
        """The pay share of the request's i-th day (0-based): the tiers first, then the pay rule."""
        upto = 0.0
        for days, share in self.pay_tiers:
            upto += days
            if i < upto:
                return float(share)
        return PAY_RULES.get(self.pay, 1.0)


def _b(code: str, kind: str, sort: int, **kw) -> LType:
    return LType(code=code, kind=kind, builtin=True, sort=sort, **kw)


BUILTIN_NAMES = {"casual": "Casual Leave", "sick": "Sick Leave", "earned": "Paid Leave", "comp_off": "Comp-off",
                 "short": "Short Leave", "wfh": "Work from Home", "unpaid": "Unpaid Leave (LOP)"}
BUILTINS: dict[str, LType] = {
    "casual":   _b("casual", "yearly", 10, days=12.0, muster_code="CL", holidays="skipped"),
    "sick":     _b("sick", "yearly", 20, days=6.0, muster_code="SL", holidays="skipped"),
    "earned":   _b("earned", "yearly", 30, days=15.0, encashable=True, muster_code="EL", holidays="skipped"),
    "comp_off": _b("comp_off", "comp_off", 40, over_balance="refuse", muster_code="CO", holidays="skipped"),
    "short":    _b("short", "short", 50, half_day_allowed=False, over_balance="refuse"),
    "wfh":      _b("wfh", "wfh", 60, muster_code="P(WFH)"),
    # 45 D: leave without pay on request (offices with fixed salary), no balance
    "unpaid":   _b("unpaid", "none", 70, pay="unpaid", muster_code="LOP", holidays="skipped"),
}
# what HR may change on a built-in
BUILTIN_EDITABLE = {"names", "half_day_allowed", "needs_hr", "muster_code", "hide_from_team", "active", "sort",
                    "days", "carry_cap", "encashable", "holidays"}
YEARLY_ONLY = {"days", "carry_cap", "encashable"}


def _from_row(r: LeaveType) -> LType:
    base = BUILTINS.get(r.code)
    tiers = tuple((float(t.get("days") or 0), float(t.get("share") or 0)) for t in (r.pay_tiers or [])
                  if isinstance(t, dict))
    return LType(code=r.code, kind=base.kind if base else r.kind, names=dict(r.names or {}),
                 days=r.days if r.days is not None else (base.days if base else None),
                 day_basis=base.day_basis if base else (r.day_basis or "working"),
                 pay=base.pay if base else (r.pay or "full"), pay_tiers=() if base else tiers,
                 over_balance=base.over_balance if base else (r.over_balance or "lop"),
                 half_day_allowed=bool(r.half_day_allowed), carry_cap=r.carry_cap, encashable=bool(r.encashable),
                 needs_hr=bool(r.needs_hr), muster_code=r.muster_code, hide_from_team=bool(r.hide_from_team),
                 builtin=base is not None, active=bool(r.active), sort=r.sort if r.sort is not None else 100,
                 entity_id=None if base else r.entity_id, id=r.id, updated_at=r.updated_at,
                 holidays=((r.holidays or base.holidays) if base.yearly else base.holidays) if base
                 else (r.holidays or "charged"),
                 **({} if base else {"gender": r.gender,
                                     "min_service_days": r.min_service_days, "times_per_service": r.times_per_service,
                                     "worked_days_12m": r.worked_days_12m, "event": r.event,
                                     "reduced_days": r.reduced_days, "preset": r.preset}))


def catalog(db: Session | None = None) -> dict[str, LType]:
    """Every type (switched-off ones too), by code, in the list's order."""
    out = dict(BUILTINS)
    if db is not None:
        for r in db.query(LeaveType).all():
            out[r.code] = _from_row(r)
    return dict(sorted(out.items(), key=lambda kv: (kv[1].sort, kv[0])))


def get(db: Session | None, code: str | None, cat: dict | None = None) -> LType | None:
    return (cat if cat is not None else catalog(db)).get(code or "")


def kind_of(db: Session | None, code: str | None) -> str | None:
    lt = get(db, code)
    return lt.kind if lt else None


def yearly_codes(db: Session | None = None, active_only: bool = False) -> list[str]:
    return [c for c, t in catalog(db).items() if t.yearly and (t.active or not active_only)]


def days_of(db: Session | None, code: str) -> float:
    lt = get(db, code)
    return float(lt.days or 0) if lt else 0.0


def label(db: Session | None, code: str | None, lang: str = "en", cat: dict | None = None) -> str:
    """The type's name in a language (English when it has none there)."""
    lt = get(db, code, cat)
    return lt.name(lang) if lt else (code or "").replace("_", " ")


def short_label(db: Session | None, code: str | None, lang: str = "en", cat: dict | None = None) -> str:
    """For "your {kind} leave": the name without a last word "leave"."""
    s = label(db, code, lang, cat)
    return re.sub(r"\s+leave$", "", s, flags=re.I) or s


def entity_id_of(db: Session, emp) -> int | None:
    from app.services import org_scope
    ent = org_scope.entity_of(db, emp) if emp is not None else None
    return ent.id if ent is not None else None


def available(db: Session, emp, cat: dict | None = None) -> list[LType]:
    """The switched-on types this person can ask for (every entity's, and their entity's own)."""
    cat = cat if cat is not None else catalog(db)
    eid = entity_id_of(db, emp) if any(t.entity_id for t in cat.values()) else None
    return [t for t in cat.values() if t.active and (t.entity_id is None or t.entity_id == eid)]


def _field(name: str, msg: str, status: int = 422) -> HTTPException:
    return HTTPException(status, [{"loc": ["body", name], "msg": msg, "type": "value_error"}])


def for_request(db: Session, emp, code: str) -> LType:
    """The type of a new request, or 422: unknown, switched off, or another company's."""
    cat = catalog(db)
    lt = cat.get(code or "")
    if lt is None:
        raise _field("leave_type", f"Unknown leave type '{code}': pick one from the list")
    if not lt.active:
        raise _field("leave_type", f"{lt.name()} is switched off: pick another leave type")
    if lt.entity_id is not None and lt.entity_id != entity_id_of(db, emp):
        raise _field("leave_type", f"{lt.name()} is not a leave type of {emp.name}'s company")
    return lt


def carry_caps(db: Session | None, setting: dict[str, float]) -> dict[str, float]:
    """Each yearly type's carry-forward cap (switched-off ones too): its own, else (built-ins) the setting, else 0."""
    out = {}
    for code, lt in catalog(db).items():
        if not lt.yearly:
            continue
        out[code] = max(0.0, float(lt.carry_cap)) if lt.carry_cap is not None else setting.get(code, 0.0)
    return out


def sees_type(db: Session, viewer, employee_id: int) -> bool:
    """HR, the person and their approvers see a hidden type; anyone else sees "Leave"."""
    if viewer is None or getattr(viewer, "id", None) == employee_id or getattr(viewer, "role", None) == "admin":
        return True
    from app.core.dependencies import is_manager_of
    return is_manager_of(viewer, employee_id, db)


def label_for(db: Session, code: str, viewer, employee_id: int, lang: str = "en", cat: dict | None = None) -> str:
    lt = get(db, code, cat)
    if lt is not None and lt.hide_from_team and not sees_type(db, viewer, employee_id):
        return HIDDEN
    return label(db, code, lang, cat)


def has_requests(db: Session, code: str) -> bool:
    return (db.query(LeaveRequest.id).execution_options(skip_scope=True).filter(LeaveRequest.leave_type == code)
            .first() is not None)


def _drawn():
    from sqlalchemy import or_
    return or_(LeaveBalance.used_days > 0, LeaveBalance.lop_days > 0, LeaveBalance.carried_days > 0)


def used(db: Session, code: str) -> bool:
    """A request, or a balance drawn on or carried (not one merely made), keeps this code: it can't change any more."""
    return has_requests(db, code) or (
        db.query(LeaveBalance.id).execution_options(skip_scope=True)
        .filter(LeaveBalance.leave_type == code, _drawn()).first() is not None)


LOCKED_RULES = ("day_basis", "pay", "pay_tiers", "entity_id")
LOCK_MSG = "Leave was taken with this type: switch it off and add a new type for new rules"
PAY_FIELDS = ("pay", "pay_tiers", "over_balance", "encashable")
# the muster's own codes (a type's code must not read as present, absent, holiday ...)
SYSTEM_MUSTER = {"P", "A", "H", "WO", "LOP", "HD", "LV"}


# ─────────────────────────────────────────────────────────────── HR: list, add, edit, switch off

def view(lt: LType, entities: dict | None = None, in_use: bool | None = None) -> dict:
    return {"id": lt.id, "code": lt.code, "name": lt.name(), "names": dict(lt.names or {}), "kind": lt.kind,
            "days": lt.days, "day_basis": lt.day_basis, "pay": lt.pay,
            "pay_tiers": [{"days": d, "share": s} for d, s in lt.pay_tiers], "over_balance": lt.over_balance,
            "half_day_allowed": lt.half_day_allowed, "carry_cap": lt.carry_cap, "encashable": lt.encashable,
            "needs_hr": lt.needs_hr, "muster_code": lt.muster_code, "hide_from_team": lt.hide_from_team,
            "builtin": lt.builtin, "active": lt.active, "sort": lt.sort, "entity_id": lt.entity_id,
            "entity_name": (entities or {}).get(lt.entity_id) if lt.entity_id else None,
            "has_balance": lt.yearly, "used": in_use, "version": version(lt),
            "holidays": lt.holidays, "gender": lt.gender, "min_service_days": lt.min_service_days,
            "times_per_service": lt.times_per_service, "worked_days_12m": lt.worked_days_12m, "event": lt.event,
            "reduced_days": lt.reduced_days, "preset": lt.preset, "advisor": bool(lt.preset)}


def version(lt: LType | None) -> str:
    """The If-Match token of a type: its last change (a built-in never changed: "0")."""
    return lt.updated_at.strftime("%Y%m%d%H%M%S%f") if lt is not None and lt.updated_at else "0"


def may_change(db: Session, lt: LType) -> bool:
    from app.services import org_scope
    scope = org_scope.current(db)
    return scope is None or (lt.entity_id is not None and lt.entity_id in scope.entity_ids)


def hr_list(db: Session, user=None) -> dict:
    """Every type HR here may see (all-company ones and their entities'), switched off too."""
    from sqlalchemy import func
    from app.core.permissions import hr_area_allowed
    from app.models.org import LegalEntity
    from app.services import org_scope
    seen = org_scope.visible_entity_ids(db)
    rows = (db.query(LegalEntity).execution_options(skip_scope=True)
            .filter(LegalEntity.is_active == True).order_by(LegalEntity.name).all())  # noqa: E712
    ents = {e.id: e.name for e in rows}
    countries = {e.id: e.country for e in rows}
    asked = {c for (c,) in db.query(LeaveRequest.leave_type).execution_options(skip_scope=True).distinct()}
    used_codes = asked | {c for (c,) in db.query(LeaveBalance.leave_type).execution_options(skip_scope=True)
                          .filter(_drawn()).distinct()}
    from app.services import location_service
    year = location_service.utc_now().year
    pending = dict(db.query(LeaveRequest.leave_type, func.count(LeaveRequest.id))
                   .filter(LeaveRequest.status.in_(("pending", "pending_hr"))).group_by(LeaveRequest.leave_type))
    approved = dict(db.query(LeaveRequest.leave_type, func.count(LeaveRequest.id))
                    .filter(LeaveRequest.status == "approved", LeaveRequest.end_date >= datetime(year, 1, 1).date(),
                            LeaveRequest.start_date <= datetime(year, 12, 31).date())
                    .group_by(LeaveRequest.leave_type))
    types = []
    for t in catalog(db).values():
        if seen is not None and t.entity_id is not None and t.entity_id not in seen:
            continue
        v = view(t, ents, t.code in used_codes)
        v.update(locked_rules=[] if t.builtin or t.code not in asked else list(LOCKED_RULES),
                 can_change=may_change(db, t), pending=pending.get(t.code, 0),
                 approved_this_year=approved.get(t.code, 0))
        types.append(v)
    return {"types": types, "entities": [{"id": i, "name": n, "country": countries.get(i)} for i, n in ents.items()
                                         if seen is None or i in seen],
            "all_companies": seen is None, "kinds": list(HR_KINDS), "pay": list(PAY_RULES),
            "day_bases": list(DAY_BASES), "over_balance": list(OVER_BALANCE),
            "can_change_pay": user is None or hr_area_allowed(user, "pay")}


def _num(v, name: str, lo: float, hi: float, errs: list, required: bool = False, half: bool = False) -> float | None:
    if v is None or v == "":
        if required:
            errs.append((name, "Required"))
        return None
    try:
        n = float(v)
    except (TypeError, ValueError):
        errs.append((name, "Enter a number"))
        return None
    if not lo <= n <= hi:
        errs.append((name, f"Between {lo:g} and {hi:g}"))
        return None
    if half and n * 2 != int(n * 2):
        errs.append((name, "Whole or half days (e.g. 1.5)"))
        return None
    return n


def _tiers(v) -> list[tuple[float, float]]:
    return [(float(t["days"]), float(t["share"])) if isinstance(t, dict) else (float(t[0]), float(t[1]))
            for t in (v or [])]


def _norm_name(s: str) -> str:
    return " ".join(str(s or "").lower().split())


def _clean(db: Session, data: dict, row: LeaveType | None, base: LType | None) -> dict:
    """The checked values to store, or 422 with every field's problem."""
    errs: list[tuple[str, str]] = []
    out: dict = {}
    builtin = base is not None and base.builtin
    if builtin:
        was = view(base)
        locked = sorted(k for k in data if k not in BUILTIN_EDITABLE and k != "code" and data[k] != was.get(k))
        if locked:
            errs.append((locked[0], "Fixed for a built-in leave type"))
        if not base.yearly:
            for k in YEARLY_ONLY & set(data):
                if data[k] not in (None, False, ""):
                    errs.append((k, "Only a leave type with a yearly balance has this"))
            if "holidays" in data and data["holidays"] != was.get("holidays"):
                errs.append(("holidays", "Fixed for a built-in leave type"))
    is_new = row is None and not builtin
    kind = (base.kind if builtin else data.get("kind", row.kind if row is not None else None))

    if is_new or ("code" in data and not builtin):
        code = str(data.get("code") or "").strip().lower()
        if not CODE_RE.fullmatch(code):
            errs.append(("code", "2 to 20 small letters, digits or _, starting with a letter (e.g. marriage)"))
        elif code in BUILTINS or code in RESERVED:
            errs.append(("code", f"'{code}' is taken by the system: choose another"))
        elif (row is None or row.code != code) and db.query(LeaveType.id).filter(LeaveType.code == code).first():
            errs.append(("code", f"A leave type with code '{code}' already exists"))
        elif row is not None and row.code != code and used(db, row.code):
            errs.append(("code", "Leave has been taken with this code: it can't change any more"))
        else:
            out["code"] = code
    elif builtin and "code" in data and data["code"] != base.code:
        errs.append(("code", "Fixed for a built-in leave type"))

    if "names" in data or is_new:
        names = data.get("names") or {}
        if not isinstance(names, dict):
            errs.append(("names.en", "Give the name"))
            names = {}
        clean = {}
        for lang, v in names.items():
            if lang not in NAME_LANGS:
                continue
            s = str(v or "").strip()
            if not s:
                continue
            if len(s) > 60:
                errs.append((f"names.{lang}", f"Keep it to 60 characters (now {len(s)})"))
            elif re.search(r"[<>]", s) or re.match(r"[=+\-@]", s):
                errs.append((f"names.{lang}", "Can't contain < or > or start with = + - @"))
            else:
                clean[lang] = s
        if not clean.get("en") and not builtin:
            errs.append(("names.en", "Give the name in English (e.g. Marriage Leave)"))
        out["names"] = clean

    if not builtin and ("kind" in data or is_new):
        if kind not in HR_KINDS:
            errs.append(("kind", "Choose yearly balance, per event or no balance"))
        elif row is not None and kind != row.kind and used(db, row.code):
            errs.append(("kind", "Leave has been taken with this type: its kind can't change any more"))
        else:
            out["kind"] = kind

    kind_changed = row is not None and "kind" in out and out["kind"] != row.kind
    if "days" in data or is_new or kind_changed:
        if kind in ("yearly", "per_event"):
            out["days"] = _num(data.get("days"), "days", 0.5, 366, errs, required=True, half=True)
        elif kind == "none":
            out["days"] = None
    for name, allowed in (("day_basis", DAY_BASES), ("pay", tuple(PAY_RULES)), ("over_balance", OVER_BALANCE)):
        if builtin or (name not in data and not is_new):
            continue
        v = data.get(name) or {"day_basis": "working", "pay": "full", "over_balance": "lop"}[name]
        if v not in allowed:
            errs.append((name, f"One of: {', '.join(allowed)}"))
        else:
            out[name] = v
    if not builtin and ("pay_tiers" in data or is_new):
        tiers = data.get("pay_tiers") or []
        clean_t = []
        if not isinstance(tiers, list) or len(tiers) > 5:
            errs.append(("pay_tiers", "Up to 5 steps"))
        else:
            for i, t in enumerate(tiers):
                t = t if isinstance(t, dict) else {}
                d = _num(t.get("days"), f"pay_tiers.{i}.days", 0.5, 366, errs, required=True, half=True)
                s = _num(t.get("share"), f"pay_tiers.{i}.share", 0, 1, errs, required=True)
                if d is not None and s is not None:
                    clean_t.append({"days": d, "share": s})
        out["pay_tiers"] = clean_t or None
    if "carry_cap" in data:
        out["carry_cap"] = _num(data.get("carry_cap"), "carry_cap", 0, 366, errs, half=True)
    for name in ("half_day_allowed", "encashable", "needs_hr", "hide_from_team", "active"):
        if name in data:
            out[name] = bool(data[name])
    if not builtin:
        _clean_rules(data, out, errs, is_new, kind, row)
    elif "holidays" in data:                              # 42: a built-in's holidays (sandwich rule when charged)
        if data["holidays"] not in HOLIDAY_RULES:
            errs.append(("holidays", "Charged or skipped"))
        else:
            out["holidays"] = data["holidays"]
    if "muster_code" in data:
        m = str(data.get("muster_code") or "").strip()
        mu = m.upper() or None
        cur = (row.muster_code if row is not None else base.muster_code if base is not None else None) or ""
        if m and not MUSTER_RE.fullmatch(m):
            errs.append(("muster_code", "Up to 8 letters or digits (e.g. ML)"))
        elif (mu and mu != cur.upper() and not (builtin and base.code == "wfh")
              and (mu in SYSTEM_MUSTER or mu.startswith("P"))):
            errs.append(("muster_code", "P, A, H, WO, LOP, HD, LV and codes starting with P are the muster's own: "
                                        "choose another (e.g. ML)"))
        else:
            out["muster_code"] = mu
    if "sort" in data:
        n = _num(data.get("sort"), "sort", 0, 999, errs)
        if n is not None:
            out["sort"] = int(n)
    if not builtin and ("entity_id" in data or is_new):
        from app.models.org import LegalEntity
        from app.services import org_scope
        eid = data.get("entity_id") or None
        if eid is not None:
            try:
                eid = int(eid)
            except (TypeError, ValueError):
                eid = -1
            if db.query(LegalEntity.id).execution_options(skip_scope=True).filter(LegalEntity.id == eid).first() is None:
                errs.append(("entity_id", "Pick a company from the list"))
                eid = None
        if org_scope.current(db) is not None:
            try:
                eid = org_scope.ensure_entity(db, eid)
            except HTTPException as e:
                errs.append(("entity_id", str(e.detail)))
        out["entity_id"] = eid
    if kind != "yearly" and not builtin:
        out["carry_cap"], out["encashable"] = None, False
    if row is not None and not builtin:
        rule_defaults = {"day_basis": "working", "pay": "full"}
        changed = [k for k in LOCKED_RULES if k in out and (
            _tiers(out[k]) != _tiers(row.pay_tiers) if k == "pay_tiers"
            else (out[k] or rule_defaults.get(k)) != (getattr(row, k) or rule_defaults.get(k)))]
        if changed and has_requests(db, row.code):
            errs += [(k, LOCK_MSG) for k in changed]
    _check_names(db, out, row, base, errs)
    if errs:
        raise HTTPException(422, [{"loc": ["body", *k.split(".")], "msg": m, "type": "value_error"} for k, m in errs])
    return out


def _int(v, name: str, lo: int, hi: int, errs: list) -> int | None:
    n = _num(v, name, lo, hi, errs)
    if n is not None and n != int(n):
        errs.append((name, "A whole number"))
        return None
    return int(n) if n is not None else None


def _clean_rules(data: dict, out: dict, errs: list, is_new: bool, kind: str | None, row: LeaveType | None) -> None:
    """38 C: holidays, eligibility and the event of HR's own types (blank: no rule)."""
    def given(k):
        return k in data or is_new
    if given("holidays"):
        v = data.get("holidays") or "charged"
        if v not in HOLIDAY_RULES:
            errs.append(("holidays", "Charged or skipped"))
        else:
            out["holidays"] = v
    if given("gender"):
        v = data.get("gender") or None
        if v is not None and v not in GENDERS:
            errs.append(("gender", "Women, men or anyone"))
        else:
            out["gender"] = v
    for name, lo, hi in (("min_service_days", 1, 3650), ("times_per_service", 1, 20), ("worked_days_12m", 1, 366)):
        if given(name):
            out[name] = _int(data.get(name), name, lo, hi, errs)
    if given("event"):
        v = data.get("event") or None
        if v is not None and v not in EVENTS:
            errs.append(("event", "Delivery, birth, adoption, death or marriage"))
        else:
            out["event"] = v
    if kind != "per_event":
        if data.get("reduced_days") not in (None, ""):
            errs.append(("reduced_days", "Only a per-event leave type has a shorter entitlement"))
        elif given("reduced_days") or "kind" in data:
            out["reduced_days"] = None
    elif given("reduced_days"):
        v = _num(data.get("reduced_days"), "reduced_days", 0.5, 366, errs, half=True)
        days = out["days"] if "days" in out else (row.days if row is not None else None)
        if v is not None and days is not None and v >= days:
            errs.append(("reduced_days", f"Fewer than the {days:g} days"))
        else:
            out["reduced_days"] = v


def _check_names(db: Session, out: dict, row: LeaveType | None, base: LType | None, errs: list) -> None:
    """No two switched-on types of one company (or the all-company ones) share a name, in any language.
    A switched-off type's name is free again (switch it off, add a new type for new rules)."""
    names = out.get("names")
    if "names" not in out and out.get("active") and row is not None and not row.active:   # switching back on
        names = {**({"en": base.name()} if base is not None else {}), **(row.names or {})}
    if not names or out.get("active") is False or ("active" not in out and row is not None and not row.active):
        return
    skip = {out.get("code"), row.code if row is not None else None, base.code if base is not None else None}
    eid = out["entity_id"] if "entity_id" in out else (row.entity_id if row is not None else None)
    cat = catalog(db)
    for lang, name in names.items():
        mine = _norm_name(name)
        for t in cat.values():
            if t.code in skip or not t.active:
                continue
            if t.entity_id is not None and eid is not None and t.entity_id != eid:
                continue
            theirs = {_norm_name((t.names or {}).get(lang))}
            if lang == "en":
                theirs.add(_norm_name(t.name("en")))
            if mine and mine in theirs:
                errs.append((f"names.{lang}", f"{t.name()} already has this name: choose another"))
                break


def _ensure_may_change(db: Session, lt: LType | None, row: LeaveType | None) -> None:
    """An HR Head limited to some companies changes only their companies' own types."""
    from app.services import org_scope
    scope = org_scope.current(db)
    if scope is None:
        return
    eid = row.entity_id if row is not None else (lt.entity_id if lt is not None else None)
    if eid is None or eid not in scope.entity_ids:
        raise HTTPException(403, "Only group HR changes the leave types of every company")


def _pay_changes(vals: dict, row: LeaveType | None, base: LType | None) -> list[str]:
    """The pay fields this save changes (a new type: against full pay, no steps, LOP, not encashable)."""
    start = row if row is not None else base
    def cur(k):
        v = getattr(start, k, None) if start is not None else None
        if k == "pay_tiers":
            return _tiers(v)
        return bool(v) if k == "encashable" else v or {"pay": "full", "over_balance": "lop"}[k]
    def new(k):
        return _tiers(vals[k]) if k == "pay_tiers" else bool(vals[k]) if k == "encashable" else vals[k]
    return [k for k in PAY_FIELDS if k in vals and new(k) != cur(k)]


def _this_year() -> int:
    from app.services import location_service
    return location_service.utc_now().year


def _resize_balances(db: Session, code: str, before: list) -> int:
    """A yearly type's days changed: this year's (and later) balances move by the change, never below used."""
    from app.services.leave_policy import entitled_days
    db.flush()
    n = 0
    for b, old in before:
        new = entitled_days(db, b.employee_id, code, b.year)
        if new != old:
            b.total_days = max(float(b.used_days or 0), float(b.total_days or 0) + new - old)
            n += 1
    return n


def save(db: Session, user, data: dict, code: str | None = None, request=None, if_match: str | None = None,
         info: dict | None = None, extra: dict | None = None) -> LType:
    """Add a type (code None) or change one; a built-in gets its row on its first change."""
    from app.core.dependencies import ensure_hr_area
    from app.core.errors import AppError
    from app.services.audit_service import log_action
    row = db.query(LeaveType).filter(LeaveType.code == code).first() if code else None
    base = BUILTINS.get(code) if code else None
    if code and row is None and base is None:
        raise HTTPException(404, "Leave type not found")
    if code:
        _ensure_may_change(db, base, row)
        now = _from_row(row) if row is not None else base
        if isinstance(if_match, str) and if_match.strip().strip('"') != version(now):
            raise AppError(412, f"{now.name()} was changed by someone else after you opened it. Reload and try again.",
                           code="edit_conflict")
    vals = _clean(db, data, row, base)
    if user is not None and _pay_changes(vals, row, base):
        ensure_hr_area(user, "pay", db, request)
    resize = []
    lt_now = _from_row(row) if row is not None else base
    if (lt_now is not None and lt_now.yearly and vals.get("days") is not None
            and float(vals["days"]) != float(lt_now.days or 0)):
        from app.services.leave_policy import entitled_days
        resize = [(b, entitled_days(db, b.employee_id, lt_now.code, b.year))
                  for b in db.query(LeaveBalance).execution_options(skip_scope=True)
                  .filter(LeaveBalance.leave_type == lt_now.code, LeaveBalance.year >= _this_year())]
    if row is None:
        start = base or LType(code=vals.get("code", ""), kind=vals.get("kind", "yearly"))
        row = LeaveType(code=start.code, names={}, kind=start.kind, days=start.days, day_basis=start.day_basis,
                        pay=start.pay, pay_tiers=None, over_balance=start.over_balance,
                        half_day_allowed=start.half_day_allowed, carry_cap=start.carry_cap,
                        encashable=start.encashable, needs_hr=start.needs_hr, muster_code=start.muster_code,
                        hide_from_team=start.hide_from_team, builtin=start.builtin, active=True, holidays=start.holidays,
                        sort=start.sort if base else 100, created_by=user.id if user else None)
        db.add(row)
    before = {k: getattr(row, k) for k in vals} if row.id else None
    if row.id and vals.get("code") and vals["code"] != row.code:      # its untouched balances follow the code
        db.query(LeaveBalance).execution_options(skip_scope=True).filter(LeaveBalance.leave_type == row.code).update(
            {LeaveBalance.leave_type: vals["code"]}, synchronize_session=False)
    for k, v in {**vals, **(extra or {})}.items():
        setattr(row, k, v)
    row.updated_at = datetime.utcnow()
    changed = _resize_balances(db, row.code, resize) if resize else 0
    db.commit()
    db.refresh(row)
    log_action(db, "leave_type_saved", user.id if user else None,
               {"code": row.code, "changes": vals, "before": before, "balances_changed": changed},
               request=request, resource_type="leave_type", resource_id=row.id)
    if info is not None:
        info["balances_changed"] = changed
    return _from_row(row)


def switch(db: Session, user, code: str, active: bool, request=None) -> LType:
    return save(db, user, {"active": active}, code, request)
