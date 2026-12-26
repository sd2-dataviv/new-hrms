"""
§76 (§66 phase 10): the supplies reports (S6), each also as Excel.

  stockouts    per store and item: times it reached zero, days at zero in the period, back-ordered lines, out now
  overstock    on hand above the max level, else above overstock months x forecast; the value above
  fulfilment   approved (or sent, with no manager) -> fully issued: median and 90th percentile per store and month;
               open requests by age
  spend        issued value (less returns) by the requester's department; approved and received orders against
               each department's budget, per month
  valuation    stock value per store
Buyers see their companies, storekeepers their stores, HR its scope.
"""
from __future__ import annotations

import statistics
from datetime import date, datetime, timedelta

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models.department import Department
from app.models.employee import Employee
from app.models.supplies import SupplyLedger, SupplyRequest, SupplyRequestLine, SupplyStore
from app.services import supplies_access as acc
from app.services import supplies_stock as stock
from app.services.supplies_access import ZERO, dec, num, q

KINDS = ("stockouts", "overstock", "fulfilment", "spend", "valuation")


def _stores(db: Session, user: Employee, entity_id: int | None, store_id: int | None) -> list[SupplyStore]:
    ids = acc.readable_store_ids(db, user)
    if store_id is not None:
        ids &= {store_id}
    rows = q(db, SupplyStore).filter(SupplyStore.id.in_(ids or [-1])).order_by(SupplyStore.name).all()
    if entity_id is not None:
        ents = acc.store_entity_ids(db, [s.id for s in rows])
        rows = [s for s in rows if ents.get(s.id) == entity_id]
    return rows


def _period(day_from: date | None, day_to: date | None) -> tuple[date, date]:
    to = day_to or date.today()
    return (day_from or to - timedelta(days=89)), to


def _start(d: date) -> datetime:
    return datetime.combine(d, datetime.min.time())


def stockouts(db: Session, user: Employee, entity_id=None, store_id=None, day_from=None, day_to=None) -> dict:
    a, b = _period(day_from, day_to)
    lo, hi = _start(a), _start(b) + timedelta(days=1)
    out = []
    for s in _stores(db, user, entity_id, store_id):
        rows = (q(db, SupplyLedger.item_id, SupplyLedger.at, SupplyLedger.qty).filter(SupplyLedger.store_id == s.id,
                SupplyLedger.at < hi).order_by(SupplyLedger.item_id, SupplyLedger.id).all())
        per: dict = {}
        for item_id, at, qty in rows:
            per.setdefault(item_id, []).append((at, dec(qty)))
        items = stock.items_of(db, per)
        lines = (q(db, SupplyRequestLine).join(SupplyRequest, SupplyRequest.id == SupplyRequestLine.request_id)
                 .filter(SupplyRequest.store_id == s.id, SupplyRequest.decided_at >= lo, SupplyRequest.decided_at < hi)
                 .all())
        issues = {}
        for (lid,) in q(db, SupplyLedger.request_line_id).filter(SupplyLedger.store_id == s.id,
                                                                  SupplyLedger.kind == "issue",
                                                                  SupplyLedger.request_line_id.in_([x.id for x in lines] or [-1])):
            issues[lid] = issues.get(lid, 0) + 1
        bal_now = stock.balances(db, s.id, list(per))
        back = {}
        for ln in lines:
            partly = issues.get(ln.id, 0) > 1 or (ln.status == "open" and dec(ln.qty_issued) > 0)
            waiting = ln.status == "open" and bal_now.get(ln.item_id, (ZERO, ZERO))[0] < dec(ln.qty_approved or 0) - dec(ln.qty_issued)
            if partly or waiting:
                back[ln.item_id] = back.get(ln.item_id, 0) + 1
        for item_id, moves in per.items():
            level, times, zero_since, days = ZERO, 0, None, 0.0
            for at, qty in moves:
                before = level
                level += qty
                if before > 0 >= level:
                    if at >= lo:
                        times += 1
                    zero_since = at
                elif before <= 0 < level and zero_since is not None:
                    days += _overlap(zero_since, at, lo, hi)
                    zero_since = None
            if level <= 0 and zero_since is not None:
                days += _overlap(zero_since, min(hi, acc.utc_now()), lo, hi)
            if times or days or back.get(item_id) or (level <= 0 and moves):
                it = items[item_id]
                out.append({"store_id": s.id, "store": s.name, "item_id": item_id, "code": it.code, "name": it.name,
                            "times_out": times, "days_out": round(days, 1), "back_ordered_lines": back.get(item_id, 0),
                            "out_now": level <= 0})
    out.sort(key=lambda r: (-r["days_out"], -r["times_out"], r["store"], r["name"]))
    return {"from": a.isoformat(), "to": b.isoformat(), "rows": out}


def _overlap(s: datetime, e: datetime, lo: datetime, hi: datetime) -> float:
    s, e = max(s, lo), min(e, hi)
    return max((e - s).total_seconds() / 86400, 0.0)


def overstock(db: Session, user: Employee, entity_id=None, store_id=None, **_) -> dict:
    from app.services import supplies_forecast
    out = []
    for s in _stores(db, user, entity_id, store_id):
        ent = acc.entity_of_store(db, s)
        months = acc.settings_of(ent)["overstock_months"]
        view = stock.stock_view(db, user, s.id)
        fc = supplies_forecast.store_forecast(db, s, [r["item_id"] for r in view["rows"] if r["on_hand"] > 0])
        for r in view["rows"]:
            if r["on_hand"] <= 0:
                continue
            limit = r["max_level"] if r["max_level"] is not None else (
                float(fc[r["item_id"]]["_forecast"]) * months if r["item_id"] in fc and fc[r["item_id"]]["_forecast"] > 0
                else None)
            if limit is None or r["on_hand"] <= limit:
                continue
            excess = r["on_hand"] - limit
            out.append({"store_id": s.id, "store": s.name, "item_id": r["item_id"], "code": r["code"], "name": r["name"],
                        "on_hand": r["on_hand"], "limit": round(limit, 3),
                        "limit_from": "max level" if r["max_level"] is not None else f"{months} months of forecast",
                        "excess": round(excess, 3), "excess_value": round(excess * (r["avg_cost"] or 0), 2),
                        "currency": view["store"]["currency"]})
    out.sort(key=lambda r: -r["excess_value"])
    return {"rows": out}


def _pct(values: list[float], p: float) -> float | None:
    if not values:
        return None
    v = sorted(values)
    k = (len(v) - 1) * p
    f = int(k)
    c = min(f + 1, len(v) - 1)
    return round(v[f] + (v[c] - v[f]) * (k - f), 1)


def fulfilment(db: Session, user: Employee, entity_id=None, store_id=None, day_from=None, day_to=None) -> dict:
    a, b = _period(day_from, day_to)
    lo, hi = _start(a), _start(b) + timedelta(days=1)
    stores = {s.id: s for s in _stores(db, user, entity_id, store_id)}
    groups: dict = {}
    for r in q(db, SupplyRequest).filter(SupplyRequest.store_id.in_(list(stores) or [-1]),
                                         SupplyRequest.status == "issued", SupplyRequest.issued_at >= lo,
                                         SupplyRequest.issued_at < hi):
        start = r.decided_at or r.submitted_at
        hours = max((r.issued_at - start).total_seconds() / 3600, 0.0)
        groups.setdefault((r.store_id, r.issued_at.strftime("%Y-%m")), []).append(hours)
    rows = [{"store_id": sid, "store": stores[sid].name, "month": m, "requests": len(v),
             "median_hours": round(statistics.median(v), 1), "p90_hours": _pct(v, 0.9)}
            for (sid, m), v in sorted(groups.items(), key=lambda x: (stores[x[0][0]].name, x[0][1]))]
    now = acc.utc_now()
    ages = {"0-2 days": 0, "3-7 days": 0, "8+ days": 0}
    for r in q(db, SupplyRequest).filter(SupplyRequest.store_id.in_(list(stores) or [-1]),
                                         SupplyRequest.status.in_(("submitted", "approved", "partly_issued"))):
        d = (now - r.submitted_at).days
        ages["0-2 days" if d <= 2 else "3-7 days" if d <= 7 else "8+ days"] += 1
    return {"from": a.isoformat(), "to": b.isoformat(), "rows": rows, "open_by_age": ages}


def spend(db: Session, user: Employee, entity_id=None, store_id=None, day_from=None, day_to=None) -> dict:
    from app.services import supplies_orders
    ents = acc.readable_entity_ids(db, user)
    if entity_id is None:
        if len(ents) != 1:
            raise HTTPException(422, [{"loc": ["query", "entity_id"], "type": "value_error", "msg": "Choose a company"}])
        entity_id = next(iter(ents))
    if entity_id not in ents:
        raise HTTPException(404, "Company not found")
    ent = acc.entity(db, entity_id)
    a, b = _period(day_from, day_to)
    start, end = acc.month_start(a), acc.add_months(b, 1)
    issued = supplies_orders._issued_by_department(db, ent, start, end)
    from app.models.supplies import SupplyBudget, SupplyOrder
    budgets = {(x.department_id, x.month): dec(x.amount) for x in q(db, SupplyBudget).filter(
        SupplyBudget.entity_id == entity_id, SupplyBudget.month >= start, SupplyBudget.month < end)}
    ordered, received = {}, {}
    for o in q(db, SupplyOrder).filter(SupplyOrder.entity_id == entity_id, SupplyOrder.budget_month >= start,
                                       SupplyOrder.budget_month < end, SupplyOrder.status.in_(supplies_orders.COMMITTING)):
        key = (o.department_id, o.budget_month)
        ordered[key] = ordered.get(key, ZERO) + (supplies_orders._received_value(o) if o.status == "closed" else dec(o.total))
        received[key] = received.get(key, ZERO) + supplies_orders._received_value(o)
    keys = set(issued) | set(budgets) | set(ordered)
    depts = {d.id: d.name for d in q(db, Department).filter(Department.id.in_({k[0] for k in keys if k[0]} or [-1]))}
    rows = [{"department_id": d, "department": depts.get(d, "No department"), "month": m.strftime("%Y-%m"),
             "issued": num(issued.get((d, m))), "budget": num(budgets.get((d, m))), "ordered": num(ordered.get((d, m))),
             "received": num(received.get((d, m))),
             "left": num(budgets[(d, m)] - ordered.get((d, m), ZERO)) if (d, m) in budgets else None}
            for d, m in sorted(keys, key=lambda k: (depts.get(k[0], "~"), k[1]))]
    return {"entity_id": entity_id, "currency": ent.currency, "from": start.isoformat(),
            "to": (end - timedelta(days=1)).isoformat(), "rows": rows}


def valuation(db: Session, user: Employee, entity_id=None, store_id=None, **_) -> dict:
    rows = []
    for s in _stores(db, user, entity_id, store_id):
        bal = stock.balances(db, s.id)
        cur = stock.currency_of(db, s)
        rows.append({"store_id": s.id, "store": s.name, "currency": cur,
                     "items": sum(1 for qty, _ in bal.values() if qty > 0),
                     "value": num(sum((v for _, v in bal.values()), ZERO))})
    return {"rows": rows}


def report(db: Session, user: Employee, kind: str, **kw) -> dict:
    if kind not in KINDS:
        raise HTTPException(404, "Report not found")
    return globals()[kind](db, user, **kw)


_SHEETS = {
    "stockouts": ("Stock-Outs", ["Store", "Code", "Item", "Times Out", "Days Out", "Back-Ordered Lines", "Out Now"],
                  lambda r: [r["store"], r["code"], r["name"], r["times_out"], r["days_out"], r["back_ordered_lines"],
                             "Yes" if r["out_now"] else "No"]),
    "overstock": ("Overstock", ["Store", "Code", "Item", "On Hand", "Limit", "Limit From", "Above", "Value Above",
                                "Currency"],
                  lambda r: [r["store"], r["code"], r["name"], r["on_hand"], r["limit"], r["limit_from"], r["excess"],
                             r["excess_value"], r["currency"]]),
    "fulfilment": ("Fulfilment", ["Store", "Month", "Requests", "Median Hours", "90th Percentile Hours"],
                   lambda r: [r["store"], r["month"], r["requests"], r["median_hours"], r["p90_hours"]]),
    "spend": ("Spend", ["Department", "Month", "Issued", "Budget", "Ordered", "Received", "Budget Left"],
              lambda r: [r["department"], r["month"], r["issued"], r["budget"], r["ordered"], r["received"], r["left"]]),
    "valuation": ("Stock Value", ["Store", "Items In Stock", "Value", "Currency"],
                  lambda r: [r["store"], r["items"], r["value"], r["currency"]]),
}


def report_xlsx(kind: str, data: dict) -> bytes:
    from app.services.excel import Book
    title, headers, row = _SHEETS[kind]
    b = Book()
    b.sheet(title, headers, [row(r) for r in data["rows"]])
    if kind == "fulfilment":
        b.sheet("Open Requests", ["Age", "Requests"], [[k, v] for k, v in data["open_by_age"].items()])
    return b.bytes()
