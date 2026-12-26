"""
§76 (§66 phase 10): the catalogue (buyers and HR) and the setup (HR): stores, roles, company settings.

  categories / save_category / default_categories      shared by every company
  suppliers / save_supplier, items / save_item / copy_items   per company; an item in use is never deleted, and
                                                       not switched off while open requests or orders hold it
  setup_view / save_store / grant / revoke / save_settings     HR, within HR's company scope
Roles (owner, decision 2): a storekeeper per store, a buyer per company, never both in one company; HR never gives
a role to themselves.
"""
from __future__ import annotations

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models.department import Department
from app.models.employee import Employee
from app.models.location import Location
from app.models.org import LegalEntity
from app.models.supplies import (DEFAULT_CATEGORIES, UNITS, SupplyAdjustment, SupplyCategory, SupplyItem, SupplyLedger,
                                 SupplyOrder, SupplyOrderLine, SupplyRequest, SupplyRequestLine, SupplyStaff,
                                 SupplyStore, SupplySupplier)
from app.services import supplies_access as acc
from app.services import supplies_stock as stock
from app.services.audit_service import log_action
from app.services.supplies_access import conflict, dec, err, num, q, q3, q4


def _audit(db: Session, user: Employee, action: str, details: dict, request=None, rtype="supply_setup", rid=None):
    log_action(db, action, user.id, details, request=request, resource_type=rtype, resource_id=rid)


# ─────────────────────────────────────────────────────────────── categories

def categories(db: Session) -> list[dict]:
    return [{"id": c.id, "name": c.name, "sort": c.sort, "is_active": c.is_active}
            for c in q(db, SupplyCategory).order_by(SupplyCategory.sort, SupplyCategory.name)]


def _may_edit_categories(db: Session, user: Employee) -> None:
    r = acc.roles(db, user)
    if not (r.buyer_of or r.hr_change):
        raise acc.forbidden("not_a_buyer", "Only a buyer or HR changes the categories")


def save_category(db: Session, user: Employee, cid: int | None, data: dict, request=None) -> dict:
    _may_edit_categories(db, user)
    c = q(db, SupplyCategory).filter(SupplyCategory.id == cid).first() if cid else SupplyCategory()
    if c is None:
        raise HTTPException(404, "Category not found")
    if "name" in data:
        name = (data["name"] or "").strip()
        if not name:
            raise err("name", "Give the category a name")
        if q(db, SupplyCategory).filter(SupplyCategory.name == name, SupplyCategory.id != (cid or 0)).first():
            raise conflict("code_exists", f"A category {name} is there already")
        c.name = name[:60]
    for k in ("sort", "is_active"):
        if k in data and data[k] is not None:
            setattr(c, k, data[k])
    if cid is None:
        db.add(c)
    db.commit()
    _audit(db, user, "supply_category_saved", {"category_id": c.id, "name": c.name}, request, rid=c.id)
    return {"id": c.id, "name": c.name, "sort": c.sort, "is_active": c.is_active}


def default_categories(db: Session, user: Employee, request=None) -> list[dict]:
    _may_edit_categories(db, user)
    have = {c.name.lower() for c in q(db, SupplyCategory)}
    added = [n for n in DEFAULT_CATEGORIES if n.lower() not in have]
    for i, n in enumerate(added):
        db.add(SupplyCategory(name=n, sort=(i + 1) * 10))
    db.commit()
    if added:
        _audit(db, user, "supply_category_saved", {"defaults": added}, request)
    return categories(db)


# ─────────────────────────────────────────────────────────────── suppliers

def supplier_view(s: SupplySupplier) -> dict:
    return {"id": s.id, "entity_id": s.entity_id, "name": s.name, "contact": s.contact, "email": s.email,
            "phone": s.phone, "lead_time_days": s.lead_time_days, "is_active": s.is_active}


def suppliers(db: Session, user: Employee, entity_id: int) -> list[dict]:
    acc.catalogue_reader(db, user, entity_id)
    return [supplier_view(s) for s in q(db, SupplySupplier).filter(SupplySupplier.entity_id == entity_id)
            .order_by(SupplySupplier.name)]


def save_supplier(db: Session, user: Employee, sid: int | None, data: dict, request=None) -> dict:
    if sid:
        s = q(db, SupplySupplier).filter(SupplySupplier.id == sid).first()
        if s is None:
            raise HTTPException(404, "Supplier not found")
        acc.catalogue_writer(db, user, s.entity_id)
    else:
        ent = acc.catalogue_writer(db, user, data.get("entity_id"))
        s = SupplySupplier(entity_id=ent.id)
    if "name" in data:
        name = (data["name"] or "").strip()
        if not name:
            raise err("name", "Give the supplier a name")
        clash = q(db, SupplySupplier).filter(SupplySupplier.entity_id == s.entity_id, SupplySupplier.name == name,
                                             SupplySupplier.id != (sid or 0)).first()
        if clash:
            raise conflict("code_exists", f"A supplier {name} is there already")
        s.name = name[:120]
    elif not sid:
        raise err("name", "Give the supplier a name")
    for k, n in (("contact", 120), ("email", 200), ("phone", 40)):
        if k in data:
            setattr(s, k, (data[k] or "").strip()[:n] or None)
    if data.get("lead_time_days") is not None:
        if not 0 <= int(data["lead_time_days"]) <= 365:
            raise err("lead_time_days", "Between 0 and 365 days")
        s.lead_time_days = int(data["lead_time_days"])
    if data.get("is_active") is not None:
        s.is_active = bool(data["is_active"])
    if not sid:
        db.add(s)
    db.commit()
    _audit(db, user, "supply_supplier_saved", {"supplier_id": s.id, "name": s.name, "new": not sid}, request,
           "supply_supplier", s.id)
    return supplier_view(s)


# ─────────────────────────────────────────────────────────────── items

def item_view(i: SupplyItem, cats: dict, sups: dict) -> dict:
    return {"id": i.id, "entity_id": i.entity_id, "code": i.code, "name": i.name, "category_id": i.category_id,
            "category": cats.get(i.category_id), "unit": i.unit, "pack_size": num(i.pack_size), "price": num(i.price),
            "supplier_id": i.supplier_id, "supplier": sups.get(i.supplier_id), "lead_time_days": i.lead_time_days,
            "requestable": i.requestable, "max_per_request": num(i.max_per_request), "is_active": i.is_active}


def items(db: Session, user: Employee, entity_id: int, text: str | None = None, active: bool | None = None) -> list[dict]:
    acc.catalogue_reader(db, user, entity_id)
    qry = q(db, SupplyItem).filter(SupplyItem.entity_id == entity_id)
    if text:
        like = f"%{text.strip()[:60]}%"
        qry = qry.filter((SupplyItem.name.ilike(like)) | (SupplyItem.code.ilike(like)))
    if active is not None:
        qry = qry.filter(SupplyItem.is_active == active)
    rows = qry.order_by(SupplyItem.name).limit(2000).all()
    cats = {c.id: c.name for c in q(db, SupplyCategory)}
    sups = {s.id: s.name for s in q(db, SupplySupplier).filter(SupplySupplier.entity_id == entity_id)}
    return [item_view(i, cats, sups) for i in rows]


def _in_use(db: Session, item_id: int) -> list[str]:
    out = []
    n = (q(db, SupplyRequestLine).join(SupplyRequest, SupplyRequest.id == SupplyRequestLine.request_id)
         .filter(SupplyRequestLine.item_id == item_id, SupplyRequestLine.status == "open",
                 SupplyRequest.status.in_(("submitted", "approved", "partly_issued"))).count())
    if n:
        out.append(f"{n} open request line(s)")
    m = (q(db, SupplyOrderLine).join(SupplyOrder, SupplyOrder.id == SupplyOrderLine.order_id)
         .filter(SupplyOrderLine.item_id == item_id, SupplyOrder.status.in_(("suggested", "approved", "part_received")))
         .count())
    if m:
        out.append(f"{m} open order line(s)")
    w = q(db, SupplyAdjustment).filter(SupplyAdjustment.item_id == item_id, SupplyAdjustment.status == "waiting").count()
    if w:
        out.append(f"{w} adjustment(s) waiting")
    return out


def save_item(db: Session, user: Employee, iid: int | None, data: dict, request=None) -> dict:
    if iid:
        it = q(db, SupplyItem).filter(SupplyItem.id == iid).first()
        if it is None:
            raise HTTPException(404, "Item not found")
        acc.catalogue_writer(db, user, it.entity_id)
        before = item_view(it, {}, {})
    else:
        ent = acc.catalogue_writer(db, user, data.get("entity_id"))
        it, before = SupplyItem(entity_id=ent.id, created_by=user.id), None
        for k in ("code", "name"):
            if not (data.get(k) or "").strip():
                raise err(k, "Required")
    if "code" in data:
        code = (data["code"] or "").strip().upper()
        if not code:
            raise err("code", "Required")
        if q(db, SupplyItem).filter(SupplyItem.entity_id == it.entity_id, SupplyItem.code == code,
                                    SupplyItem.id != (iid or 0)).first():
            raise conflict("code_exists", f"Code {code} is used by another item")
        it.code = code[:30]
    if "name" in data:
        name = (data["name"] or "").strip()
        if not name:
            raise err("name", "Required")
        it.name = name[:120]
    if "unit" in data and data["unit"] is not None:
        if data["unit"] not in UNITS:
            raise err("unit", "Choose a unit from the list")
        it.unit = data["unit"]
    if "category_id" in data:
        cid = data["category_id"]
        if cid and not q(db, SupplyCategory).filter(SupplyCategory.id == cid).first():
            raise err("category_id", "Choose a category")
        it.category_id = cid or None
    if "supplier_id" in data:
        sid = data["supplier_id"]
        if sid and not q(db, SupplySupplier).filter(SupplySupplier.id == sid, SupplySupplier.entity_id == it.entity_id).first():
            raise err("supplier_id", "Choose a supplier of this company")
        it.supplier_id = sid or None
    for k in ("pack_size", "price", "max_per_request"):
        if k in data:
            v = data[k]
            if v is None:
                if k == "max_per_request":
                    it.max_per_request = None
                continue
            if dec(v) < 0 or (k == "pack_size" and dec(v) <= 0):
                raise err(k, "Must be more than 0" if k == "pack_size" else "Can't be below 0")
            setattr(it, k, q4(v) if k == "price" else q3(v))
    if "lead_time_days" in data:
        v = data["lead_time_days"]
        if v is not None and not 0 <= int(v) <= 365:
            raise err("lead_time_days", "Between 0 and 365 days")
        it.lead_time_days = int(v) if v is not None else None
    if data.get("requestable") is not None:
        it.requestable = bool(data["requestable"])
    if data.get("is_active") is not None:
        if not data["is_active"] and iid and it.is_active:
            busy = _in_use(db, it.id)
            if busy:
                raise conflict("item_in_use", f"{it.name} still has {', '.join(busy)}: finish them first")
        it.is_active = bool(data["is_active"])
    if not iid:
        db.add(it)
    db.commit()
    _audit(db, user, "supply_item_saved", {"item_id": it.id, "code": it.code, "before": before,
                                           "after": item_view(it, {}, {})}, request, "supply_item", it.id)
    cats = {c.id: c.name for c in q(db, SupplyCategory).filter(SupplyCategory.id == it.category_id)}
    sups = {s.id: s.name for s in q(db, SupplySupplier).filter(SupplySupplier.id == it.supplier_id)}
    return item_view(it, cats, sups)


def copy_items(db: Session, user: Employee, from_entity: int, to_entity: int, request=None) -> dict:
    """Another company's items into this one (codes, names, units, packs, categories; no prices or suppliers)."""
    acc.catalogue_reader(db, user, from_entity)
    acc.catalogue_writer(db, user, to_entity)
    if from_entity == to_entity:
        raise err("from_entity_id", "Choose another company")
    have = {c for (c,) in q(db, SupplyItem.code).filter(SupplyItem.entity_id == to_entity)}
    added = 0
    for it in q(db, SupplyItem).filter(SupplyItem.entity_id == from_entity, SupplyItem.is_active == True):  # noqa: E712
        if it.code in have:
            continue
        db.add(SupplyItem(entity_id=to_entity, code=it.code, name=it.name, category_id=it.category_id, unit=it.unit,
                          pack_size=it.pack_size, price=0, requestable=it.requestable,
                          max_per_request=it.max_per_request, created_by=user.id))
        added += 1
    db.commit()
    _audit(db, user, "supply_item_saved", {"copied_from": from_entity, "to": to_entity, "added": added}, request)
    return {"added": added}


# ─────────────────────────────────────────────────────────────── setup (HR)

def _hr(user: Employee, change: bool = True) -> None:
    if not acc.is_hr(user) or (change and not acc.hr_can_change(user)):
        raise HTTPException(403, "Only HR does this")


def store_view(s: SupplyStore, sites: dict, depts: dict, ents: dict) -> dict:
    return {"id": s.id, "location_id": s.location_id, "site": sites.get(s.location_id), "name": s.name,
            "code": s.code, "department_id": s.department_id, "department": depts.get(s.department_id),
            "is_default": s.is_default, "is_active": s.is_active, "entity_id": ents.get(s.id)}


def setup_view(db: Session, user: Employee) -> dict:
    _hr(user, change=False)
    stores = db.query(SupplyStore).order_by(SupplyStore.name).all()                   # HR's scope applies
    sites = {loc.id: (loc.name, loc.entity_id) for loc in db.query(Location).filter(Location.is_active == True)}  # noqa: E712
    ents = acc.store_entity_ids(db, [s.id for s in stores])
    depts = {d.id: d.name for d in q(db, Department).filter(Department.is_active == True)}  # noqa: E712
    staff = db.query(SupplyStaff).all()                                                # scoped by employee for HR
    people = {i: (n, a) for i, n, a in q(db, Employee.id, Employee.name, Employee.is_active)
              .filter(Employee.id.in_({x.employee_id for x in staff} or [-1]))}
    companies = db.query(LegalEntity).filter(LegalEntity.is_active == True).order_by(LegalEntity.name).all()  # noqa: E712
    snames = {s.id: s.name for s in stores}
    return {"stores": [store_view(s, {k: v[0] for k, v in sites.items()}, depts, ents) for s in stores],
            "staff": [{"id": x.id, "employee_id": x.employee_id, "name": people.get(x.employee_id, (None, False))[0],
                       "active": people.get(x.employee_id, (None, False))[1], "role": x.role,
                       "store_id": x.store_id, "store": snames.get(x.store_id), "entity_id": x.entity_id,
                       "granted_at": acc.iso(x.granted_at)} for x in staff],
            "sites": [{"id": k, "name": v[0], "entity_id": v[1]} for k, v in sorted(sites.items(), key=lambda x: x[1][0])],
            "departments": [{"id": k, "name": v} for k, v in sorted(depts.items(), key=lambda x: x[1].lower())],
            "companies": [{"id": e.id, "name": e.name, "currency": e.currency, "module_on": acc.module_on(e),
                           "settings": acc.settings_of(e)} for e in companies],
            "units": list(UNITS)}


def _store_busy(db: Session, store_id: int) -> list[str]:
    out = []
    if any(qty != 0 for qty, _ in stock.balances(db, store_id).values()):
        out.append("stock on hand (transfer it first)")
    if q(db, SupplyRequest).filter(SupplyRequest.store_id == store_id,
                                   SupplyRequest.status.in_(("submitted", "approved", "partly_issued"))).count():
        out.append("open requests")
    if q(db, SupplyOrder).filter(SupplyOrder.store_id == store_id,
                                 SupplyOrder.status.in_(("suggested", "approved", "part_received"))).count():
        out.append("open orders")
    if q(db, SupplyAdjustment).filter(SupplyAdjustment.store_id == store_id, SupplyAdjustment.status == "waiting").count():
        out.append("adjustments waiting")
    return out


def save_store(db: Session, user: Employee, sid: int | None, data: dict, request=None) -> dict:
    _hr(user)
    if sid:
        s = db.query(SupplyStore).filter(SupplyStore.id == sid).first()               # scoped for HR
        if s is None:
            raise HTTPException(404, "Store not found")
    else:
        s = SupplyStore(created_by=user.id, is_active=True, is_default=False)
        if not data.get("location_id") or not (data.get("name") or "").strip():
            raise err("name", "A site and a name")
    if data.get("location_id") is not None and data["location_id"] != s.location_id:
        if sid and (q(db, SupplyRequest).filter(SupplyRequest.store_id == sid).first()
                    or q(db, SupplyLedger.id).filter(SupplyLedger.store_id == sid).first()):
            raise conflict("store_in_use", "This store has history: make a new store at the other site")
        loc = db.query(Location).filter(Location.id == data["location_id"], Location.is_active == True).first()  # noqa: E712
        if loc is None:
            raise err("location_id", "Choose an active site you look after")
        s.location_id = loc.id
    if "name" in data and data["name"] is not None:
        name = data["name"].strip()
        if not name:
            raise err("name", "Give the store a name")
        if q(db, SupplyStore).filter(SupplyStore.location_id == s.location_id, SupplyStore.name == name,
                                     SupplyStore.id != (sid or 0)).first():
            raise conflict("code_exists", f"This site has a store called {name} already")
        s.name = name[:100]
    if "code" in data:
        s.code = (data["code"] or "").strip()[:20] or None
    if "department_id" in data:
        did = data["department_id"]
        if did and not q(db, Department).filter(Department.id == did, Department.is_active == True).first():  # noqa: E712
            raise err("department_id", "Choose an active department")
        s.department_id = did or None
    if data.get("is_active") is not None and not data["is_active"] and s.is_active and sid:
        busy = _store_busy(db, sid)
        if busy:
            raise conflict("store_in_use", f"The store still has {', '.join(busy)}")
        s.is_active, s.is_default = False, False
    elif data.get("is_active"):
        s.is_active = True
    if data.get("is_default") is not None:
        if data["is_default"]:
            for other in q(db, SupplyStore).filter(SupplyStore.location_id == s.location_id,
                                                   SupplyStore.is_default == True, SupplyStore.id != (sid or 0)):  # noqa: E712
                other.is_default = False
            db.flush()
        s.is_default = bool(data["is_default"]) and s.is_active
    if not sid:
        db.add(s)
    db.commit()
    _audit(db, user, "supply_store_saved", {"store_id": s.id, "name": s.name, "site_id": s.location_id,
                                            "active": s.is_active, "default": s.is_default}, request, rid=s.id)
    sites = {loc.id: loc.name for loc in q(db, Location).filter(Location.id == s.location_id)}
    depts = {d.id: d.name for d in q(db, Department).filter(Department.id == s.department_id)}
    return store_view(s, sites, depts, acc.store_entity_ids(db, [s.id]))


def grant(db: Session, user: Employee, data: dict, request=None) -> dict:
    _hr(user)
    emp = db.query(Employee).filter(Employee.id == data.get("employee_id")).first()   # scoped for HR
    if emp is None or not emp.is_active:
        raise err("employee_id", "Choose an active person you look after")
    if emp.id == user.id:
        raise HTTPException(403, "Another HR person gives you a supplies role")
    role = data.get("role")
    if role == "storekeeper":
        store = db.query(SupplyStore).filter(SupplyStore.id == data.get("store_id"), SupplyStore.is_active == True).first()  # noqa: E712
        if store is None:
            raise err("store_id", "Choose an active store you look after")
        eid = acc.store_entity_ids(db, [store.id])[store.id]
        if q(db, SupplyStaff).filter(SupplyStaff.employee_id == emp.id, SupplyStaff.role == "buyer",
                                     SupplyStaff.entity_id == eid).first():
            raise conflict("role_conflict", f"{emp.name} is a buyer for this company: one person is not both")
        row = q(db, SupplyStaff).filter(SupplyStaff.employee_id == emp.id, SupplyStaff.store_id == store.id).first()
        if row is None:
            row = SupplyStaff(employee_id=emp.id, role="storekeeper", store_id=store.id)
        where = {"store_id": store.id}
    elif role == "buyer":
        ent = db.query(LegalEntity).filter(LegalEntity.id == data.get("entity_id"), LegalEntity.is_active == True).first()  # noqa: E712
        if ent is None:
            raise err("entity_id", "Choose a company you look after")
        theirs = [x.store_id for x in q(db, SupplyStaff).filter(SupplyStaff.employee_id == emp.id,
                                                                SupplyStaff.role == "storekeeper")]
        if ent.id in set(acc.store_entity_ids(db, theirs).values()):
            raise conflict("role_conflict", f"{emp.name} keeps a store of this company: one person is not both")
        row = q(db, SupplyStaff).filter(SupplyStaff.employee_id == emp.id, SupplyStaff.entity_id == ent.id).first()
        if row is None:
            row = SupplyStaff(employee_id=emp.id, role="buyer", entity_id=ent.id)
        where = {"entity_id": ent.id}
    else:
        raise err("role", "Storekeeper or buyer")
    new = row.id is None
    row.granted_by, row.granted_at = user.id, acc.utc_now()
    if new:
        db.add(row)
    db.commit()
    _audit(db, user, "supply_staff_granted", {"employee_id": emp.id, "name": emp.name, "role": role, **where},
           request, rid=row.id)
    return {"id": row.id, "employee_id": emp.id, "name": emp.name, "role": role, **where}


def revoke(db: Session, user: Employee, staff_id: int, request=None) -> None:
    _hr(user)
    row = db.query(SupplyStaff).filter(SupplyStaff.id == staff_id).first()             # scoped by employee
    if row is None:
        raise HTTPException(404, "Role not found")
    details = {"employee_id": row.employee_id, "role": row.role, "store_id": row.store_id, "entity_id": row.entity_id}
    db.delete(row)
    db.commit()
    _audit(db, user, "supply_staff_revoked", details, request, rid=staff_id)


def save_settings(db: Session, user: Employee, entity_id: int, data: dict, request=None) -> dict:
    _hr(user)
    ent = db.query(LegalEntity).filter(LegalEntity.id == entity_id).first()           # scoped for HR
    if ent is None:
        raise HTTPException(404, "Company not found")
    before = acc.settings_of(ent)
    cur = dict(before)
    if data.get("adjust_limit") is not None:
        if dec(data["adjust_limit"]) < 0:
            raise err("adjust_limit", "Can't be below 0")
        cur["adjust_limit"] = float(dec(data["adjust_limit"]))
    if data.get("overstock_months") is not None:
        if not 1 <= int(data["overstock_months"]) <= 24:
            raise err("overstock_months", "Between 1 and 24 months")
        cur["overstock_months"] = int(data["overstock_months"])
    if data.get("default_lead_days") is not None:
        if not 0 <= int(data["default_lead_days"]) <= 365:
            raise err("default_lead_days", "Between 0 and 365 days")
        cur["default_lead_days"] = int(data["default_lead_days"])
    ent.rules = {**(ent.rules or {}), "supplies": cur}
    db.commit()
    _audit(db, user, "supply_settings_saved", {"entity_id": ent.id, "before": before, "after": cur}, request,
           rid=ent.id)
    return {"entity_id": ent.id, **cur}


def me(db: Session, user: Employee) -> dict:
    from app.services import supplies_requests
    r = acc.roles(db, user)
    ent = acc.employee_entity(db, user)
    readable = acc.readable_store_ids(db, user, r) if (r.staff or r.hr) else set()
    rows = q(db, SupplyStore).filter(SupplyStore.id.in_(readable or [-1])).order_by(SupplyStore.name).all()
    ents = acc.store_entity_ids(db, [s.id for s in rows])
    try:
        dflt = supplies_requests.default_store(db, user, ent).id if acc.module_on(ent) else None
    except HTTPException:
        dflt = None
    companies = {e.id: e for e in q(db, LegalEntity).filter(LegalEntity.id.in_(acc.readable_entity_ids(db, user, r) or [-1]))}
    manager = bool(q(db, Employee.id).filter(Employee.reporting_manager_id == user.id,
                                              Employee.is_active == True).first())  # noqa: E712
    return {"module_on": acc.module_on(ent), "default_store_id": dflt, "storekeeper_of": sorted(r.stores),
            "buyer_of": sorted(r.buyer_of), "hr": r.hr, "hr_change": r.hr_change, "manager": manager,
            "stores": [{"id": s.id, "name": s.name, "entity_id": ents.get(s.id), "mine": s.id in r.stores}
                       for s in rows],
            "companies": [{"id": e.id, "name": e.name, "currency": e.currency, "settings": acc.settings_of(e)}
                          for e in sorted(companies.values(), key=lambda x: x.name)],
            "departments": [{"id": d.id, "name": d.name} for d in q(db, Department).filter(Department.is_active == True)  # noqa: E712
                            .order_by(Department.name)] if (r.staff or r.hr) else []}
