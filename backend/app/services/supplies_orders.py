"""
§76 (§66 phase 10): reorder suggestions, purchase orders and department budgets (S1, S5).

  check_reorder(db, store, item)   position below the reorder point and no open suggestion (and not held back
                                   after a rejection) -> a line on the store's suggested order for the item's supplier
  add_suggestion / open_line       the suggested order of a store and supplier (made by the app: raised_by empty)
  orders / order_view / create / edit / move_lines
  approve                          a buyer of the company, not the raiser; the department's budget for the month,
                                   locked: committed + this order <= budget (else no_budget / over_budget); the order
                                   keeps the figures; the number from a locked counter
  reject / cancel / close / receive
  budgets / save_budget            per company, department and month (buyers)
  order_pdf                        the purchase order for the supplier
Nothing is ordered before a buyer approves; receiving posts receipts at the order price.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta
from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.department import Department
from app.models.employee import Employee
from app.models.supplies import (SupplyBudget, SupplyItem, SupplyLedger, SupplyOrder, SupplyOrderCounter,
                                 SupplyOrderLine, SupplyRequest, SupplyRequestLine, SupplyStockLevel, SupplyStore,
                                 SupplySupplier)
from app.services import supplies_access as acc
from app.services import supplies_stock as stock
from app.services.audit_service import log_action
from app.services.supplies_access import ZERO, conflict, dec, err, money, num, q, q3, q4

SUPPRESS_DAYS = 7
OPEN = ("approved", "part_received")
COMMITTING = ("approved", "part_received", "received", "closed")


# ─────────────────────────────────────────────────────────────── suggestions

def open_line(db: Session, store_id: int, item_id: int) -> SupplyOrderLine | None:
    return (q(db, SupplyOrderLine).join(SupplyOrder, SupplyOrder.id == SupplyOrderLine.order_id)
            .filter(SupplyOrder.store_id == store_id, SupplyOrder.status == "suggested",
                    SupplyOrderLine.item_id == item_id).first())


def _recount(o: SupplyOrder) -> None:
    o.total = money(sum((dec(ln.qty) * dec(ln.price) for ln in o.lines), ZERO), o.currency)


def add_suggestion(db: Session, store: SupplyStore, ent, item: SupplyItem, qty: Decimal, why: str, basis: dict | None,
                   source: str, by: int | None = None) -> SupplyOrderLine:
    o = (q(db, SupplyOrder).filter(SupplyOrder.store_id == store.id, SupplyOrder.status == "suggested",
                                   SupplyOrder.raised_by.is_(None),
                                   SupplyOrder.supplier_id.is_(None) if item.supplier_id is None
                                   else SupplyOrder.supplier_id == item.supplier_id).first())
    new = o is None
    if new:
        o = SupplyOrder(entity_id=ent.id, store_id=store.id, supplier_id=item.supplier_id, status="suggested",
                        source=source, department_id=store.department_id, currency=ent.currency or "INR",
                        raised_by=None, raised_at=acc.utc_now())
        db.add(o)
        db.flush()
    ln = SupplyOrderLine(order_id=o.id, item_id=item.id, qty=q3(qty), price=q4(item.price), why=why, basis=basis)
    o.lines.append(ln)
    _recount(o)
    db.flush()
    if new:
        acc.tell(db, acc.storekeepers_of(db, store.id) + acc.buyers_of(db, ent.id), f"Suggested order: {store.name}",
                 f"{item.name} is below its reorder point." if source == "reorder" else "From the forecast.",
                 f"/supplies/desk?tab=orders&order={o.id}", by)
    return ln


def check_reorder(db: Session, store_id: int, item_id: int) -> SupplyOrderLine | None:
    """S1: a suggestion when the position (on hand + on order - back-ordered) is below the reorder point."""
    lv = q(db, SupplyStockLevel).filter(SupplyStockLevel.store_id == store_id, SupplyStockLevel.item_id == item_id).first()
    if lv is None or lv.reorder_point is None:
        return None
    if lv.suppressed_until is not None and lv.suppressed_until > acc.utc_now():
        return None
    if open_line(db, store_id, item_id) is not None:
        return None
    store = q(db, SupplyStore).filter(SupplyStore.id == store_id).first()
    item = q(db, SupplyItem).filter(SupplyItem.id == item_id).first()
    ent = acc.entity_of_store(db, store)
    if not (store.is_active and item.is_active and acc.module_on(ent)):
        return None
    on_hand = stock.balances(db, store_id, [item_id]).get(item_id, (ZERO, ZERO))[0]
    on_order, back = stock.position_parts(db, store_id, [item_id])
    position = on_hand + on_order.get(item_id, ZERO) - back.get(item_id, ZERO)
    rop = dec(lv.reorder_point)
    if position >= rop:
        return None
    from app.services import supplies_forecast
    row = supplies_forecast.store_forecast(db, store, [item_id])[item_id]
    qty = row["_suggested"] if row["_suggested"] > 0 else acc.up_to_pack(rop - position, item.pack_size)
    why = f"Below reorder point {stock.fmt(rop)}: position {stock.fmt(position)}"
    basis = {k: v for k, v in row.items() if not k.startswith("_") and k != "months"}
    return add_suggestion(db, store, ent, item, qty, why, basis, "reorder")


def _suppress(db: Session, o: SupplyOrder, item_ids=None) -> None:
    until = acc.utc_now() + timedelta(days=SUPPRESS_DAYS)
    ids = set(item_ids) if item_ids is not None else {ln.item_id for ln in o.lines}
    for (s, i), lv in stock.lock_levels(db, [(o.store_id, i) for i in ids]).items():
        lv.suppressed_until = until


# ─────────────────────────────────────────────────────────────── reading

def _order(db: Session, user: Employee, order_id: int, lock: bool = False) -> SupplyOrder:
    qry = q(db, SupplyOrder).filter(SupplyOrder.id == order_id)
    o = (qry.with_for_update().populate_existing() if lock else qry).first()
    if o is None or o.store_id not in acc.readable_store_ids(db, user):
        raise HTTPException(404, "Order not found")
    return o


def _received_value(o: SupplyOrder) -> Decimal:
    return money(sum((dec(ln.qty_received) * dec(ln.price) for ln in o.lines), ZERO), o.currency)


def committed(db: Session, entity_id: int, department_id: int | None, month: date) -> Decimal:
    """Approved orders charged to this department in this month (a closed order: what was received)."""
    out = ZERO
    for o in q(db, SupplyOrder).filter(SupplyOrder.entity_id == entity_id, SupplyOrder.department_id == department_id,
                                       SupplyOrder.budget_month == month, SupplyOrder.status.in_(COMMITTING)):
        out += _received_value(o) if o.status == "closed" else dec(o.total)
    return out


def _budget_preview(db: Session, o: SupplyOrder, ent) -> dict | None:
    if o.status != "suggested" or not o.department_id:
        return None
    month = acc.month_start(acc.local_today(ent))
    b = q(db, SupplyBudget).filter(SupplyBudget.entity_id == o.entity_id, SupplyBudget.department_id == o.department_id,
                                   SupplyBudget.month == month).first()
    used = committed(db, o.entity_id, o.department_id, month)
    return {"month": month.strftime("%Y-%m"), "budget": num(b.amount) if b else None, "committed": num(used),
            "this_order": num(o.total), "left_after": num(dec(b.amount) - used - dec(o.total)) if b else None}


def order_row(o: SupplyOrder, stores: dict, sups: dict, depts: dict, names: dict) -> dict:
    return {"id": o.id, "number": o.number, "status": o.status, "source": o.source, "entity_id": o.entity_id,
            "store_id": o.store_id, "store": stores.get(o.store_id), "supplier_id": o.supplier_id,
            "supplier": sups.get(o.supplier_id), "department_id": o.department_id, "department": depts.get(o.department_id),
            "currency": o.currency, "total": num(o.total), "lines": len(o.lines), "raised_by": o.raised_by,
            "raised_by_name": names.get(o.raised_by) if o.raised_by else "Suggested by the app",
            "raised_at": acc.iso(o.raised_at), "approved_by": o.approved_by, "approved_by_name": names.get(o.approved_by),
            "approved_at": acc.iso(o.approved_at), "budget_month": o.budget_month.strftime("%Y-%m") if o.budget_month else None,
            "budget_amount": num(o.budget_amount), "committed_before": num(o.committed_before),
            "expected_date": o.expected_date.isoformat() if o.expected_date else None, "note": o.note,
            "decision_note": o.decision_note, "closed_at": acc.iso(o.closed_at)}


def _maps(db: Session, rows: list[SupplyOrder]) -> tuple[dict, dict, dict, dict]:
    stores = {s.id: s.name for s in q(db, SupplyStore).filter(SupplyStore.id.in_({o.store_id for o in rows} or [-1]))}
    sups = {s.id: s.name for s in q(db, SupplySupplier).filter(SupplySupplier.id.in_({o.supplier_id for o in rows if o.supplier_id} or [-1]))}
    depts = {d.id: d.name for d in q(db, Department).filter(Department.id.in_({o.department_id for o in rows if o.department_id} or [-1]))}
    names = acc.names(db, {o.raised_by for o in rows} | {o.approved_by for o in rows})
    return stores, sups, depts, names


def orders(db: Session, user: Employee, status: str | None = None, store_id: int | None = None) -> list[dict]:
    ids = acc.readable_store_ids(db, user)
    if store_id is not None:
        ids &= {store_id}
    qry = q(db, SupplyOrder).filter(SupplyOrder.store_id.in_(ids or [-1]))
    if status:
        qry = qry.filter(SupplyOrder.status.in_(status.split(",")))
    rows = qry.order_by(SupplyOrder.id.desc()).limit(500).all()
    maps = _maps(db, rows)
    return [order_row(o, *maps) for o in rows]


def order_view(db: Session, user: Employee, order_id: int) -> dict:
    o = _order(db, user, order_id)
    ent = acc.entity(db, o.entity_id)
    r = acc.roles(db, user)
    out = order_row(o, *_maps(db, [o]))
    items = stock.items_of(db, {ln.item_id for ln in o.lines})
    out["lines_detail"] = [{"id": ln.id, "item_id": ln.item_id, "code": items[ln.item_id].code,
                            "name": items[ln.item_id].name, "unit": items[ln.item_id].unit,
                            "pack_size": num(items[ln.item_id].pack_size), "qty": num(ln.qty), "price": num(ln.price),
                            "amount": num(money(dec(ln.qty) * dec(ln.price), o.currency)),
                            "qty_received": num(ln.qty_received), "why": ln.why, "basis": ln.basis,
                            "edited": bool(ln.edited_by)} for ln in o.lines]
    out["budget"] = _budget_preview(db, o, ent)
    out["can"] = {"approve": o.status == "suggested" and o.entity_id in r.buyer_of and o.raised_by != user.id,
                  "edit": o.status == "suggested" and (o.store_id in r.stores or o.entity_id in r.buyer_of),
                  "receive": o.status in OPEN and o.store_id in r.stores,
                  "close": o.status == "part_received" and o.entity_id in r.buyer_of,
                  "cancel": (o.status == "suggested" and (o.entity_id in r.buyer_of or o.raised_by == user.id))
                            or (o.status == "approved" and o.entity_id in r.buyer_of
                                and all(dec(ln.qty_received) == 0 for ln in o.lines))}
    return out


# ─────────────────────────────────────────────────────────────── making and changing

def _supplier(db: Session, entity_id: int, supplier_id: int | None) -> int | None:
    if supplier_id in (None, 0):
        return None
    s = q(db, SupplySupplier).filter(SupplySupplier.id == supplier_id, SupplySupplier.entity_id == entity_id,
                                     SupplySupplier.is_active == True).first()  # noqa: E712
    if s is None:
        raise err("supplier_id", "Choose an active supplier of this company")
    return s.id


def _department(db: Session, department_id: int | None) -> int | None:
    if department_id in (None, 0):
        return None
    d = q(db, Department).filter(Department.id == department_id, Department.is_active == True).first()  # noqa: E712
    if d is None:
        raise err("department_id", "Choose an active department")
    return d.id


def _lines_in(db: Session, entity_id: int, raw) -> list[dict]:
    out = []
    for ln in raw or []:
        qty = q3(ln.get("qty"))
        if qty <= 0:
            raise err("lines", "Each quantity must be more than 0")
        price = ln.get("price")
        if price is not None and dec(price) < 0:
            raise err("lines", "A price can't be below 0")
        out.append({"id": ln.get("id"), "item_id": ln.get("item_id"), "qty": qty,
                    "price": q4(price) if price is not None else None})
    items = stock.items_of(db, {x["item_id"] for x in out if x["item_id"]})
    for x in out:
        if x["item_id"] and (x["item_id"] not in items or items[x["item_id"]].entity_id != entity_id):
            raise err("lines", "An item is not in this company's catalogue")
    return out


def create_order(db: Session, user: Employee, data: dict, request=None) -> dict:
    """A storekeeper's order by hand; it waits for a buyer like a suggested one."""
    r = acc.roles(db, user)
    store = acc.store_for_work(db, user, data["store_id"], r)
    ent = acc.entity_of_store(db, store)
    lines = _lines_in(db, ent.id, data.get("lines"))
    if not lines or any(not x["item_id"] for x in lines):
        raise err("lines", "Add at least one item")
    items = stock.items_of(db, {x["item_id"] for x in lines})
    o = SupplyOrder(entity_id=ent.id, store_id=store.id, supplier_id=_supplier(db, ent.id, data.get("supplier_id")),
                    status="suggested", source="manual", department_id=store.department_id,
                    currency=ent.currency or "INR", raised_by=user.id, raised_at=acc.utc_now(),
                    expected_date=data.get("expected_date"), note=(data.get("note") or "").strip()[:300] or None)
    db.add(o)
    db.flush()
    for x in lines:
        o.lines.append(SupplyOrderLine(item_id=x["item_id"], qty=x["qty"],
                                       price=x["price"] if x["price"] is not None else q4(items[x["item_id"]].price),
                                       why="Raised by hand", edited_by=user.id))
    _recount(o)
    acc.tell(db, acc.buyers_of(db, ent.id), f"Order to approve: {store.name}", f"{len(lines)} item(s), raised by hand.",
             f"/supplies/desk?tab=orders&order={o.id}", user.id)
    db.commit()
    log_action(db, "supply_order_saved", user.id, {"order_id": o.id, "new": True, "lines": len(lines)},
               request=request, resource_type="supply_order", resource_id=o.id)
    return order_view(db, user, o.id)


def edit_order(db: Session, user: Employee, order_id: int, data: dict, request=None) -> dict:
    o = _order(db, user, order_id, lock=True)
    r = acc.roles(db, user)
    if not (o.store_id in r.stores or o.entity_id in r.buyer_of):
        raise acc.forbidden("not_allowed", "Only this store's storekeeper or a buyer changes this order")
    if o.status != "suggested":
        raise conflict("order_not_open", f"This order is {o.status}: it can't be changed")
    if "supplier_id" in data:
        o.supplier_id = _supplier(db, o.entity_id, data["supplier_id"])
    if "department_id" in data:
        o.department_id = _department(db, data["department_id"])
    if "expected_date" in data:
        o.expected_date = data["expected_date"]
    if "note" in data:
        o.note = (data["note"] or "").strip()[:300] or None
    removed = []
    if data.get("lines") is not None:
        lines = _lines_in(db, o.entity_id, data["lines"])
        by_id = {ln.id: ln for ln in o.lines}
        keep = set()
        items = stock.items_of(db, {x["item_id"] for x in lines if x["item_id"]})
        for x in lines:
            ln = by_id.get(x["id"]) if x["id"] else None
            if ln is None:
                if not x["item_id"]:
                    raise err("lines", "A new line needs an item")
                ln = SupplyOrderLine(item_id=x["item_id"], qty=x["qty"], why="Added by hand",
                                     price=x["price"] if x["price"] is not None else q4(items[x["item_id"]].price))
                o.lines.append(ln)
            else:
                ln.qty = x["qty"]
                if x["price"] is not None:
                    ln.price = x["price"]
            ln.edited_by = user.id
            keep.add(id(ln))
        removed = [ln for ln in o.lines if id(ln) not in keep]
        for ln in removed:
            o.lines.remove(ln)
        if not o.lines:
            raise err("lines", "Keep at least one line, or cancel the order")
    _recount(o)
    db.flush()
    if removed and o.raised_by is None:
        _suppress(db, o, {ln.item_id for ln in removed})
    db.commit()
    log_action(db, "supply_order_saved", user.id, {"order_id": o.id, "lines": len(o.lines), "removed": len(removed),
                                                   "total": num(o.total)}, request=request,
               resource_type="supply_order", resource_id=o.id)
    return order_view(db, user, o.id)


def move_lines(db: Session, user: Employee, order_id: int, line_ids: list[int], supplier_id: int | None,
               request=None) -> dict:
    """Lines whose supplier is not chosen (or another one) go to that supplier's suggested order of the store."""
    o = _order(db, user, order_id, lock=True)
    acc.need_buyer(db, user, o.entity_id)
    if o.status != "suggested":
        raise conflict("order_not_open", f"This order is {o.status}: it can't be changed")
    sid = _supplier(db, o.entity_id, supplier_id)
    if sid == o.supplier_id:
        raise err("supplier_id", "Choose another supplier")
    moving = [ln for ln in o.lines if ln.id in set(line_ids or [])]
    if not moving:
        raise err("line_ids", "Choose the lines to move")
    target = (q(db, SupplyOrder).filter(SupplyOrder.store_id == o.store_id, SupplyOrder.status == "suggested",
                                        SupplyOrder.supplier_id == sid, SupplyOrder.raised_by.is_(None)
                                        if o.raised_by is None else SupplyOrder.raised_by == o.raised_by,
                                        SupplyOrder.id != o.id).first())
    if target is None:
        target = SupplyOrder(entity_id=o.entity_id, store_id=o.store_id, supplier_id=sid, status="suggested",
                             source=o.source, department_id=o.department_id, currency=o.currency,
                             raised_by=o.raised_by, raised_at=acc.utc_now())
        db.add(target)
        db.flush()
    with db.no_autoflush:                                # moved, not orphaned (no delete in between)
        for ln in moving:
            ln.order = target
    db.flush()
    _recount(o)
    _recount(target)
    if not o.lines:
        o.status, o.decision_note = "cancelled", f"Lines moved to order {target.id}"
    db.commit()
    log_action(db, "supply_order_saved", user.id, {"order_id": o.id, "moved_to": target.id, "lines": len(moving)},
               request=request, resource_type="supply_order", resource_id=o.id)
    return order_view(db, user, target.id)


def next_number(db: Session, entity_id: int, year: int) -> str:
    row = (q(db, SupplyOrderCounter).filter(SupplyOrderCounter.entity_id == entity_id, SupplyOrderCounter.year == year)
           .with_for_update().first())
    if row is None:
        try:
            with db.begin_nested():
                db.add(SupplyOrderCounter(entity_id=entity_id, year=year, last=0))
        except IntegrityError:
            pass
        row = (q(db, SupplyOrderCounter).filter(SupplyOrderCounter.entity_id == entity_id, SupplyOrderCounter.year == year)
               .with_for_update().populate_existing().first())
    row.last += 1
    return f"PO-{year}-{row.last:04d}"


def approve(db: Session, user: Employee, order_id: int, request=None) -> dict:
    """S5: a buyer, not the raiser, within the department's budget for this month."""
    o = _order(db, user, order_id, lock=True)
    r = acc.roles(db, user)
    if o.entity_id not in r.buyer_of:
        raise acc.forbidden("maker_cannot_approve" if o.store_id in r.stores else "not_a_buyer",
                            "A buyer (Procurement / Finance) of this company approves orders")
    if o.raised_by == user.id:
        raise acc.forbidden("maker_cannot_approve", "You raised this order: another buyer approves it")
    if o.status != "suggested":
        raise conflict("order_not_open", f"This order is already {o.status}")
    if not o.supplier_id:
        raise conflict("supplier_needed", "Choose the supplier first")
    if not o.lines or any(dec(ln.qty) <= 0 for ln in o.lines):
        raise conflict("order_not_open", "Every line needs a quantity")
    if any(dec(ln.price) <= 0 for ln in o.lines):
        raise conflict("price_needed", "Every line needs a price")
    if not o.department_id:
        raise conflict("no_budget", "Choose the department this order is charged to")
    ent = acc.entity(db, o.entity_id)
    _recount(o)
    month = acc.month_start(acc.local_today(ent))
    dept = q(db, Department).filter(Department.id == o.department_id).first()
    label = f"{dept.name if dept else 'this department'} in {month:%b %Y}"
    b = (q(db, SupplyBudget).filter(SupplyBudget.entity_id == o.entity_id, SupplyBudget.department_id == o.department_id,
                                    SupplyBudget.month == month).with_for_update().populate_existing().first())
    if b is None:
        raise conflict("no_budget", f"No budget for {label}: set one under Budgets first")
    used = committed(db, o.entity_id, o.department_id, month)
    if used + dec(o.total) > dec(b.amount):
        short = used + dec(o.total) - dec(b.amount)
        raise conflict("over_budget", f"Over the budget for {label}: budget {_m(b.amount, o.currency)}, committed "
                                      f"{_m(used, o.currency)}, this order {_m(o.total, o.currency)}, short by "
                                      f"{_m(short, o.currency)}")
    o.number = next_number(db, o.entity_id, month.year)
    o.status, o.approved_by, o.approved_at = "approved", user.id, acc.utc_now()
    o.budget_month, o.budget_amount, o.committed_before = month, b.amount, used
    db.flush()
    for ln in o.lines:
        check_reorder(db, o.store_id, ln.item_id)
    store = q(db, SupplyStore).filter(SupplyStore.id == o.store_id).first()
    acc.tell(db, acc.storekeepers_of(db, o.store_id) + ([o.raised_by] if o.raised_by else []),
             f"Order {o.number} approved", f"{store.name}: receive it when it arrives.",
             f"/supplies/desk?tab=receive&order={o.id}", user.id)
    db.commit()
    log_action(db, "supply_order_approved", user.id, {"order_id": o.id, "number": o.number, "total": num(o.total),
                                                      "budget": num(b.amount), "committed_before": num(used),
                                                      "month": month.isoformat()},
               request=request, resource_type="supply_order", resource_id=o.id)
    return order_view(db, user, o.id)


def _m(v, cur) -> str:
    return f"{cur} {dec(v):,.2f}"


def reject(db: Session, user: Employee, order_id: int, note: str | None, request=None) -> dict:
    o = _order(db, user, order_id, lock=True)
    acc.need_buyer(db, user, o.entity_id)
    if o.status != "suggested":
        raise conflict("order_not_open", f"This order is already {o.status}")
    note = (note or "").strip()[:300]
    if not note:
        raise err("note", "Say why it is rejected")
    o.status, o.decision_note = "rejected", note
    o.closed_by, o.closed_at = user.id, acc.utc_now()
    _suppress(db, o)
    acc.tell(db, acc.storekeepers_of(db, o.store_id) + ([o.raised_by] if o.raised_by else []),
             f"Order rejected: {o.id}", note, f"/supplies/desk?tab=orders&order={o.id}", user.id)
    db.commit()
    log_action(db, "supply_order_rejected", user.id, {"order_id": o.id, "note": note}, request=request,
               resource_type="supply_order", resource_id=o.id)
    return order_view(db, user, o.id)


def cancel(db: Session, user: Employee, order_id: int, note: str | None, request=None) -> dict:
    o = _order(db, user, order_id, lock=True)
    r = acc.roles(db, user)
    buyer = o.entity_id in r.buyer_of
    if o.status == "suggested":
        if not (buyer or o.raised_by == user.id):
            raise acc.forbidden("not_allowed", "A buyer, or whoever raised it, cancels this order")
    elif o.status == "approved":
        if not buyer:
            raise acc.forbidden("not_a_buyer", "A buyer cancels an approved order")
        if any(dec(ln.qty_received) > 0 for ln in o.lines):
            raise conflict("has_receipts", "Part of it was received: close it short instead")
    else:
        raise conflict("order_not_open", f"This order is {o.status}: it can't be cancelled")
    was = o.status
    o.status, o.decision_note = "cancelled", (note or "").strip()[:300] or None
    o.closed_by, o.closed_at = user.id, acc.utc_now()
    db.flush()
    if was == "suggested" and o.raised_by is None:
        _suppress(db, o)
    for ln in o.lines:
        check_reorder(db, o.store_id, ln.item_id)
    db.commit()
    log_action(db, "supply_order_cancelled", user.id, {"order_id": o.id, "was": was, "note": o.decision_note},
               request=request, resource_type="supply_order", resource_id=o.id)
    return order_view(db, user, o.id)


def close(db: Session, user: Employee, order_id: int, note: str | None, request=None) -> dict:
    o = _order(db, user, order_id, lock=True)
    acc.need_buyer(db, user, o.entity_id)
    if o.status != "part_received":
        raise conflict("order_not_open", "Only an order received in part is closed short")
    note = (note or "").strip()[:300]
    if not note:
        raise err("note", "Say why the rest will not come")
    o.status, o.decision_note, o.closed_by, o.closed_at = "closed", note, user.id, acc.utc_now()
    db.flush()
    for ln in o.lines:
        check_reorder(db, o.store_id, ln.item_id)
    db.commit()
    log_action(db, "supply_order_closed", user.id, {"order_id": o.id, "received": num(_received_value(o)),
                                                    "note": note}, request=request,
               resource_type="supply_order", resource_id=o.id)
    return order_view(db, user, o.id)


def receive(db: Session, user: Employee, order_id: int, lines: list[dict], delivery_note: str | None,
            request=None) -> dict:
    o = _order(db, user, order_id, lock=True)
    r = acc.roles(db, user)
    store = acc.store_for_work(db, user, o.store_id, r)
    if o.status not in OPEN:
        raise conflict("order_not_open", f"This order is {o.status}: nothing to receive")
    by_id = {ln.id: ln for ln in o.lines}
    entries, got = [], []
    note = (delivery_note or "").strip()[:100]
    for x in lines or []:
        ln = by_id.get(x.get("id"))
        qty = q3(x.get("qty"))
        if ln is None:
            raise err("lines", "A line is not on this order")
        if qty <= 0:
            continue
        if dec(ln.qty_received) + qty > dec(ln.qty):
            raise conflict("more_than_ordered", f"More than ordered on line {ln.id}: "
                                                f"{stock.fmt(dec(ln.qty) - dec(ln.qty_received))} left")
        entries.append({"store_id": store.id, "item_id": ln.item_id, "kind": "receipt", "qty": qty,
                        "unit_cost": ln.price, "currency": o.currency, "order_id": o.id, "order_line_id": ln.id,
                        "reason": f"Delivery note {note}" if note else f"Order {o.number}"})
        got.append((ln, qty))
    if not entries:
        raise err("lines", "Type what arrived")
    stock.post(db, user, entries)
    for ln, qty in got:
        ln.qty_received = q3(dec(ln.qty_received) + qty)
    o.status = "received" if all(dec(ln.qty_received) >= dec(ln.qty) for ln in o.lines) else "part_received"
    ready = _ready_back_orders(db, store.id, {ln.item_id for ln, _ in got})
    if ready:
        acc.tell(db, acc.storekeepers_of(db, store.id), "Back-orders can be issued",
                 f"{ready} waiting line(s) at {store.name} are now in stock.", "/supplies/desk?tab=issue", user.id)
    db.commit()
    log_action(db, "supply_order_received", user.id, {"order_id": o.id, "number": o.number, "status": o.status,
                                                      "lines": [[ln.id, stock.fmt(x)] for ln, x in got],
                                                      "delivery_note": note or None},
               request=request, resource_type="supply_order", resource_id=o.id)
    return order_view(db, user, o.id)


def _ready_back_orders(db: Session, store_id: int, item_ids) -> int:
    bal = stock.balances(db, store_id, item_ids)
    n = 0
    for ln in (q(db, SupplyRequestLine).join(SupplyRequest, SupplyRequest.id == SupplyRequestLine.request_id)
               .filter(SupplyRequest.store_id == store_id, SupplyRequest.status.in_(("approved", "partly_issued")),
                       SupplyRequestLine.status == "open", SupplyRequestLine.item_id.in_(list(item_ids) or [-1]))):
        if bal.get(ln.item_id, (ZERO, ZERO))[0] > 0:
            n += 1
    return n


# ─────────────────────────────────────────────────────────────── budgets

def _months(year: int) -> list[date]:
    return [date(year, m, 1) for m in range(1, 13)]


def budgets(db: Session, user: Employee, entity_id: int, year: int) -> dict:
    r = acc.roles(db, user)
    if entity_id not in r.buyer_of and not r.hr:
        raise acc.forbidden("not_a_buyer", "Budgets are for buyers (Procurement / Finance) and HR")
    ent = acc.catalogue_reader(db, user, entity_id, r) if entity_id not in r.buyer_of else acc.entity(db, entity_id)
    months = _months(year)
    saved = q(db, SupplyBudget).filter(SupplyBudget.entity_id == ent.id, SupplyBudget.month >= months[0],
                                       SupplyBudget.month <= months[-1]).all()
    ords = q(db, SupplyOrder).filter(SupplyOrder.entity_id == ent.id, SupplyOrder.budget_month >= months[0],
                                     SupplyOrder.budget_month <= months[-1], SupplyOrder.status.in_(COMMITTING)).all()
    issued = _issued_by_department(db, ent, months[0], date(year + 1, 1, 1))
    dept_ids = ({b.department_id for b in saved} | {o.department_id for o in ords if o.department_id}
                | {d for d, _ in issued} | {d.id for d in q(db, Department).filter(Department.is_active == True)})  # noqa: E712
    depts = {d.id: d.name for d in q(db, Department).filter(Department.id.in_(dept_ids or [-1]))}
    cells: dict = {}
    for b in saved:
        cells.setdefault((b.department_id, b.month), {})["budget"] = dec(b.amount)
    for o in ords:
        c = cells.setdefault((o.department_id, o.budget_month), {})
        c["committed"] = c.get("committed", ZERO) + (_received_value(o) if o.status == "closed" else dec(o.total))
        c["received"] = c.get("received", ZERO) + _received_value(o)
    for (d, m), v in issued.items():
        cells.setdefault((d, m), {})["issued"] = v
    rows = []
    for did, name in sorted(depts.items(), key=lambda x: x[1].lower()):
        rows.append({"department_id": did, "department": name,
                     "months": [{"month": m.strftime("%Y-%m"),
                                 **{k: num(cells.get((did, m), {}).get(k)) for k in ("budget", "committed", "received",
                                                                                      "issued")}} for m in months]})
    return {"entity_id": ent.id, "year": year, "currency": ent.currency, "rows": rows,
            "can_edit": ent.id in r.buyer_of}


def _issued_by_department(db: Session, ent, start: date, end: date) -> dict:
    """{(department, month): issued value less returns} for this company's stores, by the company's months."""
    from zoneinfo import ZoneInfo
    tz = ZoneInfo(ent.timezone or "Asia/Kolkata")
    store_ids = [s for s, e in acc.store_entity_ids(db, [x for (x,) in q(db, SupplyStore.id)]).items() if e == ent.id]
    out: dict = {}
    for dept, at, value in (q(db, SupplyLedger.department_id, SupplyLedger.at, SupplyLedger.value)
                            .filter(SupplyLedger.store_id.in_(store_ids or [-1]),
                                    SupplyLedger.kind.in_(("issue", "return")),
                                    SupplyLedger.at >= datetime.combine(start - timedelta(days=1), datetime.min.time()),
                                    SupplyLedger.at < datetime.combine(end + timedelta(days=1), datetime.min.time()))):
        local = at.replace(tzinfo=ZoneInfo("UTC")).astimezone(tz).date()
        if start <= local < end:
            key = (dept, acc.month_start(local))
            out[key] = out.get(key, ZERO) - dec(value)
    return out


def save_budget(db: Session, user: Employee, data: dict, request=None) -> dict:
    ent = acc.need_buyer(db, user, data.get("entity_id"))
    did = _department(db, data.get("department_id"))
    if did is None:
        raise err("department_id", "Choose a department")
    amount = data.get("amount")
    if amount is not None and dec(amount) < 0:
        raise err("amount", "A budget can't be below 0")
    months = []
    for raw in data.get("months") or []:
        try:
            y, m = (int(x) for x in str(raw).split("-")[:2])
            months.append(date(y, m, 1))
        except (TypeError, ValueError):
            raise err("months", "Months as YYYY-MM") from None
    if not months:
        raise err("months", "Choose at least one month")
    changes = []
    for m in sorted(set(months)):
        b = q(db, SupplyBudget).filter(SupplyBudget.entity_id == ent.id, SupplyBudget.department_id == did,
                                       SupplyBudget.month == m).with_for_update().first()
        before = num(b.amount) if b else None
        if amount is None:
            if b is not None:
                db.delete(b)
        else:
            if b is None:
                b = SupplyBudget(entity_id=ent.id, department_id=did, month=m, amount=money(amount, ent.currency))
                db.add(b)
            b.amount, b.set_by, b.set_at = money(amount, ent.currency), user.id, acc.utc_now()
        changes.append({"month": m.strftime("%Y-%m"), "before": before,
                        "after": num(money(amount, ent.currency)) if amount is not None else None})
    db.commit()
    log_action(db, "supply_budget_saved", user.id, {"entity_id": ent.id, "department_id": did, "changes": changes},
               request=request, resource_type="supply_budget", resource_id=did)
    return {"entity_id": ent.id, "department_id": did, "changes": changes}


# ─────────────────────────────────────────────────────────────── the purchase order PDF

def _latin(v) -> str:
    return " ".join(str(v or "").split()).encode("latin-1", "replace").decode("latin-1")


def order_pdf(db: Session, user: Employee, order_id: int) -> tuple[bytes, str]:
    o = _order(db, user, order_id)
    r = acc.roles(db, user)
    if not (o.entity_id in r.buyer_of or o.store_id in r.stores or r.hr):
        raise HTTPException(404, "Order not found")
    if o.status not in ("approved", "part_received", "received", "closed"):
        raise conflict("order_not_open", "Only an approved order has a purchase order")
    from fpdf import FPDF

    from app.models.location import Location
    from app.services.org_scope import letterhead
    ent = acc.entity(db, o.entity_id)
    head = letterhead(ent)
    store = q(db, SupplyStore).filter(SupplyStore.id == o.store_id).first()
    site = q(db, Location).filter(Location.id == store.location_id).first()
    sup = q(db, SupplySupplier).filter(SupplySupplier.id == o.supplier_id).first()
    items = stock.items_of(db, {ln.item_id for ln in o.lines})
    approver = acc.names(db, [o.approved_by]).get(o.approved_by)
    pdf = FPDF(format="A4")
    pdf.set_auto_page_break(True, 15)
    pdf.add_page()
    pdf.set_font("Helvetica", "B", 14)
    pdf.cell(0, 8, _latin(head["name"])[:80], align="C", new_x="LMARGIN", new_y="NEXT")
    if head["address"]:
        pdf.set_font("Helvetica", "", 8)
        pdf.multi_cell(0, 4, _latin(head["address"])[:240], align="C", new_x="LMARGIN", new_y="NEXT")
    pdf.ln(2)
    pdf.set_font("Helvetica", "B", 12)
    pdf.cell(0, 7, f"Purchase Order {o.number}", align="C", new_x="LMARGIN", new_y="NEXT")
    pdf.ln(2)
    pdf.set_font("Helvetica", "", 10)
    for k, v in (("Supplier", sup.name if sup else "-"), ("Contact", " ".join(x for x in (
            sup.contact if sup else "", sup.email if sup else "", sup.phone if sup else "") if x) or "-"),
                 ("Deliver to", f"{store.name}, {site.name if site else ''}"),
                 ("Date", o.approved_at.strftime("%d %b %Y") if o.approved_at else "-"),
                 ("Expected by", o.expected_date.strftime("%d %b %Y") if o.expected_date else "-"),
                 ("Approved by", approver or "-")):
        pdf.cell(40, 6, k)
        pdf.cell(0, 6, _latin(v)[:90], new_x="LMARGIN", new_y="NEXT")
    pdf.ln(3)
    pdf.set_font("Helvetica", "B", 9)
    for w, h, a in ((25, "Code", "L"), (75, "Item", "L"), (20, "Unit", "L"), (20, "Quantity", "R"),
                    (25, "Price", "R"), (0, "Amount", "R")):
        pdf.cell(w, 6, h, border="B", align=a)
    pdf.ln(6)
    pdf.set_font("Helvetica", "", 9)
    for ln in o.lines:
        it = items[ln.item_id]
        pdf.cell(25, 6, _latin(it.code)[:14])
        pdf.cell(75, 6, _latin(it.name)[:44])
        pdf.cell(20, 6, _latin(it.unit))
        pdf.cell(20, 6, stock.fmt(ln.qty), align="R")
        pdf.cell(25, 6, f"{dec(ln.price):,.2f}", align="R")
        pdf.cell(0, 6, f"{money(dec(ln.qty) * dec(ln.price), o.currency):,.2f}", align="R", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "B", 10)
    pdf.cell(165, 7, f"Total ({o.currency})", border="T", align="R")
    pdf.cell(0, 7, f"{dec(o.total):,.2f}", border="T", align="R", new_x="LMARGIN", new_y="NEXT")
    if o.note:
        pdf.ln(3)
        pdf.set_font("Helvetica", "", 9)
        pdf.multi_cell(0, 5, _latin(o.note), new_x="LMARGIN", new_y="NEXT")
    return bytes(pdf.output()), f"{o.number}.pdf"
