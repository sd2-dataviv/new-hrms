"""
Phase 14 C: assets register.

  GET  /assets/meta                     categories (with owners for HR), statuses, conditions
  GET  /assets/mine                     what I hold
  GET  /assets?q&category_id&status&location_id&holder_id&soon=1   the register (HR: all; owners: their categories)
  GET  /assets/alerts                   warranty / AMC ending soon, held by leavers, not acknowledged
  GET  /assets/report                   by category (count, cost, book value, statuses) and by holder
  GET  /assets/labels.pdf?ids=1,2,3     QR labels (A4, 3 × 8)
  PUT  /assets/categories/{id}          HR: name, prefix, life_years, owners, active   POST /assets/categories
  POST /assets                          add one        GET / PUT /assets/{id}
  POST /assets/{id}/assign              {employee_id, expected_return, note}
  POST /assets/{id}/acknowledge         the holder: "I have received it"
  POST /assets/{id}/return              {condition, to: stock|repair|retired, note}
  POST /assets/{id}/repair              {vendor, note}      /repair-back {cost, condition, note}
  POST /assets/{id}/retire              {note}              /lost {note}      /found {note}
  PUT  /assets/{id}/exit-charge         HR: {amount (null = book value, 0 = waive), note}
"""
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Header, Request, Response
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.core.dependencies import get_current_user, require_admin
from app.models.asset import CONDITIONS, STATUSES, Asset, AssetCategory
from app.models.employee import Employee
from app.services import assets as svc
from app.services.audit_service import log_action

router = APIRouter(prefix="/assets", tags=["Assets"])


class AssetIn(BaseModel):
    category_id: Optional[int] = None
    tag: Optional[str] = Field(None, max_length=30)
    name: Optional[str] = Field(None, max_length=120)
    serial: Optional[str] = Field(None, max_length=80)
    location_id: Optional[int] = None
    purchase_date: Optional[str] = None
    cost: Optional[float] = None
    supplier: Optional[str] = Field(None, max_length=120)
    invoice_no: Optional[str] = Field(None, max_length=60)
    warranty_end: Optional[str] = None
    amc_end: Optional[str] = None
    condition: Optional[str] = None
    notes: Optional[str] = Field(None, max_length=500)


class AssignIn(BaseModel):
    employee_id: int
    expected_return: Optional[str] = None
    note: Optional[str] = Field(None, max_length=300)


class ReturnIn(BaseModel):
    condition: str
    to: Literal["stock", "repair", "retired"] = "stock"
    note: Optional[str] = Field(None, max_length=300)


class NoteIn(BaseModel):
    note: Optional[str] = Field(None, max_length=300)


class RepairIn(BaseModel):
    vendor: Optional[str] = Field(None, max_length=120)
    note: Optional[str] = Field(None, max_length=300)


class RepairBackIn(BaseModel):
    cost: Optional[float] = None
    condition: str = "good"
    note: Optional[str] = Field(None, max_length=300)


class ChargeIn(BaseModel):
    amount: Optional[float] = None
    note: Optional[str] = Field(None, max_length=200)


class CategoryIn(BaseModel):
    name: Optional[str] = Field(None, max_length=60)
    prefix: Optional[str] = Field(None, max_length=8)
    life_years: Optional[float] = None
    owners: Optional[list[int]] = None
    is_active: Optional[bool] = None


def _asset(db: Session, user: Employee, asset_id: int) -> Asset:
    a = db.query(Asset).filter(Asset.id == asset_id).first()       # scoped HR: their sites' assets
    if a is None or not (a.holder_id == user.id or svc.can_manage(user, a.category)):
        raise HTTPException(404, "Asset not found")
    return a


def _full(db: Session, a: Asset, user: Employee) -> dict:
    return svc.view(db, a, user, full=True)


@router.get("/meta")
def meta(db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    cats = svc.categories(db)
    return {"categories": [{"id": c.id, "name": c.name, "prefix": c.prefix, "life_years": c.life_years,
                            "is_active": c.is_active, "manage": svc.can_manage(current_user, c),
                            **({"owners": c.owners or []} if current_user.role == "admin" else {})} for c in cats],
            "statuses": svc.LABELS, "conditions": {"new": "New", "good": "Good", "fair": "Fair", "damaged": "Damaged"},
            "manager": bool(svc.managed_ids(db, current_user))}


@router.get("/mine")
def mine(db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    return [svc.view(db, a, current_user, full=True) for a in svc.held_by(db, current_user.id)]


@router.get("/to-hand-over")
def to_hand_over(db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    """48 B5: the stock this person may hand over in a journey step."""
    return [svc.view(db, a) for a in svc.to_hand(db, current_user)]


@router.get("/people")
def people(q: Optional[str] = None, db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    """Who an asset can be handed to (any asset manager, not only HR): active people, by name or code."""
    if not svc.managed_ids(db, current_user):
        raise HTTPException(403, "Only HR or an asset category's owners")
    qry = db.query(Employee).filter(Employee.is_active == True)  # noqa: E712
    if q and q.strip():
        like = f"%{q.strip()}%"
        qry = qry.filter(or_(Employee.name.ilike(like), Employee.employee_code.ilike(like)))
    return [{"id": e.id, "name": e.name, "employee_code": e.employee_code, "designation": e.designation,
             "department": e.department, "location_id": e.location_id, "is_active": True}
            for e in qry.order_by(Employee.name).limit(2000)]


@router.get("/sites")
def sites(db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    from app.models.location import Location
    if not svc.managed_ids(db, current_user):
        raise HTTPException(403, "Only HR or an asset category's owners")
    return [{"id": l.id, "name": l.name} for l in db.query(Location).filter(Location.is_active == True)  # noqa: E712
            .order_by(Location.name)]


REGISTER_CAP = 2000


@router.get("")
def register(response: Response, q: Optional[str] = None, category_id: Optional[int] = None, status: Optional[str] = None,
             location_id: Optional[int] = None, holder_id: Optional[int] = None, soon: bool = False,
             db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    ids = svc.managed_ids(db, current_user)
    if not ids:
        raise HTTPException(403, "Only HR or an asset category's owners")
    qry = db.query(Asset).filter(Asset.category_id.in_(ids))
    if category_id:
        qry = qry.filter(Asset.category_id == category_id)
    if status:
        qry = qry.filter(Asset.status.in_([s for s in status.split(",") if s in STATUSES] or ["-"]))
    if location_id:
        qry = qry.filter(Asset.location_id == location_id)
    if holder_id:
        qry = qry.filter(Asset.holder_id == holder_id)
    if q and q.strip():
        like = f"%{q.strip()}%"
        qry = qry.outerjoin(Employee, Employee.id == Asset.holder_id).filter(or_(
            Asset.tag.ilike(like), Asset.name.ilike(like), Asset.serial.ilike(like), Employee.name.ilike(like),
            Employee.employee_code.ilike(like)))
    if soon:                                                # in SQL, before the cap
        from datetime import date, timedelta
        lim = date.today() + timedelta(days=svc.SOON_DAYS)
        qry = qry.filter(or_(Asset.warranty_end <= lim, Asset.amc_end <= lim))
    response.headers["X-Total-Count"] = str(qry.order_by(None).count())
    return [svc.view(db, a) for a in qry.order_by(Asset.tag).limit(REGISTER_CAP)]


@router.get("/alerts")
def alerts(db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    if not svc.managed_ids(db, current_user):
        raise HTTPException(403, "Only HR or an asset category's owners")
    return svc.alerts(db, current_user)


@router.get("/report")
def report(db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    if not svc.managed_ids(db, current_user):
        raise HTTPException(403, "Only HR or an asset category's owners")
    from app.services import org_scope
    out = svc.report(db, current_user)
    if out["currency"] is None and not out["totals"]:          # no money yet: the company's currency
        out["currency"] = getattr(org_scope.default_entity(db), "currency", None) or "INR"
    return out


@router.get("/labels.pdf")
def labels(ids: str, db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    try:
        wanted = [int(x) for x in ids.split(",") if x.strip()][:480]
    except ValueError:
        raise HTTPException(422, [{"loc": ["query", "ids"], "msg": "Asset ids, comma separated", "type": "value_error"}]) from None
    rows = [a for a in db.query(Asset).filter(Asset.id.in_(wanted or [-1])).order_by(Asset.tag)
            if svc.can_manage(current_user, a.category)]
    from app.services import org_scope
    ent = org_scope.default_entity(db)
    data = svc.labels_pdf(rows, getattr(ent, "name", None) or "Company", settings.PUBLIC_APP_URL or None)
    return Response(data, media_type="application/pdf", headers={"Content-Disposition": 'attachment; filename="asset-labels.pdf"'})


@router.post("/categories", status_code=201)
def create_category(payload: CategoryIn, request: Request, db: Session = Depends(get_db),
                    current_user: Employee = Depends(require_admin)):
    name, prefix = (payload.name or "").strip(), (payload.prefix or "").strip().upper()
    if len(name) < 2:
        raise svc._err("name", "A name, e.g. Printer")
    from sqlalchemy import func
    if db.query(AssetCategory.id).filter(func.lower(AssetCategory.name) == name.lower()).first():
        raise svc._err("name", f"{name} already exists")
    c = AssetCategory(name=name[:60], prefix=prefix or name[:3].upper(), life_years=3, owners=[], sort=50)
    db.add(c)
    _apply_category(db, c, payload)
    db.commit()
    log_action(db, "asset_category_created", current_user.id, {"name": c.name}, request=request,
               resource_type="asset_category", resource_id=c.id)
    return {"id": c.id, "name": c.name, "prefix": c.prefix, "life_years": c.life_years, "owners": c.owners, "is_active": c.is_active}


def _apply_category(db: Session, c: AssetCategory, p: CategoryIn) -> None:
    import re
    if p.prefix is not None:
        pre = p.prefix.strip().upper()
        if not re.fullmatch(r"[A-Z0-9]{2,8}", pre):
            raise svc._err("prefix", "2 to 8 letters or digits, e.g. LAP")
        c.prefix = pre
    if p.name is not None and len(p.name.strip()) >= 2:
        name = p.name.strip()[:60]
        from sqlalchemy import func
        if db.query(AssetCategory.id).filter(func.lower(AssetCategory.name) == name.lower(),
                                             AssetCategory.id != (c.id or -1)).first():
            raise svc._err("name", f"{name} already exists")
        c.name = name
    if p.life_years is not None:
        if not 0 <= p.life_years <= 50:
            raise svc._err("life_years", "0 (not depreciated) to 50 years")
        c.life_years = p.life_years
    if p.owners is not None:
        ok = []
        for i in p.owners:
            e = db.get(Employee, i)
            if e is None or not e.is_active:
                raise svc._err("owners", f"Unknown person: {i}")
            ok.append(e.id)
        c.owners = sorted(set(ok))
    if p.is_active is not None:
        c.is_active = p.is_active


@router.put("/categories/{category_id}")
def update_category(category_id: int, payload: CategoryIn, request: Request, db: Session = Depends(get_db),
                    current_user: Employee = Depends(require_admin)):
    c = db.get(AssetCategory, category_id)
    if c is None:
        raise HTTPException(404, "Category not found")
    _apply_category(db, c, payload)
    db.commit()
    log_action(db, "asset_category_changed", current_user.id, payload.model_dump(exclude_none=True), request=request,
               resource_type="asset_category", resource_id=c.id)
    return {"id": c.id, "name": c.name, "prefix": c.prefix, "life_years": c.life_years, "owners": c.owners, "is_active": c.is_active}


@router.post("", status_code=201)
def add(payload: AssetIn, request: Request, db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    a = svc.create(db, current_user, payload.model_dump(exclude_unset=True))
    log_action(db, "asset_added", current_user.id, {"tag": a.tag, "name": a.name}, request=request,
               resource_type="asset", resource_id=a.id)
    return _full(db, a, current_user)


@router.get("/{asset_id}")
def get_asset(asset_id: int, db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    return _full(db, _asset(db, current_user, asset_id), current_user)


@router.put("/{asset_id}")
def edit(asset_id: int, payload: AssetIn, request: Request, db: Session = Depends(get_db),
         if_match: Optional[str] = Header(None, alias="If-Match"), current_user: Employee = Depends(get_current_user)):
    a = _asset(db, current_user, asset_id)
    if isinstance(if_match, str) and a.updated_at and if_match.strip('"') != a.updated_at.isoformat():
        from app.core.errors import AppError
        raise AppError(412, f"{a.tag} was changed by someone else after you opened it. Reload and try again.",
                       code="edit_conflict")
    svc.update(db, current_user, a, payload.model_dump(exclude_unset=True))
    log_action(db, "asset_changed", current_user.id, {"tag": a.tag}, request=request, resource_type="asset", resource_id=a.id)
    return _full(db, a, current_user)


def _act(db, current_user, asset_id, request, action, fn, **details):
    a = _asset(db, current_user, asset_id)
    fn(a)
    log_action(db, f"asset_{action}", current_user.id, {"tag": a.tag, **details}, request=request,
               resource_type="asset", resource_id=a.id)
    db.refresh(a)
    return _full(db, a, current_user)


@router.post("/{asset_id}/assign")
def assign(asset_id: int, payload: AssignIn, request: Request, db: Session = Depends(get_db),
           current_user: Employee = Depends(get_current_user)):
    return _act(db, current_user, asset_id, request, "assigned",
                lambda a: svc.assign(db, current_user, a, payload.employee_id, payload.expected_return, payload.note),
                employee_id=payload.employee_id)


@router.post("/{asset_id}/acknowledge")
def acknowledge(asset_id: int, request: Request, db: Session = Depends(get_db), current_user: Employee = Depends(get_current_user)):
    return _act(db, current_user, asset_id, request, "acknowledged", lambda a: svc.acknowledge(db, current_user, a))


@router.post("/{asset_id}/return")
def take_back(asset_id: int, payload: ReturnIn, request: Request, db: Session = Depends(get_db),
              current_user: Employee = Depends(get_current_user)):
    return _act(db, current_user, asset_id, request, "returned",
                lambda a: svc.return_(db, current_user, a, payload.condition, payload.to, payload.note),
                condition=payload.condition, to=payload.to)


@router.post("/{asset_id}/repair")
def repair(asset_id: int, payload: RepairIn, request: Request, db: Session = Depends(get_db),
           current_user: Employee = Depends(get_current_user)):
    return _act(db, current_user, asset_id, request, "repair", lambda a: svc.repair(db, current_user, a, payload.vendor, payload.note))


@router.post("/{asset_id}/repair-back")
def repair_back(asset_id: int, payload: RepairBackIn, request: Request, db: Session = Depends(get_db),
                current_user: Employee = Depends(get_current_user)):
    return _act(db, current_user, asset_id, request, "repair_back",
                lambda a: svc.repair_back(db, current_user, a, payload.cost, payload.condition, payload.note), cost=payload.cost)


@router.post("/{asset_id}/retire")
def retire(asset_id: int, payload: NoteIn, request: Request, db: Session = Depends(get_db),
           current_user: Employee = Depends(get_current_user)):
    return _act(db, current_user, asset_id, request, "retired", lambda a: svc.retire(db, current_user, a, payload.note))


@router.post("/{asset_id}/lost")
def lost(asset_id: int, payload: NoteIn, request: Request, db: Session = Depends(get_db),
         current_user: Employee = Depends(get_current_user)):
    return _act(db, current_user, asset_id, request, "lost", lambda a: svc.report_lost(db, current_user, a, payload.note))


@router.post("/{asset_id}/found")
def found(asset_id: int, payload: NoteIn, request: Request, db: Session = Depends(get_db),
          current_user: Employee = Depends(get_current_user)):
    return _act(db, current_user, asset_id, request, "found", lambda a: svc.found(db, current_user, a, payload.note))


@router.put("/{asset_id}/exit-charge")
def exit_charge(asset_id: int, payload: ChargeIn, request: Request, db: Session = Depends(get_db),
                current_user: Employee = Depends(require_admin)):
    return _act(db, current_user, asset_id, request, "exit_charge",
                lambda a: svc.set_exit_charge(db, current_user, a, payload.amount, payload.note), amount=payload.amount)
