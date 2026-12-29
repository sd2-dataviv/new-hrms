"""
The organisation (Phase 6 A): legal entities, divisions, who in HR sees what,
and staff ID documents with their expiry.

  GET  /org/countries                          the country packs (currency, timezone, weekend)
  GET  /org/entities                           entities (an HR Head limited to some sees those)
  POST /org/entities           Group HR        add one; it gets its own default shift (its weekend)
  PUT  /org/entities/{id}      Group HR
  POST /org/entities/{id}/divisions   Group HR add a division
  PUT  /org/divisions/{id}     Group HR
  GET  /org/hr-access          Group HR        every HR Head and what they see
  PUT  /org/hr-access/{employee_id}  Group HR  set it: [] = Group HR (all), else entities / divisions
                                             (§66 phase 6: + department and / or site per row)
  GET  /org/scope              any signed-in   what the caller sees (for the screens)

  GET    /org/employees/{id}/documents         HR (in scope), or the employee themselves
  POST   /org/employees/{id}/documents         HR
  PUT    /org/documents/{doc_id}               HR
  DELETE /org/documents/{doc_id}               HR
  GET    /org/expiring?days=90                 HR: documents expiring (or expired) soon
"""
import re
from datetime import date, timedelta
from typing import Literal, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, Response
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import func
from sqlalchemy.orm import Session
from zoneinfo import available_timezones

from app.core.database import get_db
from app.core.dependencies import get_current_user, require_admin, require_hr_access_admin
from app.core.versioning import check_version, version_of
from app.models.employee import Employee
from app.models.org import (
    COUNTRIES,
    ALL_RULE_DEFAULTS,
    ENTITY_RULE_DEFAULTS,
    ID_DOCUMENT_KINDS,
    ID_DOCUMENT_LABELS,
    WORK_AUTH_KINDS,
    Division,
    EmployeeIdDocument,
    HRScope,
    LegalEntity,
)
from app.models.shift import Shift
from app.services import company_kind, india_compliance, office_mode, org_scope
from app.services.audit_service import log_action
from app.services.shift_service import default_shift

router = APIRouter(prefix="/org", tags=["Organisation"])


def require_group_hr(db: Session = Depends(get_db), current_user: Employee = Depends(require_admin)) -> Employee:
    if not org_scope.is_group_hr(db, current_user):
        raise HTTPException(403, "Only Group HR (an HR Head not limited to some entities) can change this")
    return current_user


# ─────────────────────────────────────────────────────────────── entities

def _org_name(v):
    """A name: trimmed, single spaces, at least 2 characters, not a spreadsheet formula."""
    from app.schemas.employee import check_plain
    if v is None:
        return v
    v = re.sub(r"\s+", " ", str(v)).strip()
    if len(v) < 2:
        raise ValueError("At least 2 characters")
    return check_plain(v)


class EntityFields(BaseModel):
    legal_name: Optional[str] = Field(None, max_length=200)
    currency: Optional[str] = Field(None, min_length=3, max_length=3)
    timezone: Optional[str] = None
    weekend_days: Optional[list[int]] = None
    registration: Optional[dict[str, str]] = None
    address: Optional[str] = Field(None, max_length=500)
    # Phase 6 B: factory and statutory rules (see models/org.py ENTITY_RULE_DEFAULTS); only the keys sent change
    rules: Optional[dict] = None
    # 45 D / E: "attendance" (no punch, no pay) or "fixed" (paid unless LOP / marked); the go-live day
    pay_mode: Optional[Literal["attendance", "fixed"]] = None
    go_live: Optional[date] = None
    needs_check_pay: Optional[Literal["paid", "unpaid"]] = None    # 47 A
    # 50 E: the system root's only (HR gets a 403); see services/company_kind.py
    kind: Optional[str] = None
    modules_off: Optional[list[str]] = Field(None, max_length=50)

    @field_validator("kind")
    @classmethod
    def valid_kind(cls, v):
        return company_kind.check_kind(v)

    @field_validator("modules_off")
    @classmethod
    def valid_modules(cls, v):
        return company_kind.check_modules(v)

    @field_validator("rules")
    @classmethod
    def valid_rules(cls, v):
        if v is None:
            return v
        out = {}
        from app.services import payroll_controls
        for k, val in v.items():
            if k in office_mode.RULE_KEYS or k in company_kind.RULE_KEYS:   # 45 / 50 E: sent on their own
                continue
            if k in payroll_controls.RULE_KEYS:                         # Phase 7: the payroll controls
                out[k] = payroll_controls.check_rule(k, val)
                continue
            if k not in ALL_RULE_DEFAULTS:
                raise ValueError(f"Unknown rule {k}")
            default = ALL_RULE_DEFAULTS[k]
            if isinstance(default, bool):
                if not isinstance(val, bool):
                    raise ValueError(f"{k} must be true or false")
            elif isinstance(default, (str, list, dict)):
                val = _check_structured_rule(k, val)
            else:
                if isinstance(val, bool) or not isinstance(val, (int, float)) or val < 0:
                    raise ValueError(f"{k} must be a number, 0 or more")
                if k == "ot_multiplier_min" and not 1 <= val <= 5:
                    raise ValueError("ot_multiplier_min: 1 to 5")
                if k == "bonus_percent" and not 8.33 <= val <= 20:
                    raise ValueError("bonus_percent: 8.33 to 20 (Payment of Bonus Act)")
                if k.endswith("_percent") and val > 100:
                    raise ValueError(f"{k}: at most 100")
                if k == "leave_per_days_worked" and not 1 <= val <= 60:
                    raise ValueError("leave_per_days_worked: 1 to 60")
                if k == "encashment_divisor" and not 1 <= val <= 31:
                    raise ValueError("encashment_divisor: 1 to 31")
            out[k] = val
        return out

    @field_validator("weekend_days")
    @classmethod
    def valid_days(cls, v):
        if v is not None and (any(d not in range(7) for d in v) or len(set(v)) != len(v) or len(v) > 3):
            raise ValueError("weekend_days: up to 3 different weekdays, 0 = Monday ... 6 = Sunday")
        return v

    @field_validator("timezone")
    @classmethod
    def valid_tz(cls, v):
        if v is not None and v not in available_timezones():
            raise ValueError(f"Unknown timezone {v}")
        return v

    @field_validator("currency")
    @classmethod
    def upper(cls, v):
        from app.services.job_changes import CURRENCIES
        v = v.upper() if v else v
        if v and v not in CURRENCIES:
            raise ValueError(f"currency: one of {', '.join(CURRENCIES)}")
        return v

    @field_validator("registration")
    @classmethod
    def valid_registration(cls, v):
        from app.routers.agencies import GSTIN
        from app.services.form138 import PAN_RE, TAN_RE
        if not v:
            return v
        checks = {"pan": (PAN_RE, "PAN: 10 characters, e.g. AAAPL1234C"),
                  "tan": (TAN_RE, "TAN: 10 characters, e.g. MUMA12345B"),
                  "gstin": (GSTIN, "GSTIN must be 15 characters, e.g. 27AAPFU0939F1ZV")}
        out = {}
        for k, val in v.items():
            if str(k).strip().lower() == "trn" and (val or "").strip():   # §79: Jamaica's TRN, 9 digits
                val = re.sub(r"[\s-]", "", str(val))
                if not re.fullmatch(r"\d{9}", val):
                    raise ValueError("TRN: 9 digits, e.g. 123-456-789")
                out[k] = val
                continue
            hit = checks.get(str(k).strip().lower())
            if hit and (val or "").strip():
                val = val.strip().upper()
                if not hit[0].match(val):
                    raise ValueError(hit[1])
            out[k] = val
        return out


RULE_CHOICES = {"leaver_leave": ("auto", "days_worked", "policy"), "ot_formula": ("basic", "ksa"), "ramadan_mode": ("reduce", "daily_hours"),
                "ramadan_applies": ("all", "marked"), "midday_ban_mode": ("refuse", "warn", "off"),
                "social_insurance": ("gpssa", "gosi", "table", "none"), "eosb_formula": ("uae", "ksa", "tiers"),
                "nationals_scope": ("all", "skilled")}
_HHMM = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
_MMDD = re.compile(r"^(0[1-9]|1[0-2])-(0[1-9]|[12]\d|3[01])$")


def _check_structured_rule(k: str, val):
    """Phase 6 C: the Gulf rules that are words, times, dates or lists."""
    from app.services import jamaica_payroll                # §79: the Jamaican lists and words
    if k in jamaica_payroll.STRUCTURED:
        return jamaica_payroll.check_rule(k, val)
    if k in RULE_CHOICES:
        if val not in RULE_CHOICES[k]:
            raise ValueError(f"{k}: one of {', '.join(RULE_CHOICES[k])}")
        return val
    if k in ("ot_night_start", "ot_night_end"):
        if not isinstance(val, str) or not _HHMM.match(val):
            raise ValueError(f"{k}: HH:MM, e.g. 22:00")
        return val
    if k in ("wps_employer_id", "wps_bank_routing_code"):
        val = (val or "").strip()
        n = 13 if k == "wps_employer_id" else 9
        if val and not (val.isdigit() and len(val) == n):
            raise ValueError(f"{k}: {n} digits")
        return val
    if k == "ramadan_periods":
        if not isinstance(val, list):
            raise ValueError("ramadan_periods: a list of {start, end} dates")
        out = []
        for p in val:
            try:
                s, e = date.fromisoformat(p["start"]), date.fromisoformat(p["end"])
            except (KeyError, TypeError, ValueError):
                raise ValueError("ramadan_periods: each needs start and end as YYYY-MM-DD")
            if e < s or (e - s).days > 31:
                raise ValueError("ramadan_periods: the end is on or after the start, at most 31 days")
            out.append({"start": s.isoformat(), "end": e.isoformat()})
        return sorted(out, key=lambda p: p["start"])
    if k == "midday_ban":
        if not isinstance(val, dict):
            raise ValueError("midday_ban: {from, to, start, end}")
        if not all(isinstance(val.get(x), str) and _MMDD.match(val[x]) for x in ("from", "to")):
            raise ValueError("midday_ban: from and to as MM-DD, e.g. 06-15")
        if not all(isinstance(val.get(x), str) and _HHMM.match(val[x]) for x in ("start", "end")) \
                or val["end"] <= val["start"]:
            raise ValueError("midday_ban: start and end as HH:MM, end after start")
        return {x: val[x] for x in ("from", "to", "start", "end")}
    if k in ("wps_payer_id", "wps_payer_bank"):
        val = (val or "").strip()
        if len(val) > 30 or not re.fullmatch(r"[A-Za-z0-9 ./-]*", val):
            raise ValueError(f"{k}: letters, digits, spaces, '.', '/' or '-', at most 30")
        return val
    if k == "wps_payer_iban":
        val = (val or "").replace(" ", "").upper()
        if val and not re.fullmatch(r"[A-Z0-9]{6,34}", val):
            raise ValueError("wps_payer_iban: the IBAN or account number, 6 to 34 letters or digits")
        return val
    if k == "eosb_tiers":
        if not isinstance(val, list) or not val:
            raise ValueError("eosb_tiers: a list of {years, days}, the last with years null")
        out, prev = [], 0.0
        for i, t in enumerate(val):
            y, d = (t or {}).get("years"), (t or {}).get("days")
            last = i == len(val) - 1
            if not isinstance(d, (int, float)) or isinstance(d, bool) or not 0 <= d <= 365:
                raise ValueError("eosb_tiers: days 0-365 a year")
            if last and y is not None:
                raise ValueError("eosb_tiers: the last tier has no end (years null)")
            if not last and (not isinstance(y, (int, float)) or isinstance(y, bool) or y <= prev or y > 60):
                raise ValueError("eosb_tiers: each tier ends after the one before (years)")
            out.append({"years": y, "days": d})
            prev = y or prev
        return out
    if k == "eosb_resignation":
        if not isinstance(val, list):
            raise ValueError("eosb_resignation: a list of {under_years, share}")
        out = []
        for t in val:
            y, s = (t or {}).get("under_years"), (t or {}).get("share")
            if not all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in (y, s)) \
                    or not 0 < y <= 60 or not 0 <= s <= 1:
                raise ValueError("eosb_resignation: under_years 0-60 and share 0-1")
            out.append({"under_years": y, "share": s})
        return sorted(out, key=lambda t: t["under_years"])
    if k == "si_items":
        if not isinstance(val, list):
            raise ValueError("si_items: a list of social insurance lines")
        out = []
        for t in val:
            if not isinstance(t, dict) or not str(t.get("label") or "").strip():
                raise ValueError("si_items: each needs a label")
            if t.get("applies") not in ("nationals", "others", "all"):
                raise ValueError("si_items: applies is nationals, others or all")
            if t.get("wage", "basic_housing") not in ("basic", "basic_housing"):
                raise ValueError("si_items: wage is basic or basic_housing")
            row = {"label": str(t["label"]).strip()[:60], "applies": t["applies"],
                   "wage": t.get("wage", "basic_housing")}
            for n in ("employee_percent", "employer_percent", "min", "cap", "from_years", "to_years"):
                x = t.get(n)
                if x is None and n in ("from_years", "to_years"):
                    continue
                x = 0.0 if x is None else x
                if not isinstance(x, (int, float)) or isinstance(x, bool) or x < 0 \
                        or (n.endswith("_percent") and x > 100):
                    raise ValueError(f"si_items: {n} must be a number, 0 or more" + (" (at most 100)" if n.endswith("_percent") else ""))
                row[n] = x
            out.append(row)
        return out
    if k == "gosi_new_joiner_since":
        try:
            return date.fromisoformat(str(val)).isoformat()
        except ValueError:
            raise ValueError("gosi_new_joiner_since: a date, YYYY-MM-DD")
    if k == "gosi_new_annuity_schedule":
        if not isinstance(val, list):
            raise ValueError("gosi_new_annuity_schedule: a list of {from, percent}")
        out = []
        for t in val:
            try:
                d = date.fromisoformat(str((t or {}).get("from")))
            except ValueError:
                raise ValueError("gosi_new_annuity_schedule: each from is a date, YYYY-MM-DD")
            p = (t or {}).get("percent")
            if not isinstance(p, (int, float)) or isinstance(p, bool) or not 0 <= p <= 30:
                raise ValueError("gosi_new_annuity_schedule: percent 0-30")
            out.append({"from": d.isoformat(), "percent": p})
        return sorted(out, key=lambda t: t["from"])
    if k == "nitaqat_bands":
        if not isinstance(val, list):
            raise ValueError("nitaqat_bands: a list of {band, min, ok}")
        out = []
        for b in val:
            if not isinstance(b, dict) or not str(b.get("band") or "").strip() \
                    or not isinstance(b.get("min"), (int, float)) or not 0 <= b["min"] <= 100:
                raise ValueError("nitaqat_bands: each needs a band name and min (0-100 %)")
            out.append({"band": str(b["band"]).strip()[:40], "min": b["min"], "ok": bool(b.get("ok"))})
        return sorted(out, key=lambda b: b["min"])
    raise ValueError(f"Unknown rule {k}")


class EntityIn(EntityFields):
    name: str = Field(..., min_length=2, max_length=120)
    country: str = Field(..., min_length=2, max_length=2)

    @field_validator("name")
    @classmethod
    def check_name(cls, v):
        return _org_name(v)

    @field_validator("country")
    @classmethod
    def known_country(cls, v):
        v = v.upper()
        if v not in COUNTRIES:
            raise ValueError(f"country must be one of {', '.join(COUNTRIES)}")
        return v


class EntityUpdate(EntityFields):
    name: Optional[str] = Field(None, min_length=2, max_length=120)
    is_active: Optional[bool] = None

    @field_validator("name")
    @classmethod
    def check_name(cls, v):
        return _org_name(v)


def _entity_view(e: LegalEntity) -> dict:
    return {"id": e.id, "name": e.name, "legal_name": e.legal_name, "country": e.country,
            "country_name": COUNTRIES.get(e.country, {}).get("name", e.country), "currency": e.currency,
            "timezone": e.timezone, "weekend_days": e.weekend_days or [], "payroll_pack": e.payroll_pack,
            "registration": e.registration or {}, "address": e.address, "is_default": e.is_default,
            "rules": {k: v for k, v in india_compliance.rules_of(e).items()
                      if k not in office_mode.RULE_KEYS and k not in company_kind.RULE_KEYS
                      and k not in ("finalise_checker", "pay_day")},     # Phase 7: Payroll -> Settings
            "factory": bool((e.rules or {}).get("factory")) and e.payroll_pack == "india",
            "is_active": e.is_active, "version": version_of(e),
            "pay_mode": office_mode.pay_mode_of(e), "go_live": office_mode.go_live_iso(e),
            "needs_check_pay": office_mode.needs_check_pay_of(e),
            "kind": company_kind.kind_of(e), "modules_off": company_kind.off_of(e),
            "divisions": [{"id": d.id, "name": d.name, "code": d.code, "is_active": d.is_active,
                           "version": version_of(d)} for d in e.divisions]}


@router.get("/countries")
def countries(_: Employee = Depends(get_current_user)):
    from app.models.org import RULES_BY_PACK
    # each country pack's default rules (Phase 6 B / C), for a new entity's form
    return [{"code": k, **v, "rules": RULES_BY_PACK.get(v["pack"], {})} for k, v in COUNTRIES.items()]


@router.get("/entities")
def list_entities(db: Session = Depends(get_db), _: Employee = Depends(require_admin)):
    return [_entity_view(e) for e in db.query(LegalEntity).order_by(LegalEntity.is_default.desc(), LegalEntity.name)]


def _entity_name_free(db: Session, name: str, not_id: int | None = None) -> None:
    q = (db.query(LegalEntity.id).execution_options(skip_scope=True)
         .filter(func.lower(LegalEntity.name) == name.strip().lower()))
    if not_id is not None:
        q = q.filter(LegalEntity.id != not_id)
    if q.first():
        raise HTTPException(409, [{"loc": ["body", "name"], "type": "value_error",
                                   "msg": f"An entity called {name.strip()} already exists"}])


def _in_use(db: Session, *, entity: LegalEntity | None = None, division: Division | None = None) -> str | None:
    """Why it can't be switched off: its active sites or staff ("2 active sites, 40 active staff")."""
    from app.models.location import Location
    parts = []
    staff = db.query(Employee.id).execution_options(skip_scope=True).filter(Employee.is_active == True)  # noqa: E712
    if entity is not None:
        sites = [i for (i,) in db.query(Location.id).execution_options(skip_scope=True)
                 .filter(Location.entity_id == entity.id, Location.is_active == True)]  # noqa: E712
        if sites:
            parts.append(f"{len(sites)} active site{'s' if len(sites) != 1 else ''}")
        staff = staff.filter(Employee.location_id.in_(sites or [-1]))
    else:
        staff = staff.filter(Employee.division_id == division.id)
    n = staff.count()
    if n:
        parts.append(f"{n} active staff")
    return ", ".join(parts) or None


def make_entity(db: Session, payload: EntityIn) -> LegalEntity:
    """A new entity with its own default shift (HR's Organisation screen and the system root). Commits."""
    pack = COUNTRIES[payload.country]
    _entity_name_free(db, payload.name)
    e = LegalEntity(name=payload.name.strip(), legal_name=payload.legal_name, country=payload.country,
                    currency=payload.currency or pack["currency"], timezone=payload.timezone or pack["timezone"],
                    weekend_days=payload.weekend_days if payload.weekend_days is not None else pack["weekend"],
                    payroll_pack=pack["pack"], registration=payload.registration or {}, address=payload.address,
                    rules={"finalise_checker": True,             # Phase 7: another pay HR person finalises
                           **(payload.rules or {}), **office_mode.settings_in(payload),
                           **company_kind.settings_in(payload)})
    db.add(e)
    db.flush()
    # Its own default shift: the company default's hours, the entity's weekend
    base = default_shift(db)
    if base is not None:
        db.add(Shift(name=f"{base.name} ({e.name})"[:100], start_time=base.start_time, end_time=base.end_time,
                     grace_minutes=base.grace_minutes, lunch_start=base.lunch_start, lunch_end=base.lunch_end,
                     checkout_from=base.checkout_from, half_day_minutes=base.half_day_minutes,
                     overtime_after_minutes=base.overtime_after_minutes,
                     overtime_multiplier=1.5 if e.country == "JM" else base.overtime_multiplier,   # §79: time and a half
                     holiday_ot_multiplier=2.0 if e.country == "JM" else base.holiday_ot_multiplier,
                     auto_break_minutes=base.auto_break_minutes, ot_min_minutes=base.ot_min_minutes or 0,
                     ot_round_minutes=base.ot_round_minutes or 0, weekly_offs=list(e.weekend_days),
                     is_default=True, is_active=True, entity_id=e.id))
    db.commit()
    company_kind.forget()
    db.refresh(e)
    return e


def _no_kind(payload: EntityFields) -> None:
    if company_kind.sent(payload):                        # 50 E: the System Console's
        raise HTTPException(403, company_kind.ONLY_ROOT)


@router.post("/entities", status_code=201)
def add_entity(payload: EntityIn, request: Request, db: Session = Depends(get_db),
               current_user: Employee = Depends(require_group_hr)):
    _no_kind(payload)
    e = make_entity(db, payload)
    log_action(db, "entity_created", current_user.id, {"name": e.name, "country": e.country, "currency": e.currency},
               request=request, resource_type="legal_entity", resource_id=e.id)
    return _entity_view(e)


def _entity_or_404(db: Session, entity_id: int) -> LegalEntity:
    e = db.get(LegalEntity, entity_id)
    if e is None:
        raise HTTPException(404, "Entity not found")
    return e


# 45 A2: what a company's own Admin (not Group HR) may change on their company
OWN_ENTITY_FIELDS = {"legal_name", "weekend_days", "registration", "address", "rules", "pay_mode", "go_live",
                     "needs_check_pay"}


def _is_group_or_own(db: Session, user: Employee, e: LegalEntity) -> bool:
    """Group HR (True), or a Full HR Admin of this company (False); anyone else: 403."""
    from app.services import org_scope
    if org_scope.is_group_hr(db, user):
        return True
    if (user.hr_role or "full") != "full" or user.hr_access_role_id:
        raise HTTPException(403, "Only a Full HR Admin can change the company's settings")
    scope = org_scope.compute(db, user)
    if scope is None or e.id not in scope.entity_ids:
        raise HTTPException(403, "This company is not one of yours")
    return False


def _ensure_may_edit(db: Session, user: Employee, e: LegalEntity, payload: "EntityUpdate") -> None:
    if _is_group_or_own(db, user, e):
        return
    other = set(payload.model_dump(exclude_unset=True)) - OWN_ENTITY_FIELDS
    if other:
        raise HTTPException(403, f"Only Group HR changes {', '.join(sorted(other))}")


@router.put("/entities/{entity_id}")
def update_entity(entity_id: int, payload: EntityUpdate, request: Request, db: Session = Depends(get_db),
                  current_user: Employee = Depends(require_admin),
                  if_match: Optional[str] = Header(None, alias="If-Match")):
    e = _entity_or_404(db, entity_id)
    _no_kind(payload)
    _ensure_may_edit(db, current_user, e, payload)
    check_version(e, if_match, f"The entity {e.name}")
    changes = change_entity(db, e, payload)
    log_action(db, "entity_updated", current_user.id, {k: str(v) for k, v in changes.items()}, request=request,
               resource_type="legal_entity", resource_id=e.id)
    return {**_entity_view(e), "shifts": changes.get("shifts")}


def change_entity(db: Session, e: LegalEntity, payload: EntityUpdate) -> dict:
    """Apply an entity's changes (HR and the system root). Commits; the changes made."""
    changes = payload.model_dump(exclude_unset=True)
    if changes.get("is_active") is False and e.is_default:
        raise HTTPException(400, "The default entity can't be deactivated")
    if changes.get("is_active") is False and e.is_active:
        why = _in_use(db, entity=e)
        if why:
            raise HTTPException(409, f"{e.name} still has {why}: move or switch them off first")
    if changes.get("name") is None:
        changes.pop("name", None)
    elif changes["name"].lower() != (e.name or "").lower():
        _entity_name_free(db, changes["name"], e.id)
    office = {**office_mode.settings_in(payload), **company_kind.settings_in(payload)}   # 45 D / E, 50 E: in rules
    for k in (*office_mode.RULE_KEYS, *company_kind.RULE_KEYS):
        changes.pop(k, None)
    if office:
        changes["rules"] = {**(changes.get("rules") or {}), **office}
    old_weekend = list(e.weekend_days or [])
    if "rules" in changes:
        changes["rules"] = {**(e.rules or {}), **(changes["rules"] or {})}
        if changes["rules"].get("factory") and e.payroll_pack != "india":
            raise HTTPException(400, "Factory rules (Factories Act) are for India entities")
    for k, v in changes.items():
        setattr(e, k, v.strip() if isinstance(v, str) and k == "name" else v)
    if "weekend_days" in changes and sorted(changes["weekend_days"] or []) != sorted(old_weekend):
        changes["shifts"] = office_mode.follow_weekend(db, e, old_weekend)   # 45 A3
    for k, v in office.items():
        changes[k] = v
    office_mode.forget(db)
    db.commit()
    company_kind.forget()
    db.refresh(e)
    return changes


# ─────────────────────────────────────────────────────────────── 48 A5: authorised signatories

class SignatoryAddIn(BaseModel):
    person_id: int
    designation: Optional[str] = Field(None, max_length=100)
    authority: str = Field("", max_length=200)


@router.get("/entities/{entity_id}/signatories")
def list_signatories(entity_id: int, db: Session = Depends(get_db), _: Employee = Depends(require_admin)):
    from app.services import signatories
    return signatories.listed(db, _entity_or_404(db, entity_id).id)


@router.post("/entities/{entity_id}/signatories", status_code=201)
def add_signatory(entity_id: int, payload: SignatoryAddIn, request: Request, db: Session = Depends(get_db),
                  current_user: Employee = Depends(require_admin)):
    from app.services import signatories
    e = _entity_or_404(db, entity_id)
    _is_group_or_own(db, current_user, e)
    s = signatories.add(db, current_user, e.id, payload.person_id, payload.designation, payload.authority)
    out = signatories.view(db, s)
    log_action(db, "signatory_added", current_user.id, {"entity": e.name, "name": out["name"], "designation": s.designation,
                                                        "authority": s.authority}, request=request,
               resource_type="legal_entity", resource_id=e.id)
    return out


@router.delete("/entities/{entity_id}/signatories/{sid}", status_code=204)
def remove_signatory(entity_id: int, sid: int, request: Request, db: Session = Depends(get_db),
                     current_user: Employee = Depends(require_admin)):
    from app.services import signatories
    e = _entity_or_404(db, entity_id)
    _is_group_or_own(db, current_user, e)
    s = signatories.remove(db, current_user, e.id, sid)
    log_action(db, "signatory_removed", current_user.id, {"entity": e.name, "name": signatories.view(db, s)["name"]},
               request=request, resource_type="legal_entity", resource_id=e.id)


class DivisionIn(BaseModel):
    name: str = Field(..., min_length=2, max_length=100)
    code: Optional[str] = Field(None, max_length=20)

    @field_validator("name")
    @classmethod
    def check_name(cls, v):
        return _org_name(v)


class DivisionUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=2, max_length=100)
    code: Optional[str] = Field(None, max_length=20)
    is_active: Optional[bool] = None

    @field_validator("name")
    @classmethod
    def check_name(cls, v):
        return _org_name(v)


def _division_name_free(db: Session, entity_id: int, name: str, entity_name: str, not_id: int | None = None) -> None:
    q = db.query(Division.id).filter(Division.entity_id == entity_id, func.lower(Division.name) == name.strip().lower())
    if not_id is not None:
        q = q.filter(Division.id != not_id)
    if q.first():
        raise HTTPException(409, [{"loc": ["body", "name"], "type": "value_error",
                                   "msg": f"{entity_name} already has a division called {name.strip()}"}])


@router.post("/entities/{entity_id}/divisions", status_code=201)
def add_division(entity_id: int, payload: DivisionIn, request: Request, db: Session = Depends(get_db),
                 current_user: Employee = Depends(require_group_hr)):
    e = _entity_or_404(db, entity_id)
    _division_name_free(db, e.id, payload.name, e.name)
    d = Division(entity_id=e.id, name=payload.name.strip(), code=(payload.code or "").strip() or None)
    db.add(d)
    db.commit()
    db.refresh(d)
    log_action(db, "division_created", current_user.id, {"entity": e.name, "name": d.name}, request=request,
               resource_type="division", resource_id=d.id)
    return {"id": d.id, "entity_id": e.id, "name": d.name, "code": d.code, "is_active": d.is_active,
            "version": version_of(d)}


@router.put("/divisions/{division_id}")
def update_division(division_id: int, payload: DivisionUpdate, request: Request, db: Session = Depends(get_db),
                    current_user: Employee = Depends(require_group_hr),
                    if_match: Optional[str] = Header(None, alias="If-Match")):
    d = db.get(Division, division_id)
    if d is None:
        raise HTTPException(404, "Division not found")
    check_version(d, if_match, f"The division {d.name}")
    changes = payload.model_dump(exclude_unset=True)
    if changes.get("name") is None:
        changes.pop("name", None)
    elif changes["name"].lower() != (d.name or "").lower():
        _division_name_free(db, d.entity_id, changes["name"], d.entity.name if d.entity else "This entity", d.id)
    if "code" in changes:
        changes["code"] = (changes["code"] or "").strip() or None
    if changes.get("is_active") is None:
        changes.pop("is_active", None)
    elif changes["is_active"] is False and d.is_active:
        why = _in_use(db, division=d)
        if why:
            raise HTTPException(409, f"{d.name} still has {why}: move them to another division first")
    for k, v in changes.items():
        setattr(d, k, v)
    db.commit()
    log_action(db, "division_updated", current_user.id, changes, request=request, resource_type="division",
               resource_id=d.id)
    return {"id": d.id, "entity_id": d.entity_id, "name": d.name, "code": d.code, "is_active": d.is_active,
            "version": version_of(d)}


# ─────────────────────────────────────────────────────────────── HR access

class ScopeItem(BaseModel):
    entity_id: int
    division_id: Optional[int] = None
    department_id: Optional[int] = None        # §66 phase 6: narrow the company to a department
    location_id: Optional[int] = None          # and / or a site


class HRAccessIn(BaseModel):
    scopes: list[ScopeItem]          # [] = Group HR: every entity


def _access_view(db: Session, emp: Employee) -> dict:
    rows = db.query(HRScope).filter(HRScope.employee_id == emp.id).all()
    names = org_scope.scope_names(db)
    return {"employee_id": emp.id, "name": emp.name, "email": emp.email, "group_hr": not rows,
            "role_source": getattr(emp, "role_source", "manual"),
            "scopes": [{"entity_id": r.entity_id, "entity": names.get(("entity", r.entity_id)),
                        "division_id": r.division_id, "division": names.get(("division", r.division_id)),
                        "department_id": r.department_id, "department": names.get(("department", r.department_id)),
                        "location_id": r.location_id, "location": names.get(("location", r.location_id)),
                        "label": org_scope.row_label(r, names)} for r in rows]}


@router.get("/hr-access")
def hr_access(db: Session = Depends(get_db), _: Employee = Depends(require_group_hr)):
    heads = db.query(Employee).filter(Employee.role == "admin", Employee.is_active == True)  # noqa: E712
    return [_access_view(db, e) for e in heads.order_by(Employee.name)]


@router.put("/hr-access/{employee_id}")
def set_hr_access(employee_id: int, payload: HRAccessIn, request: Request, db: Session = Depends(get_db),
                  current_user: Employee = Depends(require_hr_access_admin)):   # Stage 3: full Group HR
    emp = db.get(Employee, employee_id)
    if emp is None or emp.role != "admin":
        raise HTTPException(404, "Not an HR Head")
    if emp.id == current_user.id and payload.scopes:
        raise HTTPException(400, "You can't limit your own access (ask another Group HR)")
    remaining_group = [e for e in db.query(Employee).filter(Employee.role == "admin", Employee.is_active == True)  # noqa: E712
                       if e.id != emp.id and org_scope.is_group_hr(db, e)]
    if payload.scopes and not remaining_group:
        raise HTTPException(400, "At least one HR Head must stay Group HR")
    items = org_scope.clean_items(db, payload.scopes)
    have = {(r.entity_id, r.division_id, r.department_id, r.location_id)
            for r in db.query(HRScope).filter(HRScope.employee_id == emp.id)}
    if have != set(items):                                                # 56: the same again adds no HR account
        db.query(HRScope).filter(HRScope.employee_id == emp.id).delete()
        for ent_id, div_id, dep_id, loc_id in items:
            db.add(HRScope(employee_id=emp.id, entity_id=ent_id, division_id=div_id, department_id=dep_id,
                           location_id=loc_id, created_by=current_user.id))
    db.commit()
    view = _access_view(db, emp)
    log_action(db, "hr_access_changed", current_user.id, {"employee": emp.email, "scopes": view["scopes"],
                                                         "group_hr": view["group_hr"]},
               request=request, resource_type="employee", resource_id=emp.id)
    return view


@router.get("/scope")
def my_scope(db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    s = org_scope.current(db)
    ents = db.query(LegalEntity).filter(LegalEntity.is_active == True).order_by(LegalEntity.name).all()  # noqa: E712
    mine = org_scope.entity_of(db, current_user)
    own = (current_user.role == "admin" and s is not None and (current_user.hr_role or "full") == "full"
           and not current_user.hr_access_role_id)
    return {"group_hr": current_user.role == "admin" and s is None, "label": s.label if s else "All entities",
            # 45 A2: a company's own Full HR Admin sets up that company (weekend, codes, settings)
            "own_admin": own, "own_entity_ids": sorted(s.entity_ids) if own else [],
            "entities": [{"id": e.id, "name": e.name, "country": e.country, "currency": e.currency} for e in ents],
            # Phase 6 C: show Hijri dates next to Gregorian ones (the signed-in person's entity)
            "hijri": bool(mine is not None and india_compliance.rules_of(mine).get("hijri"))}


@router.get("/nationals")
def nationals(db: Session = Depends(get_db), _: Employee = Depends(require_admin)):
    """Emiratisation / Saudization (Phase 6 C): per Gulf entity, the share of its
    own nationals (of skilled staff, where the rule says so) against the target
    (UAE) or the Nitaqat bands (Saudi Arabia)."""
    from app.models.location import Location
    from app.services import gulf_payroll
    out = []
    staff = db.query(Employee).filter(Employee.is_active == True).all()  # noqa: E712
    # each person's entity from maps read once (no query per person)
    ents = {x.id: x for x in db.query(LegalEntity).execution_options(skip_scope=True)}
    locs = {x.id: x for x in db.query(Location).execution_options(skip_scope=True)}
    default_loc = next((x for x in locs.values() if x.is_default and x.is_active), None)
    dflt = org_scope.default_entity(db)
    by_ent: dict[int, list] = {}
    for e in staff:
        loc = locs.get(e.location_id)
        loc = loc if loc is not None and loc.is_active else default_loc
        ent = ents.get(loc.entity_id) if loc is not None and loc.entity_id else dflt
        if gulf_payroll.is_gulf(ent):
            by_ent.setdefault(ent.id, []).append(e)
    for ent in db.query(LegalEntity).filter(LegalEntity.is_active == True,  # noqa: E712
                                            LegalEntity.payroll_pack.in_(gulf_payroll.GULF_PACKS)):
        rules = india_compliance.rules_of(ent)
        people = by_ent.get(ent.id, [])
        if rules.get("nationals_scope") == "skilled":
            people = [p for p in people if p.skill_grade in ("skilled", "highly_skilled")]
        nationals = [p for p in people if (p.nationality or "").upper() == ent.country]
        pct = round(100 * len(nationals) / len(people), 1) if people else 0.0
        row = {"entity_id": ent.id, "entity": ent.name, "country": ent.country, "scope": rules.get("nationals_scope"),
               "staff": len(people), "nationals": len(nationals), "percent": pct,
               "no_nationality": sum(1 for p in by_ent.get(ent.id, []) if not p.nationality)}
        bands = rules.get("nitaqat_bands") or []
        if bands:
            band = None
            for b in sorted(bands, key=lambda b: b["min"]):
                if pct >= b["min"]:
                    band = b
            row.update(band=band["band"] if band else None, ok=bool(band and band.get("ok")),
                       next=next(({"band": b["band"], "min": b["min"]} for b in sorted(bands, key=lambda b: b["min"])
                                  if b["min"] > pct), None))
        else:
            target = float(rules.get("nationals_target_percent") or 0)
            row.update(target=target, ok=pct >= target,
                       needed=max(0, int(-(-(target * len(people) / 100) // 1)) - len(nationals)) if target else 0)
        out.append(row)
    return out


# ─────────────────────────────────────────────────────────────── ID documents

class DocIn(BaseModel):
    kind: str
    number: Optional[str] = Field(None, max_length=60)
    issuing_country: Optional[str] = Field(None, min_length=2, max_length=2)
    issue_date: Optional[date] = None
    expiry_date: Optional[date] = None
    notes: Optional[str] = Field(None, max_length=300)
    review_date: Optional[date] = None               # §77: HR re-checks it by then

    @field_validator("review_date")
    @classmethod
    def review_in_range(cls, v):
        if v is not None and not (date(2000, 1, 1) <= v <= date.today() + timedelta(days=10 * 366)):
            raise ValueError("A review date within 10 years from today")
        return v

    @field_validator("kind")
    @classmethod
    def known_kind(cls, v):
        if v not in ID_DOCUMENT_KINDS:
            raise ValueError(f"kind must be one of {', '.join(ID_DOCUMENT_KINDS)}")
        return v

    @field_validator("issue_date")
    @classmethod
    def issue_in_range(cls, v):
        if v is not None and not (date(1950, 1, 1) <= v <= date.today()):
            raise ValueError("An issue date between 1950 and today")
        return v

    @field_validator("expiry_date")
    @classmethod
    def expiry_in_range(cls, v):
        if v is not None and not (date(1950, 1, 1) <= v <= date.today() + timedelta(days=30 * 366)):
            raise ValueError("An expiry date between 1950 and 30 years from today")
        return v

    @model_validator(mode="after")
    def expiry_after_issue(self):
        if self.issue_date and self.expiry_date and self.expiry_date < self.issue_date:
            raise ValueError("The expiry date is before the issue date")
        return self


def _same_number(db: Session, payload: "DocIn", employee_id: int, doc_id: int | None = None) -> None:
    """One passport / ID number belongs to one person (no name: it may be outside the HR's companies)."""
    number = (payload.number or "").strip()
    if not number:
        return
    # the number is sealed (encrypted) in the table: compared here, one kind at a time
    q = (db.query(EmployeeIdDocument).execution_options(skip_scope=True)
         .filter(EmployeeIdDocument.kind == payload.kind, EmployeeIdDocument.number.isnot(None),
                 EmployeeIdDocument.employee_id != employee_id, EmployeeIdDocument.superseded == False))  # noqa: E712
    if doc_id is not None:
        q = q.filter(EmployeeIdDocument.id != doc_id)
    if any((d.number or "").strip().upper() == number.upper() for d in q):
        raise HTTPException(409, [{"loc": ["body", "number"], "type": "value_error",
                                   "msg": "This number is already on another person's record"}])


def _status(d: EmployeeIdDocument, today: date) -> str:
    if d.expiry_date is None:
        return "no_expiry"
    left = (d.expiry_date - today).days
    return "expired" if left < 0 else "30" if left <= 30 else "60" if left <= 60 else "90" if left <= 90 else "ok"


def _mask(number: str | None) -> str | None:
    if not number:
        return None
    return number if len(number) <= 4 else "•" * (len(number) - 4) + number[-4:]


def _review(d: EmployeeIdDocument, today: date) -> dict:
    from app.services.vault import review_view
    return review_view(d, today)


def _doc_view(d: EmployeeIdDocument, today: date, full: bool, hidden: bool = False, can_reveal: bool = False) -> dict:
    return {"id": d.id, "employee_id": d.employee_id, "kind": d.kind, "label": ID_DOCUMENT_LABELS[d.kind],
            "number": None if hidden else d.number if full else _mask(d.number), "issuing_country": d.issuing_country,
            "can_reveal": bool(d.number and not full and not hidden and can_reveal),
            "issue_date": d.issue_date.isoformat() if d.issue_date else None,
            "expiry_date": d.expiry_date.isoformat() if d.expiry_date else None,
            "days_left": (d.expiry_date - today).days if d.expiry_date else None,
            "status": _status(d, today), "work_authorisation": d.kind in WORK_AUTH_KINDS,
            "notes": None if hidden else d.notes,
            **_review(d, today),                                                         # §77
            "restricted": bool(getattr(d, "restricted", False)), "hidden": hidden,       # Phase 5
            # Phase 14 D: HR's check and the file (the vault)
            "check": getattr(d, "status", "verified"), "reject_reason": getattr(d, "reject_reason", None),
            "source": getattr(d, "source", "hr"),
            "file": ({"name": d.file_name, "url": f"/api/vault/documents/{d.id}/file"}
                     if getattr(d, "file_stored", None) and not hidden else None)}


def _number_view(db: Session, user: Employee, d: EmployeeIdDocument) -> dict:
    """§66 phase 6: the number masked for all but the person; HR who may reveal it gets a Show button."""
    from app.services import field_security, vault
    own = d.employee_id == user.id
    hidden = vault.blocked(user, d)                                # Phase 5: a restricted document, listed only
    return _doc_view(d, date.today(), full=own, hidden=hidden,
                     can_reveal=not own and not hidden and field_security.may_reveal(db, user, "id_number", d.employee_id))


def _emp_or_404(db: Session, employee_id: int) -> Employee:
    emp = db.get(Employee, employee_id)
    if emp is None:
        raise HTTPException(404, "Employee not found")
    return emp


@router.get("/employees/{employee_id}/documents")
def list_documents(employee_id: int, db: Session = Depends(get_db),
                   current_user: Employee = Depends(get_current_user)):
    if current_user.role != "admin" and current_user.id != employee_id:
        raise HTTPException(403, "Access denied")
    _emp_or_404(db, employee_id)
    today = date.today()
    rows = (db.query(EmployeeIdDocument).filter(EmployeeIdDocument.employee_id == employee_id,
                                                EmployeeIdDocument.superseded == False)  # noqa: E712  (Phase 14 D)
            .order_by(EmployeeIdDocument.expiry_date.is_(None), EmployeeIdDocument.expiry_date).all())
    return [_number_view(db, current_user, d) for d in rows]


def _review_not_old(v, before=None) -> None:
    """§77: a new or changed review date at most a year back (an overdue one kept as it is may be older)."""
    if v is not None and v != before and v < date.today() - timedelta(days=366):
        raise HTTPException(422, [{"loc": ["body", "review_date"], "type": "value_error",
                                   "msg": "A review date between a year ago and 10 years from today"}])


@router.post("/employees/{employee_id}/documents", status_code=201)
def add_document(employee_id: int, payload: DocIn, request: Request, db: Session = Depends(get_db),
                 current_user: Employee = Depends(require_admin)):
    emp = _emp_or_404(db, employee_id)
    from app.services.field_security import looks_masked
    if looks_masked(payload.number):
        raise HTTPException(422, [{"loc": ["body", "number"], "type": "value_error", "msg": "Type the full number"}])
    _same_number(db, payload, emp.id)
    _review_not_old(payload.review_date)
    d = EmployeeIdDocument(employee_id=emp.id, **payload.model_dump(), created_by=current_user.id)
    from app.services.vault import apply_category_defaults
    apply_category_defaults(db, d)                                    # §77: restricted / review by category
    db.add(d)
    db.flush()
    from app.services.vault import replaces
    for o in (db.query(EmployeeIdDocument).filter(EmployeeIdDocument.employee_id == emp.id, EmployeeIdDocument.kind == d.kind,
                                                  EmployeeIdDocument.superseded == False).all()):  # noqa: E712
        if replaces(d, o) and o.expiry_date and d.expiry_date:      # the later expiry is the current one
            if o.expiry_date < d.expiry_date:
                o.superseded = True
            elif d.expiry_date < o.expiry_date:
                d.superseded = True                                  # an old one, added as history
    db.commit()
    db.refresh(d)
    log_action(db, "id_document_added", current_user.id, {"employee": emp.email, "kind": d.kind,
                                                         "expiry": str(d.expiry_date)},
               request=request, resource_type="employee", resource_id=emp.id)
    return _number_view(db, current_user, d)


def _doc_or_404(db: Session, doc_id: int, user: Employee | None = None,
                request: Request | None = None) -> EmployeeIdDocument:
    d = db.get(EmployeeIdDocument, doc_id)
    if d is None:
        raise HTTPException(404, "Document not found")
    from app.services import vault
    if user is not None and vault.blocked(user, d):               # Phase 5: not edited or deleted by HR without the switch
        vault.refuse_restricted(db, user, {"kind": d.kind, "employee_id": d.employee_id, "document_id": d.id}, request)
    return d


@router.put("/documents/{doc_id}")
def update_document(doc_id: int, payload: DocIn, request: Request, db: Session = Depends(get_db),
                    current_user: Employee = Depends(require_admin)):
    d = _doc_or_404(db, doc_id, current_user, request)
    from app.services.field_security import looks_masked
    data = payload.model_dump()
    if "review_date" not in payload.model_fields_set:   # §77: a client that does not send it keeps it
        data.pop("review_date")
    else:
        _review_not_old(data["review_date"], d.review_date)
    if looks_masked(data["number"]):                     # §66 phase 6: sent back masked = unchanged
        data.pop("number")
    else:
        _same_number(db, payload, d.employee_id, d.id)
    for k, v in data.items():
        setattr(d, k, v)
    db.commit()
    db.refresh(d)
    log_action(db, "id_document_updated", current_user.id, {"kind": d.kind, "expiry": str(d.expiry_date)},
               request=request, resource_type="employee", resource_id=d.employee_id)
    return _number_view(db, current_user, d)


@router.delete("/documents/{doc_id}", status_code=204)
def delete_document(doc_id: int, request: Request, db: Session = Depends(get_db),
                    current_user: Employee = Depends(require_admin)):
    d = _doc_or_404(db, doc_id, current_user, request)
    emp_id, kind = d.employee_id, d.kind
    db.delete(d)
    db.commit()
    log_action(db, "id_document_deleted", current_user.id, {"kind": kind}, request=request,
               resource_type="employee", resource_id=emp_id)
    return Response(status_code=204)


@router.get("/expiring")
def expiring(days: int = Query(90, ge=1, le=365), db: Session = Depends(get_db),
             _: Employee = Depends(require_admin)):
    """Documents of active staff that expire within `days`, or have expired."""
    today = date.today()
    rows = (db.query(EmployeeIdDocument, Employee)
            .join(Employee, Employee.id == EmployeeIdDocument.employee_id)
            .filter(Employee.is_active == True, EmployeeIdDocument.expiry_date.isnot(None),  # noqa: E712
                    EmployeeIdDocument.superseded == False, EmployeeIdDocument.status != "rejected",  # noqa: E712
                    EmployeeIdDocument.expiry_date <= today + timedelta(days=days))
            .order_by(EmployeeIdDocument.expiry_date).all())
    return [{**_doc_view(d, today, full=False), "employee_name": e.name, "employee_email": e.email}
            for d, e in rows]


def expired_work_permits(db: Session, employee_ids: list[int], on: date) -> dict[int, str]:
    """{employee_id: "Work permit expired 01 Oct 2026"} for those not authorised to work on `on`."""
    if not employee_ids:
        return {}
    out = {}
    for d in (db.query(EmployeeIdDocument)
              .filter(EmployeeIdDocument.employee_id.in_(employee_ids), EmployeeIdDocument.kind.in_(WORK_AUTH_KINDS),
                      EmployeeIdDocument.superseded == False, EmployeeIdDocument.status != "rejected",  # noqa: E712
                      EmployeeIdDocument.expiry_date.isnot(None), EmployeeIdDocument.expiry_date < on)):
        out.setdefault(d.employee_id, f"{ID_DOCUMENT_LABELS[d.kind]} expired {d.expiry_date:%d %b %Y}")
    return out
