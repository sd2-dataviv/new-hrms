"""
§76 (§66 phase 10): the stock ledger (ADR 0013) and what moves stock: counts, adjustments, transfers, opening stock.

  balances(db, store_id, ...)      {item: (on hand, value)} as sums of the ledger (optionally up to a time)
  position_parts(db, store_id)     on order (approved orders not received) and back-ordered (approved requests waiting)
  post(db, user, entries)          the one way rows are written: stock-level rows locked in (store, item) order,
                                   valuation, no stock below zero, then the reorder check
  transfer / count / adjust / decide_adjustment / opening_check / opening_apply
  stock_view / set_levels / ledger_rows / ledger_xlsx / count_sheet

Valuation: receipts at the order price; issues, transfers and losses at the moving average; returns at the issue's
cost; the movement that empties a store-item takes its whole value; at zero stock the average is the last receipt
price, else the item's price; a surplus is valued at the highest of average, last receipt and item price.
"""
from __future__ import annotations

import io
import secrets
from datetime import datetime, timedelta
from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.employee import Employee
from app.models.supplies import (ADJUST_KINDS, SupplyAdjustment, SupplyItem, SupplyLedger, SupplyOrder, SupplyOrderLine,
                                 SupplyRequest, SupplyRequestLine, SupplyStockLevel, SupplyStore)
from app.services import supplies_access as acc
from app.services.audit_service import log_action
from app.services.supplies_access import ZERO, conflict, dec, err, money, num, q, q3, q4

POSITIVE = ("opening", "receipt", "return", "transfer_in")
NEGATIVE = ("issue", "transfer_out")
MAX_SHEET = 2 * 1024 * 1024
MAX_ROWS = 2000


# ─────────────────────────────────────────────────────────────── sums

def balances(db: Session, store_id: int, item_ids=None, until: datetime | None = None) -> dict[int, tuple]:
    """{item id: (on hand, value)} from the ledger."""
    qry = (q(db, SupplyLedger.item_id, func.sum(SupplyLedger.qty), func.sum(SupplyLedger.value))
           .filter(SupplyLedger.store_id == store_id))
    if item_ids is not None:
        qry = qry.filter(SupplyLedger.item_id.in_(list(item_ids) or [-1]))
    if until is not None:
        qry = qry.filter(SupplyLedger.at <= until)
    return {i: (q3(a), dec(b)) for i, a, b in qry.group_by(SupplyLedger.item_id)}


def last_prices(db: Session, store_id: int, item_ids) -> dict[int, Decimal]:
    """The latest price stock came in at (receipt, opening or transfer in), per item of this store."""
    ids = list(item_ids)
    if not ids:
        return {}
    latest = (q(db, SupplyLedger.item_id, func.max(SupplyLedger.id))
              .filter(SupplyLedger.store_id == store_id, SupplyLedger.item_id.in_(ids),
                      SupplyLedger.kind.in_(("receipt", "opening", "transfer_in")))
              .group_by(SupplyLedger.item_id).all())
    if not latest:
        return {}
    rows = q(db, SupplyLedger.item_id, SupplyLedger.unit_cost).filter(SupplyLedger.id.in_([r[1] for r in latest]))
    return {i: dec(c) for i, c in rows}


def avg_cost(qty: Decimal, value: Decimal, fallback: Decimal) -> Decimal:
    return q4(value / qty) if qty > 0 else q4(fallback)


def position_parts(db: Session, store_id: int, item_ids=None) -> tuple[dict, dict]:
    """({item: on order}, {item: back-ordered}) for this store."""
    oq = (q(db, SupplyOrderLine.item_id, func.sum(SupplyOrderLine.qty - SupplyOrderLine.qty_received))
          .join(SupplyOrder, SupplyOrder.id == SupplyOrderLine.order_id)
          .filter(SupplyOrder.store_id == store_id, SupplyOrder.status.in_(("approved", "part_received"))))
    bq = (q(db, SupplyRequestLine.item_id, func.sum(SupplyRequestLine.qty_approved - SupplyRequestLine.qty_issued))
          .join(SupplyRequest, SupplyRequest.id == SupplyRequestLine.request_id)
          .filter(SupplyRequest.store_id == store_id, SupplyRequest.status.in_(("approved", "partly_issued")),
                  SupplyRequestLine.status == "open"))
    if item_ids is not None:
        ids = list(item_ids) or [-1]
        oq = oq.filter(SupplyOrderLine.item_id.in_(ids))
        bq = bq.filter(SupplyRequestLine.item_id.in_(ids))
    on_order = {i: max(q3(v), ZERO) for i, v in oq.group_by(SupplyOrderLine.item_id)}
    back = {i: max(q3(v), ZERO) for i, v in bq.group_by(SupplyRequestLine.item_id)}
    return on_order, back


def items_of(db: Session, ids) -> dict[int, SupplyItem]:
    ids = {i for i in ids if i}
    return {i.id: i for i in q(db, SupplyItem).filter(SupplyItem.id.in_(ids))} if ids else {}


# ─────────────────────────────────────────────────────────────── the one writer

def lock_levels(db: Session, pairs) -> dict[tuple, SupplyStockLevel]:
    """The stock-level rows of these (store, item) pairs, made when missing, locked in (store, item) order."""
    pairs = sorted(set(pairs))
    stores, items = {s for s, _ in pairs}, {i for _, i in pairs}
    have = {(r.store_id, r.item_id) for r in q(db, SupplyStockLevel)
            .filter(SupplyStockLevel.store_id.in_(stores), SupplyStockLevel.item_id.in_(items))}
    for s, i in pairs:
        if (s, i) not in have:
            try:
                with db.begin_nested():
                    db.add(SupplyStockLevel(store_id=s, item_id=i))
            except IntegrityError:
                pass                                     # made by someone else meanwhile
    rows = (q(db, SupplyStockLevel).filter(SupplyStockLevel.store_id.in_(stores), SupplyStockLevel.item_id.in_(items))
            .order_by(SupplyStockLevel.store_id, SupplyStockLevel.item_id).with_for_update().populate_existing().all())
    return {(r.store_id, r.item_id): r for r in rows if (r.store_id, r.item_id) in set(pairs)}


def post(db: Session, user: Employee, entries: list[dict], check: bool = True) -> list[SupplyLedger]:
    """Write movements. Each entry: store_id, item_id, kind, qty (signed), currency, and as needed unit_cost,
    value (a transfer in), request_id, request_line_id, order_id, order_line_id, adjustment_id, transfer_no,
    issued_to_id, department_id, reason. Not committed here."""
    if not entries:
        return []
    pairs = [(e["store_id"], e["item_id"]) for e in entries]
    lock_levels(db, pairs)
    items = items_of(db, {i for _, i in pairs})
    sums: dict[tuple, list] = {}
    for s in {p[0] for p in pairs}:
        got = balances(db, s, {i for st, i in pairs if st == s})
        lasts = last_prices(db, s, {i for st, i in pairs if st == s})
        for i in {i for st, i in pairs if st == s}:
            qty, val = got.get(i, (ZERO, ZERO))
            sums[(s, i)] = [qty, val, lasts.get(i, q4(items[i].price))]
    rows = []
    now = acc.utc_now()
    for e in entries:
        key = (e["store_id"], e["item_id"])
        on_hand, value_now, last = sums[key]
        qty = q3(e["qty"])
        if qty == 0:
            continue
        item = items[e["item_id"]]
        cur = e["currency"]
        new_qty = on_hand + qty
        if new_qty < 0:
            raise conflict("not_enough_stock", f"Not enough stock of {item.name}: {fmt(on_hand)} {item.unit} on hand")
        if qty < 0:
            unit = q4(e["unit_cost"]) if e.get("unit_cost") is not None else avg_cost(on_hand, value_now, last)
            value = -value_now if new_qty == 0 else money(qty * unit, cur)
        else:
            unit = q4(e["unit_cost"])
            value = money(e["value"], cur) if e.get("value") is not None else money(qty * unit, cur)
        row = SupplyLedger(store_id=e["store_id"], item_id=e["item_id"], kind=e["kind"], qty=qty, unit_cost=unit,
                           value=value, currency=cur, request_id=e.get("request_id"),
                           request_line_id=e.get("request_line_id"), order_id=e.get("order_id"),
                           order_line_id=e.get("order_line_id"), adjustment_id=e.get("adjustment_id"),
                           transfer_no=e.get("transfer_no"), issued_to_id=e.get("issued_to_id"),
                           department_id=e.get("department_id"), by_id=user.id, reason=e.get("reason"), at=now)
        db.add(row)
        rows.append(row)
        sums[key] = [new_qty, value_now + value, unit if qty > 0 and e["kind"] in ("receipt", "opening", "transfer_in")
                     else last]
    db.flush()
    if check:
        from app.services import supplies_orders
        for s, i in sorted(set(pairs)):
            supplies_orders.check_reorder(db, s, i)
    return rows


def fmt(v) -> str:
    v = dec(v)
    return f"{v.normalize():f}" if v == v.to_integral_value() else f"{q3(v).normalize():f}"


def currency_of(db: Session, store: SupplyStore) -> str:
    e = acc.entity_of_store(db, store)
    return (e.currency if e is not None else None) or "INR"


# ─────────────────────────────────────────────────────────────── transfers

def transfer(db: Session, user: Employee, data: dict, request=None) -> dict:
    r = acc.roles(db, user)
    src = acc.store_for_work(db, user, data["from_store_id"], r)
    dst = q(db, SupplyStore).filter(SupplyStore.id == data["to_store_id"], SupplyStore.is_active == True).first()  # noqa: E712
    ents = acc.store_entity_ids(db, [src.id] + ([dst.id] if dst else []))
    if dst is None or dst.id == src.id or ents.get(dst.id) != ents.get(src.id):
        raise err("to_store_id", "Choose another active store of the same company")
    lines = _clean_lines(db, data.get("lines"), ents[src.id])
    cur = currency_of(db, src)
    no = secrets.token_hex(6)
    note = (data.get("note") or "").strip()[:300] or None
    outs = post(db, user, [{"store_id": src.id, "item_id": i, "kind": "transfer_out", "qty": -qty, "currency": cur,
                            "transfer_no": no, "reason": note} for i, qty in lines], check=False)
    post(db, user, [{"store_id": dst.id, "item_id": o.item_id, "kind": "transfer_in", "qty": -dec(o.qty),
                     "unit_cost": o.unit_cost, "value": -dec(o.value), "currency": cur, "transfer_no": no,
                     "reason": note} for o in outs], check=False)
    from app.services import supplies_orders
    for i, _ in lines:
        supplies_orders.check_reorder(db, src.id, i)
        supplies_orders.check_reorder(db, dst.id, i)
    acc.tell(db, acc.storekeepers_of(db, dst.id), f"Stock sent to {dst.name}",
             f"{len(lines)} item(s) from {src.name}.", "/supplies/desk?tab=stock", user.id)
    db.commit()
    log_action(db, "supply_transfer", user.id, {"transfer_no": no, "from": src.id, "to": dst.id,
                                                 "lines": [[i, fmt(x)] for i, x in lines]},
               request=request, resource_type="supply_store", resource_id=src.id)
    return {"transfer_no": no, "lines": len(lines)}


def _clean_lines(db: Session, raw, entity_id: int | None) -> list[tuple[int, Decimal]]:
    out: dict[int, Decimal] = {}
    for ln in raw or []:
        qty = q3(ln.get("qty"))
        if qty <= 0:
            raise err("lines", "Each quantity must be more than 0")
        out[int(ln["item_id"])] = out.get(int(ln["item_id"]), ZERO) + qty
    if not out:
        raise err("lines", "Add at least one item")
    items = items_of(db, out)
    bad = [i for i in out if i not in items or items[i].entity_id != entity_id]
    if bad:
        raise err("lines", "An item is not in this company's catalogue")
    return list(out.items())


# ─────────────────────────────────────────────────────────────── counts and adjustments

def _day_value(db: Session, store_id: int, item_id: int, entity) -> Decimal:
    """|value| of this store-item's adjustments raised today (company time) that were posted or are waiting."""
    from zoneinfo import ZoneInfo
    tz = ZoneInfo(entity.timezone if entity is not None and entity.timezone else "Asia/Kolkata")
    local_midnight = datetime.combine(acc.local_today(entity), datetime.min.time()).replace(tzinfo=tz)
    start = local_midnight.astimezone(ZoneInfo("UTC")).replace(tzinfo=None)
    vals = q(db, SupplyAdjustment.value).filter(SupplyAdjustment.store_id == store_id,
                                                SupplyAdjustment.item_id == item_id,
                                                SupplyAdjustment.status.in_(("posted", "waiting")),
                                                SupplyAdjustment.raised_at >= start)
    return sum((abs(dec(v)) for (v,) in vals), ZERO)


def _surplus_cost(db: Session, store: SupplyStore, item: SupplyItem) -> Decimal:
    qty, value = balances(db, store.id, [item.id]).get(item.id, (ZERO, ZERO))
    last = last_prices(db, store.id, [item.id]).get(item.id)
    cands = [q4(item.price)] + ([last] if last is not None else []) + ([q4(value / qty)] if qty > 0 else [])
    return max(cands)


def _loss_cost(db: Session, store: SupplyStore, item: SupplyItem) -> Decimal:
    qty, value = balances(db, store.id, [item.id]).get(item.id, (ZERO, ZERO))
    return avg_cost(qty, value, last_prices(db, store.id, [item.id]).get(item.id, q4(item.price)))


def _adjust(db: Session, user: Employee, store: SupplyStore, entity, item: SupplyItem, qty: Decimal, kind: str,
            reason: str, counted_at=None, book=None, counted=None) -> SupplyAdjustment:
    cur = (entity.currency if entity is not None else None) or "INR"
    unit = _surplus_cost(db, store, item) if qty > 0 else _loss_cost(db, store, item)
    value = money(qty * unit, cur)
    limit = dec(acc.settings_of(entity)["adjust_limit"])
    waits = _day_value(db, store.id, item.id, entity) + abs(value) > limit
    adj = SupplyAdjustment(store_id=store.id, item_id=item.id, kind=kind, counted_at=counted_at, book_qty=book,
                           counted_qty=counted, qty=qty, unit_cost=unit, value=value, reason=reason,
                           status="waiting" if waits else "posted", raised_by=user.id, raised_at=acc.utc_now())
    db.add(adj)
    db.flush()
    if not waits:
        row = _post_adjustment(db, user, store, adj, cur)
        adj.value, adj.unit_cost = row.value, row.unit_cost
    return adj


def _post_adjustment(db: Session, user: Employee, store: SupplyStore, adj: SupplyAdjustment, cur: str) -> SupplyLedger:
    entry = {"store_id": store.id, "item_id": adj.item_id, "kind": "adjustment", "qty": adj.qty, "currency": cur,
             "adjustment_id": adj.id, "reason": adj.reason}
    if dec(adj.qty) > 0:
        entry["unit_cost"] = adj.unit_cost
    return post(db, user, [entry])[0]


def _counted_at(raw) -> datetime:
    now = acc.utc_now()
    if raw in (None, ""):
        return now
    try:
        v = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
    except ValueError:
        raise err("counted_at", "A date and time, e.g. 2026-12-24T10:15:00+05:30") from None
    if v.tzinfo is not None:
        from zoneinfo import ZoneInfo
        v = v.astimezone(ZoneInfo("UTC")).replace(tzinfo=None)
    v = v.replace(microsecond=0)
    if v > now + timedelta(minutes=5) or v < now - timedelta(days=31):
        raise err("counted_at", "When it was counted: not in the future, within the last 31 days")
    return v


def count(db: Session, user: Employee, data: dict, request=None) -> dict:
    """A blind count: the difference against the ledger at the time counted, a reason for each difference."""
    store = acc.store_for_work(db, user, data["store_id"])
    ent = acc.entity_of_store(db, store)
    at = _counted_at(data.get("counted_at"))
    lines = data.get("lines") or []
    if not lines:
        raise err("lines", "Type at least one count")
    items = items_of(db, [int(ln["item_id"]) for ln in lines])
    book = balances(db, store.id, list(items), until=at)
    diffs, missing = [], []
    for ln in lines:
        item = items.get(int(ln["item_id"]))
        if item is None or item.entity_id != (ent.id if ent else None):
            raise err("lines", "An item is not in this company's catalogue")
        counted = q3(ln.get("counted"))
        if counted < 0:
            raise err("lines", f"{item.name}: a count can't be below 0")
        b = book.get(item.id, (ZERO, ZERO))[0]
        if counted == b:
            continue
        reason = (ln.get("reason") or "").strip()
        if not reason:
            missing.append(item)
        diffs.append((item, counted, b, reason))
    if missing:
        raise HTTPException(422, [{"loc": ["body", "lines", m.id], "type": "value_error",
                                   "msg": f"{m.name}: give the reason for the difference"} for m in missing])
    out = []
    for item, counted, b, reason in diffs:
        adj = _adjust(db, user, store, ent, item, counted - b, "count", reason[:300], at, b, counted)
        out.append(adj)
    _tell_waiting(db, store, ent, [a for a in out if a.status == "waiting"], user)
    db.commit()
    log_action(db, "supply_count", user.id, {"store_id": store.id, "counted_at": acc.iso(at),
                                              "posted": sum(a.status == "posted" for a in out),
                                              "waiting": sum(a.status == "waiting" for a in out)},
               request=request, resource_type="supply_store", resource_id=store.id)
    return {"posted": sum(a.status == "posted" for a in out), "waiting": sum(a.status == "waiting" for a in out),
            "unchanged": len(lines) - len(out), "adjustments": [adjustment_view(a, items, {}) for a in out]}


def adjust(db: Session, user: Employee, data: dict, request=None) -> dict:
    """A loss or a find outside a count (damaged, expired, lost, found, other), with a reason."""
    store = acc.store_for_work(db, user, data["store_id"])
    ent = acc.entity_of_store(db, store)
    item = items_of(db, [data["item_id"]]).get(data["item_id"])
    if item is None or item.entity_id != (ent.id if ent else None):
        raise err("item_id", "This item is not in this company's catalogue")
    kind = data.get("kind") or "other"
    if kind not in ADJUST_KINDS or kind == "count":
        raise err("kind", "Damaged, expired, lost, found or other")
    qty = q3(data.get("qty"))
    if qty == 0 or (kind in ("damaged", "expired", "lost") and qty > 0) or (kind == "found" and qty < 0):
        raise err("qty", "Damaged, expired and lost take stock out (minus); found adds it (plus)")
    reason = (data.get("reason") or "").strip()
    if not reason:
        raise err("reason", "Give the reason")
    on_hand = balances(db, store.id, [item.id]).get(item.id, (ZERO, ZERO))[0]
    if on_hand + qty < 0:
        raise conflict("not_enough_stock", f"Not enough stock of {item.name}: {fmt(on_hand)} {item.unit} on hand")
    adj = _adjust(db, user, store, ent, item, qty, kind, reason[:300])
    _tell_waiting(db, store, ent, [adj] if adj.status == "waiting" else [], user)
    db.commit()
    log_action(db, "supply_adjustment_posted" if adj.status == "posted" else "supply_adjustment_raised", user.id,
               {"adjustment_id": adj.id, "store_id": store.id, "item_id": item.id, "qty": fmt(qty), "kind": kind,
                "value": num(adj.value), "status": adj.status}, request=request,
               resource_type="supply_adjustment", resource_id=adj.id)
    return adjustment_view(adj, {item.id: item}, {})


def _tell_waiting(db: Session, store: SupplyStore, ent, waiting: list, user: Employee) -> None:
    if waiting:
        acc.tell(db, acc.buyers_of(db, ent.id if ent else None), "Stock adjustment to approve",
                 f"{store.name}: {len(waiting)} adjustment(s) above the limit.", "/supplies/desk?tab=counts", user.id)


def decide_adjustment(db: Session, user: Employee, adj_id: int, approve: bool, note: str | None, request=None) -> dict:
    adj = (q(db, SupplyAdjustment).filter(SupplyAdjustment.id == adj_id).with_for_update().populate_existing().first())
    if adj is None:
        raise HTTPException(404, "Adjustment not found")
    store = q(db, SupplyStore).filter(SupplyStore.id == adj.store_id).first()
    ent = acc.entity_of_store(db, store)
    r = acc.roles(db, user)
    if (ent.id if ent else None) not in r.buyer_of:
        if adj.store_id in r.stores or adj.raised_by == user.id:
            raise acc.forbidden("maker_cannot_approve", "A buyer of the company approves this adjustment, not the store")
        raise HTTPException(404, "Adjustment not found")
    if adj.raised_by == user.id:
        raise acc.forbidden("maker_cannot_approve", "You raised this adjustment: another person approves it")
    if adj.status != "waiting":
        raise conflict("not_waiting", f"This adjustment is already {adj.status}")
    note = (note or "").strip()[:300] or None
    if not approve and not note:
        raise err("note", "Say why it is rejected")
    if approve:
        cur = (ent.currency if ent is not None else None) or "INR"
        row = _post_adjustment(db, user, store, adj, cur)
        adj.value, adj.unit_cost, adj.status = row.value, row.unit_cost, "posted"
    else:
        adj.status = "rejected"
    adj.decided_by, adj.decided_at, adj.decision_note = user.id, acc.utc_now(), note
    item = items_of(db, [adj.item_id])[adj.item_id]
    acc.tell(db, [adj.raised_by], f"Adjustment {'approved' if approve else 'rejected'}: {item.name}",
             note or f"{fmt(adj.qty)} {item.unit} at {store.name}.", "/supplies/desk?tab=counts", user.id)
    db.commit()
    log_action(db, "supply_adjustment_decided", user.id, {"adjustment_id": adj.id, "approved": approve, "note": note,
                                                          "value": num(adj.value)},
               request=request, resource_type="supply_adjustment", resource_id=adj.id)
    return adjustment_view(adj, {item.id: item}, acc.names(db, [adj.raised_by, adj.decided_by]))


def adjustment_view(a: SupplyAdjustment, items: dict, names: dict) -> dict:
    it = items.get(a.item_id)
    return {"id": a.id, "store_id": a.store_id, "item_id": a.item_id, "item": it.name if it else None,
            "code": it.code if it else None, "unit": it.unit if it else None, "kind": a.kind,
            "counted_at": acc.iso(a.counted_at), "book_qty": num(a.book_qty), "counted_qty": num(a.counted_qty),
            "qty": num(a.qty), "unit_cost": num(a.unit_cost), "value": num(a.value), "reason": a.reason,
            "status": a.status, "raised_by": a.raised_by, "raised_by_name": names.get(a.raised_by),
            "raised_at": acc.iso(a.raised_at), "decided_by": a.decided_by, "decided_by_name": names.get(a.decided_by),
            "decided_at": acc.iso(a.decided_at), "decision_note": a.decision_note}


def adjustments(db: Session, user: Employee, status: str | None = None, store_id: int | None = None) -> list[dict]:
    ids = acc.readable_store_ids(db, user)
    if store_id is not None:
        ids &= {store_id}
    qry = q(db, SupplyAdjustment).filter(SupplyAdjustment.store_id.in_(ids or [-1]))
    if status:
        qry = qry.filter(SupplyAdjustment.status == status)
    rows = qry.order_by(SupplyAdjustment.id.desc()).limit(500).all()
    items = items_of(db, {a.item_id for a in rows})
    names = acc.names(db, {a.raised_by for a in rows} | {a.decided_by for a in rows})
    return [adjustment_view(a, items, names) for a in rows]


# ─────────────────────────────────────────────────────────────── opening stock

def _sheet(data: bytes) -> list[list]:
    if len(data) > MAX_SHEET:
        raise err("file", "The file is too big (2 MB at most)")
    from openpyxl import load_workbook
    try:
        wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        ws = wb.worksheets[0]
        rows = []
        for r in ws.iter_rows(values_only=True):
            if any(c not in (None, "") for c in r):
                rows.append(list(r))
                if len(rows) > MAX_ROWS + 5:
                    raise err("file", "Up to 2,000 lines in one sheet")
        return rows
    except HTTPException:
        raise
    except Exception:  # noqa: BLE001
        raise err("file", "Not an Excel file (.xlsx) that can be read") from None


def opening_check(db: Session, user: Employee, store_id: int, data: bytes) -> dict:
    r = acc.roles(db, user)
    store = acc.store_for_work(db, user, store_id, r) if store_id in r.stores else _hr_store(db, user, store_id, r)
    ent = acc.entity_of_store(db, store)
    rows = _sheet(data)
    hdr = next((i for i, row in enumerate(rows[:5]) if str(row[0] or "").strip().lower() == "code"), None)
    if hdr is None:
        raise err("file", "The first row needs the headers: Code, Quantity, Unit Cost")
    items = {i.code.strip().lower(): i for i in q(db, SupplyItem).filter(SupplyItem.entity_id == (ent.id if ent else -1),
                                                                         SupplyItem.is_active == True)}  # noqa: E712
    moved = {i for (i,) in q(db, SupplyLedger.item_id).filter(SupplyLedger.store_id == store.id).distinct()}
    out, errors, seen = [], [], set()
    for n, row in enumerate(rows[hdr + 1:], start=hdr + 2):
        code = str(row[0] or "").strip()
        item = items.get(code.lower())
        problems = []
        if item is None:
            problems.append(f"no active item with code {code or '(empty)'}")
        elif item.id in seen:
            problems.append("this code is on the sheet twice")
        elif item.id in moved:
            problems.append("this item already has movements in this store (use a count)")
        qty = _number(row[1] if len(row) > 1 else None)
        if qty is None or qty <= 0:
            problems.append("quantity must be more than 0")
        cost = _number(row[2] if len(row) > 2 else None, None)
        if cost is not None and cost < 0:
            problems.append("unit cost can't be below 0")
        if item is not None:
            seen.add(item.id)
        if problems:
            errors.append({"row": n, "code": code, "message": "; ".join(problems)})
        else:
            out.append({"row": n, "item_id": item.id, "code": item.code, "name": item.name, "qty": float(qty),
                        "unit_cost": float(cost if cost is not None else item.price)})
    return {"store_id": store.id, "rows": out, "errors": errors, "ok": not errors and bool(out)}


def _number(v, empty=0.0):
    if v in (None, ""):
        return empty
    try:
        return Decimal(str(v).replace(",", "").strip())
    except Exception:  # noqa: BLE001
        return None


def opening_apply(db: Session, user: Employee, store_id: int, data: bytes, request=None) -> dict:
    checked = opening_check(db, user, store_id, data)
    if not checked["ok"]:
        raise HTTPException(422, [{"loc": ["file", e["row"]], "type": "value_error", "msg": f"Row {e['row']}: {e['message']}"}
                                  for e in checked["errors"]] or [{"loc": ["file"], "type": "value_error",
                                                                   "msg": "No lines to load"}])
    store = q(db, SupplyStore).filter(SupplyStore.id == store_id).first()
    cur = currency_of(db, store)
    post(db, user, [{"store_id": store.id, "item_id": x["item_id"], "kind": "opening", "qty": dec(x["qty"]),
                     "unit_cost": dec(x["unit_cost"]), "currency": cur, "reason": "Opening stock"}
                    for x in checked["rows"]])
    db.commit()
    log_action(db, "supply_opening_stock", user.id, {"store_id": store.id, "lines": len(checked["rows"])},
               request=request, resource_type="supply_store", resource_id=store.id)
    return {"store_id": store.id, "lines": len(checked["rows"])}


def _hr_store(db: Session, user: Employee, store_id: int, r) -> SupplyStore:
    if not r.hr_change:
        raise HTTPException(404, "Store not found")
    return acc.store_for_read(db, user, store_id, r)


# ─────────────────────────────────────────────────────────────── stock, levels, ledger

def state_of(on_hand, position, level: SupplyStockLevel | None) -> str:
    if on_hand <= 0:
        return "out"
    if level is not None and level.reorder_point is not None and position < dec(level.reorder_point):
        return "below"
    if level is not None and level.max_level is not None and on_hand > dec(level.max_level):
        return "over"
    return "ok"


def stock_view(db: Session, user: Employee, store_id: int) -> dict:
    store = acc.store_for_read(db, user, store_id)
    ent = acc.entity_of_store(db, store)
    bal = balances(db, store.id)
    items = {i.id: i for i in q(db, SupplyItem).filter(SupplyItem.entity_id == (ent.id if ent else -1))
             if i.is_active or i.id in bal}
    levels = {lv.item_id: lv for lv in q(db, SupplyStockLevel).filter(SupplyStockLevel.store_id == store.id)}
    on_order, back = position_parts(db, store.id)
    lasts = last_prices(db, store.id, list(items))
    rows = []
    for it in sorted(items.values(), key=lambda x: (x.name.lower(), x.code)):
        qty, value = bal.get(it.id, (ZERO, ZERO))
        lv = levels.get(it.id)
        pos = qty + on_order.get(it.id, ZERO) - back.get(it.id, ZERO)
        rows.append({"item_id": it.id, "code": it.code, "name": it.name, "unit": it.unit, "is_active": it.is_active,
                     "on_hand": num(qty), "value": num(value),
                     "avg_cost": num(avg_cost(qty, value, lasts.get(it.id, q4(it.price)))),
                     "reorder_point": num(lv.reorder_point) if lv else None,
                     "safety_stock": num(lv.safety_stock) if lv else None,
                     "max_level": num(lv.max_level) if lv else None,
                     "on_order": num(on_order.get(it.id, ZERO)), "back_ordered": num(back.get(it.id, ZERO)),
                     "position": num(pos), "state": state_of(qty, pos, lv)})
    return {"store": {"id": store.id, "name": store.name, "entity_id": ent.id if ent else None,
                      "currency": (ent.currency if ent else None) or "INR"},
            "rows": rows, "total_value": num(sum((dec(r_["value"]) for r_ in rows), ZERO))}


def set_levels(db: Session, user: Employee, store_id: int, item_id: int, data: dict, request=None) -> dict:
    r = acc.roles(db, user)
    store = acc.store_for_read(db, user, store_id, r)
    ent = acc.entity_of_store(db, store)
    may = store.id in r.stores or (ent.id if ent else None) in r.buyer_of or r.hr_change
    if not may:
        raise acc.forbidden("not_allowed", "Only this store's storekeeper, a buyer or HR sets stock levels")
    item = items_of(db, [item_id]).get(item_id)
    if item is None or item.entity_id != (ent.id if ent else None):
        raise HTTPException(404, "Item not found")
    lv = lock_levels(db, [(store.id, item.id)])[(store.id, item.id)]
    before = {k: num(getattr(lv, k)) for k in ("reorder_point", "safety_stock", "max_level")}
    for k in ("reorder_point", "safety_stock", "max_level"):
        if k in data:
            v = data[k]
            if v is not None and dec(v) < 0:
                raise err(k, "Can't be below 0")
            setattr(lv, k, q3(v) if v is not None else None)
    lv.updated_by, lv.updated_at = user.id, acc.utc_now()
    db.flush()
    from app.services import supplies_orders
    supplies_orders.check_reorder(db, store.id, item.id)
    db.commit()
    after = {k: num(getattr(lv, k)) for k in ("reorder_point", "safety_stock", "max_level")}
    log_action(db, "supply_levels_saved", user.id, {"store_id": store.id, "item_id": item.id, "before": before,
                                                     "after": after}, request=request,
               resource_type="supply_store", resource_id=store.id)
    return {"store_id": store.id, "item_id": item.id, **after}


LEDGER_HEADERS = ["When (UTC)", "Store", "Code", "Item", "Kind", "Quantity", "Unit Cost", "Value", "Currency",
                  "Request", "Order", "Transfer", "Issued To", "By", "Reason"]


def ledger_rows(db: Session, user: Employee, store_id: int | None = None, item_id: int | None = None,
                kind: str | None = None, day_from=None, day_to=None, limit: int = 1000) -> list[dict]:
    ids = acc.readable_store_ids(db, user)
    if store_id is not None:
        ids &= {store_id}
    qry = q(db, SupplyLedger).filter(SupplyLedger.store_id.in_(ids or [-1]))
    if item_id:
        qry = qry.filter(SupplyLedger.item_id == item_id)
    if kind:
        qry = qry.filter(SupplyLedger.kind == kind)
    if day_from:
        qry = qry.filter(SupplyLedger.at >= datetime.combine(day_from, datetime.min.time()))
    if day_to:
        qry = qry.filter(SupplyLedger.at < datetime.combine(day_to, datetime.min.time()) + timedelta(days=1))
    rows = qry.order_by(SupplyLedger.id.desc()).limit(min(max(limit, 1), 5000)).all()
    items = items_of(db, {r_.item_id for r_ in rows})
    stores = {s.id: s.name for s in q(db, SupplyStore).filter(SupplyStore.id.in_({r_.store_id for r_ in rows} or [-1]))}
    orders = {o.id: o.number for o in q(db, SupplyOrder).filter(SupplyOrder.id.in_({r_.order_id for r_ in rows if r_.order_id} or [-1]))}
    names = acc.names(db, {r_.by_id for r_ in rows} | {r_.issued_to_id for r_ in rows})
    return [{"id": r_.id, "at": acc.iso(r_.at), "store_id": r_.store_id, "store": stores.get(r_.store_id),
             "item_id": r_.item_id, "code": items[r_.item_id].code if r_.item_id in items else None,
             "item": items[r_.item_id].name if r_.item_id in items else None, "kind": r_.kind, "qty": num(r_.qty),
             "unit_cost": num(r_.unit_cost), "value": num(r_.value), "currency": r_.currency,
             "request_id": r_.request_id, "order_id": r_.order_id, "order": orders.get(r_.order_id),
             "transfer_no": r_.transfer_no, "issued_to": names.get(r_.issued_to_id), "by": names.get(r_.by_id),
             "reason": r_.reason} for r_ in rows]


def ledger_xlsx(rows: list[dict]) -> bytes:
    from app.services.excel import Book
    b = Book()
    b.sheet("Ledger", LEDGER_HEADERS, [[r_["at"], r_["store"], r_["code"], r_["item"], r_["kind"], r_["qty"],
                                        r_["unit_cost"], r_["value"], r_["currency"], r_["request_id"], r_["order"],
                                        r_["transfer_no"], r_["issued_to"], r_["by"], r_["reason"]] for r_ in rows])
    return b.bytes()


def count_sheet(db: Session, user: Employee, store_id: int) -> tuple[bytes, str]:
    """A blind count sheet: code, item, unit and an empty Counted column (no book quantity)."""
    store = acc.store_for_work(db, user, store_id)
    ent = acc.entity_of_store(db, store)
    items = q(db, SupplyItem).filter(SupplyItem.entity_id == (ent.id if ent else -1),
                                     SupplyItem.is_active == True).order_by(SupplyItem.name).all()  # noqa: E712
    from app.services.excel import Book
    b = Book()
    b.sheet("Count", ["Code", "Item", "Unit", "Counted"], [[i.code, i.name, i.unit, None] for i in items],
            note=f"{store.name}: type what you count. The book quantity is not shown (a blind count).")
    return b.bytes(), f"count-{store.name.replace(' ', '-').lower()}.xlsx"
