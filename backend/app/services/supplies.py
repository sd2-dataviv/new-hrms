"""
§76 (§66 phase 10): Supplies in the Inbox, and the daily job. The work itself is in the supplies_* services.

  inbox_items(db, user)   managers: requests to approve (Approve / Reject); storekeepers: requests to issue per
                          store; buyers: suggested orders and adjustments waiting
  run_daily(db)           reorder points checked again; a request waiting 2 days for its manager, or approved and
                          not issued for 2 days, brings one reminder
"""
from __future__ import annotations

from datetime import timedelta

from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.models.employee import Employee
from app.models.supplies import SupplyAdjustment, SupplyOrder, SupplyRequest, SupplyStockLevel, SupplyStore
from app.services import supplies_access as acc
from app.services.supplies_access import q

REMIND_DAYS = 2


def _iso(v):
    return acc.iso(v)


def inbox_items(db: Session, user: Employee) -> list[dict]:
    try:
        from app.services import supplies_requests
        out = []
        deciders = supplies_requests._deciders(db, user)
        waiting = (q(db, SupplyRequest).filter(SupplyRequest.status == "submitted",
                                               SupplyRequest.approver_id.in_(deciders),
                                               SupplyRequest.requester_id != user.id)
                   .order_by(SupplyRequest.submitted_at).limit(100).all())
        names = acc.names(db, {r.requester_id for r in waiting})
        for r in waiting:
            emp = {"id": r.requester_id, "name": names.get(r.requester_id), "employee_code": None}
            out.append({"kind": "supplies_request", "id": r.id, "title": f"Supplies: {names.get(r.requester_id) or ''}",
                        "subtitle": f"{len(r.lines)} item(s) to approve", "employee": emp,
                        "created_at": _iso(r.submitted_at),
                        "overdue": acc.utc_now() - r.submitted_at > timedelta(days=REMIND_DAYS),
                        "link": f"/supplies?tab=team&request={r.id}",
                        "actions": [{"action": "approve", "method": "POST", "needs_note": False,
                                     "path": f"/api/supplies/requests/{r.id}/approve"},
                                    {"action": "reject", "method": "POST", "needs_note": True, "note_required": True,
                                     "path": f"/api/supplies/requests/{r.id}/reject"}]})
        rl = acc.roles(db, user)
        if rl.stores:
            stores = {s.id: s.name for s in q(db, SupplyStore).filter(SupplyStore.id.in_(rl.stores))}
            for sid, name in stores.items():
                rows = q(db, SupplyRequest).filter(SupplyRequest.store_id == sid,
                                                   SupplyRequest.status.in_(("approved", "partly_issued"))).all()
                if rows:
                    first = min(r.decided_at or r.submitted_at for r in rows)
                    out.append({"kind": "supplies_issue", "id": sid, "title": f"Supplies to issue: {name}",
                                "subtitle": f"{len(rows)} request(s)", "employee": None, "created_at": _iso(first),
                                "overdue": acc.utc_now() - first > timedelta(days=REMIND_DAYS),
                                "link": f"/supplies/desk?tab=issue&store={sid}", "actions": []})
        if rl.buyer_of:
            for o in q(db, SupplyOrder).filter(SupplyOrder.entity_id.in_(rl.buyer_of), SupplyOrder.status == "suggested",
                                               or_(SupplyOrder.raised_by.is_(None), SupplyOrder.raised_by != user.id)):
                out.append({"kind": "supplies_order", "id": o.id, "title": f"Supplies order to approve: {o.id}",
                            "subtitle": f"{len(o.lines)} line(s), {o.currency} {float(o.total):,.2f}", "employee": None,
                            "created_at": _iso(o.raised_at), "overdue": acc.utc_now() - o.raised_at > timedelta(days=REMIND_DAYS),
                            "link": f"/supplies/desk?tab=orders&order={o.id}", "actions": []})
            ents = acc.store_entity_ids(db, [s for (s,) in q(db, SupplyStore.id)])
            mine = [sid for sid, eid in ents.items() if eid in rl.buyer_of]
            for a in q(db, SupplyAdjustment).filter(SupplyAdjustment.store_id.in_(mine or [-1]),
                                                    SupplyAdjustment.status == "waiting"):
                out.append({"kind": "supplies_adjustment", "id": a.id, "title": f"Stock adjustment to approve: {a.id}",
                            "subtitle": a.reason[:80], "employee": None, "created_at": _iso(a.raised_at),
                            "overdue": acc.utc_now() - a.raised_at > timedelta(days=REMIND_DAYS),
                            "link": f"/supplies/desk?tab=counts&adjustment={a.id}", "actions": []})
        return out
    except Exception:  # noqa: BLE001  the Inbox never fails over one module
        db.rollback()
        return []


def run_daily(db: Session) -> dict:
    from app.services import supplies_orders
    now = acc.utc_now()
    made = reminded = 0
    stores = q(db, SupplyStore).filter(SupplyStore.is_active == True).all()  # noqa: E712
    ents = acc.store_entity_ids(db, [s.id for s in stores])
    on = {eid: acc.module_on(acc.entity(db, eid)) for eid in set(ents.values())}
    live = [s for s in stores if on.get(ents.get(s.id))]
    for s in live:
        for lv in q(db, SupplyStockLevel).filter(SupplyStockLevel.store_id == s.id,
                                                 SupplyStockLevel.reorder_point.isnot(None)):
            if supplies_orders.check_reorder(db, s.id, lv.item_id) is not None:
                made += 1
        db.commit()
    ids = [s.id for s in live]
    cutoff = now - timedelta(days=REMIND_DAYS)
    for r in q(db, SupplyRequest).filter(SupplyRequest.store_id.in_(ids or [-1]), SupplyRequest.status == "submitted",
                                         SupplyRequest.submitted_at < cutoff, SupplyRequest.reminded_at.is_(None)):
        acc.tell(db, [r.approver_id], "Reminder: supplies request to approve", f"Request {r.id} is waiting.",
                 f"/supplies?tab=team&request={r.id}")
        r.reminded_at = now
        reminded += 1
    for r in q(db, SupplyRequest).filter(SupplyRequest.store_id.in_(ids or [-1]),
                                         SupplyRequest.status.in_(("approved", "partly_issued")),
                                         SupplyRequest.decided_at < cutoff,
                                         or_(SupplyRequest.reminded_at.is_(None),
                                             SupplyRequest.reminded_at < SupplyRequest.decided_at)):
        acc.tell(db, acc.storekeepers_of(db, r.store_id), "Reminder: supplies to issue", f"Request {r.id} is waiting.",
                 f"/supplies/desk?tab=issue&request={r.id}")
        r.reminded_at = now
        reminded += 1
    db.commit()
    return {"suggestions": made, "reminders": reminded}
