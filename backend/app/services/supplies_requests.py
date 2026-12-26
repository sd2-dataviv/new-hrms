"""
§76 (§66 phase 10): employees' requests: manager -> store; issue in part or whole; back-orders (S2, E2).

  catalogue(db, user, store)      requestable items with "available" only (never quantities or prices)
  send / mine / view / cancel     the requester; no active manager: straight to the store (owner, decision 5)
  team / approve / reject         the manager asked, or someone standing in for them; never one's own
  issue_queue / issue             the store's storekeepers: lock the request and its lines, post issues, the rest
                                  stays back-ordered, the requester is told
  return_line / cancel_line       a storekeeper
Employees and managers get no cost, value or stock quantity (their views are built here without them).
"""
from __future__ import annotations

from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models.employee import Employee
from app.models.supplies import SupplyCategory, SupplyItem, SupplyLedger, SupplyRequest, SupplyRequestLine, SupplyStore
from app.services import supplies_access as acc
from app.services import supplies_stock as stock
from app.services.audit_service import log_action
from app.services.supplies_access import ZERO, conflict, dec, err, num, q, q3, q4

ACTIVE = ("approved", "partly_issued")


def _store_of_company(db: Session, user: Employee, store_id: int | None) -> SupplyStore:
    ent = acc.employee_entity(db, user)
    if not acc.module_on(ent):
        raise HTTPException(403, "Supplies is switched off for your company")
    if store_id is None:
        return default_store(db, user, ent)
    s = q(db, SupplyStore).filter(SupplyStore.id == store_id, SupplyStore.is_active == True).first()  # noqa: E712
    if s is None or acc.store_entity_ids(db, [s.id]).get(s.id) != ent.id:
        raise HTTPException(404, "Store not found")
    return s


def default_store(db: Session, user: Employee, ent=None) -> SupplyStore:
    from app.services import location_service
    ent = ent or acc.employee_entity(db, user)
    site = location_service.location_for(db, user)
    stores = (q(db, SupplyStore).filter(SupplyStore.is_active == True)  # noqa: E712
              .order_by(SupplyStore.is_default.desc(), SupplyStore.name).all())
    mine = acc.store_entity_ids(db, [s.id for s in stores])
    stores = [s for s in stores if mine.get(s.id) == (ent.id if ent else None)]
    at_site = [s for s in stores if site is not None and s.location_id == site.id]
    pick = (at_site or stores or [None])[0]
    if pick is None:
        raise HTTPException(404, "Your company has no store yet. Ask HR to add one.")
    return pick


def stores(db: Session, user: Employee) -> list[dict]:
    ent = acc.employee_entity(db, user)
    rows = q(db, SupplyStore).filter(SupplyStore.is_active == True).order_by(SupplyStore.name).all()  # noqa: E712
    mine = acc.store_entity_ids(db, [s.id for s in rows])
    from app.models.location import Location
    sites = {loc.id: loc.name for loc in q(db, Location).filter(Location.id.in_({s.location_id for s in rows} or [-1]))}
    try:
        dflt = default_store(db, user, ent).id
    except HTTPException:
        dflt = None
    return [{"id": s.id, "name": s.name, "site": sites.get(s.location_id), "is_default": s.id == dflt}
            for s in rows if mine.get(s.id) == (ent.id if ent else None)]


def catalogue(db: Session, user: Employee, store_id: int | None, text: str | None = None,
              category_id: int | None = None) -> dict:
    store = _store_of_company(db, user, store_id)
    ent_id = acc.store_entity_ids(db, [store.id])[store.id]
    qry = q(db, SupplyItem).filter(SupplyItem.entity_id == ent_id, SupplyItem.is_active == True,  # noqa: E712
                                   SupplyItem.requestable == True)  # noqa: E712
    if category_id:
        qry = qry.filter(SupplyItem.category_id == category_id)
    if text:
        like = f"%{text.strip()[:60]}%"
        qry = qry.filter((SupplyItem.name.ilike(like)) | (SupplyItem.code.ilike(like)))
    items = qry.order_by(SupplyItem.name).limit(500).all()
    bal = stock.balances(db, store.id, [i.id for i in items])
    _, back = stock.position_parts(db, store.id, [i.id for i in items])
    cats = {c.id: c.name for c in q(db, SupplyCategory).filter(SupplyCategory.is_active == True)}  # noqa: E712
    return {"store": {"id": store.id, "name": store.name},
            "categories": [{"id": i, "name": n} for i, n in sorted(cats.items(), key=lambda x: x[1].lower())],
            "items": [{"id": i.id, "code": i.code, "name": i.name, "unit": i.unit, "category_id": i.category_id,
                       "category": cats.get(i.category_id), "max_per_request": num(i.max_per_request),
                       "available": bal.get(i.id, (ZERO, ZERO))[0] - back.get(i.id, ZERO) > 0} for i in items]}


# ─────────────────────────────────────────────────────────────── the requester

def _manager(db: Session, emp: Employee) -> Employee | None:
    m = q(db, Employee).filter(Employee.id == emp.reporting_manager_id).first() if emp.reporting_manager_id else None
    return m if m is not None and m.is_active and m.id != emp.id else None


def send(db: Session, user: Employee, data: dict, request=None) -> dict:
    store = _store_of_company(db, user, data.get("store_id"))
    ent_id = acc.store_entity_ids(db, [store.id])[store.id]
    want: dict[int, Decimal] = {}
    for ln in data.get("lines") or []:
        qty = q3(ln.get("qty"))
        if qty <= 0:
            raise err("lines", "Each quantity must be more than 0")
        want[int(ln["item_id"])] = want.get(int(ln["item_id"]), ZERO) + qty
    if not want:
        raise err("lines", "Choose at least one item")
    items = stock.items_of(db, want)
    for i, qty in want.items():
        it = items.get(i)
        if it is None or it.entity_id != ent_id or not it.is_active or not it.requestable:
            raise err("lines", "An item can't be requested")
        if it.max_per_request is not None and qty > dec(it.max_per_request):
            raise err("lines", f"{it.name}: at most {stock.fmt(it.max_per_request)} {it.unit} in one request")
    m = _manager(db, user)
    r = SupplyRequest(requester_id=user.id, store_id=store.id, department_id=user.department_id,
                      status="submitted" if m else "approved", note=(data.get("note") or "").strip()[:300] or None,
                      approver_id=m.id if m else None, submitted_at=acc.utc_now())
    if m is None:                                            # owner, decision 5: straight to the store
        r.decided_at, r.decision_note = acc.utc_now(), "No manager: sent to the store"
    db.add(r)
    db.flush()
    for i, qty in want.items():
        r.lines.append(SupplyRequestLine(item_id=i, qty_requested=qty, qty_approved=None if m else qty))
    db.flush()
    if m is not None:
        acc.tell(db, [m.id], "Supplies request to approve", f"{user.name}: {len(want)} item(s).",
                 f"/supplies?tab=team&request={r.id}", user.id)
    else:
        _to_store(db, r, store, user)
    db.commit()
    log_action(db, "supply_request_sent" if m else "supply_request_no_manager", user.id,
               {"request_id": r.id, "store_id": store.id, "lines": len(want)}, request=request,
               resource_type="supply_request", resource_id=r.id)
    return view(db, user, r.id)


def _to_store(db: Session, r: SupplyRequest, store: SupplyStore, by: Employee) -> None:
    """Approved: the reorder check (approved lines lower the position), the storekeepers told."""
    from app.services import supplies_orders
    for ln in r.lines:
        supplies_orders.check_reorder(db, store.id, ln.item_id)
    acc.tell(db, acc.storekeepers_of(db, store.id), "Supplies to issue", f"Request {r.id} at {store.name}.",
             f"/supplies/desk?tab=issue&request={r.id}", by.id)


def mine(db: Session, user: Employee) -> list[dict]:
    rows = (q(db, SupplyRequest).filter(SupplyRequest.requester_id == user.id).order_by(SupplyRequest.id.desc())
            .limit(200).all())
    return _views(db, rows, staff=False)


def cancel(db: Session, user: Employee, request_id: int, request=None) -> dict:
    r = _lock(db, request_id)
    if r is None or r.requester_id != user.id:
        raise HTTPException(404, "Request not found")
    if r.status not in ("submitted", "approved") or any(dec(ln.qty_issued) > 0 for ln in r.lines):
        raise conflict("already_issued", "Something was issued already: ask the store")
    was = r.status
    r.status = "cancelled"
    for ln in r.lines:
        ln.status = "cancelled"
    db.flush()
    if was == "approved":
        from app.services import supplies_orders
        for ln in r.lines:
            supplies_orders.check_reorder(db, r.store_id, ln.item_id)
    db.commit()
    log_action(db, "supply_request_cancelled", user.id, {"request_id": r.id}, request=request,
               resource_type="supply_request", resource_id=r.id)
    return view(db, user, r.id)


# ─────────────────────────────────────────────────────────────── managers

def _deciders(db: Session, user: Employee) -> set[int]:
    from app.services import workflow
    return {user.id, *workflow.delegators_for(db, user)}


def team(db: Session, user: Employee, status: str | None = None) -> list[dict]:
    qry = q(db, SupplyRequest).filter(SupplyRequest.approver_id.in_(_deciders(db, user)),
                                      SupplyRequest.requester_id != user.id)
    if status:
        qry = qry.filter(SupplyRequest.status.in_(status.split(",")))
    return _views(db, qry.order_by(SupplyRequest.id.desc()).limit(200).all(), staff=False)


def _lock(db: Session, request_id: int) -> SupplyRequest | None:
    r = q(db, SupplyRequest).filter(SupplyRequest.id == request_id).with_for_update().populate_existing().first()
    if r is not None:
        (q(db, SupplyRequestLine).filter(SupplyRequestLine.request_id == r.id).with_for_update()
         .populate_existing().all())
    return r


def _decide_check(db: Session, user: Employee, r: SupplyRequest | None) -> SupplyRequest:
    if r is None:
        raise HTTPException(404, "Request not found")
    if r.requester_id == user.id:
        raise acc.forbidden("own_request", "Your own request is decided by your manager")
    if r.approver_id is None or r.approver_id not in _deciders(db, user):
        raise acc.forbidden("not_your_team", "This request is for another manager")
    if r.status != "submitted":
        raise conflict("not_waiting", f"This request is already {r.status.replace('_', ' ')}")
    return r


def approve(db: Session, user: Employee, request_id: int, lines: list[dict] | None, note: str | None,
            request=None) -> dict:
    r = _decide_check(db, user, _lock(db, request_id))
    given = {int(x["id"]): q3(x.get("qty")) for x in (lines or []) if x.get("id") is not None}
    for ln in r.lines:
        qty = given.get(ln.id, dec(ln.qty_requested))
        if qty < 0 or qty > dec(ln.qty_requested):
            raise err("lines", "An approved quantity is between 0 and what was asked")
        ln.qty_approved = qty
        if qty == 0:
            ln.status, ln.cancel_reason = "cancelled", "Not approved"
    if all(ln.status == "cancelled" for ln in r.lines):
        raise err("lines", "Approve at least one item, or reject the request")
    r.status, r.decided_by, r.decided_at = "approved", user.id, acc.utc_now()
    r.decision_note = (note or "").strip()[:300] or None
    store = q(db, SupplyStore).filter(SupplyStore.id == r.store_id).first()
    db.flush()
    _to_store(db, r, store, user)
    acc.tell(db, [r.requester_id], "Supplies request approved", f"Request {r.id}: the store will issue it.",
             f"/supplies?tab=mine&request={r.id}", user.id)
    db.commit()
    log_action(db, "supply_request_decided", user.id, {"request_id": r.id, "approved": True,
                                                       "changed": sorted(given)}, request=request,
               resource_type="supply_request", resource_id=r.id)
    return view(db, user, r.id)


def reject(db: Session, user: Employee, request_id: int, note: str | None, request=None) -> dict:
    r = _decide_check(db, user, _lock(db, request_id))
    note = (note or "").strip()[:300]
    if not note:
        raise err("note", "Say why it is rejected")
    r.status, r.decided_by, r.decided_at, r.decision_note = "rejected", user.id, acc.utc_now(), note
    for ln in r.lines:
        ln.status = "cancelled"
    acc.tell(db, [r.requester_id], "Supplies request rejected", note, f"/supplies?tab=mine&request={r.id}", user.id)
    db.commit()
    log_action(db, "supply_request_decided", user.id, {"request_id": r.id, "approved": False, "note": note},
               request=request, resource_type="supply_request", resource_id=r.id)
    return view(db, user, r.id)


# ─────────────────────────────────────────────────────────────── the store

def issue_queue(db: Session, user: Employee, store_id: int | None = None) -> list[dict]:
    r_ = acc.roles(db, user)
    ids = set(r_.stores) if store_id is None else ({store_id} & r_.stores)
    rows = (q(db, SupplyRequest).filter(SupplyRequest.store_id.in_(ids or [-1]), SupplyRequest.status.in_(ACTIVE))
            .order_by(SupplyRequest.decided_at, SupplyRequest.id).all())
    out = _views(db, rows, staff=True)
    out.sort(key=lambda v: (not v["ready"], v["decided_at"] or ""))
    return out


def issue(db: Session, user: Employee, request_id: int, lines: list[dict], request=None) -> dict:
    r = _lock(db, request_id)
    if r is None:
        raise HTTPException(404, "Request not found")
    store = acc.store_for_work(db, user, r.store_id)
    if r.status not in ACTIVE:
        raise conflict("not_approved", f"This request is {r.status.replace('_', ' ')}: nothing to issue")
    by_id = {ln.id: ln for ln in r.lines}
    cur = stock.currency_of(db, store)
    entries, done = [], []
    for x in lines or []:
        ln = by_id.get(x.get("id"))
        qty = q3(x.get("qty"))
        if ln is None:
            raise err("lines", "A line is not on this request")
        if qty <= 0:
            continue
        if ln.status != "open" or dec(ln.qty_issued) + qty > dec(ln.qty_approved or 0):
            raise conflict("more_than_approved", f"More than approved on line {ln.id}")
        entries.append({"store_id": store.id, "item_id": ln.item_id, "kind": "issue", "qty": -qty, "currency": cur,
                        "request_id": r.id, "request_line_id": ln.id, "issued_to_id": r.requester_id,
                        "department_id": r.department_id})
        done.append((ln, qty))
    if not entries:
        raise err("lines", "Type how much you issue")
    stock.post(db, user, entries)
    for ln, qty in done:
        ln.qty_issued = q3(dec(ln.qty_issued) + qty)
        if dec(ln.qty_issued) >= dec(ln.qty_approved or 0):
            ln.status = "done"
    _settle(r)
    waiting = [ln for ln in r.lines if ln.status == "open"]
    items = stock.items_of(db, {ln.item_id for ln, _ in done})
    acc.tell(db, [r.requester_id], "Supplies issued" if not waiting else "Supplies issued in part",
             ", ".join(f"{items[ln.item_id].name} {stock.fmt(x)}" for ln, x in done)
             + (f". {len(waiting)} item(s) back-ordered." if waiting else "."), f"/supplies?tab=mine&request={r.id}",
             user.id)
    db.commit()
    log_action(db, "supply_issued", user.id, {"request_id": r.id, "store_id": store.id,
                                              "lines": [[ln.id, stock.fmt(x)] for ln, x in done],
                                              "status": r.status}, request=request,
               resource_type="supply_request", resource_id=r.id)
    return view(db, user, r.id)


def _settle(r: SupplyRequest) -> None:
    if all(ln.status != "open" for ln in r.lines):
        issued = any(dec(ln.qty_issued) > 0 for ln in r.lines)
        r.status = "issued" if issued else "cancelled"
        r.issued_at = acc.utc_now() if issued else None
    elif any(dec(ln.qty_issued) > 0 for ln in r.lines):
        r.status = "partly_issued"


def _line_for_store(db: Session, user: Employee, line_id: int) -> tuple[SupplyRequest, SupplyRequestLine, SupplyStore]:
    ln = q(db, SupplyRequestLine).filter(SupplyRequestLine.id == line_id).first()
    if ln is None:
        raise HTTPException(404, "Line not found")
    r = _lock(db, ln.request_id)
    ln = next(x for x in r.lines if x.id == line_id)
    return r, ln, acc.store_for_work(db, user, r.store_id)


def return_line(db: Session, user: Employee, line_id: int, qty, reason: str | None, request=None) -> dict:
    r, ln, store = _line_for_store(db, user, line_id)
    qty = q3(qty)
    if qty <= 0 or qty > dec(ln.qty_issued) - dec(ln.qty_returned):
        raise conflict("more_than_issued", "Return at most what was issued and not returned yet")
    reason = (reason or "").strip()[:300]
    if not reason:
        raise err("reason", "Give the reason")
    issued = (q(db, SupplyLedger.qty, SupplyLedger.value)
              .filter(SupplyLedger.request_line_id == ln.id, SupplyLedger.kind == "issue").all())
    tq, tv = sum((dec(a) for a, _ in issued), ZERO), sum((dec(b) for _, b in issued), ZERO)
    unit = q4(tv / tq) if tq else ZERO
    stock.post(db, user, [{"store_id": store.id, "item_id": ln.item_id, "kind": "return", "qty": qty, "unit_cost": unit,
                           "currency": stock.currency_of(db, store), "request_id": r.id, "request_line_id": ln.id,
                           "issued_to_id": r.requester_id, "department_id": r.department_id, "reason": reason}])
    ln.qty_returned = q3(dec(ln.qty_returned) + qty)
    db.commit()
    log_action(db, "supply_returned", user.id, {"request_id": r.id, "line_id": ln.id, "qty": stock.fmt(qty),
                                                "reason": reason}, request=request,
               resource_type="supply_request", resource_id=r.id)
    return view(db, user, r.id)


def cancel_line(db: Session, user: Employee, line_id: int, reason: str | None, request=None) -> dict:
    r, ln, store = _line_for_store(db, user, line_id)
    if r.status not in ACTIVE or ln.status != "open":
        raise conflict("not_approved", "Only an open line of an approved request is cancelled")
    reason = (reason or "").strip()[:300]
    if not reason:
        raise err("reason", "Give the reason")
    ln.status, ln.cancel_reason = "cancelled", reason
    _settle(r)
    db.flush()
    from app.services import supplies_orders
    supplies_orders.check_reorder(db, store.id, ln.item_id)
    item = stock.items_of(db, [ln.item_id])[ln.item_id]
    acc.tell(db, [r.requester_id], f"Supplies line cancelled: {item.name}", reason, f"/supplies?tab=mine&request={r.id}",
             user.id)
    db.commit()
    log_action(db, "supply_line_cancelled", user.id, {"request_id": r.id, "line_id": ln.id, "reason": reason},
               request=request, resource_type="supply_request", resource_id=r.id)
    return view(db, user, r.id)


# ─────────────────────────────────────────────────────────────── views

def view(db: Session, user: Employee, request_id: int) -> dict:
    r = q(db, SupplyRequest).filter(SupplyRequest.id == request_id).first()
    if r is None:
        raise HTTPException(404, "Request not found")
    rl = acc.roles(db, user)
    staff = r.store_id in acc.readable_store_ids(db, user, rl) if (rl.staff or rl.hr) else False
    if not (r.requester_id == user.id or (r.approver_id in _deciders(db, user)) or staff):
        raise HTTPException(404, "Request not found")
    return _views(db, [r], staff=staff)[0]


def _views(db: Session, rows: list[SupplyRequest], staff: bool) -> list[dict]:
    if not rows:
        return []
    items = stock.items_of(db, {ln.item_id for r in rows for ln in r.lines})
    names = acc.names(db, {r.requester_id for r in rows} | {r.approver_id for r in rows} | {r.decided_by for r in rows})
    stores = {s.id: s.name for s in q(db, SupplyStore).filter(SupplyStore.id.in_({r.store_id for r in rows}))}
    bals = {sid: stock.balances(db, sid, {ln.item_id for r in rows if r.store_id == sid for ln in r.lines})
            for sid in {r.store_id for r in rows}}
    out = []
    for r in rows:
        bal = bals[r.store_id]
        lines, ready = [], False
        for ln in r.lines:
            it = items[ln.item_id]
            left = dec(ln.qty_approved or 0) - dec(ln.qty_issued) if ln.status == "open" else ZERO
            have = bal.get(ln.item_id, (ZERO, ZERO))[0]
            back = r.status in ACTIVE and ln.status == "open" and have < left
            ready = ready or (r.status in ACTIVE and ln.status == "open" and have > 0)
            row = {"id": ln.id, "item_id": it.id, "code": it.code, "name": it.name, "unit": it.unit,
                   "qty_requested": num(ln.qty_requested), "qty_approved": num(ln.qty_approved),
                   "qty_issued": num(ln.qty_issued), "qty_returned": num(ln.qty_returned), "left": num(left),
                   "status": "back_ordered" if back else ln.status, "cancel_reason": ln.cancel_reason}
            if staff:
                row["on_hand"] = num(have)
            lines.append(row)
        out.append({"id": r.id, "status": r.status, "store_id": r.store_id, "store": stores.get(r.store_id),
                    "requester_id": r.requester_id, "requester": names.get(r.requester_id), "note": r.note,
                    "approver_id": r.approver_id, "approver": names.get(r.approver_id),
                    "decided_by": names.get(r.decided_by), "decided_at": acc.iso(r.decided_at),
                    "decision_note": r.decision_note, "submitted_at": acc.iso(r.submitted_at),
                    "issued_at": acc.iso(r.issued_at), "ready": ready, "lines": lines})
    return out
