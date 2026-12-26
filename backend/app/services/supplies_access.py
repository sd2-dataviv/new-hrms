"""
§76 (§66 phase 10): who may do what in Supplies, and the small helpers every supplies service shares.

  roles(db, user)            storekeeper stores and buyer companies (module on), HR by role after narrowing
  perms(db, user)            {"supplies.desk"} for storekeepers, buyers and HR with the module on somewhere
  store_for_work(...)        a store this person keeps (404 otherwise)
  store_for_read(...)        a store they keep, buy for, or (HR) look after
  need_buyer(...)            a company this person buys for
  catalogue_writer(...)      a buyer of the company, or HR who may change things
  settings_of(entity)        adjustment limit, overstock months, default lead time (legal_entities.rules)

Storekeepers, buyers, managers and employees are not HR: their rows are found here with skip_scope and an explicit
store or company; HR's queries keep HR's company scope (org_scope).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import ROUND_CEILING, ROUND_HALF_UP, Decimal
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.models.employee import Employee
from app.models.location import Location
from app.models.org import LegalEntity
from app.models.supplies import SupplyStaff, SupplyStore

MODULE = "supplies"
ZERO = Decimal("0")
LIMITS = {"INR": 5000, "AED": 250, "SAR": 250, "QAR": 250, "KWD": 25, "BHD": 25, "OMR": 25}
OVERSTOCK_MONTHS = 3
LEAD_DAYS = 7


# ─────────────────────────────────────────────────────────────── numbers and time

def dec(v) -> Decimal:
    if isinstance(v, Decimal):
        return v
    return Decimal(str(v)) if v not in (None, "") else ZERO


def q3(v) -> Decimal:
    return dec(v).quantize(Decimal("0.001"), ROUND_HALF_UP)


def q4(v) -> Decimal:
    return dec(v).quantize(Decimal("0.0001"), ROUND_HALF_UP)


def money(v, currency: str | None) -> Decimal:
    from app.services.gulf_payroll import money_dp
    return dec(v).quantize(Decimal(1).scaleb(-money_dp(currency)), ROUND_HALF_UP)


def up_to_pack(qty, pack) -> Decimal:
    """qty rounded up to a whole number of packs (pack 0 or empty: whole units)."""
    qty, pack = dec(qty), dec(pack) if dec(pack) > 0 else Decimal(1)
    if qty <= 0:
        return ZERO
    return q3((qty / pack).to_integral_value(ROUND_CEILING) * pack)


def num(v) -> float | None:
    """A Decimal for JSON (None stays None)."""
    return float(v) if v is not None else None


def utc_now() -> datetime:
    return datetime.utcnow().replace(microsecond=0)


def iso(v) -> str | None:
    if v is None:
        return None
    return v.isoformat() + ("Z" if isinstance(v, datetime) else "")


def local_today(entity: LegalEntity | None) -> date:
    tz = ZoneInfo((entity.timezone if entity is not None and entity.timezone else None) or "Asia/Kolkata")
    return datetime.now(tz).date()


def month_start(d: date) -> date:
    return d.replace(day=1)


def add_months(d: date, n: int) -> date:
    y, m = divmod(d.month - 1 + n, 12)
    return date(d.year + y, m + 1, 1)


# ─────────────────────────────────────────────────────────────── errors

def err(field_name: str, msg: str) -> HTTPException:
    return HTTPException(422, [{"loc": ["body", field_name], "type": "value_error", "msg": msg}])


def conflict(code: str, msg: str) -> AppError:
    return AppError(409, msg, code=code)


def forbidden(code: str, msg: str) -> AppError:
    return AppError(403, msg, code=code)


def q(db: Session, *entities):
    """Supplies people are not HR: their rows are found by store or company here, not by HR's scope."""
    return db.query(*entities).execution_options(skip_scope=True)


# ─────────────────────────────────────────────────────────────── companies and stores

def entity(db: Session, entity_id: int | None) -> LegalEntity | None:
    return q(db, LegalEntity).filter(LegalEntity.id == entity_id).first() if entity_id else None


def module_on(e: LegalEntity | None) -> bool:
    from app.services import company_kind
    return e is not None and e.is_active and MODULE not in company_kind.off_of(e)


def store_entity_ids(db: Session, store_ids) -> dict[int, int | None]:
    """{store id: its company id} (a site with no company: the default company)."""
    ids = {i for i in store_ids if i}
    if not ids:
        return {}
    from app.services.org_scope import default_entity
    rows = (q(db, SupplyStore.id, Location.entity_id).join(Location, Location.id == SupplyStore.location_id)
            .filter(SupplyStore.id.in_(ids)).all())
    fallback = None
    out = {}
    for sid, eid in rows:
        if eid is None and fallback is None:
            d = default_entity(db)
            fallback = d.id if d else None
        out[sid] = eid or fallback
    return out


def entity_of_store(db: Session, store: SupplyStore) -> LegalEntity | None:
    return entity(db, store_entity_ids(db, [store.id]).get(store.id))


def employee_entity(db: Session, user: Employee) -> LegalEntity | None:
    from app.services import org_scope
    return org_scope.entity_of(db, user) or org_scope.default_entity(db)


def settings_of(e: LegalEntity | None) -> dict:
    saved = ((e.rules or {}).get("supplies") or {}) if e is not None else {}
    cur = (e.currency if e is not None else None) or "INR"
    return {"adjust_limit": float(saved.get("adjust_limit", LIMITS.get(cur, LIMITS["INR"]))),
            "overstock_months": int(saved.get("overstock_months", OVERSTOCK_MONTHS)),
            "default_lead_days": int(saved.get("default_lead_days", LEAD_DAYS))}


# ─────────────────────────────────────────────────────────────── roles

@dataclass
class Roles:
    stores: set = field(default_factory=set)        # storekeeper of these stores
    buyer_of: set = field(default_factory=set)      # buyer for these companies
    hr: bool = False
    hr_change: bool = False

    @property
    def staff(self) -> bool:
        return bool(self.stores or self.buyer_of)


def is_hr(user: Employee) -> bool:
    return getattr(user, "role", None) == "admin"


def hr_can_change(user: Employee) -> bool:
    from app.core.permissions import hr_role_of
    return is_hr(user) and hr_role_of(user) != "auditor"


def roles(db: Session, user: Employee) -> Roles:
    rows = q(db, SupplyStaff).filter(SupplyStaff.employee_id == user.id).all()
    r = Roles(hr=is_hr(user), hr_change=hr_can_change(user))
    if not rows:
        return r
    store_ids = {x.store_id for x in rows if x.role == "storekeeper" and x.store_id}
    live = {s.id for s in q(db, SupplyStore).filter(SupplyStore.id.in_(store_ids or [-1]),
                                                     SupplyStore.is_active == True)}  # noqa: E712
    ents = store_entity_ids(db, live)
    on = {eid: module_on(entity(db, eid)) for eid in set(ents.values()) | {x.entity_id for x in rows if x.entity_id}}
    r.stores = {sid for sid in live if on.get(ents.get(sid))}
    r.buyer_of = {x.entity_id for x in rows if x.role == "buyer" and x.entity_id and on.get(x.entity_id)}
    return r


def perms(db: Session, user: Employee) -> set[str]:
    """For current_permissions: the desk for storekeepers, buyers, and HR with the module on where they look."""
    try:
        r = roles(db, user)
        if r.staff:
            return {"supplies.desk"}
        if r.hr:
            from app.services import company_kind
            if MODULE not in company_kind.off_for(db, user):
                return {"supplies.desk"}
    except Exception:  # noqa: BLE001  (tables not there yet): the menu simply leaves it out
        db.rollback()
    return set()


def store_for_work(db: Session, user: Employee, store_id: int, r: Roles | None = None) -> SupplyStore:
    r = r or roles(db, user)
    if store_id not in r.stores:
        raise HTTPException(404, "Store not found")
    return q(db, SupplyStore).filter(SupplyStore.id == store_id).first()


def store_for_read(db: Session, user: Employee, store_id: int, r: Roles | None = None) -> SupplyStore:
    r = r or roles(db, user)
    if store_id in r.stores:
        return q(db, SupplyStore).filter(SupplyStore.id == store_id).first()
    if r.buyer_of:
        s = q(db, SupplyStore).filter(SupplyStore.id == store_id).first()
        if s is not None and store_entity_ids(db, [s.id]).get(s.id) in r.buyer_of:
            return s
    if r.hr:
        s = db.query(SupplyStore).filter(SupplyStore.id == store_id).first()      # HR's company scope applies
        if s is not None:
            return s
    raise HTTPException(404, "Store not found")


def readable_store_ids(db: Session, user: Employee, r: Roles | None = None) -> set[int]:
    """Every store this person may read: their own, their companies', or (HR) those in scope."""
    r = r or roles(db, user)
    out = set(r.stores)
    if r.buyer_of:
        all_ids = [s for (s,) in q(db, SupplyStore.id)]
        out |= {sid for sid, eid in store_entity_ids(db, all_ids).items() if eid in r.buyer_of}
    if r.hr:
        out |= {s for (s,) in db.query(SupplyStore.id)}                            # scoped for HR
    return out


def readable_entity_ids(db: Session, user: Employee, r: Roles | None = None) -> set[int]:
    r = r or roles(db, user)
    out = set(r.buyer_of) | set(store_entity_ids(db, r.stores).values())
    if r.hr:
        out |= {e for (e,) in db.query(LegalEntity.id).filter(LegalEntity.is_active == True)}  # noqa: E712
    return {e for e in out if e}


def need_buyer(db: Session, user: Employee, entity_id: int | None, r: Roles | None = None) -> LegalEntity:
    r = r or roles(db, user)
    if not entity_id or entity_id not in r.buyer_of:
        raise forbidden("not_a_buyer", "Only a buyer (Procurement / Finance) of this company can do this")
    return entity(db, entity_id)


def catalogue_writer(db: Session, user: Employee, entity_id: int | None, r: Roles | None = None) -> LegalEntity:
    """A buyer of the company, or HR who may change things and looks after it."""
    r = r or roles(db, user)
    if entity_id and entity_id in r.buyer_of:
        return entity(db, entity_id)
    if r.hr_change and entity_id:
        e = db.query(LegalEntity).filter(LegalEntity.id == entity_id).first()      # HR's scope applies
        if e is not None:
            return e
    raise forbidden("not_a_buyer", "Only a buyer of this company or HR can change the catalogue")


def catalogue_reader(db: Session, user: Employee, entity_id: int | None, r: Roles | None = None) -> LegalEntity:
    r = r or roles(db, user)
    if entity_id and entity_id in readable_entity_ids(db, user, r):
        return entity(db, entity_id)
    raise HTTPException(404, "Company not found")


# ─────────────────────────────────────────────────────────────── people to tell

def _active_ids(db: Session, ids) -> list[int]:
    ids = {i for i in ids if i}
    if not ids:
        return []
    return [i for (i,) in q(db, Employee.id).filter(Employee.id.in_(ids), Employee.is_active == True)]  # noqa: E712


def storekeepers_of(db: Session, store_id: int) -> list[int]:
    return _active_ids(db, [x for (x,) in q(db, SupplyStaff.employee_id).filter(
        SupplyStaff.role == "storekeeper", SupplyStaff.store_id == store_id)])


def buyers_of(db: Session, entity_id: int | None) -> list[int]:
    if not entity_id:
        return []
    return _active_ids(db, [x for (x,) in q(db, SupplyStaff.employee_id).filter(
        SupplyStaff.role == "buyer", SupplyStaff.entity_id == entity_id)])


def tell(db: Session, ids, title: str, message: str, link: str, by: int | None = None) -> None:
    """In-app notices (committed by the caller's next commit)."""
    from app.services.notification_service import notify
    for pid in {i for i in ids if i and i != by}:
        notify(db, pid, title=title[:200], message=message, category="task", link=link, created_by=by, commit=False)


def names(db: Session, ids) -> dict[int, str]:
    ids = {i for i in ids if i}
    return {i: n for i, n in q(db, Employee.id, Employee.name).filter(Employee.id.in_(ids))} if ids else {}
