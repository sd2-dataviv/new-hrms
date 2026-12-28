"""
§74 (§66 phase 8): workforce reports from the employment history (services/employment_history.py, ADR 0008).

  movement(db, frm, to, by, entity_id)    per department / site / company: opening, joiners, transfers in,
                                          leavers, transfers out, closing, and promotions beside. Built from each
                                          person's state at the end of every day that changed it, so
                                          opening + joiners + transfers in - leavers - transfers out = closing
  movement_people(...)                    the people behind one number
  headcount(db, as_of, by, entity_id)     people on the rolls that day, grouped (their last day included)
  people(db, as_of, entity_id)            each of them with their values that day
  trend(db, frm, to, entity_id)           §78: per month: opening, joiners, transfers in, leavers, transfers out,
                                          closing (the history read once)
  movement_book / people_book / trend_book   the same as xlsx

A leaver counts in the period of their last working day; the closing leaves out people whose last day was the
period's last day. Moves between companies are transfers when one company is chosen. A scoped HR counts people
while their values that day were in the scope (org_scope rows): a move out of it is a transfer out.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models.employee import Employee
from app.models.job import JobChange
from app.services import employment_history as eh

BYS = {"department": "department_id", "site": "location_id", "company": "entity_id"}
GROUPS = {"department": "department_id", "site": "location_id", "company": "entity_id", "division": "division_id",
          "designation": "designation", "grade": "grade_id", "employment_type": "employment_type",
          "employment_status": "employment_status", "manager": "reporting_manager_id"}
COLUMNS = ("opening", "joiners", "transfers_in", "leavers", "transfers_out", "closing", "promotions")
COLUMN_LABELS = {"opening": "Opening", "joiners": "Joiners", "transfers_in": "Transfers In", "leavers": "Leavers",
                 "transfers_out": "Transfers Out", "closing": "Closing", "promotions": "Promotions"}
NOTE = ("A leaver counts in the period of their last working day; the closing leaves out people whose last day "
        "was the period's last day. Headcount on a date counts everyone on the rolls that day.")
MAX_DAYS = 3 * 366
EMPTY = {"department_id": "No Department", "location_id": "No Site", "entity_id": "No Company",
         "division_id": "No Division", "grade_id": "No Grade", "reporting_manager_id": "No Manager",
         "designation": "No Designation", "employment_type": "Not Set", "employment_status": "Not Set"}


def _err(field: str, msg: str, code: str | None = None) -> HTTPException:
    return HTTPException(422, [{"loc": ["query", field], "msg": msg, "type": code or "value_error"}])


def today() -> date:
    from app.services import location_service
    return location_service.now_in(location_service.FALLBACK_TIMEZONE).date()


def check_period(frm: date, to: date) -> None:
    if frm > to:
        raise _err("from", "From is after To")
    if to > today():
        raise _err("to", "Up to today: the history has no future", "future_date")
    if (to - frm).days > MAX_DAYS:
        raise _err("from", "At most 3 years at a time")


def check_day(day: date) -> None:
    if day > today():
        raise _err("as_of", "A past date or today", "future_date")


def _employed(s: dict | None) -> bool:
    return bool(s and s.get("employed"))


def _rules(db: Session):
    """The HR scope's rows (None: no scope), applied to the values people had on each day."""
    from app.services import org_scope
    scope = org_scope.current(db)
    return scope.rows if scope is not None else None


def _in(s: dict | None, entity_id, rules=None) -> bool:
    if not _employed(s) or (entity_id is not None and s.get("entity_id") != entity_id):
        return False
    return rules is None or any(r.takes(s.get("location_id"), s.get("division_id"), s.get("department_id"))
                                for r in rules)


def _labels(db: Session, key: str, values) -> dict:
    from app.models.department import Department
    from app.models.job import PayGrade
    from app.models.location import Location
    from app.models.org import Division, LegalEntity
    model = {"department_id": Department, "location_id": Location, "entity_id": LegalEntity,
             "division_id": Division, "grade_id": PayGrade, "reporting_manager_id": Employee}.get(key)
    ids = {v for v in values if v is not None}
    if model is None:
        return {v: (str(v).replace("_", " ").capitalize() if key.startswith("employment_") else str(v)) for v in ids}
    if not ids:
        return {}
    return {r.id: r.name for r in db.query(model).execution_options(skip_scope=True).filter(model.id.in_(ids))}


def _label(labels: dict, key: str, v, snaps: dict | None = None) -> str:
    if v is None:
        return EMPTY[key]
    return labels.get(v) or (snaps or {}).get(v) or f"#{v}"


# ─────────────────────────────────────────────────────────────── movement

def _walk(evs, frm: date, to: date, field: str, entity_id, rules=None):
    """One person: (opening key or _NONE, [(day, column, key)], closing key or _NONE)."""
    prev = eh.state_at_end(evs, frm - timedelta(days=1))
    opening = prev.get(field) if _in(prev, entity_id, rules) else _NONE
    steps = []
    for d in sorted({eh.count_day(e) for e in evs if frm <= eh.count_day(e) <= to}):
        cur = eh.state_at_end(evs, d)
        a, b = _in(prev, entity_id, rules), _in(cur, entity_id, rules)
        ka, kb = (prev or {}).get(field), (cur or {}).get(field)
        if a and b and ka != kb:
            steps += [(d, "transfers_out", ka), (d, "transfers_in", kb)]
        elif not a and b:
            steps.append((d, "transfers_in" if _employed(prev) else "joiners", kb))
        elif a and not b:
            steps.append((d, "transfers_out" if _employed(cur) else "leavers", ka))
        prev = cur
    closing = prev.get(field) if _in(prev, entity_id, rules) else _NONE
    return opening, steps, closing


_NONE = object()


def _movement(db: Session, frm: date, to: date, by: str, entity_id):
    if by not in BYS:
        raise _err("by", "Department, site or company")
    check_period(frm, to)
    field = BYS[by]
    rules = _rules(db)
    evs = eh.live_events(db, scoped=False)
    rows = defaultdict(lambda: {c: 0 for c in COLUMNS})
    who = defaultdict(list)                     # (key, column) -> [(employee id, day)]
    snaps = {}
    for emp_id, mine in evs.items():
        for e in mine:
            if field == "department_id" and (e.after or {}).get("department_id"):
                snaps[e.after["department_id"]] = e.after.get("department")
        opening, steps, closing = _walk(mine, frm, to, field, entity_id, rules)
        if opening is not _NONE:
            rows[opening]["opening"] += 1
            who[(opening, "opening")].append((emp_id, None))
        for d, col, k in steps:
            rows[k][col] += 1
            who[(k, col)].append((emp_id, d))
        if closing is not _NONE:
            rows[closing]["closing"] += 1
            who[(closing, "closing")].append((emp_id, None))
    promos = (db.query(JobChange).execution_options(skip_scope=True)
              .filter(JobChange.kind == "promotion", JobChange.status == "applied",
                      JobChange.effective_date >= frm, JobChange.effective_date <= to).all())
    for jc in promos:
        s = eh.state_at_end(evs.get(jc.employee_id, []), jc.effective_date)
        if _in(s, entity_id, rules):
            rows[s.get(field)]["promotions"] += 1
            who[(s.get(field), "promotions")].append((jc.employee_id, jc.effective_date))
    return field, rows, who, snaps


def _key_text(k) -> str:
    return "" if k is None else str(k)


def movement(db: Session, frm: date, to: date, by: str = "department", entity_id: int | None = None) -> dict:
    field, rows, _, snaps = _movement(db, frm, to, by, entity_id)
    labels = _labels(db, field, rows.keys())
    out, total = [], {c: 0 for c in COLUMNS}
    for k, r in rows.items():
        if not any(r.values()):
            continue
        ok = r["opening"] + r["joiners"] + r["transfers_in"] - r["leavers"] - r["transfers_out"] == r["closing"]
        out.append({"key": _key_text(k), "label": _label(labels, field, k, snaps), **r, "balanced": ok})
        for c in COLUMNS:
            total[c] += r[c]
    out.sort(key=lambda r: (r["key"] == "", r["label"].lower()))
    balanced = (total["opening"] + total["joiners"] + total["transfers_in"] - total["leavers"]
                - total["transfers_out"] == total["closing"])
    return {"from": frm.isoformat(), "to": to.isoformat(), "by": by, "entity_id": entity_id, "rows": out,
            "total": {**total, "balanced": balanced}, "balanced": balanced and all(r["balanced"] for r in out),
            "note": NOTE}


def movement_people(db: Session, frm: date, to: date, by: str, entity_id, row: str, column: str) -> dict:
    if column not in COLUMNS:
        raise _err("column", "One of the report's columns")
    field, rows, who, snaps = _movement(db, frm, to, by, entity_id)
    key = next((k for k in rows if _key_text(k) == (row or "")), _NONE)
    found = who.get((key, column), []) if key is not _NONE else []
    people = {e.id: e for e in db.query(Employee).execution_options(skip_scope=True)
              .filter(Employee.id.in_({i for i, _ in found} or {0}))}
    labels = _labels(db, field, [key] if key is not _NONE else [])
    out = [{"employee_id": i, "name": people[i].name, "code": people[i].employee_code,
            "day": d.isoformat() if d else None} for i, d in found if i in people]
    out.sort(key=lambda r: (r["day"] or "", r["name"].lower()))
    return {"row": row, "label": _label(labels, field, None if key is _NONE else key, snaps), "column": column,
            "column_label": COLUMN_LABELS[column], "people": out}


# ─────────────────────────────────────────────────────────────── on a date

def _on(db: Session, as_of: date, entity_id) -> list[tuple[int, dict]]:
    check_day(as_of)
    rules = _rules(db)
    out = []
    for emp_id, mine in eh.live_events(db, scoped=False).items():
        s = eh.state_on(mine, as_of)
        if _in(s, entity_id, rules):
            out.append((emp_id, s))
    return out


def headcount(db: Session, as_of: date, by: str = "department", entity_id: int | None = None) -> dict:
    if by not in GROUPS:
        raise _err("by", "One of: " + ", ".join(GROUPS))
    field = GROUPS[by]
    rows = _on(db, as_of, entity_id)
    counts, snaps = defaultdict(int), {}
    for _, s in rows:
        counts[s.get(field)] += 1
        if field == "department_id" and s.get("department_id"):
            snaps[s["department_id"]] = s.get("department")
    labels = _labels(db, field, counts.keys())
    out = [{"key": _key_text(k), "label": _label(labels, field, k, snaps), "count": n} for k, n in counts.items()]
    out.sort(key=lambda r: (-r["count"], r["label"].lower()))
    return {"as_of": as_of.isoformat(), "by": by, "entity_id": entity_id, "total": len(rows), "rows": out,
            "note": NOTE}


def people(db: Session, as_of: date, entity_id: int | None = None) -> dict:
    rows = _on(db, as_of, entity_id)
    emps = {e.id: e for e in db.query(Employee).execution_options(skip_scope=True)
            .filter(Employee.id.in_([i for i, _ in rows] or [0]))}
    labels = {f: _labels(db, f, [s.get(f) for _, s in rows])
              for f in ("entity_id", "location_id", "department_id", "division_id", "grade_id", "reporting_manager_id")}
    out = []
    for i, s in rows:
        e = emps.get(i)
        if e is None:
            continue
        snaps = {s.get("department_id"): s.get("department")}
        out.append({"employee_id": i, "name": e.name, "code": e.employee_code,
                    "company": _label(labels["entity_id"], "entity_id", s.get("entity_id")),
                    "site": _label(labels["location_id"], "location_id", s.get("location_id")),
                    "department": _label(labels["department_id"], "department_id", s.get("department_id"), snaps),
                    "division": _label(labels["division_id"], "division_id", s.get("division_id")),
                    "designation": s.get("designation") or "",
                    "grade": _label(labels["grade_id"], "grade_id", s.get("grade_id")),
                    "manager": _label(labels["reporting_manager_id"], "reporting_manager_id",
                                      s.get("reporting_manager_id")),
                    "employment_type": str(s.get("employment_type") or "").replace("_", " ").capitalize(),
                    "employment_status": str(s.get("employment_status") or "").capitalize()})
    out.sort(key=lambda r: r["name"].lower())
    return {"as_of": as_of.isoformat(), "entity_id": entity_id, "total": len(out), "people": out}


# ─────────────────────────────────────────────────────────────── §78: the headcount trend

TREND_COLUMNS = ("opening", "joiners", "transfers_in", "leavers", "transfers_out", "closing")
TREND_NOTE = ("A leaver counts in the month of their last working day. Transfers are moves into or out of the "
              "company chosen (or your HR scope).")


def _month_spans(frm: date, to: date) -> list[tuple[date, date]]:
    out, start = [], frm
    while start <= to:
        nxt = date(start.year + (start.month == 12), start.month % 12 + 1, 1)
        out.append((start, min(to, nxt - timedelta(days=1))))
        start = nxt
    return out


def trend(db: Session, frm: date, to: date, entity_id: int | None = None) -> dict:
    """Each month of the period (the first and last cut to it): each person walked once over the whole period,
    their steps counted in the month of the day they happen."""
    check_period(frm, to)
    rules = _rules(db)
    spans = _month_spans(frm, to)
    index = {(a.year, a.month): i for i, (a, _) in enumerate(spans)}
    counts = [{c: 0 for c in TREND_COLUMNS} for _ in spans]
    opening = closing = 0
    for mine in eh.live_events(db, scoped=False).values():
        first, steps, last = _walk(mine, frm, to, "employed", entity_id, rules)
        opening += first is not _NONE
        closing += last is not _NONE
        for d, col, _ in steps:
            counts[index[(d.year, d.month)]][col] += 1
    rows, now = [], opening
    for (a, b), r in zip(spans, counts):
        r["opening"] = now
        r["closing"] = now = now + r["joiners"] + r["transfers_in"] - r["leavers"] - r["transfers_out"]
        rows.append({"month": f"{a:%Y-%m}", "label": f"{a:%b %Y}", "from": a.isoformat(), "to": b.isoformat(), **r})
    total = {c: sum(r[c] for r in rows) for c in ("joiners", "transfers_in", "leavers", "transfers_out")}
    return {"from": frm.isoformat(), "to": to.isoformat(), "entity_id": entity_id, "rows": rows,
            "total": {"opening": opening, **total, "closing": now}, "balanced": now == closing, "note": TREND_NOTE}


# ─────────────────────────────────────────────────────────────── files

def trend_book(db: Session, frm: date, to: date, entity_id) -> bytes:
    from app.services.excel import Book
    t = trend(db, frm, to, entity_id)
    rows = [[r["label"], *[r[c] for c in TREND_COLUMNS]] for r in t["rows"]]
    book = Book()
    book.sheet("Headcount Trend", ["Month", *[COLUMN_LABELS[c] for c in TREND_COLUMNS]], rows,
               note=f"Headcount trend {frm:%d %b %Y} to {to:%d %b %Y}. {TREND_NOTE}")
    return book.bytes()


def movement_book(db: Session, frm: date, to: date, by: str, entity_id) -> bytes:
    from app.services.excel import Book
    m = movement(db, frm, to, by, entity_id)
    book = Book()
    rows = [[r["label"], *[r[c] for c in COLUMNS], "Yes" if r["balanced"] else "No"] for r in m["rows"]]
    rows.append(["Total", *[m["total"][c] for c in COLUMNS], "Yes" if m["total"]["balanced"] else "No"])
    book.sheet("Staff Movement", [by.capitalize(), *[COLUMN_LABELS[c] for c in COLUMNS], "Balances"], rows,
               note=f"Staff movement {frm:%d %b %Y} to {to:%d %b %Y}. {NOTE}")
    return book.bytes()


def people_book(db: Session, as_of: date, entity_id) -> bytes:
    from app.services.excel import Book
    p = people(db, as_of, entity_id)
    keys = ("code", "name", "company", "site", "department", "division", "designation", "grade", "manager",
            "employment_type", "employment_status")
    heads = ["Code", "Name", "Company", "Site", "Department", "Division", "Designation", "Grade", "Manager",
             "Employment Type", "Status"]
    book = Book()
    book.sheet("People", heads, [[r.get(k) or "" for k in keys] for r in p["people"]],
               note=f"People on the rolls on {as_of:%d %b %Y}: their values that day.")
    return book.bytes()
