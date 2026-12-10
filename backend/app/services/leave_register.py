"""Roadmap 43 A: the leave register. Each person's leave by yearly type: entitled, used, pending, LOP, available.

HR sees everyone in their scope (entity-limited HR: their entities, by the session's scope); a manager sees their
reports. Read only: a balance not made yet shows what it would be, and nothing is written.

    build(db, viewer, ...)      the rows, the columns and the totals (filters, flags, paging)
    upcoming(db, viewer, ...)   leave of the viewer's people in the next days (the manager's dashboard)
    workbook(data)              the register as Excel
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta

from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.core.dependencies import team_member_ids
from app.models.employee import Employee
from app.models.leave import LeaveBalance, LeaveRequest
from app.models.location import Location
from app.services import india_compliance, leave_policy, leave_types, location_service, org_scope
from app.services.excel import Book

LOW_DAYS = 2.0            # under this many days available is "low"
QUIET_DAYS = 182          # no leave taken in about 6 months
LAPSE_MONTH = 10          # "will lapse" from October, when the year end is near
FLAGS = ("low", "no_leave", "lapse", "encash")
PENDING = ("pending", "pending_hr")


def _r(x) -> float:
    return round(float(x or 0), 2)


def today_of(db: Session, viewer: Employee) -> date:
    return location_service.now_in(location_service.timezone_for(db, viewer)).date()


def _sites(db: Session) -> tuple[dict, Location | None]:
    locs = {loc.id: loc for loc in db.query(Location)}
    return locs, next((loc for loc in locs.values() if loc.is_default), None)


def people(db: Session, viewer: Employee, *, entity_id: int | None = None, location_id: int | None = None,
           department: str | None = None, q: str | None = None) -> list[Employee]:
    """Active people the viewer may see here: HR everyone (the session scope limits entity HR), a manager their reports."""
    from app.routers.employees import _search
    ids = None if viewer.role == "admin" else team_member_ids(viewer, db)
    query = db.query(Employee).filter(Employee.is_active == True)  # noqa: E712
    if ids is not None:
        query = query.filter(Employee.id.in_(ids or [-1]))
    locs, default = _sites(db)
    if location_id:
        if default is not None and default.id == location_id:
            query = query.filter(or_(Employee.location_id == location_id, Employee.location_id.is_(None)))
        else:
            query = query.filter(Employee.location_id == location_id)
    if department:
        query = query.filter(Employee.department == department)
    query = _search(query, q, Employee.name, Employee.employee_code, Employee.email)
    out = query.order_by(Employee.name, Employee.id).all()
    if entity_id:
        ents: dict = {}

        def ent(e):
            loc = locs.get(e.location_id) if e.location_id else default
            key = loc.id if loc is not None else None
            if key not in ents:
                x = org_scope.entity_of_location(db, loc)
                ents[key] = x.id if x is not None else None
            return ents[key]
        out = [e for e in out if ent(e) == entity_id]
    return out


def options(db: Session, viewer: Employee) -> dict:
    """The filter choices: the sites, departments and (when more than one) entities of the viewer's people."""
    emps = people(db, viewer)
    locs, default = _sites(db)
    site_ids = {e.location_id or (default.id if default is not None else None) for e in emps} - {None}
    ents = {}
    for i in site_ids:
        x = org_scope.entity_of_location(db, locs.get(i))
        if x is not None:
            ents[x.id] = x.name
    cat = leave_types.catalog(db)
    return {"sites": sorted(({"id": i, "name": locs[i].name} for i in site_ids if i in locs), key=lambda x: x["name"]),
            "types": [{"code": c, "label": leave_types.label(db, c, cat=cat)} for c in _order(cat) if cat[c].active],
            "departments": sorted({e.department for e in emps if e.department}),
            "entities": [{"id": i, "name": n} for i, n in sorted(ents.items(), key=lambda x: x[1])] if len(ents) > 1
            else []}


def _order(cat: dict) -> list[str]:
    return [c for c, _ in sorted(((c, t) for c, t in cat.items() if t.yearly), key=lambda x: (x[1].sort, x[0]))]


def build(db: Session, viewer: Employee, year: int | None = None, *, entity_id: int | None = None,
          location_id: int | None = None, department: str | None = None, leave_type: str | None = None,
          flag: str | None = None, q: str | None = None, page: int = 1, size: int = 50) -> dict:
    today = today_of(db, viewer)
    year = year or today.year
    cat = leave_types.catalog(db)
    emps = people(db, viewer, entity_id=entity_id, location_id=location_id, department=department, q=q)
    ids = [e.id for e in emps] or [-1]
    bals = {(b.employee_id, b.leave_type): b for b in db.query(LeaveBalance)
            .filter(LeaveBalance.employee_id.in_(ids), LeaveBalance.year == year)}
    held: dict = defaultdict(float)
    for r in db.query(LeaveRequest).filter(LeaveRequest.employee_id.in_(ids), LeaveRequest.status.in_(PENDING)):
        for p in leave_policy.ledger_years(r):
            if p["year"] == year:
                held[(r.employee_id, r.leave_type)] += float(p["days"]) - float(p["lop"] or 0)
    last = dict(db.query(LeaveRequest.employee_id, func.max(LeaveRequest.end_date))
                .filter(LeaveRequest.employee_id.in_(ids), LeaveRequest.status == "approved",
                        LeaveRequest.start_date <= today)
                .group_by(LeaveRequest.employee_id))
    imported = {k for k, v in db.query(LeaveBalance.employee_id, func.sum(LeaveBalance.used_days))
                .filter(LeaveBalance.employee_id.in_(ids), LeaveBalance.year == today.year)
                .group_by(LeaveBalance.employee_id) if (v or 0) > 0 and k not in last}
    caps = leave_policy.carry_caps(db)
    current = year == today.year
    quiet_from = today - timedelta(days=QUIET_DAYS)
    codes = [c for c in _order(cat) if not leave_type or c == leave_type]
    used_codes: set = set()
    locs, default = _sites(db)
    rows = []
    for e in emps:
        mine = {t.code for t in leave_types.available(db, e, cat) if t.yearly}
        cells = {}
        for code in codes:
            b = bals.get((e.id, code))
            if b is None and code not in mine:
                continue
            if b is None:
                entitled, carried, used, lop = leave_policy.entitled_days(db, e.id, code, year), 0.0, 0.0, 0.0
            else:
                entitled, carried, used, lop = b.total_days or 0, b.carried_days or 0, b.used_days or 0, b.lop_days or 0
            if code not in mine and not (used or lop or entitled - used > 0 or held.get((e.id, code))):
                continue                                    # switched off and nothing left on it
            pend = held.get((e.id, code), 0.0)
            left = max(0.0, entitled - used)
            cell = {"entitled": _r(entitled), "carried": _r(carried), "used": _r(used), "pending": _r(pend),
                    "lop": _r(lop), "available": _r(max(0.0, left - pend))}
            if current and entitled > 0:
                over = cell["available"] - caps.get(code, 0.0)
                if over > 0 and cat[code].encashable:
                    cell["encash"] = _r(over)
                elif over > 0 and today.month >= LAPSE_MONTH:
                    cell["lapse"] = _r(over)
            cells[code] = cell
            used_codes.add(code)
        if leave_type and leave_type not in cells:
            continue
        flags = []
        if any(c["entitled"] > 0 and c["available"] < LOW_DAYS for k, c in cells.items() if cat[k].active):
            flags.append("low")
        joined = india_compliance.to_date(e.join_date)
        took = last.get(e.id)
        if (joined is None or joined <= quiet_from) and (took is None or took < quiet_from) and e.id not in imported:
            flags.append("no_leave")
        for f in ("lapse", "encash"):
            if any(f in c for c in cells.values()):
                flags.append(f)
        if flag and flag not in flags:
            continue
        loc = locs.get(e.location_id) if e.location_id else default
        rows.append({"employee_id": e.id, "name": e.name, "employee_code": e.employee_code,
                     "department": e.department, "designation": e.designation,
                     "site": loc.name if loc is not None else None, "types": cells, "flags": flags,
                     "last_leave": took.isoformat() if took else None})
    columns = [{"code": c, "label": leave_types.label(db, c, cat=cat), "carry_cap": _r(caps.get(c, 0.0)),
                "encashable": cat[c].encashable, "active": cat[c].active}
               for c in codes if cat[c].active or c in used_codes]
    totals = {}
    for col in columns:
        t = defaultdict(float)
        for row in rows:
            for k, v in row["types"].get(col["code"], {}).items():
                t[k] += v
        totals[col["code"]] = {k: _r(v) for k, v in t.items()}
    counts = {f: sum(f in r["flags"] for r in rows) for f in FLAGS}
    start = (max(1, page) - 1) * size
    return {"year": year, "current_year": current, "today": today.isoformat(), "columns": columns,
            "rows": rows[start:start + size], "total": len(rows), "page": max(1, page), "size": size,
            "totals": totals, "flag_counts": counts, "low_days": LOW_DAYS, "options": options(db, viewer)}


def upcoming(db: Session, viewer: Employee, days: int = 14) -> list[dict]:
    """Approved and waiting leave of the viewer's people from today to `days` ahead (no reasons)."""
    today = today_of(db, viewer)
    emps = {e.id: e for e in people(db, viewer)}
    cat = leave_types.catalog(db)
    out = []
    for r in (db.query(LeaveRequest)
              .filter(LeaveRequest.employee_id.in_(list(emps) or [-1]),
                      LeaveRequest.status.in_(("approved", *PENDING)),
                      LeaveRequest.start_date <= today + timedelta(days=days), LeaveRequest.end_date >= today)
              .order_by(LeaveRequest.start_date, LeaveRequest.id).limit(50)):
        out.append({"id": r.id, "employee_id": r.employee_id, "name": emps[r.employee_id].name,
                    "leave_type": r.leave_type,
                    "label": leave_types.label_for(db, r.leave_type, viewer, r.employee_id, cat=cat),
                    "start_date": r.start_date.isoformat(), "end_date": r.end_date.isoformat(),
                    "days": _r(r.days_requested), "status": r.status})
    return out


FLAG_TEXT = {"low": "Low balance", "no_leave": "No leave in 6 months", "lapse": "Days will lapse",
             "encash": "Days to encash"}


def workbook(data: dict) -> bytes:
    cols = data["columns"]
    head = ["Employee code", "Name", "Department", "Site"]
    for c in cols:
        head += [f"{c['label']} {k}" for k in ("entitled", "carried", "used", "pending", "LOP", "available")]
        head.append(f"{c['label']} {'to encash' if c['encashable'] else 'will lapse'}")
    head += ["Last leave", "Flags"]
    keys = ("entitled", "carried", "used", "pending", "lop", "available")
    rows = []
    for r in data["rows"]:
        line = [r["employee_code"] or "", r["name"], r["department"] or "", r["site"] or ""]
        for c in cols:
            cell = r["types"].get(c["code"])
            line += [cell[k] for k in keys] + [cell.get("encash", cell.get("lapse", 0))] if cell else [""] * 7
        line += [r["last_leave"] or "", ", ".join(FLAG_TEXT[f] for f in r["flags"])]
        rows.append(line)
    total = ["", "Total", "", ""]
    for c in cols:
        t = data["totals"].get(c["code"], {})
        total += [t.get(k, 0) for k in keys] + [t.get("encash", t.get("lapse", 0))]
    rows.append(total + ["", ""])
    note = f"Leave register {data['year']}: {data['total']} people. Available = entitled - used - pending."
    book = Book()
    book.sheet("Leave register", head, rows, note=note)
    return book.bytes()
