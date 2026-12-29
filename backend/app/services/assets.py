"""
Phase 14 C: assets register.

  book_value(a, as_of)       cost less straight-line depreciation over the category's life (monthly, never < 0)
  create / update            the register (tag auto from the category's prefix when not given)
  assign → acknowledge       HR or the category's owners hand it over; the person taps "I have received it"
  return / repair / retire / lost / found
  settlement_items(...)      at exit: an asset still held becomes an F&F charge (book value, or HR's amount)
  run_daily(...)             warranty / AMC ending within 30 days, assets held by people who left,
                             acknowledgements outstanding (2 days: the person; 4 days: the managers)
  labels_pdf(...)            A4 sheet of labels with a QR code (segno) that opens the asset
  import_check / import_apply  the "assets" kind of the bulk importer
"""
from __future__ import annotations

import io
import math
import re
from datetime import date, datetime, timedelta

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models.asset import CONDITIONS, STATUSES, Asset, AssetCategory, AssetMovement
from app.models.employee import Employee

DEFAULT_CATEGORIES = [("Laptop", "LAP", 3, 1), ("Desktop", "DSK", 4, 2), ("Phone", "PHN", 2, 3), ("SIM card", "SIM", 0, 4),
                      ("Tablet", "TAB", 3, 5), ("Tool / equipment", "TOL", 5, 6), ("Vehicle", "VEH", 8, 7),
                      ("Uniform set", "UNI", 1, 8), ("Access card", "ACC", 0, 9), ("Other", "OTH", 3, 10),
                      ("Parking pass", "PRK", 0, 11), ("Workspace", "WSP", 0, 12)]     # §80: lot / space, building / desk
LABELS = {"in_stock": "In stock", "assigned": "Assigned", "in_repair": "In repair", "retired": "Retired", "lost": "Lost"}
TAG = re.compile(r"^[A-Z0-9][A-Z0-9-]{1,29}$")
SOON_DAYS = 30


def _err(field: str, msg: str) -> HTTPException:
    return HTTPException(422, [{"loc": ["body", field], "msg": msg, "type": "value_error"}])


def ensure_defaults(db: Session) -> None:
    if db.query(AssetCategory.id).first() is None:
        for n, p, y, s in DEFAULT_CATEGORIES:
            db.add(AssetCategory(name=n, prefix=p, life_years=y, owners=[], sort=s, is_active=True))
        db.commit()


def categories(db: Session) -> list[AssetCategory]:
    ensure_defaults(db)
    return db.query(AssetCategory).order_by(AssetCategory.sort, AssetCategory.id).all()


def can_manage(user: Employee, cat: AssetCategory) -> bool:
    return user.role == "admin" or user.id in [int(i) for i in (cat.owners or [])]


# 48 B5: the starter categories a journey owner (IT, Admin, Stores) hands over; a company's own go by name
HANDS = {"it": ("laptop", "desktop", "phone", "sim card", "tablet"),
         "admin": ("access card", "vehicle", "parking pass", "workspace"),
         "stores": ("tool / equipment", "uniform set")}


def may_hand(db: Session, user: Employee, a: Asset) -> bool:
    """Whoever manages the category, or the site's journey owner for it."""
    if can_manage(user, a.category):
        return True
    from app.models.journey import JourneyOwner
    name = a.category.name.strip().lower()
    return any(name in HANDS.get(o.owner, ()) and (o.location_id is None or a.location_id in (None, o.location_id))
               for o in db.query(JourneyOwner).filter(JourneyOwner.person_id == user.id))


def to_hand(db: Session, user: Employee) -> list[Asset]:
    """What is in stock that this person may hand over in a journey step."""
    return [a for a in db.query(Asset).filter(Asset.status == "in_stock").order_by(Asset.tag).limit(5000)
            if may_hand(db, user, a)][:2000]


def managed_ids(db: Session, user: Employee) -> list[int]:
    return [c.id for c in categories(db) if can_manage(user, c)]


def _manage(user: Employee, a: Asset) -> None:
    if not can_manage(user, a.category):
        raise HTTPException(403, f"Only HR or the {a.category.name} owners manage this asset")


# ─────────────────────────────────────────────────────────────── book value

def book_value(a: Asset, as_of: date | None = None) -> float | None:
    if a.cost is None:
        return None
    life = float(a.category.life_years or 0)
    if life <= 0 or a.purchase_date is None:
        return round(float(a.cost), 2)
    as_of = as_of or date.today()
    months = (as_of.year - a.purchase_date.year) * 12 + (as_of.month - a.purchase_date.month)
    if as_of.day < a.purchase_date.day:
        months -= 1
    months = max(0, months)
    return round(max(0.0, float(a.cost) * (1 - months / (life * 12))), 2)


# ─────────────────────────────────────────────────────────────── the register

def _move(db: Session, a: Asset, kind: str, by: Employee | None, **kw) -> None:
    db.add(AssetMovement(asset_id=a.id, kind=kind, by_id=by.id if by else None, **kw))


def next_tag(db: Session, cat: AssetCategory) -> str:
    prefix = f"{cat.prefix}-"
    n = 0
    for (tag,) in db.query(Asset.tag).filter(Asset.tag.like(f"{prefix}%")):
        m = re.fullmatch(rf"{re.escape(prefix)}(\d+)", tag)
        if m:
            n = max(n, int(m.group(1)))
    return f"{prefix}{n + 1:04d}"


def _date(v, field: str) -> date | None:
    if v in (None, ""):
        return None
    if isinstance(v, date):
        return v
    try:
        return date.fromisoformat(str(v)[:10])
    except ValueError:
        raise _err(field, "A date, YYYY-MM-DD") from None


def _values(db: Session, d: dict, a: Asset | None) -> dict:
    from app.models.location import Location
    v = {}
    if a is None or "category_id" in d:
        cat = db.get(AssetCategory, d.get("category_id")) if d.get("category_id") else None
        if cat is None or not cat.is_active:
            raise _err("category_id", "Choose what kind of asset it is")
        v["category"] = cat
    if a is None or "name" in d:
        name = str(d.get("name") or "").strip()
        if len(name) < 2:
            raise _err("name", "The model or a short description, e.g. Dell Latitude 5440")
        v["name"] = name[:120]
    if "serial" in d:
        v["serial"] = str(d.get("serial") or "").strip()[:80] or None
    if "location_id" in d:
        loc = db.get(Location, d["location_id"]) if d.get("location_id") else None
        if d.get("location_id") and loc is None:
            raise _err("location_id", "Not a site")
        v["location_id"] = loc.id if loc else None
    v["purchase_date"] = _date(d.get("purchase_date"), "purchase_date") if "purchase_date" in d else None
    if "purchase_date" in d and v["purchase_date"] and v["purchase_date"] > date.today():
        raise _err("purchase_date", "Not in the future")
    if "cost" in d:
        if d.get("cost") in (None, ""):
            v["cost"] = None
        else:
            try:
                v["cost"] = round(float(d["cost"]), 2)
            except (TypeError, ValueError):
                raise _err("cost", "An amount") from None
            if not 0 <= v["cost"] <= 100_000_000:
                raise _err("cost", "0 to 10 crore")
    for f in ("warranty_end", "amc_end"):
        if f in d:
            v[f] = _date(d.get(f), f)
    for f, n in (("supplier", 120), ("invoice_no", 60), ("notes", 500)):
        if f in d:
            v[f] = str(d.get(f) or "").strip()[:n] or None
    if "condition" in d and d.get("condition"):
        if d["condition"] not in CONDITIONS:
            raise _err("condition", "New, good, fair or damaged")
        v["condition"] = d["condition"]
    bought = v["purchase_date"] if "purchase_date" in d else (a.purchase_date if a is not None else None)
    for f, label in (("warranty_end", "The warranty"), ("amc_end", "The AMC")):
        end = v[f] if f in d else (getattr(a, f) if a is not None else None)
        if bought and end and end < bought:
            raise _err(f, f"{label} can't end before the purchase date ({bought:%d %b %Y})")
    if "purchase_date" not in d:
        v.pop("purchase_date")
    return v


def _check_unique(db: Session, a: Asset | None, cat: AssetCategory, serial: str | None, tag: str | None) -> None:
    if serial:
        q = db.query(Asset.id).filter(Asset.category_id == cat.id, Asset.serial == serial)
        if a is not None:
            q = q.filter(Asset.id != a.id)
        if q.first():
            raise _err("serial", f"Another {cat.name.lower()} has serial {serial}")
    if tag:
        q = db.query(Asset.id).filter(Asset.tag == tag)
        if a is not None:
            q = q.filter(Asset.id != a.id)
        if q.first():
            raise _err("tag", f"Tag {tag} is already used")


def create(db: Session, user: Employee, d: dict) -> Asset:
    ensure_defaults(db)
    v = _values(db, d, None)
    cat = v.pop("category")
    if not can_manage(user, cat):
        raise HTTPException(403, f"Only HR or the {cat.name} owners add these")
    tag = str(d.get("tag") or "").strip().upper()
    if tag and not TAG.match(tag):
        raise _err("tag", "Letters, digits and dashes, e.g. LAP-0042")
    tag = tag or next_tag(db, cat)
    _check_unique(db, None, cat, v.get("serial"), tag)
    from app.models.location import Location
    from app.services import org_scope
    ent = org_scope.entity_of_location(db, db.get(Location, v["location_id"]) if v.get("location_id") else None)
    a = Asset(tag=tag, category_id=cat.id, status="in_stock", condition=v.pop("condition", None) or "new",
              currency=(getattr(ent, "currency", None) or "INR"), created_by=user.id, **v)
    a.category = cat
    db.add(a)
    db.flush()
    _move(db, a, "added", user, condition=a.condition, location_id=a.location_id)
    db.commit()
    return a


def update(db: Session, user: Employee, a: Asset, d: dict) -> Asset:
    _manage(user, a)
    if a.status == "retired":
        raise HTTPException(409, f"{a.tag} is retired: its record stays as it was")
    v = _values(db, d, a)
    cat = v.pop("category", None) or a.category
    if cat.id != a.category_id and not can_manage(user, cat):
        raise HTTPException(403, f"Only HR or the {cat.name} owners manage these")
    _check_unique(db, a, cat, v.get("serial", a.serial), None)
    changed = [k for k, x in v.items() if getattr(a, k) != x]
    for k, x in v.items():
        setattr(a, k, x)
    a.category_id, a.category = cat.id, cat
    if changed:
        _move(db, a, "edited", user, note=", ".join(changed)[:300])
    db.commit()
    return a


# ─────────────────────────────────────────────────────────────── movements

def _tell(db: Session, ids, title: str, message: str, link: str, by: int | None = None) -> None:
    from app.services.notification_service import notify
    for pid in {i for i in ids if i}:
        notify(db, pid, title=title, message=message, category="approval", link=link, created_by=by, commit=False)
    db.commit()


def _whatsapp(db: Session, emp: Employee, text: str) -> None:
    try:
        from app.services import messaging
        messaging.notify_employee(db, emp, "hr_message", message=text)
    except Exception:  # noqa: BLE001
        pass


def managers_of(db: Session, cat: AssetCategory) -> list[int]:
    owners = [int(i) for i in (cat.owners or [])]
    return owners or [e.id for e in db.query(Employee).filter(Employee.role == "admin", Employee.is_active == True)]  # noqa: E712


def assign(db: Session, user: Employee, a: Asset, person_id: int, expected_return=None, note: str | None = None,
           acknowledged: bool = False, step: bool = False) -> Asset:
    """step: from a journey step, which its owner (IT, Admin, Stores) may do for their own categories."""
    if not (step and may_hand(db, user, a)):
        _manage(user, a)
    if a.status != "in_stock":
        raise HTTPException(409, f"{a.tag} is {LABELS[a.status].lower()}: only an asset in stock can be handed over")
    kept = reserved_for(db, a.id)
    if kept is not None:
        raise HTTPException(409, f"{a.tag} is kept for a joiner ({kept.journey.candidate.name if kept.journey.candidate else 'Day 1'})")
    p = db.get(Employee, person_id) if person_id else None
    if p is None or not p.is_active:
        raise _err("employee_id", "Choose an active person")
    er = _date(expected_return, "expected_return")
    if er and er < date.today():
        raise _err("expected_return", "Not in the past")
    now = datetime.utcnow()
    a.status, a.holder_id, a.holder, a.assigned_at, a.expected_return = "assigned", p.id, p, now, er
    a.acknowledged_at = now if acknowledged else None
    a.exit_charge = a.exit_charge_note = None
    _move(db, a, "assigned", user, person_id=p.id, condition=a.condition, note=(note or "").strip()[:300] or None)
    if acknowledged:
        _move(db, a, "acknowledged", user, person_id=p.id, note="Recorded as received (import)")
    db.commit()
    if not acknowledged:
        _tell(db, [p.id], f"{a.category.name} handed to you", f"{a.tag} {a.name}. Tap \"I have received it\" in My assets.",
              "/my-assets", user.id)
        _whatsapp(db, p, f"you have been given {a.tag} ({a.name}). Please confirm in the app under My assets.")
    return a


def reserved_for(db: Session, asset_id: int, skip_task_id: int | None = None):
    """The open onboarding task (a joiner not hired yet) this asset is kept for, or None."""
    from app.models.journey import Journey, JourneyTask
    for t in (db.query(JourneyTask).join(Journey).filter(Journey.status != "cancelled", Journey.employee_id.is_(None),
                                                         JourneyTask.type == "issue_asset", JourneyTask.status == "done")):
        ev = t.evidence or {}
        if ev.get("issue_on_day_1") and ev.get("asset_id") == asset_id and t.id != skip_task_id:
            return t
    return None


def reserve_check(db: Session, user: Employee, a: Asset, task_id: int) -> None:
    """Before Day 1: the asset is kept for the joiner (handed over when they are hired)."""
    if not may_hand(db, user, a):
        _manage(user, a)
    if a.status != "in_stock":
        raise HTTPException(409, f"{a.tag} is {LABELS[a.status].lower()}: only an asset in stock can be kept for a joiner")
    if reserved_for(db, a.id, task_id) is not None:
        raise HTTPException(409, f"{a.tag} is already kept for another joiner")


def acknowledge(db: Session, user: Employee, a: Asset) -> Asset:
    if a.holder_id != user.id or a.status != "assigned":
        raise HTTPException(409, "This asset is not waiting for you")
    if a.acknowledged_at:
        raise HTTPException(409, "You already confirmed it")
    a.acknowledged_at = datetime.utcnow()
    _move(db, a, "acknowledged", user, person_id=user.id)
    db.commit()
    return a


def return_(db: Session, user: Employee, a: Asset, condition: str, to: str = "stock", note: str | None = None) -> Asset:
    _manage(user, a)
    if a.status not in ("assigned", "lost"):
        raise HTTPException(409, f"{a.tag} is {LABELS[a.status].lower()}: nothing to take back")
    if condition not in CONDITIONS:
        raise _err("condition", "New, good, fair or damaged")
    if to not in ("stock", "repair", "retired"):
        raise _err("to", "Back to stock, to repair, or retire it")
    note = (note or "").strip()
    if condition == "damaged" and len(note) < 3:
        raise _err("note", "Say what is damaged")
    if to == "retired" and len(note) < 3:
        raise _err("note", "Say why it is retired")
    who = a.holder_id
    a.condition = condition
    a.status = {"stock": "in_stock", "repair": "in_repair", "retired": "retired"}[to]
    a.holder_id = a.holder = None
    a.assigned_at = a.acknowledged_at = a.expected_return = None
    a.exit_charge = a.exit_charge_note = None
    _move(db, a, "returned", user, person_id=who, condition=condition, note=note[:300] or None)
    if to == "repair":
        _move(db, a, "repair_out", user, note="Sent to repair on return")
    if to == "retired":
        _move(db, a, "retired", user, note=note[:300])
    db.commit()
    return a


def repair(db: Session, user: Employee, a: Asset, vendor: str | None, note: str | None) -> Asset:
    _manage(user, a)
    if a.status != "in_stock":
        raise HTTPException(409, "Only an asset in stock goes to repair (take it back first)")
    a.status = "in_repair"
    _move(db, a, "repair_out", user, vendor=(vendor or "").strip()[:120] or None, note=(note or "").strip()[:300] or None)
    db.commit()
    return a


def repair_back(db: Session, user: Employee, a: Asset, cost, condition: str, note: str | None) -> Asset:
    _manage(user, a)
    if a.status != "in_repair":
        raise HTTPException(409, "This asset is not in repair")
    if condition not in CONDITIONS:
        raise _err("condition", "New, good, fair or damaged")
    c = None
    if cost not in (None, ""):
        try:
            c = round(float(cost), 2)
        except (TypeError, ValueError):
            raise _err("cost", "An amount") from None
        if c < 0:
            raise _err("cost", "Not below 0")
    a.status, a.condition = "in_stock", condition
    _move(db, a, "repair_back", user, cost=c, condition=condition, note=(note or "").strip()[:300] or None)
    db.commit()
    return a


def retire(db: Session, user: Employee, a: Asset, note: str | None) -> Asset:
    _manage(user, a)
    if a.status not in ("in_stock", "in_repair"):
        raise HTTPException(409, "Take it back first: only an asset in stock or in repair can be retired")
    note = (note or "").strip()
    if len(note) < 3:
        raise _err("note", "Say why: sold, scrapped, beyond repair, ...")
    a.status = "retired"
    _move(db, a, "retired", user, note=note[:300])
    db.commit()
    return a


def report_lost(db: Session, user: Employee, a: Asset, note: str | None) -> Asset:
    mine = a.holder_id == user.id
    if not (mine or can_manage(user, a.category)):
        raise HTTPException(404, "Asset not found")
    if a.status not in ("assigned", "in_stock"):
        raise HTTPException(409, f"{a.tag} is {LABELS[a.status].lower()}")
    note = (note or "").strip()
    if len(note) < 3:
        raise _err("note", "Say what happened, where and when")
    a.status = "lost"
    _move(db, a, "lost", user, person_id=a.holder_id, note=note[:300])
    db.commit()
    if mine:
        _tell(db, managers_of(db, a.category), f"{a.tag} reported lost", f"{user.name}: {note[:140]}", f"/asset-register/{a.id}", user.id)
    return a


def found(db: Session, user: Employee, a: Asset, note: str | None) -> Asset:
    _manage(user, a)
    if a.status != "lost":
        raise HTTPException(409, "This asset is not lost")
    a.status = "assigned" if a.holder_id else "in_stock"
    _move(db, a, "found", user, person_id=a.holder_id, note=(note or "").strip()[:300] or None)
    db.commit()
    return a


def set_exit_charge(db: Session, user: Employee, a: Asset, amount, note: str | None) -> Asset:
    if user.role != "admin":
        raise HTTPException(403, "HR sets an exit charge")
    if a.holder_id is None:
        raise HTTPException(409, "No one holds this asset")
    note = (note or "").strip()
    if amount in (None, ""):
        a.exit_charge, a.exit_charge_note = None, None            # back to the book value
    else:
        try:
            x = round(float(amount), 2)
        except (TypeError, ValueError):
            raise _err("amount", "An amount (0 waives it)") from None
        if not math.isfinite(x) or x < 0:
            raise _err("amount", "Not below 0")
        if x > 100_000_000:
            raise _err("amount", "At most 10 crore")
        bv = book_value(a) or 0.0
        if x < bv - 0.004 and len(note) < 3:
            raise _err("note", "Say why it is less than the book value")
        a.exit_charge, a.exit_charge_note = x, note[:200] or None
    _move(db, a, "charge", user, person_id=a.holder_id, cost=a.exit_charge, note=note[:300] or "Back to the book value")
    db.commit()
    return a


# ─────────────────────────────────────────────────────────────── exit

def held_by(db: Session, employee_id: int) -> list[Asset]:
    return (db.query(Asset).filter(Asset.holder_id == employee_id, Asset.status.in_(("assigned", "lost")))
            .order_by(Asset.tag).all())


def settlement_items(db: Session, employee_id: int) -> list[dict]:
    out = []
    for a in held_by(db, employee_id):
        charge = a.exit_charge if a.exit_charge is not None else (book_value(a) or 0.0)
        if charge <= 0:
            continue
        detail = (f"Set by HR: {a.exit_charge_note}" if a.exit_charge is not None and a.exit_charge_note
                  else f"Book value (cost {a.cost:,.2f}, {a.category.life_years:g} years)" if a.cost is not None else "Set by HR")
        out.append({"code": f"asset:{a.id}", "label": f"{a.category.name} not returned: {a.tag} {a.name}"[:120],
                    "amount": -round(charge, 2), "detail": detail})
    return out


def settle_with_fnf(db: Session, items: list[dict]) -> None:
    """The full & final is approved: assets charged in it are written off as lost (the caller commits)."""
    for i in items:
        code = str(i.get("code") or "")
        if code.startswith("asset:"):
            a = db.get(Asset, int(code.split(":")[1]))
            if a is not None and a.status in ("assigned", "lost"):
                a.status = "lost"
                _move(db, a, "charge", None, person_id=a.holder_id, cost=-float(i.get("amount") or 0),
                      note="Charged in the full & final settlement")


# ─────────────────────────────────────────────────────────────── alerts

def alerts(db: Session, user: Employee, today: date | None = None) -> dict:
    today = today or date.today()
    mine = managed_ids(db, user)
    q = db.query(Asset).filter(Asset.category_id.in_(mine or [-1]), Asset.status != "retired")
    soon = today + timedelta(days=SOON_DAYS)
    rows = q.all()
    return {
        "warranty": [view(db, a) for a in rows if a.warranty_end and today <= a.warranty_end <= soon],
        "amc": [view(db, a) for a in rows if a.amc_end and today <= a.amc_end <= soon],
        "leavers": [view(db, a) for a in rows if a.status in ("assigned", "lost") and a.holder is not None
                    and not a.holder.is_active],
        "unacknowledged": [view(db, a) for a in rows if a.status == "assigned" and not a.acknowledged_at and a.assigned_at
                           and a.assigned_at < datetime.utcnow() - timedelta(days=2)],
    }


def run_daily(db: Session, now: datetime | None = None) -> dict:
    from app.models.workflow import ApprovalReminder
    now = now or datetime.utcnow()
    today = now.date()
    done = {(r.kind, r.item_id, r.level) for r in db.query(ApprovalReminder).filter(ApprovalReminder.kind.like("asset_%"))}
    out = {"sent": 0}

    def once(kind, a, level, ids, title, msg, link):
        if (kind, a.id, level) in done:
            return
        _tell(db, ids, title, msg, link)
        db.add(ApprovalReminder(kind=kind, item_id=a.id, level=level, sent_at=now))
        done.add((kind, a.id, level))
        out["sent"] += 1

    soon = today + timedelta(days=SOON_DAYS)
    for a in db.query(Asset).execution_options(skip_scope=True).filter(Asset.status != "retired").all():
        link = f"/asset-register/{a.id}"
        if a.warranty_end and today <= a.warranty_end <= soon:
            once("asset_warranty", a, 1, managers_of(db, a.category), f"Warranty ending: {a.tag}",
                 f"{a.name}: warranty ends {a.warranty_end:%d %b %Y}.", link)
        if a.amc_end and today <= a.amc_end <= soon:
            once("asset_amc", a, 1, managers_of(db, a.category), f"AMC ending: {a.tag}",
                 f"{a.name}: AMC ends {a.amc_end:%d %b %Y}.", link)
        if a.status in ("assigned", "lost") and a.holder is not None and not a.holder.is_active:
            once("asset_leaver", a, 1, managers_of(db, a.category), f"{a.tag} is with someone who left",
                 f"{a.holder.name} has left and still holds {a.name}.", link)
        if a.status == "assigned" and not a.acknowledged_at and a.assigned_at and a.holder is not None:
            if a.assigned_at < now - timedelta(days=2):
                once("asset_ack", a, 1, [a.holder_id], f"Please confirm {a.tag}",
                     f"Did you receive {a.name}? Tap \"I have received it\" in My assets.", "/my-assets")
            if a.assigned_at < now - timedelta(days=4):
                once("asset_ack", a, 2, managers_of(db, a.category), f"{a.tag} not confirmed",
                     f"{a.holder.name} has not confirmed receiving {a.name} (handed over {a.assigned_at:%d %b}).", link)
    db.commit()
    return out


# ─────────────────────────────────────────────────────────────── views, report, labels

def _iso(d) -> str | None:
    if d is None:
        return None
    return d.isoformat() + ("Z" if isinstance(d, datetime) else "")


def _person(e: Employee | None) -> dict | None:
    return {"id": e.id, "name": e.name, "employee_code": e.employee_code, "is_active": e.is_active} if e else None


def view(db: Session, a: Asset, user: Employee | None = None, full: bool = False) -> dict:
    bv = book_value(a)
    out = {"id": a.id, "tag": a.tag, "name": a.name, "serial": a.serial,
           "category": {"id": a.category.id, "name": a.category.name, "life_years": a.category.life_years},
           "location_id": a.location_id, "status": a.status, "status_label": LABELS[a.status], "condition": a.condition,
           "holder": _person(a.holder), "assigned_at": _iso(a.assigned_at), "acknowledged_at": _iso(a.acknowledged_at),
           "expected_return": _iso(a.expected_return), "purchase_date": _iso(a.purchase_date), "cost": a.cost,
           "currency": a.currency, "book_value": bv, "warranty_end": _iso(a.warranty_end), "amc_end": _iso(a.amc_end),
           "exit_charge": a.exit_charge, "exit_charge_note": a.exit_charge_note,
           "version": a.updated_at.isoformat() if a.updated_at else None}
    if not full:
        return out
    manage = user is not None and can_manage(user, a.category)
    out.update(supplier=a.supplier, invoice_no=a.invoice_no, notes=a.notes,
               history=[{"id": m.id, "kind": m.kind, "person": _person(m.person), "by": _person(m.by),
                         "condition": m.condition, "note": m.note, "cost": m.cost, "vendor": m.vendor,
                         "created_at": _iso(m.created_at)} for m in a.movements] if manage else [],
               can={"edit": manage, "assign": manage and a.status == "in_stock",
                    "acknowledge": user is not None and a.holder_id == user.id and a.status == "assigned" and not a.acknowledged_at,
                    "return": manage and a.status in ("assigned", "lost"), "repair": manage and a.status == "in_stock",
                    "repair_back": manage and a.status == "in_repair", "retire": manage and a.status in ("in_stock", "in_repair"),
                    "lost": a.status in ("assigned", "in_stock") and (manage or (user is not None and a.holder_id == user.id)),
                    "found": manage and a.status == "lost",
                    "exit_charge": user is not None and user.role == "admin" and a.holder_id is not None})
    return out


def report(db: Session, user: Employee) -> dict:
    rows = db.query(Asset).filter(Asset.category_id.in_(managed_ids(db, user) or [-1])).all()
    by_cat: dict[tuple, dict] = {}                         # money is never added across currencies
    for a in rows:
        cur = (a.currency or "INR").upper()
        g = by_cat.setdefault((a.category.name, cur), {"category": a.category.name, "currency": cur, "total": 0,
                                                        "cost": 0.0, "book_value": 0.0, **{s: 0 for s in STATUSES}})
        g["total"] += 1
        g[a.status] += 1
        if a.status not in ("retired", "lost"):
            g["cost"] += float(a.cost or 0)
            g["book_value"] += float(book_value(a) or 0)
    holders: dict[tuple, dict] = {}
    for a in rows:
        if a.holder is not None and a.status == "assigned":
            cur = (a.currency or "INR").upper()
            h = holders.setdefault((a.holder.id, cur), {"person": _person(a.holder), "currency": cur, "count": 0,
                                                        "book_value": 0.0})
            h["count"] += 1
            h["book_value"] += float(book_value(a) or 0)
    cats = sorted(by_cat.values(), key=lambda g: (g["category"], g["currency"]))
    totals: dict[str, dict] = {}
    for g in cats:
        g["cost"], g["book_value"] = round(g["cost"], 2), round(g["book_value"], 2)
        t = totals.setdefault(g["currency"], {"currency": g["currency"], "cost": 0.0, "book_value": 0.0})
        t["cost"], t["book_value"] = round(t["cost"] + g["cost"], 2), round(t["book_value"] + g["book_value"], 2)
    for h in holders.values():
        h["book_value"] = round(h["book_value"], 2)
    tot = sorted(totals.values(), key=lambda t: t["currency"])
    return {"categories": cats, "holders": sorted(holders.values(), key=lambda h: -h["count"])[:200],
            "total": len(rows), "totals": tot,
            "book_value": tot[0]["book_value"] if len(tot) == 1 else None,
            "currency": tot[0]["currency"] if len(tot) == 1 else None}


def labels_pdf(rows: list[Asset], company: str, base_url: str | None) -> bytes:
    """A4, 3 × 8 labels (63.5 × 33.9 mm): a QR code that opens the asset, the tag, the name and serial."""
    import segno
    from fpdf import FPDF
    pdf = FPDF(format="A4", unit="mm")
    pdf.set_auto_page_break(False)
    pdf.set_margins(0, 0)
    w, h, left, top, cols, per_page = 63.5, 33.9, 7.2, 12.9, 3, 24

    def safe(s: str) -> str:
        return (s or "").encode("latin-1", "replace").decode("latin-1")

    for i, a in enumerate(rows):
        if i % per_page == 0:
            pdf.add_page()
        k = i % per_page
        x, y = left + (k % cols) * w, top + (k // cols) * h
        target = f"{base_url.rstrip('/')}/asset-register/{a.id}" if base_url else f"ASSET {a.tag}"
        buf = io.BytesIO()
        segno.make(target, error="m").save(buf, kind="png", scale=6, border=1)
        buf.seek(0)
        pdf.image(buf, x=x + 2, y=y + 2.5, w=28, h=28)
        pdf.set_xy(x + 31, y + 4)
        pdf.set_font("Helvetica", "B", 11)
        pdf.cell(w - 33, 5, safe(a.tag)[:18], new_x="LEFT", new_y="NEXT")
        pdf.set_font("Helvetica", "", 7.5)
        pdf.set_x(x + 31)
        pdf.multi_cell(w - 33, 3.4, safe(a.name)[:60], new_x="LEFT", new_y="NEXT")
        if a.serial:
            pdf.set_x(x + 31)
            pdf.cell(w - 33, 3.4, safe(f"S/N {a.serial}")[:32], new_x="LEFT", new_y="NEXT")
        pdf.set_xy(x + 31, y + h - 7)
        pdf.set_font("Helvetica", "I", 6.5)
        pdf.cell(w - 33, 3, safe(company)[:34])
    if not rows:
        pdf.add_page()
        pdf.set_font("Helvetica", "", 12)
        pdf.cell(0, 20, "No assets chosen.")
    return bytes(pdf.output())


# ─────────────────────────────────────────────────────────────── bulk import ("assets")

IMPORT_COLUMNS = [("tag", "Tag", False, "Leave empty for the next number (e.g. LAP-0043)"),
                  ("category", "Category", True, "Laptop, Desktop, Phone, SIM card, Tablet, Tool / equipment, Vehicle, ..."),
                  ("name", "Name / model", True, "e.g. Dell Latitude 5440"), ("serial", "Serial number", False, ""),
                  ("site", "Site", False, "The site's name, as on Organisation"),
                  ("purchase_date", "Purchase date", False, "YYYY-MM-DD"), ("cost", "Cost", False, "In the company currency"),
                  ("supplier", "Supplier", False, ""), ("invoice_no", "Invoice no.", False, ""),
                  ("warranty_end", "Warranty ends", False, "YYYY-MM-DD"), ("amc_end", "AMC ends", False, "YYYY-MM-DD"),
                  ("condition", "Condition", False, "new, good, fair or damaged (default good)"),
                  ("holder_code", "Held by (employee code)", False, "Recorded as handed over and received")]


def import_check(db: Session, plan, rows) -> None:
    from app.models.location import Location
    ensure_defaults(db)
    cats = {c.name.strip().lower(): c for c in categories(db) if c.is_active}
    sites = {l.name.strip().lower(): l for l in db.query(Location).filter(Location.is_active == True)}  # noqa: E712
    codes = {e.employee_code.upper(): e for e in db.query(Employee).filter(Employee.employee_code.isnot(None))}
    seen_tag, seen_serial = {}, {}
    existing_tags = {t for (t,) in db.query(Asset.tag)}
    existing_serials = {(c, s) for (c, s) in db.query(Asset.category_id, Asset.serial).filter(Asset.serial.isnot(None))}
    for n, r in rows:
        before = len(plan.errors)

        def s(k):
            v = r.get(k)
            return "" if v is None else str(v).strip()
        cat = cats.get(s("category").lower())
        if cat is None:
            plan.err(n, "category", f"Unknown category: {s('category') or '(empty)'}")
        name = s("name")
        if len(name) < 2:
            plan.err(n, "name", "Required")
        tag = s("tag").upper()
        if tag and not TAG.match(tag):
            plan.err(n, "tag", "Letters, digits and dashes")
        elif tag and (tag in existing_tags or tag in seen_tag):
            plan.err(n, "tag", f"{tag} is already used" + (f" (row {seen_tag[tag]})" if tag in seen_tag else ""))
        serial = s("serial")[:80] or None
        if cat is not None and serial and ((cat.id, serial) in existing_serials or (cat.id, serial) in seen_serial):
            plan.err(n, "serial", f"Serial {serial} is already in the register")
        site = sites.get(s("site").lower()) if s("site") else None
        if s("site") and site is None:
            plan.err(n, "site", f"Unknown site: {s('site')}")
        d = {"name": name[:120], "serial": serial, "location_id": site.id if site else None, "tag": tag or None,
             "supplier": s("supplier")[:120] or None, "invoice_no": s("invoice_no")[:60] or None}
        for f in ("purchase_date", "warranty_end", "amc_end"):
            v = r.get(f)
            try:
                d[f] = v.date() if isinstance(v, datetime) else v if isinstance(v, date) else (
                    date.fromisoformat(s(f)[:10]) if s(f) else None)
            except ValueError:
                plan.err(n, f, "A date, YYYY-MM-DD")
        if s("cost"):
            try:
                d["cost"] = round(float(s("cost").replace(",", "")), 2)
                if d["cost"] < 0:
                    raise ValueError
            except ValueError:
                plan.err(n, "cost", "An amount, 0 or more")
        cond = s("condition").lower() or "good"
        if cond not in CONDITIONS:
            plan.err(n, "condition", "new, good, fair or damaged")
        d["condition"] = cond
        holder = None
        if s("holder_code"):
            holder = codes.get(s("holder_code").upper())
            if holder is None or not holder.is_active:
                plan.err(n, "holder_code", f"No active employee with code {s('holder_code')}")
        if len(plan.errors) == before:
            if tag:
                seen_tag[tag] = n
            if serial:
                seen_serial[(cat.id, serial)] = n
            d.update(category=cat, holder=holder,
                     _summary=f"{tag or cat.prefix + '-(next)'}: {name}" + (f", held by {holder.name}" if holder else ""))
            plan.items.append((n, "create", d))


def import_apply(db: Session, plan, by_id: int) -> dict:
    user = db.get(Employee, by_id)
    created = 0
    for n, _action, d in plan.items:
        d = dict(d)
        cat, holder = d.pop("category"), d.pop("holder")
        d.pop("_summary", None)
        tag = d.pop("tag") or next_tag(db, cat)
        a = Asset(tag=tag, category_id=cat.id, status="in_stock", created_by=by_id,
                  **{k: v for k, v in d.items() if v is not None})
        a.category = cat
        db.add(a)
        db.flush()
        _move(db, a, "added", user, condition=a.condition, note="Imported")
        if holder is not None:
            now = datetime.utcnow()
            a.status, a.holder_id, a.assigned_at, a.acknowledged_at = "assigned", holder.id, now, now
            _move(db, a, "assigned", user, person_id=holder.id, note="Imported: already with them")
        created += 1
    db.flush()
    return {"created": created, "updated": 0, "credentials": []}
