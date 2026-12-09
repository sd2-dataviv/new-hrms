"""Roadmap 42: waiting leave of a type that skips holidays, counted again when a holiday falls inside it.

Runs once for the switch of casual, sick and earned leave to "holidays skipped", and when HR adds or removes a holiday.
A waiting request loses the holiday days (and its LOP shrinks first); one left with no day is cancelled. A removed
holiday gives the day back to the request (LOP past the balance). Approved leave is not changed: it is listed for HR.
"""
from datetime import date, timedelta

from sqlalchemy.orm import Session

from app.models.employee import Employee
from app.models.holiday import Holiday
from app.models.leave import LeaveRequest
from app.services import leave_policy, leave_types
from app.services.shift_service import ShiftResolver

WAITING = ("pending", "pending_hr")


def _days(a: date, b: date):
    d = a
    while d <= b:
        yield d
        d += timedelta(days=1)


def _others_waiting(db: Session, r: LeaveRequest) -> dict[int, float]:
    """The paid days per year of the person's other waiting requests of this type."""
    out: dict[int, float] = {}
    for o in (db.query(LeaveRequest).filter(LeaveRequest.employee_id == r.employee_id, LeaveRequest.id != r.id,
                                            LeaveRequest.leave_type == r.leave_type, LeaveRequest.status.in_(WAITING))):
        for p in leave_policy.ledger_years(o):
            out[int(p["year"])] = out.get(int(p["year"]), 0.0) + float(p["days"] or 0) - float(p.get("lop") or 0)
    return out


def recount(db: Session, start: date | None = None, end: date | None = None, location_id: int | None = None,
            by_id: int | None = None) -> dict:
    """`location_id`: only people at that site (None: everyone). Commits.
    A holiday added takes days off waiting requests; one removed gives them back (LOP over the balance)."""
    from app.services.attendance_status import site_ids
    from app.services.notification_service import notify
    cat = leave_types.catalog(db)
    codes = [c for c, lt in cat.items() if lt.skips_holidays]
    q = (db.query(LeaveRequest).execution_options(skip_scope=True)
         .filter(LeaveRequest.status.in_(WAITING + ("approved",)), LeaveRequest.leave_type.in_(codes or ["-"])))
    if start:
        q = q.filter(LeaveRequest.end_date >= start)
    if end:
        q = q.filter(LeaveRequest.start_date <= end)
    rows = q.all()
    out = {"recounted": 0, "cancelled": 0, "approved": []}
    if not rows:
        return out
    emps = {e.id: e for e in db.query(Employee).execution_options(skip_scope=True)
            .filter(Employee.id.in_({r.employee_id for r in rows}))}
    sites = site_ids(db, emps)
    if location_id is not None:
        rows = [r for r in rows if sites.get(r.employee_id) == location_id]
    if not rows:
        return out
    hols = (db.query(Holiday).filter(Holiday.date >= min(r.start_date for r in rows),
                                     Holiday.date <= max(r.end_date for r in rows)).all())
    shifts = ShiftResolver(db)
    for r in rows:
        emp = emps[r.employee_id]
        mine = {h.date for h in hols if h.location_id is None or h.location_id == sites.get(r.employee_id)}
        per_year: dict[int, float] = {}
        for d in _days(r.start_date, r.end_date):
            if not shifts.is_off(r.employee_id, d) and d not in mine:
                per_year[d.year] = per_year.get(d.year, 0.0) + 1
        if r.half_day:
            per_year = {y: 0.5 for y in per_year}
        new, old = sum(per_year.values()), float(r.days_requested or 0)
        if abs(new - old) < 1e-9:
            continue
        if r.status == "approved":
            on = [d for d in _days(r.start_date, r.end_date) if d in mine and not shifts.is_off(r.employee_id, d)]
            out["approved"].append({"id": r.id, "employee": emp.name, "leave_type": r.leave_type,
                                    "start_date": r.start_date.isoformat(), "end_date": r.end_date.isoformat(),
                                    "holidays": [d.isoformat() for d in on], "days": old, "now": new})
            continue
        if new == 0:
            leave_policy.cancel(db, r, by_id, "The day is a holiday now")
            out["cancelled"] += 1
            notify(db, r.employee_id, title="Leave request cancelled",
                   message=f"{r.start_date:%d %b %Y} is a holiday now, so your leave request for it was cancelled.",
                   category="leave", link="/leaves", created_by=by_id)
            continue
        lt = cat.get(r.leave_type)
        held = _others_waiting(db, r) if new > old and lt is not None and lt.yearly else {}
        years = []
        for p in leave_policy.ledger_years(r):
            y = int(p["year"])
            n = float(per_year.get(y, 0.0))
            if n <= float(p["days"] or 0):                 # fewer days: the LOP goes first
                cut = float(p["days"] or 0) - n
                lop = min(n, max(0.0, float(p.get("lop") or 0) - cut))
            elif lt is not None and lt.yearly:             # more days: over the balance is LOP
                bal = leave_policy.balance_for(db, r.employee_id, r.leave_type, y)
                lop = max(0.0, n - max(0.0, (bal.total_days or 0) - (bal.used_days or 0) - held.get(y, 0.0)))
            else:
                lop = float(p.get("lop") or 0)
            years.append({"year": y, "days": n, "lop": lop})
        for y, n in per_year.items():                       # a year the request had no day in before
            if y not in {p["year"] for p in years}:
                years.append({"year": y, "days": n, "lop": 0.0})
        r.days_requested = new
        r.lop_days = sum(p["lop"] for p in years)
        r.is_lop = r.lop_days > 0
        if r.ledger is not None or len(years) > 1:
            r.ledger = {**(r.ledger or {}), "years": sorted(years, key=lambda p: p["year"])}
        out["recounted"] += 1
        notify(db, r.employee_id, title="Leave request recounted",
               message=(f"Holidays inside your leave from {r.start_date:%d %b} to {r.end_date:%d %b %Y} are not "
                        f"counted: it is {new:g} day(s) now." if new < old else
                        f"A holiday inside your leave from {r.start_date:%d %b} to {r.end_date:%d %b %Y} was removed: "
                        f"it is {new:g} day(s) now" + (f", {r.lop_days:g} of them unpaid." if r.lop_days else ".")),
               category="leave", link="/leaves", created_by=by_id)
    db.commit()
    return out
