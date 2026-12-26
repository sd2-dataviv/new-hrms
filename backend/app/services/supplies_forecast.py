"""
§76 (§66 phase 10): next month's expected use per store and item, and the suggested order (S4, E1, ADR 0014).

  use per month    issues less returns in each of the last 6 full months (company time zone); months before the
                   item's first movement in that store are left out; under one full month of history: E1
  people factor    expected heads at the store's site next month / the average heads there over the months used,
                   kept between 0.5 and 2; a site with no people: 1
  expected heads   today's heads x the headcount plan's heads for the site next month / this month, when the approved
                   plan has lines for that site in both months; else today's + joiners next month - people leaving
  forecast         average use x people factor; E1: the reorder point (0 when none is set)
  safety stock     the store's own figure, else forecast / 30 x lead time days
  suggested        forecast - position + safety stock, at least back to the reorder point, rounded up to the pack

  store_forecast(db, store, item_ids, today)   {item id: row} (Decimals under "_" keys for the reorder check)
  forecast_view / suggest                      the API's rows; suggested orders for the rows picked
"""
from __future__ import annotations

from datetime import date, datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models.candidate import OPEN_STATUSES, Candidate
from app.models.employee import Employee
from app.models.supplies import SupplyItem, SupplyLedger, SupplyStockLevel, SupplyStore, SupplySupplier
from app.services import supplies_access as acc
from app.services import supplies_stock as stock
from app.services.supplies_access import ZERO, add_months, dec, month_start, num, q, q3, up_to_pack

HISTORY_MONTHS = 6
LOW, HIGH = Decimal("0.5"), Decimal("2")


def _local(at: datetime, tz: ZoneInfo) -> date:
    return at.replace(tzinfo=ZoneInfo("UTC")).astimezone(tz).date()


def _heads_in(people, start: date, end: date) -> int:
    """People at the site some time in [start, end]: joined by the end, not gone before the start."""
    n = 0
    for joined, left, active in people:
        if joined is not None and joined > end:
            continue
        if left is not None and left < start:
            continue
        if left is None and not active:
            continue                                     # switched off with no last day: when they went is unknown
        n += 1
    return n


def _plan_heads(db: Session, entity_id: int | None, site_id: int, day: date) -> int:
    from app.services import manpower
    plan = manpower.current_plan(db, entity_id, day)
    if plan is None:
        return 0
    i = manpower.month_index(plan, day)
    return sum(manpower.monthly(ln, plan.granularity)[i] for ln in plan.lines if ln.location_id == site_id) if i is not None else 0


def people(db: Session, store: SupplyStore, entity, today: date, months: list[date]) -> dict:
    """The site's heads per month, today's and next month's expected, and how that was worked out."""
    site = store.location_id
    rows = [(j.date() if isinstance(j, datetime) else j, lw, act) for j, lw, act in
            q(db, Employee.join_date, Employee.last_working_day, Employee.is_active).filter(Employee.location_id == site)]
    per_month = {m: _heads_in(rows, m, add_months(m, 1) - timedelta(days=1)) for m in months}
    now_heads = sum(1 for j, lw, act in rows if act and (lw is None or lw >= today) and (j is None or j <= today))
    this_m, next_m = month_start(today), add_months(today, 1)
    next_end = add_months(today, 2) - timedelta(days=1)
    plan_this = _plan_heads(db, entity.id if entity else None, site, this_m)
    plan_next = _plan_heads(db, entity.id if entity else None, site, next_m)
    if plan_this > 0 and plan_next > 0:
        expected, basis = Decimal(now_heads) * Decimal(plan_next) / Decimal(plan_this), "plan"
    else:
        joiners = (q(db, func.count(Candidate.id)).filter(Candidate.location_id == site,
                                                          Candidate.status.in_(OPEN_STATUSES),
                                                          Candidate.joining_date >= next_m,
                                                          Candidate.joining_date <= next_end).scalar() or 0)
        leavers = sum(1 for j, lw, act in rows if act and lw is not None and today <= lw <= next_end)
        expected, basis = Decimal(max(now_heads + joiners - leavers, 0)), "joiners"
    return {"per_month": per_month, "today": now_heads, "expected": q3(expected), "basis": basis,
            "plan_this": plan_this, "plan_next": plan_next}


def _factor(expected: Decimal, past: list[int]) -> Decimal:
    avg = Decimal(sum(past)) / Decimal(len(past)) if past else ZERO
    if avg <= 0:
        return Decimal(1)
    return min(max((expected / avg).quantize(Decimal("0.01")), LOW), HIGH)


def store_forecast(db: Session, store: SupplyStore, item_ids=None, today: date | None = None) -> dict[int, dict]:
    entity = acc.entity_of_store(db, store)
    tz = ZoneInfo(entity.timezone if entity is not None and entity.timezone else "Asia/Kolkata")
    today = today or acc.local_today(entity)
    first_month = add_months(today, -HISTORY_MONTHS)
    months = [add_months(first_month, k) for k in range(HISTORY_MONTHS)]
    iq = q(db, SupplyItem).filter(SupplyItem.entity_id == (entity.id if entity else -1))
    iq = iq.filter(SupplyItem.id.in_(list(item_ids) or [-1])) if item_ids is not None else iq.filter(SupplyItem.is_active == True)  # noqa: E712
    items = {i.id: i for i in iq}
    if not items:
        return {}
    ids = list(items)
    start_utc = datetime.combine(first_month - timedelta(days=1), datetime.min.time())
    end_utc = datetime.combine(month_start(today) + timedelta(days=1), datetime.min.time())
    use = {i: {m: ZERO for m in months} for i in ids}
    for item_id, at, qty in (q(db, SupplyLedger.item_id, SupplyLedger.at, SupplyLedger.qty)
                             .filter(SupplyLedger.store_id == store.id, SupplyLedger.item_id.in_(ids),
                                     SupplyLedger.kind.in_(("issue", "return")), SupplyLedger.at >= start_utc,
                                     SupplyLedger.at < end_utc)):
        m = month_start(_local(at, tz))
        if m in use[item_id]:
            use[item_id][m] -= dec(qty)
    first = {i: _local(at, tz) for i, at in q(db, SupplyLedger.item_id, func.min(SupplyLedger.at))
             .filter(SupplyLedger.store_id == store.id, SupplyLedger.item_id.in_(ids)).group_by(SupplyLedger.item_id)}
    levels = {lv.item_id: lv for lv in q(db, SupplyStockLevel).filter(SupplyStockLevel.store_id == store.id,
                                                                      SupplyStockLevel.item_id.in_(ids))}
    bal = stock.balances(db, store.id, ids)
    on_order, back = stock.position_parts(db, store.id, ids)
    sup_lead = {s.id: s.lead_time_days for s in q(db, SupplySupplier).filter(
        SupplySupplier.id.in_({i.supplier_id for i in items.values() if i.supplier_id} or [-1]))}
    default_lead = acc.settings_of(entity)["default_lead_days"]
    heads = people(db, store, entity, today, months)
    out = {}
    for i, it in items.items():
        lv = levels.get(i)
        rop = dec(lv.reorder_point) if lv is not None and lv.reorder_point is not None else None
        used = [m for m in months if i in first and first[i] <= m]
        lead = it.lead_time_days or sup_lead.get(it.supplier_id) or default_lead
        if used:
            avg = q3(sum((use[i][m] for m in used), ZERO) / Decimal(len(used)))
            factor = _factor(heads["expected"], [heads["per_month"][m] for m in used])
            forecast = max(q3(avg * factor), ZERO)
        else:
            avg, factor, forecast = None, None, rop if rop is not None else ZERO
        if lv is not None and lv.safety_stock is not None:
            safety = dec(lv.safety_stock)
        else:
            safety = q3(forecast / Decimal(30) * Decimal(lead)) if used else ZERO
        on_hand = bal.get(i, (ZERO, ZERO))[0]
        position = on_hand + on_order.get(i, ZERO) - back.get(i, ZERO)
        target = forecast - position + safety
        if rop is not None:
            target = max(target, rop - position)
        suggested = up_to_pack(target, it.pack_size)
        out[i] = {"item_id": i, "code": it.code, "name": it.name, "unit": it.unit, "pack_size": num(it.pack_size),
                  "months": [{"month": m.strftime("%Y-%m"), "use": num(use[i][m]), "counted": m in used} for m in months],
                  "history_months": len(used), "avg_use": num(avg), "factor": num(factor),
                  "forecast": num(forecast), "safety_stock": num(safety), "lead_days": lead,
                  "on_hand": num(on_hand), "on_order": num(on_order.get(i, ZERO)), "back_ordered": num(back.get(i, ZERO)),
                  "position": num(position), "reorder_point": num(rop), "suggested": num(suggested),
                  "no_history": not used, "basis": _basis(it, used, avg, factor, forecast, safety, lead, position, rop,
                                                          suggested),
                  "_suggested": suggested, "_position": position, "_forecast": forecast}
    return out


def _basis(it, used, avg, factor, forecast, safety, lead, position, rop, suggested) -> str:
    f = stock.fmt
    if used:
        head = f"Average use {f(avg)} a month over {len(used)} month(s) x people {factor} = forecast {f(forecast)}"
    else:
        head = (f"No history: the reorder point {f(rop)}" if rop is not None else "No history and no reorder point: 0")
    tail = (f"; safety {f(safety)} ({lead} days' lead); position {f(position)}"
            f" -> order {f(suggested)}" + (f" (packs of {f(it.pack_size)})" if dec(it.pack_size) > 1 else ""))
    return head + tail


def heads_view(db: Session, store: SupplyStore, today: date | None = None) -> dict:
    entity = acc.entity_of_store(db, store)
    today = today or acc.local_today(entity)
    months = [add_months(add_months(today, -HISTORY_MONTHS), k) for k in range(HISTORY_MONTHS)]
    h = people(db, store, entity, today, months)
    return {"past": [{"month": m.strftime("%Y-%m"), "heads": h["per_month"][m]} for m in months], "today": h["today"],
            "expected": num(h["expected"]), "basis": h["basis"], "plan_this": h["plan_this"], "plan_next": h["plan_next"]}


def forecast_view(db: Session, user: Employee, store_id: int) -> dict:
    store = acc.store_for_read(db, user, store_id)
    rows = store_forecast(db, store)
    return {"store": {"id": store.id, "name": store.name}, "people": heads_view(db, store),
            "rows": [{k: v for k, v in r.items() if not k.startswith("_")}
                     for r in sorted(rows.values(), key=lambda x: (x["name"].lower(), x["code"]))]}


def forecast_xlsx(view: dict) -> bytes:
    from app.services.excel import Book
    b = Book()
    b.sheet("Forecast", ["Code", "Item", "Unit", "Months Used", "Average Use", "People Factor", "Forecast",
                         "Safety Stock", "On Hand", "On Order", "Back-Ordered", "Position", "Reorder Point",
                         "Suggested Order", "How"],
            [[r["code"], r["name"], r["unit"], r["history_months"], r["avg_use"], r["factor"], r["forecast"],
              r["safety_stock"], r["on_hand"], r["on_order"], r["back_ordered"], r["position"], r["reorder_point"],
              r["suggested"], r["basis"]] for r in view["rows"]],
            note=f"{view['store']['name']}: people {view['people']['today']} today, "
                 f"{view['people']['expected']} expected next month ({view['people']['basis']}).")
    return b.bytes()


def suggest(db: Session, user: Employee, store_id: int, item_ids=None, request=None) -> dict:
    """Suggested order lines for the rows picked (or every row with something to order)."""
    from app.services import supplies_orders
    from app.services.audit_service import log_action
    r = acc.roles(db, user)
    store = acc.store_for_read(db, user, store_id, r)
    ent = acc.entity_of_store(db, store)
    if store.id not in r.stores and (ent.id if ent else None) not in r.buyer_of:
        raise acc.forbidden("not_allowed", "Only this store's storekeeper or a buyer makes suggested orders")
    rows = store_forecast(db, store, item_ids)
    made = 0
    for i, row in rows.items():
        if row["_suggested"] <= 0 or supplies_orders.open_line(db, store.id, i) is not None:
            continue
        item = q(db, SupplyItem).filter(SupplyItem.id == i).first()
        supplies_orders.add_suggestion(db, store, ent, item, row["_suggested"], row["basis"][:300],
                                       {k: v for k, v in row.items() if not k.startswith("_") and k != "months"},
                                       "forecast", by=user.id)
        made += 1
    db.commit()
    log_action(db, "supply_forecast_suggested", user.id, {"store_id": store.id, "lines": made}, request=request,
               resource_type="supply_store", resource_id=store.id)
    return {"lines": made}
